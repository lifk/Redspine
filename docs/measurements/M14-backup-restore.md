# M14 — Backup and restore for the server data directory

**Date:** 2026-12-23  
**Scope:** dependency-free online-consistent backup, checksum verification, tamper detection and restore for `redspine.db` + `blobs/`, with a live test wired into the offline verification gate.  
**Status:** verified with a real server process: 22 backup/restore checks pass, and the offline gate passes **18/18**.

## Commands and results

```sh
python3 scripts/backup_test.py --binary <server> --port 18095
# BACKUP_TEST_OK checks=22
REDSPINE_SKIP_PUBLIC=1 TLS_LOCAL_ONLY=1 REDSPINE_SKIP_ANDROID=1 bash scripts/verify-m2.sh
# M2_CHECKS PASS=18 FAIL=0
```

## Verified behavior

- **Backup (`scripts/backup.py backup --data-dir DIR --out DIR`):** uses Python's `sqlite3.Connection.backup` so the snapshot is consistent while the server is running (WAL included); runs `PRAGMA integrity_check` and checks expected Redspine tables; copies every file under `blobs/` preserving relative paths; writes `manifest.json` with format `redspine-backup-v1`, timestamp, DB size/SHA-256, blob count and per-blob size/SHA-256. Refuses non-empty output directories without `--force`; writes into a temp directory and atomically replaces the target.
- **Verify (`scripts/backup.py verify --backup DIR`):** validates manifest format/paths (rejects absolute/`..` paths), DB size/SHA-256 and SQLite integrity/expected tables, every listed blob's size/SHA-256, blob count and rejects unlisted files in `blobs/`.
- **Restore (`scripts/backup.py restore --backup DIR --data-dir DIR [--force]`):** verifies the backup first, refuses to overwrite an existing DB/blobs directory unless `--force`, stages the DB and blob tree in temp paths inside the data directory then atomically replaces them, removes stale `-wal`/`-shm` files and re-runs SQLite integrity check.
- **Live test (`scripts/backup_test.py`):** starts a real server (fixture metadata), sets up and logs in, uploads/approves `mini.epub` (3076-byte asset) and creates a catalog work with a provider-fetched 886-byte cover; backs up online while the server is still running; asserts manifest has DB + ≥2 blobs and `verify` succeeds; copies the backup, corrupts one blob and asserts verify fails on checksum; rejects a missing backup; stops the server; restores into a fresh data directory and checks a second restore refuses without `--force`; starts a server on the restored data, logs in, verifies both works exist, re-downloads the exact asset and cover bytes and checks the work detail edition/copy/asset. Prints `BACKUP_TEST_OK checks=22`.
- **Verification gate:** `scripts/verify-m2.sh` runs `backup_restore` as a step after `server_live_ingest` (pass pattern includes `BACKUP_TEST_OK`).

## Evidence

- Scripts: `scripts/backup.py`, `scripts/backup_test.py`, `scripts/verify-m2.sh`.
- Docs: `README.md` ("Backup and restore" section), `docs/measurements/README.md`.

## Limits

- Restore requires the server to be stopped (the script prints this warning) and does not coordinate with a running process; `--force` replaces the whole blobs directory (no merge).
- No incremental/deduplicated backups, encryption, remote storage or scheduled rotation; blob files are copied in full.
- Manifest checksums cover the DB and blobs, not directory permissions/ownership; restore writes files into the current user's data directory.