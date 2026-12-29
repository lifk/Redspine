#!/usr/bin/env python3
"""Live IRC acquisition test against the real server binary and a loopback TLS mock IRC server.

Covers: configured acquisition request API, TLS IRC registration/PING/CTCP VERSION, search,
results DCC, exact result echo, book DCC, safe extraction, ingest stage inbox (needs_review),
import approval to a real work + byte-exact asset, job state, API validation and mock checks.
"""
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
ROOT = HERE.parent.parent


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server"))
    ap.add_argument("--port", type=int, default=18098)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="redspine-acquire-live-"))
    certs = ROOT / "packages" / "egress" / "fixtures" / "tls"
    if not (certs / "server.crt").exists() or not (certs / "server.key").exists() or not (certs / "ca.crt").exists():
        subprocess.run(["bash", str(ROOT / "packages" / "egress" / "scripts" / "gen_fixtures.sh")], check=True, stdout=subprocess.DEVNULL)
    book = (ROOT / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub").read_bytes()
    results_path = tmp / "results.txt"
    book_path = tmp / "book.epub"
    book_path.write_bytes(book)
    expected_echo = f"!bookserver %hash42% Test Author - The Quiet River.epub ::INFO:: {len(book)}"
    results_path.write_text(
        "!helper Someone - Skip Me.exe ::INFO:: 123\n"
        + expected_echo + "\n"
        + "!bookserver Other - Another Book.pdf ::INFO:: 9999\n"
    )
    port_file = tmp / "mock.port"
    mock_log = open(tmp / "mock.log", "wb")
    mock = subprocess.Popen([
        sys.executable, str(HERE / "mock_irc_tls.py"),
        "--port-file", str(port_file), "--results", str(results_path), "--book", str(book_path),
        "--cert", str(certs / "server.crt"), "--key", str(certs / "server.key"),
        "--query", "the quiet river", "--expected-echo", expected_echo,
    ], stdout=mock_log, stderr=subprocess.STDOUT)
    passed = failed = 0
    lines = []
    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1; lines.append(f"PASS {name}" + (f" [{detail}]" if detail else ""))
        else:
            failed += 1; lines.append(f"FAIL {name}" + (f" [{detail}]" if detail else ""))
    srv = lf = None
    try:
        end = time.time() + 10
        while not port_file.exists() and time.time() < end:
            time.sleep(0.05)
        if not port_file.exists():
            raise RuntimeError("mock IRC server did not write port file: " + (tmp / "mock.log").read_text(errors="replace"))
        mock_port = int(port_file.read_text().strip())
        data_dir = tmp / "data"; data_dir.mkdir()
        db = str(data_dir / "redspine.db")
        env = dict(os.environ,
                   REDSPINE_DB=db, REDSPINE_BLOB_DIR=str(data_dir / "blobs"),
                   REDSPINE_WEB_DIR=str(ROOT / "packages" / "web" / "web"),
                   REDSPINE_METADATA_FIXTURE="1",
                   REDSPINE_IRC_HOST="127.0.0.1", REDSPINE_IRC_PORT=str(mock_port),
                   REDSPINE_IRC_CHANNEL="#ebooks", REDSPINE_IRC_BOT="search", REDSPINE_IRC_NICK="Redspine",
                   REDSPINE_IRC_CA_FILE=str(certs / "ca.crt"), REDSPINE_IRC_ALLOW_LOOPBACK="1",
                   REDSPINE_IRC_TIMEOUT_MS="5000", REDSPINE_IRC_JOIN_DELAY_MS="50",
                   REDSPINE_ACQUISITION_RETENTION_S="60")
        lf = open(tmp / "server.log", "wb")
        srv = subprocess.Popen([a.binary, "--port", str(a.port)], env=env, stdout=lf, stderr=subprocess.STDOUT)
        if not wait_health(a.port):
            raise RuntimeError("server did not start: " + (tmp / "server.log").read_text(errors="replace")[-2000:])
        st, _, _, _, _ = req(a.port, "POST", "/api/v1/setup", {"username": "luis", "password": "redspine-pass-123"})
        check("setup", st == 201, f"status={st}")
        st, hd, _, _, js = req(a.port, "POST", "/api/v1/auth/web-login", {"username": "luis", "password": "redspine-pass-123"})
        cookie = hd.get("set-cookie", "").split(";", 1)[0]
        web = {"Cookie": cookie, "X-CSRF-Token": js["csrf_token"]}
        cookie_h = {"Cookie": cookie}

        st, _, _, _, _ = req(a.port, "POST", "/api/v1/acquisition/requests", {"query": "the quiet river".replace("the quiet river", "x")}, headers=cookie_h)
        check("acquisition create without CSRF -> 403", st == 403, f"status={st}")
        st, _, _, _, bad = req(a.port, "POST", "/api/v1/acquisition/requests", {"query": "   "}, headers=web)
        check("acquisition create blank query -> 422", st == 422, f"status={st}")
        st, _, _, _, badf = req(a.port, "POST", "/api/v1/acquisition/requests", {"query": "dune", "bogus": 1}, headers=web)
        check("acquisition create unknown field -> 422", st == 422, f"status={st}")
        st, _, _, _, missing = req(a.port, "GET", "/api/v1/acquisition/requests/00000000-0000-7000-8000-000000000000", headers=cookie_h)
        check("acquisition get unknown -> 404", st == 404, f"status={st}")

        st, _, _, text, created = req(a.port, "POST", "/api/v1/acquisition/requests", {"query": "the quiet river", "author": "Test Author"}, headers=web)
        check("acquisition create queues request/job", st == 201 and created.get("state") == "queued" and created.get("job_id") and created.get("server_port") == mock_port and created.get("channel") == "#ebooks", f"status={st} {text[:240]}")
        rid = (created or {}).get("id", "")
        st, _, _, _, listed = req(a.port, "GET", "/api/v1/acquisition/requests", headers=cookie_h)
        check("acquisition list includes request", st == 200 and any(it.get("id") == rid for it in (listed or {}).get("items", [])), str(listed)[:220])

        selectable = None
        for _ in range(200):
            st, _, _, _, cur = req(a.port, "GET", f"/api/v1/acquisition/requests/{rid}", headers=cookie_h)
            if cur and cur.get("state") in ("awaiting_selection", "import_queued", "failed", "canceled"):
                selectable = cur; break
            time.sleep(0.1)
        check("acquisition search reaches awaiting_selection", selectable is not None and selectable.get("state") == "awaiting_selection" and len(selectable.get("results", [])) == 2, str(selectable)[:500])
        check("acquisition exposes parsed result picker rows", selectable is not None and selectable["results"][0].get("title") == "The Quiet River" and selectable["results"][0].get("author") == "Test Author" and selectable["results"][0].get("ext") == "epub" and selectable["results"][1].get("title") == "Another Book", str((selectable or {}).get("results"))[:500])
        st, _, _, text, _ = req(a.port, "POST", f"/api/v1/acquisition/requests/{rid}/select", {"index": 9}, headers=web)
        check("acquisition select out-of-range index -> 422", st == 422, f"status={st} {text[:160]}")
        st, _, _, text, picked = req(a.port, "POST", f"/api/v1/acquisition/requests/{rid}/select", {"index": 0}, headers=web)
        check("acquisition select queues download job", st == 200 and picked.get("state") == "queued" and picked.get("selected_title") == "The Quiet River" and picked.get("job_id"), f"status={st} {text[:240]}")
        st, _, _, text, again = req(a.port, "POST", f"/api/v1/acquisition/requests/{rid}/select", {"index": 0}, headers=web)
        check("acquisition second select while downloading -> 409", st == 409, f"status={st} {text[:160]}")
        final = None
        for _ in range(200):
            st, _, _, _, cur = req(a.port, "GET", f"/api/v1/acquisition/requests/{rid}", headers=cookie_h)
            if cur and cur.get("state") in ("import_queued", "failed", "canceled"):
                final = cur; break
            time.sleep(0.1)
        check("acquisition reaches import_queued", final is not None and final.get("state") == "import_queued" and final.get("staged_import_id"), str(final)[:320])
        staged_id = (final or {}).get("staged_import_id", "")
        check("acquisition records selected result metadata", final is not None and final.get("selected_title") == "The Quiet River" and final.get("selected_author") == "Test Author" and final.get("selected_ext") == "epub" and final.get("selected_size") == len(book), str(final)[:300])
        check("acquisition result filename/hash/size", final is not None and final.get("filename") == "The Quiet River.epub" and final.get("sha256") == hashlib.sha256(book).hexdigest() and final.get("byte_size") == len(book), str(final)[:300])

        imp = None
        for _ in range(150):
            st, _, _, _, cur = req(a.port, "GET", f"/api/v1/imports/{staged_id}", headers=cookie_h)
            if st == 200 and cur and cur.get("state") not in ("awaiting_analysis", None):
                imp = cur; break
            time.sleep(0.1)
        check("acquired book lands in Imports needs_review", imp is not None and imp.get("state") == "needs_review" and imp.get("filename") == "The Quiet River.epub" and imp.get("format") == "epub" and imp.get("coord_total") == 704, str(imp)[:320])
        check("import detail exposes analysis job", imp is not None and imp.get("job_state") == "succeeded" and imp.get("job_progress") == 100, str(imp)[:260])
        st, _, _, text, pdet = req(a.port, "PATCH", f"/api/v1/imports/{staged_id}", {"authors": ["Test Author"]}, headers=web)
        check("patch acquired import author", st == 200 and pdet.get("authors") == ["Test Author"], f"status={st} {text[:160]}")
        st, _, _, text, appr = req(a.port, "POST", f"/api/v1/imports/{staged_id}/approve", {"mode": "new"}, headers=web)
        check("approve acquired import -> work + asset", st == 200 and appr.get("work_id") and appr.get("asset_id"), f"status={st} {text[:200]}")
        work_id = (appr or {}).get("work_id", ""); asset_id = (appr or {}).get("asset_id", "")
        st, _, _, _, wd = req(a.port, "GET", f"/api/v1/works/{work_id}", headers=cookie_h)
        check("approved acquired work title", st == 200 and wd.get("title") == "The Quiet River" and wd.get("editions") and wd["editions"][0]["copies"][0]["assets"][0]["id"] == asset_id, str(wd)[:260])
        st, _, raw, _, _ = req(a.port, "GET", f"/api/v1/assets/{asset_id}/file", headers=cookie_h)
        check("acquired asset bytes match book exactly", st == 200 and raw == book, f"status={st} len={len(raw)}")

        st, _, _, _, jobs = req(a.port, "GET", "/api/v1/jobs?limit=50", headers=cookie_h)
        acq_jobs = [j for j in (jobs or {}).get("items", []) if j.get("kind") == "acquire.irc" and j.get("id") == (created or {}).get("job_id")]
        check("jobs API lists succeeded acquire.irc job", st == 200 and len(acq_jobs) == 1 and acq_jobs[0].get("state") == "succeeded" and acq_jobs[0].get("progress") == 100, str(acq_jobs)[:260])
        ingest_jobs = [j for j in (jobs or {}).get("items", []) if j.get("kind") == "ingest.analyze" and j.get("state") == "succeeded"]
        check("jobs API lists succeeded ingest.analyze job", st == 200 and any(j.get("dedupe_key") == f"ingest.analyze:{staged_id}" for j in ingest_jobs), str(jobs)[:260])
        qroot = data_dir / "blobs" / "quarantine"
        qfiles = [str(p.relative_to(data_dir)) for p in qroot.rglob("*") if p.is_file()] if qroot.exists() else []
        check("per-job quarantine cleaned after acquire job", len(qfiles) == 0 and not (data_dir / "blobs" / "acquire-tmp").exists(), f"leftover={qfiles}")
        st, _, _, _, nc = req(a.port, "POST", f"/api/v1/acquisition/requests/{rid}/cancel", b"", headers=web)
        check("cancel completed acquisition -> 409", st == 409, f"status={st}")
        st, _, _, _, nr = req(a.port, "POST", f"/api/v1/acquisition/requests/{rid}/retry", b"", headers=web)
        check("retry completed acquisition -> 409", st == 409, f"status={st}")
        import sqlite3
        old_id = "019b0000-0000-7000-8000-000000000123"
        now_ms = int(time.time() * 1000)
        conn = sqlite3.connect(db)
        conn.execute(
            "INSERT INTO acquisition_request_v2 (id, user_id, state, query, author, channel, server_host, server_port, searchbot, selected_json, results_json, result_json, error, job_id, staged_import_id, created_at, updated_at) VALUES (?, (SELECT id FROM users WHERE deleted_at IS NULL LIMIT 1), 'failed', 'old', '', '#ebooks', 'irc', 6697, 'search', '{}', '[]', '{}', 'boom', '', '', ?, ?)",
            (old_id, now_ms - 3600_000, now_ms - 3600_000),
        )
        conn.commit(); conn.close()
        stale_dir = data_dir / "blobs" / "quarantine" / "stale-job"
        stale_dir.mkdir(parents=True, exist_ok=True)
        stale_file = stale_dir / "leftover.bin"; stale_file.write_bytes(b"x")
        old_ts = time.time() - 3600
        os.utime(stale_dir, (old_ts, old_ts))
        cleaned = False; st_old = 0
        for _ in range(40):
            time.sleep(0.15)
            st_old, _, _, _, _ = req(a.port, "GET", f"/api/v1/acquisition/requests/{old_id}", headers=cookie_h)
            if st_old == 404 and not stale_file.exists():
                cleaned = True; break
        st_live, _, _, _, _ = req(a.port, "GET", f"/api/v1/acquisition/requests/{rid}", headers=cookie_h)
        check("acquisition retention TTL removes old request and stale quarantine dir", cleaned and st_live == 200, f"old_status={st_old} stale_file={stale_file.exists()} live_status={st_live}")

        st, _, _, text, opts = req(a.port, "GET", "/api/v1/options", headers=cookie_h)
        expected_version = os.environ.get("REDSPINE_VERSION_NAME", "")
        version_ok = str(opts.get("server_version", "")) == expected_version if expected_version else str(opts.get("server_version", "")).startswith("0.2.")
        check("options GET reports env-enabled IRC acquisition", st == 200 and version_ok and opts.get("acquisition_enabled") is True and opts.get("acquisition_source") == "environment" and opts.get("irc_host") == "127.0.0.1" and opts.get("irc_port") == mock_port and opts.get("metadata_openlibrary") is True, f"status={st} {text[:260]}")
        st, _, _, text, _ = req(a.port, "PUT", "/api/v1/options", {"acquisition_enabled": True, "irc_host": "irc.example", "irc_port": 6697, "irc_channel": "#ebooks", "irc_bot": "search", "irc_nick": "Redspine", "irc_ca_file": "", "irc_timeout_ms": 15000}, headers=cookie_h)
        check("options PUT without CSRF -> 403", st == 403, f"status={st} {text[:160]}")
        st, _, _, text, _ = req(a.port, "PUT", "/api/v1/options", {"acquisition_enabled": True, "irc_host": "irc.example", "irc_port": 0, "irc_channel": "#ebooks", "irc_bot": "search", "irc_nick": "Redspine", "irc_ca_file": "", "irc_timeout_ms": 15000}, headers=web)
        check("options PUT invalid port -> 422", st == 422, f"status={st} {text[:160]}")
        st, _, _, text, saved = req(a.port, "PUT", "/api/v1/options", {"acquisition_enabled": True, "irc_host": "irc.example", "irc_port": 6697, "irc_channel": "#ebooks", "irc_bot": "search", "irc_nick": "Redspine", "irc_ca_file": "", "irc_timeout_ms": 15000}, headers=web)
        check("options PUT persists settings from Options page", st == 200 and saved.get("acquisition_enabled") is True and saved.get("acquisition_source") == "options" and saved.get("irc_host") == "irc.example" and saved.get("irc_port") == 6697 and saved.get("metadata_googlebooks_configured") is False, f"status={st} {text[:260]}")
        mock.wait(timeout=10)
        mock_out = (tmp / "mock.log").read_text(errors="replace")
        check("mock TLS IRC/DCC server verified protocol and DCC transfer", mock.returncode == 0 and "MOCK_OK" in mock_out, mock_out[-500:])
        check("server log has no tokens/secrets", "redspine-pass-123" not in (tmp / "server.log").read_text(errors="replace"))
        print("\n".join(lines))
        print(f"ACQUIRE_LIVE_TESTS passed={passed} failed={failed}")
        return 0 if failed == 0 else 1
    except Exception as e:
        mock.terminate()
        print("\n".join(lines))
        print(f"ACQUIRE_LIVE_TESTS passed={passed} failed={failed} error={e}", file=sys.stderr)
        if mock_log and os.path.exists(tmp / "mock.log"):
            print((tmp / "mock.log").read_text(errors="replace")[-1500:], file=sys.stderr)
        if (tmp / "server.log").exists():
            print((tmp / "server.log").read_text(errors="replace")[-1500:], file=sys.stderr)
        return 1
    finally:
        if srv is not None:
            srv.terminate()
            try: srv.wait(timeout=10)
            except Exception: srv.kill()
        if lf is not None:
            lf.close()
        if mock.poll() is None:
            mock.terminate()
            try: mock.wait(timeout=5)
            except Exception: mock.kill()
        mock_log.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())