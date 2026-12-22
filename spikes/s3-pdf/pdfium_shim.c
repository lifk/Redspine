/* Sanguine S3 PDFium C shim.
 *
 * Exposes an open-document handle, page count, page size and RGBA page rendering over
 * a narrow C ABI for Blood FFI. libpdfium.so is loaded at runtime with dlopen because
 * Blood v0.0.19 requires native library paths to stay inside the package (and rejects
 * symlinks); set SPIKE_PDFIUM_LIB to override the default prebuilt location. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <stdatomic.h>
#include <dlfcn.h>
#include "fpdfview.h"

#define S3_OK 0
#define S3_ERR_INVALID_ARG -1
#define S3_ERR_LOAD -2
#define S3_ERR_PAGE -3
#define S3_ERR_SIZE -4
#define S3_ERR_RENDER -5
#define S3_ERR_PARAM -6
#define S3_ERR_LIBRARY 100

#define S3_MAX_DIM 16384

static void (*p_InitLibrary)(void);
static FPDF_DOCUMENT (*p_LoadMemDocument64)(const void *, size_t, FPDF_BYTESTRING);
static void (*p_CloseDocument)(FPDF_DOCUMENT);
static unsigned long (*p_GetLastError)(void);
static int (*p_GetPageCount)(FPDF_DOCUMENT);
static FPDF_PAGE (*p_LoadPage)(FPDF_DOCUMENT, int);
static float (*p_GetPageWidthF)(FPDF_PAGE);
static float (*p_GetPageHeightF)(FPDF_PAGE);
static void (*p_ClosePage)(FPDF_PAGE);
static FPDF_BITMAP (*p_Bitmap_CreateEx)(int, int, int, void *, int);
static FPDF_BOOL (*p_Bitmap_FillRect)(FPDF_BITMAP, int, int, int, int, FPDF_DWORD);
static void (*p_RenderPageBitmap)(FPDF_BITMAP, FPDF_PAGE, int, int, int, int, int, int);
static void (*p_Bitmap_Destroy)(FPDF_BITMAP);

static atomic_flag s3_lock = ATOMIC_FLAG_INIT;
static int s3_initialized = 0;
static void *s3_lib = NULL;

typedef struct { FPDF_DOCUMENT doc; uint8_t *bytes; } s3_doc;

static int s3_try_symbols(void *lib) {
    *(void **)(&p_InitLibrary) = dlsym(lib, "FPDF_InitLibrary");
    *(void **)(&p_LoadMemDocument64) = dlsym(lib, "FPDF_LoadMemDocument64");
    *(void **)(&p_CloseDocument) = dlsym(lib, "FPDF_CloseDocument");
    *(void **)(&p_GetLastError) = dlsym(lib, "FPDF_GetLastError");
    *(void **)(&p_GetPageCount) = dlsym(lib, "FPDF_GetPageCount");
    *(void **)(&p_LoadPage) = dlsym(lib, "FPDF_LoadPage");
    *(void **)(&p_GetPageWidthF) = dlsym(lib, "FPDF_GetPageWidthF");
    *(void **)(&p_GetPageHeightF) = dlsym(lib, "FPDF_GetPageHeightF");
    *(void **)(&p_ClosePage) = dlsym(lib, "FPDF_ClosePage");
    *(void **)(&p_Bitmap_CreateEx) = dlsym(lib, "FPDFBitmap_CreateEx");
    *(void **)(&p_Bitmap_FillRect) = dlsym(lib, "FPDFBitmap_FillRect");
    *(void **)(&p_RenderPageBitmap) = dlsym(lib, "FPDF_RenderPageBitmap");
    *(void **)(&p_Bitmap_Destroy) = dlsym(lib, "FPDFBitmap_Destroy");
    /* FPDF_GetPageWidthF/HeightF return float; calling through an int-return pointer is UB. */
    return p_InitLibrary && p_LoadMemDocument64 && p_CloseDocument && p_GetLastError &&
           p_GetPageCount && p_LoadPage && p_GetPageWidthF && p_GetPageHeightF &&
           p_ClosePage && p_Bitmap_CreateEx && p_Bitmap_FillRect &&
           p_RenderPageBitmap && p_Bitmap_Destroy;
}

static int s3_ensure_lib(void) {
    if (__atomic_load_n(&s3_lib, __ATOMIC_ACQUIRE)) return 1;
    while (atomic_flag_test_and_set_explicit(&s3_lock, memory_order_acquire)) {}
    if (!s3_lib) {
        const char *env = getenv("SPIKE_PDFIUM_LIB");
        const char *candidates[4];
        int n = 0;
        if (env && env[0]) candidates[n++] = env;
        candidates[n++] = "/tmp/opencode/pdfium-test/linux-x64/lib/libpdfium.so";
        candidates[n++] = "lib/libpdfium.so";
        candidates[n++] = "libpdfium.so";
        for (int i = 0; i < n && !s3_lib; i++) {
            void *lib = dlopen(candidates[i], RTLD_NOW | RTLD_LOCAL);
            if (!lib) continue;
            if (!s3_try_symbols(lib)) {
                dlclose(lib);
                continue;
            }
            s3_lib = lib;
        }
    }
    if (s3_lib && !s3_initialized) {
        p_InitLibrary();
        s3_initialized = 1;
    }
    int ok = s3_lib != NULL;
    atomic_flag_clear_explicit(&s3_lock, memory_order_release);
    return ok;
}

static int s3_rotation_steps(int32_t degrees) {
    switch (degrees) {
        case 0: return 0;
        case 90: return 1;
        case 180: return 2;
        case 270: return 3;
        default: return -1;
    }
}

static int s3_scale_ok(double scale) {
    return scale > 0.0 && scale <= 64.0 && scale == scale;
}

static double s3_ceil_px(double v) {
    int64_t iv = (int64_t)v;
    double d = (double)iv;
    if (d < v - 1e-9) d += 1.0;
    if (d < 1.0) d = 1.0;
    return d;
}

void *s3_pdfium_open(const uint8_t *data, size_t len, int32_t *out_err) {
    if (out_err) *out_err = 0;
    if (!data || len == 0) {
        if (out_err) *out_err = S3_ERR_INVALID_ARG;
        return NULL;
    }
    if (len > (size_t)INT32_MAX) {
        if (out_err) *out_err = S3_ERR_SIZE;
        return NULL;
    }
    if (!s3_ensure_lib()) {
        if (out_err) *out_err = S3_ERR_LIBRARY;
        return NULL;
    }
    /* FPDF_LoadMemDocument64 borrows the caller's buffer for the document lifetime.
     * Take a private copy so the Blood slice can be dropped after open. */
    uint8_t *copy = (uint8_t *)malloc(len);
    if (!copy) {
        if (out_err) *out_err = 99;
        return NULL;
    }
    memcpy(copy, data, len);
    FPDF_DOCUMENT doc = p_LoadMemDocument64(copy, len, NULL);
    if (!doc) {
        unsigned long e = p_GetLastError();
        free(copy);
        if (out_err) *out_err = (int32_t)e;
        return NULL;
    }
    s3_doc *h = (s3_doc *)malloc(sizeof(s3_doc));
    if (!h) {
        p_CloseDocument(doc);
        free(copy);
        if (out_err) *out_err = 99;
        return NULL;
    }
    h->doc = doc;
    h->bytes = copy;
    return (void *)h;
}

void s3_pdfium_close(void *doc) {
    if (!doc) return;
    s3_doc *h = (s3_doc *)doc;
    if (s3_lib) p_CloseDocument(h->doc);
    free(h->bytes);
    free(h);
}

int32_t s3_pdfium_page_count(void *doc, int32_t *out_pages, int32_t *out_err) {
    if (out_err) *out_err = 0;
    if (!doc || !out_pages || !s3_lib) {
        if (out_err) *out_err = S3_ERR_INVALID_ARG;
        return S3_ERR_INVALID_ARG;
    }
    int n = p_GetPageCount(((s3_doc *)doc)->doc);
    if (n < 0) {
        if (out_err) *out_err = (int32_t)p_GetLastError();
        return S3_ERR_PAGE;
    }
    *out_pages = (int32_t)n;
    return S3_OK;
}

static int32_t s3_compute_page_size(
    FPDF_DOCUMENT doc,
    int32_t page_index,
    double scale,
    int32_t rotation_deg,
    int32_t *out_w,
    int32_t *out_h,
    int32_t *out_err
) {
    if (out_err) *out_err = 0;
    if (!doc || !out_w || !out_h || page_index < 0 || !s3_lib) {
        if (out_err) *out_err = S3_ERR_INVALID_ARG;
        return S3_ERR_INVALID_ARG;
    }
    int steps = s3_rotation_steps(rotation_deg);
    if (steps < 0 || !s3_scale_ok(scale)) {
        if (out_err) *out_err = S3_ERR_PARAM;
        return S3_ERR_PARAM;
    }
    int count = p_GetPageCount(doc);
    if (count < 0 || page_index >= count) {
        if (out_err) *out_err = FPDF_ERR_PAGE;
        return S3_ERR_PAGE;
    }
    FPDF_PAGE page = p_LoadPage(doc, page_index);
    if (!page) {
        if (out_err) *out_err = (int32_t)p_GetLastError();
        return S3_ERR_PAGE;
    }
    float w = p_GetPageWidthF(page);
    float h = p_GetPageHeightF(page);
    p_ClosePage(page);
    if (!(w > 0.0f) || !(h > 0.0f)) {
        if (out_err) *out_err = S3_ERR_PAGE;
        return S3_ERR_PAGE;
    }
    int swap = (steps == 1 || steps == 3);
    double pw = (double)(swap ? h : w) * scale;
    double ph = (double)(swap ? w : h) * scale;
    if (!(pw >= 1.0) || !(ph >= 1.0) || pw > (double)S3_MAX_DIM || ph > (double)S3_MAX_DIM) {
        if (out_err) *out_err = S3_ERR_SIZE;
        return S3_ERR_SIZE;
    }
    *out_w = (int32_t)s3_ceil_px(pw);
    *out_h = (int32_t)s3_ceil_px(ph);
    return S3_OK;
}

int32_t s3_pdfium_page_size(void *doc, int32_t page_index, double scale, int32_t rotation_deg,
                            int32_t *out_w, int32_t *out_h, int32_t *out_err) {
    if (!doc) {
        if (out_err) *out_err = S3_ERR_INVALID_ARG;
        return S3_ERR_INVALID_ARG;
    }
    return s3_compute_page_size(((s3_doc *)doc)->doc, page_index, scale, rotation_deg,
                                out_w, out_h, out_err);
}

int32_t s3_pdfium_render_page(void *doc, int32_t page_index, double scale, int32_t rotation_deg,
                              uint8_t *out_rgba, size_t out_cap,
                              int32_t *out_w, int32_t *out_h, int32_t *out_err) {
    if (out_err) *out_err = 0;
    if (!doc) {
        if (out_err) *out_err = S3_ERR_INVALID_ARG;
        return S3_ERR_INVALID_ARG;
    }
    s3_doc *dh = (s3_doc *)doc;
    int32_t w = 0, h = 0, err = 0;
    int32_t rc = s3_compute_page_size(dh->doc, page_index, scale, rotation_deg,
                                      &w, &h, &err);
    if (rc != S3_OK) {
        if (out_err) *out_err = err;
        return rc;
    }
    if (out_w) *out_w = w;
    if (out_h) *out_h = h;
    size_t need = (size_t)w * (size_t)h * 4u;
    if (!out_rgba || out_cap < need) {
        if (out_err) *out_err = S3_ERR_SIZE;
        return S3_ERR_SIZE;
    }
    FPDF_DOCUMENT fdoc = dh->doc;
    FPDF_PAGE page = p_LoadPage(fdoc, page_index);
    if (!page) {
        if (out_err) *out_err = (int32_t)p_GetLastError();
        return S3_ERR_PAGE;
    }
    int steps = s3_rotation_steps(rotation_deg);

    FPDF_BITMAP bitmap = p_Bitmap_CreateEx(w, h, FPDFBitmap_BGRA, out_rgba, w * 4);
    if (!bitmap) {
        p_ClosePage(page);
        if (out_err) *out_err = S3_ERR_RENDER;
        return S3_ERR_RENDER;
    }
    /* PDF pages composite onto white; RGBA output is always opaque. */
    p_Bitmap_FillRect(bitmap, 0, 0, w, h, 0xFFFFFFFFu);
    p_RenderPageBitmap(bitmap, page, 0, 0, w, h, steps, 0);
    p_Bitmap_Destroy(bitmap);
    p_ClosePage(page);

    /* PDFium writes B,G,R,A; the Blood contract is R,G,B,A. */
    size_t px = (size_t)w * (size_t)h;
    for (size_t i = 0; i < px; i++) {
        uint8_t *p = out_rgba + i * 4u;
        uint8_t b = p[0];
        p[0] = p[2];
        p[2] = b;
        p[3] = 0xFFu;
    }
    return S3_OK;
}

const char *s3_pdfium_build_info(void) {
    return "chromium/8218 (PDFium 161.0.8218.0)";
}
