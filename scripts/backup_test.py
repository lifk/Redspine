#!/usr/bin/env python3
"""Live test for scripts/backup.py: online backup, checksum verification, tamper detection and restore."""
import argparse
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def req(port, method, path, body=None, headers=None, timeout=20):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    h = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode(); h.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode()
        else:
            data = body
    c.request(method, path, body=data, headers=h)
    r = c.getresponse(); raw = r.read(); hd = {k.lower(): v for k, v in r.getheaders()}; c.close()
    text = raw.decode("utf-8", "replace")
    try: js = json.loads(text) if text else None
    except Exception: js = None
    return r.status, hd, raw, text, js


def wait_health(port, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if req(port, "GET", "/healthz", timeout=1)[0] == 200: return True
        except Exception: time.sleep(0.1)
    return False


def start_server(binary, port, db_path, blob_dir, log_path):
    env = dict(os.environ, REDSPINE_DB=db_path, REDSPINE_BLOB_DIR=blob_dir,
               REDSPINE_WEB_DIR=str(ROOT / "packages" / "web" / "web"), REDSPINE_METADATA_FIXTURE="1")
    lf = open(log_path, "wb")
    srv = subprocess.Popen([binary, "--port", str(port)], env=env, stdout=lf, stderr=subprocess.STDOUT)
    if not wait_health(port):
        srv.terminate()
        raise RuntimeError("server did not start: " + Path(log_path).read_text(errors="replace")[-1000:])
    return srv, lf


def stop_server(srv, lf):
    srv.terminate()
    try: srv.wait(timeout=10)
    except Exception: srv.kill(); srv.wait()
    lf.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server"))
    ap.add_argument("--port", type=int, default=18095)
    ap.add_argument("--backup-bin", default=os.environ.get("REDSPINE_BACKUP_BIN", ""),
                    help="native redspine-backup binary (default: test legacy scripts/backup.py)")
    a = ap.parse_args()
    backup_bin = a.backup_bin.strip()
    py = sys.executable; script = str(HERE / "backup.py")
    def run_backup(args, native=False):
        cmd = [backup_bin, *args] if native else [py, script, *args]
        return subprocess.run(cmd, capture_output=True, text=True)
    main_native = bool(backup_bin)
    def run_main(args):
        return run_backup(args, native=main_native)
    tmp = Path(tempfile.mkdtemp(prefix="redspine-backup-test-"))
    data = tmp / "data"; data.mkdir()
    db = str(data / "redspine.db"); blobs = str(data / "blobs")
    backup = tmp / "backup"
    checks = 0
    def check(name, cond, detail=""):
        nonlocal checks
        if not cond:
            raise AssertionError(f"FAIL {name}" + (f" [{detail}]" if detail else ""))
        checks += 1
        print(f"PASS {name}" + (f" [{detail}]" if detail else ""))
    srv = lf = None
    try:
        srv, lf = start_server(a.binary, a.port, db, blobs, str(tmp / "server1.log"))
        st, _, _, _, _ = req(a.port, "POST", "/api/v1/setup", {"username": "luis", "password": "redspine-pass-123"})
        check("setup", st == 201, f"status={st}")
        st, hd, _, _, js = req(a.port, "POST", "/api/v1/auth/web-login", {"username": "luis", "password": "redspine-pass-123"})
        cookie = hd.get("set-cookie", "").split(";", 1)[0]
        web = {"Cookie": cookie, "X-CSRF-Token": js["csrf_token"]}

        # Seed a work with an uploaded asset blob.
        epub = (ROOT / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub").read_bytes()
        st, _, _, text, up = req(a.port, "POST", "/api/v1/uploads", {"filename": "mini.epub", "byte_size": len(epub), "sha256": hashlib.sha256(epub).hexdigest()}, headers=web)
        check("upload create", st == 201 and up.get("upload_id"), text[:160])
        uid = up["upload_id"]
        st, _, _, _, _ = req(a.port, "PUT", f"/api/v1/uploads/{uid}", epub, headers={**web, "Content-Type": "application/octet-stream", "Content-Range": f"bytes 0-{len(epub)-1}/{len(epub)}"})
        check("upload put", st == 200, f"status={st}")
        st, _, _, text, comp = req(a.port, "POST", f"/api/v1/uploads/{uid}/complete", b"", headers=web)
        sid = (comp or {}).get("staged_import_id", "")
        det = None
        for _ in range(100):
            st2, _, _, _, det = req(a.port, "GET", f"/api/v1/imports/{sid}", headers={"Cookie": cookie})
            if st2 == 200 and det and det.get("state") != "awaiting_analysis": break
            time.sleep(0.1)
        check("analysis reaches needs_review", det is not None and det.get("state") == "needs_review", str(det)[:220])
        st, _, _, text, _ = req(a.port, "PATCH", f"/api/v1/imports/{sid}", {"authors": ["Ursula K. Le Guin"]}, headers=web)
        check("patch import", st == 200, f"status={st} {text[:120]}")
        st, _, _, text, appr = req(a.port, "POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"}, headers=web)
        check("approve import", st == 200 and appr.get("work_id") and appr.get("asset_id"), text[:160])
        work_id = appr["work_id"]; asset_id = appr["asset_id"]
        st, hd, asset_before, _, _ = req(a.port, "GET", f"/api/v1/assets/{asset_id}/file", headers={"Cookie": cookie})
        check("asset download before backup", st == 200 and asset_before == epub, f"status={st} len={len(asset_before)}")

        # Seed a second catalog work with a fetched cover blob.
        st, _, _, _, created = req(a.port, "POST", "/api/v1/works", {"title": "Kindred", "authors": ["Octavia E. Butler"]}, headers=web)
        check("create catalog work", st == 201 and created.get("id"), f"status={st}")
        kindred = created["id"]
        st, _, _, text, cov = req(a.port, "POST", f"/api/v1/works/{kindred}/cover", {"from_provider": True}, headers=web)
        check("cover stored from provider fixture", st == 200 and cov.get("cover_url"), text[:160])
        cover_url = cov["cover_url"]
        st, hd, cover_before, _, _ = req(a.port, "GET", cover_url, headers={"Cookie": cookie})
        check("cover download before backup", st == 200 and len(cover_before) == 886, f"status={st} len={len(cover_before)}")

        st, _, _, _, sync_before = req(a.port, "GET", "/api/v1/sync/status", headers={"Cookie": cookie})
        epoch_before = (sync_before or {}).get("log_epoch", "")
        check("sync status before backup exposes log epoch", st == 200 and len(epoch_before) > 10, str(sync_before)[:200])

        # Seed volatile runtime files that backup must exclude.
        (data / "blobs" / "quarantine").mkdir(parents=True, exist_ok=True)
        (data / "blobs" / "quarantine" / "volatile.tmp").write_bytes(b"transient")
        (data / "blobs" / "cbz-cache").mkdir(parents=True, exist_ok=True)
        (data / "blobs" / "cbz-cache" / "transient.idx").write_bytes(b"cache")

        # Online backup while the server is still running.
        r = run_main(["backup", "--data-dir", str(data), "--out", str(backup)])
        check("online backup succeeds", r.returncode == 0 and (backup / "manifest.json").is_file(), r.stdout + r.stderr)
        manifest = json.loads((backup / "manifest.json").read_text())
        check("backup manifest lists db + blobs", manifest["format"] == "redspine-backup-v1" and manifest["db"]["bytes"] > 0 and manifest["blobs"]["count"] >= 2, str(manifest["blobs"])[:200])
        backed_paths = [f["path"] for f in manifest["blobs"]["files"]]
        check("backup excludes volatile runtime subdirs", not any(p.startswith(("quarantine/", "cbz-cache/")) for p in backed_paths), str(backed_paths))
        r = run_main(["verify", "--backup", str(backup)])
        check("verify backup succeeds", r.returncode == 0 and "verify_ok" in r.stdout, r.stdout + r.stderr)

        # Cross-compatibility: legacy Python tool and native Blood binary share redspine-backup-v1.
        backup_legacy = tmp / "legacy-backup"
        if main_native:
            r = run_backup(["backup", "--data-dir", str(data), "--out", str(backup_legacy)], native=False)
            check("legacy python backup succeeds", r.returncode == 0 and (backup_legacy / "manifest.json").is_file(), r.stdout + r.stderr)
            r = run_backup(["verify", "--backup", str(backup_legacy)], native=True)
            check("legacy python backup -> native verify", r.returncode == 0 and "verify_ok" in r.stdout, r.stdout + r.stderr)
            r = run_backup(["verify", "--backup", str(backup)], native=False)
            check("native backup -> legacy python verify", r.returncode == 0 and "verify_ok" in r.stdout, r.stdout + r.stderr)
            restore_from_native = tmp / "restored-native-by-python"
            r = run_backup(["restore", "--backup", str(backup), "--data-dir", str(restore_from_native)], native=False)
            check("native backup -> legacy python restore", r.returncode == 0 and (restore_from_native / "redspine.db").is_file() and (restore_from_native / "blobs").is_dir(), r.stdout + r.stderr)
            restore_from_legacy = tmp / "restored-legacy-by-native"
            r = run_backup(["restore", "--backup", str(backup_legacy), "--data-dir", str(restore_from_legacy)], native=True)
            check("legacy python backup -> native restore", r.returncode == 0 and (restore_from_legacy / "redspine.db").is_file() and (restore_from_legacy / "blobs").is_dir(), r.stdout + r.stderr)

        # Tamper detection: corrupt one blob in a copy of the backup.
        bad = tmp / "bad-backup"
        shutil.copytree(backup, bad)
        rel = manifest["blobs"]["files"][0]["path"]
        bp = bad / "blobs" / rel
        bp.write_bytes(bp.read_bytes() + b"x")
        r = run_main(["verify", "--backup", str(bad)])
        check("verify rejects tampered blob", r.returncode != 0 and "checksum" in (r.stdout + r.stderr), r.stdout + r.stderr)
        if main_native:
            r = run_backup(["verify", "--backup", str(bad)], native=False)
            check("legacy python verify rejects tampered native backup", r.returncode != 0 and "checksum" in (r.stdout + r.stderr), r.stdout + r.stderr)
        r = run_main(["verify", "--backup", str(tmp / "no-such-backup")])
        check("verify rejects missing backup", r.returncode != 0, r.stdout + r.stderr)

        stop_server(srv, lf); srv = lf = None

        # Restore into a fresh data directory and read the library back from a new server process.
        data2 = tmp / "restored-data"
        r = run_main(["restore", "--backup", str(backup), "--data-dir", str(data2)])
        check("restore into fresh data dir", r.returncode == 0 and (data2 / "redspine.db").is_file() and (data2 / "blobs").is_dir(), r.stdout + r.stderr)
        r = run_main(["restore", "--backup", str(backup), "--data-dir", str(data2)])
        check("restore refuses non-empty target without force", r.returncode != 0 and "--force" in (r.stdout + r.stderr), r.stdout + r.stderr)

        orphan = data2 / "blobs" / "sha256" / "00" / "00" / ("0" * 64)
        orphan.parent.mkdir(parents=True, exist_ok=True)
        orphan.write_bytes(b"orphan-blob")
        staged_cov_sha = "a" * 64
        staged_cov = data2 / "blobs" / "covers" / "aa" / "aa" / staged_cov_sha
        staged_cov.parent.mkdir(parents=True, exist_ok=True)
        staged_cov.write_bytes(b"staged-cover")
        import sqlite3
        con = sqlite3.connect(str(data2 / "redspine.db"))
        owner_id = con.execute("SELECT id FROM users LIMIT 1").fetchone()[0]
        con.execute(
            "INSERT INTO ingest_stage (id, user_id, blob_sha256, byte_size, filename, media_type, sniffed_format, state, title, authors_json, proposed_json, analysis_json, auto_approve, created_at, updated_at) "
            "VALUES ('stage-gc-test', ?, ?, 12, 'x.epub', 'application/epub+zip', 'epub', 'needs_review', 'X', '[]', '{}', ?, 0, 1, 1)",
            (owner_id, "b" * 64, json.dumps({"cover_sha256": staged_cov_sha})),
        )
        con.commit()
        con.close()
        r = run_main(["gc", "--data-dir", str(data2), "--dry-run"])
        check("blob gc dry-run reports orphan without deleting", r.returncode == 0 and "orphan_blobs=1" in r.stdout and orphan.exists(), r.stdout + r.stderr)
        r = run_main(["gc", "--data-dir", str(data2)])
        check("blob gc removes orphan and preserves staged cover + referenced blobs", r.returncode == 0 and "orphan_blobs=1" in r.stdout and not orphan.exists() and staged_cov.exists() and (data2 / "blobs" / manifest["blobs"]["files"][0]["path"]).exists(), r.stdout + r.stderr)
        con = sqlite3.connect(str(data2 / "redspine.db"))
        con.execute("DELETE FROM ingest_stage WHERE id = 'stage-gc-test'")
        con.commit()
        con.close()

        srv, lf = start_server(a.binary, a.port, str(data2 / "redspine.db"), str(data2 / "blobs"), str(tmp / "server2.log"))
        st, hd, _, _, js = req(a.port, "POST", "/api/v1/auth/web-login", {"username": "luis", "password": "redspine-pass-123"})
        check("login on restored server", st == 200 and js.get("csrf_token"), f"status={st}")
        cookie2 = hd.get("set-cookie", "").split(";", 1)[0]
        web2 = {"Cookie": cookie2, "X-CSRF-Token": js["csrf_token"]}
        st, _, _, _, works = req(a.port, "GET", "/api/v1/works?limit=50", headers={"Cookie": cookie2})
        titles = sorted(w["title"] for w in (works or {}).get("items", []))
        check("restored catalog has both works", st == 200 and titles == ["Kindred", "The Quiet River"], str(titles))
        st, _, fresh_asset, _, _ = req(a.port, "GET", f"/api/v1/assets/{asset_id}/file", headers={"Cookie": cookie2})
        check("restored asset bytes match", st == 200 and fresh_asset == asset_before, f"status={st} len={len(fresh_asset)}")
        st, _, fresh_cover, _, _ = req(a.port, "GET", cover_url, headers={"Cookie": cookie2})
        check("restored cover bytes match", st == 200 and fresh_cover == cover_before, f"status={st} len={len(fresh_cover)}")
        st, _, _, _, detail = req(a.port, "GET", f"/api/v1/works/{work_id}", headers={"Cookie": cookie2})
        check("restored work detail has edition/copy/asset", st == 200 and detail.get("editions") and detail["editions"][0]["copies"][0]["assets"][0]["id"] == asset_id, str(detail)[:200])
        st, _, _, _, sync_after = req(a.port, "GET", "/api/v1/sync/status", headers={"Cookie": cookie2})
        epoch_after = (sync_after or {}).get("log_epoch", "")
        check("restore rotates sync log epoch", st == 200 and len(epoch_after) > 10 and epoch_after != epoch_before, f"before={epoch_before} after={epoch_after}")
        stop_server(srv, lf); srv = lf = None
        print(f"BACKUP_TEST_OK checks={checks}")
        return 0
    except Exception as e:
        print(f"BACKUP_TEST_FAIL {e}", file=sys.stderr)
        return 1
    finally:
        if srv is not None:
            try: stop_server(srv, lf)
            except Exception: pass
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())