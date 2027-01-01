#!/usr/bin/env python3
"""Online-consistent backup, verification and restore for a Redspine server data directory.

Layout expected inside --data-dir (the same layout used by scripts/preview.sh):
  redspine.db    SQLite database (REDSPINE_DB)
  blobs/         content-addressed upload/cover blobs (REDSPINE_BLOB_DIR)

Usage:
  python3 scripts/backup.py backup  --data-dir .preview/data --out .preview/backups/2026-12-23
  python3 scripts/backup.py verify  --backup .preview/backups/2026-12-23
  python3 scripts/backup.py restore --backup .preview/backups/2026-12-23 --data-dir .preview/data
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import uuid
from pathlib import Path

FORMAT = "redspine-backup-v1"


class BackupError(Exception):
    pass


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_join(root, rel):
    rel_path = Path(rel)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        raise BackupError(f"unsafe path in manifest: {rel!r}")
    root_r = Path(root).resolve()
    target = (root_r / rel_path).resolve()
    if root_r != target and root_r not in target.parents:
        raise BackupError(f"unsafe path in manifest: {rel!r}")
    return target


def sqlite_check(db_path):
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            row = con.execute("PRAGMA integrity_check").fetchone()
            if not row or str(row[0]).lower() != "ok":
                raise BackupError(f"database integrity check failed: {row!r}")
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "works" not in tables or "user_credentials" not in tables:
                raise BackupError("database is missing expected Redspine tables")
        finally:
            con.close()
    except sqlite3.Error as e:
        raise BackupError(f"cannot open SQLite database {db_path}: {e}")


def check_db_blob_refs(db_path, listed_paths):
    """Every live/retained asset blob must be present in the backup manifest."""
    base_names = {Path(rel).name for rel in listed_paths}
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "assets" not in tables:
                return
            for (sha,) in con.execute("SELECT sha256 FROM assets WHERE sha256 IS NOT NULL AND sha256 != ''"):
                if sha not in base_names:
                    raise BackupError(f"database references missing asset blob: {sha}")
        finally:
            con.close()
    except sqlite3.Error as e:
        raise BackupError(f"cannot verify asset blob references in {db_path}: {e}")


def rotate_log_epoch(db_path):
    """Restore must rotate the sync log epoch so clients never advance across restored logs."""
    try:
        con = sqlite3.connect(str(db_path))
        try:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "server_meta" in tables:
                con.execute(
                    "INSERT INTO server_meta(key, value) VALUES('log_epoch', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(uuid.uuid4()),),
                )
                con.commit()
        finally:
            con.close()
    except sqlite3.Error as e:
        raise BackupError(f"cannot rotate sync log epoch on restore: {e}")


VOLATILE_BLOB_DIRS = frozenset({"quarantine", "uploads", "source-images", "cbz-cache"})


def list_blobs(blobs_dir):
    if not blobs_dir.exists():
        return []
    if not blobs_dir.is_dir():
        raise BackupError(f"blobs path is not a directory: {blobs_dir}")
    items = []
    for p in sorted(blobs_dir.rglob("*")):
        rel_parts = p.relative_to(blobs_dir).parts
        if rel_parts and rel_parts[0] in VOLATILE_BLOB_DIRS:
            continue
        if p.name.endswith(".lock"):
            continue
        if p.is_symlink():
            raise BackupError(f"symlink not supported in blobs: {p}")
        if p.is_file():
            items.append((p.relative_to(blobs_dir).as_posix(), p))
    return items


def cmd_backup(args):
    data_dir = Path(args.data_dir)
    db = data_dir / args.db_name
    blobs = data_dir / args.blobs_name
    out = Path(args.out)
    if not db.is_file():
        raise BackupError(f"database not found: {db}")
    if out.exists():
        if any(out.iterdir()):
            if not args.force:
                raise BackupError(f"backup output already exists and is not empty: {out} (use --force)")
        else:
            out.rmdir()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".backup-", dir=str(out.parent)))
    try:
        tmp_db = tmp / "redspine.db"
        # SQLite online backup API gives a consistent snapshot even while the server is writing.
        src = sqlite3.connect(str(db))
        try:
            dst = sqlite3.connect(str(tmp_db))
            try:
                src.backup(dst)
                dst.commit()
            finally:
                dst.close()
        finally:
            src.close()
        sqlite_check(tmp_db)
        files = []
        tmp_blobs = tmp / "blobs"
        tmp_blobs.mkdir()
        for rel, p in list_blobs(blobs):
            dest = safe_join(tmp_blobs, rel)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dest)
            files.append({"path": rel, "sha256": sha256_file(dest), "bytes": dest.stat().st_size})
        manifest = {
            "format": FORMAT,
            "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "db": {"file": "redspine.db", "sha256": sha256_file(tmp_db), "bytes": tmp_db.stat().st_size},
            "blobs": {"dir": "blobs", "count": len(files), "files": files},
        }
        (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
        if out.exists():
            shutil.rmtree(out)
        os.replace(tmp, out)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    print(f"backup_ok out={out} db_bytes={manifest['db']['bytes']} blobs={manifest['blobs']['count']} created_at={manifest['created_at']}")


def load_and_verify(backup):
    backup = Path(backup)
    mpath = backup / "manifest.json"
    if not mpath.is_file():
        raise BackupError(f"manifest not found: {mpath}")
    try:
        manifest = json.loads(mpath.read_text())
    except Exception as e:
        raise BackupError(f"invalid manifest JSON: {e}")
    if manifest.get("format") != FORMAT:
        raise BackupError(f"unsupported backup format: {manifest.get('format')!r}")
    db_info = manifest.get("db") or {}
    db_rel = db_info.get("file", "redspine.db")
    if db_rel != "redspine.db":
        raise BackupError(f"unexpected database path in manifest: {db_rel!r}")
    db_path = safe_join(backup, db_rel)
    if not db_path.is_file():
        raise BackupError(f"backup database missing: {db_path}")
    if db_path.stat().st_size != db_info.get("bytes") or sha256_file(db_path) != db_info.get("sha256"):
        raise BackupError("backup database checksum/size mismatch")
    sqlite_check(db_path)
    blob_info = manifest.get("blobs") or {}
    if blob_info.get("dir") != "blobs":
        raise BackupError(f"unexpected blobs directory in manifest: {blob_info.get('dir')!r}")
    blobs_root = safe_join(backup, "blobs")
    listed = {}
    for item in blob_info.get("files", []):
        rel = item.get("path")
        if not isinstance(rel, str) or not rel:
            raise BackupError("invalid blob entry in manifest")
        if rel in listed:
            raise BackupError(f"duplicate blob entry in manifest: {rel}")
        p = safe_join(blobs_root, rel)
        if not p.is_file():
            raise BackupError(f"backup blob missing: {rel}")
        if p.stat().st_size != item.get("bytes") or sha256_file(p) != item.get("sha256"):
            raise BackupError(f"backup blob checksum/size mismatch: {rel}")
        listed[rel] = True
    if len(listed) != blob_info.get("count"):
        raise BackupError(f"blob count mismatch: manifest says {blob_info.get('count')}, listed {len(listed)}")
    check_db_blob_refs(db_path, listed.keys())
    if blobs_root.exists():
        for p in blobs_root.rglob("*"):
            if p.is_file():
                rel = p.relative_to(blobs_root).as_posix()
                if rel not in listed:
                    raise BackupError(f"unlisted blob in backup: {rel}")
    return manifest, db_path, blobs_root


def cmd_verify(args):
    manifest, _, _ = load_and_verify(args.backup)
    print(f"verify_ok backup={args.backup} db_bytes={manifest['db']['bytes']} blobs={manifest['blobs']['count']}")


def cmd_restore(args):
    manifest, db_path, blobs_root = load_and_verify(args.backup)
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    dest_db = data_dir / args.db_name
    dest_blobs = data_dir / args.blobs_name
    if (dest_db.exists() or dest_blobs.exists()) and not args.force:
        raise BackupError(f"restore target already contains database or blobs in {data_dir} (use --force after stopping the server)")
    tmp_db = data_dir / f".{args.db_name}.restore-tmp"
    shutil.copy2(db_path, tmp_db)
    tmp_blobs = Path(tempfile.mkdtemp(prefix=".blobs-restore-", dir=str(data_dir)))
    old_blobs = None
    try:
        if blobs_root.exists():
            for p in blobs_root.rglob("*"):
                if p.is_file():
                    rel = p.relative_to(blobs_root)
                    dest = tmp_blobs / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest)
        if dest_blobs.exists():
            old_blobs = data_dir / f".{args.blobs_name}.restore-old-{uuid.uuid4().hex[:8]}"
            os.replace(dest_blobs, old_blobs)
        os.replace(tmp_blobs, dest_blobs)
        os.replace(tmp_db, dest_db)
    except Exception:
        if old_blobs is not None and old_blobs.exists() and not dest_blobs.exists():
            try:
                os.replace(old_blobs, dest_blobs)
            except Exception:
                pass
        shutil.rmtree(tmp_blobs, ignore_errors=True)
        tmp_db.unlink(missing_ok=True)
        raise
    if old_blobs is not None and old_blobs.exists():
        shutil.rmtree(old_blobs, ignore_errors=True)
    for suffix in ("-wal", "-shm"):
        Path(str(dest_db) + suffix).unlink(missing_ok=True)
    sqlite_check(dest_db)
    rotate_log_epoch(dest_db)
    print(f"restore_ok data_dir={data_dir} db_bytes={manifest['db']['bytes']} blobs={manifest['blobs']['count']} (sync log epoch rotated; make sure the server is stopped before restoring, start it after)")


def cmd_gc(args):
    data_dir = Path(args.data_dir)
    db = data_dir / args.db_name
    blobs = data_dir / args.blobs_name
    if not db.is_file():
        raise BackupError(f"database not found: {db}")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        refs = set()
        if "assets" in tables:
            refs.update(r[0] for r in con.execute("SELECT sha256 FROM assets WHERE sha256 IS NOT NULL AND sha256 != ''"))
        if "ingest_stage" in tables:
            refs.update(r[0] for r in con.execute("SELECT blob_sha256 FROM ingest_stage WHERE state != 'rejected' AND blob_sha256 IS NOT NULL AND blob_sha256 != ''"))
            refs.update(r[0] for r in con.execute("SELECT json_extract(analysis_json, '$.cover_sha256') FROM ingest_stage WHERE state != 'rejected' AND analysis_json IS NOT NULL AND json_extract(analysis_json, '$.cover_sha256') IS NOT NULL AND json_extract(analysis_json, '$.cover_sha256') != ''"))
        if "image" in tables:
            refs.update(r[0] for r in con.execute("SELECT sha256 FROM image WHERE sha256 IS NOT NULL AND sha256 != ''"))
    finally:
        con.close()
    removed = 0
    removed_bytes = 0
    kept = 0
    candidates = []
    for sub in ("sha256", "covers"):
        root = blobs / sub
        if not root.is_dir():
            continue
        for p in root.rglob("*"):
            if not p.is_file():
                continue
            name = p.name
            if len(name) != 64 or any(c not in "0123456789abcdef" for c in name.lower()):
                continue
            if name in refs:
                kept += 1
            else:
                candidates.append(p)
    for p in candidates:
        size = p.stat().st_size
        removed += 1
        removed_bytes += size
        if not args.dry_run:
            p.unlink()
    # Clean persistent CBZ index/page caches whose source blob was collected.
    cbz_removed = 0
    cbz_cache = blobs / "cbz-cache"
    if cbz_cache.is_dir():
        for p in cbz_cache.iterdir():
            if not p.is_file():
                continue
            stem = p.name[:64]
            if len(stem) == 64 and all(c in "0123456789abcdef" for c in stem.lower()) and stem not in refs:
                cbz_removed += 1
                if not args.dry_run:
                    p.unlink()
    # Clean unreferenced cover variants keyed by image sha.
    variants_removed = 0
    vroot = blobs / "cover_variants"
    if vroot.is_dir():
        for p in vroot.rglob("*"):
            if not p.is_file() or p.suffix not in (".jpg", ".webp"):
                continue
            if p.stem not in refs:
                variants_removed += 1
                if not args.dry_run:
                    p.unlink()
    print(f"gc_ok {'dry_run' if args.dry_run else 'removed'} orphan_blobs={removed} bytes={removed_bytes} kept={kept} orphan_variants={variants_removed} cbz_cache={cbz_removed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db-name", default="redspine.db", help="database filename in data dir (default redspine.db)")
    ap.add_argument("--blobs-name", default="blobs", help="blobs directory name in data dir (default blobs)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--data-dir", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--force", action="store_true")
    b.set_defaults(func=cmd_backup)
    v = sub.add_parser("verify")
    v.add_argument("--backup", required=True)
    v.set_defaults(func=cmd_verify)
    g = sub.add_parser("gc")
    g.add_argument("--data-dir", required=True)
    g.add_argument("--dry-run", action="store_true")
    g.set_defaults(func=cmd_gc)
    r = sub.add_parser("restore")
    r.add_argument("--backup", required=True)
    r.add_argument("--data-dir", required=True)
    r.add_argument("--force", action="store_true")
    r.set_defaults(func=cmd_restore)
    args = ap.parse_args()
    try:
        args.func(args)
        return 0
    except (BackupError, OSError, sqlite3.Error) as e:
        print(f"backup error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())