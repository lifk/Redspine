# Operations guide

## Run

- **Local bundle:** extract the Linux server bundle, run ./scripts/run-server.sh, and put Caddy/nginx in front for HTTPS. Data lives in data/redspine.db and data/blobs/.
- **Docker Compose:** cp .env.example .env, then bash scripts/docker-up.sh. The port is published on 127.0.0.1 by default; change the Compose port binding only if you intentionally expose it behind a firewall/reverse proxy. Set REDSPINE_SECURE_COOKIE=1 when serving over HTTPS.
- **Health:** GET /healthz and GET /api/v1/healthz return service/version. Jobs and versions are visible in Options and Activity (More or sidebar → Activity).

## Backup and restore

The native Blood CLI is `redspine-backup` (inside a release bundle use `./scripts/redspine-backup`; in Docker use `docker compose exec redspine redspine-backup ...`). The legacy `scripts/backup.py` Python tool remains format-compatible.

~~~
./scripts/redspine-backup backup --data-dir ./data --out ./backups/latest
./scripts/redspine-backup verify --backup ./backups/latest
# stop the server first
./scripts/redspine-backup restore --backup ./backups/latest --data-dir ./data-restored
~~~

Backups contain the SQLite database (including app_setting provider/IRC secrets) and content-addressed blobs (excluding volatile runtime directories `quarantine/`, `uploads/`, `source-images/`, and `cbz-cache/`). Store them with restrictive permissions; backups are not encrypted by Redspine. Restore creates a fresh data directory (preserving existing blobs on rollback if replacement fails), rotates the sync log epoch, clears stale WAL/SHM files, and refuses a non-empty target without --force. While the server runs the blob store is append-only (rejected imports no longer delete blobs immediately), so online backups stay consistent; reclaim unreferenced blobs with the server stopped via `./scripts/redspine-backup gc --data-dir ./data --dry-run` and then without `--dry-run` (staged import covers are preserved while pending).

## Upgrade and migrations

- Migrations are embedded in packages/store/src/product_migrations.blood (delegated by packages/server/src/db.blood), applied transactionally at startup, and are currently at migration 24.
- Take and verify a backup before upgrading.
- .blood-version and workspace.blood pin the compiler; do not float the toolchain. Follow the Blood upgrade notes and rerun blood check, all package tests, the Web wasm build, the Android core tests/CDylib build, and the offline verification gate.
- No automatic server self-update exists.

## Troubleshooting

- **Source plugin fails:** check Options -> Sources & Plugins, confirm the plugin is enabled and its allowed_hosts include the exact HTTPS host; internal/private resolved addresses are rejected by design. Source-image fetches run off the HTTP reactor on an 8-worker lane with pooled upstream TLS keep-alive and retry transient 429/502/503/504/network failures; cached images live under blobs/source-images (1000-file LRU/mtime eviction).
- **Sync client asks for resnapshot (410/409):** compaction removed old ops or the server was restored (epoch rotation); the client resnapshots while preserving its outbox.
- **Watched inbox:** set `REDSPINE_INBOX_DIR=/srv/redspine/inbox` (optional `REDSPINE_INBOX_SETTLE_MS`, default 1000 ms) and drop EPUB/PDF/CBZ files into it; handled files move to `inbox/.processed/` and unsupported/invalid drops to `inbox/.rejected/`. Files still go through staging review unless `REDSPINE_INGEST_AUTO_APPROVE=1` is set. **Export:** `GET /api/v1/export?format=json|csv` (session/device auth) downloads catalog + reading-progress data.
- **Stuck jobs:** the server dispatches background jobs to a detached worker subprocess (`redspine_server --job-worker`) and runs explicit `POST /api/v1/jobs/run` jobs in one-shot `--job-run-id` subprocesses, coordinated by `<db>.worker.lock` and atomic SQLite job claims; each job gets a private `blobs/quarantine/<job-id>/` directory (mode 0700) for untrusted downloads/extraction, removed when the job exits. Worker subprocesses are confined with Linux Landlock (fail-closed if unavailable) to the DB/blob directories plus read-only system CA/DNS files; hosts whose kernel lacks the Landlock LSM can explicitly opt out with `REDSPINE_WORKER_ALLOW_UNSANDBOXED=1` (default off, logs a warning). See `SECURITY.md` for the path list and `REDSPINE_WORKER_RO_PATHS`/`REDSPINE_WORKER_RW_PATHS` overrides. Expired leases are retried and a crashed worker is replaced automatically. Terminal acquisition requests older than `REDSPINE_ACQUISITION_RETENTION_S` (default 604800s / 7 days), stale `awaiting_selection` results, and leftover quarantine directories past the TTL are cleaned by the server ticker. Restarting the server recovers interrupted work.
