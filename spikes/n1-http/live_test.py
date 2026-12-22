#!/usr/bin/env python3
"""Live HTTP contract checks for the Sanguine N1 spike server (stdlib only)."""
import http.client, json, sys

HOST, PORT = "127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 18080
passed = 0
failed = 0

def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS {name}")
    else:
        failed += 1
        print(f"FAIL {name} {detail}")

def call(method, path, headers=None, body=None):
    c = http.client.HTTPConnection(HOST, PORT, timeout=10)
    h = dict(headers or {})
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else body.encode()
        if "Content-Type" not in h and "Content-Length" not in h:
            h["Content-Type"] = "application/json"
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    raw = r.read()
    hdrs = r.getheaders()
    c.close()
    return r.status, hdrs, raw

def j(raw):
    try:
        return json.loads(raw.decode())
    except Exception:
        return None

def header(hdrs, name):
    for k, v in hdrs:
        if k.lower() == name.lower():
            return v
    return None

status, hdrs, raw = call("GET", "/healthz")
check("healthz 200 + json ok", status == 200 and j(raw).get("status") == "ok", f"{status} {raw}")
check("healthz security headers", header(hdrs, "X-Content-Type-Options") == "nosniff"
      and header(hdrs, "Cache-Control") == "no-store"
      and header(hdrs, "X-Frame-Options") == "DENY"
      and header(hdrs, "X-Sanguine-Api") == "v1", str(hdrs))

status, hdrs, raw = call("GET", "/api/v1/healthz")
check("api healthz 200", status == 200, str(status))

# unauthenticated
status, hdrs, raw = call("GET", "/api/v1/auth/me")
check("me without session 401 + problem+json", status == 401 and header(hdrs, "Content-Type") == "application/problem+json" and j(raw).get("code") == "unauthenticated", f"{status} {raw}")
status, hdrs, raw = call("GET", "/api/v1/works")
check("works GET without session 401", status == 401 and j(raw).get("code") == "unauthenticated", f"{status} {raw}")

# wrong creds
status, hdrs, raw = call("POST", "/api/v1/auth/login", body=json.dumps({"username": "luis", "password": "wrong-password"}))
check("login wrong password 401 invalid_credentials", status == 401 and j(raw).get("code") == "invalid_credentials", f"{status} {raw}")

# right creds
status, hdrs, raw = call("POST", "/api/v1/auth/login", body=json.dumps({"username": "luis", "password": "correct-horse-battery-staple"}))
body = j(raw) or {}
sc = header(hdrs, "Set-Cookie") or ""
check("login right 200", status == 200 and body.get("user", {}).get("username") == "luis", f"{status} {raw}")
check("login body has csrf_token + expires_at", len(body.get("csrf_token", "")) == 32 and body.get("expires_at", "").endswith("Z"), str(body))
check("cookie HttpOnly + SameSite=Strict + Path=/ + Max-Age", "HttpOnly" in sc and "SameSite=Strict" in sc and "Path=/" in sc and "Max-Age=43200" in sc, sc)
check("cookie not Secure on plain loopback", "Secure" not in sc, sc)
cookie = sc.split(";", 1)[0]
csrf = body.get("csrf_token", "")
ch = {"Cookie": cookie}

status, hdrs, raw = call("GET", "/api/v1/auth/me", ch)
mb = j(raw) or {}
check("me with cookie 200", status == 200 and mb.get("auth") == "web_session" and mb.get("user", {}).get("role") == "owner", f"{status} {raw}")

status, hdrs, raw = call("GET", "/api/v1/works", ch)
wb = j(raw) or {}
check("works GET with cookie 200 catalog", status == 200 and len(wb.get("items", [])) >= 2 and "next_cursor" in wb, f"{status} {raw}")

payload = json.dumps({"title": "N1 Spike Book", "authors": ["Ada Lovelace"]})
status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "application/json"}, payload)
check("works POST without csrf 403 csrf_failed", status == 403 and j(raw).get("code") == "csrf_failed", f"{status} {raw}")

status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "application/json", "X-CSRF-Token": "0" * 32}, payload)
check("works POST wrong csrf 403 csrf_failed", status == 403 and j(raw).get("code") == "csrf_failed", f"{status} {raw}")

status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "application/json", "X-CSRF-Token": csrf}, payload)
cb = j(raw) or {}
check("works POST valid 201", status == 201 and cb.get("title") == "N1 Spike Book" and cb.get("revision", 0) >= 3, f"{status} {raw}")
check("works POST Location header", header(hdrs, "Location", ).startswith("/api/v1/works/"), str(hdrs))

status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "application/json", "X-CSRF-Token": csrf}, json.dumps({"title": "X", "authors": ["A"], "bogus": 1}))
check("works POST unknown field 422", status == 422 and j(raw).get("code") == "validation_failed", f"{status} {raw}")

status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "application/json", "X-CSRF-Token": csrf}, json.dumps({"title": "   ", "authors": ["A"]}))
check("works POST empty title 422 validation_failed", status == 422 and j(raw).get("code") == "validation_failed", f"{status} {raw}")

status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "application/json", "X-CSRF-Token": csrf}, "{not json")
check("works POST malformed json 400", status == 400 and j(raw).get("code") == "malformed_request", f"{status} {raw}")

status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "text/plain", "X-CSRF-Token": csrf}, payload)
check("works POST wrong content type 415", status == 415 and j(raw).get("code") == "unsupported_media_type", f"{status} {raw}")

# body size cap: >32 KiB should be refused by route buffer plan (413) before handler
big = json.dumps({"title": "x" * 40000, "authors": ["A"]})
status, hdrs, raw = call("POST", "/api/v1/works", {"Cookie": cookie, "Content-Type": "application/json", "X-CSRF-Token": csrf}, big)
check("works POST oversized body 413", status == 413, f"{status} {raw[:120]}")

status, hdrs, raw = call("GET", "/no/such/route")
check("unknown route 404 problem+json", status == 404 and j(raw).get("code") == "not_found", f"{status} {raw}")

status, hdrs, raw = call("DELETE", "/api/v1/auth/me")
check("wrong method 405 + Allow", status == 405 and j(raw).get("code") == "method_not_allowed" and header(hdrs, "Allow") is not None, f"{status} {raw}")

# logout
status, hdrs, raw = call("POST", "/api/v1/auth/web-logout", {"Cookie": cookie})
check("logout without csrf 403", status == 403 and j(raw).get("code") == "csrf_failed", f"{status} {raw}")

status, hdrs, raw = call("POST", "/api/v1/auth/web-logout", {"Cookie": cookie, "X-CSRF-Token": csrf})
sc = header(hdrs, "Set-Cookie") or ""
check("logout valid 204 + clearing cookie", status == 204 and "Max-Age=0" in sc, f"{status} {sc}")

status, hdrs, raw = call("GET", "/api/v1/auth/me", {"Cookie": cookie})
check("me after logout 401", status == 401 and j(raw).get("code") == "unauthenticated", f"{status} {raw}")

# invalid cookie
status, hdrs, raw = call("GET", "/api/v1/auth/me", {"Cookie": "sanguine_admin=" + "a" * 64})
check("me forged cookie 401", status == 401, f"{status} {raw}")

# web-login alias works too
status, hdrs, raw = call("POST", "/api/v1/auth/web-login", body=json.dumps({"username": "luis", "password": "correct-horse-battery-staple"}))
body = j(raw) or {}
check("web-login alias 200 + cookie", status == 200 and "sanguine_admin=" in (header(hdrs, "Set-Cookie") or ""), f"{status} {raw}")

print(f"\nSUMMARY: {passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
