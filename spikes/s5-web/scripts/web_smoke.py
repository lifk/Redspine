#!/usr/bin/env python3
"""Headless Firefox smoke test for the Blood pkg/ui/web wasm admin bundle.
Run from spikes/s5-web: python3 scripts/web_smoke.py
Requires: python3 (stdlib) and firefox with --marionette support (no node/selenium)."""
import base64, json, os, shutil, signal, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
EVIDENCE = os.path.join(ROOT, 'evidence')
PORT = 8765
MARIONETTE = 2828

def recv_msg(sock):
    buf = b""
    while b":" not in buf:
        chunk = sock.recv(1)
        if not chunk: raise EOFError("closed")
        buf += chunk
    n = int(buf[:-1])
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk: raise EOFError("closed")
        data += chunk
    return json.loads(data.decode())

def send_msg(sock, obj):
    data = json.dumps(obj).encode()
    sock.sendall(str(len(data)).encode() + b":" + data)

class Marionette:
    def __init__(self):
        self.cid = 0
        for _ in range(60):
            try:
                self.s = socket.create_connection(("127.0.0.1", MARIONETTE), timeout=20)
                break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("marionette not listening")
        recv_msg(self.s)
        self.cmd("WebDriver:NewSession", {"capabilities": {}})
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
    def rect(self, css):
        r = self.val(self.cmd("WebDriver:ExecuteScript", {"script": "const r = document.querySelector(arguments[0]).getBoundingClientRect(); return JSON.stringify({x:r.x+r.width/2,y:r.y+r.height/2})", "args": [css]}))
        return json.loads(r)
    def pointer_click(self, x, y):
        acts = {"actions":[{"type":"pointer","id":"mouse","parameters":{"pointerType":"mouse"},"actions":[{"type":"pointerMove","duration":10,"x":int(x),"y":int(y),"origin":"viewport"},{"type":"pointerDown","button":0},{"type":"pointerUp","button":0}]}]}
        self.cmd("WebDriver:PerformActions", acts)
    def state(self):
        js = "return JSON.stringify({status: document.getElementById('status').textContent, errorHidden: document.getElementById('error').hidden, controls: [...document.querySelectorAll('#access button, #access-overlay button, #access input, #access-overlay input')].map(b => (b.tagName==='INPUT'?'input:':'button:') + (b.getAttribute('aria-label')||'') + '=' + (b.value||'')), labelsBytes: document.getElementById('labels').toDataURL().length})"
        return json.loads(self.val(self.cmd("WebDriver:ExecuteScript", {"script": js, "args": []})))
    def shot(self, path):
        r = self.cmd("WebDriver:TakeScreenshot", {})
        with open(path, "wb") as f:
            f.write(base64.b64decode(self.val(r)))

def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    profile = os.path.join(tempfile.gettempdir(), "redspine-s5-ff-profile-smoke")
    shutil.rmtree(profile, ignore_errors=True)
    os.makedirs(profile, exist_ok=True)
    http = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT), "--bind", "127.0.0.1"], cwd=WEB, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ff = subprocess.Popen(["firefox", "--headless", "--no-remote", "--marionette", "--profile", profile], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(2.5)
        m = Marionette()
        m.cmd("WebDriver:Navigate", {"url": f"http://127.0.0.1:{PORT}/"})
        time.sleep(2.0)
        st = m.state()
        print("initial:", st)
        assert st["status"].startswith("Blood / Wasm /"), st
        assert st["controls"] == ["input:Username=", "input:Password=", "button:Sign in="], st
        assert st["labelsBytes"] > 5000, st
        m.shot(os.path.join(EVIDENCE, "web-login.png"))
        m.type_into("input[aria-label='Username']", "admin")
        m.type_into("input[aria-label='Password']", "redspine")
        time.sleep(0.3)
        r = m.rect("button[aria-label='Sign in']")
        m.pointer_click(r["x"], r["y"])
        time.sleep(0.8)
        st = m.state()
        print("after pointer Sign in:", st)
        assert st["controls"] == ["button:Sign out="], st
        m.shot(os.path.join(EVIDENCE, "web-catalog.png"))
        r = m.rect("button[aria-label='Sign out']")
        m.pointer_click(r["x"], r["y"])
        time.sleep(0.8)
        st = m.state()
        print("after pointer Sign out:", st)
        assert st["controls"] == ["input:Username=admin", "input:Password=", "button:Sign in="], st
        print("WEB SMOKE OK")
    finally:
        for p in (ff, http):
            try:
                p.send_signal(signal.SIGTERM)
                p.wait(timeout=3)
            except Exception:
                p.kill()

if __name__ == "__main__":
    main()