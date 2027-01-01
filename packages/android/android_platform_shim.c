/* Redspine Android platform shims: HTTPS transport + Keystore token encryption.
 *
 * HTTPS: JNI calls into the Android platform HttpsURLConnection so certificate-chain,
 * hostname and system trust verification come from the platform TLS stack. When a CA
 * file is configured, its certificates are added as an explicit trust anchor (same
 * semantics as packages/egress ca_file: private/test CAs are supported, verification is
 * never disabled). There is no plaintext fallback for https URLs.
 *
 * Keystore: JNI calls into AndroidKeyStore AES-256-GCM. Tokens are persisted as
 * "v1:<iv-hex>:<ciphertext-hex>" and never written in plaintext; the key alias is
 * non-exportable and generated on first use.
 */
#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
#include <jni.h>
#include <android/bitmap.h>
#include <android/log.h>
#include <limits.h>
#include <pthread.h>
#include <dirent.h>
#include <unistd.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>

#define RP_LOG_TAG "RedspinePlatform"
#define RP_NET_LOG_TAG "RedspineNet"
#define RP_IMGQ_LOG_TAG "RedspineImgQ"
#define RP_HTTP_MAX_BODY (256u * 1024u * 1024u)
#define RP_CA_MAX_BYTES  (1024u * 1024u)
#define RP_KEY_ALIAS     "redspine_token_v1"

/* Lightweight Blood telemetry bridge: logcat DEBUG with a caller-supplied tag. */
uint64_t redspine_android_platform_log(
    const uint8_t *tag, size_t tag_len, const uint8_t *msg, size_t msg_len) {
    if (tag == NULL || tag_len == 0u || msg == NULL) return 0u;
    char tag_buf[64];
    char msg_buf[1024];
    size_t tl = tag_len < sizeof(tag_buf) - 1u ? tag_len : sizeof(tag_buf) - 1u;
    size_t ml = msg_len < sizeof(msg_buf) - 1u ? msg_len : sizeof(msg_buf) - 1u;
    memcpy(tag_buf, tag, tl);
    tag_buf[tl] = '\0';
    memcpy(msg_buf, msg, ml);
    msg_buf[ml] = '\0';
    __android_log_print(ANDROID_LOG_DEBUG, tag_buf, "%s", msg_buf);
    return 1u;
}

static void rp_net_logw(const char *fmt, ...) {
    char buf[768];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (n < 0) return;
    __android_log_print(ANDROID_LOG_WARN, RP_NET_LOG_TAG, "%s", buf);
}

static void rp_safe_ascii(const uint8_t *src, size_t len, char *out, size_t cap) {
    if (out == NULL || cap == 0u) return;
    if (src == NULL) { out[0] = '\0'; return; }
    size_t n = len < cap - 1u ? len : cap - 1u;
    for (size_t i = 0u; i < n; i++) {
        unsigned char c = src[i];
        out[i] = (c >= 33u && c < 127u) ? (char)c : '?';
    }
    out[n] = '\0';
}

/* Host-only URL fragment so telemetry never logs paths, queries or bearer tokens. */
static void rp_safe_net_host(const uint8_t *url, size_t url_len, char *out, size_t cap) {
    if (out == NULL || cap == 0u) return;
    out[0] = '\0';
    if (url == NULL || url_len == 0u) return;
    size_t start = 0u;
    for (size_t i = 0u; i + 2u < url_len; i++) {
        if (url[i] == (uint8_t)':' && url[i + 1u] == (uint8_t)'/' && url[i + 2u] == (uint8_t)'/') {
            start = i + 3u;
            break;
        }
    }
    size_t end = start;
    size_t host_start = start;
    while (end < url_len) {
        uint8_t c = url[end];
        if (c == (uint8_t)'/' || c == (uint8_t)'?' || c == (uint8_t)'#' ||
            c == (uint8_t)' ' || c == (uint8_t)'\r' || c == (uint8_t)'\n') break;
        if (c == (uint8_t)'@') host_start = end + 1u;
        end++;
    }
    if (host_start > end) host_start = start;
    rp_safe_ascii(url + host_start, end - host_start, out, cap);
}

/* ------------------------------------------------------------------------- */
/* JavaVM capture + JNI helpers                                              */
/* ------------------------------------------------------------------------- */

static pthread_mutex_t g_vm_mu = PTHREAD_MUTEX_INITIALIZER;
static JavaVM *g_vm = NULL;
static pthread_mutex_t g_activity_mu = PTHREAD_MUTEX_INITIALIZER;
static jobject g_activity = NULL;

void redspine_android_platform_clear_activity(JNIEnv *env) {
    pthread_mutex_lock(&g_activity_mu);
    jobject old = g_activity;
    g_activity = NULL;
    pthread_mutex_unlock(&g_activity_mu);
    if (old != NULL && env != NULL) (*env)->DeleteGlobalRef(env, old);
}

void redspine_android_platform_set_activity(JNIEnv *env, jobject activity) {
    if (env == NULL || activity == NULL) return;
    pthread_mutex_lock(&g_activity_mu);
    jobject old = g_activity;
    g_activity = (*env)->NewGlobalRef(env, activity);
    pthread_mutex_unlock(&g_activity_mu);
    if (old != NULL) (*env)->DeleteGlobalRef(env, old);
}

static jobject rp_get_activity(JNIEnv *env) {
    pthread_mutex_lock(&g_activity_mu);
    jobject ref = g_activity;
    jobject local = ref != NULL ? (*env)->NewLocalRef(env, ref) : NULL;
    pthread_mutex_unlock(&g_activity_mu);
    return local;
}

void redspine_android_platform_set_vm(JavaVM *vm) {
    pthread_mutex_lock(&g_vm_mu);
    g_vm = vm;
    pthread_mutex_unlock(&g_vm_mu);
}

static JavaVM *rp_get_vm(void) {
    pthread_mutex_lock(&g_vm_mu);
    JavaVM *vm = g_vm;
    pthread_mutex_unlock(&g_vm_mu);
    return vm;
}

static bool rp_attach_env(JNIEnv **out_env, bool *out_attached) {
    *out_env = NULL;
    *out_attached = false;
    JavaVM *vm = rp_get_vm();
    if (vm == NULL) return false;
    void *raw = NULL;
    jint rc = (*vm)->GetEnv(vm, &raw, JNI_VERSION_1_6);
    if (rc == JNI_OK) {
        if (raw == NULL) return false;
        *out_env = (JNIEnv *)raw;
        return true;
    }
    if (rc == JNI_EDETACHED) {
        JNIEnv *env = NULL;
        if ((*vm)->AttachCurrentThread(vm, &env, NULL) == JNI_OK) {
            if (env == NULL) {
                (void)(*vm)->DetachCurrentThread(vm);
                return false;
            }
            *out_env = env;
            *out_attached = true;
            return true;
        }
    }
    return false;
}

static void rp_detach_env(bool attached) {
    if (!attached) return;
    JavaVM *vm = rp_get_vm();
    if (vm != NULL) (void)(*vm)->DetachCurrentThread(vm);
}

static void rp_clear_exc(JNIEnv *env) {
    if ((*env)->ExceptionCheck(env)) (*env)->ExceptionClear(env);
}

static bool rp_exc_text(JNIEnv *env, char *err, size_t cap, const char *fallback) {
    if (!(*env)->ExceptionCheck(env)) return false;
    jthrowable t = (*env)->ExceptionOccurred(env);
    (*env)->ExceptionClear(env);
    if (err != NULL && cap > 0u) snprintf(err, cap, "%s", fallback != NULL ? fallback : "Java exception");
    if (t == NULL) return true;
    jclass tc = (*env)->FindClass(env, "java/lang/Throwable");
    if (tc != NULL && !(*env)->ExceptionCheck(env)) {
        jmethodID ts = (*env)->GetMethodID(env, tc, "toString", "()Ljava/lang/String;");
        if (ts != NULL && !(*env)->ExceptionCheck(env)) {
            jstring js = (jstring)(*env)->CallObjectMethod(env, t, ts);
            if (!(*env)->ExceptionCheck(env) && js != NULL) {
                const char *u = (*env)->GetStringUTFChars(env, js, NULL);
                if (u != NULL) {
                    if (err != NULL && cap > 0u) snprintf(err, cap, "%s: %s", fallback != NULL ? fallback : "Java error", u);
                    (*env)->ReleaseStringUTFChars(env, js, u);
                }
                (*env)->DeleteLocalRef(env, js);
            }
        }
        (*env)->DeleteLocalRef(env, tc);
    }
    rp_clear_exc(env);
    (*env)->DeleteLocalRef(env, t);
    return true;
}

static jclass rp_class(JNIEnv *env, const char *name) {
    jclass c = (*env)->FindClass(env, name);
    bool exc = (*env)->ExceptionCheck(env);
    if (exc) rp_exc_text(env, NULL, 0u, NULL);
    if (exc || c == NULL) {
        __android_log_print(ANDROID_LOG_WARN, RP_LOG_TAG, "FindClass(%s) failed (exception=%d)", name, exc ? 1 : 0);
        if (c != NULL) (*env)->DeleteLocalRef(env, c);
        return NULL;
    }
    return c;
}

static jmethodID rp_mid(JNIEnv *env, jclass cls, const char *name, const char *sig) {
    if (cls == NULL) return NULL;
    jmethodID m = (*env)->GetMethodID(env, cls, name, sig);
    bool exc = (*env)->ExceptionCheck(env);
    if (exc) rp_exc_text(env, NULL, 0u, NULL);
    if (exc || m == NULL) {
        __android_log_print(ANDROID_LOG_WARN, RP_LOG_TAG, "GetMethodID(%s%s) failed (exception=%d)", name, sig, exc ? 1 : 0);
        return NULL;
    }
    return m;
}

static jmethodID rp_smid(JNIEnv *env, jclass cls, const char *name, const char *sig) {
    if (cls == NULL) return NULL;
    jmethodID m = (*env)->GetStaticMethodID(env, cls, name, sig);
    bool exc = (*env)->ExceptionCheck(env);
    if (exc) rp_exc_text(env, NULL, 0u, NULL);
    if (exc || m == NULL) {
        __android_log_print(ANDROID_LOG_WARN, RP_LOG_TAG, "GetStaticMethodID(%s%s) failed (exception=%d)", name, sig, exc ? 1 : 0);
        return NULL;
    }
    return m;
}

static jstring rp_new_jstring(JNIEnv *env, const uint8_t *ptr, size_t len) {
    if (len > (size_t)INT_MAX) return NULL;
    char *tmp = malloc(len + 1u);
    if (tmp == NULL) return NULL;
    if (len > 0u && ptr != NULL) memcpy(tmp, ptr, len);
    for (size_t i = 0u; i < len; i++) {
        if (tmp[i] == '\0') { free(tmp); return NULL; }
    }
    tmp[len] = '\0';
    jstring s = (*env)->NewStringUTF(env, tmp);
    free(tmp);
    if (rp_exc_text(env, NULL, 0u, NULL)) return NULL;
    return s;
}

static jbyteArray rp_new_jbytes(JNIEnv *env, const uint8_t *data, size_t len) {
    if (len > (size_t)INT_MAX) return NULL;
    jbyteArray arr = (*env)->NewByteArray(env, (jsize)len);
    if (arr == NULL || rp_exc_text(env, NULL, 0u, NULL)) return NULL;
    if (len > 0u && data != NULL) {
        (*env)->SetByteArrayRegion(env, arr, 0, (jsize)len, (const jbyte *)data);
        if (rp_exc_text(env, NULL, 0u, NULL)) {
            (*env)->DeleteLocalRef(env, arr);
            return NULL;
        }
    }
    return arr;
}

/* ------------------------------------------------------------------------- */
/* HTTPS request via HttpsURLConnection                                      */
/* ------------------------------------------------------------------------- */

typedef struct RpHttpResult {
    int64_t status;
    char error[512];
    uint8_t *body;
    size_t body_len;
} RpHttpResult;

static void rp_http_set_err(RpHttpResult *r, const char *msg) {
    if (r == NULL) return;
    snprintf(r->error, sizeof(r->error), "%s", msg != NULL ? msg : "HTTPS request failed");
    r->status = -1;
}

static uint8_t *rp_read_file(const char *path, size_t *out_len) {
    if (path == NULL || path[0] == '\0' || out_len == NULL) return NULL;
    FILE *f = fopen(path, "rb");
    if (f == NULL) return NULL;
    if (fseek(f, 0, SEEK_END) != 0) { fclose(f); return NULL; }
    long sz = ftell(f);
    if (sz <= 0 || (size_t)sz > RP_CA_MAX_BYTES) { fclose(f); return NULL; }
    if (fseek(f, 0, SEEK_SET) != 0) { fclose(f); return NULL; }
    uint8_t *buf = malloc((size_t)sz);
    if (buf == NULL) { fclose(f); return NULL; }
    size_t got = fread(buf, 1u, (size_t)sz, f);
    fclose(f);
    if (got != (size_t)sz) { free(buf); return NULL; }
    *out_len = got;
    return buf;
}

/* Builds an SSLSocketFactory trusting the platform store plus certificates from
 * ca_path. Returns a local ref or NULL (error text in err). */
static jobject rp_build_socket_factory(JNIEnv *env, const char *ca_path, char *err, size_t err_cap) {
    size_t ca_len = 0u;
    uint8_t *ca_pem = rp_read_file(ca_path, &ca_len);
    if (ca_pem == NULL) {
        snprintf(err, err_cap, "Could not read CA file");
        return NULL;
    }
    jobject factory = NULL;
    jbyteArray ca_arr = NULL;
    jobject bais = NULL;
    jobject cf = NULL;
    jobject certs = NULL;
    jobject it = NULL;
    jobject ks = NULL;
    jobject tmf = NULL;
    jobject tms = NULL;
    jobject ctx = NULL;

    jclass cf_cls = rp_class(env, "java/security/cert/CertificateFactory");
    jmethodID cf_get = rp_smid(env, cf_cls, "getInstance", "(Ljava/lang/String;)Ljava/security/cert/CertificateFactory;");
    jmethodID cf_gen = rp_mid(env, cf_cls, "generateCertificates", "(Ljava/io/InputStream;)Ljava/util/Collection;");
    jclass bais_cls = rp_class(env, "java/io/ByteArrayInputStream");
    jmethodID bais_ctor = rp_mid(env, bais_cls, "<init>", "([B)V");
    jclass coll_cls = rp_class(env, "java/util/Collection");
    jmethodID coll_iter = rp_mid(env, coll_cls, "iterator", "()Ljava/util/Iterator;");
    jclass iter_cls = rp_class(env, "java/util/Iterator");
    jmethodID iter_has = rp_mid(env, iter_cls, "hasNext", "()Z");
    jmethodID iter_next = rp_mid(env, iter_cls, "next", "()Ljava/lang/Object;");
    jclass ks_cls = rp_class(env, "java/security/KeyStore");
    jmethodID ks_get_type = rp_smid(env, ks_cls, "getDefaultType", "()Ljava/lang/String;");
    jmethodID ks_get = rp_smid(env, ks_cls, "getInstance", "(Ljava/lang/String;)Ljava/security/KeyStore;");
    jmethodID ks_load = rp_mid(env, ks_cls, "load", "(Ljava/io/InputStream;[C)V");
    jmethodID ks_set_cert = rp_mid(env, ks_cls, "setCertificateEntry", "(Ljava/lang/String;Ljava/security/cert/Certificate;)V");
    jclass tmf_cls = rp_class(env, "javax/net/ssl/TrustManagerFactory");
    jmethodID tmf_get_alg = rp_smid(env, tmf_cls, "getDefaultAlgorithm", "()Ljava/lang/String;");
    jmethodID tmf_get = rp_smid(env, tmf_cls, "getInstance", "(Ljava/lang/String;)Ljavax/net/ssl/TrustManagerFactory;");
    jmethodID tmf_init = rp_mid(env, tmf_cls, "init", "(Ljava/security/KeyStore;)V");
    jmethodID tmf_get_tms = rp_mid(env, tmf_cls, "getTrustManagers", "()[Ljavax/net/ssl/TrustManager;");
    jclass ctx_cls = rp_class(env, "javax/net/ssl/SSLContext");
    jmethodID ctx_get = rp_smid(env, ctx_cls, "getInstance", "(Ljava/lang/String;)Ljavax/net/ssl/SSLContext;");
    jmethodID ctx_init = rp_mid(env, ctx_cls, "init", "([Ljavax/net/ssl/KeyManager;[Ljavax/net/ssl/TrustManager;Ljava/security/SecureRandom;)V");
    jmethodID ctx_get_sf = rp_mid(env, ctx_cls, "getSocketFactory", "()Ljavax/net/ssl/SSLSocketFactory;");
    if (cf_get == NULL || cf_gen == NULL || bais_ctor == NULL || coll_iter == NULL ||
        iter_has == NULL || iter_next == NULL || ks_get_type == NULL || ks_get == NULL ||
        ks_load == NULL || ks_set_cert == NULL || tmf_get_alg == NULL || tmf_get == NULL ||
        tmf_init == NULL || tmf_get_tms == NULL || ctx_get == NULL || ctx_init == NULL ||
        ctx_get_sf == NULL) {
        snprintf(err, err_cap, "TLS platform classes unavailable");
        goto done;
    }

    jstring x509 = (*env)->NewStringUTF(env, "X.509");
    cf = (*env)->CallStaticObjectMethod(env, cf_cls, cf_get, x509);
    if (rp_exc_text(env, err, err_cap, "CertificateFactory failed") || cf == NULL) goto done;
    ca_arr = rp_new_jbytes(env, ca_pem, ca_len);
    if (ca_arr == NULL) { snprintf(err, err_cap, "CA data conversion failed"); goto done; }
    bais = (*env)->NewObject(env, bais_cls, bais_ctor, ca_arr);
    if (rp_exc_text(env, err, err_cap, "CA stream failed") || bais == NULL) goto done;
    certs = (*env)->CallObjectMethod(env, cf, cf_gen, bais);
    if (rp_exc_text(env, err, err_cap, "CA certificate parse failed") || certs == NULL) goto done;

    jstring ks_type = (jstring)(*env)->CallStaticObjectMethod(env, ks_cls, ks_get_type);
    if (rp_exc_text(env, err, err_cap, "KeyStore type failed") || ks_type == NULL) goto done;
    ks = (*env)->CallStaticObjectMethod(env, ks_cls, ks_get, ks_type);
    if (rp_exc_text(env, err, err_cap, "KeyStore init failed") || ks == NULL) goto done;
    (*env)->CallVoidMethod(env, ks, ks_load, NULL, NULL);
    if (rp_exc_text(env, err, err_cap, "KeyStore load failed")) goto done;

    it = (*env)->CallObjectMethod(env, certs, coll_iter);
    if (rp_exc_text(env, err, err_cap, "CA iterator failed") || it == NULL) goto done;
    int idx = 0;
    for (;;) {
        jboolean has = (*env)->CallBooleanMethod(env, it, iter_has);
        if (rp_exc_text(env, err, err_cap, "CA iterator failed")) goto done;
        if (has == JNI_FALSE) break;
        jobject cert = (*env)->CallObjectMethod(env, it, iter_next);
        if (rp_exc_text(env, err, err_cap, "CA entry failed") || cert == NULL) goto done;
        char alias_buf[32];
        snprintf(alias_buf, sizeof(alias_buf), "redspine-ca-%d", idx++);
        jstring alias = (*env)->NewStringUTF(env, alias_buf);
        (*env)->CallVoidMethod(env, ks, ks_set_cert, alias, cert);
        if (rp_exc_text(env, err, err_cap, "CA trust anchor failed")) goto done;
        (*env)->DeleteLocalRef(env, cert);
    }
    if (idx == 0) { snprintf(err, err_cap, "CA file contained no certificates"); goto done; }

    jstring alg = (jstring)(*env)->CallStaticObjectMethod(env, tmf_cls, tmf_get_alg);
    if (rp_exc_text(env, err, err_cap, "TrustManager algorithm failed") || alg == NULL) goto done;
    tmf = (*env)->CallStaticObjectMethod(env, tmf_cls, tmf_get, alg);
    if (rp_exc_text(env, err, err_cap, "TrustManager init failed") || tmf == NULL) goto done;
    (*env)->CallVoidMethod(env, tmf, tmf_init, ks);
    if (rp_exc_text(env, err, err_cap, "TrustManager load failed")) goto done;
    tms = (*env)->CallObjectMethod(env, tmf, tmf_get_tms);
    if (rp_exc_text(env, err, err_cap, "TrustManager list failed") || tms == NULL) goto done;

    jstring tls = (*env)->NewStringUTF(env, "TLS");
    ctx = (*env)->CallStaticObjectMethod(env, ctx_cls, ctx_get, tls);
    if (rp_exc_text(env, err, err_cap, "SSLContext init failed") || ctx == NULL) goto done;
    (*env)->CallVoidMethod(env, ctx, ctx_init, NULL, tms, NULL);
    if (rp_exc_text(env, err, err_cap, "SSLContext load failed")) goto done;
    factory = (*env)->CallObjectMethod(env, ctx, ctx_get_sf);
    if (rp_exc_text(env, err, err_cap, "SSLSocketFactory failed") || factory == NULL) goto done;

done:
    free(ca_pem);
    return factory;
}

static pthread_mutex_t g_tls_cache_mu = PTHREAD_MUTEX_INITIALIZER;
static char *g_tls_cache_key = NULL;
static jobject g_tls_cache_factory = NULL;

// Cache the platform SSLSocketFactory per CA file so repeated page/cover fetches do not
// rebuild KeyStore/TrustManager/SSLContext for every connection.
static bool rp_set_cached_socket_factory(JNIEnv *env, jobject conn, jmethodID set_sf,
    const char *ca_path, char *err, size_t err_cap) {
    struct stat st;
    memset(&st, 0, sizeof(st));
    (void)stat(ca_path, &st);
    char keybuf[1200];
    snprintf(keybuf, sizeof(keybuf), "%s|%lld|%lld", ca_path,
             (long long)st.st_size, (long long)st.st_mtime);
    pthread_mutex_lock(&g_tls_cache_mu);
    if (g_tls_cache_factory == NULL || g_tls_cache_key == NULL ||
        strcmp(g_tls_cache_key, keybuf) != 0) {
        jobject local = rp_build_socket_factory(env, ca_path, err, err_cap);
        if (local == NULL) {
            pthread_mutex_unlock(&g_tls_cache_mu);
            return false;
        }
        jobject global = (*env)->NewGlobalRef(env, local);
        (*env)->DeleteLocalRef(env, local);
        if (global == NULL || rp_exc_text(env, err, err_cap, "TLS factory cache failed")) {
            if (global != NULL) (*env)->DeleteGlobalRef(env, global);
            pthread_mutex_unlock(&g_tls_cache_mu);
            return false;
        }
        char *copy = (char *)malloc(strlen(keybuf) + 1u);
        if (copy == NULL) {
            (*env)->DeleteGlobalRef(env, global);
            snprintf(err, err_cap, "Out of memory");
            pthread_mutex_unlock(&g_tls_cache_mu);
            return false;
        }
        strcpy(copy, keybuf);
        if (g_tls_cache_factory != NULL) (*env)->DeleteGlobalRef(env, g_tls_cache_factory);
        free(g_tls_cache_key);
        g_tls_cache_key = copy;
        g_tls_cache_factory = global;
    }
    (*env)->CallVoidMethod(env, conn, set_sf, g_tls_cache_factory);
    bool ok = !rp_exc_text(env, err, err_cap, "TLS socket factory failed");
    pthread_mutex_unlock(&g_tls_cache_mu);
    return ok;
}

static bool rp_set_extra_headers(JNIEnv *env, jobject conn, jmethodID set_prop,
                               const uint8_t *ptr, size_t len) {
    if (ptr == NULL || len == 0u) return true;
    size_t pos = 0u;
    while (pos < len) {
        size_t end = pos;
        while (end < len && ptr[end] != (uint8_t)'\n') end++;
        size_t line_end = end;
        if (line_end > pos && ptr[line_end - 1u] == (uint8_t)'\r') line_end--;
        if (line_end > pos) {
            size_t colon = pos;
            while (colon < line_end && ptr[colon] != (uint8_t)':') colon++;
            if (colon > pos && colon + 1u < line_end) {
                size_t ns = pos, ne = colon;
                while (ns < ne && (ptr[ns] == ' ' || ptr[ns] == '\t')) ns++;
                while (ne > ns && (ptr[ne - 1u] == ' ' || ptr[ne - 1u] == '\t')) ne--;
                size_t vs = colon + 1u, ve = line_end;
                while (vs < ve && (ptr[vs] == ' ' || ptr[vs] == '\t')) vs++;
                while (ve > vs && (ptr[ve - 1u] == ' ' || ptr[ve - 1u] == '\t')) ve--;
                if (ne > ns && ve > vs && ne - ns < 128u && ve - vs < 768u) {
                    char nbuf[128];
                    char vbuf[768];
                    size_t nl = ne - ns, vl = ve - vs;
                    memcpy(nbuf, ptr + ns, nl);
                    nbuf[nl] = '\0';
                    memcpy(vbuf, ptr + vs, vl);
                    vbuf[vl] = '\0';
                    jstring jn = (*env)->NewStringUTF(env, nbuf);
                    jstring jv = (*env)->NewStringUTF(env, vbuf);
                    if (jn != NULL && jv != NULL) {
                        (*env)->CallVoidMethod(env, conn, set_prop, jn, jv);
                        if (rp_exc_text(env, NULL, 0u, NULL)) return false;
                    }
                    if (jn != NULL) (*env)->DeleteLocalRef(env, jn);
                    if (jv != NULL) (*env)->DeleteLocalRef(env, jv);
                }
            }
        }
        pos = end < len ? end + 1u : len;
    }
    return true;
}

static int64_t rp_mono_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + (int64_t)(ts.tv_nsec / 1000000);
}

static bool rp_http_should_abort(volatile int *cancel_flag, int64_t started_ms, uint32_t timeout_ms) {
    if (cancel_flag != NULL && __atomic_load_n(cancel_flag, __ATOMIC_ACQUIRE) != 0) return true;
    if (timeout_ms > 0u && rp_mono_ms() - started_ms >= (int64_t)timeout_ms) return true;
    return false;
}

static void *rp_https_request_do(
    const uint8_t *method_ptr, size_t method_len,
    const uint8_t *url_ptr, size_t url_len,
    const uint8_t *bearer_ptr, size_t bearer_len,
    const uint8_t *body_ptr, size_t body_len,
    uint32_t timeout_ms,
    const uint8_t *ca_file_ptr, size_t ca_file_len,
    const uint8_t *content_type_ptr, size_t content_type_len,
    const uint8_t *extra_headers_ptr, size_t extra_headers_len,
    volatile int *cancel_flag) {
    int64_t started_ms = rp_mono_ms();
    RpHttpResult *res = calloc(1u, sizeof(*res));
    if (res == NULL) return NULL;
    res->status = -1;
    snprintf(res->error, sizeof(res->error), "HTTPS request failed");
    bool wants_https = url_len >= 8u && memcmp(url_ptr, "https://", 8u) == 0;
    bool wants_http = url_len >= 7u && memcmp(url_ptr, "http://", 7u) == 0;
    if (method_ptr == NULL || method_len == 0u || url_ptr == NULL || url_len == 0u ||
        (bearer_len > 0u && bearer_ptr == NULL) || (body_len > 0u && body_ptr == NULL) ||
        (!wants_https && !wants_http) || body_len > RP_HTTP_MAX_BODY) {
        rp_http_set_err(res, "Invalid HTTP(S) request arguments");
        rp_net_logw("https request rejected: invalid arguments");
        return res;
    }
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) {
        rp_http_set_err(res, "Android JVM unavailable for HTTPS");
        rp_net_logw("https request failed: Android JVM unavailable");
        return res;
    }
    if ((*env)->PushLocalFrame(env, 256) != 0) {
        rp_detach_env(attached);
        rp_http_set_err(res, "Out of JNI local references");
        rp_net_logw("https request failed: out of JNI local references");
        return res;
    }

    jclass url_cls = NULL, http_cls = NULL, https_cls = NULL;
    jclass os_cls = NULL, is_cls = NULL;
    jobject url_obj = NULL, conn = NULL, out_stream = NULL, in_stream = NULL;
    jbyteArray body_arr = NULL, chunk = NULL;
    uint8_t *buf = NULL;
    size_t buf_cap = 0u, buf_len = 0u;
    bool ok = false;
    char errbuf[512];
    errbuf[0] = '\0';

    url_cls = rp_class(env, "java/net/URL");
    http_cls = rp_class(env, "java/net/HttpURLConnection");
    https_cls = wants_https ? rp_class(env, "javax/net/ssl/HttpsURLConnection") : NULL;
    os_cls = rp_class(env, "java/io/OutputStream");
    is_cls = rp_class(env, "java/io/InputStream");
    if (url_cls == NULL || http_cls == NULL || (wants_https && https_cls == NULL) || os_cls == NULL || is_cls == NULL) {
        rp_http_set_err(res, "HTTP(S) platform classes unavailable");
        goto done;
    }
    jmethodID url_ctor = NULL, open_conn = NULL, set_method = NULL, set_cto = NULL, set_rto = NULL;
    jmethodID set_redirects = NULL, set_prop = NULL, set_do_out = NULL, get_os = NULL;
    jmethodID get_is = NULL, get_es = NULL, get_code = NULL, disconnect = NULL;
    jmethodID os_write = NULL, os_flush = NULL, os_close = NULL, is_read = NULL, is_close = NULL;
    jmethodID set_sf = NULL, set_hv = NULL, get_hv = NULL;
    url_ctor = rp_mid(env, url_cls, "<init>", "(Ljava/lang/String;)V");
    open_conn = rp_mid(env, url_cls, "openConnection", "()Ljava/net/URLConnection;");
    set_method = rp_mid(env, http_cls, "setRequestMethod", "(Ljava/lang/String;)V");
    set_cto = rp_mid(env, http_cls, "setConnectTimeout", "(I)V");
    set_rto = rp_mid(env, http_cls, "setReadTimeout", "(I)V");
    set_redirects = rp_mid(env, http_cls, "setInstanceFollowRedirects", "(Z)V");
    set_prop = rp_mid(env, http_cls, "setRequestProperty", "(Ljava/lang/String;Ljava/lang/String;)V");
    set_do_out = rp_mid(env, http_cls, "setDoOutput", "(Z)V");
    get_os = rp_mid(env, http_cls, "getOutputStream", "()Ljava/io/OutputStream;");
    get_is = rp_mid(env, http_cls, "getInputStream", "()Ljava/io/InputStream;");
    get_es = rp_mid(env, http_cls, "getErrorStream", "()Ljava/io/InputStream;");
    get_code = rp_mid(env, http_cls, "getResponseCode", "()I");
    disconnect = rp_mid(env, http_cls, "disconnect", "()V");
    os_write = rp_mid(env, os_cls, "write", "([B)V");
    os_flush = rp_mid(env, os_cls, "flush", "()V");
    os_close = rp_mid(env, os_cls, "close", "()V");
    is_read = rp_mid(env, is_cls, "read", "([B)I");
    is_close = rp_mid(env, is_cls, "close", "()V");
    if (wants_https) {
        set_sf = rp_mid(env, https_cls, "setSSLSocketFactory", "(Ljavax/net/ssl/SSLSocketFactory;)V");
        set_hv = rp_mid(env, https_cls, "setHostnameVerifier", "(Ljavax/net/ssl/HostnameVerifier;)V");
        get_hv = rp_smid(env, https_cls, "getDefaultHostnameVerifier", "()Ljavax/net/ssl/HostnameVerifier;");
    }
    if (url_ctor == NULL || open_conn == NULL || set_method == NULL || set_cto == NULL ||
        set_rto == NULL || set_redirects == NULL || set_prop == NULL || set_do_out == NULL ||
        get_os == NULL || get_is == NULL || get_es == NULL || get_code == NULL ||
        disconnect == NULL || os_write == NULL || os_flush == NULL || os_close == NULL ||
        is_read == NULL || is_close == NULL ||
        (wants_https && (set_sf == NULL || set_hv == NULL || get_hv == NULL))) {
        rp_http_set_err(res, "HTTP(S) platform methods unavailable");
        goto done;
    }

    jstring jurl = rp_new_jstring(env, url_ptr, url_len);
    if (jurl == NULL) { rp_http_set_err(res, "Invalid HTTPS URL"); goto done; }
    url_obj = (*env)->NewObject(env, url_cls, url_ctor, jurl);
    if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS URL failed") || url_obj == NULL) {
        snprintf(res->error, sizeof(res->error), "%s", errbuf[0] ? errbuf : "HTTPS URL failed");
        goto done;
    }
    conn = (*env)->CallObjectMethod(env, url_obj, open_conn);
    if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS connection failed") || conn == NULL) {
        snprintf(res->error, sizeof(res->error), "%s", errbuf[0] ? errbuf : "HTTPS connection failed");
        goto done;
    }
    int32_t tmo = timeout_ms == 0u ? 10000 : (int32_t)(timeout_ms > 300000u ? 300000u : timeout_ms);
    (*env)->CallVoidMethod(env, conn, set_cto, (jint)tmo);
    (*env)->CallVoidMethod(env, conn, set_rto, (jint)tmo);
    (*env)->CallVoidMethod(env, conn, set_redirects, JNI_TRUE);
    if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS setup failed")) {
        snprintf(res->error, sizeof(res->error), "%s", errbuf);
        goto done;
    }
    jstring jmethod = rp_new_jstring(env, method_ptr, method_len);
    if (jmethod == NULL) { rp_http_set_err(res, "Invalid HTTPS method"); goto done; }
    (*env)->CallVoidMethod(env, conn, set_method, jmethod);
    if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS method failed")) {
        snprintf(res->error, sizeof(res->error), "%s", errbuf);
        goto done;
    }

    if (wants_https && ca_file_ptr != NULL && ca_file_len > 0u) {
        char *ca_path = malloc(ca_file_len + 1u);
        if (ca_path == NULL) { rp_http_set_err(res, "Out of memory"); goto done; }
        memcpy(ca_path, ca_file_ptr, ca_file_len);
        ca_path[ca_file_len] = '\0';
        char ca_err[256];
        ca_err[0] = '\0';
        bool ca_ok = rp_set_cached_socket_factory(env, conn, set_sf, ca_path, ca_err, sizeof(ca_err));
        free(ca_path);
        if (!ca_ok) {
            snprintf(res->error, sizeof(res->error), "%s", ca_err[0] ? ca_err : "CA trust setup failed");
            goto done;
        }
    }
    if (wants_https) {
        jobject hv = (*env)->CallStaticObjectMethod(env, https_cls, get_hv);
        if (!rp_exc_text(env, errbuf, sizeof(errbuf), "Hostname verifier unavailable") && hv != NULL) {
            (*env)->CallVoidMethod(env, conn, set_hv, hv);
            if (rp_exc_text(env, errbuf, sizeof(errbuf), "Hostname verifier setup failed")) {
                snprintf(res->error, sizeof(res->error), "%s", errbuf);
                goto done;
            }
        }
    }

    jstring accept = (*env)->NewStringUTF(env, "application/json");
    (*env)->CallVoidMethod(env, conn, set_prop, (*env)->NewStringUTF(env, "Accept"), accept);
    (*env)->CallVoidMethod(env, conn, set_prop, (*env)->NewStringUTF(env, "User-Agent"),
        (*env)->NewStringUTF(env, "Redspine-Android"));
    if (body_len > 0u) {
        jstring jct = NULL;
        if (content_type_ptr != NULL && content_type_len > 0u) {
            jct = rp_new_jstring(env, content_type_ptr, content_type_len);
        } else {
            jct = (*env)->NewStringUTF(env, "application/json");
        }
        if (jct == NULL) { rp_http_set_err(res, "Invalid Content-Type"); goto done; }
        (*env)->CallVoidMethod(env, conn, set_prop, (*env)->NewStringUTF(env, "Content-Type"), jct);
        (*env)->DeleteLocalRef(env, jct);
    }
    if (!rp_set_extra_headers(env, conn, set_prop, extra_headers_ptr, extra_headers_len)) {
        rp_http_set_err(res, "HTTPS extra headers failed");
        goto done;
    }
    if (bearer_len > 0u) {
        const char *prefix = "Bearer ";
        size_t plen = strlen(prefix);
        uint8_t *ab = malloc(plen + bearer_len);
        if (ab == NULL) { rp_http_set_err(res, "Out of memory"); goto done; }
        memcpy(ab, prefix, plen);
        memcpy(ab + plen, bearer_ptr, bearer_len);
        jstring jauth = rp_new_jstring(env, ab, plen + bearer_len);
        free(ab);
        if (jauth == NULL) { rp_http_set_err(res, "Invalid bearer header"); goto done; }
        (*env)->CallVoidMethod(env, conn, set_prop, (*env)->NewStringUTF(env, "Authorization"), jauth);
    }
    if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS headers failed")) {
        snprintf(res->error, sizeof(res->error), "%s", errbuf);
        goto done;
    }

    if (body_len > 0u) {
        body_arr = rp_new_jbytes(env, body_ptr, body_len);
        if (body_arr == NULL) { rp_http_set_err(res, "HTTPS request body conversion failed"); goto done; }
        (*env)->CallVoidMethod(env, conn, set_do_out, JNI_TRUE);
        out_stream = (*env)->CallObjectMethod(env, conn, get_os);
        if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS connect failed") || out_stream == NULL) {
            snprintf(res->error, sizeof(res->error), "%s", errbuf[0] ? errbuf : "HTTPS connect failed");
            goto done;
        }
        (*env)->CallVoidMethod(env, out_stream, os_write, body_arr);
        if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS send failed")) {
            snprintf(res->error, sizeof(res->error), "%s", errbuf);
            goto done;
        }
        (*env)->CallVoidMethod(env, out_stream, os_flush);
        (*env)->CallVoidMethod(env, out_stream, os_close);
        if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS send failed")) {
            snprintf(res->error, sizeof(res->error), "%s", errbuf);
            goto done;
        }
        out_stream = NULL;
    }

    jint code = (*env)->CallIntMethod(env, conn, get_code);
    if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS request failed") || code < 100 || code > 599) {
        snprintf(res->error, sizeof(res->error), "%s", errbuf[0] ? errbuf : "HTTPS request failed");
        goto done;
    }
    if (code >= 400) {
        in_stream = (*env)->CallObjectMethod(env, conn, get_es);
    } else {
        in_stream = (*env)->CallObjectMethod(env, conn, get_is);
    }
    if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS response failed")) {
        snprintf(res->error, sizeof(res->error), "%s", errbuf);
        goto done;
    }
    if (in_stream != NULL) {
        chunk = (*env)->NewByteArray(env, 65536);
        if (chunk == NULL || rp_exc_text(env, NULL, 0u, NULL)) {
            rp_http_set_err(res, "HTTPS read buffer failed");
            goto done;
        }
        for (;;) {
            if (rp_http_should_abort(cancel_flag, started_ms, timeout_ms)) {
                bool was_cancelled = cancel_flag != NULL && __atomic_load_n(cancel_flag, __ATOMIC_ACQUIRE) != 0;
                rp_http_set_err(res, was_cancelled ? "request cancelled" : "request timed out");
                goto done;
            }
            jint n = (*env)->CallIntMethod(env, in_stream, is_read, chunk);
            if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS read failed")) {
                snprintf(res->error, sizeof(res->error), "%s", errbuf);
                goto done;
            }
            if (n < 0) break;
            if (n == 0) continue;
            if ((size_t)n > RP_HTTP_MAX_BODY - buf_len) {
                rp_http_set_err(res, "HTTPS response body too large");
                goto done;
            }
            size_t need = buf_len + (size_t)n;
            if (need > buf_cap) {
                size_t ncap = buf_cap == 0u ? 4096u : buf_cap;
                while (ncap < need) {
                    ncap = ncap > RP_HTTP_MAX_BODY / 2u ? RP_HTTP_MAX_BODY : ncap * 2u;
                }
                uint8_t *nb = realloc(buf, ncap);
                if (nb == NULL) { rp_http_set_err(res, "Out of memory reading HTTPS response"); goto done; }
                buf = nb;
                buf_cap = ncap;
            }
            (*env)->GetByteArrayRegion(env, chunk, 0, n, (jbyte *)(buf + buf_len));
            if (rp_exc_text(env, errbuf, sizeof(errbuf), "HTTPS body copy failed")) {
                snprintf(res->error, sizeof(res->error), "%s", errbuf);
                goto done;
            }
            buf_len = need;
        }
        (*env)->CallVoidMethod(env, in_stream, is_close);
        rp_clear_exc(env);
    }
    res->status = (int64_t)code;
    res->body = buf;
    res->body_len = buf_len;
    buf = NULL;
    res->error[0] = '\0';
    ok = true;

done:
    if (!ok && res->status >= 0) res->status = -1;
    if (!ok && res->error[0] != '\0' && strcmp(res->error, "request cancelled") != 0) {
        char method_s[16];
        char host_s[128];
        rp_safe_ascii(method_ptr, method_len, method_s, sizeof(method_s));
        rp_safe_net_host(url_ptr, url_len, host_s, sizeof(host_s));
        rp_net_logw("https %s host=%s failed: %s", method_s[0] ? method_s : "-",
            host_s[0] ? host_s : "-", res->error);
    }
    if (conn != NULL && !ok) {
        if (disconnect != NULL && !(*env)->ExceptionCheck(env)) {
            (*env)->CallVoidMethod(env, conn, disconnect);
            rp_clear_exc(env);
        }
    }
    free(buf);
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return res;
}

typedef struct RpSyncHttpCall {
    const uint8_t *method_ptr; size_t method_len;
    const uint8_t *url_ptr; size_t url_len;
    const uint8_t *bearer_ptr; size_t bearer_len;
    const uint8_t *body_ptr; size_t body_len;
    uint32_t timeout_ms;
    const uint8_t *ca_file_ptr; size_t ca_file_len;
    const uint8_t *content_type_ptr; size_t content_type_len;
    const uint8_t *extra_headers_ptr; size_t extra_headers_len;
} RpSyncHttpCall;

static void *rp_sync_http_worker(void *arg) {
    RpSyncHttpCall *c = (RpSyncHttpCall *)arg;
    return rp_https_request_do(
        c->method_ptr, c->method_len, c->url_ptr, c->url_len,
        c->bearer_ptr, c->bearer_len, c->body_ptr, c->body_len,
        c->timeout_ms, c->ca_file_ptr, c->ca_file_len,
        c->content_type_ptr, c->content_type_len,
        c->extra_headers_ptr, c->extra_headers_len, NULL);
}

void *redspine_android_https_request(
    const uint8_t *method_ptr, size_t method_len,
    const uint8_t *url_ptr, size_t url_len,
    const uint8_t *bearer_ptr, size_t bearer_len,
    const uint8_t *body_ptr, size_t body_len,
    uint32_t timeout_ms,
    const uint8_t *ca_file_ptr, size_t ca_file_len,
    const uint8_t *content_type_ptr, size_t content_type_len,
    const uint8_t *extra_headers_ptr, size_t extra_headers_len) {
    RpSyncHttpCall call = {
        method_ptr, method_len, url_ptr, url_len,
        bearer_ptr, bearer_len, body_ptr, body_len,
        timeout_ms, ca_file_ptr, ca_file_len,
        content_type_ptr, content_type_len,
        extra_headers_ptr, extra_headers_len,
    };
    pthread_t th;
    if (pthread_create(&th, NULL, rp_sync_http_worker, &call) != 0) {
        rp_net_logw("https worker spawn failed (sync)");
        RpHttpResult *res = calloc(1u, sizeof(*res));
        if (res != NULL) {
            res->status = -1;
            snprintf(res->error, sizeof(res->error), "Could not start HTTPS worker");
        }
        return res;
    }
    void *out = NULL;
    if (pthread_join(th, &out) != 0 || out == NULL) {
        rp_net_logw("https worker join failed (sync)");
        if (out != NULL) {
            RpHttpResult *stale = (RpHttpResult *)out;
            free(stale->body);
            free(stale);
        }
        RpHttpResult *res = calloc(1u, sizeof(*res));
        if (res != NULL) {
            res->status = -1;
            snprintf(res->error, sizeof(res->error), "HTTPS worker failed");
        }
        return res;
    }
    return out;
}

/* Asynchronous HTTPS queue: submit from the UI thread, poll on app ticks, cancel by id. */
#define RP_HTTPS_SLOTS 16u
typedef struct RpHttpsSlot {
    int used;
    uint64_t id;
    volatile int cancel;
    int abandoned;
    int done;
    RpHttpResult *result;
    uint8_t *method; size_t method_len;
    uint8_t *url; size_t url_len;
    uint8_t *bearer; size_t bearer_len;
    uint8_t *body; size_t body_len;
    uint8_t *ca_file; size_t ca_file_len;
    uint8_t *content_type; size_t content_type_len;
    uint8_t *extra_headers; size_t extra_headers_len;
    uint32_t timeout_ms;
} RpHttpsSlot;

static pthread_mutex_t g_https_slots_mu = PTHREAD_MUTEX_INITIALIZER;
static RpHttpsSlot g_https_slots[RP_HTTPS_SLOTS];
static uint64_t g_https_next_id = 1u;

static uint8_t *rp_copy_bytes(const uint8_t *src, size_t len) {
    if (len == 0u || src == NULL) return NULL;
    uint8_t *out = malloc(len);
    if (out != NULL) memcpy(out, src, len);
    return out;
}

static void rp_https_slot_free_inputs(RpHttpsSlot *s) {
    free(s->method); s->method = NULL;
    free(s->url); s->url = NULL;
    free(s->bearer); s->bearer = NULL;
    free(s->body); s->body = NULL;
    free(s->ca_file); s->ca_file = NULL;
    free(s->content_type); s->content_type = NULL;
    free(s->extra_headers); s->extra_headers = NULL;
}

static void *rp_https_slot_worker(void *arg) {
    RpHttpsSlot *s = (RpHttpsSlot *)arg;
    RpHttpResult *res = rp_https_request_do(
        s->method, s->method_len, s->url, s->url_len,
        s->bearer, s->bearer_len, s->body, s->body_len,
        s->timeout_ms, s->ca_file, s->ca_file_len,
        s->content_type, s->content_type_len,
        s->extra_headers, s->extra_headers_len, &s->cancel);
    pthread_mutex_lock(&g_https_slots_mu);
    rp_https_slot_free_inputs(s);
    if (s->abandoned) {
        if (res != NULL) {
            free(res->body);
            free(res);
        }
        memset(s, 0, sizeof(*s));
    } else {
        s->result = res;
        s->done = 1;
    }
    pthread_mutex_unlock(&g_https_slots_mu);
    return NULL;
}

uint64_t redspine_android_https_start(
    const uint8_t *method_ptr, size_t method_len,
    const uint8_t *url_ptr, size_t url_len,
    const uint8_t *bearer_ptr, size_t bearer_len,
    const uint8_t *body_ptr, size_t body_len,
    uint32_t timeout_ms,
    const uint8_t *ca_file_ptr, size_t ca_file_len,
    const uint8_t *content_type_ptr, size_t content_type_len,
    const uint8_t *extra_headers_ptr, size_t extra_headers_len) {
    RpHttpsSlot *slot = NULL;
    pthread_mutex_lock(&g_https_slots_mu);
    for (size_t i = 0u; i < RP_HTTPS_SLOTS; i++) {
        if (!g_https_slots[i].used) { slot = &g_https_slots[i]; break; }
    }
    if (slot == NULL) {
        pthread_mutex_unlock(&g_https_slots_mu);
        rp_net_logw("https queue full (%u slots)", (unsigned)RP_HTTPS_SLOTS);
        return 0u;
    }
    memset(slot, 0, sizeof(*slot));
    slot->used = 1;
    slot->id = g_https_next_id++;
    if (g_https_next_id == 0u) g_https_next_id = 1u;
    slot->timeout_ms = timeout_ms == 0u ? 15000u : timeout_ms;
    slot->method = rp_copy_bytes(method_ptr, method_len); slot->method_len = method_len;
    slot->url = rp_copy_bytes(url_ptr, url_len); slot->url_len = url_len;
    slot->bearer = rp_copy_bytes(bearer_ptr, bearer_len); slot->bearer_len = bearer_len;
    slot->body = rp_copy_bytes(body_ptr, body_len); slot->body_len = body_len;
    slot->ca_file = rp_copy_bytes(ca_file_ptr, ca_file_len); slot->ca_file_len = ca_file_len;
    slot->content_type = rp_copy_bytes(content_type_ptr, content_type_len); slot->content_type_len = content_type_len;
    slot->extra_headers = rp_copy_bytes(extra_headers_ptr, extra_headers_len); slot->extra_headers_len = extra_headers_len;
    bool bad_args = (method_len > 0u && slot->method == NULL) || (url_len > 0u && slot->url == NULL) ||
        (bearer_len > 0u && slot->bearer == NULL) || (body_len > 0u && slot->body == NULL) ||
        (ca_file_len > 0u && slot->ca_file == NULL) || (content_type_len > 0u && slot->content_type == NULL) ||
        (extra_headers_len > 0u && slot->extra_headers == NULL);
    if (bad_args) {
        rp_https_slot_free_inputs(slot);
        memset(slot, 0, sizeof(*slot));
        pthread_mutex_unlock(&g_https_slots_mu);
        rp_net_logw("https start rejected: out of memory copying request");
        return 0u;
    }
    uint64_t id = slot->id;
    pthread_t th;
    if (pthread_create(&th, NULL, rp_https_slot_worker, slot) != 0) {
        rp_https_slot_free_inputs(slot);
        memset(slot, 0, sizeof(*slot));
        pthread_mutex_unlock(&g_https_slots_mu);
        rp_net_logw("https worker spawn failed (async)");
        return 0u;
    }
    pthread_detach(th);
    pthread_mutex_unlock(&g_https_slots_mu);
    return id;
}

void *redspine_android_https_poll(uint64_t id) {
    RpHttpResult *res = NULL;
    pthread_mutex_lock(&g_https_slots_mu);
    for (size_t i = 0u; i < RP_HTTPS_SLOTS; i++) {
        RpHttpsSlot *s = &g_https_slots[i];
        if (s->used && s->id == id && s->done) {
            res = s->result;
            memset(s, 0, sizeof(*s));
            break;
        }
    }
    pthread_mutex_unlock(&g_https_slots_mu);
    return res;
}

void redspine_android_https_cancel(uint64_t id) {
    pthread_mutex_lock(&g_https_slots_mu);
    for (size_t i = 0u; i < RP_HTTPS_SLOTS; i++) {
        RpHttpsSlot *s = &g_https_slots[i];
        if (s->used && s->id == id) {
            if (s->done) {
                if (s->result != NULL) {
                    free(s->result->body);
                    free(s->result);
                }
                memset(s, 0, sizeof(*s));
            } else {
                s->abandoned = 1;
                __atomic_store_n(&s->cancel, 1, __ATOMIC_RELEASE);
            }
            break;
        }
    }
    pthread_mutex_unlock(&g_https_slots_mu);
}

int64_t redspine_android_https_status(void *handle) {
    RpHttpResult *r = (RpHttpResult *)handle;
    return r != NULL ? r->status : -1;
}

int64_t redspine_android_https_error(void *handle, uint8_t *out, size_t out_cap) {
    RpHttpResult *r = (RpHttpResult *)handle;
    if (r == NULL) return 0;
    size_t n = strlen(r->error);
    if (out != NULL && out_cap > 0u) {
        size_t copy = n < out_cap ? n : out_cap;
        memcpy(out, r->error, copy);
        return (int64_t)copy;
    }
    return (int64_t)n;
}

uint64_t redspine_android_https_body_len(void *handle) {
    RpHttpResult *r = (RpHttpResult *)handle;
    return r != NULL ? (uint64_t)r->body_len : 0u;
}

uint64_t redspine_android_https_body_copy(void *handle, uint8_t *out, size_t out_cap) {
    RpHttpResult *r = (RpHttpResult *)handle;
    if (r == NULL || out == NULL || r->body == NULL || out_cap == 0u) return 0u;
    size_t copy = r->body_len < out_cap ? r->body_len : out_cap;
    memcpy(out, r->body, copy);
    return (uint64_t)copy;
}

void redspine_android_https_free(void *handle) {
    RpHttpResult *r = (RpHttpResult *)handle;
    if (r == NULL) return;
    free(r->body);
    free(r);
}

/* ------------------------------------------------------------------------- */
/* Android Keystore AES-256-GCM token encryption                             */
/* ------------------------------------------------------------------------- */

static const char k_hex[] = "0123456789abcdef";

static size_t rp_hex_encode(const uint8_t *src, size_t len, char *out, size_t cap) {
    if (cap < len * 2u) return 0u;
    for (size_t i = 0u; i < len; i++) {
        out[i * 2u] = k_hex[(src[i] >> 4u) & 0x0Fu];
        out[i * 2u + 1u] = k_hex[src[i] & 0x0Fu];
    }
    return len * 2u;
}

static int rp_hex_value(char c) {
    if (c >= '0' && c <= '9') return (int)(c - '0');
    if (c >= 'a' && c <= 'f') return (int)(c - 'a' + 10);
    if (c >= 'A' && c <= 'F') return (int)(c - 'A' + 10);
    return -1;
}

static size_t rp_hex_decode(const char *src, size_t len, uint8_t *out, size_t cap) {
    if ((len & 1u) != 0u || cap < len / 2u) return 0u;
    for (size_t i = 0u; i < len / 2u; i++) {
        int hi = rp_hex_value(src[i * 2u]);
        int lo = rp_hex_value(src[i * 2u + 1u]);
        if (hi < 0 || lo < 0) return 0u;
        out[i] = (uint8_t)((hi << 4) | lo);
    }
    return len / 2u;
}

static jmethodID rp_req_mid(JNIEnv *env, jclass cls, const char *name, const char *sig) {
    jmethodID m = rp_mid(env, cls, name, sig);
    if (m == NULL) __android_log_print(ANDROID_LOG_WARN, RP_LOG_TAG, "missing method %s%s", name, sig);
    return m;
}

/* Returns a local ref to the non-exportable AES key, generating it on first use. */
static jobject rp_keystore_key(JNIEnv *env, const char *alias_c) {
    jclass ks_cls = rp_class(env, "java/security/KeyStore");
    jmethodID ks_get = rp_smid(env, ks_cls, "getInstance", "(Ljava/lang/String;)Ljava/security/KeyStore;");
    jmethodID ks_load = rp_mid(env, ks_cls, "load", "(Ljava/io/InputStream;[C)V");
    jmethodID ks_has = rp_mid(env, ks_cls, "containsAlias", "(Ljava/lang/String;)Z");
    jmethodID ks_get_key = rp_mid(env, ks_cls, "getKey", "(Ljava/lang/String;[C)Ljava/security/Key;");
    if (ks_get == NULL || ks_load == NULL || ks_has == NULL || ks_get_key == NULL) return NULL;
    jstring provider = (*env)->NewStringUTF(env, "AndroidKeyStore");
    jobject ks = (*env)->CallStaticObjectMethod(env, ks_cls, ks_get, provider);
    if (rp_exc_text(env, NULL, 0u, NULL) || ks == NULL) return NULL;
    (*env)->CallVoidMethod(env, ks, ks_load, NULL, NULL);
    if (rp_exc_text(env, NULL, 0u, NULL)) return NULL;
    jstring alias = (*env)->NewStringUTF(env, alias_c);
    jboolean has = (*env)->CallBooleanMethod(env, ks, ks_has, alias);
    if (rp_exc_text(env, NULL, 0u, NULL)) return NULL;
    if (has == JNI_FALSE) {
        jclass kg_cls = rp_class(env, "javax/crypto/KeyGenerator");
        jmethodID kg_get = rp_smid(env, kg_cls, "getInstance", "(Ljava/lang/String;Ljava/lang/String;)Ljavax/crypto/KeyGenerator;");
        jmethodID kg_init = rp_mid(env, kg_cls, "init", "(Ljava/security/spec/AlgorithmParameterSpec;)V");
        jmethodID kg_gen = rp_mid(env, kg_cls, "generateKey", "()Ljavax/crypto/SecretKey;");
        jclass b_cls = rp_class(env, "android/security/keystore/KeyGenParameterSpec$Builder");
        jmethodID b_ctor = rp_mid(env, b_cls, "<init>", "(Ljava/lang/String;I)V");
        jmethodID b_modes = rp_mid(env, b_cls, "setBlockModes", "([Ljava/lang/String;)Landroid/security/keystore/KeyGenParameterSpec$Builder;");
        jmethodID b_pad = rp_mid(env, b_cls, "setEncryptionPaddings", "([Ljava/lang/String;)Landroid/security/keystore/KeyGenParameterSpec$Builder;");
        jmethodID b_size = rp_mid(env, b_cls, "setKeySize", "(I)Landroid/security/keystore/KeyGenParameterSpec$Builder;");
        jmethodID b_build = rp_mid(env, b_cls, "build", "()Landroid/security/keystore/KeyGenParameterSpec;");
        jclass str_cls = rp_class(env, "java/lang/String");
        if (kg_get == NULL || kg_init == NULL || kg_gen == NULL || b_ctor == NULL ||
            b_modes == NULL || b_pad == NULL || b_size == NULL || b_build == NULL || str_cls == NULL) {
            return NULL;
        }
        jstring aes = (*env)->NewStringUTF(env, "AES");
        jstring prov = (*env)->NewStringUTF(env, "AndroidKeyStore");
        jobject kg = (*env)->CallStaticObjectMethod(env, kg_cls, kg_get, aes, prov);
        if (rp_exc_text(env, NULL, 0u, NULL) || kg == NULL) return NULL;
        jobject builder = (*env)->NewObject(env, b_cls, b_ctor, alias, (jint)(1 | 2));
        if (rp_exc_text(env, NULL, 0u, NULL) || builder == NULL) return NULL;
        jobjectArray modes = (*env)->NewObjectArray(env, 1, str_cls, (*env)->NewStringUTF(env, "GCM"));
        jobjectArray pads = (*env)->NewObjectArray(env, 1, str_cls, (*env)->NewStringUTF(env, "NoPadding"));
        if (rp_exc_text(env, NULL, 0u, NULL) || modes == NULL || pads == NULL) return NULL;
        (*env)->CallObjectMethod(env, builder, b_modes, modes);
        (*env)->CallObjectMethod(env, builder, b_pad, pads);
        (*env)->CallObjectMethod(env, builder, b_size, (jint)256);
        jobject spec = (*env)->CallObjectMethod(env, builder, b_build);
        if (rp_exc_text(env, NULL, 0u, NULL) || spec == NULL) return NULL;
        (*env)->CallVoidMethod(env, kg, kg_init, spec);
        if (rp_exc_text(env, NULL, 0u, NULL)) return NULL;
        jobject generated = (*env)->CallObjectMethod(env, kg, kg_gen);
        if (rp_exc_text(env, NULL, 0u, NULL) || generated == NULL) return NULL;
    }
    jobject key = (*env)->CallObjectMethod(env, ks, ks_get_key, alias, NULL);
    if (rp_exc_text(env, NULL, 0u, NULL) || key == NULL) return NULL;
    return key;
}

uint64_t redspine_android_keystore_available(void) {
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    uint64_t ok = 0u;
    jclass ks_cls = rp_class(env, "java/security/KeyStore");
    jmethodID ks_get = rp_smid(env, ks_cls, "getInstance", "(Ljava/lang/String;)Ljava/security/KeyStore;");
    jmethodID ks_load = rp_mid(env, ks_cls, "load", "(Ljava/io/InputStream;[C)V");
    if (ks_get != NULL && ks_load != NULL) {
        jobject ks = (*env)->CallStaticObjectMethod(env, ks_cls, ks_get, (*env)->NewStringUTF(env, "AndroidKeyStore"));
        if (!rp_exc_text(env, NULL, 0u, NULL) && ks != NULL) {
            (*env)->CallVoidMethod(env, ks, ks_load, NULL, NULL);
            if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_keystore_delete(void) {
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    uint64_t ok = 0u;
    jclass ks_cls = rp_class(env, "java/security/KeyStore");
    jmethodID ks_get = rp_smid(env, ks_cls, "getInstance", "(Ljava/lang/String;)Ljava/security/KeyStore;");
    jmethodID ks_load = rp_mid(env, ks_cls, "load", "(Ljava/io/InputStream;[C)V");
    jmethodID ks_has = rp_mid(env, ks_cls, "containsAlias", "(Ljava/lang/String;)Z");
    jmethodID ks_del = rp_mid(env, ks_cls, "deleteEntry", "(Ljava/lang/String;)V");
    if (ks_get != NULL && ks_load != NULL && ks_has != NULL && ks_del != NULL) {
        jobject ks = (*env)->CallStaticObjectMethod(env, ks_cls, ks_get, (*env)->NewStringUTF(env, "AndroidKeyStore"));
        if (!rp_exc_text(env, NULL, 0u, NULL) && ks != NULL) {
            (*env)->CallVoidMethod(env, ks, ks_load, NULL, NULL);
            if (!rp_exc_text(env, NULL, 0u, NULL)) {
                jstring alias = (*env)->NewStringUTF(env, RP_KEY_ALIAS);
                jboolean has = (*env)->CallBooleanMethod(env, ks, ks_has, alias);
                if (!rp_exc_text(env, NULL, 0u, NULL)) {
                    if (has != JNI_FALSE) {
                        (*env)->CallVoidMethod(env, ks, ks_del, alias);
                        if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
                    } else {
                        ok = 1u;
                    }
                }
            }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_keystore_encrypt(
    const uint8_t *plain_ptr, size_t plain_len, uint8_t *out_ptr, size_t out_cap) {
    if (plain_ptr == NULL || plain_len == 0u || plain_len > 4096u || out_ptr == NULL || out_cap < 16u) return 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    uint64_t written = 0u;
    jobject key = rp_keystore_key(env, RP_KEY_ALIAS);
    if (key == NULL) goto done;
    jclass cipher_cls = rp_class(env, "javax/crypto/Cipher");
    jmethodID c_get = rp_smid(env, cipher_cls, "getInstance", "(Ljava/lang/String;)Ljavax/crypto/Cipher;");
    jmethodID c_init = rp_req_mid(env, cipher_cls, "init", "(ILjava/security/Key;)V");
    jmethodID c_iv = rp_mid(env, cipher_cls, "getIV", "()[B");
    jmethodID c_final = rp_mid(env, cipher_cls, "doFinal", "([B)[B");
    if (c_get == NULL || c_init == NULL || c_iv == NULL || c_final == NULL) goto done;
    jobject cipher = (*env)->CallStaticObjectMethod(env, cipher_cls, c_get, (*env)->NewStringUTF(env, "AES/GCM/NoPadding"));
    if (rp_exc_text(env, NULL, 0u, NULL) || cipher == NULL) goto done;
    (*env)->CallVoidMethod(env, cipher, c_init, (jint)1, key);
    if (rp_exc_text(env, NULL, 0u, NULL)) goto done;
    jbyteArray iv = (jbyteArray)(*env)->CallObjectMethod(env, cipher, c_iv);
    if (rp_exc_text(env, NULL, 0u, NULL) || iv == NULL) goto done;
    jbyteArray plain_arr = rp_new_jbytes(env, plain_ptr, plain_len);
    if (plain_arr == NULL) goto done;
    jbyteArray ct = (jbyteArray)(*env)->CallObjectMethod(env, cipher, c_final, plain_arr);
    if (rp_exc_text(env, NULL, 0u, NULL) || ct == NULL) goto done;
    jsize iv_len = (*env)->GetArrayLength(env, iv);
    jsize ct_len = (*env)->GetArrayLength(env, ct);
    if (iv_len <= 0 || iv_len > 64 || ct_len <= 0 || ct_len > 4096) goto done;
    uint8_t iv_bytes[64];
    uint8_t ct_bytes[4096];
    (*env)->GetByteArrayRegion(env, iv, 0, iv_len, (jbyte *)iv_bytes);
    (*env)->GetByteArrayRegion(env, ct, 0, ct_len, (jbyte *)ct_bytes);
    if (rp_exc_text(env, NULL, 0u, NULL)) goto done;
    size_t needed = 3u + (size_t)iv_len * 2u + 1u + (size_t)ct_len * 2u;
    if (needed > out_cap) goto done;
    memcpy(out_ptr, "v1:", 3u);
    size_t off = 3u;
    off += rp_hex_encode(iv_bytes, (size_t)iv_len, (char *)(out_ptr + off), out_cap - off);
    out_ptr[off++] = ':';
    off += rp_hex_encode(ct_bytes, (size_t)ct_len, (char *)(out_ptr + off), out_cap - off);
    written = (uint64_t)off;

done:
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return written;
}

uint64_t redspine_android_keystore_decrypt(
    const uint8_t *enc_ptr, size_t enc_len, uint8_t *out_ptr, size_t out_cap) {
    if (enc_ptr == NULL || out_ptr == NULL || out_cap == 0u || enc_len < 6u || enc_len > 16384u) return 0u;
    if (memcmp(enc_ptr, "v1:", 3u) != 0) return 0u;
    size_t colon = 0u;
    for (size_t i = 3u; i < enc_len; i++) {
        if (enc_ptr[i] == ':') { colon = i; break; }
    }
    if (colon == 0u || colon <= 3u || colon + 1u >= enc_len) return 0u;
    size_t iv_hex = colon - 3u;
    size_t ct_hex = enc_len - colon - 1u;
    if ((iv_hex & 1u) != 0u || (ct_hex & 1u) != 0u || iv_hex / 2u > 64u || ct_hex / 2u > 4096u) return 0u;
    uint8_t iv_bytes[64];
    uint8_t ct_bytes[4096];
    if (rp_hex_decode((const char *)(enc_ptr + 3u), iv_hex, iv_bytes, sizeof(iv_bytes)) != iv_hex / 2u) return 0u;
    if (rp_hex_decode((const char *)(enc_ptr + colon + 1u), ct_hex, ct_bytes, sizeof(ct_bytes)) != ct_hex / 2u) return 0u;

    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    uint64_t written = 0u;
    jobject key = rp_keystore_key(env, RP_KEY_ALIAS);
    if (key == NULL) goto done;
    jclass cipher_cls = rp_class(env, "javax/crypto/Cipher");
    jmethodID c_get = rp_smid(env, cipher_cls, "getInstance", "(Ljava/lang/String;)Ljavax/crypto/Cipher;");
    jmethodID c_init = rp_req_mid(env, cipher_cls, "init", "(ILjava/security/Key;Ljava/security/spec/AlgorithmParameterSpec;)V");
    jmethodID c_final = rp_mid(env, cipher_cls, "doFinal", "([B)[B");
    jclass gcm_cls = rp_class(env, "javax/crypto/spec/GCMParameterSpec");
    jmethodID gcm_ctor = rp_mid(env, gcm_cls, "<init>", "(I[B)V");
    if (c_get == NULL || c_init == NULL || c_final == NULL || gcm_ctor == NULL) goto done;
    jobject cipher = (*env)->CallStaticObjectMethod(env, cipher_cls, c_get, (*env)->NewStringUTF(env, "AES/GCM/NoPadding"));
    if (rp_exc_text(env, NULL, 0u, NULL) || cipher == NULL) goto done;
    jbyteArray iv_arr = rp_new_jbytes(env, iv_bytes, iv_hex / 2u);
    if (iv_arr == NULL) goto done;
    jobject spec = (*env)->NewObject(env, gcm_cls, gcm_ctor, (jint)128, iv_arr);
    if (rp_exc_text(env, NULL, 0u, NULL) || spec == NULL) goto done;
    (*env)->CallVoidMethod(env, cipher, c_init, (jint)2, key, spec);
    if (rp_exc_text(env, NULL, 0u, NULL)) goto done;
    jbyteArray ct_arr = rp_new_jbytes(env, ct_bytes, ct_hex / 2u);
    if (ct_arr == NULL) goto done;
    jbyteArray plain_arr = (jbyteArray)(*env)->CallObjectMethod(env, cipher, c_final, ct_arr);
    if (rp_exc_text(env, NULL, 0u, NULL) || plain_arr == NULL) goto done;
    jsize plain_len = (*env)->GetArrayLength(env, plain_arr);
    if (plain_len <= 0 || (size_t)plain_len > out_cap) goto done;
    (*env)->GetByteArrayRegion(env, plain_arr, 0, plain_len, (jbyte *)out_ptr);
    if (rp_exc_text(env, NULL, 0u, NULL)) goto done;
    written = (uint64_t)plain_len;

done:
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return written;
}

/* Decodes a PNG/JPEG/etc. image with Android BitmapFactory into RGBA pixels.
 * Returns ((width << 32) | height) for the decoded (and optionally downscaled)
 * image, or 0 on failure. The longest side is capped at max_dim so out_len must
 * be at least max_dim * max_dim * 4 bytes. */
uint64_t redspine_android_decode_image(
    const uint8_t *data, size_t data_len, uint8_t *out, uint64_t out_len, uint32_t max_dim) {
    if (data == NULL || data_len == 0u || data_len > (size_t)INT_MAX || out == NULL ||
        out_len == 0u || max_dim == 0u || max_dim > 2048u) {
        return 0u;
    }
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) {
        rp_detach_env(attached);
        return 0u;
    }
    uint64_t packed = 0u;
    uint32_t max_h = (max_dim > 256u) ? 6144u : max_dim;
    jclass factory = rp_class(env, "android/graphics/BitmapFactory");
    jclass bitmap_cls = rp_class(env, "android/graphics/Bitmap");
    jobject bmp = NULL;
    jobject cur = NULL;
    if (factory == NULL || bitmap_cls == NULL) goto done;
    jmethodID decode = rp_smid(env, factory, "decodeByteArray", "([BII)Landroid/graphics/Bitmap;");
    jmethodID decode_opts = rp_smid(env, factory, "decodeByteArray", "([BIILandroid/graphics/BitmapFactory$Options;)Landroid/graphics/Bitmap;");
    jmethodID get_w = rp_mid(env, bitmap_cls, "getWidth", "()I");
    jmethodID get_h = rp_mid(env, bitmap_cls, "getHeight", "()I");
    if ((decode == NULL && decode_opts == NULL) || get_w == NULL || get_h == NULL) goto done;
    jbyteArray arr = rp_new_jbytes(env, data, data_len);
    if (arr == NULL) goto done;

    bool decoded = false;
    if (decode_opts != NULL) {
        jclass opts_cls = rp_class(env, "android/graphics/BitmapFactory$Options");
        if (opts_cls != NULL) {
            jmethodID opts_ctor = rp_mid(env, opts_cls, "<init>", "()V");
            jfieldID f_just = (*env)->GetFieldID(env, opts_cls, "inJustDecodeBounds", "Z");
            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
            jfieldID f_sample = (*env)->GetFieldID(env, opts_cls, "inSampleSize", "I");
            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
            jfieldID f_out_w = (*env)->GetFieldID(env, opts_cls, "outWidth", "I");
            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
            jfieldID f_out_h = (*env)->GetFieldID(env, opts_cls, "outHeight", "I");
            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
            jfieldID f_pref = (*env)->GetFieldID(env, opts_cls, "inPreferredConfig", "Landroid/graphics/Bitmap$Config;");
            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
            if (opts_ctor != NULL && f_just != NULL && f_sample != NULL && f_out_w != NULL && f_out_h != NULL) {
                jobject opts = (*env)->NewObject(env, opts_cls, opts_ctor);
                if (rp_exc_text(env, NULL, 0u, NULL)) opts = NULL;
                if (opts != NULL) {
                    (*env)->SetBooleanField(env, opts, f_just, JNI_TRUE);
                    if (!rp_exc_text(env, NULL, 0u, NULL)) {
                        jobject probe = (*env)->CallStaticObjectMethod(env, factory, decode_opts, arr, (jint)0, (jint)data_len, opts);
                        bool probe_exc = rp_exc_text(env, NULL, 0u, NULL);
                        if (probe != NULL) (*env)->DeleteLocalRef(env, probe);
                        if (!probe_exc) {
                            jint out_w = (*env)->GetIntField(env, opts, f_out_w);
                            jint out_h = (*env)->GetIntField(env, opts, f_out_h);
                            if (!rp_exc_text(env, NULL, 0u, NULL) && out_w > 0 && out_h > 0) {
                                uint32_t sample = 1u;
                                uint64_t limit = (out_len > UINT64_MAX / 2u) ? UINT64_MAX : out_len * 2u;
                                while (sample < 16u) {
                                    uint64_t sw = (uint64_t)out_w / (uint64_t)sample;
                                    uint64_t sh = (uint64_t)out_h / (uint64_t)sample;
                                    bool too_big = false;
                                    if (sw > 0u && sh > 0u) {
                                        uint64_t row_bytes = sw * 4u;
                                        if (sh > limit / row_bytes) too_big = true;
                                    }
                                    if (!too_big && sw <= (uint64_t)max_dim * 2u && sh <= (uint64_t)max_h * 2u) break;
                                    sample *= 2u;
                                }
                                (*env)->SetBooleanField(env, opts, f_just, JNI_FALSE);
                                (*env)->SetIntField(env, opts, f_sample, (jint)sample);
                                if (!rp_exc_text(env, NULL, 0u, NULL)) {
                                    if (f_pref != NULL) {
                                        jclass cfg_cls = rp_class(env, "android/graphics/Bitmap$Config");
                                        if (cfg_cls != NULL) {
                                            jfieldID f_argb = (*env)->GetStaticFieldID(env, cfg_cls, "ARGB_8888", "Landroid/graphics/Bitmap$Config;");
                                            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
                                            if (f_argb != NULL) {
                                                jobject cfg = (*env)->GetStaticObjectField(env, cfg_cls, f_argb);
                                                if (rp_exc_text(env, NULL, 0u, NULL)) cfg = NULL;
                                                if (cfg != NULL) {
                                                    (*env)->SetObjectField(env, opts, f_pref, cfg);
                                                    (void)rp_exc_text(env, NULL, 0u, NULL);
                                                }
                                            }
                                        }
                                    }
                                    bmp = (*env)->CallStaticObjectMethod(env, factory, decode_opts, arr, (jint)0, (jint)data_len, opts);
                                    if (rp_exc_text(env, NULL, 0u, NULL)) bmp = NULL;
                                    if (bmp != NULL) decoded = true;
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    if (!decoded) {
        if (decode == NULL) goto done;
        bmp = (*env)->CallStaticObjectMethod(env, factory, decode, arr, (jint)0, (jint)data_len);
        if (rp_exc_text(env, NULL, 0u, "Bitmap decode failed") || bmp == NULL) goto done;
    }
    cur = bmp;
    jint iw = (*env)->CallIntMethod(env, bmp, get_w);
    jint ih = (*env)->CallIntMethod(env, bmp, get_h);
    if (rp_exc_text(env, NULL, 0u, NULL) || iw <= 0 || ih <= 0) goto done;
    uint32_t w = (uint32_t)iw;
    uint32_t h = (uint32_t)ih;
    uint32_t nw = w;
    uint32_t nh = h;
    if (nw > max_dim) {
        nh = (uint32_t)(((uint64_t)nh * (uint64_t)max_dim) / (uint64_t)nw);
        nw = max_dim;
    }
    if (nh > max_h) {
        nw = (uint32_t)(((uint64_t)nw * (uint64_t)max_h) / (uint64_t)nh);
        nh = max_h;
    }
    if (nw == 0u) nw = 1u;
    if (nh == 0u) nh = 1u;
    while ((uint64_t)nw * (uint64_t)nh * 4u > out_len && (nw > 1u || nh > 1u)) {
        if (nw >= nh && nw > 1u) {
            nw = nw * 3u / 4u;
            nh = (uint32_t)(((uint64_t)h * (uint64_t)nw) / (uint64_t)w);
        } else if (nh > 1u) {
            nh = nh * 3u / 4u;
            nw = (uint32_t)(((uint64_t)w * (uint64_t)nh) / (uint64_t)h);
        }
        if (nw == 0u) nw = 1u;
        if (nh == 0u) nh = 1u;
    }
    if (nw != w || nh != h) {
        jmethodID scale = rp_smid(env, bitmap_cls, "createScaledBitmap", "(Landroid/graphics/Bitmap;IIZ)Landroid/graphics/Bitmap;");
        if (scale == NULL) goto done;
        jobject sb = (*env)->CallStaticObjectMethod(env, bitmap_cls, scale, bmp, (jint)nw, (jint)nh, (jboolean)1);
        if (rp_exc_text(env, NULL, 0u, "Bitmap scale failed") || sb == NULL) goto done;
        cur = sb;
        w = nw;
        h = nh;
    }
    AndroidBitmapInfo info;
    memset(&info, 0, sizeof(info));
    if (AndroidBitmap_getInfo(env, cur, &info) != 0) goto done;
    if (info.format != ANDROID_BITMAP_FORMAT_RGBA_8888 || info.width == 0u || info.height == 0u) goto done;
    uint64_t need = (uint64_t)info.width * (uint64_t)info.height * 4u;
    if (need > out_len) goto done;
    void *pixels = NULL;
    if (AndroidBitmap_lockPixels(env, cur, &pixels) != 0 || pixels == NULL) goto done;
    for (uint32_t y = 0u; y < info.height; y++) {
        memcpy(out + (size_t)y * (size_t)info.width * 4u,
               (const uint8_t *)pixels + (size_t)y * (size_t)info.stride,
               (size_t)info.width * 4u);
    }
    (void)AndroidBitmap_unlockPixels(env, cur);
    packed = ((uint64_t)info.width << 32) | (uint64_t)info.height;

done:
    if (bitmap_cls != NULL && (cur != NULL || bmp != NULL)) {
        jmethodID recycle = rp_mid(env, bitmap_cls, "recycle", "()V");
        if (recycle != NULL) {
            if (cur != NULL) {
                (*env)->CallVoidMethod(env, cur, recycle);
                (void)rp_exc_text(env, NULL, 0u, NULL);
            }
            if (bmp != NULL && bmp != cur) {
                (*env)->CallVoidMethod(env, bmp, recycle);
                (void)rp_exc_text(env, NULL, 0u, NULL);
            }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return packed;
}

/* Full-decode + crop fallback for formats BitmapRegionDecoder cannot decode (for example
 * AVIF regions). Decodes a sampled full bitmap, crops the requested vertical band, and
 * downscales to fit max_dim/out_len. Runs in its own local-reference frame. */
static uint64_t rp_decode_image_region_fallback(
    JNIEnv *env, const uint8_t *data, size_t data_len, uint8_t *out, uint64_t out_len,
    uint32_t max_dim, uint32_t crop_y, uint32_t crop_h) {
    if (data == NULL || data_len == 0u || data_len > (size_t)INT_MAX || out == NULL ||
        out_len == 0u || max_dim == 0u || max_dim > 2048u || crop_h == 0u) {
        return 0u;
    }
    if ((*env)->PushLocalFrame(env, 64) != 0) return 0u;
    uint64_t packed = 0u;
    jclass factory = rp_class(env, "android/graphics/BitmapFactory");
    jclass bitmap_cls = rp_class(env, "android/graphics/Bitmap");
    jobject full = NULL;
    jobject crop = NULL;
    jobject scaled = NULL;
    if (factory == NULL || bitmap_cls == NULL) goto done;
    jmethodID decode_opts = rp_smid(env, factory, "decodeByteArray", "([BIILandroid/graphics/BitmapFactory$Options;)Landroid/graphics/Bitmap;");
    jmethodID get_w = rp_mid(env, bitmap_cls, "getWidth", "()I");
    jmethodID get_h = rp_mid(env, bitmap_cls, "getHeight", "()I");
    jmethodID create_bitmap = rp_smid(env, bitmap_cls, "createBitmap", "(Landroid/graphics/Bitmap;IIII)Landroid/graphics/Bitmap;");
    jmethodID scale_bmp = rp_smid(env, bitmap_cls, "createScaledBitmap", "(Landroid/graphics/Bitmap;IIZ)Landroid/graphics/Bitmap;");
    jclass opts_cls = rp_class(env, "android/graphics/BitmapFactory$Options");
    if (decode_opts == NULL || get_w == NULL || get_h == NULL || create_bitmap == NULL ||
        scale_bmp == NULL || opts_cls == NULL) goto done;
    jmethodID opts_ctor = rp_mid(env, opts_cls, "<init>", "()V");
    jfieldID f_just = (*env)->GetFieldID(env, opts_cls, "inJustDecodeBounds", "Z");
    if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
    jfieldID f_sample = (*env)->GetFieldID(env, opts_cls, "inSampleSize", "I");
    if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
    jfieldID f_out_w = (*env)->GetFieldID(env, opts_cls, "outWidth", "I");
    if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
    jfieldID f_out_h = (*env)->GetFieldID(env, opts_cls, "outHeight", "I");
    if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
    jfieldID f_pref = (*env)->GetFieldID(env, opts_cls, "inPreferredConfig", "Landroid/graphics/Bitmap$Config;");
    if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
    if (opts_ctor == NULL || f_just == NULL || f_sample == NULL || f_out_w == NULL || f_out_h == NULL) goto done;
    jbyteArray arr = rp_new_jbytes(env, data, data_len);
    if (arr == NULL) goto done;
    jobject opts = (*env)->NewObject(env, opts_cls, opts_ctor);
    if (rp_exc_text(env, NULL, 0u, NULL) || opts == NULL) goto done;
    (*env)->SetBooleanField(env, opts, f_just, JNI_TRUE);
    (*env)->SetIntField(env, opts, f_sample, (jint)1);
    jobject probe = (*env)->CallStaticObjectMethod(env, factory, decode_opts, arr, (jint)0, (jint)data_len, opts);
    if (rp_exc_text(env, NULL, 0u, NULL)) goto done;
    if (probe != NULL) (*env)->DeleteLocalRef(env, probe);
    jint full_w = (*env)->GetIntField(env, opts, f_out_w);
    jint full_h = (*env)->GetIntField(env, opts, f_out_h);
    if (rp_exc_text(env, NULL, 0u, NULL) || full_w <= 0 || full_h <= 0) goto done;
    if ((uint64_t)crop_y >= (uint64_t)full_h) goto done;
    uint64_t bottom = (uint64_t)crop_y + (uint64_t)crop_h;
    if (bottom > (uint64_t)full_h) bottom = (uint64_t)full_h;
    if (bottom <= (uint64_t)crop_y) goto done;
    uint32_t sample = 1u;
    while (sample < 16u) {
        uint64_t sw = (uint64_t)full_w / (uint64_t)sample;
        uint64_t sh = (uint64_t)full_h / (uint64_t)sample;
        if (sw == 0u) sw = 1u;
        if (sh == 0u) sh = 1u;
        if (sw <= (uint64_t)max_dim && sh <= 8192u && sw * sh <= 8000000u) break;
        sample *= 2u;
    }
    (*env)->SetBooleanField(env, opts, f_just, JNI_FALSE);
    (*env)->SetIntField(env, opts, f_sample, (jint)sample);
    if (f_pref != NULL) {
        jclass cfg_cls = rp_class(env, "android/graphics/Bitmap$Config");
        if (cfg_cls != NULL) {
            jfieldID f_argb = (*env)->GetStaticFieldID(env, cfg_cls, "ARGB_8888", "Landroid/graphics/Bitmap$Config;");
            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
            if (f_argb != NULL) {
                jobject cfg = (*env)->GetStaticObjectField(env, cfg_cls, f_argb);
                if (rp_exc_text(env, NULL, 0u, NULL)) cfg = NULL;
                if (cfg != NULL) {
                    (*env)->SetObjectField(env, opts, f_pref, cfg);
                    (void)rp_exc_text(env, NULL, 0u, NULL);
                }
            }
        }
    }
    full = (*env)->CallStaticObjectMethod(env, factory, decode_opts, arr, (jint)0, (jint)data_len, opts);
    if (rp_exc_text(env, NULL, 0u, NULL) || full == NULL) goto done;
    jint dw = (*env)->CallIntMethod(env, full, get_w);
    jint dh = (*env)->CallIntMethod(env, full, get_h);
    if (rp_exc_text(env, NULL, 0u, NULL) || dw <= 0 || dh <= 0) goto done;
    uint64_t y0 = ((uint64_t)crop_y * (uint64_t)dh) / (uint64_t)full_h;
    uint64_t y1 = (bottom * (uint64_t)dh + (uint64_t)full_h - 1u) / (uint64_t)full_h;
    if (y1 > (uint64_t)dh) y1 = (uint64_t)dh;
    if (y1 <= y0) {
        if (y0 >= (uint64_t)dh) y0 = (uint64_t)dh - 1u;
        y1 = y0 + 1u;
    }
    crop = (*env)->CallStaticObjectMethod(env, bitmap_cls, create_bitmap, full, (jint)0, (jint)y0, (jint)dw, (jint)(y1 - y0));
    if (rp_exc_text(env, NULL, 0u, "Bitmap crop failed") || crop == NULL) goto done;
    uint32_t w = (uint32_t)dw;
    uint32_t h = (uint32_t)(y1 - y0);
    uint32_t nw = w;
    uint32_t nh = h;
    if (nw > max_dim) {
        nh = (uint32_t)(((uint64_t)nh * (uint64_t)max_dim) / (uint64_t)nw);
        nw = max_dim;
    }
    if (nh > max_dim) {
        nw = (uint32_t)(((uint64_t)nw * (uint64_t)max_dim) / (uint64_t)nh);
        nh = max_dim;
    }
    if (nw == 0u) nw = 1u;
    if (nh == 0u) nh = 1u;
    while ((uint64_t)nw * (uint64_t)nh * 4u > out_len && (nw > 1u || nh > 1u)) {
        if (nw >= nh && nw > 1u) {
            nw = nw * 3u / 4u;
            nh = (uint32_t)(((uint64_t)h * (uint64_t)nw) / (uint64_t)w);
        } else if (nh > 1u) {
            nh = nh * 3u / 4u;
            nw = (uint32_t)(((uint64_t)w * (uint64_t)nh) / (uint64_t)h);
        }
        if (nw == 0u) nw = 1u;
        if (nh == 0u) nh = 1u;
    }
    jobject final_bmp = crop;
    if (nw != w || nh != h) {
        scaled = (*env)->CallStaticObjectMethod(env, bitmap_cls, scale_bmp, crop, (jint)nw, (jint)nh, (jboolean)1);
        if (rp_exc_text(env, NULL, 0u, "Bitmap scale failed") || scaled == NULL) goto done;
        final_bmp = scaled;
    }
    AndroidBitmapInfo info;
    memset(&info, 0, sizeof(info));
    if (AndroidBitmap_getInfo(env, final_bmp, &info) != 0) goto done;
    if (info.format != ANDROID_BITMAP_FORMAT_RGBA_8888 || info.width == 0u || info.height == 0u) goto done;
    uint64_t need = (uint64_t)info.width * (uint64_t)info.height * 4u;
    if (need > out_len) goto done;
    void *pixels = NULL;
    if (AndroidBitmap_lockPixels(env, final_bmp, &pixels) != 0 || pixels == NULL) goto done;
    for (uint32_t yy = 0u; yy < info.height; yy++) {
        memcpy(out + (size_t)yy * (size_t)info.width * 4u,
               (const uint8_t *)pixels + (size_t)yy * (size_t)info.stride,
               (size_t)info.width * 4u);
    }
    (void)AndroidBitmap_unlockPixels(env, final_bmp);
    packed = ((uint64_t)info.width << 32) | (uint64_t)info.height;
done:
    if (bitmap_cls != NULL) {
        jmethodID recycle = rp_mid(env, bitmap_cls, "recycle", "()V");
        if (recycle != NULL) {
            if (scaled != NULL) { (*env)->CallVoidMethod(env, scaled, recycle); (void)rp_exc_text(env, NULL, 0u, NULL); }
            if (crop != NULL && crop != scaled) { (*env)->CallVoidMethod(env, crop, recycle); (void)rp_exc_text(env, NULL, 0u, NULL); }
            if (full != NULL && full != crop && full != scaled) { (*env)->CallVoidMethod(env, full, recycle); (void)rp_exc_text(env, NULL, 0u, NULL); }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    return packed;
}

/* Decodes a vertical crop region of an image using Android BitmapRegionDecoder.
 * Returns ((width << 32) | height) for the decoded (and optionally downscaled)
 * region, or 0 on any error (safe no-crash fallback). */
uint64_t redspine_android_decode_image_region(
    const uint8_t *data, size_t data_len, uint8_t *out, uint64_t out_len,
    uint32_t max_dim, uint32_t crop_y, uint32_t crop_h) {
    if (data == NULL || data_len == 0u || data_len > (size_t)INT_MAX || out == NULL ||
        out_len == 0u || max_dim == 0u || max_dim > 2048u || crop_h == 0u) {
        return 0u;
    }
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) {
        rp_detach_env(attached);
        return 0u;
    }
    uint64_t packed = 0u;
    jclass region_cls = rp_class(env, "android/graphics/BitmapRegionDecoder");
    jclass bitmap_cls = rp_class(env, "android/graphics/Bitmap");
    jclass rect_cls = rp_class(env, "android/graphics/Rect");
    jclass opts_cls = rp_class(env, "android/graphics/BitmapFactory$Options");
    jobject dec = NULL;
    jobject bmp = NULL;
    jobject cur = NULL;
    jmethodID dec_recycle = NULL;
    if (region_cls == NULL || bitmap_cls == NULL || rect_cls == NULL || opts_cls == NULL) goto done;
    jmethodID new_inst = rp_smid(env, region_cls, "newInstance", "([BIIZ)Landroid/graphics/BitmapRegionDecoder;");
    jmethodID dec_w = rp_mid(env, region_cls, "getWidth", "()I");
    jmethodID dec_h = rp_mid(env, region_cls, "getHeight", "()I");
    jmethodID dec_region = rp_mid(env, region_cls, "decodeRegion", "(Landroid/graphics/Rect;Landroid/graphics/BitmapFactory$Options;)Landroid/graphics/Bitmap;");
    dec_recycle = rp_mid(env, region_cls, "recycle", "()V");
    jmethodID rect_ctor = rp_mid(env, rect_cls, "<init>", "(IIII)V");
    jmethodID opts_ctor = rp_mid(env, opts_cls, "<init>", "()V");
    jfieldID f_sample = (*env)->GetFieldID(env, opts_cls, "inSampleSize", "I");
    if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
    jfieldID f_pref = (*env)->GetFieldID(env, opts_cls, "inPreferredConfig", "Landroid/graphics/Bitmap$Config;");
    if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
    jmethodID bmp_w = rp_mid(env, bitmap_cls, "getWidth", "()I");
    jmethodID bmp_h = rp_mid(env, bitmap_cls, "getHeight", "()I");
    if (new_inst == NULL || dec_w == NULL || dec_h == NULL || dec_region == NULL || dec_recycle == NULL ||
        rect_ctor == NULL || opts_ctor == NULL || f_sample == NULL || bmp_w == NULL || bmp_h == NULL) goto done;
    jbyteArray arr = rp_new_jbytes(env, data, data_len);
    if (arr == NULL) goto done;
    dec = (*env)->CallStaticObjectMethod(env, region_cls, new_inst, arr, (jint)0, (jint)data_len, (jboolean)JNI_FALSE);
    if (rp_exc_text(env, NULL, 0u, "Region decoder open failed") || dec == NULL) goto done;
    jint sw = (*env)->CallIntMethod(env, dec, dec_w);
    jint sh = (*env)->CallIntMethod(env, dec, dec_h);
    if (rp_exc_text(env, NULL, 0u, NULL) || sw <= 0 || sh <= 0) goto done;
    uint64_t cy = (uint64_t)crop_y;
    if (cy >= (uint64_t)sh) goto done;
    uint64_t bottom64 = cy + (uint64_t)crop_h;
    if (bottom64 > (uint64_t)sh) bottom64 = (uint64_t)sh;
    uint64_t region_h = bottom64 - cy;
    if (region_h == 0u) goto done;
    uint32_t region_w = (uint32_t)sw;
    jobject rect = (*env)->NewObject(env, rect_cls, rect_ctor, (jint)0, (jint)cy, (jint)sw, (jint)bottom64);
    if (rp_exc_text(env, NULL, 0u, "Rect create failed") || rect == NULL) goto done;
    jobject opts = (*env)->NewObject(env, opts_cls, opts_ctor);
    if (rp_exc_text(env, NULL, 0u, "Options create failed") || opts == NULL) goto done;
    uint32_t sample = 1u;
    if ((uint64_t)region_w > (uint64_t)max_dim ||
        (uint64_t)region_w * region_h * 4u > out_len) {
        while (sample < 16u) {
            uint64_t rw = (uint64_t)region_w / (uint64_t)sample;
            uint64_t rh = region_h / (uint64_t)sample;
            if (rw > 0u && rh > 0u && rw <= (uint64_t)max_dim && rw * rh * 4u <= out_len) break;
            sample *= 2u;
        }
    }
    (*env)->SetIntField(env, opts, f_sample, (jint)sample);
    if (rp_exc_text(env, NULL, 0u, NULL)) goto done;
    if (f_pref != NULL) {
        jclass cfg_cls = rp_class(env, "android/graphics/Bitmap$Config");
        if (cfg_cls != NULL) {
            jfieldID f_argb = (*env)->GetStaticFieldID(env, cfg_cls, "ARGB_8888", "Landroid/graphics/Bitmap$Config;");
            if ((*env)->ExceptionCheck(env)) rp_exc_text(env, NULL, 0u, NULL);
            if (f_argb != NULL) {
                jobject cfg = (*env)->GetStaticObjectField(env, cfg_cls, f_argb);
                if (rp_exc_text(env, NULL, 0u, NULL)) cfg = NULL;
                if (cfg != NULL) {
                    (*env)->SetObjectField(env, opts, f_pref, cfg);
                    (void)rp_exc_text(env, NULL, 0u, NULL);
                }
            }
        }
    }
    bmp = (*env)->CallObjectMethod(env, dec, dec_region, rect, opts);
    if (rp_exc_text(env, NULL, 0u, "Region decode failed") || bmp == NULL) goto done;
    cur = bmp;
    jint iw = (*env)->CallIntMethod(env, bmp, bmp_w);
    jint ih = (*env)->CallIntMethod(env, bmp, bmp_h);
    if (rp_exc_text(env, NULL, 0u, NULL) || iw <= 0 || ih <= 0) goto done;
    uint32_t w = (uint32_t)iw;
    uint32_t h = (uint32_t)ih;
    uint32_t nw = w;
    uint32_t nh = h;
    if (nw > max_dim) {
        nh = (uint32_t)(((uint64_t)nh * (uint64_t)max_dim) / (uint64_t)nw);
        nw = max_dim;
    }
    if (nh > max_dim) {
        nw = (uint32_t)(((uint64_t)nw * (uint64_t)max_dim) / (uint64_t)nh);
        nh = max_dim;
    }
    if (nw == 0u) nw = 1u;
    if (nh == 0u) nh = 1u;
    while ((uint64_t)nw * (uint64_t)nh * 4u > out_len && (nw > 1u || nh > 1u)) {
        if (nw >= nh && nw > 1u) {
            nw = nw * 3u / 4u;
            nh = (uint32_t)(((uint64_t)h * (uint64_t)nw) / (uint64_t)w);
        } else if (nh > 1u) {
            nh = nh * 3u / 4u;
            nw = (uint32_t)(((uint64_t)w * (uint64_t)nh) / (uint64_t)h);
        }
        if (nw == 0u) nw = 1u;
        if (nh == 0u) nh = 1u;
    }
    if (nw != w || nh != h) {
        jmethodID scale = rp_smid(env, bitmap_cls, "createScaledBitmap", "(Landroid/graphics/Bitmap;IIZ)Landroid/graphics/Bitmap;");
        if (scale == NULL) goto done;
        jobject sb = (*env)->CallStaticObjectMethod(env, bitmap_cls, scale, bmp, (jint)nw, (jint)nh, (jboolean)1);
        if (rp_exc_text(env, NULL, 0u, "Bitmap scale failed") || sb == NULL) goto done;
        cur = sb;
        w = nw;
        h = nh;
        jmethodID bmp_recycle = rp_mid(env, bitmap_cls, "recycle", "()V");
        if (bmp_recycle != NULL) {
            (*env)->CallVoidMethod(env, bmp, bmp_recycle);
            (void)rp_exc_text(env, NULL, 0u, NULL);
        }
        bmp = NULL;
    }
    AndroidBitmapInfo info;
    memset(&info, 0, sizeof(info));
    if (AndroidBitmap_getInfo(env, cur, &info) != 0) goto done;
    if (info.format != ANDROID_BITMAP_FORMAT_RGBA_8888 || info.width == 0u || info.height == 0u) goto done;
    uint64_t need = (uint64_t)info.width * (uint64_t)info.height * 4u;
    if (need > out_len) goto done;
    void *pixels = NULL;
    if (AndroidBitmap_lockPixels(env, cur, &pixels) != 0 || pixels == NULL) goto done;
    for (uint32_t y = 0u; y < info.height; y++) {
        memcpy(out + (size_t)y * (size_t)info.width * 4u,
               (const uint8_t *)pixels + (size_t)y * (size_t)info.stride,
               (size_t)info.width * 4u);
    }
    (void)AndroidBitmap_unlockPixels(env, cur);
    packed = ((uint64_t)info.width << 32) | (uint64_t)info.height;

done:
    if (packed == 0u) {
        packed = rp_decode_image_region_fallback(env, data, data_len, out, out_len, max_dim, crop_y, crop_h);
    }
    if (dec != NULL && dec_recycle != NULL) {
        (*env)->CallVoidMethod(env, dec, dec_recycle);
        (void)rp_exc_text(env, NULL, 0u, NULL);
    }
    if (bitmap_cls != NULL && (cur != NULL || bmp != NULL)) {
        jmethodID recycle = rp_mid(env, bitmap_cls, "recycle", "()V");
        if (recycle != NULL) {
            if (cur != NULL) {
                (*env)->CallVoidMethod(env, cur, recycle);
                (void)rp_exc_text(env, NULL, 0u, NULL);
            }
            if (bmp != NULL && bmp != cur) {
                (*env)->CallVoidMethod(env, bmp, recycle);
                (void)rp_exc_text(env, NULL, 0u, NULL);
            }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return packed;
}

/* ------------------------------------------------------------------------- */
/* Platform app version and URL intent bridge                                */
/* ------------------------------------------------------------------------- */

static jobject rp_activity_for(JNIEnv *env) {
    jobject activity = rp_get_activity(env);
    if (activity == NULL) {
        __android_log_print(ANDROID_LOG_WARN, RP_LOG_TAG, "Android activity context unavailable");
    }
    return activity;
}

uint64_t redspine_android_platform_version_code(void) {
    uint64_t result = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    jclass context_cls = rp_class(env, "android/content/Context");
    jclass pm_cls = rp_class(env, "android/content/pm/PackageManager");
    jclass pi_cls = rp_class(env, "android/content/pm/PackageInfo");
    jmethodID get_pm = rp_mid(env, context_cls, "getPackageManager", "()Landroid/content/pm/PackageManager;");
    jmethodID get_pkg = rp_mid(env, context_cls, "getPackageName", "()Ljava/lang/String;");
    jmethodID get_info = rp_mid(env, pm_cls, "getPackageInfo", "(Ljava/lang/String;I)Landroid/content/pm/PackageInfo;");
    jmethodID get_long_code = rp_mid(env, pi_cls, "getLongVersionCode", "()J");
    if (activity != NULL && get_pm != NULL && get_pkg != NULL && get_info != NULL && get_long_code != NULL) {
        jobject pm = (*env)->CallObjectMethod(env, activity, get_pm);
        if (!rp_exc_text(env, NULL, 0u, NULL) && pm != NULL) {
            jstring pkg = (jstring)(*env)->CallObjectMethod(env, activity, get_pkg);
            if (!rp_exc_text(env, NULL, 0u, NULL) && pkg != NULL) {
                jobject info = (*env)->CallObjectMethod(env, pm, get_info, pkg, (jint)0);
                if (!rp_exc_text(env, NULL, 0u, NULL) && info != NULL) {
                    jlong code = (*env)->CallLongMethod(env, info, get_long_code);
                    if (!rp_exc_text(env, NULL, 0u, NULL) && code > 0) result = (uint64_t)code;
                }
            }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return result;
}

uint64_t redspine_android_platform_version_name(uint8_t *out, size_t out_cap) {
    uint64_t need = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    jclass context_cls = rp_class(env, "android/content/Context");
    jclass pm_cls = rp_class(env, "android/content/pm/PackageManager");
    jclass pi_cls = rp_class(env, "android/content/pm/PackageInfo");
    jmethodID get_pm = rp_mid(env, context_cls, "getPackageManager", "()Landroid/content/pm/PackageManager;");
    jmethodID get_pkg = rp_mid(env, context_cls, "getPackageName", "()Ljava/lang/String;");
    jmethodID get_info = rp_mid(env, pm_cls, "getPackageInfo", "(Ljava/lang/String;I)Landroid/content/pm/PackageInfo;");
    jfieldID version_name = (*env)->GetFieldID(env, pi_cls, "versionName", "Ljava/lang/String;");
    if (activity != NULL && get_pm != NULL && get_pkg != NULL && get_info != NULL && version_name != NULL) {
        jobject pm = (*env)->CallObjectMethod(env, activity, get_pm);
        if (!rp_exc_text(env, NULL, 0u, NULL) && pm != NULL) {
            jstring pkg = (jstring)(*env)->CallObjectMethod(env, activity, get_pkg);
            if (!rp_exc_text(env, NULL, 0u, NULL) && pkg != NULL) {
                jobject info = (*env)->CallObjectMethod(env, pm, get_info, pkg, (jint)0);
                if (!rp_exc_text(env, NULL, 0u, NULL) && info != NULL) {
                    jstring name = (jstring)(*env)->GetObjectField(env, info, version_name);
                    if (!rp_exc_text(env, NULL, 0u, NULL) && name != NULL) {
                        const char *utf = (*env)->GetStringUTFChars(env, name, NULL);
                        if (utf != NULL) {
                            size_t n = strlen(utf);
                            need = (uint64_t)n;
                            if (out != NULL && out_cap > 0u) {
                                size_t copy = n < out_cap ? n : out_cap;
                                memcpy(out, utf, copy);
                            }
                            (*env)->ReleaseStringUTFChars(env, name, utf);
                        }
                    }
                }
            }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return need;
}


uint64_t redspine_android_platform_files_dir(uint8_t *out, size_t out_cap) {
    uint64_t need = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    jclass context_cls = rp_class(env, "android/content/Context");
    jmethodID get_files = rp_mid(env, context_cls, "getFilesDir", "()Ljava/io/File;");
    jclass file_cls = rp_class(env, "java/io/File");
    jmethodID get_abs = rp_mid(env, file_cls, "getAbsolutePath", "()Ljava/lang/String;");
    if (activity != NULL && get_files != NULL && get_abs != NULL) {
        jobject dir = (*env)->CallObjectMethod(env, activity, get_files);
        if (!rp_exc_text(env, NULL, 0u, NULL) && dir != NULL) {
            jstring path = (jstring)(*env)->CallObjectMethod(env, dir, get_abs);
            if (!rp_exc_text(env, NULL, 0u, NULL) && path != NULL) {
                const char *utf = (*env)->GetStringUTFChars(env, path, NULL);
                if (utf != NULL) {
                    size_t n = strlen(utf);
                    need = (uint64_t)n;
                    if (out != NULL && out_cap > 0u) {
                        size_t copy = n < out_cap ? n : out_cap;
                        memcpy(out, utf, copy);
                    }
                    (*env)->ReleaseStringUTFChars(env, path, utf);
                }
            }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return need;
}

uint64_t redspine_android_platform_open_url(const uint8_t *url_ptr, size_t url_len) {
    if (url_ptr == NULL || url_len == 0u) return 0u;
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    jstring jurl = rp_new_jstring(env, url_ptr, url_len);
    jclass uri_cls = rp_class(env, "android/net/Uri");
    jmethodID uri_parse = rp_smid(env, uri_cls, "parse", "(Ljava/lang/String;)Landroid/net/Uri;");
    jclass intent_cls = rp_class(env, "android/content/Intent");
    jmethodID intent_ctor = rp_mid(env, intent_cls, "<init>", "(Ljava/lang/String;Landroid/net/Uri;)V");
    jmethodID add_flags = rp_mid(env, intent_cls, "addFlags", "(I)Landroid/content/Intent;");
    jclass context_cls = rp_class(env, "android/content/Context");
    jmethodID start_activity = rp_mid(env, context_cls, "startActivity", "(Landroid/content/Intent;)V");
    if (activity != NULL && jurl != NULL && uri_parse != NULL && intent_ctor != NULL &&
        add_flags != NULL && start_activity != NULL) {
        jobject uri = (*env)->CallStaticObjectMethod(env, uri_cls, uri_parse, jurl);
        if (!rp_exc_text(env, NULL, 0u, NULL) && uri != NULL) {
            jstring action = (*env)->NewStringUTF(env, "android.intent.action.VIEW");
            jobject intent = (*env)->NewObject(env, intent_cls, intent_ctor, action, uri);
            if (!rp_exc_text(env, NULL, 0u, NULL) && intent != NULL) {
                (void)(*env)->CallObjectMethod(env, intent, add_flags, (jint)0x10000000);
                (void)rp_exc_text(env, NULL, 0u, NULL);
                (void)(*env)->CallVoidMethod(env, activity, start_activity, intent);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

/* ------------------------------------------------------------------------- */
/* Activity-result picker, download save/share bridge (RedspineActivity)     */
/* ------------------------------------------------------------------------- */

static uint64_t rp_platform_pick_call(
    const uint8_t *kind_ptr, size_t kind_len, const char *method, const char *sig) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, method, sig);
            if (mid != NULL) {
                jstring jkind = rp_new_jstring(env, kind_ptr != NULL ? kind_ptr : (const uint8_t *)"book",
                                               kind_ptr != NULL ? kind_len : 4u);
                if (jkind != NULL) {
                    jboolean launched = (*env)->CallBooleanMethod(env, activity, mid, jkind);
                    if (!rp_exc_text(env, NULL, 0u, NULL) && launched == JNI_TRUE) ok = 1u;
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_pick_document(const uint8_t *kind_ptr, size_t kind_len) {
    return rp_platform_pick_call(kind_ptr, kind_len, "rpPickDocument", "(Ljava/lang/String;)Z");
}

uint64_t redspine_android_platform_pick_poll(void) {
    uint64_t ready = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpPickReady", "()Z");
            if (mid != NULL) {
                jboolean value = (*env)->CallBooleanMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value == JNI_TRUE) ready = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ready;
}

uint64_t redspine_android_platform_pick_clear(void) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpPickClear", "()V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_free_bytes(void) {
    uint64_t bytes = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpFreeBytes", "()J");
            if (mid != NULL) {
                jlong value = (*env)->CallLongMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value > 0) bytes = (uint64_t)value;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return bytes;
}

uint64_t redspine_android_platform_system_locale(uint8_t *out, size_t out_cap) {
    uint64_t copied = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpSystemLocale", "()Ljava/lang/String;");
            if (mid != NULL) {
                jstring res = (jstring)(*env)->CallObjectMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && res != NULL) {
                    const char *utf = (*env)->GetStringUTFChars(env, res, NULL);
                    if (utf != NULL) {
                        size_t len = strlen(utf);
                        if (out != NULL && out_cap > 0u) {
                            size_t limit = len < out_cap ? len : out_cap;
                            if (limit > 0u) memcpy(out, utf, limit);
                            copied = (uint64_t)limit;
                        }
                        (*env)->ReleaseStringUTFChars(env, res, utf);
                    }
                    (*env)->DeleteLocalRef(env, res);
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return copied;
}

uint64_t redspine_android_platform_haptic(uint32_t kind) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpHaptic", "(I)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity, mid, (jint)kind);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_share_pending(void) {
    uint64_t ready = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpSharePending", "()Z");
            if (mid != NULL) {
                jboolean value = (*env)->CallBooleanMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value == JNI_TRUE) ready = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ready;
}

uint64_t redspine_android_platform_share_clear(void) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpShareClear", "()V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_deep_link(uint8_t *out, size_t out_cap) {
    uint64_t copied = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpTakeDeepLink", "()Ljava/lang/String;");
            if (mid != NULL) {
                jstring res = (jstring)(*env)->CallObjectMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && res != NULL) {
                    const char *utf = (*env)->GetStringUTFChars(env, res, NULL);
                    if (utf != NULL) {
                        size_t len = strlen(utf);
                        if (out != NULL && out_cap > 0u) {
                            size_t limit = len < out_cap ? len : out_cap;
                            if (limit > 0u) memcpy(out, utf, limit);
                            copied = (uint64_t)limit;
                        }
                        (*env)->ReleaseStringUTFChars(env, res, utf);
                    }
                    (*env)->DeleteLocalRef(env, res);
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return copied;
}

uint64_t redspine_android_platform_save_download(
    const uint8_t *name_ptr, size_t name_len,
    const uint8_t *mime_ptr, size_t mime_len,
    const uint8_t *src_ptr, size_t src_len,
    uint8_t *out, size_t out_cap) {
    uint64_t need = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpSaveDownload",
                                   "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Ljava/lang/String;");
            jstring jname = rp_new_jstring(env, name_ptr, name_len);
            jstring jmime = rp_new_jstring(env, mime_ptr, mime_len);
            jstring jsrc = rp_new_jstring(env, src_ptr, src_len);
            if (mid != NULL && jname != NULL && jmime != NULL && jsrc != NULL) {
                jstring result = (jstring)(*env)->CallObjectMethod(env, activity, mid, jname, jmime, jsrc);
                if (!rp_exc_text(env, NULL, 0u, NULL) && result != NULL) {
                    const char *utf = (*env)->GetStringUTFChars(env, result, NULL);
                    if (utf != NULL) {
                        size_t n = strlen(utf);
                        need = (uint64_t)n;
                        if (out != NULL && out_cap > 0u) {
                            size_t copy = n < out_cap ? n : out_cap;
                            memcpy(out, utf, copy);
                        }
                        (*env)->ReleaseStringUTFChars(env, result, utf);
                    }
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return need;
}

uint64_t redspine_android_platform_share_download(
    const uint8_t *uri_ptr, size_t uri_len,
    const uint8_t *mime_ptr, size_t mime_len,
    const uint8_t *title_ptr, size_t title_len) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpShareDownload",
                                   "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Z");
            jstring juri = rp_new_jstring(env, uri_ptr, uri_len);
            jstring jmime = rp_new_jstring(env, mime_ptr, mime_len);
            jstring jtitle = rp_new_jstring(env, title_ptr, title_len);
            if (mid != NULL && juri != NULL && jmime != NULL && jtitle != NULL) {
                jboolean value = (*env)->CallBooleanMethod(env, activity, mid, juri, jmime, jtitle);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value == JNI_TRUE) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_download_update_apk(
    const uint8_t *url_ptr, size_t url_len,
    const uint8_t *sha_ptr, size_t sha_len,
    const uint8_t *name_ptr, size_t name_len) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 64) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpDownloadUpdateApk",
                                   "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)I");
            jstring jurl = rp_new_jstring(env, url_ptr, url_len);
            jstring jsha = rp_new_jstring(env, sha_ptr, sha_len);
            jstring jname = rp_new_jstring(env, name_ptr, name_len);
            if (mid != NULL && jurl != NULL && jsha != NULL && jname != NULL) {
                jint started = (*env)->CallIntMethod(env, activity, mid, jurl, jsha, jname);
                if (!rp_exc_text(env, NULL, 0u, NULL) && started > 0) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_update_download_status(void) {
    // UINT64_MAX distinguishes an unavailable JNI/activity status bridge from Java's
    // RP_UPDATE_IDLE (0), so callers do not mistake a transient failure for "not started".
    uint64_t status = UINT64_MAX;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return UINT64_MAX;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return UINT64_MAX; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpUpdateStatus", "()I");
            if (mid != NULL) {
                jint value = (*env)->CallIntMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value >= 0 && value <= 4) {
                    status = (uint64_t)value;
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return status;
}

static uint64_t rp_update_download_text(
    const char *method, uint8_t *out, size_t out_cap) {
    uint64_t need = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, method, "()Ljava/lang/String;");
            if (mid != NULL) {
                jstring result = (jstring)(*env)->CallObjectMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && result != NULL) {
                    const char *utf = (*env)->GetStringUTFChars(env, result, NULL);
                    if (utf != NULL) {
                        size_t n = strlen(utf);
                        need = (uint64_t)n;
                        if (out != NULL && out_cap > 0u) {
                            size_t copy = n < out_cap ? n : out_cap;
                            memcpy(out, utf, copy);
                        }
                        (*env)->ReleaseStringUTFChars(env, result, utf);
                    }
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return need;
}

uint64_t redspine_android_update_download_message(uint8_t *out, size_t out_cap) {
    return rp_update_download_text("rpUpdateMessage", out, out_cap);
}

uint64_t redspine_android_update_download_error(uint8_t *out, size_t out_cap) {
    return rp_update_download_text("rpUpdateError", out, out_cap);
}

uint64_t redspine_android_platform_window_insets(void) {
    uint64_t packed = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpWindowInsets", "()J");
            if (mid != NULL) {
                jlong value = (*env)->CallLongMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL)) packed = (uint64_t)value;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return packed;
}

static pthread_mutex_t g_reader_gesture_mu = PTHREAD_MUTEX_INITIALIZER;
static int g_reader_fullscreen = 0;
static int g_reader_zoom_pct = 100;
static int g_reader_zoom_dirty = 0;
static int g_reader_pan_x_dp = 0;
static int g_reader_pan_y_dp = 0;
static int g_reader_pan_dirty = 0;
static int g_reader_pan_y_dirty = 0;
static int64_t g_reader_gesture_last_ms = 0;

int redspine_android_reader_fullscreen_is_active(void) {
    pthread_mutex_lock(&g_reader_gesture_mu);
    int v = g_reader_fullscreen;
    pthread_mutex_unlock(&g_reader_gesture_mu);
    return v;
}

void redspine_android_reader_gesture_set(int zoom_pct, int pan_x_dp, int pan_y_dp) {
    if (zoom_pct < 50) zoom_pct = 50;
    if (zoom_pct > 300) zoom_pct = 300;
    if (pan_x_dp < -2000) pan_x_dp = -2000;
    if (pan_x_dp > 2000) pan_x_dp = 2000;
    if (pan_y_dp < -3000) pan_y_dp = -3000;
    if (pan_y_dp > 3000) pan_y_dp = 3000;
    pthread_mutex_lock(&g_reader_gesture_mu);
    if (zoom_pct != g_reader_zoom_pct) {
        g_reader_zoom_pct = zoom_pct;
        g_reader_zoom_dirty = 1;
    }
    if (zoom_pct <= 100) {
        pan_x_dp = 0;
        pan_y_dp = 0;
    }
    if (pan_x_dp != g_reader_pan_x_dp) {
        g_reader_pan_x_dp = pan_x_dp;
        g_reader_pan_dirty = 1;
    }
    if (pan_y_dp != g_reader_pan_y_dp) {
        g_reader_pan_y_dp = pan_y_dp;
        g_reader_pan_y_dirty = 1;
    }
    g_reader_gesture_last_ms = rp_mono_ms();
    pthread_mutex_unlock(&g_reader_gesture_mu);
}

uint64_t redspine_android_platform_set_fullscreen(uint64_t enabled) {
    pthread_mutex_lock(&g_reader_gesture_mu);
    g_reader_fullscreen = enabled != 0u ? 1 : 0;
    if (!g_reader_fullscreen) {
        g_reader_zoom_pct = 100;
        g_reader_zoom_dirty = 0;
        g_reader_pan_x_dp = 0;
        g_reader_pan_y_dp = 0;
        g_reader_pan_dirty = 0;
        g_reader_pan_y_dirty = 0;
        g_reader_gesture_last_ms = 0;
    }
    pthread_mutex_unlock(&g_reader_gesture_mu);
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpSetFullscreen", "(Z)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity, mid, enabled != 0u ? JNI_TRUE : JNI_FALSE);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_poll_reader_zoom(void) {
    uint64_t zoom = 0u;
    pthread_mutex_lock(&g_reader_gesture_mu);
    if (g_reader_zoom_dirty) {
        g_reader_zoom_dirty = 0;
        zoom = (uint64_t)g_reader_zoom_pct;
    }
    pthread_mutex_unlock(&g_reader_gesture_mu);
    return zoom;
}

uint64_t redspine_android_platform_reader_gesture_active(void) {
    uint64_t active = 0u;
    pthread_mutex_lock(&g_reader_gesture_mu);
    if (g_reader_gesture_last_ms > 0) {
        int64_t now = rp_mono_ms();
        if (now >= g_reader_gesture_last_ms && now - g_reader_gesture_last_ms < 180) active = 1u;
    }
    pthread_mutex_unlock(&g_reader_gesture_mu);
    return active;
}

void redspine_android_platform_reader_gesture_idle(void) {
    pthread_mutex_lock(&g_reader_gesture_mu);
    g_reader_gesture_last_ms = 0;
    pthread_mutex_unlock(&g_reader_gesture_mu);
}

uint64_t redspine_android_platform_poll_reader_pan_x(void) {
    uint64_t pan = 0u;
    pthread_mutex_lock(&g_reader_gesture_mu);
    if (g_reader_pan_dirty) {
        g_reader_pan_dirty = 0;
        int v = g_reader_pan_x_dp;
        if (v < -2000) v = -2000;
        if (v > 2000) v = 2000;
        pan = (uint64_t)(v + 4000);
    }
    pthread_mutex_unlock(&g_reader_gesture_mu);
    return pan;
}

uint64_t redspine_android_platform_poll_reader_pan_y(void) {
    uint64_t pan = 0u;
    pthread_mutex_lock(&g_reader_gesture_mu);
    if (g_reader_pan_y_dirty) {
        g_reader_pan_y_dirty = 0;
        int v = g_reader_pan_y_dp;
        if (v < -3000) v = -3000;
        if (v > 3000) v = 3000;
        pan = (uint64_t)(v + 6000);
    }
    pthread_mutex_unlock(&g_reader_gesture_mu);
    return pan;
}



extern void blood_android_reader_gesture_reset(void);

uint64_t redspine_android_platform_reset_reader_gesture(void) {
    pthread_mutex_lock(&g_reader_gesture_mu);
    g_reader_zoom_pct = 100;
    g_reader_zoom_dirty = 0;
    g_reader_pan_x_dp = 0;
    g_reader_pan_y_dp = 0;
    g_reader_pan_dirty = 0;
    g_reader_pan_y_dirty = 0;
    g_reader_gesture_last_ms = 0;
    pthread_mutex_unlock(&g_reader_gesture_mu);
    blood_android_reader_gesture_reset();
    return 1u;
}

uint64_t redspine_android_platform_set_keep_awake(uint64_t enabled) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpSetKeepAwake", "(Z)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity, mid, enabled != 0u ? JNI_TRUE : JNI_FALSE);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_font_scale_milli(void) {
    uint64_t milli = 1000u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return milli;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return milli; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpFontScaleMilli", "()I");
            if (mid != NULL) {
                jint value = (*env)->CallIntMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value >= 800 && value <= 2000) milli = (uint64_t)value;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return milli;
}

uint64_t redspine_android_platform_network_metered(void) {
    uint64_t metered = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpIsMeteredNetwork", "()Z");
            if (mid != NULL) {
                jboolean value = (*env)->CallBooleanMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value == JNI_TRUE) metered = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return metered;
}

uint64_t redspine_android_platform_cutout_top(void) {
    uint64_t quarter_dp = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 32) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpCutoutTopQuarterDp", "()I");
            if (mid != NULL) {
                jint value = (*env)->CallIntMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && value > 0) quarter_dp = (uint64_t)value;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return quarter_dp;
}

uint64_t redspine_android_platform_notify(
    const uint8_t *title,
    size_t title_len,
    const uint8_t *body,
    size_t body_len,
    const uint8_t *tag,
    size_t tag_len
) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jstring jt = rp_new_jstring(env, title, title_len);
            jstring jb = rp_new_jstring(env, body, body_len);
            jstring jg = rp_new_jstring(env, tag, tag_len);
            jmethodID mid = rp_mid(env, cls, "rpNotify", "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;)Z");
            if (mid != NULL && jt != NULL && jb != NULL && jg != NULL) {
                jboolean ret = (*env)->CallBooleanMethod(env, activity, mid, jt, jb, jg);
                if (!rp_exc_text(env, NULL, 0u, NULL) && ret == JNI_TRUE) ok = 1u;
            }
            if (jt != NULL) (*env)->DeleteLocalRef(env, jt);
            if (jb != NULL) (*env)->DeleteLocalRef(env, jb);
            if (jg != NULL) (*env)->DeleteLocalRef(env, jg);
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_set_secure_screen(uint64_t enabled) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpSetSecureScreen", "(Z)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity, mid, enabled != 0u ? JNI_TRUE : JNI_FALSE);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_set_app_lock(const uint8_t *pin, size_t pin_len) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jstring jp = rp_new_jstring(env, pin, pin_len);
            jmethodID mid = rp_mid(env, cls, "rpSetAppLock", "(Ljava/lang/String;)V");
            if (mid != NULL && jp != NULL) {
                (*env)->CallVoidMethod(env, activity, mid, jp);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            if (jp != NULL) (*env)->DeleteLocalRef(env, jp);
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_set_app_lock_delay(uint64_t seconds) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpSetAppLockDelay", "(I)V");
            if (mid != NULL) {
                (*env)->CallVoidMethod(env, activity, mid, (jint)seconds);
                if (!rp_exc_text(env, NULL, 0u, NULL)) ok = 1u;
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_copy_text(const uint8_t *text, size_t text_len) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jstring jt = rp_new_jstring(env, text, text_len);
            jmethodID mid = rp_mid(env, cls, "rpCopyText", "(Ljava/lang/String;)Z");
            if (mid != NULL && jt != NULL) {
                jboolean ret = (*env)->CallBooleanMethod(env, activity, mid, jt);
                if (!rp_exc_text(env, NULL, 0u, NULL) && ret == JNI_TRUE) ok = 1u;
            }
            if (jt != NULL) (*env)->DeleteLocalRef(env, jt);
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_share_text(
    const uint8_t *text,
    size_t text_len,
    const uint8_t *title,
    size_t title_len
) {
    uint64_t ok = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jstring jt = rp_new_jstring(env, text, text_len);
            jstring jtitle = rp_new_jstring(env, title, title_len);
            jmethodID mid = rp_mid(env, cls, "rpShareText", "(Ljava/lang/String;Ljava/lang/String;)Z");
            if (mid != NULL && jt != NULL && jtitle != NULL) {
                jboolean ret = (*env)->CallBooleanMethod(env, activity, mid, jt, jtitle);
                if (!rp_exc_text(env, NULL, 0u, NULL) && ret == JNI_TRUE) ok = 1u;
            }
            if (jt != NULL) (*env)->DeleteLocalRef(env, jt);
            if (jtitle != NULL) (*env)->DeleteLocalRef(env, jtitle);
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return ok;
}

uint64_t redspine_android_platform_oauth_result(uint8_t *out, size_t out_cap) {
    uint64_t copied = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpTakeOAuthResult", "()Ljava/lang/String;");
            if (mid != NULL) {
                jstring res = (jstring)(*env)->CallObjectMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && res != NULL) {
                    const char *utf = (*env)->GetStringUTFChars(env, res, NULL);
                    if (utf != NULL) {
                        size_t len = strlen(utf);
                        if (out != NULL && out_cap > 0u) {
                            size_t limit = len < out_cap ? len : out_cap;
                            if (limit > 0u) memcpy(out, utf, limit);
                            copied = (uint64_t)limit;
                        }
                        (*env)->ReleaseStringUTFChars(env, res, utf);
                    }
                    (*env)->DeleteLocalRef(env, res);
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return copied;
}

uint64_t redspine_android_platform_notification_target(uint8_t *out, size_t out_cap) {
    uint64_t copied = 0u;
    bool attached = false;
    JNIEnv *env = NULL;
    if (!rp_attach_env(&env, &attached)) return 0u;
    if ((*env)->PushLocalFrame(env, 16) != 0) { rp_detach_env(attached); return 0u; }
    jobject activity = rp_activity_for(env);
    if (activity != NULL) {
        jclass cls = (*env)->GetObjectClass(env, activity);
        if (cls != NULL && !rp_exc_text(env, NULL, 0u, NULL)) {
            jmethodID mid = rp_mid(env, cls, "rpTakeNotificationTarget", "()Ljava/lang/String;");
            if (mid != NULL) {
                jstring target = (jstring)(*env)->CallObjectMethod(env, activity, mid);
                if (!rp_exc_text(env, NULL, 0u, NULL) && target != NULL) {
                    const char *utf = (*env)->GetStringUTFChars(env, target, NULL);
                    if (utf != NULL) {
                        size_t len = strlen(utf);
                        if (out != NULL && out_cap > 0u) {
                            size_t limit = len < out_cap ? len : out_cap;
                            if (limit > 0u) memcpy(out, utf, limit);
                            copied = (uint64_t)limit;
                        }
                        (*env)->ReleaseStringUTFChars(env, target, utf);
                    }
                    (*env)->DeleteLocalRef(env, target);
                }
            }
            (*env)->DeleteLocalRef(env, cls);
        }
    }
    (void)(*env)->PopLocalFrame(env, NULL);
    rp_detach_env(attached);
    return copied;
}

/* ------------------------------------------------------------------------- */
/* Async background pthread image fetch + decode queue                       */
/* ------------------------------------------------------------------------- */

#define RP_IMGQ_CAP 48u
#define RP_IMGQ_WORKERS 4u
#define RP_IMGQ_STRIP_CACHE 6u
#define RP_IMGQ_KEY_MAX 1024u

typedef struct RpImgJob {
    uint64_t gen;
    uint32_t slot;
    uint32_t rank;
    uint64_t seq;
    char key[RP_IMGQ_KEY_MAX];
    char *url;
    char *bearer;
    char *ca_file;
    uint32_t max_dim;
    uint32_t crop_y;
    uint32_t crop_h;
} RpImgJob;

typedef struct RpImgResult {
    uint64_t gen;
    uint32_t slot;
    uint32_t rank;
    uint32_t ok;
    uint32_t w;
    uint32_t h;
    char key[RP_IMGQ_KEY_MAX];
    uint8_t *rgba;
    uint64_t rgba_len;
} RpImgResult;

typedef struct RpStripCacheEntry {
    char *url;
    uint8_t *data;
    size_t len;
    uint64_t used_seq;
    int pins;
} RpStripCacheEntry;

static pthread_mutex_t g_imgq_mu = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t g_imgq_cv = PTHREAD_COND_INITIALIZER;
typedef struct RpImgInflight {
    bool active;
    uint64_t gen;
    uint32_t slot;
    uint32_t rank;
    uint32_t max_dim;
    volatile int cancel;
    char key[RP_IMGQ_KEY_MAX];
} RpImgInflight;

static uint32_t g_imgq_workers = 0u;
static uint64_t g_imgq_gen = 1u;
static uint64_t g_imgq_seq = 0u;
static RpImgJob g_imgq_pending[RP_IMGQ_CAP];
static size_t g_imgq_count = 0u;
static RpImgInflight g_imgq_inflight[RP_IMGQ_WORKERS];
static RpImgResult *g_imgq_ready[RP_IMGQ_CAP];
static size_t g_imgq_ready_head = 0u;
static size_t g_imgq_ready_count = 0u;

static pthread_mutex_t g_imgq_desired_mu = PTHREAD_MUTEX_INITIALIZER;
static char *g_imgq_desired = NULL;
static size_t g_imgq_desired_len = 0u;
static bool rp_imgq_payload_has_key(const uint8_t *payload, size_t len, const char *key);
static uint32_t rp_imgq_payload_key_rank(const uint8_t *payload, size_t len, const char *key);

static void rp_imgq_desired_set(const uint8_t *payload, size_t len) {
    char *copy = NULL;
    if (payload != NULL && len > 0u) {
        copy = (char *)malloc(len + 1u);
        if (copy != NULL) {
            memcpy(copy, payload, len);
            copy[len] = '\0';
        } else {
            len = 0u;
        }
    }
    pthread_mutex_lock(&g_imgq_desired_mu);
    free(g_imgq_desired);
    g_imgq_desired = copy;
    g_imgq_desired_len = copy != NULL ? len : 0u;
    pthread_mutex_unlock(&g_imgq_desired_mu);
}

static bool rp_imgq_key_desired(const char *key) {
    if (key == NULL) return false;
    pthread_mutex_lock(&g_imgq_desired_mu);
    bool ok = true;
    if (g_imgq_desired != NULL) {
        ok = rp_imgq_payload_has_key((const uint8_t *)g_imgq_desired, g_imgq_desired_len, key);
    }
    pthread_mutex_unlock(&g_imgq_desired_mu);
    return ok;
}

static uint32_t rp_imgq_key_rank(const char *key) {
    if (key == NULL) return UINT32_MAX;
    pthread_mutex_lock(&g_imgq_desired_mu);
    uint32_t rank = UINT32_MAX;
    if (g_imgq_desired != NULL) {
        rank = rp_imgq_payload_key_rank((const uint8_t *)g_imgq_desired, g_imgq_desired_len, key);
    }
    pthread_mutex_unlock(&g_imgq_desired_mu);
    return rank;
}

/* Shared strip byte cache across image workers; entries are pinned while decoding. */
static pthread_mutex_t g_strip_cache_mu = PTHREAD_MUTEX_INITIALIZER;
static RpStripCacheEntry g_strip_cache[RP_IMGQ_STRIP_CACHE];
static uint64_t g_strip_seq = 0u;

static char *rp_dup_bytes_cstr(const uint8_t *ptr, size_t len) {
    char *s = (char *)malloc(len + 1u);
    if (s == NULL) return NULL;
    if (ptr != NULL && len > 0u) memcpy(s, ptr, len);
    s[len] = '\0';
    return s;
}

static void rp_imgq_job_clear(RpImgJob *j) {
    if (j == NULL) return;
    free(j->url);
    free(j->bearer);
    free(j->ca_file);
    memset(j, 0, sizeof(*j));
}

static void rp_imgq_res_free_internal(RpImgResult *r) {
    if (r == NULL) return;
    free(r->rgba);
    free(r);
}

// Returns a non-zero cache-entry token to pass to rp_strip_cache_unpin after decode.
static int rp_strip_cache_find(const char *url, const uint8_t **out_data, size_t *out_len) {
    if (url == NULL || out_data == NULL || out_len == NULL) return 0;
    int token = 0;
    pthread_mutex_lock(&g_strip_cache_mu);
    for (size_t i = 0u; i < RP_IMGQ_STRIP_CACHE; i++) {
        if (g_strip_cache[i].url != NULL && g_strip_cache[i].data != NULL &&
            strcmp(g_strip_cache[i].url, url) == 0) {
            g_strip_cache[i].used_seq = ++g_strip_seq;
            g_strip_cache[i].pins++;
            *out_data = g_strip_cache[i].data;
            *out_len = g_strip_cache[i].len;
            token = (int)(i + 1u);
            break;
        }
    }
    pthread_mutex_unlock(&g_strip_cache_mu);
    return token;
}

static void rp_strip_cache_unpin(int token) {
    if (token <= 0 || (size_t)token > RP_IMGQ_STRIP_CACHE) return;
    pthread_mutex_lock(&g_strip_cache_mu);
    if (g_strip_cache[token - 1].pins > 0) g_strip_cache[token - 1].pins--;
    pthread_mutex_unlock(&g_strip_cache_mu);
}

static void rp_strip_cache_put(const char *url, uint8_t *owned_data, size_t len) {
    if (url == NULL || owned_data == NULL || len == 0u) {
        free(owned_data);
        return;
    }
    pthread_mutex_lock(&g_strip_cache_mu);
    size_t victim = RP_IMGQ_STRIP_CACHE;
    uint64_t oldest = UINT64_MAX;
    for (size_t i = 0u; i < RP_IMGQ_STRIP_CACHE; i++) {
        if (g_strip_cache[i].url != NULL && strcmp(g_strip_cache[i].url, url) == 0) {
            if (g_strip_cache[i].pins > 0) {
                pthread_mutex_unlock(&g_strip_cache_mu);
                free(owned_data);
                return;
            }
            victim = i;
            break;
        }
        if (g_strip_cache[i].url == NULL) {
            if (victim == RP_IMGQ_STRIP_CACHE) victim = i;
            continue;
        }
        if (g_strip_cache[i].pins == 0 && g_strip_cache[i].used_seq < oldest) {
            oldest = g_strip_cache[i].used_seq;
            victim = i;
        }
    }
    if (victim == RP_IMGQ_STRIP_CACHE) {
        pthread_mutex_unlock(&g_strip_cache_mu);
        free(owned_data);
        return;
    }
    char *url_copy = rp_dup_bytes_cstr((const uint8_t *)url, strlen(url));
    if (url_copy == NULL) {
        pthread_mutex_unlock(&g_strip_cache_mu);
        free(owned_data);
        return;
    }
    free(g_strip_cache[victim].url);
    free(g_strip_cache[victim].data);
    g_strip_cache[victim].url = url_copy;
    g_strip_cache[victim].data = owned_data;
    g_strip_cache[victim].len = len;
    g_strip_cache[victim].used_seq = ++g_strip_seq;
    g_strip_cache[victim].pins = 0;
    pthread_mutex_unlock(&g_strip_cache_mu);
}

static pthread_mutex_t g_disk_cache_mu = PTHREAD_MUTEX_INITIALIZER;
static char g_imgq_cache_dir[512] = {0};
#define RP_DISK_CACHE_MAX_BYTES (200u * 1024u * 1024u)
#define RP_DISK_CACHE_TTL_S (7u * 24u * 3600u)

void redspine_android_imgq_set_cache_dir(const uint8_t *dir, size_t len) {
    if (dir == NULL || len == 0u) return;
    pthread_mutex_lock(&g_disk_cache_mu);
    size_t n = len < sizeof(g_imgq_cache_dir) - 1u ? len : sizeof(g_imgq_cache_dir) - 1u;
    memcpy(g_imgq_cache_dir, dir, n);
    g_imgq_cache_dir[n] = '\0';
    pthread_mutex_unlock(&g_disk_cache_mu);
    mkdir(g_imgq_cache_dir, 0700);
}

static uint64_t rp_disk_cache_hash(const char *a, const char *b) {
    uint64_t h = 1469598103934665603ULL;
    if (a != NULL) {
        for (const unsigned char *p = (const unsigned char *)a; *p; p++) {
            h ^= (uint64_t)(*p);
            h *= 1099511628211ULL;
        }
    }
    if (b != NULL) {
        h ^= 0x3bULL;
        h *= 1099511628211ULL;
        for (const unsigned char *p = (const unsigned char *)b; *p; p++) {
            h ^= (uint64_t)(*p);
            h *= 1099511628211ULL;
        }
    }
    return h;
}

static bool rp_disk_cache_path(const char *url, const char *extra, char *out, size_t cap) {
    char dir[sizeof(g_imgq_cache_dir)];
    pthread_mutex_lock(&g_disk_cache_mu);
    memcpy(dir, g_imgq_cache_dir, sizeof(dir));
    pthread_mutex_unlock(&g_disk_cache_mu);
    if (dir[0] == '\0') return false;
    uint64_t h = rp_disk_cache_hash(url, extra);
    int n = snprintf(out, cap, "%s/%016llx.bin", dir, (unsigned long long)h);
    return n > 0 && (size_t)n < cap;
}

static uint8_t *rp_disk_cache_read(const char *url, const char *extra, size_t *out_len) {
    if (out_len != NULL) *out_len = 0u;
    char path[640];
    if (!rp_disk_cache_path(url, extra, path, sizeof(path))) return NULL;
    struct stat st;
    if (stat(path, &st) != 0 || st.st_size <= 0) return NULL;
    time_t now = time(NULL);
    if (now > 0 && st.st_mtime > 0 && (now - st.st_mtime) > (time_t)RP_DISK_CACHE_TTL_S) {
        unlink(path);
        return NULL;
    }
    FILE *f = fopen(path, "rb");
    if (f == NULL) return NULL;
    size_t sz = (size_t)st.st_size;
    if (sz > RP_HTTP_MAX_BODY) { fclose(f); return NULL; }
    uint8_t *buf = (uint8_t *)malloc(sz);
    if (buf == NULL) { fclose(f); return NULL; }
    size_t got = fread(buf, 1u, sz, f);
    fclose(f);
    if (got != sz) { free(buf); return NULL; }
    // Touch LRU/mtime at most once per hour to avoid flash metadata writes on every hit.
    if (now > 0 && (st.st_mtime <= 0 || (now - st.st_mtime) > 3600)) {
        (void)truncate(path, (off_t)sz);
    }
    if (out_len != NULL) *out_len = sz;
    return buf;
}

static void rp_disk_cache_prune_locked(const char *dir) {
    DIR *d = opendir(dir);
    if (d == NULL) return;
    typedef struct { char name[128]; time_t mtime; uint64_t size; } Ent;
    size_t cap = 512u;
    Ent *ents = (Ent *)malloc(cap * sizeof(Ent));
    if (ents == NULL) { closedir(d); return; }
    size_t count = 0u;
    uint64_t total = 0u;
    struct dirent *de;
    while ((de = readdir(d)) != NULL && count < 8192u) {
        size_t nl = strlen(de->d_name);
        if (nl < 5u || strcmp(de->d_name + nl - 4u, ".bin") != 0) continue;
        char path[700];
        snprintf(path, sizeof(path), "%s/%s", dir, de->d_name);
        struct stat st;
        if (stat(path, &st) != 0) continue;
        if (count == cap) {
            size_t ncap = cap * 2u;
            Ent *grown = (Ent *)realloc(ents, ncap * sizeof(Ent));
            if (grown == NULL) break;
            ents = grown;
            cap = ncap;
        }
        snprintf(ents[count].name, sizeof(ents[count].name), "%s", de->d_name);
        ents[count].mtime = st.st_mtime;
        ents[count].size = (uint64_t)st.st_size;
        total += ents[count].size;
        count++;
    }
    closedir(d);
    while (total > (uint64_t)RP_DISK_CACHE_MAX_BYTES && count > 1u) {
        size_t oldest = 0u;
        for (size_t i = 1u; i < count; i++) {
            if (ents[i].mtime < ents[oldest].mtime) oldest = i;
        }
        char path[700];
        snprintf(path, sizeof(path), "%s/%s", dir, ents[oldest].name);
        unlink(path);
        total -= ents[oldest].size;
        ents[oldest] = ents[count - 1u];
        count--;
    }
    free(ents);
}

static void rp_disk_cache_write(const char *url, const char *extra, const uint8_t *data, size_t len) {
    if (data == NULL || len == 0u) return;
    char path[640];
    if (!rp_disk_cache_path(url, extra, path, sizeof(path))) return;
    char dir[sizeof(g_imgq_cache_dir)];
    pthread_mutex_lock(&g_disk_cache_mu);
    memcpy(dir, g_imgq_cache_dir, sizeof(dir));
    pthread_mutex_unlock(&g_disk_cache_mu);
    mkdir(dir, 0700);
    static uint64_t g_disk_cache_tmp_seq = 0u;
    uint64_t seq = __atomic_fetch_add(&g_disk_cache_tmp_seq, 1u, __ATOMIC_RELAXED);
    char tmp[720];
    snprintf(tmp, sizeof(tmp), "%s.tmp.%u.%llu", path, (unsigned)getpid(), (unsigned long long)seq);
    FILE *f = fopen(tmp, "wb");
    if (f == NULL) {
        __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG,
            "disk cache write open failed len=%zu", len);
        return;
    }
    size_t wrote = fwrite(data, 1u, len, f);
    fclose(f);
    if (wrote != len) {
        unlink(tmp);
        __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG,
            "disk cache write short len=%zu wrote=%zu", len, wrote);
        return;
    }
    if (rename(tmp, path) != 0) {
        unlink(tmp);
        __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG,
            "disk cache rename failed len=%zu", len);
        return;
    }
    pthread_mutex_lock(&g_disk_cache_mu);
    static uint32_t writes = 0u;
    if ((++writes % 32u) == 0u) rp_disk_cache_prune_locked(dir);
    pthread_mutex_unlock(&g_disk_cache_mu);
}

uint64_t redspine_android_imgq_cache_bytes(void) {
    char dir[sizeof(g_imgq_cache_dir)];
    pthread_mutex_lock(&g_disk_cache_mu);
    memcpy(dir, g_imgq_cache_dir, sizeof(dir));
    pthread_mutex_unlock(&g_disk_cache_mu);
    if (dir[0] == '\0') return 0u;
    DIR *d = opendir(dir);
    if (d == NULL) return 0u;
    uint64_t total = 0u;
    struct dirent *de;
    while ((de = readdir(d)) != NULL) {
        size_t nl = strlen(de->d_name);
        if (nl < 5u || strcmp(de->d_name + nl - 4u, ".bin") != 0) continue;
        char path[700];
        snprintf(path, sizeof(path), "%s/%s", dir, de->d_name);
        struct stat st;
        if (stat(path, &st) == 0 && st.st_size > 0) total += (uint64_t)st.st_size;
    }
    closedir(d);
    return total;
}

uint64_t redspine_android_imgq_cache_clear(void) {
    char dir[sizeof(g_imgq_cache_dir)];
    pthread_mutex_lock(&g_disk_cache_mu);
    memcpy(dir, g_imgq_cache_dir, sizeof(dir));
    pthread_mutex_unlock(&g_disk_cache_mu);
    if (dir[0] == '\0') return 0u;
    DIR *d = opendir(dir);
    if (d == NULL) return 0u;
    uint64_t freed = 0u;
    struct dirent *de;
    while ((de = readdir(d)) != NULL) {
        size_t nl = strlen(de->d_name);
        if (nl < 5u || strcmp(de->d_name + nl - 4u, ".bin") != 0) continue;
        char path[700];
        snprintf(path, sizeof(path), "%s/%s", dir, de->d_name);
        struct stat st;
        if (stat(path, &st) == 0 && st.st_size > 0) freed += (uint64_t)st.st_size;
        unlink(path);
    }
    closedir(d);
    return freed;
}
static void *rp_imgq_worker_main(void *arg) {
    uint32_t wid = (uint32_t)(uintptr_t)arg;
    if (wid >= RP_IMGQ_WORKERS) wid = 0u;
    uint8_t *scratch = NULL;
    size_t scratch_cap = 0u;
    for (;;) {
        RpImgJob job;
        memset(&job, 0, sizeof(job));
        pthread_mutex_lock(&g_imgq_mu);
        for (;;) {
            if (g_imgq_count == 0u) {
                if (scratch != NULL && scratch_cap > (2u * 1024u * 1024u)) {
                    free(scratch);
                    scratch = NULL;
                    scratch_cap = 0u;
                }
                pthread_cond_wait(&g_imgq_cv, &g_imgq_mu);
                continue;
            }
            int active = 0;
            bool pending_rank0 = false;
            bool inflight_rank0 = false;
            for (size_t i = 0u; i < g_imgq_count; i++) {
                if (g_imgq_pending[i].rank == 0u && g_imgq_pending[i].max_dim > 256u) { pending_rank0 = true; break; }
            }
            for (uint32_t wi = 0u; wi < RP_IMGQ_WORKERS; wi++) {
                if (!g_imgq_inflight[wi].active) continue;
                active++;
                if (g_imgq_inflight[wi].rank == 0u && g_imgq_inflight[wi].max_dim > 256u) inflight_rank0 = true;
            }
            // The page being read downloads alone first (as Mihon's first rolling chunk does);
            // lower-priority pending work waits until it finishes.
            if (pending_rank0) {
                if (active < (int)RP_IMGQ_WORKERS) break;
                pthread_cond_wait(&g_imgq_cv, &g_imgq_mu);
                continue;
            }
            if (inflight_rank0) {
                pthread_cond_wait(&g_imgq_cv, &g_imgq_mu);
                continue;
            }
            if (active < (int)RP_IMGQ_WORKERS) break;
            pthread_cond_wait(&g_imgq_cv, &g_imgq_mu);
        }
        size_t pick = 0u;
        for (size_t i = 1u; i < g_imgq_count; i++) {
            if (g_imgq_pending[i].rank < g_imgq_pending[pick].rank ||
                (g_imgq_pending[i].rank == g_imgq_pending[pick].rank &&
                 g_imgq_pending[i].seq < g_imgq_pending[pick].seq)) {
                pick = i;
            }
        }
        job = g_imgq_pending[pick];
        if (pick + 1u != g_imgq_count) {
            g_imgq_pending[pick] = g_imgq_pending[g_imgq_count - 1u];
        }
        memset(&g_imgq_pending[g_imgq_count - 1u], 0, sizeof(RpImgJob));
        g_imgq_count--;
        g_imgq_inflight[wid].active = true;
        g_imgq_inflight[wid].gen = job.gen;
        g_imgq_inflight[wid].slot = job.slot;
        g_imgq_inflight[wid].rank = job.rank;
        g_imgq_inflight[wid].max_dim = job.max_dim;
        __atomic_store_n(&g_imgq_inflight[wid].cancel, 0, __ATOMIC_RELEASE);
        snprintf(g_imgq_inflight[wid].key, sizeof(g_imgq_inflight[wid].key), "%s", job.key);
        pthread_mutex_unlock(&g_imgq_mu);

        RpImgResult *res = (RpImgResult *)calloc(1u, sizeof(*res));
        if (res == NULL) {
            __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG,
                "result allocation failed slot=%u", job.slot);
        }
        if (res != NULL) {
            res->gen = job.gen;
            res->slot = job.slot;
            res->rank = job.rank;
            snprintf(res->key, sizeof(res->key), "%s", job.key);
            uint32_t max_dim = job.max_dim;
            if (max_dim == 0u) max_dim = 256u;
            if (max_dim > 2048u) max_dim = 2048u;
            size_t max_bytes = (size_t)max_dim * (size_t)max_dim * 4u;
            if (max_bytes > scratch_cap) {
                uint8_t *grown = (uint8_t *)realloc(scratch, max_bytes);
                if (grown != NULL) {
                    scratch = grown;
                    scratch_cap = max_bytes;
                }
            }
            const uint8_t *img_bytes = NULL;
            size_t img_len = 0u;
            uint8_t *local_buf = NULL;
            RpHttpResult *http_res = NULL;
            int cache_token = 0;
            bool wanted = rp_imgq_key_desired(job.key);
            char dim_tag[24];
            snprintf(dim_tag, sizeof(dim_tag), "%u", max_dim);
            if (wanted && job.url != NULL && strncmp(job.url, "file://", 7u) == 0) {
                const char *fp = job.url + 7u;
                FILE *lf = fopen(fp, "rb");
                if (lf != NULL) {
                    if (fseek(lf, 0, SEEK_END) == 0) {
                        long ls = ftell(lf);
                        if (ls > 0 && ls <= (long)RP_HTTP_MAX_BODY && fseek(lf, 0, SEEK_SET) == 0) {
                            local_buf = (uint8_t *)malloc((size_t)ls);
                            if (local_buf != NULL && fread(local_buf, 1u, (size_t)ls, lf) == (size_t)ls) {
                                img_bytes = local_buf;
                                img_len = (size_t)ls;
                            }
                        }
                    }
                    fclose(lf);
                }
            }
            if (wanted && img_bytes == NULL && job.crop_h > 0u && job.url != NULL) {
                int try_token = rp_strip_cache_find(job.url, &img_bytes, &img_len);
                if (try_token > 0) cache_token = try_token;
            }
            if (wanted && img_bytes == NULL && job.url != NULL && strncmp(job.url, "file://", 7u) != 0) {
                local_buf = rp_disk_cache_read(job.url, dim_tag, &img_len);
                if (local_buf != NULL) {
                    if (job.crop_h > 0u) {
                        uint8_t *owned = local_buf;
                        size_t owned_len = img_len;
                        local_buf = NULL;
                        rp_strip_cache_put(job.url, owned, owned_len);
                        int got_token = rp_strip_cache_find(job.url, &img_bytes, &img_len);
                        if (got_token > 0) cache_token = got_token;
                    } else {
                        img_bytes = local_buf;
                    }
                }
            }
            if (wanted && img_bytes == NULL && job.url != NULL && job.url[0] != '\0' && strncmp(job.url, "file://", 7u) != 0) {
                size_t url_len = strlen(job.url);
                size_t bearer_len = job.bearer != NULL ? strlen(job.bearer) : 0u;
                size_t ca_len = job.ca_file != NULL ? strlen(job.ca_file) : 0u;
                http_res = (RpHttpResult *)rp_https_request_do(
                    (const uint8_t *)"GET", 3u,
                    (const uint8_t *)job.url, url_len,
                    (const uint8_t *)(job.bearer != NULL ? job.bearer : ""), bearer_len,
                    NULL, 0u,
                    20000u,
                    (const uint8_t *)(job.ca_file != NULL ? job.ca_file : ""), ca_len,
                    NULL, 0u, NULL, 0u,
                    (volatile int *)&g_imgq_inflight[wid].cancel);
                if (http_res != NULL && http_res->status == 200 && http_res->body != NULL && http_res->body_len > 0u) {
                    rp_disk_cache_write(job.url, dim_tag, http_res->body, http_res->body_len);
                    if (job.crop_h > 0u) {
                        uint8_t *owned = http_res->body;
                        size_t owned_len = http_res->body_len;
                        http_res->body = NULL;
                        http_res->body_len = 0u;
                        rp_strip_cache_put(job.url, owned, owned_len);
                        int got_token = rp_strip_cache_find(job.url, &img_bytes, &img_len);
                        if (got_token > 0) cache_token = got_token;
                    } else {
                        img_bytes = http_res->body;
                        img_len = http_res->body_len;
                    }
                } else if (__atomic_load_n(&g_imgq_inflight[wid].cancel, __ATOMIC_ACQUIRE) == 0) {
                    __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG,
                        "HTTP failed slot=%u status=%lld len=%zu err=%s",
                        job.slot, http_res != NULL ? (long long)http_res->status : -1LL,
                        http_res != NULL ? http_res->body_len : 0u,
                        http_res != NULL ? http_res->error : "null");
                }
            }
            if (wanted && __atomic_load_n(&g_imgq_inflight[wid].cancel, __ATOMIC_ACQUIRE) == 0 &&
                img_bytes != NULL && img_len > 0u && (scratch == NULL || scratch_cap < max_bytes)) {
                __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG,
                    "scratch allocation failed slot=%u need=%zu", job.slot, max_bytes);
            }
            if (wanted && __atomic_load_n(&g_imgq_inflight[wid].cancel, __ATOMIC_ACQUIRE) == 0 &&
                rp_imgq_key_desired(job.key) && img_bytes != NULL && img_len > 0u &&
                scratch != NULL && scratch_cap >= max_bytes) {
                uint64_t packed = 0u;
                if (job.crop_h > 0u) {
                    packed = redspine_android_decode_image_region(
                        img_bytes, img_len, scratch, (uint64_t)max_bytes, max_dim, job.crop_y, job.crop_h);
                    if (packed == 0u && job.crop_y == 0u) {
                        packed = redspine_android_decode_image(
                            img_bytes, img_len, scratch, (uint64_t)max_bytes, max_dim);
                    }
                } else {
                    packed = redspine_android_decode_image(
                        img_bytes, img_len, scratch, (uint64_t)max_bytes, max_dim);
                }
                if (packed == 0u) {
                    __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG,
                        "decode failed slot=%u y=%u h=%u len=%zu",
                        job.slot, job.crop_y, job.crop_h, img_len);
                }
                if (packed != 0u) {
                    uint32_t w = (uint32_t)((packed >> 32u) & 0xFFFFFFFFu);
                    uint32_t h = (uint32_t)(packed & 0xFFFFFFFFu);
                    uint64_t need = (uint64_t)w * (uint64_t)h * 4u;
                    if (w > 0u && h > 0u && need <= (uint64_t)max_bytes) {
                        uint8_t *copy = (uint8_t *)malloc((size_t)need);
                        if (copy != NULL) {
                            memcpy(copy, scratch, (size_t)need);
                            res->ok = 1u;
                            res->w = w;
                            res->h = h;
                            res->rgba = copy;
                            res->rgba_len = need;
                        }
                    }
                }
            }
            if (cache_token > 0) rp_strip_cache_unpin(cache_token);
            if (local_buf != NULL) free(local_buf);
            if (http_res != NULL) redspine_android_https_free(http_res);
        }
        rp_imgq_job_clear(&job);

        pthread_mutex_lock(&g_imgq_mu);
        g_imgq_inflight[wid].active = false;
        g_imgq_inflight[wid].gen = 0u;
        g_imgq_inflight[wid].slot = 0u;
        g_imgq_inflight[wid].rank = UINT32_MAX;
        g_imgq_inflight[wid].max_dim = 0u;
        g_imgq_inflight[wid].key[0] = '\0';
        __atomic_store_n(&g_imgq_inflight[wid].cancel, 0, __ATOMIC_RELEASE);
        if (res != NULL && res->ok != 0u && res->gen == g_imgq_gen &&
            g_imgq_ready_count < RP_IMGQ_CAP) {
            uint32_t rank = rp_imgq_key_rank(res->key);
            if (rank != UINT32_MAX) {
                res->rank = rank;
                size_t tail = (g_imgq_ready_head + g_imgq_ready_count) % RP_IMGQ_CAP;
                g_imgq_ready[tail] = res;
                g_imgq_ready_count++;
                res = NULL;
            }
        }
        pthread_cond_broadcast(&g_imgq_cv);
        pthread_mutex_unlock(&g_imgq_mu);
        if (res != NULL) rp_imgq_res_free_internal(res);
    }
    return NULL;
}

static bool rp_imgq_ensure_started_locked(void) {
    while (g_imgq_workers < RP_IMGQ_WORKERS) {
        pthread_t th;
        uint32_t wid = g_imgq_workers;
        if (pthread_create(&th, NULL, rp_imgq_worker_main, (void *)(uintptr_t)wid) != 0) break;
        (void)pthread_detach(th);
        g_imgq_workers++;
    }
    return g_imgq_workers > 0u;
}

uint64_t redspine_android_imgq_enqueue(
    uint32_t slot,
    const uint8_t *url_key, size_t url_key_len,
    const uint8_t *full_url, size_t full_url_len,
    const uint8_t *bearer, size_t bearer_len,
    const uint8_t *ca_file, size_t ca_file_len,
    uint32_t max_dim, uint32_t crop_y, uint32_t crop_h) {
    if (slot == 0u || url_key == NULL || url_key_len == 0u || url_key_len >= RP_IMGQ_KEY_MAX ||
        full_url == NULL || full_url_len == 0u) {
        return 0u;
    }
    char key_buf[RP_IMGQ_KEY_MAX];
    memcpy(key_buf, url_key, url_key_len);
    key_buf[url_key_len] = '\0';
    uint32_t rank = rp_imgq_key_rank(key_buf);
    if (rank == UINT32_MAX) rank = 0u;

    pthread_mutex_lock(&g_imgq_mu);
    if (!rp_imgq_ensure_started_locked()) {
        pthread_mutex_unlock(&g_imgq_mu);
        __android_log_print(ANDROID_LOG_WARN, RP_IMGQ_LOG_TAG, "worker start failed slot=%u", slot);
        return 0u;
    }
    for (uint32_t wi = 0u; wi < RP_IMGQ_WORKERS; wi++) {
        if (g_imgq_inflight[wi].active && g_imgq_inflight[wi].gen == g_imgq_gen &&
            g_imgq_inflight[wi].slot == slot && strcmp(g_imgq_inflight[wi].key, key_buf) == 0 &&
            __atomic_load_n(&g_imgq_inflight[wi].cancel, __ATOMIC_ACQUIRE) == 0) {
            g_imgq_inflight[wi].rank = rank;
            pthread_cond_broadcast(&g_imgq_cv);
            pthread_mutex_unlock(&g_imgq_mu);
            return 1u;
        }
    }
    for (size_t i = 0u; i < g_imgq_ready_count; i++) {
        RpImgResult *r = g_imgq_ready[(g_imgq_ready_head + i) % RP_IMGQ_CAP];
        if (r != NULL && r->gen == g_imgq_gen && r->slot == slot && strcmp(r->key, key_buf) == 0) {
            r->rank = rank;
            pthread_mutex_unlock(&g_imgq_mu);
            return 1u;
        }
    }
    for (size_t i = 0u; i < g_imgq_count; i++) {
        RpImgJob *p = &g_imgq_pending[i];
        if (strcmp(p->key, key_buf) == 0) {
            p->rank = rank;
            pthread_cond_broadcast(&g_imgq_cv);
            pthread_mutex_unlock(&g_imgq_mu);
            return 1u;
        }
    }
    /* Same slot now names a different URL: replace that queued job. */
    RpImgJob *replace = NULL;
    for (size_t i = 0u; i < g_imgq_count; i++) {
        if (g_imgq_pending[i].slot == slot) { replace = &g_imgq_pending[i]; break; }
    }
    if (replace == NULL && g_imgq_count >= RP_IMGQ_CAP) {
        pthread_mutex_unlock(&g_imgq_mu);
        return 0u;
    }
    char *nu = rp_dup_bytes_cstr(full_url, full_url_len);
    char *nb = rp_dup_bytes_cstr(bearer, bearer_len);
    char *nc = rp_dup_bytes_cstr(ca_file, ca_file_len);
    if (nu == NULL || nb == NULL || nc == NULL) {
        free(nu); free(nb); free(nc);
        pthread_mutex_unlock(&g_imgq_mu);
        return 0u;
    }
    RpImgJob *j = replace != NULL ? replace : &g_imgq_pending[g_imgq_count++];
    if (replace != NULL) {
        free(j->url); free(j->bearer); free(j->ca_file);
    }
    memset(j, 0, sizeof(*j));
    j->gen = g_imgq_gen;
    j->slot = slot;
    j->rank = rank;
    j->seq = ++g_imgq_seq;
    snprintf(j->key, sizeof(j->key), "%s", key_buf);
    j->url = nu;
    j->bearer = nb;
    j->ca_file = nc;
    j->max_dim = max_dim;
    j->crop_y = crop_y;
    j->crop_h = crop_h;
    pthread_cond_broadcast(&g_imgq_cv);
    pthread_mutex_unlock(&g_imgq_mu);
    return 1u;
}

void *redspine_android_imgq_poll(void) {
    pthread_mutex_lock(&g_imgq_mu);
    // Drop and free any stale-generation results first so they never leak or clog the ring.
    size_t live = 0u;
    for (size_t i = 0u; i < g_imgq_ready_count; i++) {
        size_t idx = (g_imgq_ready_head + i) % RP_IMGQ_CAP;
        RpImgResult *cand = g_imgq_ready[idx];
        if (cand != NULL && cand->gen == g_imgq_gen) {
            if (live != i) {
                g_imgq_ready[(g_imgq_ready_head + live) % RP_IMGQ_CAP] = cand;
                g_imgq_ready[idx] = NULL;
            }
            live++;
        } else {
            if (cand != NULL) rp_imgq_res_free_internal(cand);
            g_imgq_ready[idx] = NULL;
        }
    }
    g_imgq_ready_count = live;
    if (g_imgq_ready_count == 0u) g_imgq_ready_head = 0u;
    RpImgResult *r = NULL;
    size_t pick = RP_IMGQ_CAP;
    uint32_t best_rank = UINT32_MAX;
    for (size_t i = 0u; i < g_imgq_ready_count; i++) {
        size_t idx = (g_imgq_ready_head + i) % RP_IMGQ_CAP;
        RpImgResult *cand = g_imgq_ready[idx];
        if (cand != NULL && cand->gen == g_imgq_gen && cand->rank < best_rank) {
            best_rank = cand->rank;
            pick = i;
        }
    }
    if (pick != RP_IMGQ_CAP) {
        size_t idx = (g_imgq_ready_head + pick) % RP_IMGQ_CAP;
        r = g_imgq_ready[idx];
        for (size_t i = pick; i + 1u < g_imgq_ready_count; i++) {
            g_imgq_ready[(g_imgq_ready_head + i) % RP_IMGQ_CAP] =
                g_imgq_ready[(g_imgq_ready_head + i + 1u) % RP_IMGQ_CAP];
        }
        g_imgq_ready[(g_imgq_ready_head + g_imgq_ready_count - 1u) % RP_IMGQ_CAP] = NULL;
        g_imgq_ready_count--;
        if (g_imgq_ready_count == 0u) g_imgq_ready_head = 0u;
    }
    pthread_mutex_unlock(&g_imgq_mu);
    return r;
}

uint32_t redspine_android_imgq_res_slot(void *h) {
    RpImgResult *r = (RpImgResult *)h;
    return r != NULL ? r->slot : 0u;
}

uint64_t redspine_android_imgq_res_ok(void *h) {
    RpImgResult *r = (RpImgResult *)h;
    return r != NULL ? (uint64_t)r->ok : 0u;
}

uint32_t redspine_android_imgq_res_w(void *h) {
    RpImgResult *r = (RpImgResult *)h;
    return r != NULL ? r->w : 0u;
}

uint32_t redspine_android_imgq_res_h(void *h) {
    RpImgResult *r = (RpImgResult *)h;
    return r != NULL ? r->h : 0u;
}

uint64_t redspine_android_imgq_res_key(void *h, uint8_t *out, uint64_t out_cap) {
    RpImgResult *r = (RpImgResult *)h;
    if (r == NULL || out == NULL || out_cap == 0u) return 0u;
    size_t n = strlen(r->key);
    size_t copy = n < (size_t)out_cap ? n : (size_t)out_cap;
    if (copy > 0u) memcpy(out, r->key, copy);
    return (uint64_t)copy;
}

uint64_t redspine_android_imgq_res_rgba_len(void *h) {
    RpImgResult *r = (RpImgResult *)h;
    return r != NULL ? r->rgba_len : 0u;
}

uint64_t redspine_android_imgq_res_rgba_copy(void *h, uint8_t *out, uint64_t out_cap) {
    RpImgResult *r = (RpImgResult *)h;
    if (r == NULL || r->rgba == NULL || out == NULL || out_cap == 0u) return 0u;
    uint64_t copy = r->rgba_len < out_cap ? r->rgba_len : out_cap;
    memcpy(out, r->rgba, (size_t)copy);
    return copy;
}

uint8_t *redspine_android_imgq_res_rgba_detach(void *h) {
    RpImgResult *r = (RpImgResult *)h;
    if (r == NULL) return NULL;
    uint8_t *pixels = r->rgba;
    r->rgba = NULL;
    r->rgba_len = 0u;
    return pixels;
}

void redspine_android_imgq_res_free(void *h) {
    rp_imgq_res_free_internal((RpImgResult *)h);
}

static bool rp_imgq_payload_has_key(const uint8_t *payload, size_t len, const char *key) {
    return rp_imgq_payload_key_rank(payload, len, key) != UINT32_MAX;
}

// Position of `key` in the payload's priority order, or UINT32_MAX when absent.
static uint32_t rp_imgq_payload_key_rank(const uint8_t *payload, size_t len, const char *key) {
    if (payload == NULL || key == NULL || len == 0u) return UINT32_MAX;
    size_t klen = strlen(key);
    if (klen == 0u || klen > len) return UINT32_MAX;
    size_t i = 0u;
    uint32_t rank = 0u;
    while (i < len) {
        size_t j = i;
        while (j < len && payload[j] != ';') j++;
        if (j - i == klen && memcmp(payload + i, key, klen) == 0) return rank;
        rank++;
        i = j < len ? j + 1u : len;
    }
    return UINT32_MAX;
}

// Drop queued/ready image work whose slot/key is no longer in the active payload.
// Keeps the worker free for the page the reader is actually looking at after fast scrolling.
void redspine_android_imgq_retain(const uint8_t *payload, size_t len) {
    rp_imgq_desired_set(payload, len);
    pthread_mutex_lock(&g_imgq_mu);
    // Drop queued work outside the window, refresh every survivor's priority, then sort.
    size_t write = 0u;
    for (size_t read = 0u; read < g_imgq_count; read++) {
        RpImgJob *job = &g_imgq_pending[read];
        uint32_t rank = rp_imgq_payload_key_rank(payload, len, job->key);
        if (rank != UINT32_MAX) {
            job->rank = rank;
            if (write != read) {
                g_imgq_pending[write] = *job;
                memset(job, 0, sizeof(RpImgJob));
            }
            write++;
        } else {
            rp_imgq_job_clear(job);
        }
    }
    for (size_t i = write; i < g_imgq_count; i++) {
        memset(&g_imgq_pending[i], 0, sizeof(RpImgJob));
    }
    g_imgq_count = write;
    for (size_t i = 1u; i < g_imgq_count; i++) {
        RpImgJob job = g_imgq_pending[i];
        size_t j = i;
        while (j > 0u &&
               (g_imgq_pending[j - 1u].rank > job.rank ||
                (g_imgq_pending[j - 1u].rank == job.rank &&
                 g_imgq_pending[j - 1u].seq > job.seq))) {
            g_imgq_pending[j] = g_imgq_pending[j - 1u];
            j--;
        }
        g_imgq_pending[j] = job;
    }
    size_t rwrite = 0u;
    for (size_t read = 0u; read < g_imgq_ready_count; read++) {
        size_t idx = (g_imgq_ready_head + read) % RP_IMGQ_CAP;
        RpImgResult *res = g_imgq_ready[idx];
        if (res != NULL && res->gen == g_imgq_gen) {
            uint32_t rank = rp_imgq_payload_key_rank(payload, len, res->key);
            if (rank != UINT32_MAX) {
                res->rank = rank;
                if (rwrite != read) {
                    size_t dst = (g_imgq_ready_head + rwrite) % RP_IMGQ_CAP;
                    g_imgq_ready[dst] = res;
                    g_imgq_ready[idx] = NULL;
                }
                rwrite++;
                continue;
            }
            rp_imgq_res_free_internal(res);
            g_imgq_ready[idx] = NULL;
        } else if (res != NULL) {
            rp_imgq_res_free_internal(res);
            g_imgq_ready[idx] = NULL;
        }
    }
    for (size_t i = rwrite; i < g_imgq_ready_count; i++) {
        g_imgq_ready[(g_imgq_ready_head + i) % RP_IMGQ_CAP] = NULL;
    }
    g_imgq_ready_count = rwrite;
    if (g_imgq_ready_count == 0u) g_imgq_ready_head = 0u;
    // Abort in-flight downloads whose page left the window so a worker turns to current pages.
    for (uint32_t wi = 0u; wi < RP_IMGQ_WORKERS; wi++) {
        if (!g_imgq_inflight[wi].active) continue;
        uint32_t rank = rp_imgq_payload_key_rank(payload, len, g_imgq_inflight[wi].key);
        if (rank == UINT32_MAX) {
            g_imgq_inflight[wi].rank = UINT32_MAX;
            __atomic_store_n(&g_imgq_inflight[wi].cancel, 1, __ATOMIC_RELEASE);
        } else {
            g_imgq_inflight[wi].rank = rank;
        }
    }
    pthread_cond_broadcast(&g_imgq_cv);
    pthread_mutex_unlock(&g_imgq_mu);
}

uint64_t redspine_android_imgq_busy(void) {
    pthread_mutex_lock(&g_imgq_mu);
    uint64_t inflight = 0u;
    for (uint32_t wi = 0u; wi < RP_IMGQ_WORKERS; wi++) {
        if (g_imgq_inflight[wi].active) inflight++;
    }
    uint64_t n = (uint64_t)g_imgq_count + (uint64_t)g_imgq_ready_count + inflight;
    pthread_mutex_unlock(&g_imgq_mu);
    return n;
}

void redspine_android_imgq_clear(void) {
    pthread_mutex_lock(&g_imgq_mu);
    g_imgq_gen++;
    for (size_t i = 0u; i < g_imgq_count; i++) {
        rp_imgq_job_clear(&g_imgq_pending[i]);
    }
    g_imgq_count = 0u;
    for (size_t i = 0u; i < g_imgq_ready_count; i++) {
        size_t idx = (g_imgq_ready_head + i) % RP_IMGQ_CAP;
        rp_imgq_res_free_internal(g_imgq_ready[idx]);
        g_imgq_ready[idx] = NULL;
    }
    g_imgq_ready_head = 0u;
    g_imgq_ready_count = 0u;
    for (uint32_t wi = 0u; wi < RP_IMGQ_WORKERS; wi++) {
        if (g_imgq_inflight[wi].active) {
            __atomic_store_n(&g_imgq_inflight[wi].cancel, 1, __ATOMIC_RELEASE);
        }
    }
    pthread_cond_broadcast(&g_imgq_cv);
    pthread_mutex_unlock(&g_imgq_mu);
    rp_imgq_desired_set(NULL, 0u);
}

/* ------------------------------------------------------------------------- */
/* Background JobService bridge + JNI_OnLoad                                 */
/* ------------------------------------------------------------------------- */

extern int32_t blood_last_trap_code(void);
extern const char *blood_last_trap_msg(void);
extern uint64_t blood_android_job_refresh(
    const uint8_t *files_ptr, size_t files_len,
    uint64_t metered, uint64_t now_ms, uint64_t local_hour,
    uint64_t last_refresh_ms, uint64_t last_unread,
    const uint8_t *err_ptr, size_t err_len,
    uint8_t *out, size_t out_cap);
extern uint64_t blood_android_job_offline(
    const uint8_t *files_ptr, size_t files_len,
    uint64_t now_ms, uint64_t deadline_ms, uint64_t local_hour,
    uint8_t *out, size_t out_cap);
extern uint64_t blood_android_job_offline_has_queued(const uint8_t *files_ptr, size_t files_len);

static volatile uint32_t g_job_foreground = 0u;

void redspine_android_job_set_foreground(uint32_t active) {
    __atomic_store_n(&g_job_foreground, active != 0u ? 1u : 0u, __ATOMIC_RELEASE);
}

uint64_t redspine_android_job_foreground_active(void) {
    return __atomic_load_n(&g_job_foreground, __ATOMIC_ACQUIRE) != 0u ? 1u : 0u;
}

static uint8_t *rp_job_dup_jstring(JNIEnv *env, jstring s, size_t *out_len) {
    if (out_len != NULL) *out_len = 0u;
    if (s == NULL) return NULL;
    const char *utf = (*env)->GetStringUTFChars(env, s, NULL);
    if (utf == NULL) {
        rp_clear_exc(env);
        return NULL;
    }
    size_t len = strlen(utf);
    uint8_t *copy = (uint8_t *)malloc(len > 0u ? len : 1u);
    if (copy != NULL && len > 0u) memcpy(copy, utf, len);
    (*env)->ReleaseStringUTFChars(env, s, utf);
    if (copy == NULL) return NULL;
    if (out_len != NULL) *out_len = len;
    return copy;
}

static jstring rp_job_empty_string(JNIEnv *env) {
    return rp_new_jstring(env, (const uint8_t *)"", 0u);
}

static bool rp_job_check_trap(const char *label) {
    int32_t code = blood_last_trap_code();
    if (code == 0) return false;
    const char *msg = blood_last_trap_msg();
    __android_log_print(ANDROID_LOG_ERROR, "RedspineJob", "%s trapped (%d): %s",
        label, (int)code, msg != NULL ? msg : "");
    return true;
}

static jstring rp_job_native_refresh(
    JNIEnv *env, jclass cls,
    jstring files_dir, jboolean metered, jlong now_ms, jint local_hour,
    jlong last_refresh_ms, jint last_unread, jstring last_error) {
    (void)cls;
    size_t files_len = 0u, err_len = 0u;
    uint8_t *files = rp_job_dup_jstring(env, files_dir, &files_len);
    uint8_t *err = rp_job_dup_jstring(env, last_error, &err_len);
    if ((files == NULL && files_len > 0u) || (err == NULL && err_len > 0u)) {
        free(files);
        free(err);
        return rp_job_empty_string(env);
    }
    uint8_t out[16384];
    uint64_t n = blood_android_job_refresh(
        files, files_len,
        metered ? 1u : 0u,
        now_ms > 0 ? (uint64_t)now_ms : 0u,
        local_hour > 0 ? (uint64_t)local_hour : 0u,
        last_refresh_ms > 0 ? (uint64_t)last_refresh_ms : 0u,
        last_unread > 0 ? (uint64_t)last_unread : 0u,
        err, err_len,
        out, sizeof(out));
    free(files);
    free(err);
    if (rp_job_check_trap("refresh")) return rp_job_empty_string(env);
    size_t len = n > (uint64_t)sizeof(out) ? sizeof(out) : (size_t)n;
    jstring res = rp_new_jstring(env, out, len);
    return res != NULL ? res : rp_job_empty_string(env);
}

static jstring rp_job_native_offline_run(
    JNIEnv *env, jclass cls,
    jstring files_dir, jlong now_ms, jlong deadline_ms, jint local_hour) {
    (void)cls;
    size_t files_len = 0u;
    uint8_t *files = rp_job_dup_jstring(env, files_dir, &files_len);
    if (files == NULL && files_len > 0u) return rp_job_empty_string(env);
    uint8_t out[16384];
    uint64_t n = blood_android_job_offline(
        files, files_len,
        now_ms > 0 ? (uint64_t)now_ms : 0u,
        deadline_ms > 0 ? (uint64_t)deadline_ms : 0u,
        local_hour > 0 ? (uint64_t)local_hour : 0u,
        out, sizeof(out));
    free(files);
    if (rp_job_check_trap("offline")) return rp_job_empty_string(env);
    size_t len = n > (uint64_t)sizeof(out) ? sizeof(out) : (size_t)n;
    jstring res = rp_new_jstring(env, out, len);
    return res != NULL ? res : rp_job_empty_string(env);
}

static jboolean rp_job_native_offline_has_queued(JNIEnv *env, jclass cls, jstring files_dir) {
    (void)cls;
    size_t files_len = 0u;
    uint8_t *files = rp_job_dup_jstring(env, files_dir, &files_len);
    if (files == NULL && files_len > 0u) return JNI_FALSE;
    uint64_t res = blood_android_job_offline_has_queued(files, files_len);
    free(files);
    if (rp_job_check_trap("offline_has_queued")) return JNI_FALSE;
    return res != 0u ? JNI_TRUE : JNI_FALSE;
}

static void rp_job_native_set_foreground(JNIEnv *env, jclass cls, jboolean active) {
    (void)env;
    (void)cls;
    redspine_android_job_set_foreground(active ? 1u : 0u);
}

static jclass rp_job_find_bridge(JNIEnv *env) {
    jclass bridge = (*env)->FindClass(env, "dev/luis/redspine/app/RedspineJobBridge");
    if (bridge != NULL && !(*env)->ExceptionCheck(env)) return bridge;
    rp_clear_exc(env);
    jclass loader_cls = (*env)->FindClass(env, "java/lang/ClassLoader");
    if (loader_cls == NULL || (*env)->ExceptionCheck(env)) {
        rp_clear_exc(env);
        return NULL;
    }
    jmethodID get_sys = (*env)->GetStaticMethodID(env, loader_cls, "getSystemClassLoader", "()Ljava/lang/ClassLoader;");
    jmethodID load_class = (*env)->GetMethodID(env, loader_cls, "loadClass", "(Ljava/lang/String;)Ljava/lang/Class;");
    if (get_sys == NULL || load_class == NULL || (*env)->ExceptionCheck(env)) {
        rp_clear_exc(env);
        (*env)->DeleteLocalRef(env, loader_cls);
        return NULL;
    }
    jobject loader = (*env)->CallStaticObjectMethod(env, loader_cls, get_sys);
    if (loader == NULL || (*env)->ExceptionCheck(env)) {
        rp_clear_exc(env);
        (*env)->DeleteLocalRef(env, loader_cls);
        return NULL;
    }
    jstring name = (*env)->NewStringUTF(env, "dev.luis.redspine.app.RedspineJobBridge");
    jobject loaded = name != NULL ? (*env)->CallObjectMethod(env, loader, load_class, name) : NULL;
    if ((*env)->ExceptionCheck(env)) rp_clear_exc(env);
    if (name != NULL) (*env)->DeleteLocalRef(env, name);
    (*env)->DeleteLocalRef(env, loader);
    (*env)->DeleteLocalRef(env, loader_cls);
    if (loaded == NULL) return NULL;
    return (jclass)loaded;
}

int32_t redspine_android_jni_on_load(uint64_t vm_ptr) {
    JavaVM *vm = (JavaVM *)(uintptr_t)vm_ptr;
    if (vm == NULL) return -1;
    redspine_android_platform_set_vm(vm);
    bool attached = false;
    JNIEnv *env = NULL;
    if (rp_attach_env(&env, &attached)) {
        if ((*env)->PushLocalFrame(env, 32) == 0) {
            jclass bridge = rp_job_find_bridge(env);
            if (bridge != NULL) {
                static const JNINativeMethod methods[] = {
                    { (char *)"nativeRefresh", (char *)"(Ljava/lang/String;ZJIJILjava/lang/String;)Ljava/lang/String;", (void *)rp_job_native_refresh },
                    { (char *)"nativeOfflineRun", (char *)"(Ljava/lang/String;JJI)Ljava/lang/String;", (void *)rp_job_native_offline_run },
                    { (char *)"nativeOfflineHasQueued", (char *)"(Ljava/lang/String;)Z", (void *)rp_job_native_offline_has_queued },
                    { (char *)"nativeSetForeground", (char *)"(Z)V", (void *)rp_job_native_set_foreground },
                };
                if ((*env)->RegisterNatives(env, bridge, methods, 4) != JNI_OK) {
                    rp_clear_exc(env);
                    __android_log_print(ANDROID_LOG_ERROR, "RedspineJob",
                        "RegisterNatives failed for RedspineJobBridge");
                } else {
                    __android_log_print(ANDROID_LOG_INFO, "RedspineJob",
                        "Registered RedspineJobBridge natives");
                }
            } else {
                rp_clear_exc(env);
                __android_log_print(ANDROID_LOG_WARN, "RedspineJob",
                    "RedspineJobBridge class unavailable during JNI_OnLoad");
            }
            (void)(*env)->PopLocalFrame(env, NULL);
        } else {
            rp_clear_exc(env);
        }
        rp_detach_env(attached);
    } else {
        __android_log_print(ANDROID_LOG_ERROR, "RedspineJob", "JNI_OnLoad could not attach JNIEnv");
    }
    return JNI_VERSION_1_6;
}
