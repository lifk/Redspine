/* Redspine M2 audited-native TLS egress shim (OpenSSL libssl/libcrypto).
 *
 * Trust boundary: OpenSSL executes as trusted native code. Blood owns URLs, HTTP framing,
 * policy and limits; this shim owns DNS/TCP connect, SNI, certificate-chain and hostname
 * verification, and the TLS record layer. The default export always verifies the chain and
 * hostname with no plaintext fallback. A separate legacy opt-in export exists solely for
 * explicitly configured self-signed IRC servers; HTTPS callers must use the verified path.
 *
 * Public C ABI consumed by src/tls_ffi.blood.
 */
#define _POSIX_C_SOURCE 200809L
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>
#include <pthread.h>
#include <openssl/err.h>
#include <openssl/ssl.h>
#include <openssl/x509v3.h>

#define TLSE_OK 0
#define TLSE_INVALID_ARG -1
#define TLSE_DNS -2
#define TLSE_CONNECT -3
#define TLSE_TIMEOUT -4
#define TLSE_TLS_INIT -5
#define TLSE_HANDSHAKE -6
#define TLSE_CERT_VERIFY -7
#define TLSE_HOSTNAME -8
#define TLSE_IO -9
#define TLSE_CLOSED -10
#define TLSE_BLOCKED -11

typedef struct {
    int fd;
    SSL_CTX *ctx;
    SSL *ssl;
    int timed_out;
    uint32_t timeout_ms;
    char pool_host[256];
    uint32_t pool_port;
    char pool_ca[1024];
    int pool_public;
} redspine_tls_conn;

#define TLSPOOL_MAX 64u
#define TLSPOOL_IDLE_MS 20000u

typedef struct {
    redspine_tls_conn *conn;
    uint64_t idle_since_ms;
} TlsPoolSlot;

static TlsPoolSlot g_tls_pool[TLSPOOL_MAX];
static size_t g_tls_pool_count = 0u;
static pthread_mutex_t g_tls_pool_mu = PTHREAD_MUTEX_INITIALIZER;

static void set_err(char *buf, size_t cap, size_t *len, const char *msg) {
    if (!buf || cap == 0) return;
    size_t n = strlen(msg);
    if (n >= cap) n = cap - 1;
    memcpy(buf, msg, n);
    buf[n] = '\0';
    if (len) *len = n;
}

static void set_openssl_err(char *buf, size_t cap, size_t *len, const char *prefix) {
    unsigned long e = ERR_get_error();
    char detail[200];
    if (e == 0) {
        snprintf(detail, sizeof(detail), "%s", prefix);
    } else {
        char s[160];
        ERR_error_string_n(e, s, sizeof(s));
        snprintf(detail, sizeof(detail), "%s: %s", prefix, s);
    }
    set_err(buf, cap, len, detail);
}

static int port_valid(uint32_t port) { return port >= 1u && port <= 65535u; }

static int set_nonblocking(int fd) {
    int fl = fcntl(fd, F_GETFL, 0);
    if (fl < 0) return -1;
    return fcntl(fd, F_SETFL, fl | O_NONBLOCK);
}

static int wait_fd(int fd, int want_write, uint32_t deadline_ms) {
    for (;;) {
        struct pollfd pfd;
        pfd.fd = fd;
        pfd.events = (short)(want_write ? POLLOUT : POLLIN);
        pfd.revents = 0;
        int timeout = 1000;
        if (deadline_ms > 0) timeout = (int)deadline_ms;
        int rc = poll(&pfd, 1, timeout);
        if (rc > 0) return 0;
        if (rc == 0) return -4; /* timeout */
        if (errno == EINTR) continue;
        return -1;
    }
}

/* Monotonic millisecond clock. */
static int64_t now_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000 + (int64_t)(ts.tv_nsec / 1000000);
}

static int sockaddr_is_public(const struct sockaddr *sa) {
    if (!sa) return 0;
    if (sa->sa_family == AF_INET) {
        const struct sockaddr_in *sin = (const struct sockaddr_in *)sa;
        uint32_t ip = ntohl(sin->sin_addr.s_addr);
        uint32_t a = (ip >> 24) & 0xffu;
        uint32_t b = (ip >> 16) & 0xffu;
        if (a == 0u || a == 10u || a == 127u) return 0;
        if (a == 100u && b >= 64u && b <= 127u) return 0;
        if (a == 169u && b == 254u) return 0;
        if (a == 172u && b >= 16u && b <= 31u) return 0;
        if (a == 192u && b == 168u) return 0;
        if (a == 192u && b == 0u) return 0;
        if (a == 198u && (b == 18u || b == 19u)) return 0;
        if (a == 198u && b == 51u) return 0;
        if (a == 203u && b == 0u) return 0;
        if (a >= 224u) return 0;
        return 1;
    }
    if (sa->sa_family == AF_INET6) {
        const struct sockaddr_in6 *sin6 = (const struct sockaddr_in6 *)sa;
        const struct in6_addr *ip = &sin6->sin6_addr;
        if (IN6_IS_ADDR_V4MAPPED(ip)) {
            struct sockaddr_in v4;
            memset(&v4, 0, sizeof(v4));
            v4.sin_family = AF_INET;
            memcpy(&v4.sin_addr, &ip->s6_addr[12], 4);
            return sockaddr_is_public((const struct sockaddr *)&v4);
        }
        if (IN6_IS_ADDR_UNSPECIFIED(ip) || IN6_IS_ADDR_LOOPBACK(ip) || IN6_IS_ADDR_MULTICAST(ip) || IN6_IS_ADDR_LINKLOCAL(ip)) return 0;
        if ((ip->s6_addr[0] & 0xfeu) == 0xfcu) return 0;
        if (ip->s6_addr[0] == 0xffu) return 0;
        return 1;
    }
    return 0;
}

static int connect_with_timeout(const char *host, uint32_t port, uint32_t timeout_ms, int *out_fd, char *err_buf, size_t err_cap, size_t *err_len, int require_public) {
    char portstr[16];
    snprintf(portstr, sizeof(portstr), "%u", port);
    struct addrinfo hints;
    memset(&hints, 0, sizeof(hints));
    hints.ai_socktype = SOCK_STREAM;
    hints.ai_family = AF_UNSPEC;
    struct addrinfo *res = NULL;
    int gai = getaddrinfo(host, portstr, &hints, &res);
    if (gai != 0 || !res) {
        char msg[240];
        snprintf(msg, sizeof(msg), "resolve %s failed: %s", host, gai_strerror(gai));
        set_err(err_buf, err_cap, err_len, msg);
        return TLSE_DNS;
    }
    int64_t deadline = now_ms() + (int64_t)timeout_ms;
    int last_rc = TLSE_CONNECT;
    int last_errno = 0;
    int seen_blocked = 0;
    int fd = -1;
    for (struct addrinfo *ai = res; ai; ai = ai->ai_next) {
        if (require_public && !sockaddr_is_public(ai->ai_addr)) { seen_blocked = 1; continue; }
        fd = socket(ai->ai_family, ai->ai_socktype, ai->ai_protocol);
        if (fd < 0) { last_errno = errno; continue; }
        if (set_nonblocking(fd) != 0) { last_errno = errno; close(fd); fd = -1; continue; }
        int rc = connect(fd, ai->ai_addr, ai->ai_addrlen);
        if (rc == 0) { last_rc = TLSE_OK; break; }
        if (errno != EINPROGRESS) { last_errno = errno; last_rc = TLSE_CONNECT; close(fd); fd = -1; continue; }
        int64_t remain = deadline - now_ms();
        if (remain <= 0) { last_errno = ETIMEDOUT; last_rc = TLSE_TIMEOUT; close(fd); fd = -1; continue; }
        if (wait_fd(fd, 1, (uint32_t)remain) != 0) {
            last_errno = ETIMEDOUT; last_rc = TLSE_TIMEOUT; close(fd); fd = -1; continue;
        }
        int soerr = 0;
        socklen_t slen = sizeof(soerr);
        if (getsockopt(fd, SOL_SOCKET, SO_ERROR, &soerr, &slen) != 0 || soerr != 0) {
            last_errno = soerr ? soerr : errno;
            last_rc = TLSE_CONNECT;
            close(fd); fd = -1; continue;
        }
        last_rc = TLSE_OK;
        break;
    }
    freeaddrinfo(res);
    if (last_rc != TLSE_OK || fd < 0) {
        char msg[240];
        if (require_public && seen_blocked && last_rc == TLSE_CONNECT && fd < 0) {
            /* Distinguish a host whose addresses were all non-public from a normal connect failure. */
            if (last_errno == 0) {
                snprintf(msg, sizeof(msg), "host %s resolves only to non-public addresses", host);
                set_err(err_buf, err_cap, err_len, msg);
                return TLSE_BLOCKED;
            }
        }
        if (last_rc == TLSE_TIMEOUT) snprintf(msg, sizeof(msg), "connect %s:%u timed out", host, port);
        else snprintf(msg, sizeof(msg), "connect %s:%u failed: %s", host, port, strerror(last_errno ? last_errno : ECONNREFUSED));
        set_err(err_buf, err_cap, err_len, msg);
        return last_rc;
    }
    *out_fd = fd;
    return TLSE_OK;
}

/* Performs TLS handshake on non-blocking fd with deadline. */
static int tls_handshake(redspine_tls_conn *c, uint32_t timeout_ms, char *err_buf, size_t err_cap, size_t *err_len) {
    int64_t deadline = now_ms() + (int64_t)timeout_ms;
    for (;;) {
        ERR_clear_error();
        int rc = SSL_connect(c->ssl);
        if (rc == 1) return TLSE_OK;
        int e = SSL_get_error(c->ssl, rc);
        if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) {
            int64_t remain = deadline - now_ms();
            if (remain <= 0) { set_err(err_buf, err_cap, err_len, "TLS handshake timed out"); return TLSE_TIMEOUT; }
            if (wait_fd(c->fd, e == SSL_ERROR_WANT_WRITE, (uint32_t)remain) != 0) {
                set_err(err_buf, err_cap, err_len, "TLS handshake timed out");
                return TLSE_TIMEOUT;
            }
            continue;
        }
        long vr = SSL_get_verify_result(c->ssl);
        if (vr != X509_V_OK) {
            if (vr == X509_V_ERR_HOSTNAME_MISMATCH || vr == X509_V_ERR_IP_ADDRESS_MISMATCH) {
                char msg[240];
                snprintf(msg, sizeof(msg), "certificate hostname mismatch: %s", X509_verify_cert_error_string(vr));
                set_err(err_buf, err_cap, err_len, msg);
                return TLSE_HOSTNAME;
            }
            char msg[260];
            snprintf(msg, sizeof(msg), "certificate verify failed (%ld): %s", vr, X509_verify_cert_error_string(vr));
            set_err(err_buf, err_cap, err_len, msg);
            return TLSE_CERT_VERIFY;
        }
        unsigned long qe = ERR_peek_error();
        if (qe == 0) {
            char msg[220];
            const char *es = (e == SSL_ERROR_SYSCALL) ? strerror(errno) : "no OpenSSL error detail";
            snprintf(msg, sizeof(msg), "TLS handshake failed (ssl_error=%d, %s)", e, es);
            set_err(err_buf, err_cap, err_len, msg);
        } else {
            set_openssl_err(err_buf, err_cap, err_len, "TLS handshake failed");
        }
        return TLSE_HANDSHAKE;
    }
}

/* host: UTF-8 bytes, port 1..65535, timeout_ms > 0, ca_file optional (empty = system trust store).
 * When verify_peer == 0, TLS 1.2+ encryption and SNI are preserved while skipping certificate-chain
 * and hostname checks (used only for opt-in self-signed IRC servers such as IRCHighway).
 * Returns opaque handle or NULL with err_code/err_buf set. */
static void *redspine_tls_connect_impl(
    const uint8_t *host_ptr,
    size_t host_len,
    uint32_t port,
    uint32_t timeout_ms,
    const uint8_t *ca_file_ptr,
    size_t ca_file_len,
    int verify_peer,
    int require_public,
    int32_t *out_err_code,
    uint8_t *err_buf,
    size_t err_cap,
    size_t *err_len
) {
    if (out_err_code) *out_err_code = 0;
    if (err_len) *err_len = 0;
    if (!host_ptr || host_len == 0 || host_len > 253 || !port_valid(port) || timeout_ms == 0 || !out_err_code) {
        if (out_err_code) *out_err_code = TLSE_INVALID_ARG;
        set_err(err_buf, err_cap, err_len, "invalid TLS connect arguments");
        return NULL;
    }
    char host[256];
    memcpy(host, host_ptr, host_len);
    host[host_len] = '\0';
    if (memchr(host, '\0', host_len) != NULL) {
        *out_err_code = TLSE_INVALID_ARG;
        set_err(err_buf, err_cap, err_len, "host contains NUL");
        return NULL;
    }
    /* Reject scheme/path/whitespace accidentally passed as a host. */
    for (size_t i = 0; i < host_len; i++) {
        unsigned char ch = (unsigned char)host[i];
        if (ch <= 0x20 || ch == '/' || ch == '\\' || ch == ':' || ch == '@' || ch == '?' || ch == '#') {
            *out_err_code = TLSE_INVALID_ARG;
            set_err(err_buf, err_cap, err_len, "invalid host character");
            return NULL;
        }
    }
    char ca_file[1024];
    ca_file[0] = '\0';
    if (verify_peer && ca_file_ptr && ca_file_len > 0) {
        if (ca_file_len >= sizeof(ca_file)) {
            *out_err_code = TLSE_INVALID_ARG;
            set_err(err_buf, err_cap, err_len, "CA file path too long");
            return NULL;
        }
        memcpy(ca_file, ca_file_ptr, ca_file_len);
        ca_file[ca_file_len] = '\0';
        if (memchr(ca_file, '\0', ca_file_len) != NULL) {
            *out_err_code = TLSE_INVALID_ARG;
            set_err(err_buf, err_cap, err_len, "CA file path contains NUL");
            return NULL;
        }
    }

    ERR_clear_error();
    int fd = -1;
    int crc = connect_with_timeout(host, port, timeout_ms, &fd, err_buf, err_cap, err_len, require_public);
    if (crc != TLSE_OK) { *out_err_code = crc; return NULL; }

    SSL_CTX *ctx = SSL_CTX_new(TLS_client_method());
    if (!ctx) {
        close(fd);
        *out_err_code = TLSE_TLS_INIT;
        set_openssl_err(err_buf, err_cap, err_len, "SSL_CTX_new failed");
        return NULL;
    }
    SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION);
    SSL_CTX_set_mode(ctx, SSL_MODE_AUTO_RETRY);
    SSL_CTX_set_options(ctx, SSL_OP_NO_TICKET);
#ifdef SSL_OP_IGNORE_UNEXPECTED_EOF
    /* Many HTTP/1.1 close-delimited servers end with TCP FIN instead of close_notify;
     * treat that as EOF. Content-Length/chunked truncation is still rejected by the
     * Blood HTTP framing checks. */
    SSL_CTX_set_options(ctx, SSL_OP_IGNORE_UNEXPECTED_EOF);
#endif
    if (verify_peer) {
        /* Hostname verification is enforced by OpenSSL before handshake completes. */
        SSL_CTX_set_verify(ctx, SSL_VERIFY_PEER, NULL);
        int load_ok;
        if (ca_file[0]) {
            load_ok = SSL_CTX_load_verify_locations(ctx, ca_file, NULL);
        } else {
            load_ok = SSL_CTX_set_default_verify_paths(ctx);
        }
        if (load_ok != 1) {
            SSL_CTX_free(ctx);
            close(fd);
            *out_err_code = TLSE_TLS_INIT;
            set_openssl_err(err_buf, err_cap, err_len, "loading trust store failed");
            return NULL;
        }
    } else {
        SSL_CTX_set_verify(ctx, SSL_VERIFY_NONE, NULL);
    }
    SSL *ssl = SSL_new(ctx);
    if (!ssl) {
        SSL_CTX_free(ctx);
        close(fd);
        *out_err_code = TLSE_TLS_INIT;
        set_openssl_err(err_buf, err_cap, err_len, "SSL_new failed");
        return NULL;
    }
    /* Determine whether host is an IP literal; set1_host handles DNS names and IPs in OpenSSL 3+
     * via X509_VERIFY_PARAM_set1_host, but set1_ip_asc is explicit for IP literals. */
    struct in_addr v4;
    struct in6_addr v6;
    int is_ip = inet_pton(AF_INET, host, &v4) == 1 || inet_pton(AF_INET6, host, &v6) == 1;
    int hok = 1;
    if (verify_peer) {
        X509_VERIFY_PARAM *param = SSL_get0_param(ssl);
        X509_VERIFY_PARAM_set_hostflags(param, X509_CHECK_FLAG_NO_PARTIAL_WILDCARDS);
        if (is_ip) {
            hok = X509_VERIFY_PARAM_set1_ip_asc(param, host);
        } else {
            hok = SSL_set_tlsext_host_name(ssl, host) == 1 && X509_VERIFY_PARAM_set1_host(param, host, 0) == 1;
            /* SNI must not be sent for IP literals (RFC 6066). */
        }
    } else if (!is_ip) {
        hok = SSL_set_tlsext_host_name(ssl, host) == 1;
    }
    if (!hok || SSL_set_fd(ssl, fd) != 1) {
        SSL_free(ssl);
        SSL_CTX_free(ctx);
        close(fd);
        *out_err_code = TLSE_TLS_INIT;
        set_openssl_err(err_buf, err_cap, err_len, "TLS session setup failed");
        return NULL;
    }
    redspine_tls_conn tmp;
    tmp.fd = fd;
    tmp.ctx = ctx;
    tmp.ssl = ssl;
    tmp.timed_out = 0;
    tmp.timeout_ms = timeout_ms;
    int hrc = tls_handshake(&tmp, timeout_ms, err_buf, err_cap, err_len);
    if (hrc != TLSE_OK) {
        SSL_free(ssl);
        SSL_CTX_free(ctx);
        close(fd);
        *out_err_code = hrc;
        return NULL;
    }
    redspine_tls_conn *conn = (redspine_tls_conn *)malloc(sizeof(*conn));
    if (!conn) {
        SSL_shutdown(ssl);
        SSL_free(ssl);
        SSL_CTX_free(ctx);
        close(fd);
        *out_err_code = TLSE_TLS_INIT;
        set_err(err_buf, err_cap, err_len, "out of memory");
        return NULL;
    }
    conn->fd = fd;
    conn->ctx = ctx;
    conn->ssl = ssl;
    conn->timed_out = 0;
    conn->timeout_ms = timeout_ms;
    memset(conn->pool_host, 0, sizeof(conn->pool_host));
    memset(conn->pool_ca, 0, sizeof(conn->pool_ca));
    memcpy(conn->pool_host, host, host_len);
    if (ca_file[0] != '\0') {
        size_t cal = strlen(ca_file);
        if (cal >= sizeof(conn->pool_ca)) cal = sizeof(conn->pool_ca) - 1u;
        memcpy(conn->pool_ca, ca_file, cal);
    }
    conn->pool_port = port;
    conn->pool_public = require_public;
    return (void *)conn;
}

void *redspine_tls_connect(
    const uint8_t *host_ptr,
    size_t host_len,
    uint32_t port,
    uint32_t timeout_ms,
    const uint8_t *ca_file_ptr,
    size_t ca_file_len,
    int32_t *out_err_code,
    uint8_t *err_buf,
    size_t err_cap,
    size_t *err_len
) {
    return redspine_tls_connect_impl(
        host_ptr, host_len, port, timeout_ms, ca_file_ptr, ca_file_len, 1, 0, out_err_code, err_buf, err_cap, err_len
    );
}

void *redspine_tls_connect_public(
    const uint8_t *host_ptr,
    size_t host_len,
    uint32_t port,
    uint32_t timeout_ms,
    const uint8_t *ca_file_ptr,
    size_t ca_file_len,
    int32_t *out_err_code,
    uint8_t *err_buf,
    size_t err_cap,
    size_t *err_len
) {
    return redspine_tls_connect_impl(
        host_ptr, host_len, port, timeout_ms, ca_file_ptr, ca_file_len, 1, 1, out_err_code, err_buf, err_cap, err_len
    );
}

void *redspine_tls_connect_unverified(
    const uint8_t *host_ptr,
    size_t host_len,
    uint32_t port,
    uint32_t timeout_ms,
    int32_t *out_err_code,
    uint8_t *err_buf,
    size_t err_cap,
    size_t *err_len
) {
    return redspine_tls_connect_impl(
        host_ptr, host_len, port, timeout_ms, NULL, 0u, 0, 0, out_err_code, err_buf, err_cap, err_len
    );
}

/* Writes all bytes (blocking with poll); returns bytes written >0 or negative error. */
int64_t redspine_tls_write(void *handle, const uint8_t *data, size_t len) {
    redspine_tls_conn *c = (redspine_tls_conn *)handle;
    if (!c || !c->ssl || (!data && len > 0)) return TLSE_INVALID_ARG;
    if (len == 0) return 0;
    size_t off = 0;
    while (off < len) {
        size_t n = len - off;
        if (n > 65536u) n = 65536u;
        ERR_clear_error();
        int rc = SSL_write(c->ssl, data + off, (int)n);
        if (rc > 0) { off += (size_t)rc; continue; }
        int e = SSL_get_error(c->ssl, rc);
        if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) {
            if (wait_fd(c->fd, e == SSL_ERROR_WANT_WRITE, c->timeout_ms) != 0) return TLSE_TIMEOUT;
            continue;
        }
        return TLSE_IO;
    }
    return (int64_t)off;
}

/* Reads up to cap bytes; returns >0 bytes, 0 clean TLS close, or negative error. */
int64_t redspine_tls_read(void *handle, uint8_t *buf, size_t cap) {
    redspine_tls_conn *c = (redspine_tls_conn *)handle;
    if (!c || !c->ssl || !buf || cap == 0) return TLSE_INVALID_ARG;
    size_t n = cap > 65536u ? 65536u : cap;
    for (;;) {
        ERR_clear_error();
        int rc = SSL_read(c->ssl, buf, (int)n);
        if (rc > 0) return (int64_t)rc;
        int e = SSL_get_error(c->ssl, rc);
        if (e == SSL_ERROR_ZERO_RETURN) return 0;
        if (e == SSL_ERROR_SYSCALL && rc == 0) return 0;
        if (e == SSL_ERROR_WANT_READ || e == SSL_ERROR_WANT_WRITE) {
            if (wait_fd(c->fd, e == SSL_ERROR_WANT_WRITE, c->timeout_ms) != 0) return TLSE_TIMEOUT;
            continue;
        }
        return TLSE_IO;
    }
}

void redspine_tls_close(void *handle) {
    redspine_tls_conn *c = (redspine_tls_conn *)handle;
    if (!c) return;
    if (c->ssl) {
        SSL_shutdown(c->ssl);
        SSL_free(c->ssl);
    }
    if (c->ctx) SSL_CTX_free(c->ctx);
    if (c->fd >= 0) close(c->fd);
    free(c);
}

static int tls_conn_idle_alive(const redspine_tls_conn *c) {
    if (c == NULL || c->ssl == NULL || c->fd < 0) return 0;
    if (SSL_pending(c->ssl) > 0) return 0;
    char ch;
    ssize_t r = recv(c->fd, &ch, 1u, MSG_PEEK | MSG_DONTWAIT);
    if (r == 0) return 0;
    if (r > 0) return 0;
    return (errno == EAGAIN || errno == EWOULDBLOCK) ? 1 : 0;
}

/* Connects through a small process-local TLS connection pool keyed by host/port/CA/mode.
 * Idle connections are checked before reuse and retired after TLSPOOL_IDLE_MS. */
void *redspine_tls_connect_pooled(
    const uint8_t *host_ptr,
    size_t host_len,
    uint32_t port,
    uint32_t timeout_ms,
    const uint8_t *ca_file_ptr,
    size_t ca_file_len,
    int require_public,
    int32_t *out_err_code,
    uint8_t *err_buf,
    size_t err_cap,
    size_t *err_len
) {
    if (out_err_code) *out_err_code = 0;
    if (err_len) *err_len = 0;
    if (!host_ptr || host_len == 0 || host_len > 253 || !port_valid(port) || timeout_ms == 0 || !out_err_code) {
        if (out_err_code) *out_err_code = TLSE_INVALID_ARG;
        set_err(err_buf, err_cap, err_len, "invalid TLS pooled connect arguments");
        return NULL;
    }
    char host[256];
    memcpy(host, host_ptr, host_len);
    host[host_len] = '\0';
    if (memchr(host, '\0', host_len) != NULL) {
        *out_err_code = TLSE_INVALID_ARG;
        set_err(err_buf, err_cap, err_len, "host contains NUL");
        return NULL;
    }
    for (size_t i = 0; i < host_len; i++) {
        unsigned char ch = (unsigned char)host[i];
        if (ch <= 0x20 || ch == '/' || ch == '\\' || ch == ':' || ch == '@' || ch == '?' || ch == '#') {
            *out_err_code = TLSE_INVALID_ARG;
            set_err(err_buf, err_cap, err_len, "invalid host character");
            return NULL;
        }
    }
    char ca_file[1024];
    ca_file[0] = '\0';
    if (ca_file_ptr && ca_file_len > 0) {
        if (ca_file_len >= sizeof(ca_file)) {
            *out_err_code = TLSE_INVALID_ARG;
            set_err(err_buf, err_cap, err_len, "CA file path too long");
            return NULL;
        }
        memcpy(ca_file, ca_file_ptr, ca_file_len);
        ca_file[ca_file_len] = '\0';
        if (memchr(ca_file, '\0', ca_file_len) != NULL) {
            *out_err_code = TLSE_INVALID_ARG;
            set_err(err_buf, err_cap, err_len, "CA file path contains NUL");
            return NULL;
        }
    }
    uint64_t now = now_ms();
    redspine_tls_conn *reuse = NULL;
    redspine_tls_conn *stale[TLSPOOL_MAX];
    size_t nstale = 0u;
    pthread_mutex_lock(&g_tls_pool_mu);
    size_t i = 0u;
    while (i < g_tls_pool_count) {
        TlsPoolSlot *slot = &g_tls_pool[i];
        redspine_tls_conn *c = slot->conn;
        int expired = c == NULL || (now >= slot->idle_since_ms && (now - slot->idle_since_ms) > TLSPOOL_IDLE_MS);
        if (!expired && !tls_conn_idle_alive(c)) expired = 1;
        if (expired) {
            if (c != NULL && nstale < TLSPOOL_MAX) stale[nstale++] = c;
            g_tls_pool_count--;
            if (i != g_tls_pool_count) g_tls_pool[i] = g_tls_pool[g_tls_pool_count];
            g_tls_pool[g_tls_pool_count].conn = NULL;
            continue;
        }
        if (reuse == NULL && c->pool_port == port && c->pool_public == require_public &&
            strcmp(c->pool_host, host) == 0 && strcmp(c->pool_ca, ca_file) == 0) {
            reuse = c;
            g_tls_pool_count--;
            if (i != g_tls_pool_count) g_tls_pool[i] = g_tls_pool[g_tls_pool_count];
            g_tls_pool[g_tls_pool_count].conn = NULL;
            continue;
        }
        i++;
    }
    pthread_mutex_unlock(&g_tls_pool_mu);
    for (size_t s = 0u; s < nstale; s++) redspine_tls_close(stale[s]);
    if (reuse != NULL) {
        reuse->timeout_ms = timeout_ms;
        reuse->timed_out = 0;
        return (void *)reuse;
    }
    return redspine_tls_connect_impl(
        host_ptr, host_len, port, timeout_ms, ca_file_ptr, ca_file_len, 1, require_public,
        out_err_code, err_buf, err_cap, err_len
    );
}

/* Returns a pooled connection to the idle pool when reusable, otherwise closes it. */
void redspine_tls_close_pooled(void *handle, int reusable) {
    redspine_tls_conn *c = (redspine_tls_conn *)handle;
    if (c == NULL) return;
    if (reusable && c->pool_host[0] != '\0' && tls_conn_idle_alive(c)) {
        int stored = 0;
        pthread_mutex_lock(&g_tls_pool_mu);
        if (g_tls_pool_count < TLSPOOL_MAX) {
            g_tls_pool[g_tls_pool_count].conn = c;
            g_tls_pool[g_tls_pool_count].idle_since_ms = now_ms();
            g_tls_pool_count++;
            stored = 1;
        }
        pthread_mutex_unlock(&g_tls_pool_mu);
        if (stored) return;
    }
    redspine_tls_close(handle);
}


/* Copies a summary like "TLSv1.3 TLS_AES_256_GCM_SHA384 verify=0" into out_buf; returns length. */
int64_t redspine_tls_peer_summary(void *handle, uint8_t *out_buf, size_t cap) {
    redspine_tls_conn *c = (redspine_tls_conn *)handle;
    if (!c || !c->ssl || !out_buf || cap == 0) return TLSE_INVALID_ARG;
    const char *ver = SSL_get_version(c->ssl);
    const char *cipher = SSL_get_cipher_name(c->ssl);
    long vr = SSL_get_verify_result(c->ssl);
    char tmp[200];
    int n = snprintf(tmp, sizeof(tmp), "%s %s verify=%ld", ver ? ver : "TLS", cipher ? cipher : "?", vr);
    if (n < 0) return TLSE_IO;
    size_t un = (size_t)n;
    if (un >= cap) un = cap - 1;
    memcpy(out_buf, tmp, un);
    out_buf[un] = '\0';
    return (int64_t)un;
}
