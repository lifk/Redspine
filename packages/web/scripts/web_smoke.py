#!/usr/bin/env python3
"""Headless Firefox (Marionette) end-to-end smoke for the Redspine Blood Web admin.
Runs against an in-process loopback stub server (scripts/stub_server.py) serving web/ at /admin/
and the real contract API on the same origin.

Flow: setup -> auto login -> catalog with seeded books -> search "Piranesi" -> add book ->
refresh -> sign out -> sign in again. Asserts CSRF headers on POSTs, HttpOnly cookie
unreadable from JS, and cookie use on authenticated requests.
Run: python3 scripts/web_smoke.py
"""
import base64
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.dirname(os.path.abspath(__file__))
EVIDENCE = os.path.join(ROOT, "evidence")
sys.path.insert(0, SCRIPTS)
import stub_server  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def recv_msg(sock):
    buf = b""
    while b":" not in buf:
        chunk = sock.recv(1)
        if not chunk:
            raise EOFError("closed")
        buf += chunk
    n = int(buf[:-1])
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise EOFError("closed")
        data += chunk
    return json.loads(data.decode())


def send_msg(sock, obj):
    data = json.dumps(obj).encode()
    sock.sendall(str(len(data)).encode() + b":" + data)


class Marionette:
    def __init__(self, port):
        self.cid = 0
        self.s = None
        for _ in range(120):
            try:
                self.s = socket.create_connection(("127.0.0.1", port), timeout=20)
                break
            except OSError:
                time.sleep(0.2)
        if self.s is None:
            raise RuntimeError("marionette not listening")
        recv_msg(self.s)
        self.cmd("WebDriver:NewSession", {"capabilities": {}})
        try:
            self.cmd("WebDriver:SetWindowRect", {"width": 920, "height": 1040})
        except Exception:
            pass

    def cmd(self, name, params=None):
        self.cid += 1
        cid = self.cid
        send_msg(self.s, [0, cid, name, params or {}])
        while True:
            msg = recv_msg(self.s)
            if isinstance(msg, list) and msg and msg[0] == 1 and msg[1] == cid:
                if msg[2] is not None:
                    raise RuntimeError(f"{name}: {msg[2]} {str(msg[3])[:300]}")
                return msg[3] if len(msg) > 3 else None

    def val(self, r):
        return r["value"] if isinstance(r, dict) and "value" in r else r

    def find(self, css):
        r = self.val(self.cmd("WebDriver:FindElement", {"using": "css selector", "value": css}))
        return r["element-6066-11e4-a52e-4f735466cecf"]

    def type_into(self, css, text):
        self.cmd("WebDriver:ElementSendKeys", {"id": self.find(css), "text": text})

    def clear(self, css):
        self.cmd("WebDriver:ElementClear", {"id": self.find(css)})

    def rect(self, css):
        r = self.val(self.cmd("WebDriver:ExecuteScript", {
            "script": "const r = document.querySelector(arguments[0]).getBoundingClientRect(); return JSON.stringify({x:r.x+r.width/2,y:r.y+r.height/2,w:r.width,h:r.height})",
            "args": [css]}))
        return json.loads(r)

    def pointer_click(self, x, y):
        acts = {"actions": [{"type": "pointer", "id": "mouse",
                             "parameters": {"pointerType": "mouse"},
                             "actions": [
                                 {"type": "pointerMove", "duration": 10, "x": int(x), "y": int(y), "origin": "viewport"},
                                 {"type": "pointerDown", "button": 0},
                                 {"type": "pointerUp", "button": 0},
                             ]}]}
        self.cmd("WebDriver:PerformActions", acts)

    def click(self, css):
        self.cmd("WebDriver:ExecuteScript", {
            "script": "const el = document.querySelector(arguments[0]); if (el && el.scrollIntoView) el.scrollIntoView({block:'center', inline:'nearest'});",
            "args": [css]})
        r = self.rect(css)
        self.pointer_click(r["x"], r["y"])

    def state(self):
        js = """return JSON.stringify({
          status: (document.getElementById('status')||{}).textContent || '',
          errorHidden: (document.getElementById('error')||{}).hidden,
          errorText: (document.getElementById('error')||{}).textContent || '',
          controls: [...document.querySelectorAll('#access input, #access-overlay input, #access button, #access-overlay button')].map(b => (b.tagName==='INPUT'?'input:':'button:') + (b.getAttribute('aria-label')||'') + '=' + (b.value||'')),
          screenText: (document.getElementById('screen-text')||{}).textContent || '',
          cookie: document.cookie,
        })"""
        return json.loads(self.val(self.cmd("WebDriver:ExecuteScript", {"script": js, "args": []})))

    def shot(self, path):
        r = self.cmd("WebDriver:TakeScreenshot", {})
        with open(path, "wb") as f:
            f.write(base64.b64decode(self.val(r)))

    def shot_element(self, css, path):
        r = self.cmd("WebDriver:TakeScreenshot", {"id": self.find(css)})
        with open(path, "wb") as f:
            f.write(base64.b64decode(self.val(r)))


def wait_for(m, pred, desc, timeout=20.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = m.state()
        if pred(last):
            return last
        time.sleep(0.15)
    raise AssertionError(f"timeout waiting for {desc}; last state: {json.dumps(last)[:1200]}")


def control(st, prefix):
    for c in st["controls"]:
        if c.startswith(prefix):
            return c
    return None


def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    httpd, _, state = stub_server.start_stub(0, os.path.join(ROOT, "web"))
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"

    profile = os.path.join(tempfile.gettempdir(), "redspine-web-ff-profile-smoke")
    shutil.rmtree(profile, ignore_errors=True)
    os.makedirs(profile, exist_ok=True)
    marionette_port = free_port()
    with open(os.path.join(profile, "user.js"), "w") as f:
        f.write(f'user_pref("marionette.port", {marionette_port});\n')
        f.write('user_pref("browser.shell.checkDefaultBrowser", false);\n')
        f.write('user_pref("datareporting.policy.dataSubmissionEnabled", false);\n')

    ff = subprocess.Popen(
        ["firefox", "--headless", "--no-remote", "--marionette", "--profile", profile],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    log = []
    try:
        m = Marionette(marionette_port)
        m.cmd("WebDriver:Navigate", {"url": f"{base}/admin/"})

        # 1. Boot -> Setup (uninitialized)
        st = wait_for(m, lambda s: control(s, "input:Username") and control(s, "button:Create library"),
                      "setup screen")
        assert st["errorHidden"], st
        log.append(f"setup controls: {st['controls']}")
        m.shot(os.path.join(EVIDENCE, "web-setup.png"))
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "redspine-pass-123")
        m.type_into("input[aria-label='Library name']", "Luis Library")
        st = wait_for(m, lambda s: any(c == "input:Username=luis" for c in s["controls"]), "setup username typed")
        m.click("button[aria-label='Create library']")

        # 2. Setup POST -> automatic web-login -> catalog with seeded books
        st = wait_for(m, lambda s: control(s, "button:Sign out") and control(s, "button:Refresh")
                      and "The Left Hand of Darkness" in s["screenText"]
                      and "Piranesi" in s["screenText"], "catalog with seeded books", timeout=25.0)
        assert "Signed in as luis" in st["screenText"], st["screenText"]
        assert "Luis Library" in st["screenText"], st["screenText"]
        assert "redspine_admin" not in st["cookie"], st["cookie"]
        assert control(st, "input:Search catalog") is not None, st["controls"]
        assert control(st, "input:Title") is not None, st["controls"]
        assert control(st, "input:Authors") is not None, st["controls"]
        log.append(f"catalog controls: {st['controls']}")
        log.append(f"catalog screen text: {st['screenText']}")
        m.shot(os.path.join(EVIDENCE, "web-catalog.png"))

        # 3. Search
        m.type_into("input[aria-label='Search catalog']", "Piranesi")
        time.sleep(0.4)
        m.click("button[aria-label='Search']")
        st = wait_for(m, lambda s: "Piranesi" in s["screenText"]
                      and "The Left Hand of Darkness" not in s["screenText"]
                      and "Loading catalog" not in s["screenText"], "search results")
        log.append(f"search screen text: {st['screenText']}")
        m.shot(os.path.join(EVIDENCE, "web-search.png"))

        # 4. Add book via UI (authors comma-separated, optional subtitle)
        m.type_into("input[aria-label='Title']", "The Dispossessed")
        m.type_into("input[aria-label='Authors']", "Ursula K. Le Guin")
        m.type_into("input[aria-label='Subtitle']", "An Ambiguous Utopia")
        st = wait_for(m, lambda s: any(c == "input:Title=The Dispossessed" for c in s["controls"]), "add form typed")
        m.click("button[aria-label='Add book']")
        st = wait_for(m, lambda s: "The Dispossessed" in s["screenText"]
                      and "The Left Hand of Darkness" in s["screenText"]
                      and "Piranesi" in s["screenText"]
                      and "Loading catalog" not in s["screenText"], "catalog after add", timeout=25.0)
        assert any(c == "input:Title=" for c in st["controls"]), st["controls"]
        log.append(f"after add screen text: {st['screenText']}")
        m.shot(os.path.join(EVIDENCE, "web-added.png"))

        # 5. Refresh button keeps the new book visible
        m.click("button[aria-label='Refresh']")
        time.sleep(0.5)
        st = wait_for(m, lambda s: "The Dispossessed" in s["screenText"]
                      and "Loading catalog" not in s["screenText"], "refresh")
        log.append("refresh ok: 'The Dispossessed' present")

        # 6. Sign out (CSRF-protected POST /web-logout) -> login screen
        m.click("button[aria-label='Sign out']")
        st = wait_for(m, lambda s: control(s, "input:Username") and control(s, "button:Sign in")
                      and "Signed in as" not in s["screenText"], "login screen after sign out")
        log.append(f"login after logout controls: {st['controls']}")
        m.shot(os.path.join(EVIDENCE, "web-logged-out.png"))

        # 7. Wrong password shows the error and stays on the login screen
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "wrong-password")
        st = wait_for(m, lambda s: any(c == "input:Username=luis" for c in s["controls"]), "wrong login typed")
        m.click("button[aria-label='Sign in']")
        st = wait_for(m, lambda s: "Invalid username or password" in s["screenText"]
                      and control(s, "button:Sign in"), "login error state")
        log.append(f"login error state controls: {st['controls']}")
        m.shot(os.path.join(EVIDENCE, "web-login-error.png"))

        # 8. Reload with initialized=true boots directly to Login; then sign in again
        m.cmd("WebDriver:Navigate", {"url": f"{base}/admin/"})
        st = wait_for(m, lambda s: control(s, "input:Username") and control(s, "button:Sign in")
                      and not control(s, "button:Create library"), "login screen after initialized boot")
        log.append(f"initialized boot controls: {st['controls']}")
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "redspine-pass-123")
        st = wait_for(m, lambda s: any(c == "input:Username=luis" for c in s["controls"]), "login typed")
        m.click("button[aria-label='Sign in']")
        st = wait_for(m, lambda s: "The Dispossessed" in s["screenText"]
                      and "The Left Hand of Darkness" in s["screenText"]
                      and "Signed in as luis" in s["screenText"], "catalog after re-login", timeout=25.0)
        assert "redspine_admin" not in st["cookie"], st["cookie"]
        storage = m.val(m.cmd("WebDriver:ExecuteScript", {
            "script": "return JSON.stringify({local: {...localStorage}, session: {...sessionStorage}})",
            "args": []}))
        assert storage == '{"local":{},"session":{}}', storage
        log.append(f"final screen text: {st['screenText']}")
        log.append(f"web storage after login: {storage}")
        m.shot(os.path.join(EVIDENCE, "web-login-again.png"))

        # ---- server-side assertions from recorded requests ----
        reqs = state.requests
        def find_req(method, path_prefix, status=None):
            out = [r for r in reqs if r["method"] == method and r["path"].startswith(path_prefix)
                   and (status is None or r["status"] == status)]
            return out

        assert len(find_req("GET", "/api/v1/setup/status", 200)) >= 1, "boot called setup/status"
        setup_posts = find_req("POST", "/api/v1/setup", 201)
        assert len(setup_posts) == 1, setup_posts
        logins = find_req("POST", "/api/v1/auth/web-login", 200)
        assert len(logins) == 2, logins  # automatic after setup + manual login again
        bad_logins = find_req("POST", "/api/v1/auth/web-login", 401)
        assert len(bad_logins) == 1, bad_logins  # wrong password attempt
        works_gets = find_req("GET", "/api/v1/works", 200)
        assert len(works_gets) >= 3, works_gets
        assert any(r["path"] == "/api/v1/works?q=Piranesi" for r in works_gets), [r["path"] for r in works_gets]
        assert all("redspine_admin=" in r["cookie"] for r in works_gets), "authenticated GETs sent session cookie"
        create_posts = find_req("POST", "/api/v1/works", 201)
        assert len(create_posts) == 1, create_posts
        assert create_posts[0]["csrf"], "POST /works carried X-CSRF-Token"
        assert create_posts[0]["content_type"].startswith("application/json"), create_posts[0]["content_type"]
        logout_posts = find_req("POST", "/api/v1/auth/web-logout", 204)
        assert len(logout_posts) == 1, logout_posts
        assert logout_posts[0]["csrf"], "POST /web-logout carried X-CSRF-Token"
        bad_csrf = find_req("POST", "/api/v1/", 403)
        assert len(bad_csrf) == 0, f"unexpected 403 CSRF failures: {bad_csrf}"

        set_cookies = state.set_cookies
        assert len(set_cookies) >= 3, set_cookies
        login_cookies = [c for c in set_cookies if c.startswith("redspine_admin=") and "Max-Age=43200" in c]
        assert len(login_cookies) == 2, set_cookies
        for c in login_cookies:
            assert "HttpOnly" in c and "SameSite=Strict" in c and "Path=/" in c, c
        assert any("Max-Age=0" in c for c in set_cookies), set_cookies
        assert len(state.works) == 3, state.works
        assert any(w["title"] == "The Dispossessed" and w["authors"] == ["Ursula K. Le Guin"]
                   and w.get("subtitle") == "An Ambiguous Utopia" for w in state.works), state.works
        assert len(state.sessions) == 1, "one active session after re-login"

        log.append("CSRF headers: works=present, logout=present; no 403 csrf_failed")
        log.append(f"Set-Cookie headers: {set_cookies}")
        log.append("document.cookie never exposed redspine_admin (HttpOnly verified)")
        log.append("WEB SMOKE OK")
        report = "\n".join(log) + "\n"
        print(report)
        with open(os.path.join(EVIDENCE, "web-smoke.txt"), "w") as f:
            f.write(report)
    finally:
        try:
            ff.send_signal(signal.SIGTERM)
            ff.wait(timeout=5)
        except Exception:
            ff.kill()
        httpd.shutdown()


if __name__ == "__main__":
    main()
