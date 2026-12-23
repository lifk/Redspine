#!/usr/bin/env python3
"""End-to-end browser smoke: Blood Web admin wasm bundle served by the real Blood server.

Starts /tmp/opencode/sanguine-server on a fresh temp DB and drives headless Firefox via
Marionette through setup -> automatic login -> empty catalog -> add two books -> search ->
refresh -> sign out -> wrong password -> reload/login -> re-login persistence.
"""
import base64
import http.client
import io
import json
import os
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
import zipfile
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


def exec_js(m, script, args=None):
    return m.val(m.cmd("WebDriver:ExecuteScript", {"script": script, "args": args or []}))


def control_rect(m, label):
    js = """const el = [...document.querySelectorAll('#access button, #access input, #access-overlay button, #access-overlay input')].find(n => n.getAttribute('aria-label') === arguments[0]);
if (!el) return null;
const r = el.getBoundingClientRect();
const s = document.getElementById('surface').getBoundingClientRect();
return JSON.stringify({x: r.x + r.width / 2, y: r.y + r.height / 2, top: r.top, bottom: r.bottom, sTop: s.top, sBottom: s.bottom, sLeft: s.left, sRight: s.right});"""
    raw = exec_js(m, js, [label])
    return json.loads(raw) if raw else None


def wheel_delta(m, dy):
    js = """const s = document.getElementById('surface');
const r = s.getBoundingClientRect();
const e = new WheelEvent('wheel', {deltaY: arguments[0], deltaX: 0, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, bubbles: true, cancelable: true});
s.dispatchEvent(e);
return e.defaultPrevented;"""
    return bool(exec_js(m, js, [dy]))


def bring_control(m, label, direction=1, max_steps=24):
    for _ in range(max_steps):
        r = control_rect(m, label)
        if r and r["y"] > r["sTop"] + 8 and r["y"] < r["sBottom"] - 8:
            return r
        if r:
            wheel_delta(m, -180 if r["y"] <= r["sTop"] + 8 else 180)
        else:
            wheel_delta(m, direction * 180)
        time.sleep(0.16)
    raise AssertionError(f"control {label!r} not visible; rect={control_rect(m, label)}")


def wait_control(m, label, direction=1, timeout=25.0):
    deadline = time.time() + timeout
    consumed = []
    while time.time() < deadline:
        if control_rect(m, label):
            return bring_control(m, label, direction)
        consumed.append(wheel_delta(m, direction * 180))
        time.sleep(0.18)
    st = m.state()
    raise AssertionError(f"timeout waiting for control {label!r}; rect={control_rect(m, label)}; consumed={consumed[:8]}/{len(consumed)}; controls={st['controls']}; screen={st['screenText'][:400]!r}")


def wait_text(m, needle, direction=1, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = m.state()
        if needle in st["screenText"]:
            return st
        wheel_delta(m, direction * 180)
        time.sleep(0.18)
    st = m.state()
    raise AssertionError(f"timeout waiting for text {needle!r}; screen={st['screenText'][:900]!r}; controls={st['controls']}")


def click_label(m, label, direction=1):
    r = bring_control(m, label, direction)
    m.pointer_click(r["x"], r["y"])
    time.sleep(0.08)


def type_label(m, label, text, direction=1):
    bring_control(m, label, direction)
    m.type_into(f"input[aria-label='{label}']", text)


def set_file(m, name, data, mime="application/epub+zip"):
    b64 = base64.b64encode(data).decode()
    js = """const bin = atob(arguments[0]);
const bytes = new Uint8Array(bin.length);
for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
const f = new File([bytes], arguments[1], {type: arguments[2]});
const dt = new DataTransfer();
dt.items.add(f);
const inp = document.getElementById('upload-file');
inp.files = dt.files;
inp.dispatchEvent(new Event('change', {bubbles: true}));
return document.getElementById('upload-file-name').textContent;"""
    label = exec_js(m, js, [b64, name, mime])
    assert name in label, label
    return label


def make_epub(title, body, ident):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zi = zipfile.ZipInfo("mimetype")
        zi.compress_type = zipfile.ZIP_STORED
        z.writestr(zi, "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0" encoding="UTF-8"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        opf = f'''<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">urn:uuid:{ident}</dc:identifier>
    <dc:title>{title}</dc:title>
    <dc:language>en</dc:language>
    <dc:creator>Test Author</dc:creator>
  </metadata>
  <manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>
  <spine><itemref idref="ch1"/></spine>
</package>'''
        z.writestr("OEBPS/content.opf", opf)
        z.writestr("OEBPS/ch1.xhtml", f'<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title></head><body><h1>{title}</h1><p>{body}</p></body></html>')
    return buf.getvalue()


def scroll_home(m, steps=8):
    for _ in range(steps):
        if not wheel_delta(m, -420):
            break
        time.sleep(0.08)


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

        # 7. Library management: file upload via the Blood/host upload bridge.
        fixture = REPO / "spikes/s1-s2-reader/fixtures/mini.epub"
        assert fixture.is_file(), fixture
        m.click("button[aria-label='Imports']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Upload file")
                         and "No staged imports yet." in s["screenText"]
                         and "Loading imports" not in s["screenText"], "imports screen", timeout=20.0)
        label = set_file(m, "mini.epub", fixture.read_bytes(), "application/epub+zip")
        assert "mini.epub" in label and "3076" in label, label
        log.append(f"file picker selected {label!r} on Imports screen")
        m.shot(str(EVIDENCE / "real-imports-empty.png"))
        click_label(m, "Upload file", direction=-1)
        st = ws.wait_for(m, lambda s: "The Quiet River" in s["screenText"]
                         and "needs_review" in s["screenText"]
                         and "Uploaded — needs review" in s["screenText"], "mini.epub staged", timeout=30.0)
        wait_control(m, "Title", direction=1)
        st = m.state()
        assert any(c == "input:Title=The Quiet River" for c in st["controls"]), st["controls"]
        assert any(c == "input:Authors=" for c in st["controls"]), st["controls"]
        assert "epub" in st["screenText"] and "704 units" in st["screenText"], st["screenText"]
        assert "mini.epub" in st["screenText"], st["screenText"]
        m.shot(str(EVIDENCE / "real-import-uploaded.png"))
        log.append(f"upload bridge staged needs_review import; detail text={st['screenText'][:420]!r}")

        # 8. Edit authors via PATCH /imports/{id}, save, then approve as new work.
        type_label(m, "Authors", "Ursula K. Le Guin", direction=1)
        ws.wait_for(m, lambda s: any(c == "input:Authors=Ursula K. Le Guin" for c in s["controls"]), "import authors typed")
        click_label(m, "Save import", direction=1)
        st = wait_text(m, "Saved import metadata", direction=1, timeout=25.0)
        assert "Ursula K. Le Guin" in st["screenText"], st["screenText"]
        assert ws.control(st, "input:Title") is not None, st["controls"]
        log.append("import authors saved via PATCH (Saved import metadata shown)")
        click_label(m, "Approve as new work", direction=1)
        st = wait_text(m, "Approved import", direction=1, timeout=30.0)
        assert ws.control(st, "input:Title") is None, st["controls"]
        mt = re.search(r"Approved import — work ([0-9a-f-]+) · asset ([0-9a-f-]+)", st["screenText"])
        assert mt, st["screenText"]
        approved_work_id, approved_asset_id = mt.group(1), mt.group(2)
        m.shot(str(EVIDENCE / "real-import-approved.png"))
        st = wait_text(m, "Approved — the work and asset are in the catalog.", direction=1, timeout=15.0)
        log.append(f"approved new work_id={approved_work_id} asset_id={approved_asset_id}; notice={mt.group(0)!r}")

        # 9. Catalog shows the approved work; work detail fetches /works/{id} and shows asset coords.
        m.click("button[aria-label='Catalog']")
        st = ws.wait_for(m, lambda s: "The Quiet River" in s["screenText"]
                         and "Ursula K. Le Guin" in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "catalog shows approved work", timeout=25.0)
        m.shot(str(EVIDENCE / "real-catalog-after-import.png"))
        log.append(f"catalog after approve shows The Quiet River by Ursula K. Le Guin")
        click_label(m, "Details: The Quiet River", direction=1)
        st = ws.wait_for(m, lambda s: "Work details" in s["screenText"]
                         and "The Quiet River" in s["screenText"]
                         and "704 units" in s["screenText"]
                         and "epub_text_v1" in s["screenText"], "work detail", timeout=25.0)
        assert approved_asset_id in st["screenText"], st["screenText"]
        assert "epub" in st["screenText"] and "3076 bytes" in st["screenText"], st["screenText"]
        assert "mini.epub" in st["screenText"] and "Ursula K. Le Guin" in st["screenText"], st["screenText"]
        m.shot(str(EVIDENCE / "real-work-detail.png"))
        log.append(f"work detail shows approved asset {approved_asset_id} epub 3076 bytes, coord epub_text 704 units")

        # 10. Metadata lookup in Catalog Add book; candidate click fills Title/Authors.
        m.click("button[aria-label='Catalog']")
        ws.wait_for(m, lambda s: "Search catalog" in s["screenText"] and "Loading catalog" not in s["screenText"], "catalog ready for lookup")
        type_label(m, "Lookup title", "The Quiet River", direction=1)
        click_label(m, "Lookup metadata", direction=1)
        wait_control(m, "Use result 1", direction=1, timeout=35.0)
        st = m.state()
        assert "openlibrary" in st["screenText"], st["screenText"]
        assert "Use result 1" in st["screenText"], st["screenText"]
        assert "ISBN" in st["screenText"], st["screenText"]
        m.shot(str(EVIDENCE / "real-metadata-lookup.png"))
        log.append(f"metadata lookup returned OpenLibrary candidates: {[r for r in st['screenText'].split(' | ') if 'openlibrary' in r][:3]!r}")
        click_label(m, "Use result 1", direction=1)
        time.sleep(0.25)
        bring_control(m, "Title", direction=-1)
        vals = json.loads(exec_js(m, """const t = document.querySelector("input[aria-label='Title']");
const a = document.querySelector("input[aria-label='Authors']");
return JSON.stringify({title: t ? t.value : null, authors: a ? a.value : null});"""))
        assert vals["title"] and vals["title"].lower() == "the quiet river", vals
        assert vals["authors"] and ("Hubbard" in vals["authors"] or "Le Guin" in vals["authors"]), vals
        m.shot(str(EVIDENCE / "real-metadata-filled.png"))
        log.append(f"clicking Use result 1 filled Add book form: {vals!r}")

        # 11. Duplicate upload: same file bytes -> upload bridge completes as duplicate.
        m.click("button[aria-label='Imports']")
        wait_control(m, "Upload file", direction=-1, timeout=20.0)
        label = set_file(m, "mini.epub", fixture.read_bytes(), "application/epub+zip")
        assert "mini.epub" in label, label
        click_label(m, "Upload file", direction=-1)
        st = ws.wait_for(m, lambda s: "Already in library" in s["screenText"]
                         and "duplicate" in s["screenText"], "duplicate upload", timeout=30.0)
        m.shot(str(EVIDENCE / "real-import-duplicate.png"))
        log.append("duplicate upload shows 'Already in library' and a duplicate import row")

        # 12. Second distinct EPUB -> approve into existing work "The Quiet River".
        second = make_epub("Second River",
                           "A second small river runs past the mill with enough distinct words for a text model.",
                           str(uuid.uuid5(uuid.NAMESPACE_URL, "sanguine-second-river")))
        scroll_home(m)
        label = set_file(m, "second.epub", second, "application/epub+zip")
        assert "second.epub" in label, label
        click_label(m, "Upload file", direction=-1)
        st = ws.wait_for(m, lambda s: "Second River" in s["screenText"]
                         and "Uploaded — needs review" in s["screenText"], "second epub staged", timeout=30.0)
        wait_control(m, "Approve into The Quiet River", direction=1, timeout=30.0)
        click_label(m, "Approve into The Quiet River", direction=1)
        st = wait_text(m, "Approved import", direction=1, timeout=30.0)
        assert ws.control(st, "input:Title") is None, st["controls"]
        mt = re.search(r"Approved import — work ([0-9a-f-]+) · asset ([0-9a-f-]+)", st["screenText"])
        assert mt, st["screenText"]
        assert mt.group(1) == approved_work_id, (mt.group(1), approved_work_id)
        assert mt.group(2) != approved_asset_id, (mt.group(2), approved_asset_id)
        existing_asset_id = mt.group(2)
        m.shot(str(EVIDENCE / "real-import-existing-approved.png"))
        log.append(f"second EPUB approved into existing work_id={approved_work_id} as new asset_id={existing_asset_id}")

        # 13. Third EPUB -> reject, leaving existing work untouched.
        third = make_epub("Third River",
                          "A third river text used only to exercise the reject action, never added to the catalog.",
                          str(uuid.uuid5(uuid.NAMESPACE_URL, "sanguine-third-river")))
        scroll_home(m)
        label = set_file(m, "third.epub", third, "application/epub+zip")
        assert "third.epub" in label, label
        click_label(m, "Upload file", direction=-1)
        st = ws.wait_for(m, lambda s: "Third River" in s["screenText"]
                         and "Uploaded — needs review" in s["screenText"], "third epub staged", timeout=30.0)
        wait_control(m, "Reject import", direction=1, timeout=30.0)
        click_label(m, "Reject import", direction=1)
        st = wait_text(m, "Import rejected", direction=1, timeout=30.0)
        st = wait_text(m, "Rejected — no work was created.", direction=1, timeout=20.0)
        m.shot(str(EVIDENCE / "real-import-rejected.png"))
        log.append("third EPUB rejected via POST /imports/{id}/reject (204) and shown read-only rejected")

        # 14. Verify persisted real DB state from all flows.
        time.sleep(0.4)
        con = sqlite3.connect(db)
        works = con.execute("SELECT title FROM works ORDER BY title").fetchall()
        logins = con.execute("SELECT COUNT(*) FROM web_session").fetchone()[0]
        quiet_authors = [r[0] for r in con.execute("SELECT c.name FROM works w JOIN contributions con ON con.work_id = w.id JOIN contributors c ON c.id = con.contributor_id WHERE w.title = 'The Quiet River' ORDER BY con.position").fetchall()]
        assets = con.execute("SELECT a.original_filename, a.coord_total, a.format, a.state FROM assets a JOIN copies cp ON cp.id = a.copy_id JOIN editions e ON e.id = cp.edition_id JOIN works w ON w.id = e.work_id WHERE w.title = 'The Quiet River' ORDER BY a.created_at, a.id").fetchall()
        import_states = [r[0] for r in con.execute("SELECT state FROM staged_import ORDER BY created_at, id").fetchall()]
        quiet_import_work = con.execute("SELECT work_id FROM staged_import WHERE filename = 'second.epub' LIMIT 1").fetchone()
        rejected_import = con.execute("SELECT work_id, asset_id FROM staged_import WHERE filename = 'third.epub' LIMIT 1").fetchone()
        con.close()
        titles = [r[0] for r in works]
        assert titles == ["Piranesi", "The Left Hand of Darkness", "The Quiet River"], titles
        assert quiet_authors == ["Ursula K. Le Guin"], quiet_authors
        asset_map = {a[0]: a[1:] for a in assets}
        assert len(assets) == 2, assets
        assert asset_map.get("mini.epub") == (704, "epub", "ready"), asset_map
        assert asset_map.get("second.epub", (0, "", ""))[1:] == ("epub", "ready") and asset_map["second.epub"][0] > 0, asset_map
        assert sorted(import_states) == ["approved", "approved", "duplicate", "rejected"], import_states
        assert quiet_import_work and quiet_import_work[0] == approved_work_id, quiet_import_work
        assert rejected_import == (None, None), rejected_import
        log.append(f"sqlite works={titles}; web_session rows={logins}; quiet authors={quiet_authors}; assets={assets}; import states={import_states}")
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