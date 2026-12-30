/* Redspine Linux Landlock filesystem confinement for detached job workers.
 *
 * The parent server process stays unconfined to serve HTTP/admin files. Detached job worker
 * subprocesses call redspine_landlock_confine() before opening the database or running jobs so
 * they can only read/write the allowed DB/blob paths (plus read-only system trust/DNS files).
 * Fails closed when Landlock is unavailable.
 */
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#include <errno.h>
#include <fcntl.h>
#include <linux/landlock.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <sodium.h>

#ifndef SYS_landlock_create_ruleset
#define SYS_landlock_create_ruleset 444
#endif
#ifndef SYS_landlock_add_rule
#define SYS_landlock_add_rule 445
#endif
#ifndef SYS_landlock_restrict_self
#define SYS_landlock_restrict_self 446
#endif

static void set_err(uint8_t *err_buf, size_t err_cap, const char *msg) {
    if (err_buf == NULL || err_cap == 0u) return;
    size_t n = strlen(msg);
    if (n >= err_cap) n = err_cap - 1u;
    memcpy(err_buf, msg, n);
    err_buf[n] = '\0';
}

static uint64_t handled_rights(int abi, int rw) {
    uint64_t base = LANDLOCK_ACCESS_FS_EXECUTE
        | LANDLOCK_ACCESS_FS_WRITE_FILE
        | LANDLOCK_ACCESS_FS_READ_FILE
        | LANDLOCK_ACCESS_FS_READ_DIR
        | LANDLOCK_ACCESS_FS_REMOVE_DIR
        | LANDLOCK_ACCESS_FS_REMOVE_FILE
        | LANDLOCK_ACCESS_FS_MAKE_CHAR
        | LANDLOCK_ACCESS_FS_MAKE_DIR
        | LANDLOCK_ACCESS_FS_MAKE_REG
        | LANDLOCK_ACCESS_FS_MAKE_SOCK
        | LANDLOCK_ACCESS_FS_MAKE_FIFO
        | LANDLOCK_ACCESS_FS_MAKE_BLOCK
        | LANDLOCK_ACCESS_FS_MAKE_SYM;
    if (!rw) {
        base = LANDLOCK_ACCESS_FS_EXECUTE | LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_READ_DIR;
    } else if (abi >= 2) {
        base |= LANDLOCK_ACCESS_FS_REFER;
    }
    if (abi >= 3) base |= LANDLOCK_ACCESS_FS_TRUNCATE;
#ifdef LANDLOCK_ACCESS_FS_IOCTL_DEV
    if (abi >= 5) base |= LANDLOCK_ACCESS_FS_IOCTL_DEV;
#endif
    return base;
}

static int add_path_rule(int ruleset_fd, const char *path, int rw, int abi, int required, uint8_t *err_buf, size_t err_cap) {
    int fd = open(path, O_PATH | O_CLOEXEC);
    if (fd < 0) {
        if (!required && errno == ENOENT) return 0;
        char msg[256];
        snprintf(msg, sizeof(msg), "landlock open %s failed: %s", path, strerror(errno));
        set_err(err_buf, err_cap, msg);
        return -1;
    }
    struct stat st;
    if (fstat(fd, &st) != 0) {
        int e = errno;
        close(fd);
        char msg[256];
        snprintf(msg, sizeof(msg), "landlock stat %s failed: %s", path, strerror(e));
        set_err(err_buf, err_cap, msg);
        return -1;
    }
    uint64_t access = handled_rights(abi, rw);
    if (rw) access &= ~(uint64_t)LANDLOCK_ACCESS_FS_EXECUTE;
    if (!S_ISDIR(st.st_mode)) {
        uint64_t file_mask = LANDLOCK_ACCESS_FS_READ_FILE | LANDLOCK_ACCESS_FS_WRITE_FILE | LANDLOCK_ACCESS_FS_EXECUTE;
        if (abi >= 3) file_mask |= LANDLOCK_ACCESS_FS_TRUNCATE;
#ifdef LANDLOCK_ACCESS_FS_IOCTL_DEV
        if (abi >= 5) file_mask |= LANDLOCK_ACCESS_FS_IOCTL_DEV;
#endif
        access &= file_mask;
    }
    struct landlock_path_beneath_attr attr;
    memset(&attr, 0, sizeof(attr));
    attr.allowed_access = access;
    attr.parent_fd = fd;
    int rc = (int)syscall(SYS_landlock_add_rule, ruleset_fd, LANDLOCK_RULE_PATH_BENEATH, &attr, 0);
    int e = errno;
    close(fd);
    if (rc != 0) {
        char msg[256];
        snprintf(msg, sizeof(msg), "landlock add_rule %s failed: %s", path, strerror(e));
        set_err(err_buf, err_cap, msg);
        return -1;
    }
    return 0;
}

static int add_path_list(int ruleset_fd, const uint8_t *list, size_t len, int rw, int abi, uint8_t *err_buf, size_t err_cap) {
    if (list == NULL || len == 0u) return 0;
    size_t start = 0u;
    for (size_t i = 0u; i <= len; i++) {
        if (i == len || list[i] == '\n') {
            size_t n = i - start;
            if (n >= 1024u) {
                set_err(err_buf, err_cap, "landlock path exceeds 1023 bytes");
                return -1;
            }
            if (n > 0u) {
                char path[1024];
                memcpy(path, list + start, n);
                path[n] = '\0';
                if (add_path_rule(ruleset_fd, path, rw, abi, rw, err_buf, err_cap) != 0) return -1;
            }
            start = i + 1u;
        }
    }
    return 0;
}

int32_t redspine_landlock_confine(
    const uint8_t *rw_paths,
    size_t rw_len,
    const uint8_t *ro_paths,
    size_t ro_len,
    uint8_t *err_buf,
    size_t err_cap
) {
    if (err_buf != NULL && err_cap > 0u) err_buf[0] = '\0';
    int abi = (int)syscall(SYS_landlock_create_ruleset, NULL, 0u, LANDLOCK_CREATE_RULESET_VERSION);
    if (abi < 1) {
        char msg[160];
        snprintf(msg, sizeof(msg), "landlock unavailable: %s", strerror(errno));
        set_err(err_buf, err_cap, msg);
        return -1;
    }
    uint64_t handled = handled_rights(abi, 1);
    struct landlock_ruleset_attr attr;
    memset(&attr, 0, sizeof(attr));
    attr.handled_access_fs = handled;
    int ruleset_fd = (int)syscall(SYS_landlock_create_ruleset, &attr, sizeof(attr), 0u);
    if (ruleset_fd < 0) {
        char msg[160];
        snprintf(msg, sizeof(msg), "landlock create_ruleset failed: %s", strerror(errno));
        set_err(err_buf, err_cap, msg);
        return -1;
    }
    if (add_path_list(ruleset_fd, rw_paths, rw_len, 1, abi, err_buf, err_cap) != 0
        || add_path_list(ruleset_fd, ro_paths, ro_len, 0, abi, err_buf, err_cap) != 0) {
        close(ruleset_fd);
        return -1;
    }
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) {
        char msg[160];
        snprintf(msg, sizeof(msg), "landlock prctl failed: %s", strerror(errno));
        set_err(err_buf, err_cap, msg);
        close(ruleset_fd);
        return -1;
    }
    if (syscall(SYS_landlock_restrict_self, ruleset_fd, 0u) != 0) {
        char msg[160];
        snprintf(msg, sizeof(msg), "landlock restrict_self failed: %s", strerror(errno));
        set_err(err_buf, err_cap, msg);
        close(ruleset_fd);
        return -1;
    }
    close(ruleset_fd);
    return 0;
}

/* libsodium secretbox helpers for encrypting tracker OAuth tokens at rest. */
void redspine_tracker_random(uint8_t *out, size_t len) {
    if (out == NULL || len == 0u) return;
    randombytes_buf(out, len);
}

int redspine_tracker_seal(
    uint8_t *out, size_t out_len,
    const uint8_t *msg, size_t msg_len,
    const uint8_t *nonce, size_t nonce_len,
    const uint8_t *key, size_t key_len
) {
    if (out == NULL || nonce == NULL || key == NULL) return -1;
    if (nonce_len != crypto_secretbox_NONCEBYTES || key_len != crypto_secretbox_KEYBYTES) return -1;
    if (out_len < msg_len + crypto_secretbox_MACBYTES) return -1;
    if (msg_len > 0u && msg == NULL) return -1;
    if (sodium_init() < 0) return -1;
    return crypto_secretbox_easy(out, msg, (unsigned long long)msg_len, nonce, key) == 0 ? 0 : -1;
}

int redspine_tracker_open(
    uint8_t *out, size_t out_len,
    const uint8_t *cipher, size_t cipher_len,
    const uint8_t *nonce, size_t nonce_len,
    const uint8_t *key, size_t key_len
) {
    if (out == NULL || cipher == NULL || nonce == NULL || key == NULL) return -2;
    if (nonce_len != crypto_secretbox_NONCEBYTES || key_len != crypto_secretbox_KEYBYTES) return -2;
    if (cipher_len < crypto_secretbox_MACBYTES || out_len < cipher_len - crypto_secretbox_MACBYTES) return -2;
    if (sodium_init() < 0) return -2;
    return crypto_secretbox_open_easy(out, cipher, (unsigned long long)cipher_len, nonce, key) == 0 ? 0 : -1;
}
