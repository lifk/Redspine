#!/usr/bin/env python3
"""Live metadata lookup test against the real Blood server (+ real OpenLibrary over TLS egress)."""
import argparse
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time


def req(port, method, path, body=None, headers=None, timeout=25):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    h = dict(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h.setdefault("Content-Type", "application/json")
    c.request(method, path, data, h)
    r = c.getresponse()
    raw = r.read()
    hd = {k.lower(): v for k, v in r.getheaders()}
    c.close()
    text = raw.decode("utf-8", "replace")
    try:
        js = json.loads(text) if text else None
    except Exception:
        js = None
    return r.status, hd, text, js


def wait_health(port, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if req(port, "GET", "/healthz", timeout=1)[0] == 200:
                return True
        except Exception:
            time.sleep(0.15)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.path.join(tempfile.gettempdir(), "redspine-server"))
    ap.add_argument("--port", type=int, default=18084)
    a = ap.parse_args()
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    tmp = tempfile.mkdtemp(prefix="redspine-meta-live-")
    db = os.path.join(tmp, "redspine.db")
    env = dict(os.environ, REDSPINE_DB=db, REDSPINE_WEB_DIR=os.path.join(repo, "packages", "web", "web"))
    lf = open(db + ".log", "wb")
    srv = subprocess.Popen([a.binary, "--port", str(a.port)], env=env, stdout=lf, stderr=subprocess.STDOUT)
    passed = 0
    failed = 0
    lines = []

    def check(name, cond, detail=""):
        nonlocal passed, failed
        if cond:
            passed += 1
            lines.append(f"PASS {name}" + (f" [{detail}]" if detail else ""))
        else:
            failed += 1
            lines.append(f"FAIL {name}" + (f" [{detail}]" if detail else ""))

    try:
        if not wait_health(a.port):
            raise RuntimeError("server did not start: " + open(db + ".log", "rb").read().decode("utf-8", "replace")[-1500:])
        p = a.port
        st, _, _, _ = req(p, "GET", "/api/v1/metadata/lookup?q=Dune")
        check("metadata lookup unauthenticated 401", st == 401)
        st, _, _, js = req(p, "POST", "/api/v1/setup", {"username": "luis", "password": "redspine-pass-123"})
        check("setup", st == 201)
        st, hdrs, _, js = req(p, "POST", "/api/v1/auth/web-login", {"username": "luis", "password": "redspine-pass-123"})
        cookie = hdrs.get("set-cookie", "").split(";", 1)[0]
        csrf = js["csrf_token"]
        web = {"Cookie": cookie, "X-CSRF-Token": csrf}
        # Search lookup (cookie auth).
        st, _, text, js = req(p, "GET", "/api/v1/metadata/lookup?q=The%20Left%20Hand%20of%20Darkness&author=Le%20Guin&limit=3", headers={"Cookie": cookie})
        cands = (js or {}).get("candidates", [])
        ok = st == 200 and any(c["title"] == "The Left Hand of Darkness" and c["source"] == "openlibrary" and "Ursula K. Le Guin" in c["authors"] and c["cover_url"].startswith("https://covers.openlibrary.org/") for c in cands)
        check("search lookup returns OpenLibrary candidates", ok, f"status={st} n={len(cands)} first={cands[0] if cands else text[:160]}")
        # ISBN lookup via Bearer device token.
        st, _, _, codejs = req(p, "POST", "/api/v1/devices/pairing-codes", {}, headers=web)
        st, _, _, pr = req(p, "POST", "/api/v1/auth/pair", {"code": codejs["code"], "device": {"name": "Meta Phone", "platform": "android", "app_version": "0.2.0"}})
        token = pr.get("token", "") if isinstance(pr, dict) else ""
        check("pair device for bearer lookup", st == 200 and token.startswith("sng_"))
        st, _, text, js = req(p, "GET", "/api/v1/metadata/lookup?isbn=9780441013593", headers={"Authorization": f"Bearer {token}"})
        cands = (js or {}).get("candidates", [])
        ok = st == 200 and len(cands) >= 1 and all(c["title"] == "Dune" and "Frank Herbert" in c["authors"] and c["isbn13"] == "9780441013593" for c in cands)
        check("ISBN lookup returns Dune via bearer", ok, f"status={st} n={len(cands)} {text[:200]}")
        # Invalid ISBN / empty query / bad limit.
        st, _, _, js = req(p, "GET", "/api/v1/metadata/lookup?isbn=9780441013594", headers={"Cookie": cookie})
        check("invalid ISBN -> 422 invalid_isbn", st == 422 and js.get("code") == "invalid_isbn", f"status={st} {js}")
        st, _, _, js = req(p, "GET", "/api/v1/metadata/lookup?isbn=abc", headers={"Cookie": cookie})
        check("malformed ISBN -> 422 invalid_isbn", st == 422 and js.get("code") == "invalid_isbn", f"status={st}")
        st, _, _, js = req(p, "GET", "/api/v1/metadata/lookup", headers={"Cookie": cookie})
        check("empty lookup -> 422", st == 422, f"status={st} {js}")
        st, _, _, js = req(p, "GET", "/api/v1/metadata/lookup?q=Dune&limit=abc", headers={"Cookie": cookie})
        check("bad limit -> 422", st == 422, f"status={st}")
        # Isolation: provider failure or no query does not create catalog works.
        st, _, _, js = req(p, "GET", "/api/v1/works", headers={"Cookie": cookie})
        check("lookup creates no catalog works", st == 200 and js["items"] == [], f"{js}")
        log = open(db + ".log", "rb").read().decode("utf-8", "replace")
        check("server log has no secrets", "redspine-pass-123" not in log and token not in log)
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
        lf.close()
        shutil.rmtree(tmp, ignore_errors=True)
    lines.append(f"METADATA_LIVE_TESTS passed={passed} failed={failed}")
    report = "\n".join(lines) + "\n"
    print(report)
    out = os.path.join(os.path.dirname(__file__), "evidence")
    os.makedirs(out, exist_ok=True)
    open(os.path.join(out, "metadata-live.log"), "w").write(report)
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()