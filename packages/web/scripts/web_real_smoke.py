#!/usr/bin/env python3
"""End-to-end browser smoke: Blood Web admin wasm bundle served by the real Blood server.

Starts /tmp/opencode/sanguine-server on a fresh temp DB and drives headless Firefox via
Marionette through setup -> automatic login -> empty catalog -> add two books -> search ->
refresh -> sign out -> wrong password -> reload/login -> re-login persistence.
"""
import http.client
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPO = ROOT.parent.parent
sys.path.insert(0, str(HERE))
import web_smoke as ws

SERVER = os.environ.get("SANGUINE_SERVER_BIN", "/tmp/opencode/sanguine-server")
EVIDENCE = ROOT / "evidence"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_health(base, timeout=15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/healthz", timeout=1) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.15)
    raise RuntimeError("server did not become healthy")


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="sanguine-web-real-")
    db = os.path.join(tmp, "sanguine.db")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env["SANGUINE_DB"] = db
    env["SANGUINE_WEB_DIR"] = str(ROOT / "web")
    srv_log = open(os.path.join(tmp, "server.log"), "wb")
    srv = subprocess.Popen([SERVER, "--port", str(port)], env=env, stdout=srv_log, stderr=subprocess.STDOUT)
    log = []
    profile = "/tmp/opencode/sanguine-web-ff-profile-real"
    shutil.rmtree(profile, ignore_errors=True)
    os.makedirs(profile, exist_ok=True)
    marionette_port = free_port()
    with open(os.path.join(profile, "user.js"), "w") as f:
        f.write(f'user_pref("marionette.port", {marionette_port});\n')
        f.write('user_pref("browser.shell.checkDefaultBrowser", false);\n')
        f.write('user_pref("datareporting.policy.dataSubmissionEnabled", false);\n')
    ff = None
    try:
        wait_health(base)
        log.append(f"server {SERVER} healthy on {base}; db={db}")
        ff = subprocess.Popen(
            ["firefox", "--headless", "--no-remote", "--marionette", "--profile", profile],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        m = ws.Marionette(marionette_port)
        m.cmd("WebDriver:Navigate", {"url": f"{base}/admin"})

        # 1. First run -> Setup screen served from real /admin bundle.
        st = ws.wait_for(m, lambda s: ws.control(s, "input:Username") and ws.control(s, "button:Create library"), "setup screen")
        assert st["errorHidden"], st
        m.shot(str(EVIDENCE / "real-setup.png"))
        log.append(f"real /admin loaded; setup controls={st['controls']}")

        # 2. Setup + automatic login -> empty catalog.
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "sanguine-pass-123")
        m.type_into("input[aria-label='Library name']", "Luis Library")
        ws.wait_for(m, lambda s: any(c == "input:Username=luis" for c in s["controls"]), "setup typed")
        m.click("button[aria-label='Create library']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Sign out") and ws.control(s, "button:Refresh")
                         and "Signed in as luis" in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "empty catalog after setup", timeout=25.0)
        assert "Luis Library" in st["screenText"], st["screenText"]
        assert "sanguine_admin" not in st["cookie"], st["cookie"]
        log.append(f"setup+auto-login OK; empty catalog text={st['screenText']!r}")
        m.shot(str(EVIDENCE / "real-empty-catalog.png"))

        # 3. Add first book through the UI (CSRF POST /api/v1/works).
        m.type_into("input[aria-label='Title']", "The Left Hand of Darkness")
        m.type_into("input[aria-label='Authors']", "Ursula K. Le Guin")
        m.type_into("input[aria-label='Subtitle']", "A Novel")
        ws.wait_for(m, lambda s: any(c == "input:Title=The Left Hand of Darkness" for c in s["controls"]), "first book typed")
        m.click("button[aria-label='Add book']")
        st = ws.wait_for(m, lambda s: "The Left Hand of Darkness" in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "first book in catalog", timeout=25.0)
        assert "Ursula K. Le Guin" in st["screenText"], st["screenText"]
        log.append(f"first book added; catalog={st['screenText']!r}")

        # 4. Add second book and search for it.
        m.type_into("input[aria-label='Title']", "Piranesi")
        m.type_into("input[aria-label='Authors']", "Susanna Clarke")
        ws.wait_for(m, lambda s: any(c == "input:Title=Piranesi" for c in s["controls"]), "second book typed")
        m.click("button[aria-label='Add book']")
        st = ws.wait_for(m, lambda s: "Piranesi" in s["screenText"]
                         and "The Left Hand of Darkness" in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "two books in catalog", timeout=25.0)
        m.shot(str(EVIDENCE / "real-catalog.png"))
        m.type_into("input[aria-label='Search catalog']", "Piranesi")
        time.sleep(0.4)
        m.click("button[aria-label='Search']")
        st = ws.wait_for(m, lambda s: "Piranesi" in s["screenText"]
                         and "The Left Hand of Darkness" not in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "search result")
        log.append(f"two books added; search Piranesi result={st['screenText']!r}")
        m.shot(str(EVIDENCE / "real-search.png"))

        # 5. Clear the search field with keyboard backspaces (fires real DOM input events),
        # then submit empty search -> both books; Refresh re-fetches both.
        m.click("input[aria-label='Search catalog']")
        m.type_into("input[aria-label='Search catalog']", "\ue003" * len("Piranesi"))
        ws.wait_for(m, lambda s: any(c == "input:Search catalog=" for c in s["controls"]), "search field cleared")
        m.click("button[aria-label='Search']")
        st = ws.wait_for(m, lambda s: "Piranesi" in s["screenText"]
                         and "The Left Hand of Darkness" in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "clear search shows both")
        log.append(f"cleared search shows both books: {st['screenText']!r}")
        m.click("button[aria-label='Refresh']")
        st = ws.wait_for(m, lambda s: "Piranesi" in s["screenText"]
                         and "The Left Hand of Darkness" in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "refresh both")
        log.append("refresh shows both books")

        # 6. Sign out -> wrong password -> reload -> login again.
        m.click("button[aria-label='Sign out']")
        st = ws.wait_for(m, lambda s: ws.control(s, "input:Username") and ws.control(s, "button:Sign in")
                         and "Signed in as" not in s["screenText"], "login after logout")
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "wrong-password")
        ws.wait_for(m, lambda s: any(c == "input:Username=luis" for c in s["controls"]), "wrong login typed")
        m.click("button[aria-label='Sign in']")
        st = ws.wait_for(m, lambda s: "Invalid username or password" in s["screenText"]
                         and ws.control(s, "button:Sign in"), "login error")
        m.shot(str(EVIDENCE / "real-login-error.png"))

        m.cmd("WebDriver:Navigate", {"url": f"{base}/admin"})
        st = ws.wait_for(m, lambda s: ws.control(s, "input:Username") and ws.control(s, "button:Sign in")
                         and not ws.control(s, "button:Create library"), "login after reload")
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "sanguine-pass-123")
        ws.wait_for(m, lambda s: any(c == "input:Username=luis" for c in s["controls"]), "re-login typed")
        m.click("button[aria-label='Sign in']")
        st = ws.wait_for(m, lambda s: "Piranesi" in s["screenText"]
                         and "The Left Hand of Darkness" in s["screenText"]
                         and "Signed in as luis" in s["screenText"], "catalog after re-login", timeout=25.0)
        assert "sanguine_admin" not in st["cookie"], st["cookie"]
        storage = m.val(m.cmd("WebDriver:ExecuteScript", {
            "script": "return JSON.stringify({local: {...localStorage}, session: {...sessionStorage}})", "args": []}))
        assert storage == '{"local":{},"session":{}}', storage
        m.shot(str(EVIDENCE / "real-login-again.png"))
        log.append(f"re-login after reload shows both books; cookie HttpOnly; web storage={storage}")

        # 7. Verify persisted real DB state.
        time.sleep(0.3)
        con = sqlite3.connect(db)
        works = con.execute("SELECT title FROM works ORDER BY title").fetchall()
        logins = con.execute("SELECT COUNT(*) FROM web_session").fetchone()[0]
        con.close()
        titles = [r[0] for r in works]
        assert titles == ["Piranesi", "The Left Hand of Darkness"], titles
        log.append(f"sqlite works={titles}; web_session rows={logins}")
        log.append("WEB REAL SMOKE OK")
        report = "\n".join(log) + "\n"
        print(report)
        (EVIDENCE / "web-real-smoke.txt").write_text(report)
    finally:
        if ff is not None:
            try:
                ff.send_signal(signal.SIGTERM)
                ff.wait(timeout=5)
            except Exception:
                ff.kill()
        srv.terminate()
        try:
            srv.wait(timeout=5)
        except Exception:
            srv.kill()
        srv_log.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()