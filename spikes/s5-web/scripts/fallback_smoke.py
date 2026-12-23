#!/usr/bin/env python3
"""HTTP smoke test for the Blood pkg/http server-rendered fallback admin.
Run from spikes/s5-web: python3 scripts/fallback_smoke.py
Requires only python3 stdlib; launches fallback/redspine-admin-fallback on a loopback port."""
import http.client, os, re, signal, subprocess, sys, time, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "fallback", "redspine-admin-fallback")
PORT = 8791

def main():
    p = subprocess.Popen([BIN, "--port", str(PORT)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    time.sleep(0.5)
    try:
        def req(method, path, body=None, headers=None):
            c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
            hdrs = dict(headers or {})
            if body is not None:
                hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
            c.request(method, path, body=body, headers=hdrs)
            r = c.getresponse(); data = r.read().decode("utf-8", "replace"); h = dict(r.getheaders()); c.close()
            return r.status, h, data
        st, h, body = req("GET", "/admin")
        print("GET /admin ->", st, "| Set-Cookie:", h.get("Set-Cookie"))
        assert st == 200 and 'name="_csrf"' in body and 'name="pass"' in body
        csp = h.get("Content-Security-Policy", "")
        assert "default-src 'self'" in csp and "script-src 'self'" in csp
        sc = h["Set-Cookie"]
        assert "HttpOnly" in sc and "SameSite=Strict" in sc and "Path=/admin" in sc
        cookie = sc.split(";")[0]
        csrf = re.search(r'name="_csrf" value="([^"]+)"', body).group(1)
        form = urllib.parse.urlencode({"_csrf": "bad", "user": "admin", "pass": "redspine"})
        st, h, body = req("POST", "/admin/login", form, {"Cookie": cookie})
        print("POST login bad CSRF ->", st); assert st == 403
        form = urllib.parse.urlencode({"_csrf": csrf, "user": "admin", "pass": "wrong"})
        st, h, body = req("POST", "/admin/login", form, {"Cookie": cookie})
        print("POST login wrong password ->", st); assert st == 401 and "Invalid username or password" in body
        form = urllib.parse.urlencode({"_csrf": csrf, "user": "admin", "pass": "redspine"})
        st, h, body = req("POST", "/admin/login", form, {"Cookie": cookie, "X-Forwarded-Proto": "https"})
        print("POST login ok (https) ->", st, "| Set-Cookie:", h.get("Set-Cookie"))
        assert st == 303 and h.get("Location") == "/admin/catalog"
        sc2 = h["Set-Cookie"]
        assert "Secure" in sc2 and "HttpOnly" in sc2 and "SameSite=Strict" in sc2
        cookie2 = sc2.split(";")[0]; assert cookie2 != cookie
        st, h, body = req("GET", "/admin/catalog")
        print("GET catalog no cookie ->", st); assert st == 303 and h.get("Location") == "/admin"
        st, h, body = req("GET", "/admin/catalog", headers={"Cookie": cookie2})
        print("GET catalog with session ->", st); assert st == 200 and "Piranesi" in body and "Signed in as admin" in body
        csrf2 = re.search(r'name="_csrf" value="([^"]+)"', body).group(1)
        form = urllib.parse.urlencode({"_csrf": "bad"})
        st, h, body = req("POST", "/admin/logout", form, {"Cookie": cookie2})
        print("POST logout bad CSRF ->", st); assert st == 403
        form = urllib.parse.urlencode({"_csrf": csrf2})
        st, h, body = req("POST", "/admin/logout", form, {"Cookie": cookie2})
        print("POST logout ok ->", st, "| Set-Cookie:", h.get("Set-Cookie"))
        assert st == 303 and h.get("Location") == "/admin" and "Max-Age=0" in h.get("Set-Cookie", "")
        st, h, body = req("GET", "/admin/catalog", headers={"Cookie": cookie2})
        print("GET catalog after logout ->", st); assert st == 303
        for path, ctype in (("/admin/admin.css", "text/css"), ("/admin/admin.js", "application/javascript"), ("/healthz", "text/plain")):
            st, h, body = req("GET", path)
            print("GET", path, "->", st, "|", h.get("Content-Type"))
            assert st == 200 and h.get("Content-Type", "").startswith(ctype)
        print("FALLBACK SMOKE OK")
    finally:
        p.send_signal(signal.SIGTERM)
        try:
            out, err = p.communicate(timeout=3)
        except Exception:
            p.kill(); out, err = p.communicate()
        print("server stdout:", out.strip())
        if err.strip(): print("server stderr:", err.strip())

if __name__ == "__main__":
    main()