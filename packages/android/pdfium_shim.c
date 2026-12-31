/* Redspine Reader Android PDFium rasterization shim.
 *
 * PDFium runs as an audited native library loaded lazily with dlopen("libpdfium.so").
 * Redspine owns navigation, coordinates, evidence and UI; this shim only opens a copied
 * in-memory PDF, reports page counts, computes fit-in-max-dim raster sizes and renders a
 * page into straight-alpha sRGB RGBA8 texels (white page background).
 */
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
#include <android/log.h>
#include <dlfcn.h>
#include <limits.h>
#include <math.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define REDSPINE_PDF_LOG_TAG "RedspinePdf"
#define REDSPINE_PDFIUM_MAX_FILE_BYTES (256u * 1024u * 1024u)
#define REDSPINE_PDFIUM_MAX_PIXELS     8388608u
#define REDSPINE_PDFIUM_MAX_DIM        4096u
#define FPDFBitmap_BGRA                4
#define FPDF_ANNOT                     0x0001

typedef struct PdfApi {
    void (*InitLibrary)(void);
    void (*DestroyLibrary)(void);
    void *(*LoadMemDocument)(const void *data, int size, const char *password);
    int (*GetPageCount)(void *doc);
    void *(*LoadPage)(void *doc, int page_index);
    float (*GetPageWidthF)(void *page);
    float (*GetPageHeightF)(void *page);
    void *(*Bitmap_CreateEx)(int width, int height, int format, void *first_scan, int stride);
    void (*Bitmap_FillRect)(void *bitmap, int left, int top, int width, int height, unsigned long color);
    void (*RenderPageBitmap)(void *bitmap, void *page, int start_x, int start_y, int size_x, int size_y, int rotate, int flags);
    void (*Bitmap_Destroy)(void *bitmap);
    void (*ClosePage)(void *page);
    void (*CloseDocument)(void *doc);
    void *(*Bookmark_GetFirstChild)(void *doc, void *bookmark);
    void *(*Bookmark_GetNextSibling)(void *doc, void *bookmark);
    unsigned long (*Bookmark_GetTitle)(void *bookmark, void *buffer, unsigned long buflen);
    void *(*Bookmark_GetDest)(void *doc, void *bookmark);
    void *(*Bookmark_GetAction)(void *bookmark);
    unsigned long (*Action_GetType)(void *action);
    void *(*Action_GetDest)(void *doc, void *action);
    int (*Dest_GetDestPageIndex)(void *doc, void *dest);
    void *(*Text_LoadPage)(void *page);
    void (*Text_ClosePage)(void *text_page);
    int (*Text_CountChars)(void *text_page);
    unsigned int (*Text_GetUnicode)(void *text_page, int index);
    void (*RenderPageBitmapWithMatrix)(void *bitmap, void *page, const void *matrix, const void *clipping, int flags);
} PdfApi;

static PdfApi g_api;

typedef struct ByteBuf {
    uint8_t *data;
    size_t len;
    size_t cap;
    bool failed;
} ByteBuf;

typedef struct FsMatrix {
    float a, b, c, d, e, f;
} FsMatrix;

typedef struct FsRectF {
    float left, top, right, bottom;
} FsRectF;

#define REDSPINE_PDFIUM_TOC_MAGIC0 'R'
#define REDSPINE_PDFIUM_TOC_MAGIC1 'T'
#define REDSPINE_PDFIUM_TOC_MAGIC2 'O'
#define REDSPINE_PDFIUM_TOC_MAGIC3 'C'
#define REDSPINE_PDFIUM_TOC_VERSION 1u
#define REDSPINE_PDFIUM_MAX_TOC_ENTRIES 500u
#define REDSPINE_PDFIUM_MAX_TOC_DEPTH 8u
#define REDSPINE_PDFIUM_MAX_BUF_BYTES (1024u * 1024u)
#define REDSPINE_PDFIUM_MAX_PAGE_CHARS 400000u

static void bb_reserve(ByteBuf *b, size_t extra) {
    if (b->failed) return;
    if (extra > (size_t)REDSPINE_PDFIUM_MAX_BUF_BYTES || b->len + extra > (size_t)REDSPINE_PDFIUM_MAX_BUF_BYTES) {
        b->failed = true;
        return;
    }
    size_t need = b->len + extra;
    if (need <= b->cap) return;
    size_t cap = b->cap == 0u ? 256u : b->cap;
    while (cap < need) cap *= 2u;
    if (cap > (size_t)REDSPINE_PDFIUM_MAX_BUF_BYTES) cap = (size_t)REDSPINE_PDFIUM_MAX_BUF_BYTES;
    uint8_t *next = (uint8_t *)realloc(b->data, cap);
    if (next == NULL) {
        b->failed = true;
        return;
    }
    b->data = next;
    b->cap = cap;
}

static void bb_put(ByteBuf *b, const void *src, size_t n) {
    if (n == 0u) return;
    bb_reserve(b, n);
    if (b->failed) return;
    memcpy(b->data + b->len, src, n);
    b->len += n;
}

static void bb_u8(ByteBuf *b, uint8_t v) { bb_put(b, &v, 1u); }

static void bb_u32(ByteBuf *b, uint32_t v) {
    uint8_t le[4];
    le[0] = (uint8_t)(v & 0xFFu);
    le[1] = (uint8_t)((v >> 8) & 0xFFu);
    le[2] = (uint8_t)((v >> 16) & 0xFFu);
    le[3] = (uint8_t)((v >> 24) & 0xFFu);
    bb_put(b, le, 4u);
}

static void bb_put_utf8(ByteBuf *b, uint32_t cp) {
    if (cp == 0u) return;
    if (cp < 0x80u) {
        bb_u8(b, (uint8_t)cp);
    } else if (cp < 0x800u) {
        bb_u8(b, (uint8_t)(0xC0u | (cp >> 6)));
        bb_u8(b, (uint8_t)(0x80u | (cp & 0x3Fu)));
    } else if (cp < 0x10000u) {
        if (cp >= 0xD800u && cp <= 0xDFFFu) return;
        bb_u8(b, (uint8_t)(0xE0u | (cp >> 12)));
        bb_u8(b, (uint8_t)(0x80u | ((cp >> 6) & 0x3Fu)));
        bb_u8(b, (uint8_t)(0x80u | (cp & 0x3Fu)));
    } else if (cp <= 0x10FFFFu) {
        bb_u8(b, (uint8_t)(0xF0u | (cp >> 18)));
        bb_u8(b, (uint8_t)(0x80u | ((cp >> 12) & 0x3Fu)));
        bb_u8(b, (uint8_t)(0x80u | ((cp >> 6) & 0x3Fu)));
        bb_u8(b, (uint8_t)(0x80u | (cp & 0x3Fu)));
    }
}

static void append_utf16le_title(ByteBuf *b, const uint8_t *raw, size_t bytes) {
    size_t i = 0u;
    while (i + 1u < bytes) {
        uint32_t u = (uint32_t)raw[i] | ((uint32_t)raw[i + 1u] << 8);
        i += 2u;
        if (u == 0u) break;
        if (u >= 0xD800u && u <= 0xDBFFu && i + 1u < bytes) {
            uint32_t lo = (uint32_t)raw[i] | ((uint32_t)raw[i + 1u] << 8);
            if (lo >= 0xDC00u && lo <= 0xDFFFu) {
                u = 0x10000u + ((u - 0xD800u) << 10) + (lo - 0xDC00u);
                i += 2u;
            }
        }
        if (u == 0xFFFD || u == 0xFFFE || u == 0xFFFFu) continue;
        if (u < 0x20u) {
            if (u == 0x09u || u == 0x0Au || u == 0x0Du) bb_u8(b, (uint8_t)' ');
            continue;
        }
        bb_put_utf8(b, u);
    }
}

static void patch_u32_le(uint8_t *data, uint32_t v) {
    data[0] = (uint8_t)(v & 0xFFu);
    data[1] = (uint8_t)((v >> 8) & 0xFFu);
    data[2] = (uint8_t)((v >> 16) & 0xFFu);
    data[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static void collect_bookmarks(
    void *doc, void *first, uint32_t depth, uint32_t pages, ByteBuf *out, uint32_t *count) {
    void *bm = first;
    while (bm != NULL && *count < REDSPINE_PDFIUM_MAX_TOC_ENTRIES && !out->failed) {
        if (depth > REDSPINE_PDFIUM_MAX_TOC_DEPTH) return;
        ByteBuf title = {NULL, 0u, 0u, false};
        unsigned long tlen = g_api.Bookmark_GetTitle(bm, NULL, 0u);
        if (tlen > 0u && tlen <= 65536u) {
            uint8_t *raw = (uint8_t *)malloc((size_t)tlen + 2u);
            if (raw != NULL) {
                memset(raw, 0, (size_t)tlen + 2u);
                unsigned long got = g_api.Bookmark_GetTitle(bm, raw, tlen);
                if (got > 0u) append_utf16le_title(&title, raw, (size_t)(got < tlen ? got : tlen));
                free(raw);
            }
        }
        void *dest = g_api.Bookmark_GetDest(doc, bm);
        if (dest == NULL) {
            void *action = g_api.Bookmark_GetAction(bm);
            if (action != NULL && g_api.Action_GetType(action) == 1u) {
                dest = g_api.Action_GetDest(doc, action);
            }
        }
        int page = dest != NULL ? g_api.Dest_GetDestPageIndex(doc, dest) : -1;
        if (page >= 0 && (uint32_t)page < pages && !title.failed) {
            bb_u32(out, (uint32_t)page);
            bb_u32(out, depth);
            bb_u32(out, (uint32_t)title.len);
            bb_put(out, title.data, title.len);
            *count += 1u;
        }
        free(title.data);
        if (*count >= REDSPINE_PDFIUM_MAX_TOC_ENTRIES) break;
        void *child = g_api.Bookmark_GetFirstChild(doc, bm);
        if (child != NULL) collect_bookmarks(doc, child, depth + 1u, pages, out, count);
        bm = g_api.Bookmark_GetNextSibling(doc, bm);
    }
}

typedef struct ShimDoc {
    void *doc;
    uint8_t *bytes;
    size_t len;
    uint32_t pages;
} ShimDoc;

static pthread_mutex_t g_api_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_api_state = 0; /* 0 uninitialized, 1 ready, -1 failed */
static void *g_api_lib = NULL;

static bool resolve_symbol(void *lib, const char *name, void *out, size_t out_size) {
    void *sym = dlsym(lib, name);
    if (sym == NULL || out_size != sizeof(sym)) return false;
    memcpy(out, &sym, out_size);
    return true;
}

#define RESOLVE(name, field) \
    do { \
        if (!resolve_symbol(lib, name, &g_api.field, sizeof(g_api.field))) { \
            __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG, \
                "missing PDFium symbol %s", name); \
            return false; \
        } \
    } while (0)

static bool load_api_locked(void) {
    const char *override = getenv("REDSPINE_PDFIUM_LIB");
    const char *path = (override != NULL && override[0] != '\0') ? override : "libpdfium.so";
    void *lib = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (lib == NULL) {
        const char *err = dlerror();
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "PDFium dlopen failed lib=%s err=%s", path, err != NULL ? err : "unknown");
        return false;
    }
    RESOLVE("FPDF_InitLibrary", InitLibrary);
    RESOLVE("FPDF_DestroyLibrary", DestroyLibrary);
    RESOLVE("FPDF_LoadMemDocument", LoadMemDocument);
    RESOLVE("FPDF_GetPageCount", GetPageCount);
    RESOLVE("FPDF_LoadPage", LoadPage);
    RESOLVE("FPDF_GetPageWidthF", GetPageWidthF);
    RESOLVE("FPDF_GetPageHeightF", GetPageHeightF);
    RESOLVE("FPDFBitmap_CreateEx", Bitmap_CreateEx);
    RESOLVE("FPDFBitmap_FillRect", Bitmap_FillRect);
    RESOLVE("FPDF_RenderPageBitmap", RenderPageBitmap);
    RESOLVE("FPDFBitmap_Destroy", Bitmap_Destroy);
    RESOLVE("FPDF_ClosePage", ClosePage);
    RESOLVE("FPDF_CloseDocument", CloseDocument);
    RESOLVE("FPDFBookmark_GetFirstChild", Bookmark_GetFirstChild);
    RESOLVE("FPDFBookmark_GetNextSibling", Bookmark_GetNextSibling);
    RESOLVE("FPDFBookmark_GetTitle", Bookmark_GetTitle);
    RESOLVE("FPDFBookmark_GetDest", Bookmark_GetDest);
    RESOLVE("FPDFBookmark_GetAction", Bookmark_GetAction);
    RESOLVE("FPDFAction_GetType", Action_GetType);
    RESOLVE("FPDFAction_GetDest", Action_GetDest);
    RESOLVE("FPDFDest_GetDestPageIndex", Dest_GetDestPageIndex);
    RESOLVE("FPDFText_LoadPage", Text_LoadPage);
    RESOLVE("FPDFText_ClosePage", Text_ClosePage);
    RESOLVE("FPDFText_CountChars", Text_CountChars);
    RESOLVE("FPDFText_GetUnicode", Text_GetUnicode);
    RESOLVE("FPDF_RenderPageBitmapWithMatrix", RenderPageBitmapWithMatrix);
    g_api.InitLibrary();
    g_api_lib = lib;
    return true;
}

static bool ensure_api(void) {
    pthread_mutex_lock(&g_api_mu);
    if (g_api_state == 0) {
        g_api_state = load_api_locked() ? 1 : -1;
    }
    bool ok = g_api_state == 1;
    pthread_mutex_unlock(&g_api_mu);
    return ok;
}

static void *redspine_pdfium_open_owned(uint8_t *owned, uint64_t len) {
    if (owned == NULL || len == 0u || len > REDSPINE_PDFIUM_MAX_FILE_BYTES || len > (uint64_t)INT_MAX) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "open rejected: invalid size len=%llu", (unsigned long long)len);
        free(owned);
        return NULL;
    }
    if (!ensure_api()) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "open failed: PDFium library unavailable");
        free(owned);
        return NULL;
    }
    ShimDoc *sd = calloc(1u, sizeof(*sd));
    if (sd == NULL) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "open failed: document allocation failed len=%llu", (unsigned long long)len);
        free(owned);
        return NULL;
    }
    sd->bytes = owned;
    sd->len = (size_t)len;
    sd->doc = g_api.LoadMemDocument(sd->bytes, (int)len, NULL);
    if (sd->doc == NULL) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "open failed: PDFium could not parse document len=%llu", (unsigned long long)len);
        free(sd->bytes);
        free(sd);
        return NULL;
    }
    int pages = g_api.GetPageCount(sd->doc);
    if (pages <= 0) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "open failed: PDFium page count=%d", pages);
        g_api.CloseDocument(sd->doc);
        free(sd->bytes);
        free(sd);
        return NULL;
    }
    sd->pages = (uint32_t)pages;
    return sd;
}

void *redspine_pdfium_open(const uint8_t *data, uint64_t len) {
    if (data == NULL || len == 0u || len > REDSPINE_PDFIUM_MAX_FILE_BYTES || len > (uint64_t)INT_MAX) {
        return NULL;
    }
    uint8_t *copy = (uint8_t *)malloc((size_t)len);
    if (copy == NULL) return NULL;
    memcpy(copy, data, (size_t)len);
    return redspine_pdfium_open_owned(copy, len);
}

uint64_t redspine_pdfium_page_count(void *handle) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL || sd->doc == NULL) return 0u;
    return (uint64_t)sd->pages;
}

uint64_t redspine_pdfium_render_size(
    void *handle, uint32_t page_index, uint32_t max_dim, uint32_t *out_w, uint32_t *out_h) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL || sd->doc == NULL || out_w == NULL || out_h == NULL ||
        page_index >= sd->pages || max_dim == 0u) {
        return 0u;
    }
    if (max_dim > REDSPINE_PDFIUM_MAX_DIM) max_dim = REDSPINE_PDFIUM_MAX_DIM;
    void *page = g_api.LoadPage(sd->doc, (int)page_index);
    if (page == NULL) return 0u;
    double pw = (double)g_api.GetPageWidthF(page);
    double ph = (double)g_api.GetPageHeightF(page);
    g_api.ClosePage(page);
    if (!(pw > 0.0) || !(ph > 0.0) || !isfinite(pw) || !isfinite(ph)) return 0u;
    double scale_w = (double)max_dim / pw;
    double scale_h = (double)max_dim / ph;
    double scale = scale_w < scale_h ? scale_w : scale_h;
    double dw = pw * scale;
    double dh = ph * scale;
    if (!isfinite(dw) || !isfinite(dh) || dw < 1.0 || dh < 1.0) return 0u;
    uint32_t w = (uint32_t)(dw + 0.5);
    uint32_t h = (uint32_t)(dh + 0.5);
    if (w == 0u) w = 1u;
    if (h == 0u) h = 1u;
    if (w > max_dim) w = max_dim;
    if (h > max_dim) h = max_dim;
    if ((uint64_t)w * (uint64_t)h > (uint64_t)REDSPINE_PDFIUM_MAX_PIXELS) return 0u;
    *out_w = w;
    *out_h = h;
    return 1u;
}

uint64_t redspine_pdfium_render(
    void *handle, uint32_t page_index, uint32_t width, uint32_t height,
    uint8_t *out, uint64_t out_len) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL || sd->doc == NULL || out == NULL ||
        page_index >= sd->pages || width == 0u || height == 0u || width > REDSPINE_PDFIUM_MAX_DIM ||
        height > REDSPINE_PDFIUM_MAX_DIM ||
        (uint64_t)width * (uint64_t)height > (uint64_t)REDSPINE_PDFIUM_MAX_PIXELS ||
        (uint64_t)width * (uint64_t)height * 4u != out_len) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render rejected: invalid args page=%u w=%u h=%u len=%llu",
            page_index, width, height, (unsigned long long)out_len);
        return 0u;
    }
    void *page = g_api.LoadPage(sd->doc, (int)page_index);
    if (page == NULL) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render failed: LoadPage null page=%u", page_index);
        return 0u;
    }
    void *bitmap = g_api.Bitmap_CreateEx((int)width, (int)height, FPDFBitmap_BGRA, out, (int)(width * 4u));
    if (bitmap == NULL) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render failed: bitmap alloc page=%u w=%u h=%u", page_index, width, height);
        g_api.ClosePage(page);
        return 0u;
    }
    g_api.Bitmap_FillRect(bitmap, 0, 0, (int)width, (int)height, 0xFFFFFFFFu);
    g_api.RenderPageBitmap(bitmap, page, 0, 0, (int)width, (int)height, 0, FPDF_ANNOT);
    g_api.Bitmap_Destroy(bitmap);
    g_api.ClosePage(page);
    size_t px = (size_t)width * (size_t)height;
    for (size_t i = 0u; i < px; i++) {
        uint8_t b = out[i * 4u + 0u];
        uint8_t g = out[i * 4u + 1u];
        uint8_t r = out[i * 4u + 2u];
        out[i * 4u + 0u] = r;
        out[i * 4u + 1u] = g;
        out[i * 4u + 2u] = b;
        out[i * 4u + 3u] = 0xFFu;
    }
    return 1u;
}

uint64_t redspine_pdfium_toc(void *handle, uint8_t *out, uint64_t out_len) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL || sd->doc == NULL) return 0u;
    ByteBuf b = {NULL, 0u, 0u, false};
    bb_u8(&b, (uint8_t)REDSPINE_PDFIUM_TOC_MAGIC0);
    bb_u8(&b, (uint8_t)REDSPINE_PDFIUM_TOC_MAGIC1);
    bb_u8(&b, (uint8_t)REDSPINE_PDFIUM_TOC_MAGIC2);
    bb_u8(&b, (uint8_t)REDSPINE_PDFIUM_TOC_MAGIC3);
    bb_u32(&b, REDSPINE_PDFIUM_TOC_VERSION);
    bb_u32(&b, 0u);
    uint32_t count = 0u;
    void *first = g_api.Bookmark_GetFirstChild(sd->doc, NULL);
    if (first != NULL) collect_bookmarks(sd->doc, first, 0u, sd->pages, &b, &count);
    if (!b.failed && b.len >= 12u) {
        patch_u32_le(b.data + 8u, count);
    }
    if (b.failed) {
        free(b.data);
        return 0u;
    }
    uint64_t needed = (uint64_t)b.len;
    if (out != NULL && out_len >= needed) memcpy(out, b.data, (size_t)needed);
    free(b.data);
    return needed;
}

uint64_t redspine_pdfium_page_text(void *handle, uint32_t page_index, uint8_t *out, uint64_t out_len) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL || sd->doc == NULL || page_index >= sd->pages) return 0u;
    void *page = g_api.LoadPage(sd->doc, (int)page_index);
    if (page == NULL) return 0u;
    void *tp = g_api.Text_LoadPage(page);
    if (tp == NULL) {
        g_api.ClosePage(page);
        return 0u;
    }
    int raw_count = g_api.Text_CountChars(tp);
    uint32_t count = raw_count > 0 ? (uint32_t)raw_count : 0u;
    if (count > REDSPINE_PDFIUM_MAX_PAGE_CHARS) count = REDSPINE_PDFIUM_MAX_PAGE_CHARS;
    ByteBuf b = {NULL, 0u, 0u, false};
    for (uint32_t i = 0u; i < count && !b.failed; i++) {
        uint32_t cp = (uint32_t)g_api.Text_GetUnicode(tp, (int)i);
        if (cp == 0u) continue;
        if (cp == 0x0Du || cp == 0x0Au) {
            if (b.len == 0u || b.data[b.len - 1u] != (uint8_t)'\n') bb_u8(&b, (uint8_t)'\n');
            continue;
        }
        if (cp == 0x09u) {
            bb_u8(&b, (uint8_t)' ');
            continue;
        }
        if (cp < 0x20u) continue;
        if (cp >= 0xD800u && cp <= 0xDBFFu && i + 1u < count) {
            uint32_t lo = (uint32_t)g_api.Text_GetUnicode(tp, (int)(i + 1u));
            if (lo >= 0xDC00u && lo <= 0xDFFFu) {
                cp = 0x10000u + ((cp - 0xD800u) << 10) + (lo - 0xDC00u);
                i += 1u;
            } else {
                continue;
            }
        }
        if (cp >= 0xDC00u && cp <= 0xDFFFu) continue;
        bb_put_utf8(&b, cp);
    }
    g_api.Text_ClosePage(tp);
    g_api.ClosePage(page);
    if (b.failed) {
        free(b.data);
        return 0u;
    }
    uint64_t needed = (uint64_t)b.len;
    if (out != NULL && out_len >= needed) memcpy(out, b.data, (size_t)needed);
    free(b.data);
    return needed;
}

uint64_t redspine_pdfium_render_view(
    void *handle, uint32_t page_index, uint32_t zoom_per_mille, uint32_t pan_x_permille,
    uint32_t pan_y_permille, uint32_t width, uint32_t height, uint8_t *out, uint64_t out_len) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL || sd->doc == NULL || out == NULL || page_index >= sd->pages ||
        width == 0u || height == 0u || width > REDSPINE_PDFIUM_MAX_DIM ||
        height > REDSPINE_PDFIUM_MAX_DIM ||
        (uint64_t)width * (uint64_t)height > (uint64_t)REDSPINE_PDFIUM_MAX_PIXELS ||
        (uint64_t)width * (uint64_t)height * 4u != out_len) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render_view rejected: invalid args page=%u w=%u h=%u len=%llu",
            page_index, width, height, (unsigned long long)out_len);
        return 0u;
    }
    if (zoom_per_mille < 1000u) zoom_per_mille = 1000u;
    if (zoom_per_mille > 4000u) zoom_per_mille = 4000u;
    if (pan_x_permille > 1000u) pan_x_permille = 1000u;
    if (pan_y_permille > 1000u) pan_y_permille = 1000u;
    void *page = g_api.LoadPage(sd->doc, (int)page_index);
    if (page == NULL) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render_view failed: LoadPage null page=%u", page_index);
        return 0u;
    }
    double pw = (double)g_api.GetPageWidthF(page);
    double ph = (double)g_api.GetPageHeightF(page);
    if (!(pw > 0.0) || !(ph > 0.0) || !isfinite(pw) || !isfinite(ph)) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render_view failed: invalid page size page=%u", page_index);
        g_api.ClosePage(page);
        return 0u;
    }
    double zoom = (double)zoom_per_mille / 1000.0;
    double win_w = pw / zoom;
    double win_h = ph / zoom;
    double free_x = pw - win_w;
    double free_y = ph - win_h;
    if (free_x < 0.0) free_x = 0.0;
    if (free_y < 0.0) free_y = 0.0;
    double x0 = free_x * ((double)pan_x_permille / 1000.0);
    double y0 = free_y * ((double)pan_y_permille / 1000.0);
    double sx = (double)width / win_w;
    double sy = (double)height / win_h;
    if (!isfinite(x0) || !isfinite(y0) || !isfinite(sx) || !isfinite(sy) || sx <= 0.0 || sy <= 0.0) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render_view failed: invalid matrix page=%u", page_index);
        g_api.ClosePage(page);
        return 0u;
    }
    /* PDFium page space is top-left origin with y growing downward in device rendering;
     * crop the page window [x0,x0+win_w] x [y0,y0+win_h] into the bitmap. */
    FsMatrix matrix;
    matrix.a = (float)sx;
    matrix.b = 0.0f;
    matrix.c = 0.0f;
    matrix.d = (float)sy;
    matrix.e = (float)(-x0 * sx);
    matrix.f = (float)(-y0 * sy);
    FsRectF clip;
    clip.left = 0.0f;
    clip.top = 0.0f;
    clip.right = (float)width;
    clip.bottom = (float)height;
    void *bitmap = g_api.Bitmap_CreateEx((int)width, (int)height, FPDFBitmap_BGRA, out, (int)(width * 4u));
    if (bitmap == NULL) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render_view failed: bitmap alloc page=%u w=%u h=%u", page_index, width, height);
        g_api.ClosePage(page);
        return 0u;
    }
    g_api.Bitmap_FillRect(bitmap, 0, 0, (int)width, (int)height, 0xFFFFFFFFu);
    g_api.RenderPageBitmapWithMatrix(bitmap, page, &matrix, &clip, FPDF_ANNOT);
    g_api.Bitmap_Destroy(bitmap);
    g_api.ClosePage(page);
    size_t px = (size_t)width * (size_t)height;
    for (size_t i = 0u; i < px; i++) {
        uint8_t b = out[i * 4u + 0u];
        uint8_t g = out[i * 4u + 1u];
        uint8_t r = out[i * 4u + 2u];
        out[i * 4u + 0u] = r;
        out[i * 4u + 1u] = g;
        out[i * 4u + 2u] = b;
        out[i * 4u + 3u] = 0xFFu;
    }
    return 1u;
}

void redspine_pdfium_close(void *handle) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL) return;
    if (sd->doc != NULL && g_api_state == 1) {
        g_api.CloseDocument(sd->doc);
    }
    free(sd->bytes);
    free(sd);
}

typedef struct PdfRenderJob {
    int used, done, ok, cancel;
    pthread_t th;
    uint64_t id;
    void *doc;
    uint32_t page, zoom, px, py, w, h;
    uint8_t *rgba;
    size_t len;
} PdfRenderJob;
static pthread_mutex_t g_rjobs_mu = PTHREAD_MUTEX_INITIALIZER;
static PdfRenderJob g_rjobs[4];
static uint64_t g_rjob_seq = 1u;

static void *pdf_render_worker(void *arg) {
    PdfRenderJob *j = (PdfRenderJob *)arg;
    if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) != 0) return NULL;
    size_t len = (size_t)j->w * (size_t)j->h * 4u;
    uint8_t *buf = (uint8_t *)malloc(len);
    if (buf == NULL) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render failed: allocation job=%llu page=%u bytes=%zu",
            (unsigned long long)j->id, j->page, len);
        pthread_mutex_lock(&g_rjobs_mu);
        j->done = 1;
        pthread_mutex_unlock(&g_rjobs_mu);
        return NULL;
    }
    uint64_t ok = redspine_pdfium_render_view(j->doc, j->page, j->zoom, j->px, j->py, j->w, j->h, buf, (uint64_t)len);
    if (ok == 0u && __atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "render failed job=%llu page=%u w=%u h=%u",
            (unsigned long long)j->id, j->page, j->w, j->h);
    }
    pthread_mutex_lock(&g_rjobs_mu);
    if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0 && ok != 0u) { j->rgba = buf; j->len = len; j->ok = 1; }
    else free(buf);
    j->done = 1;
    pthread_mutex_unlock(&g_rjobs_mu);
    return NULL;
}

uint64_t redspine_pdfium_async_render_start(void *doc, uint32_t page, uint32_t zoom, uint32_t px, uint32_t py, uint32_t w, uint32_t h) {
    if (doc == NULL || w == 0u || h == 0u) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async render rejected: invalid args page=%u w=%u h=%u", page, w, h);
        return 0u;
    }
    pthread_mutex_lock(&g_rjobs_mu);
    PdfRenderJob *j = NULL;
    for (int i = 0; i < 4; i++) if (!g_rjobs[i].used) { j = &g_rjobs[i]; break; }
    if (j == NULL) {
        pthread_mutex_unlock(&g_rjobs_mu);
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async render rejected: job queue full page=%u", page);
        return 0u;
    }
    memset(j, 0, sizeof(*j));
    j->used = 1; j->id = g_rjob_seq++; j->doc = doc; j->page = page; j->zoom = zoom; j->px = px; j->py = py; j->w = w; j->h = h;
    if (pthread_create(&j->th, NULL, pdf_render_worker, j) != 0) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async render failed: worker spawn job=%llu page=%u",
            (unsigned long long)j->id, page);
        memset(j, 0, sizeof(*j));
        pthread_mutex_unlock(&g_rjobs_mu);
        return 0u;
    }
    uint64_t id = j->id;
    pthread_mutex_unlock(&g_rjobs_mu);
    return id;
}
int32_t redspine_pdfium_async_render_poll(uint64_t id) {
    int32_t r = -1;
    pthread_mutex_lock(&g_rjobs_mu);
    for (int i = 0; i < 4; i++) if (g_rjobs[i].used && g_rjobs[i].id == id) {
        r = g_rjobs[i].done ? (g_rjobs[i].ok ? 1 : -1) : 0; break;
    }
    pthread_mutex_unlock(&g_rjobs_mu);
    return r;
}
uint64_t redspine_pdfium_async_render_copy(uint64_t id, uint8_t *out, uint64_t cap) {
    uint64_t n = 0u;
    pthread_mutex_lock(&g_rjobs_mu);
    for (int i = 0; i < 4; i++) if (g_rjobs[i].used && g_rjobs[i].id == id && g_rjobs[i].done && g_rjobs[i].ok && cap >= g_rjobs[i].len) {
        memcpy(out, g_rjobs[i].rgba, g_rjobs[i].len); n = g_rjobs[i].len; break;
    }
    pthread_mutex_unlock(&g_rjobs_mu);
    return n;
}
void redspine_pdfium_async_render_cancel_wait(uint64_t id) {
    pthread_t th; int found = 0;
    pthread_mutex_lock(&g_rjobs_mu);
    for (int i = 0; i < 4; i++) if (g_rjobs[i].used && g_rjobs[i].id == id) { __atomic_store_n(&g_rjobs[i].cancel, 1, __ATOMIC_RELEASE); th = g_rjobs[i].th; found = 1; break; }
    pthread_mutex_unlock(&g_rjobs_mu);
    if (found) pthread_join(th, NULL);
}
void redspine_pdfium_async_render_release(uint64_t id) {
    pthread_t th; int found = 0; uint8_t *rgba = NULL;
    pthread_mutex_lock(&g_rjobs_mu);
    for (int i = 0; i < 4; i++) if (g_rjobs[i].used && g_rjobs[i].id == id) { __atomic_store_n(&g_rjobs[i].cancel, 1, __ATOMIC_RELEASE); th = g_rjobs[i].th; found = 1; break; }
    pthread_mutex_unlock(&g_rjobs_mu);
    if (!found) return;
    pthread_join(th, NULL);
    pthread_mutex_lock(&g_rjobs_mu);
    for (int i = 0; i < 4; i++) if (g_rjobs[i].used && g_rjobs[i].id == id) { rgba = g_rjobs[i].rgba; memset(&g_rjobs[i], 0, sizeof(g_rjobs[i])); break; }
    pthread_mutex_unlock(&g_rjobs_mu);
    free(rgba);
}

typedef struct PdfOpenJob {
    int used, done, ok, cancel;
    pthread_t th;
    uint64_t id;
    char *path;
    void *doc;
} PdfOpenJob;
static pthread_mutex_t g_ojobs_mu = PTHREAD_MUTEX_INITIALIZER;
static PdfOpenJob g_ojobs[2];
static uint64_t g_ojob_seq = 1u;

static void *pdf_open_worker(void *arg) {
    PdfOpenJob *j = (PdfOpenJob *)arg;
    void *doc = NULL;
    if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0 && j->path != NULL) {
        FILE *f = fopen(j->path, "rb");
        if (f != NULL) {
            if (fseek(f, 0, SEEK_END) == 0) {
                long sz = ftell(f);
                if (sz > 0 && (uint64_t)sz <= REDSPINE_PDFIUM_MAX_FILE_BYTES) {
                    rewind(f);
                    uint8_t *data = (uint8_t *)malloc((size_t)sz);
                    if (data != NULL) {
                        if (fread(data, 1u, (size_t)sz, f) == (size_t)sz && __atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
                            doc = redspine_pdfium_open_owned(data, (uint64_t)sz);
                        } else {
                            if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
                                __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
                                    "async open failed: read job=%llu path=%s",
                                    (unsigned long long)j->id, j->path);
                            }
                            free(data);
                        }
                    } else if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
                        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
                            "async open failed: allocation job=%llu bytes=%ld",
                            (unsigned long long)j->id, sz);
                    }
                } else if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
                    __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
                        "async open failed: invalid size job=%llu bytes=%ld path=%s",
                        (unsigned long long)j->id, sz, j->path);
                }
            } else if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
                __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
                    "async open failed: seek job=%llu path=%s",
                    (unsigned long long)j->id, j->path);
            }
            fclose(f);
        } else if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
            __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
                "async open failed: fopen job=%llu path=%s",
                (unsigned long long)j->id, j->path);
        }
    }
    pthread_mutex_lock(&g_ojobs_mu);
    j->doc = doc; j->ok = doc != NULL ? 1 : 0; j->done = 1;
    pthread_mutex_unlock(&g_ojobs_mu);
    return NULL;
}

uint64_t redspine_pdfium_async_open_path(const uint8_t *path, uint64_t len) {
    if (path == NULL || len == 0u || len > 4000u) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async open rejected: invalid path len=%llu", (unsigned long long)len);
        return 0u;
    }
    pthread_mutex_lock(&g_ojobs_mu);
    PdfOpenJob *j = NULL;
    for (int i = 0; i < 2; i++) if (!g_ojobs[i].used) { j = &g_ojobs[i]; break; }
    if (j == NULL) {
        pthread_mutex_unlock(&g_ojobs_mu);
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async open rejected: job queue full");
        return 0u;
    }
    memset(j, 0, sizeof(*j));
    j->path = (char *)malloc((size_t)len + 1u);
    if (j->path == NULL) {
        pthread_mutex_unlock(&g_ojobs_mu);
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async open failed: path allocation len=%llu", (unsigned long long)len);
        return 0u;
    }
    memcpy(j->path, path, (size_t)len); j->path[len] = '\0';
    j->used = 1; j->id = g_ojob_seq++;
    if (pthread_create(&j->th, NULL, pdf_open_worker, j) != 0) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async open failed: worker spawn job=%llu path=%s",
            (unsigned long long)j->id, j->path);
        free(j->path); memset(j, 0, sizeof(*j));
        pthread_mutex_unlock(&g_ojobs_mu);
        return 0u;
    }
    uint64_t id = j->id;
    pthread_mutex_unlock(&g_ojobs_mu);
    return id;
}

void *redspine_pdfium_async_open_poll(uint64_t id, int32_t *out_status) {
    if (out_status) *out_status = -1;
    pthread_t th; int found = 0; int done = 0; int ok = 0; void *doc = NULL;
    pthread_mutex_lock(&g_ojobs_mu);
    for (int i = 0; i < 2; i++) if (g_ojobs[i].used && g_ojobs[i].id == id) {
        done = g_ojobs[i].done; ok = g_ojobs[i].ok; th = g_ojobs[i].th; found = 1; break;
    }
    pthread_mutex_unlock(&g_ojobs_mu);
    if (!found) return NULL;
    if (!done) { if (out_status) *out_status = 0; return NULL; }
    pthread_join(th, NULL);
    pthread_mutex_lock(&g_ojobs_mu);
    for (int i = 0; i < 2; i++) if (g_ojobs[i].used && g_ojobs[i].id == id) {
        doc = g_ojobs[i].doc; free(g_ojobs[i].path); memset(&g_ojobs[i], 0, sizeof(g_ojobs[i])); break;
    }
    pthread_mutex_unlock(&g_ojobs_mu);
    if (out_status) *out_status = ok ? 1 : -1;
    return ok ? doc : NULL;
}

void redspine_pdfium_async_open_cancel_wait(uint64_t id) {
    pthread_t th; int found = 0;
    pthread_mutex_lock(&g_ojobs_mu);
    for (int i = 0; i < 2; i++) if (g_ojobs[i].used && g_ojobs[i].id == id) { __atomic_store_n(&g_ojobs[i].cancel, 1, __ATOMIC_RELEASE); th = g_ojobs[i].th; found = 1; break; }
    pthread_mutex_unlock(&g_ojobs_mu);
    if (found) {
        pthread_join(th, NULL);
        void *leaked_doc = NULL;
        pthread_mutex_lock(&g_ojobs_mu);
        for (int i = 0; i < 2; i++) if (g_ojobs[i].used && g_ojobs[i].id == id) {
            leaked_doc = g_ojobs[i].doc;
            free(g_ojobs[i].path);
            memset(&g_ojobs[i], 0, sizeof(g_ojobs[i]));
            break;
        }
        pthread_mutex_unlock(&g_ojobs_mu);
        if (leaked_doc != NULL) redspine_pdfium_close(leaked_doc);
    }
}

typedef struct PdfContentJob {
    int used, done, ok, cancel;
    pthread_t th;
    uint64_t id;
    void *doc;
    uint32_t pages;
    uint8_t *buf;
    size_t len;
} PdfContentJob;
static pthread_mutex_t g_cjobs_mu = PTHREAD_MUTEX_INITIALIZER;
static PdfContentJob g_cjobs[2];
static uint64_t g_cjob_seq = 1u;

static int cj_u32(uint8_t **buf, size_t *len, size_t *cap, uint32_t v) {
    if (*len + 4u > *cap) {
        size_t nc = *cap == 0u ? 1024u : *cap * 2u;
        while (nc < *len + 4u) nc *= 2u;
        uint8_t *nb = (uint8_t *)realloc(*buf, nc);
        if (nb == NULL) return 0;
        *buf = nb; *cap = nc;
    }
    (*buf)[(*len)++] = (uint8_t)(v & 0xFFu); (*buf)[(*len)++] = (uint8_t)((v >> 8) & 0xFFu);
    (*buf)[(*len)++] = (uint8_t)((v >> 16) & 0xFFu); (*buf)[(*len)++] = (uint8_t)((v >> 24) & 0xFFu);
    return 1;
}
static int cj_bytes(uint8_t **buf, size_t *len, size_t *cap, const uint8_t *src, size_t n) {
    if (n == 0u) return 1;
    if (*len + n > *cap) {
        size_t nc = *cap == 0u ? 1024u : *cap * 2u;
        while (nc < *len + n) nc *= 2u;
        uint8_t *nb = (uint8_t *)realloc(*buf, nc);
        if (nb == NULL) return 0;
        *buf = nb; *cap = nc;
    }
    memcpy(*buf + *len, src, n); *len += n; return 1;
}

static void *pdf_content_worker(void *arg) {
    PdfContentJob *j = (PdfContentJob *)arg;
    uint8_t *buf = NULL; size_t len = 0u, cap = 0u;
    int ok = 1;
    uint64_t toc_need = redspine_pdfium_toc(j->doc, NULL, 0u);
    uint8_t *toc = NULL; uint32_t toc_len = 0u;
    if (toc_need > 0u && toc_need <= 1048576u) {
        toc = (uint8_t *)malloc((size_t)toc_need);
        if (toc != NULL) {
            uint64_t got = redspine_pdfium_toc(j->doc, toc, toc_need);
            if (got > 0u && got <= toc_need) toc_len = (uint32_t)got;
            else { free(toc); toc = NULL; }
        }
    }
    if (!cj_u32(&buf, &len, &cap, toc_len)) ok = 0;
    if (ok && toc_len > 0u && !cj_bytes(&buf, &len, &cap, toc, toc_len)) ok = 0;
    free(toc);
    for (uint32_t p = 0u; ok && p < j->pages; p++) {
        if (__atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) != 0) { ok = 0; break; }
        uint64_t need = redspine_pdfium_page_text(j->doc, p, NULL, 0u);
        uint32_t tlen = 0u; uint8_t *tb = NULL;
        if (need > 0u && need <= 1048576u) {
            tb = (uint8_t *)malloc((size_t)need);
            if (tb != NULL) {
                uint64_t got = redspine_pdfium_page_text(j->doc, p, tb, need);
                if (got > 0u && got <= need) tlen = (uint32_t)got;
            }
        }
        if (!cj_u32(&buf, &len, &cap, tlen)) ok = 0;
        if (ok && tlen > 0u && !cj_bytes(&buf, &len, &cap, tb, tlen)) ok = 0;
        free(tb);
    }
    if (!ok && __atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "content failed job=%llu pages=%u", (unsigned long long)j->id, j->pages);
    }
    pthread_mutex_lock(&g_cjobs_mu);
    if (ok && __atomic_load_n(&j->cancel, __ATOMIC_ACQUIRE) == 0) { j->buf = buf; j->len = len; j->ok = 1; }
    else free(buf);
    j->done = 1;
    pthread_mutex_unlock(&g_cjobs_mu);
    return NULL;
}

uint64_t redspine_pdfium_async_content_start(void *doc, uint32_t pages) {
    if (doc == NULL || pages == 0u) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async content rejected: invalid args pages=%u", pages);
        return 0u;
    }
    pthread_mutex_lock(&g_cjobs_mu);
    PdfContentJob *j = NULL;
    for (int i = 0; i < 2; i++) if (!g_cjobs[i].used) { j = &g_cjobs[i]; break; }
    if (j == NULL) {
        pthread_mutex_unlock(&g_cjobs_mu);
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async content rejected: job queue full pages=%u", pages);
        return 0u;
    }
    memset(j, 0, sizeof(*j)); j->used = 1; j->id = g_cjob_seq++; j->doc = doc; j->pages = pages;
    if (pthread_create(&j->th, NULL, pdf_content_worker, j) != 0) {
        __android_log_print(ANDROID_LOG_WARN, REDSPINE_PDF_LOG_TAG,
            "async content failed: worker spawn job=%llu pages=%u",
            (unsigned long long)j->id, pages);
        memset(j, 0, sizeof(*j));
        pthread_mutex_unlock(&g_cjobs_mu);
        return 0u;
    }
    uint64_t id = j->id;
    pthread_mutex_unlock(&g_cjobs_mu);
    return id;
}
int32_t redspine_pdfium_async_content_poll(uint64_t id) {
    int32_t r = -1;
    pthread_mutex_lock(&g_cjobs_mu);
    for (int i = 0; i < 2; i++) if (g_cjobs[i].used && g_cjobs[i].id == id) { r = g_cjobs[i].done ? (g_cjobs[i].ok ? 1 : -1) : 0; break; }
    pthread_mutex_unlock(&g_cjobs_mu);
    return r;
}
uint64_t redspine_pdfium_async_content_len(uint64_t id) {
    uint64_t n = 0u;
    pthread_mutex_lock(&g_cjobs_mu);
    for (int i = 0; i < 2; i++) if (g_cjobs[i].used && g_cjobs[i].id == id && g_cjobs[i].done && g_cjobs[i].ok) n = (uint64_t)g_cjobs[i].len;
    pthread_mutex_unlock(&g_cjobs_mu);
    return n;
}
uint64_t redspine_pdfium_async_content_copy(uint64_t id, uint8_t *out, uint64_t cap) {
    uint64_t n = 0u;
    pthread_mutex_lock(&g_cjobs_mu);
    for (int i = 0; i < 2; i++) if (g_cjobs[i].used && g_cjobs[i].id == id && g_cjobs[i].done && g_cjobs[i].ok && cap >= (uint64_t)g_cjobs[i].len) {
        memcpy(out, g_cjobs[i].buf, g_cjobs[i].len); n = (uint64_t)g_cjobs[i].len; break;
    }
    pthread_mutex_unlock(&g_cjobs_mu);
    return n;
}
void redspine_pdfium_async_content_release(uint64_t id) {
    pthread_t th; int found = 0; uint8_t *buf = NULL;
    pthread_mutex_lock(&g_cjobs_mu);
    for (int i = 0; i < 2; i++) if (g_cjobs[i].used && g_cjobs[i].id == id) { __atomic_store_n(&g_cjobs[i].cancel, 1, __ATOMIC_RELEASE); th = g_cjobs[i].th; found = 1; break; }
    pthread_mutex_unlock(&g_cjobs_mu);
    if (!found) return;
    pthread_join(th, NULL);
    pthread_mutex_lock(&g_cjobs_mu);
    for (int i = 0; i < 2; i++) if (g_cjobs[i].used && g_cjobs[i].id == id) { buf = g_cjobs[i].buf; memset(&g_cjobs[i], 0, sizeof(g_cjobs[i])); break; }
    pthread_mutex_unlock(&g_cjobs_mu);
    free(buf);
}
void redspine_pdfium_async_content_cancel_wait(uint64_t id) { redspine_pdfium_async_content_release(id); }
