# Security policy and threat model

Redspine is a personal self-hosted library prototype. It is not production software, but security-relevant behavior is still tracked and tested.

## Boundary

- **Inbound transport:** terminate TLS at a reverse proxy (Caddy/nginx) in front of the loopback-bound server. Do not expose the plain HTTP port directly; Docker Compose binds the host port to 127.0.0.1 by default.
- **Authentication:** single owner account. Web uses an HttpOnly, SameSite=Strict session cookie plus per-session CSRF token on unsafe requests. Paired Android devices use separate Bearer tokens stored hashed server-side. Login and pairing attempts are rate-limited in memory.
- **Passwords and secrets:** Argon2id via libsodium FFI. Provider API keys and IRC options are stored in the SQLite app_setting table and are copied into backups; protect database and backup files with restrictive permissions and rotate keys if a backup leaks.
- **Outbound network:** metadata and source HTTPS use verified OpenSSL TLS (`packages/egress` policy + `packages/egress_tls` FFI) with system trust or an explicit CA bundle and a process-local pooled keep-alive cache (64 idle connections max, 20 s TTL, liveness check, no session tickets). Source-plugin fetches—including confined PsychoScript JS `fetchBatch` and cookie-bearing requests—use verified, DNS-pinned TLS and reject hosts whose resolved addresses are non-public (loopback, RFC1918, CGNAT, link-local, multicast/reserved, IPv6 ULA/link-local); redirects are re-validated and source POSTs enforce cookie CSRF. IRC certificate verification is off by default for compatibility with self-signed/legacy IRC servers; enable the TLS verification toggle (or REDSPINE_IRC_VERIFY_TLS=1) with a CA bundle when the server supports verified TLS 1.2+.
- **Uploads and archives:** upload size, chunk offsets, ZIP/EPUB/PDF/CBZ parsing, image dimensions and HTML/CSS parsing are bounded. Content-addressed files are never named from user paths.
- **Background workers (Linux Landlock confinement):** durable jobs and explicit job runs execute in detached worker subprocesses coordinated by a file lock and atomic SQLite claims. Before opening the database or running a job, each worker applies a Linux Landlock ruleset and fails closed if Landlock or a post-confinement self-check fails, unless the operator explicitly opts out with `REDSPINE_WORKER_ALLOW_UNSANDBOXED=1` (or `true`/`yes`) on hosts whose kernel lacks the Landlock LSM (for example Proxmox kernels booted without the `landlock` LSM); opting out logs a warning and runs workers without filesystem confinement. Allowed read/write paths are the database directory, blob directory (including caches and the per-job `blobs/quarantine/<job-id>/` mode-0700 directory), `/dev/null`, and optional `REDSPINE_WORKER_RW_PATHS`; read-only paths are `/etc`, `/usr/lib`, `/lib`, `/usr/lib64`, `/usr/share/ca-certificates`, `/dev/urandom`, `/dev/random`, `REDSPINE_IRC_CA_FILE`/`SSL_CERT_FILE`, and optional `REDSPINE_WORKER_RO_PATHS`. Untrusted acquisition downloads/extraction stay in the job quarantine directory, which is removed after the job; stale terminal requests/quarantine directories are cleaned after the retention TTL (`REDSPINE_ACQUISITION_RETENTION_S`, default 7 days). Network access remains available to workers for acquisition/metadata jobs; run the server as a dedicated least-privilege user.
- **Browser UI:** same-origin CSP (scripts limited to self + wasm, images self/data/https for metadata covers), no remote scripts or inline script injection, CSRF token in memory only, device tokens never in browser storage.

## Reporting

This is a personal project with no guarantee of maintenance. Open a private security advisory or contact the repository owner rather than publishing a working exploit before a fix is available.

## Operational notes

- Back up with the native `redspine-backup` CLI (legacy `scripts/backup.py` is format-compatible); restore rotates the sync log epoch so stale clients resnapshot.
- Run blood check, the package tests, and scripts/verify-m2.sh after changes.
- Do not commit .env, API keys, private signing keys, or personal library data.
