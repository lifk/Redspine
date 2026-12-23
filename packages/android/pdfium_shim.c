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
#include <dlfcn.h>
#include <limits.h>
#include <math.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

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
        if (!resolve_symbol(lib, name, &g_api.field, sizeof(g_api.field))) return false; \
    } while (0)

static bool load_api_locked(void) {
    const char *override = getenv("REDSPINE_PDFIUM_LIB");
    const char *path = (override != NULL && override[0] != '\0') ? override : "libpdfium.so";
    void *lib = dlopen(path, RTLD_NOW | RTLD_LOCAL);
    if (lib == NULL) return false;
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

void *redspine_pdfium_open(const uint8_t *data, uint64_t len) {
    if (data == NULL || len == 0u || len > REDSPINE_PDFIUM_MAX_FILE_BYTES || len > (uint64_t)INT_MAX) {
        return NULL;
    }
    if (!ensure_api()) return NULL;
    ShimDoc *sd = calloc(1u, sizeof(*sd));
    if (sd == NULL) return NULL;
    sd->bytes = malloc((size_t)len);
    if (sd->bytes == NULL) {
        free(sd);
        return NULL;
    }
    memcpy(sd->bytes, data, (size_t)len);
    sd->len = (size_t)len;
    sd->doc = g_api.LoadMemDocument(sd->bytes, (int)len, NULL);
    if (sd->doc == NULL) {
        free(sd->bytes);
        free(sd);
        return NULL;
    }
    int pages = g_api.GetPageCount(sd->doc);
    if (pages <= 0) {
        g_api.CloseDocument(sd->doc);
        free(sd->bytes);
        free(sd);
        return NULL;
    }
    sd->pages = (uint32_t)pages;
    return sd;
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
        return 0u;
    }
    void *page = g_api.LoadPage(sd->doc, (int)page_index);
    if (page == NULL) return 0u;
    void *bitmap = g_api.Bitmap_CreateEx((int)width, (int)height, FPDFBitmap_BGRA, out, (int)(width * 4u));
    if (bitmap == NULL) {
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
        return 0u;
    }
    if (zoom_per_mille < 1000u) zoom_per_mille = 1000u;
    if (zoom_per_mille > 4000u) zoom_per_mille = 4000u;
    if (pan_x_permille > 1000u) pan_x_permille = 1000u;
    if (pan_y_permille > 1000u) pan_y_permille = 1000u;
    void *page = g_api.LoadPage(sd->doc, (int)page_index);
    if (page == NULL) return 0u;
    double pw = (double)g_api.GetPageWidthF(page);
    double ph = (double)g_api.GetPageHeightF(page);
    if (!(pw > 0.0) || !(ph > 0.0) || !isfinite(pw) || !isfinite(ph)) {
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
