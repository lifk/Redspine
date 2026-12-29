#!/usr/bin/env python3
"""Live HTTP contract test for the Redspine M2 server core.

Starts the server binary on a real loopback port with a temporary file-backed database,
exercises setup/auth/CSRF/catalog/FTS5 search/pairing/Bearer/auth-devices/logout/static
admin fallback, then restarts the process on the same DB to prove persistence.

Usage:
  python3 live_test.py [--binary /tmp/redspine-server] [--port 18082]
  python3 live_test.py --base-url http://127.0.0.1:18082   # existing server, no restart tests
"""
import argparse
import http.client
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.parse


def version_ok(value):
    expected = os.environ.get("REDSPINE_VERSION_NAME", "")
    if expected:
        return value == expected
    return isinstance(value, str) and value.startswith("0.2.") and value[4:].isdigit()


TESTS = []
PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        TESTS.append(("PASS", name, ""))
        print(f"PASS {name}")
    else:
        FAIL += 1
        TESTS.append(("FAIL", name, detail))
        print(f"FAIL {name}: {detail}")


class Client:
    def __init__(self, host, port):
        self.host = host
        self.port = port

    def request(self, method, path, body=None, headers=None, raw_body=None, timeout=15):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        hdrs = dict(headers or {})
        data = raw_body
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        resp_headers = res.getheaders()
        status = res.status
        conn.close()
        header_map = {}
        for k, v in resp_headers:
            header_map.setdefault(k.lower(), []).append(v)
        return status, header_map, raw

    def get(self, path, headers=None):
        return self.request("GET", path, headers=headers)

    def post_json(self, path, body, headers=None):
        return self.request("POST", path, body=body, headers=headers)

    def post_raw(self, path, raw, headers=None):
        return self.request("POST", path, raw_body=raw, headers=headers)

    def delete(self, path, headers=None):
        return self.request("DELETE", path, headers=headers)


def jbody(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


def header(resp_headers, name):
    vals = resp_headers.get(name.lower(), [])
    return vals[0] if vals else ""


def problem_code(raw):
    obj = jbody(raw)
    return obj.get("code") if isinstance(obj, dict) else None


def wait_ready(client, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            st, _, _ = client.get("/healthz")
            if st == 200:
                return True
        except Exception:
            pass
        time.sleep(0.05)
    return False


def start_server(binary, port, db_path, web_dir, secure_cookie=False):
    env = os.environ.copy()
    env["REDSPINE_DB"] = db_path
    env["REDSPINE_WEB_DIR"] = web_dir
    if secure_cookie:
        env["REDSPINE_SECURE_COOKIE"] = "1"
    else:
        env.pop("REDSPINE_SECURE_COOKIE", None)
    proc = subprocess.Popen(
        [binary, "--port", str(port)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    return proc


def stop_server(proc):
    if proc is None:
        return ""
    if proc.poll() is None:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    out = ""
    try:
        out = proc.stdout.read() if proc.stdout else ""
    except Exception:
        pass
    return out


def run_flow(client, state, start_owned, restart=None):
    # --- health + security headers ---
    st, h, raw = client.get("/healthz")
    obj = jbody(raw)
    check("healthz 200 json", st == 200 and isinstance(obj, dict) and obj.get("status") == "ok" and obj.get("service") == "redspine" and version_ok(obj.get("version")), f"{st} {raw!r}")
    check("healthz security headers", header(h, "x-content-type-options") == "nosniff"
          and header(h, "x-frame-options") == "DENY"
          and header(h, "referrer-policy") == "no-referrer"
          and header(h, "cache-control") == "no-store"
          and header(h, "content-security-policy") == "default-src 'none'; frame-ancestors 'none'",
          str({k: h.get(k) for k in ("x-content-type-options", "cache-control", "content-security-policy")}))
    st2, _, raw2 = client.get("/api/v1/healthz")
    check("api healthz 200", st2 == 200 and isinstance(jbody(raw2), dict) and jbody(raw2).get("status") == "ok" and jbody(raw2).get("service") == "redspine" and version_ok(jbody(raw2).get("version")), f"{st2} {raw2!r}")

    # --- setup status / setup ---
    st, h, raw = client.get("/api/v1/setup/status")
    check("setup status uninitialized", st == 200 and jbody(raw) == {"initialized": False}, f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/setup", {"username": "luis", "password": "short"})
    check("setup rejects short password 422", st == 422 and problem_code(raw) == "validation_failed", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/setup", {"username": "  ", "password": "correct-horse-battery"})
    check("setup rejects blank username 422", st == 422 and problem_code(raw) == "validation_failed", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/setup", {"username": "luis", "password": "correct-horse-battery", "bogus": 1})
    check("setup rejects unknown field 422", st == 422 and problem_code(raw) == "validation_failed", f"{st} {raw!r}")
    st, h, raw = client.post_raw("/api/v1/setup", b"{oops", {"Content-Type": "application/json"})
    check("setup malformed json 400", st == 400 and problem_code(raw) == "malformed_request", f"{st} {raw!r}")
    st, h, raw = client.post_raw("/api/v1/setup", b'{"username":"x","password":"y"}', {"Content-Type": "text/plain"})
    check("setup wrong content type 415", st == 415 and problem_code(raw) == "unsupported_media_type", f"{st} {raw!r}")
    st, h, raw = client.post_raw("/api/v1/setup", b'{"username":"luis","password":"correct-horse-battery"}' + b" " * 5000, {"Content-Type": "application/json"})
    check("setup oversized body 413 problem+json", st == 413 and header(h, "content-type") == "application/problem+json" and problem_code(raw) == "payload_too_large", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/setup", {
        "username": " luis ", "password": "correct-horse-battery",
        "server_name": "home", "library_name": "Luis Library",
    })
    obj = jbody(raw)
    check("setup creates owner 201", st == 201 and isinstance(obj, dict)
          and obj.get("user", {}).get("username") == "luis"
          and obj.get("user", {}).get("role") == "owner"
          and isinstance(obj.get("user", {}).get("id"), str), f"{st} {raw!r}")
    state["owner_id"] = obj["user"]["id"] if isinstance(obj, dict) else ""
    st, h, raw = client.get("/api/v1/setup/status")
    check("setup status initialized", st == 200 and jbody(raw) == {"initialized": True}, f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/setup", {"username": "other", "password": "correct-horse-battery"})
    check("setup closed after initialization 409", st == 409 and problem_code(raw) == "already_initialized", f"{st} {raw!r}")

    # --- login ---
    st, h, raw = client.post_json("/api/v1/auth/login", {"username": "luis", "password": "wrong-password"})
    check("login wrong password 401 uniform", st == 401 and problem_code(raw) == "invalid_credentials" and "invalid username or password" in raw.decode(), f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/auth/login", {"username": "nobody", "password": "wrong-password"})
    check("login unknown user 401 uniform", st == 401 and problem_code(raw) == "invalid_credentials", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/auth/login", {"username": "luis", "password": "correct-horse-battery", "bogus": 1})
    check("login unknown field 422", st == 422 and problem_code(raw) == "validation_failed", f"{st} {raw!r}")
    st, h, raw = client.post_raw("/api/v1/auth/login", b"{not json", {"Content-Type": "application/json"})
    check("login malformed 400", st == 400 and problem_code(raw) == "malformed_request", f"{st} {raw!r}")
    st, h, raw = client.post_raw("/api/v1/auth/login", b'{"username":"luis","password":"x"}', {"Content-Type": "application/x-www-form-urlencoded"})
    check("login wrong content type 415", st == 415, f"{st}")

    st, h, raw = client.post_json("/api/v1/auth/login", {"username": "luis", "password": "correct-horse-battery"})
    obj = jbody(raw)
    set_cookie = header(h, "set-cookie")
    check("login 200 cookie + body", st == 200 and isinstance(obj, dict)
          and obj.get("user", {}).get("role") == "owner"
          and len(obj.get("csrf_token", "")) == 32
          and obj.get("expires_at", "").endswith("Z"), f"{st} {raw!r}")
    check("login Set-Cookie flags", "redspine_admin=" in set_cookie and "HttpOnly" in set_cookie
          and "SameSite=Strict" in set_cookie and "Path=/" in set_cookie
          and "Max-Age=2592000" in set_cookie and "Secure" not in set_cookie, set_cookie)
    cookie = set_cookie.split(";", 1)[0]
    csrf = obj.get("csrf_token", "") if isinstance(obj, dict) else ""
    state["cookie"] = cookie
    state["csrf"] = csrf

    # X-Forwarded-Proto https sets Secure on the cookie
    st, h, raw = client.post_json("/api/v1/auth/web-login", {"username": "luis", "password": "correct-horse-battery"},
                                  {"X-Forwarded-Proto": "https"})
    check("web-login alias + X-Forwarded-Proto Secure cookie", st == 200 and "Secure" in header(h, "set-cookie")
          and "HttpOnly" in header(h, "set-cookie"), f"{st} {header(h, 'set-cookie')}")

    # --- me / auth ---
    st, h, raw = client.get("/api/v1/auth/me")
    check("me without cookie 401", st == 401 and problem_code(raw) == "unauthenticated", f"{st} {raw!r}")
    st, h, raw = client.get("/api/v1/auth/me", {"Cookie": "redspine_admin=" + "a" * 64})
    check("me forged cookie 401", st == 401 and problem_code(raw) == "unauthenticated", f"{st}")
    st, h, raw = client.get("/api/v1/auth/me", {"Cookie": cookie})
    obj = jbody(raw)
    check("me with cookie 200", st == 200 and obj.get("auth") == "web_session"
          and obj.get("user", {}).get("username") == "luis" and obj.get("expires_at", "").endswith("Z"), f"{st} {raw!r}")

    # --- catalog ---
    st, h, raw = client.get("/api/v1/works")
    check("works GET unauthenticated 401", st == 401 and problem_code(raw) == "unauthenticated", f"{st}")
    st, h, raw = client.get("/api/v1/works", {"Cookie": cookie})
    obj = jbody(raw)
    check("works GET empty catalog", st == 200 and isinstance(obj, dict) and obj.get("items") == [] and obj.get("next_cursor") is None and isinstance(obj.get("facets"), dict) and obj["facets"].get("libraries"), f"{st} {raw!r}")

    work1 = {"title": "The Left Hand of Darkness", "authors": ["Ursula K. Le Guin"], "subtitle": "Hainish Cycle", "description": "A lone envoy on a frozen world."}
    work2 = {"title": "A Wizard of Earthsea", "authors": ["Ursula K. Le Guin", "Ada Lovelace"]}

    st, h, raw = client.post_json("/api/v1/works", work1, {"Cookie": cookie})
    check("works POST without CSRF 403", st == 403 and problem_code(raw) == "csrf_failed", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/works", work1, {"Cookie": cookie, "X-CSRF-Token": "wrong"})
    check("works POST wrong CSRF 403", st == 403 and problem_code(raw) == "csrf_failed", f"{st} {raw!r}")
    auth = {"Cookie": cookie, "X-CSRF-Token": csrf}
    st, h, raw = client.post_raw("/api/v1/works", b'{"title":"X","authors":["A"]}', {"Cookie": cookie, "X-CSRF-Token": csrf, "Content-Type": "text/plain"})
    check("works POST wrong content type 415", st == 415, f"{st}")
    st, h, raw = client.post_raw("/api/v1/works", b"{oops", {"Cookie": cookie, "X-CSRF-Token": csrf, "Content-Type": "application/json"})
    check("works POST malformed 400", st == 400 and problem_code(raw) == "malformed_request", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/works", {"title": "X", "authors": ["A"], "bogus": 1}, auth)
    check("works POST unknown field 422", st == 422 and problem_code(raw) == "validation_failed", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/works", {"title": "   ", "authors": ["A"]}, auth)
    check("works POST empty title 422", st == 422 and problem_code(raw) == "validation_failed", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/works", {"title": "X", "authors": []}, auth)
    check("works POST empty authors 422", st == 422 and problem_code(raw) == "validation_failed", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/works", {"title": "X", "authors": ["A"]}, auth)
    check("works POST small valid 201", st == 201, f"{st} {raw!r}")

    st, h, raw = client.post_json("/api/v1/works", work1, auth)
    obj = jbody(raw)
    loc1 = header(h, "location")
    check("works POST valid 201 WorkView", st == 201 and isinstance(obj, dict)
          and obj.get("title") == work1["title"]
          and obj.get("authors") == work1["authors"]
          and obj.get("revision") == 1
          and loc1 == "/api/v1/works/" + obj.get("id", ""), f"{st} {raw!r} loc={loc1}")
    state["work1_id"] = obj["id"] if isinstance(obj, dict) else ""
    state["work1_title"] = work1["title"]

    time.sleep(0.01)
    st, h, raw = client.post_json("/api/v1/works", work2, auth)
    obj2 = jbody(raw)
    check("works POST second valid 201", st == 201 and obj2.get("authors") == work2["authors"], f"{st} {raw!r}")
    state["work2_id"] = obj2.get("id", "")

    oversized = json.dumps({"title": "x", "authors": ["a"], "description": " " * 34000}).encode()
    st, h, raw = client.post_raw("/api/v1/works", oversized, {"Cookie": cookie, "X-CSRF-Token": csrf, "Content-Type": "application/json"})
    check("works POST oversized body 413 problem+json", st == 413 and header(h, "content-type") == "application/problem+json" and problem_code(raw) == "payload_too_large", f"{st} {raw!r}")

    st, h, raw = client.get("/api/v1/works?limit=2", {"Cookie": cookie})
    obj = jbody(raw)
    items = obj.get("items", []) if isinstance(obj, dict) else []
    check("works list limit=2 ordered recent first", st == 200 and len(items) == 2 and items[0]["id"] == state["work2_id"], f"{st} {raw!r}")
    check("works list includes authors", any(i.get("authors") == work2["authors"] for i in items), str(items))

    q = urllib.parse.quote("darkness")
    st, h, raw = client.get("/api/v1/works?q=" + q, {"Cookie": cookie})
    obj = jbody(raw)
    items = obj.get("items", []) if isinstance(obj, dict) else []
    check("works FTS5 search title finds work", st == 200 and any(i["id"] == state["work1_id"] and i["title"] == work1["title"] and i["authors"] == work1["authors"] for i in items), f"{st} {raw!r}")

    q = urllib.parse.quote("Lovelace")
    st, h, raw = client.get("/api/v1/works?q=" + q, {"Cookie": cookie})
    items = jbody(raw).get("items", []) if jbody(raw) else []
    check("works FTS5 search author finds work", st == 200 and any(i["id"] == state["work2_id"] for i in items), f"{st} {raw!r}")

    q = urllib.parse.quote("zzzznotfound")
    st, h, raw = client.get("/api/v1/works?q=" + q, {"Cookie": cookie})
    obj = jbody(raw)
    check("works FTS5 search miss empty", st == 200 and isinstance(obj, dict) and obj.get("items") == [] and obj.get("next_cursor") is None and isinstance(obj.get("facets"), dict), f"{st} {raw!r}")

    st, h, raw = client.get("/api/v1/works?limit=abc", {"Cookie": cookie})
    check("works invalid limit 422", st == 422, f"{st} {raw!r}")

    st, h, raw = client.get("/api/v1/works/" + state["work1_id"], {"Cookie": cookie})
    check("work get by id 200", st == 200 and jbody(raw).get("title") == work1["title"], f"{st} {raw!r}")
    st, h, raw = client.get("/api/v1/works/019b0000-0000-7000-8000-000000000000", {"Cookie": cookie})
    check("work get missing 404", st == 404 and problem_code(raw) == "not_found", f"{st} {raw!r}")

    # --- pairing + Bearer ---
    st, h, raw = client.post_json("/api/v1/devices/pairing-codes", {}, {"Cookie": cookie})
    check("pairing code POST without CSRF 403", st == 403, f"{st}")
    st, h, raw = client.post_json("/api/v1/devices/pairing-codes", {}, auth)
    obj = jbody(raw)
    code = obj.get("code", "") if isinstance(obj, dict) else ""
    check("pairing code created", st == 200 and len(code) == 8 and all(c in "ABCDEFGHJKLMNPQRSTUVWXYZ23456789" for c in code)
          and obj.get("expires_at", "").endswith("Z")
          and obj.get("qr_payload") == "redspine://pair?url=http%3A%2F%2F127.0.0.1%3A" + str(client.port) + "&code=" + code,
          f"{st} {raw!r}")
    state["pair_code_old"] = code

    st, h, raw = client.post_json("/api/v1/auth/pair", {"code": "WRONGCOD", "device": {"name": "Pixel", "platform": "android", "app_version": "0.1.0"}})
    check("pair bad code 401 invalid_pairing_code", st == 401 and problem_code(raw) == "invalid_pairing_code", f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/auth/pair", {"code": code, "device": {"name": "Pixel 9", "platform": "android", "app_version": "0.1.0", "x": 1}})
    check("pair unknown nested field 422", st == 422, f"{st} {raw!r}")
    st, h, raw = client.post_json("/api/v1/auth/pair", {"code": code, "device": {"name": "Pixel 9", "platform": "android", "app_version": "0.1.0"}})
    obj = jbody(raw)
    device_token = obj.get("token", "") if isinstance(obj, dict) else ""
    device_id = obj.get("device_id", "") if isinstance(obj, dict) else ""
    check("pair creates device token", st == 200 and device_token.startswith("sng_") and len(device_token) > 40
          and isinstance(device_id, str) and len(device_id) > 10
          and obj.get("user", {}).get("role") == "owner", f"{st} {raw!r}")
    state["device_token"] = device_token
    state["device_id"] = device_id

    st, h, raw = client.post_json("/api/v1/auth/pair", {"code": code, "device": {"name": "Other", "platform": "android", "app_version": "0.1.0"}})
    check("pair code single-use 401", st == 401 and problem_code(raw) == "invalid_pairing_code", f"{st} {raw!r}")

    st, h, raw = client.get("/api/v1/works", {"Authorization": "Bearer " + device_token})
    items = jbody(raw).get("items", []) if jbody(raw) else []
    check("Bearer works GET 200", st == 200 and len(items) == 3, f"{st} {raw!r}")
    st, h, raw = client.get("/api/v1/works", {"Authorization": "Bearer sng_bogus"})
    check("Bearer forged token 401", st == 401 and problem_code(raw) == "unauthenticated", f"{st} {raw!r}")
    st, h, raw = client.get("/api/v1/works/" + state["work1_id"], {"Authorization": "Bearer " + device_token})
    check("Bearer work get by id 200", st == 200, f"{st}")

    st, h, raw = client.get("/api/v1/devices", {"Cookie": cookie})
    obj = jbody(raw)
    devs = obj.get("items", []) if isinstance(obj, dict) else []
    check("devices list includes paired device", st == 200 and any(d.get("id") == device_id and d.get("platform") == "android"
          and d.get("name") == "Pixel 9" and d.get("revoked_at") is None for d in devs), f"{st} {raw!r}")

    # --- static admin fallback ---
    st, h, raw = client.get("/admin")
    text = raw.decode("utf-8", "replace")
    csp = header(h, "content-security-policy")
    check("admin fallback 200 html", st == 200 and header(h, "content-type").startswith("text/html")
          and "id=\"login-form\"" in text and "id=\"work-form\"" in text and "id=\"works-list\"" in text, f"{st} {raw[:200]!r}")
    check("admin CSP allows wasm host and inline styles", csp == "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; img-src 'self' data: blob: https:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'", csp)
    check("admin security headers", header(h, "x-content-type-options") == "nosniff" and header(h, "x-frame-options") == "DENY"
          and header(h, "cache-control") == "no-cache", str({k: h.get(k) for k in ("x-content-type-options", "x-frame-options", "cache-control")}))
    st, h, raw = client.get("/admin/fallback.js")
    check("admin fallback.js 200 javascript", st == 200 and header(h, "content-type").startswith("application/javascript")
          and b"/api/v1/auth/web-login" in raw and b"X-CSRF-Token" in raw, f"{st} {header(h, 'content-type')} {raw[:120]!r}")
    st, h, raw = client.get("/admin/secret.txt")
    check("admin unknown extension 404", st == 404, f"{st}")
    st, h, raw = client.get("/admin/..%2f..%2fetc%2fpasswd")
    check("admin traversal rejected", st in (400, 404), f"{st}")

    # --- logout / CSRF ---
    st, h, raw = client.post_raw("/api/v1/auth/web-logout", b"", {"Cookie": cookie})
    check("logout without CSRF 403", st == 403 and problem_code(raw) == "csrf_failed", f"{st} {raw!r}")

    if start_owned and restart is not None:
        # Restart the process against the same file DB before logging out: sessions, works,
        # setup state and device tokens must all survive.
        restart()
        # old session cookie still valid after restart
        st, h, raw = client.get("/api/v1/auth/me", {"Cookie": cookie})
        check("restart: session persists", st == 200, f"{st} {raw!r}")
        st, h, raw = client.get("/api/v1/works", {"Cookie": cookie})
        items = jbody(raw).get("items", []) if jbody(raw) else []
        check("restart: works persist and list", st == 200 and len(items) == 3 and any(i["id"] == state["work1_id"] for i in items), f"{st} {raw!r}")
        q = urllib.parse.quote("darkness")
        st, h, raw = client.get("/api/v1/works?q=" + q, {"Cookie": cookie})
        items = jbody(raw).get("items", []) if jbody(raw) else []
        check("restart: FTS5 search works after reopen", st == 200 and any(i["id"] == state["work1_id"] for i in items), f"{st} {raw!r}")
        st, h, raw = client.get("/api/v1/setup/status")
        check("restart: setup still initialized", st == 200 and jbody(raw) == {"initialized": True}, f"{st} {raw!r}")
        st, h, raw = client.get("/api/v1/works", {"Authorization": "Bearer " + device_token})
        check("restart: device Bearer token persists", st == 200, f"{st} {raw!r}")

    st, h, raw = client.post_raw("/api/v1/auth/web-logout", b"", {"Cookie": cookie, "X-CSRF-Token": csrf})
    check("logout with CSRF 204 + clearing cookie", st == 204 and "Max-Age=0" in header(h, "set-cookie"), f"{st} {header(h, 'set-cookie')!r}")
    st, h, raw = client.get("/api/v1/auth/me", {"Cookie": cookie})
    check("me after logout 401", st == 401 and problem_code(raw) == "unauthenticated", f"{st} {raw!r}")

    # login again to get a fresh session for device deletion
    st, h, raw = client.post_json("/api/v1/auth/login", {"username": "luis", "password": "correct-horse-battery"})
    obj = jbody(raw)
    cookie2 = header(h, "set-cookie").split(";", 1)[0]
    csrf2 = obj.get("csrf_token", "") if isinstance(obj, dict) else ""
    check("re-login after restart works", st == 200 and len(csrf2) == 32, f"{st} {raw!r}")

    st, h, raw = client.delete("/api/v1/devices/" + device_id, {"Cookie": cookie2})
    check("device delete without CSRF 403", st == 403, f"{st}")
    st, h, raw = client.delete("/api/v1/devices/" + device_id, {"Cookie": cookie2, "X-CSRF-Token": csrf2})
    check("device delete 204", st == 204, f"{st} {raw!r}")
    st, h, raw = client.get("/api/v1/works", {"Authorization": "Bearer " + device_token})
    check("revoked device Bearer token 401", st == 401 and problem_code(raw) == "unauthenticated", f"{st}")
    st, h, raw = client.get("/api/v1/devices", {"Cookie": cookie2})
    devs = jbody(raw).get("items", []) if jbody(raw) else []
    check("devices list shows revoked_at", st == 200 and any(d.get("id") == device_id and d.get("revoked_at") for d in devs), f"{st} {raw!r}")

    # --- unknown route / method ---
    st, h, raw = client.get("/nope")
    check("unknown route 404 problem+json", st == 404 and header(h, "content-type") == "application/problem+json"
          and problem_code(raw) == "not_found", f"{st} {header(h, 'content-type')} {raw!r}")
    st, h, raw = client.delete("/api/v1/auth/me")
    check("wrong method 405 + Allow", st == 405 and problem_code(raw) == "method_not_allowed" and header(h, "allow"), f"{st} {raw!r}")

    # --- login rate limit ---
    blocked = False
    for i in range(10):
        st, h, raw = client.post_json("/api/v1/auth/login", {"username": "ratelimit-user", "password": "wrong-password"})
        if st != 401:
            break
    st, h, raw = client.post_json("/api/v1/auth/login", {"username": "ratelimit-user", "password": "wrong-password"})
    check("login rate limit 429 after 10 failures", st == 429 and problem_code(raw) == "rate_limited" and header(h, "retry-after") == "60", f"{st} {raw!r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", default=os.environ.get("REDSPINE_BIN", os.path.join(tempfile.gettempdir(), "redspine-server")))
    ap.add_argument("--port", type=int, default=18082)
    ap.add_argument("--base-url", default="")
    args = ap.parse_args()

    if args.base_url:
        u = urllib.parse.urlparse(args.base_url)
        host = u.hostname or "127.0.0.1"
        port = u.port or 80
        client = Client(host, port)
        if not wait_ready(client):
            print("server not ready at", args.base_url)
            return 2
        run_flow(client, {}, False, None)
    else:
        if not os.path.exists(args.binary):
            print(f"missing binary {args.binary}; build with: blood build --release redspine_server.main -o {args.binary}")
            return 2
        root = tempfile.mkdtemp(prefix="redspine-live-")
        db_path = os.path.join(root, "data", "redspine.db")
        web_dir = os.path.join(root, "missing-web")
        proc = None
        try:
            proc = start_server(args.binary, args.port, db_path, web_dir)
            client = Client("127.0.0.1", args.port)
            if not wait_ready(client):
                out = stop_server(proc)
                print("server failed to start:", out)
                return 2
            state = {}

            def restart():
                nonlocal proc
                out = stop_server(proc)
                if "listening" not in out:
                    print("server log before restart:", out)
                proc = start_server(args.binary, args.port, db_path, web_dir)
                if not wait_ready(client):
                    print("server failed to restart:", stop_server(proc))
                    raise RuntimeError("restart failed")

            run_flow(client, state, True, restart)
            log = stop_server(proc)
            proc = None
            check("server log has no passwords/secrets", "correct-horse-battery" not in log and "sng_" not in log, log[:300])
        finally:
            if proc is not None:
                stop_server(proc)
            shutil.rmtree(root, ignore_errors=True)

    print(f"SUMMARY: {PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
