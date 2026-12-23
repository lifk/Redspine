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
} PdfApi;

typedef struct ShimDoc {
    void *doc;
    uint8_t *bytes;
    size_t len;
    uint32_t pages;
} ShimDoc;

static pthread_mutex_t g_api_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_api_state = 0; /* 0 uninitialized, 1 ready, -1 failed */
static void *g_api_lib = NULL;
static PdfApi g_api;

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

void redspine_pdfium_close(void *handle) {
    ShimDoc *sd = (ShimDoc *)handle;
    if (sd == NULL) return;
    if (sd->doc != NULL && g_api_state == 1) {
        g_api.CloseDocument(sd->doc);
    }
    free(sd->bytes);
    free(sd);
}
