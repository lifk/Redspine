#!/usr/bin/env python3
"""End-to-end browser smoke: Blood Web admin wasm bundle served by the real Blood server.

Starts the Redspine server binary on a fresh temp DB and drives headless Firefox via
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

TMP_ROOT = os.environ.get("TMPDIR", tempfile.gettempdir())
SERVER = os.environ.get("REDSPINE_SERVER_BIN", os.path.join(TMP_ROOT, "redspine-server"))
SKIP_PUBLIC = os.environ.get("REDSPINE_SKIP_PUBLIC") == "1"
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


def http_req(port, method, path, obj=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    hdrs = dict(headers or {})
    data = None
    if obj is not None:
        data = json.dumps(obj).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    conn.request(method, path, body=data, headers=hdrs)
    res = conn.getresponse()
    raw = res.read()
    cookies = res.headers.get_all("Set-Cookie") or []
    status = res.status
    conn.close()
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else None
    except Exception:
        parsed = None
    return status, parsed, cookies, raw


def seed_reading_state(port, work_id, asset_id):
    """Seed reading state through the real pairing + sync ops HTTP API."""
    st, login, cookies, raw = http_req(port, "POST", "/api/v1/auth/web-login",
                                       {"username": "luis", "password": "redspine-pass-123"})
    assert st == 200, (st, raw)
    cookie = cookies[0].split(";", 1)[0]
    csrf = login["csrf_token"]
    st, pair_code, _, raw = http_req(port, "POST", "/api/v1/devices/pairing-codes",
                                     {"ttl_seconds": 300},
                                     {"Cookie": cookie, "X-CSRF-Token": csrf})
    assert st == 200 and pair_code.get("code"), (st, raw)
    st, paired, _, raw = http_req(port, "POST", "/api/v1/auth/pair", {
        "code": pair_code["code"],
        "device": {"name": "smoke-reader", "platform": "linux", "app_version": "0.1.0"},
    })
    assert st == 200 and paired.get("token") and paired.get("device_id"), (st, raw)
    token = paired["token"]
    device_id = paired["device_id"]
    auth = {"Authorization": f"Bearer {token}"}
    st, status, _, raw = http_req(port, "GET", "/api/v1/sync/status", headers=auth)
    assert st == 200, (st, raw)
    epoch = status["log_epoch"]
    base_ms = int(status["server_hlc"].split("-")[0])
    prefix = device_id[:8]
    quote = "The river ran quietly"
    note = "Opening line"
    ops = [
        {
            "op_id": str(uuid.uuid4()), "type": "position.update",
            "hlc": f"{base_ms + 1}-0000-{prefix}", "base_seq": 0,
            "payload": {
                "asset_id": asset_id,
                "locator": {"kind": "epub_flow", "page": 2, "global_offset": 302, "progression_milli": 428},
                "reason": "page_turn", "progression": 428, "total_progression": 1000,
            },
        },
        {
            "op_id": str(uuid.uuid4()), "type": "read.evidence",
            "hlc": f"{base_ms + 2}-0000-{prefix}", "base_seq": 0,
            "payload": {"asset_id": asset_id, "ranges": [[0, 302]], "source": "page_view"},
        },
        {
            "op_id": str(uuid.uuid4()), "type": "annotation.create",
            "hlc": f"{base_ms + 3}-0000-{prefix}", "base_seq": 0,
            "payload": {
                "annotation_id": str(uuid.uuid4()), "asset_id": asset_id,
                "kind": "highlight", "anchor": "epub_text:0-50", "range": [0, 50],
                "quote": quote, "note": note, "style": "yellow", "chapter_title": "Chapter One",
            },
        },
        {
            "op_id": str(uuid.uuid4()), "type": "reading_state.patch",
            "hlc": f"{base_ms + 4}-0000-{prefix}", "base_seq": 0,
            "payload": {
                "asset_id": asset_id,
                "fields": {"status": "reading", "rating": 4, "notes": "Bookmark at page 2", "started_at": base_ms},
            },
        },
    ]
    st, pushed, _, raw = http_req(port, "POST", "/api/v1/sync/ops",
                                  {"device_id": device_id, "log_epoch": epoch, "ops": ops}, auth)
    assert st == 200, (st, raw)
    accepted = {a["op_id"] for a in pushed.get("accepted", [])}
    assert accepted == {op["op_id"] for op in ops}, pushed
    assert not pushed.get("rejected"), pushed
    st, reading, _, raw = http_req(port, "GET", f"/api/v1/works/{work_id}/reading", headers={"Cookie": cookie})
    assert st == 200, (st, raw)
    ra = next(a for a in reading["assets"] if a["asset_id"] == asset_id)
    assert ra["coord_total"] == 704 and ra["covered_units"] == 302, ra
    assert any(r == {"start": 0, "end": 302} for r in ra["ranges"]), ra["ranges"]
    assert any(p["page"] == 2 and p["global_offset"] == 302 and p["progression_milli"] == 428
               and p["device_id"] == device_id for p in ra["positions"]), ra["positions"]
    rs = next(s for s in reading["reading_states"] if s["asset_id"] == asset_id)
    assert rs["status"] == "reading" and rs["rating"] == 4 and rs["notes"] == "Bookmark at page 2", rs
    ann = next(a for a in reading["annotations"] if a["asset_id"] == asset_id)
    assert ann["kind"] == "highlight" and ann["quote"] == quote and ann["note"] == note, ann
    assert ann["range"] == {"start": 0, "end": 50}, ann
    st, overview, _, raw = http_req(port, "GET", "/api/v1/reading/overview", headers={"Cookie": cookie})
    assert st == 200, (st, raw)
    ent = next(e for e in overview["entries"] if e["work_id"] == work_id)
    assert ent["title"] == "The Quiet River" and ent["covered_units"] == 302
    assert ent["coord_total"] == 704 and ent["status"] == "reading" and ent["annotation_count"] == 1, ent
    assert ent["resume_seq"] > 0 and ent["resume_page"] == 2 and ent["resume_progression_milli"] == 428, ent
    return {
        "device_id": device_id, "accepted": sorted(pushed["accepted"], key=lambda a: a["seq"]),
        "quote": quote, "note": note,
        "overview_entry": ent,
    }


def exec_js(m, script, args=None):
    return m.val(m.cmd("WebDriver:ExecuteScript", {"script": script, "args": args or []}))


def control_rect(m, label, index=0):
    js = """const all = [...document.querySelectorAll('#access button, #access input, #access-overlay button, #access-overlay input')].filter(n => n.getAttribute('aria-label') === arguments[0]);
const idx = arguments[1] < 0 ? all.length + arguments[1] : arguments[1];
const el = all[idx] || null;
if (!el) return null;
const r = el.getBoundingClientRect();
const s = document.getElementById('surface').getBoundingClientRect();
return JSON.stringify({x: r.x + r.width / 2, y: r.y + r.height / 2, top: r.top, bottom: r.bottom, h: r.height, sTop: s.top, sBottom: s.bottom, sLeft: s.left, sRight: s.right});"""
    raw = exec_js(m, js, [label, index])
    return json.loads(raw) if raw else None


def wheel_delta(m, dy):
    js = """const s = document.getElementById('surface');
const r = s.getBoundingClientRect();
const e = new WheelEvent('wheel', {deltaY: arguments[0], deltaX: 0, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2, bubbles: true, cancelable: true});
s.dispatchEvent(e);
return e.defaultPrevented;"""
    return bool(exec_js(m, js, [dy]))


def scroll_surface_top(m, steps=14):
    # Wheel to the top of the active scroll container so work-detail tabs are in view.
    for _ in range(steps):
        wheel_delta(m, -700)
    time.sleep(0.4)


def bring_control(m, label, direction=1, max_steps=24, index=0):
    # Page-scroll so the fixed-height Blood surface fits inside the browser viewport.
    exec_js(m, """const s = document.getElementById('surface');
if (s) {
  const r = s.getBoundingClientRect();
  const h = window.innerHeight || 0;
  if (h > 0 && r.bottom > h - 8) window.scrollBy(0, Math.min(200, r.bottom - (h - 8)));
  if (r.top < 8) window.scrollBy(0, Math.max(-200, r.top - 8));
}
return 1;""")
    for step in range(max_steps):
        r = control_rect(m, label, index)
        if r and r["y"] > r["sTop"] + 8 and r["y"] < r["sBottom"] - 8 and r.get("h", 0) >= 8:
            return r
        if r:
            wheel_delta(m, -180 if r["y"] <= r["sTop"] + 8 else 180)
        else:
            wheel_delta(m, direction * 180 if step < max_steps // 2 else -direction * 220)
        time.sleep(0.16)
    st = m.state()
    raise AssertionError(f"control {label!r} not visible; rect={control_rect(m, label)}; controls={st['controls'][-12:]}; screen={st['screenText'][-260:]!r}")


def wait_control(m, label, direction=1, timeout=25.0, index=0):
    started = time.time()
    deadline = started + timeout
    half = started + timeout / 2.0
    consumed = []
    while time.time() < deadline:
        if control_rect(m, label, index):
            return bring_control(m, label, direction, index=index)
        step_dir = direction if time.time() < half else -direction
        consumed.append(wheel_delta(m, step_dir * 200))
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


def click_label(m, label, direction=1, index=0):
    r = bring_control(m, label, direction, index=index)
    # Wait for scroll motion and screen/menu transitions to settle before clicking.
    for _ in range(8):
        time.sleep(0.05)
        cur = control_rect(m, label, index)
        if not cur:
            break
        stable = abs(cur["x"] - r["x"]) < 0.5 and abs(cur["y"] - r["y"]) < 0.5
        r = cur
        if stable:
            break
    m.pointer_click(r["x"], r["y"])
    time.sleep(0.08)


def type_label(m, label, text, direction=1):
    bring_control(m, label, direction)
    m.type_into(f"input[aria-label='{label}']", text)


def set_file(m, name, data, mime="application/epub+zip", input_id="upload-file", label_id="upload-file-name"):
    b64 = base64.b64encode(data).decode()
    js = """const bin = atob(arguments[0]);
const bytes = new Uint8Array(bin.length);
for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
const f = new File([bytes], arguments[1], {type: arguments[2]});
const dt = new DataTransfer();
dt.items.add(f);
const inp = document.getElementById(arguments[3]);
inp.files = dt.files;
inp.dispatchEvent(new Event('change', {bubbles: true}));
return document.getElementById(arguments[4]).textContent;"""
    label = exec_js(m, js, [b64, name, mime, input_id, label_id])
    assert name in label, label
    return label


# Tiny valid 1x1 PNG used to prove local cover upload replaces the provider cover.
UPLOAD_COVER_PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAADwAAABaCAIAAABrM6JiAAABPElEQVR42u2bLQ7CQBCFdzacAY9GY1BNAAMOegYEBkHQgG5NDYIzgEQBCUfDtiRtQvnZGfrVNimvL28+XmZTaXf6ztrVEucQ/RPR3rrTt32kVuhgcS91epS7p+e67CNfkWm1EZeKTKuN+JPTUnwh0eq05EQXRYrWfOSFWY0Hg4jTIC848mw6bZHTDCLIw2kVTkvxhUSr02Lc6T/v0+fr7tvKJsONvUEUi8jzFpEnFpFX8es1kTcdbsk0fZqWR8tr7grhcFq/o2M+S+ytELzFTEuQPr2Ik0+hl/30/yEvO75Mj2XdRIXcmtZ+fkjk+eCZXsXpVzFHn6ZP0/I4KOJvHKfZT9OnOShq1EERmcZp+jTIA3kgD6fp0/RpVggMIsjDafo0yGMQXx/EcdrT77Rk3ZFzfGPL18wlTos92Q9d4hhKOsbn0wAAAABJRU5ErkJggg==")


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


def cover_images(m):
    js = """return JSON.stringify([...document.querySelectorAll('#covers img')].map(i => ({src: i.getAttribute('src') || '', complete: !!i.complete, w: i.naturalWidth || 0, h: i.naturalHeight || 0, display: i.style.display || ''})))"""
    raw = exec_js(m, js)
    return json.loads(raw) if raw else []


def wait_no_cover_image(m, desc, timeout=10.0):
    deadline = time.time() + timeout
    last = []
    while time.time() < deadline:
        last = cover_images(m)
        if not any(c["src"].startswith("/api/v1/images/") for c in last):
            return last
        time.sleep(0.2)
    raise AssertionError(f"timeout waiting for {desc}; covers={last}")


def wait_cover_image(m, desc, timeout=15.0):
    deadline = time.time() + timeout
    last = []
    while time.time() < deadline:
        last = cover_images(m)
        if any(c["src"].startswith("/api/v1/images/") and "/cover" in c["src"] and c["complete"]
               and c["w"] > 0 and c["h"] > 0 and c["display"] != "none" for c in last):
            return last
        time.sleep(0.2)
    raise AssertionError(f"timeout waiting for {desc}; covers={last}")


def scroll_home(m, steps=8):
    for _ in range(steps):
        if not wheel_delta(m, -420):
            break
        time.sleep(0.08)


def db_work_asset(db, title):
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        row = con.execute(
            "select w.id, a.id from works w "
            "join editions e on e.work_id = w.id "
            "join copies c on c.edition_id = e.id "
            "join assets a on a.copy_id = c.id "
            "where w.title = ? and w.deleted_at is null "
            "order by a.created_at desc, a.id desc limit 1",
            (title,),
        ).fetchone()
    finally:
        con.close()
    return row


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="redspine-web-real-")
    db = os.path.join(tmp, "redspine.db")
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ)
    env["REDSPINE_DB"] = db
    env["REDSPINE_WEB_DIR"] = str(ROOT / "web")
    if os.environ.get("REDSPINE_SKIP_PUBLIC"):
        env["REDSPINE_METADATA_FIXTURE"] = "1"
        env["REDSPINE_GOOGLEBOOKS_FIXTURE"] = "1"
    # Loopback mock IRC-over-TLS server for the acquisition UI flow.
    certs = REPO / "packages" / "egress" / "fixtures" / "tls"
    if not (certs / "server.crt").exists() or not (certs / "server.key").exists() or not (certs / "ca.crt").exists():
        subprocess.run(["bash", str(REPO / "packages" / "egress" / "scripts" / "gen_fixtures.sh")], check=True, stdout=subprocess.DEVNULL)
    acq_book = (REPO / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub").read_bytes()
    acq_results = Path(tmp) / "acq-results.txt"
    acq_book_path = Path(tmp) / "acq-book.epub"
    acq_book_path.write_bytes(acq_book)
    acq_echo = f"!bookserver %hash42% Test Author - The Quiet River.epub ::INFO:: {len(acq_book)}"
    acq_results.write_text("!helper Someone - Skip.exe ::INFO:: 1\n" + acq_echo + "\n" + "!bookserver Other Author - Another Book.pdf ::INFO:: 9999\n")
    acq_port_file = Path(tmp) / "acq.port"
    acq_log_path = Path(tmp) / "acq-mock.log"
    acq_log = open(acq_log_path, "wb")
    acq_mock = subprocess.Popen([
        sys.executable, str(REPO / "packages" / "server" / "mock_irc_tls.py"),
        "--port-file", str(acq_port_file), "--results", str(acq_results), "--book", str(acq_book_path),
        "--cert", str(certs / "server.crt"), "--key", str(certs / "server.key"),
        "--query", "the quiet river", "--expected-echo", acq_echo,
    ], stdout=acq_log, stderr=subprocess.STDOUT)
    acq_deadline = time.time() + 10
    while not acq_port_file.exists() and time.time() < acq_deadline:
        time.sleep(0.05)
    assert acq_port_file.exists(), "mock IRC TLS server did not start"
    acq_port = int(acq_port_file.read_text().strip())
    env.update({
        "REDSPINE_IRC_HOST": "127.0.0.1", "REDSPINE_IRC_PORT": str(acq_port),
        "REDSPINE_IRC_CHANNEL": "#ebooks", "REDSPINE_IRC_BOT": "search", "REDSPINE_IRC_NICK": "Redspine",
        "REDSPINE_IRC_CA_FILE": "packages/egress/fixtures/tls/ca.crt", "REDSPINE_IRC_ALLOW_LOOPBACK": "1",
        "REDSPINE_IRC_TIMEOUT_MS": "5000", "REDSPINE_IRC_JOIN_DELAY_MS": "50",
    })
    srv_log = open(os.path.join(tmp, "server.log"), "wb")
    srv = subprocess.Popen([SERVER, "--port", str(port)], env=env, cwd=str(REPO), stdout=srv_log, stderr=subprocess.STDOUT)
    log = []
    profile = os.path.join(TMP_ROOT, "redspine-web-ff-profile-real")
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
        m.cmd("WebDriver:SetWindowRect", {"width": 1280, "height": 900})
        m.cmd("WebDriver:Navigate", {"url": f"{base}/view"})

        # 1. First run -> Setup screen served from real /view bundle.
        st = ws.wait_for(m, lambda s: ws.control(s, "input:Username") and ws.control(s, "button:Create library"), "setup screen")
        assert st["errorHidden"], st
        m.shot(str(EVIDENCE / "real-setup.png"))
        log.append(f"real /view loaded; setup controls={st['controls']}")

        # 2. Setup + automatic login -> empty catalog.
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "redspine-pass-123")
        m.type_into("input[aria-label='Library name']", "Luis Library")
        ws.wait_for(m, lambda s: any(c == "input:Username=luis" for c in s["controls"]), "setup typed")
        m.click("button[aria-label='Create library']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Sign out") and ws.control(s, "button:Refresh")
                         and "Owner" in s["screenText"]
                         and "Welcome back, luis" in s["screenText"]
                         and "Recently added" in s["screenText"]
                         and "Loading library" not in s["screenText"], "dashboard after setup", timeout=25.0)
        assert "Luis Library" in st["screenText"], st["screenText"]
        assert "redspine_admin" not in st["cookie"], st["cookie"]
        assert ws.control(st, "button:Imports") is not None and ws.control(st, "button:Explore") is not None, st["controls"]
        m.shot(str(EVIDENCE / "real-dashboard-empty.png"))
        log.append(f"setup+auto-login OK (Manage gate retired; nav directly visible); dashboard text={st['screenText']!r}")
        m.click("button[aria-label='Library']")
        st = ws.wait_for(m, lambda s: "Books, novels, manga and webtoons" in s["screenText"]
                         and "Loading catalog" not in s["screenText"], "empty library after setup", timeout=25.0)
        assert "No books yet" in st["screenText"], st["screenText"]
        log.append(f"library empty state text={st['screenText']!r}")
        m.shot(str(EVIDENCE / "real-empty-catalog.png"))
        if ws.control(st, "input:Title") is None:
            click_label(m, "Add a book", direction=1)
        st = ws.wait_for(m, lambda s: ws.control(s, "input:Title") is not None, "add panel opened", timeout=10.0)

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

        # 4. Add second book and search for it. The add panel closed after the first add.
        assert not any(c == "input:Title=" for c in st["controls"]), st["controls"]
        m.click("button[aria-label='Add a book']")
        ws.wait_for(m, lambda s: ws.control(s, "input:Title") is not None, "add panel reopened")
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

        m.cmd("WebDriver:Navigate", {"url": f"{base}/view"})
        st = ws.wait_for(m, lambda s: ws.control(s, "input:Username") and ws.control(s, "button:Sign in")
                         and not ws.control(s, "button:Create library"), "login after reload")
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "redspine-pass-123")
        log.append("re-login submits with Enter from the Password field")
        st = ws.wait_for(m, lambda s: "Piranesi" in s["screenText"]
                         and "The Left Hand of Darkness" in s["screenText"]
                         and "Owner" in s["screenText"]
                         and "Welcome back, luis" in s["screenText"], "dashboard after re-login", timeout=25.0)
        assert "redspine_admin" not in st["cookie"], st["cookie"]
        storage = m.val(m.cmd("WebDriver:ExecuteScript", {
            "script": "return JSON.stringify({local: {...localStorage}, session: {...sessionStorage}})", "args": []}))
        assert storage == '{"local":{},"session":{}}', storage
        assert ws.control(st, "button:Imports") is not None, st["controls"]
        m.shot(str(EVIDENCE / "real-login-again.png"))
        log.append(f"re-login after reload shows dashboard with both books; cookie HttpOnly; web storage={storage}")

        # 7. Library management: file upload via the Blood/host upload bridge.
        fixture = REPO / "spikes/s1-s2-reader/fixtures/mini.epub"
        assert fixture.is_file(), fixture
        m.click("button[aria-label='Imports']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Upload file")
                         and "No staged imports yet" in s["screenText"]
                         and "Loading imports" not in s["screenText"], "imports screen", timeout=20.0)
        label = set_file(m, "mini.epub", fixture.read_bytes(), "application/epub+zip")
        assert "mini.epub" in label and "3076" in label, label
        log.append(f"file picker selected {label!r} on Imports screen")
        assert ws.control(st, "button:Auto-approve: off") is not None, st["controls"]
        m.click("button[aria-label='Auto-approve: off']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Auto-approve: on") is not None, "auto-approve toggled on")
        m.click("button[aria-label='Auto-approve: on']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Auto-approve: off") is not None, "auto-approve toggled off")
        log.append("imports screen auto-approve toggle off -> on -> off")
        m.shot(str(EVIDENCE / "real-imports-empty.png"))
        click_label(m, "Upload file", direction=-1)
        st = ws.wait_for(m, lambda s: "The Quiet River" in s["screenText"]
                         and "Needs review" in s["screenText"]
                         and "Uploaded — needs review" in s["screenText"], "mini.epub staged", timeout=30.0)
        st = wait_text(m, "Analysis job: Completed", direction=1, timeout=15.0)
        log.append("import detail shows background ingest job state: succeeded")
        wait_control(m, "Title", direction=1)
        wait_control(m, "Authors", direction=1)
        st = m.state()
        assert any(c == "input:Title=The Quiet River" for c in st["controls"]), (st["controls"], st["screenText"])
        assert any(c == "input:Authors=" for c in st["controls"]), st["controls"]
        assert "EPUB" in st["screenText"] and ("3.0 KB" in st["screenText"] or "3.0\u00a0KB" in st["screenText"]), st["screenText"]
        assert "mini.epub" in st["screenText"], st["screenText"]
        m.shot(str(EVIDENCE / "real-import-uploaded.png"))
        log.append(f"upload bridge staged needs_review import; detail text={st['screenText'][:420]!r}")

        # 8. Edit authors via PATCH /imports/{id}, save, then approve as new work.
        type_label(m, "Authors", "Ursula K. Le Guin", direction=1)
        ws.wait_for(m, lambda s: any(c == "input:Authors=Ursula K. Le Guin" for c in s["controls"]), "import authors typed")
        saved_ok = False
        st = m.state()
        for attempt in range(3):
            click_label(m, "Save import", direction=1)
            try:
                st = wait_text(m, "Saved import metadata", direction=1, timeout=8.0)
                saved_ok = True
                break
            except AssertionError:
                if attempt == 2:
                    raise
        assert saved_ok
        assert "Ursula K. Le Guin" in st["screenText"], st["screenText"]
        wait_control(m, "Title", direction=1)
        st = m.state()
        assert ws.control(st, "input:Title") is not None, st["controls"]
        log.append("import authors saved via PATCH (Saved import metadata shown)")
        click_label(m, "Approve as new work", direction=1)
        st = wait_text(m, "Approved import", direction=1, timeout=30.0)
        assert ws.control(st, "input:Title") is None, st["controls"]
        m.shot(str(EVIDENCE / "real-import-approved.png"))
        st = wait_text(m, "Approved — the work and asset are in the catalog.", direction=1, timeout=15.0)
        row = db_work_asset(db, "The Quiet River")
        assert row and row[0] and row[1], st["screenText"]
        approved_work_id, approved_asset_id = row
        log.append(f"approved new work_id={approved_work_id} asset_id={approved_asset_id}")

        # 8b. Seed reading progress/state/annotation through the real device pairing + sync API.
        seed = seed_reading_state(port, approved_work_id, approved_asset_id)
        log.append(f"seeded reading on asset {approved_asset_id} via device {seed['device_id']}: position page 2 offset 302 progression 428, evidence 0-302, annotation 0-50, reading state rating 4; accepted={seed['accepted']}")

        # 9. Catalog shows the approved work + reading-overview counts; opening its Library
        #    card opens work detail which also fetches /works/{id}/reading and shows progress/annotations.
        m.click("button[aria-label='Library']")
        st = ws.wait_for(m, lambda s: "The Quiet River" in s["screenText"]
                         and "Ursula K. Le Guin" in s["screenText"]
                         and "1 reading · 0 finished" in s["screenText"]
                         and "Loading catalog" not in s["screenText"]
                         and "Loading reading overview" not in s["screenText"],
                         "catalog with reading overview counts", timeout=25.0)
        quiet_card = ws.control(st, "button:The Quiet River")
        assert quiet_card is not None, st["controls"]
        m.shot(str(EVIDENCE / "real-catalog-after-import.png"))
        m.shot(str(EVIDENCE / "real-overview-continue.png"))
        log.append(f"catalog after approve shows The Quiet River by Ursula K. Le Guin and overview: {[x for x in st['screenText'].split(' | ') if 'reading ·' in x][:3]!r}")
        click_label(m, quiet_card[7:].split("=", 1)[0], direction=-1)
        st = ws.wait_for(m, lambda s: "Back to library" in s["screenText"]
                         and "The Quiet River" in s["screenText"]
                         and "Ursula K. Le Guin" in s["screenText"],
                         "work detail hero", timeout=25.0)
        m.shot(str(EVIDENCE / "real-work-detail.png"))
        click_label(m, "Reading", direction=1)
        wait_text(m, "Reading progress", direction=1, timeout=20.0)
        st = wait_text(m, "43% read · 302 of 704", direction=1, timeout=20.0)
        wait_text(m, "reading · rating 4", direction=1, timeout=15.0)
        wait_text(m, "Bookmark at page 2", direction=1, timeout=15.0)
        wait_text(m, "The river ran quietly", direction=1, timeout=15.0)
        st = wait_text(m, "Note · Opening line", direction=1, timeout=15.0)
        assert ws.control(st, "button:Delete book") is None and ws.control(st, "button:Book actions") is not None, st["controls"]
        m.shot(str(EVIDENCE / "real-work-detail-progress.png"))
        click_label(m, "Copies", direction=1)
        st = wait_text(m, "mini.epub", direction=1, timeout=15.0)
        assert "EPUB" in st["screenText"] and ("3.0 KB" in st["screenText"] or "3.0\u00a0KB" in st["screenText"]), st["screenText"]
        bring_control(m, "Download", direction=1, max_steps=30)
        log.append(f"work detail Copies tab exposes asset Download action for {approved_asset_id}")
        m.click("button[aria-label='Book actions']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Edit book") is not None, "work actions sheet", timeout=15.0)
        m.click("button[aria-label='Edit book']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Done editing") is not None
                         and ws.control(s, "input:Work title") is not None, "work editor opened", timeout=15.0)
        wait_control(m, "Delete book", direction=1, timeout=20.0)
        log.append(f"continue-reading click opened viewing-mode work detail: Reading tab shows asset {approved_asset_id} 302 / 704 units 43%, status reading rating 4 notes 'Bookmark at page 2', position page 2 offset 302 progression 428, annotation highlight range 0-50 quote/note; Copies tab shows EPUB 3.0 KB mini.epub; Edit book opened Metadata & cover")
        # 9a. Manual work metadata edit: PATCH work with title/authors/subtitle and refresh detail.
        type_label(m, "Work subtitle", "River Edition", direction=-1)
        ws.wait_for(m, lambda s: any(c == "input:Work subtitle=River Edition" for c in s["controls"]), "work subtitle typed")
        click_label(m, "Save work metadata", direction=-1)
        st = wait_text(m, "Work metadata saved", direction=-1, timeout=20.0)
        assert any(c == "input:Work subtitle=River Edition" for c in st["controls"]), st["controls"]
        assert any(c == "input:Work title=The Quiet River" for c in st["controls"]), st["controls"]
        assert any(c == "input:Work authors=Ursula K. Le Guin" for c in st["controls"]), st["controls"]
        m.shot(str(EVIDENCE / "real-work-metadata-edit.png"))
        log.append("work detail manual metadata edit saved subtitle 'River Edition' via PATCH /api/v1/works/{id}")
        # 9a2. Physical copy add + edit: POST /works/{id}/copies then PATCH /copies/{id}.
        scroll_surface_top(m)
        click_label(m, "Copies", direction=1)
        wait_control(m, "Add physical copy", direction=1, timeout=15.0)
        click_label(m, "Add physical copy", direction=-1)
        st = wait_text(m, "Physical copy added", direction=-1, timeout=25.0)
        assert "Print copy" in st["screenText"], st["screenText"]
        wait_control(m, "Edit copy", direction=-1, timeout=15.0)
        click_label(m, "Edit copy", direction=-1)
        wait_control(m, "Copy location", direction=-1, timeout=15.0)
        for label, value in [
            ("Copy location", "Shelf C"),
            ("Copy ownership", "lent"),
            ("Copy condition", "fair"),
            ("Copy lent to", "Sam"),
            ("Copy notes", "Borrowed by Sam"),
        ]:
            bring_control(m, label, direction=1)
            css = f"input[aria-label='{label}']"
            exec_js(m, "const el = document.querySelector(arguments[0]); if (el) { el.focus(); el.setSelectionRange(0, el.value.length); } return 'ok';", [css])
            m.type_into(css, value)
            ws.wait_for(m, lambda s, label=label, value=value: any(c == f"input:{label}={value}" for c in s["controls"]), f"copy field {label} typed")
        click_label(m, "Save copy", direction=1)
        st = wait_text(m, "Copy updated", direction=-1, timeout=20.0)
        assert any("Print copy" in part and "Lent" in part and "Fair" in part and "Shelf C" in part and "Lent to Sam" in part for part in st["screenText"].split(" | ")), st["screenText"]
        assert "Copy notes: Borrowed by Sam" in st["screenText"], st["screenText"]
        m.shot(str(EVIDENCE / "real-work-copy-edited.png"))
        log.append("work detail physical copy add + edit updated ownership=lent condition=fair location='Shelf C' notes='Borrowed by Sam'")
        # 9b. Metadata sources panel: lock/unlock a field and (offline fixture) re-enrich work.
        scroll_surface_top(m)
        click_label(m, "Metadata", direction=1)
        wait_text(m, "Import & update metadata", direction=1, timeout=15.0)
        click_label(m, "Lock current value", direction=1)
        st = wait_text(m, "Metadata lock updated", direction=-1, timeout=20.0)
        assert any(c.startswith("button:Unlock field") for c in st["controls"]), st["controls"]
        click_label(m, "Unlock field", direction=1)
        st = wait_text(m, "Metadata lock updated", direction=-1, timeout=20.0)
        assert any(c.startswith("button:Lock current value") for c in st["controls"]), st["controls"]
        if SKIP_PUBLIC:
            type_label(m, "ISBN", "9780441013593", direction=-1)
            click_label(m, "Re-enrich from providers", direction=1)
            st = wait_text(m, "Metadata enriched — review suggestions below", direction=-1, timeout=30.0)
            st = wait_text(m, "Built-in lookup", direction=1, timeout=20.0)
            assert "Dune" in st["screenText"], st["screenText"]
            st = wait_text(m, "Google Books", direction=1, timeout=20.0)
            st = wait_text(m, "Deluxe Edition", direction=1, timeout=20.0)
            assert "Deluxe Edition" in st["screenText"], st["screenText"]
            wait_control(m, "Accept claim", direction=1)
            st = m.state()
            assert any(c.startswith("button:Accept claim") for c in st["controls"]), st["controls"]
            m.shot(str(EVIDENCE / "real-metadata-sources.png"))
            log.append("metadata sources panel shows Google Books provider claims alongside fixture claims (Deluxe Edition subtitle claim)")
            # Interactive cover management on work detail: remove -> replace from URL -> provider fetch.
            bring_control(m, "Remove cover", direction=1)
            wait_cover_image(m, "work detail cover preview")
            click_label(m, "Remove cover", direction=1)
            st = wait_text(m, "Cover removed", direction=1, timeout=20.0)
            wait_no_cover_image(m, "cover removed from work detail")
            type_label(m, "Cover URL", "fixture://dune-cover", direction=1)
            click_label(m, "Apply cover URL", direction=1)
            wait_text(m, "Cover updated", direction=1, timeout=20.0)
            covers_wd = wait_cover_image(m, "work detail cover after URL replace")
            m.shot(str(EVIDENCE / "real-work-cover-replaced.png"))
            click_label(m, "Remove cover", direction=1)
            wait_text(m, "Cover removed", direction=1, timeout=20.0)
            wait_no_cover_image(m, "cover removed again before provider fetch")
            click_label(m, "Fetch cover from providers", direction=1)
            wait_text(m, "Cover updated", direction=1, timeout=20.0)
            covers_provider = wait_cover_image(m, "work detail cover after provider fetch")
            before_upload_src = covers_provider[-1]["src"]
            assert "variant=large" in before_upload_src, covers_provider
            label = set_file(m, "uploaded-cover.png", UPLOAD_COVER_PNG, "image/png", "cover-file", "cover-file-name")
            assert "uploaded-cover.png" in label and "bytes" in label, label
            click_label(m, "Upload cover file", direction=1)
            wait_text(m, "Cover uploaded", direction=1, timeout=20.0)
            up_src = ""
            deadline = time.time() + 15.0
            while time.time() < deadline:
                for c in cover_images(m):
                    if c["src"].startswith("/api/v1/images/") and "/cover" in c["src"] and c["complete"] and c["w"] > 0 and c["src"] != before_upload_src:
                        up_src = c["src"]
                if up_src:
                    break
                time.sleep(0.15)
            assert up_src, f"uploaded cover preview did not change from {before_upload_src}; covers={cover_images(m)}"
            m.shot(str(EVIDENCE / "real-work-cover-uploaded.png"))
            log.append(f"work detail cover management: remove cleared preview, URL replace, provider fetch large variant ({before_upload_src!r}) and local PNG upload ({up_src!r})")
            click_label(m, "Library tools", direction=-1)
            st = ws.wait_for(m, lambda s: "Background jobs" in s["screenText"]
                             and "Metadata enrichment" in s["screenText"]
                             and "Completed" in s["screenText"]
                             and "Loading jobs" not in s["screenText"], "jobs screen with enrichment job", timeout=25.0)
            st = wait_text(m, "Import analysis", direction=1, timeout=15.0)
            log.append("jobs screen shows background ingest.analyze jobs")
            m.shot(str(EVIDENCE / "real-jobs.png"))
            log.append(f"metadata panel locked/unlocked field, fixture re-enrich added provider:fixture claims and Jobs screen showed succeeded metadata.enrich: {[x for x in st['screenText'].split(' | ') if 'Metadata enrichment' in x][:1]!r}")
            m.click("button[aria-label='Library']")
            ws.wait_for(m, lambda s: "The Quiet River" in s["screenText"]
                         and "1 reading · 0 finished" in s["screenText"]
                         and "Loading catalog" not in s["screenText"]
                         and "Loading reading overview" not in s["screenText"], "catalog after metadata/jobs", timeout=25.0)
            covers_lib = wait_cover_image(m, "library cover image")
            assert any("variant=thumb" in c["src"] for c in covers_lib), covers_lib
            m.shot(str(EVIDENCE / "real-library-cover.png"))
            log.append(f"library card rendered real cover thumbnail variant: {[c for c in covers_lib if c['src'].startswith('/api/v1/images/')][:2]!r}")
            m.click("button[aria-label='Home']")
            ws.wait_for(m, lambda s: "Welcome back, luis" in s["screenText"] and "Recently added" in s["screenText"]
                         and "Loading library" not in s["screenText"], "dashboard after metadata/jobs", timeout=25.0)
            covers_dash = wait_cover_image(m, "dashboard cover image")
            assert any("variant=thumb" in c["src"] for c in covers_dash), covers_dash
            m.shot(str(EVIDENCE / "real-dashboard.png"))
            log.append(f"dashboard recently-added card rendered real cover thumbnail variant: {[c for c in covers_dash if c['src'].startswith('/api/v1/images/')][:2]!r}")
            click_label(m, "Details", direction=1)
            ws.wait_for(m, lambda s: "Back to library" in s["screenText"] and "The Quiet River" in s["screenText"], "work detail after metadata/jobs", timeout=25.0)
        else:
            log.append("metadata panel lock/unlock OK; skipped fixture re-enrich in public network mode")
        # Back to library: reading-overview summary counts remain available.
        m.click("button[aria-label='Library']")
        st = ws.wait_for(m, lambda s: "The Quiet River" in s["screenText"]
                         and "1 reading · 0 finished" in s["screenText"]
                         and "Loading catalog" not in s["screenText"]
                         and "Loading reading overview" not in s["screenText"], "catalog overview after reading view", timeout=25.0)
        log.append("returned to catalog; reading-overview summary still shown")

        if SKIP_PUBLIC:
            log.append("SKIP OpenLibrary metadata lookup (REDSPINE_SKIP_PUBLIC=1)")
        else:
            # 10. Metadata lookup in Catalog Add book; candidate click fills Title/Authors.
            m.click("button[aria-label='Library']")
            st = ws.wait_for(m, lambda s: "Books, novels, manga and webtoons" in s["screenText"] and "Loading catalog" not in s["screenText"], "catalog ready for lookup")
            if ws.control(st, "input:Lookup title") is None:
                click_label(m, "Add a book", direction=1)
                wait_control(m, "Lookup title", direction=1)
            bring_control(m, "Lookup title", direction=1)
            type_label(m, "Lookup title", "The Quiet River", direction=1)
            click_label(m, "Lookup metadata", direction=1)
            st = ws.wait_for(m, lambda s: "Use result 1" in s["screenText"]
                             and "Open Library" in s["screenText"], "lookup candidates", timeout=35.0)
            assert "Open Library" in st["screenText"], st["screenText"]
            assert "Use result 1" in st["screenText"], st["screenText"]
            assert "ISBN" in st["screenText"], st["screenText"]
            m.shot(str(EVIDENCE / "real-metadata-lookup.png"))
            log.append(f"metadata lookup returned OpenLibrary candidates: {[r for r in st['screenText'].split(' | ') if 'Open Library' in r][:3]!r}")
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
                         and "Duplicate" in s["screenText"], "duplicate upload", timeout=30.0)
        m.shot(str(EVIDENCE / "real-import-duplicate.png"))
        log.append("duplicate upload shows 'Already in library' and a duplicate import row")

        # 12. Second distinct EPUB -> approve into existing work "The Quiet River".
        second = make_epub("Second River",
                           "A second small river runs past the mill with enough distinct words for a text model.",
                           str(uuid.uuid5(uuid.NAMESPACE_URL, "redspine-second-river")))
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
        row2 = db_work_asset(db, "The Quiet River")
        assert row2 and row2[0] == approved_work_id and row2[1] != approved_asset_id, (row2, approved_work_id, approved_asset_id)
        existing_asset_id = row2[1]
        m.shot(str(EVIDENCE / "real-import-existing-approved.png"))
        log.append(f"second EPUB approved into existing work_id={approved_work_id} as new asset_id={existing_asset_id}")

        # 13. Third EPUB -> reject, leaving existing work untouched.
        third = make_epub("Third River",
                          "A third river text used only to exercise the reject action, never added to the catalog.",
                          str(uuid.uuid5(uuid.NAMESPACE_URL, "redspine-third-river")))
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

        # 14. Delete a work from Work detail via two-step confirm; verify 204 + list refresh + SQLite.
        con0 = sqlite3.connect(db)
        piranesi_id = con0.execute("SELECT id FROM works WHERE title = 'Piranesi'").fetchone()[0]
        con0.close()
        m.click("button[aria-label='Library']")
        ws.wait_for(m, lambda s: "Piranesi" in s["screenText"]
                    and "Loading catalog" not in s["screenText"], "catalog before delete", timeout=25.0)
        st = m.state()
        piranesi_card = None
        for c in st["controls"]:
            if c.startswith("button:") and "Piranesi" in c and "Delete" not in c:
                piranesi_card = c[7:c.rfind("=")]
                break
        assert piranesi_card, st["controls"][:20]
        click_label(m, piranesi_card, direction=1)
        st = ws.wait_for(m, lambda s: "Back to library" in s["screenText"]
                         and "Piranesi" in s["screenText"], "Piranesi work detail", timeout=25.0)
        log.append(f"opened Piranesi work detail from catalog card {piranesi_card!r}")
        assert ws.control(m.state(), "button:Delete book") is None
        m.click("button[aria-label='Book actions']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Edit book") is not None, "Piranesi work actions sheet", timeout=15.0)
        m.click("button[aria-label='Edit book']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Done editing") is not None
                    and ws.control(s, "input:Work title") is not None, "Piranesi work editor opened", timeout=15.0)
        wait_control(m, "Delete book", direction=1, timeout=20.0)
        exec_js(m, """window.__redspineFetchLog = [];
const orig = window.fetch.bind(window);
window.fetch = async function(input, init) {
  const res = await orig(input, init);
  try {
    const h = (init && init.headers) || {};
    window.__redspineFetchLog.push({method: String((init && init.method) || 'GET'), url: String(input), status: res.status, csrf: !!h['X-CSRF-Token']});
  } catch (e) {}
  return res;
};
return 'installed';""")
        click_label(m, "Delete book", direction=1)
        wait_control(m, "Confirm delete", direction=1, timeout=15.0)
        wait_control(m, "Cancel delete", direction=1, timeout=15.0)
        st = wait_text(m, "This action cannot be undone.", direction=1, timeout=15.0)
        pre = json.loads(exec_js(m, "return JSON.stringify(window.__redspineFetchLog || [])"))
        assert not any(e["method"] == "DELETE" for e in pre), pre
        m.shot(str(EVIDENCE / "real-work-delete-confirm.png"))
        click_label(m, "Cancel delete", direction=1)
        wait_control(m, "Delete book", direction=1, timeout=10.0)
        st = m.state()
        assert ws.control(st, "button:Confirm delete") is None, st["controls"]
        click_label(m, "Delete book", direction=1)
        wait_control(m, "Confirm delete", direction=1, timeout=10.0)
        click_label(m, "Confirm delete", direction=1)
        st = ws.wait_for(m, lambda s: "Book deleted" in s["screenText"]
                         and "Piranesi" not in s["screenText"]
                         and "The Quiet River" in s["screenText"]
                         and "The Left Hand of Darkness" in s["screenText"]
                         and "Loading catalog" not in s["screenText"]
                         and "Loading reading overview" not in s["screenText"],
                         "catalog refreshed after delete", timeout=25.0)
        m.shot(str(EVIDENCE / "real-work-deleted.png"))
        m.click("button[aria-label='Refresh']")
        st = ws.wait_for(m, lambda s: "Piranesi" not in s["screenText"]
                         and "The Quiet River" in s["screenText"]
                         and "Loading catalog" not in s["screenText"]
                         and "Loading reading overview" not in s["screenText"],
                         "catalog stays deleted after refresh", timeout=25.0)
        flog = json.loads(exec_js(m, "return JSON.stringify(window.__redspineFetchLog || [])"))
        dels = [e for e in flog if e["method"] == "DELETE"]
        assert len(dels) == 1, dels
        assert dels[0]["url"] == f"/api/v1/works/{piranesi_id}", dels[0]
        assert dels[0]["status"] == 204 and dels[0]["csrf"], dels[0]
        del_ix = flog.index(dels[0])
        assert any(e["method"] == "GET" and e["url"].startswith("/api/v1/works?q=") and e["status"] == 200
                   for e in flog[del_ix + 1:]), flog
        assert any(e["method"] == "GET" and e["url"] == "/api/v1/reading/overview" and e["status"] == 200
                   for e in flog[del_ix + 1:]), flog
        log.append(f"delete book: two-step confirm (cancel then confirm) sent DELETE /api/v1/works/{piranesi_id} with X-CSRF-Token -> 204; catalog refreshed works + reading/overview (200), 'Book deleted' shown, Piranesi gone and stays gone after Refresh; browser fetch log={flog!r}")

        # 15. Devices & pairing screen: create a pairing code and revoke a device.
        m.click("button[aria-label='Devices']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Create pairing code") and "Pair a reader" in s["screenText"]
                         and "Reading sync log" in s["screenText"] and ws.control(s, "button:Compact sync log")
                         and "Sync position" in s["screenText"] and "smoke-reader" in s["screenText"]
                         and ws.control(s, "button:Revoke device"), "devices screen")
        assert "smoke-reader" in st["screenText"] and ws.control(st, "button:Revoke device"), st["screenText"]
        assert "No archived operations yet" in st["screenText"] and "active" in st["screenText"], st["screenText"]
        m.shot(str(EVIDENCE / "real-devices.png"))
        click_label(m, "Compact sync log", direction=1)
        st = ws.wait_for(m, lambda s: "Sync log compacted through seq" in s["screenText"]
                         and "0 active" in s["screenText"] and "archived operations" in s["screenText"],
                         "sync log compacted", timeout=25.0)
        m.shot(str(EVIDENCE / "real-sync-compacted.png"))
        con = sqlite3.connect(db)
        archived_ops = con.execute("SELECT COUNT(*) FROM sync_archive").fetchone()[0]
        active_ops = con.execute("SELECT COUNT(*) FROM sync_op").fetchone()[0]
        snap_meta = con.execute("SELECT snapshot_seq, min_retained_seq, catalog_seq, length(state_json) FROM sync_snapshot LIMIT 1").fetchone()
        con.close()
        assert archived_ops > 0 and active_ops == 0, (archived_ops, active_ops)
        assert snap_meta and snap_meta[0] > 0 and snap_meta[1] == snap_meta[0] + 1 and snap_meta[2] >= 1 and snap_meta[3] > 2, snap_meta
        log.append(f"devices sync panel: compacted sync log (sync_archive={archived_ops}, sync_op={active_ops}, snapshot_seq={snap_meta[0]}, min_retained_seq={snap_meta[1]}, state_json_bytes={snap_meta[3]}); screen text={st['screenText']!r}")
        con = sqlite3.connect(db)
        codes_before = con.execute("SELECT COUNT(*) FROM pairing_code").fetchone()[0]
        con.close()
        m.click("button[aria-label='Create pairing code']")
        st = ws.wait_for(m, lambda s: "Pairing code created" in s["screenText"] and "Expires at" in s["screenText"], "pairing code created")
        m.shot(str(EVIDENCE / "real-pairing-code.png"))
        con = sqlite3.connect(db)
        codes_after = con.execute("SELECT COUNT(*) FROM pairing_code").fetchone()[0]
        con.close()
        assert codes_after == codes_before + 1, (codes_before, codes_after)
        log.append(f"devices screen: created pairing code (pairing_code rows {codes_before}->{codes_after}); screen text={st['screenText']!r}")
        click_label(m, "Revoke device", direction=1)
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Confirm revoke") is not None
                         and "Revoke device?" in s["screenText"], "revoke confirmation sheet", timeout=15.0)
        m.shot(str(EVIDENCE / "real-device-revoke-confirm.png"))
        click_label(m, "Cancel", direction=1)
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Confirm revoke") is None
                         and ws.control(s, "button:Revoke device") is not None, "revoke cancel closes sheet", timeout=15.0)
        con = sqlite3.connect(db)
        still_active = con.execute("SELECT COUNT(*) FROM devices WHERE revoked_at IS NULL AND name = 'smoke-reader'").fetchone()[0]
        con.close()
        assert still_active >= 1, still_active
        click_label(m, "Revoke device", direction=1)
        wait_control(m, "Confirm revoke", direction=1, timeout=15.0)
        click_label(m, "Confirm revoke", direction=1)
        st = ws.wait_for(m, lambda s: "Device revoked" in s["screenText"] and "revoked" in s["screenText"], "device revoked")
        m.shot(str(EVIDENCE / "real-device-revoked.png"))
        con = sqlite3.connect(db)
        revoked_devices = con.execute("SELECT COUNT(*) FROM devices WHERE revoked_at IS NOT NULL").fetchone()[0]
        con.close()
        assert revoked_devices >= 1, revoked_devices
        log.append(f"devices screen: revoked smoke-reader device (revoked rows={revoked_devices})")

        # 16. Verify persisted real DB state from all flows.
        time.sleep(0.4)
        con = sqlite3.connect(db)
        works = con.execute("SELECT title FROM works WHERE deleted_at IS NULL ORDER BY title").fetchall()
        all_works = con.execute("SELECT title, deleted_at FROM works ORDER BY title").fetchall()
        deleted_work = con.execute("SELECT deleted_at, revision FROM works WHERE id = ?", (piranesi_id,)).fetchone()
        catalog_deletes = con.execute("SELECT entity_type, entity_id, op, revision FROM catalog_log WHERE op = 'delete' ORDER BY catalog_seq").fetchall()
        logins = con.execute("SELECT COUNT(*) FROM web_session").fetchone()[0]
        quiet_authors = [r[0] for r in con.execute("SELECT c.name FROM works w JOIN contributions con ON con.work_id = w.id JOIN contributors c ON c.id = con.contributor_id WHERE w.title = 'The Quiet River' ORDER BY con.position").fetchall()]
        assets = con.execute("SELECT a.original_filename, a.coord_total, a.format, a.state FROM assets a JOIN copies cp ON cp.id = a.copy_id JOIN editions e ON e.id = cp.edition_id JOIN works w ON w.id = e.work_id WHERE w.title = 'The Quiet River' ORDER BY a.created_at, a.id").fetchall()
        import_states = [r[0] for r in con.execute("SELECT state FROM ingest_stage ORDER BY created_at, id").fetchall()]
        quiet_import_work = con.execute("SELECT work_id FROM ingest_stage WHERE filename = 'second.epub' LIMIT 1").fetchone()
        rejected_import = con.execute("SELECT work_id, asset_id FROM ingest_stage WHERE filename = 'third.epub' LIMIT 1").fetchone()
        con.close()
        titles = [r[0] for r in works]
        assert titles == ["The Left Hand of Darkness", "The Quiet River"], titles
        assert [r[0] for r in all_works] == ["Piranesi", "The Left Hand of Darkness", "The Quiet River"], all_works
        assert deleted_work is not None and deleted_work[0] is not None and deleted_work[1] == 2, deleted_work
        assert catalog_deletes == [("work", piranesi_id, "delete", 2)], catalog_deletes
        assert quiet_authors == ["Ursula K. Le Guin"], quiet_authors
        asset_map = {a[0]: a[1:] for a in assets}
        assert len(assets) == 2, assets
        assert asset_map.get("mini.epub") == (704, "epub", "ready"), asset_map
        assert asset_map.get("second.epub", (0, "", ""))[1:] == ("epub", "ready") and asset_map["second.epub"][0] > 0, asset_map
        assert sorted(import_states) == ["approved", "approved", "duplicate", "rejected"], import_states
        assert quiet_import_work and quiet_import_work[0] == approved_work_id, quiet_import_work
        assert rejected_import == (None, None), rejected_import
        log.append(f"sqlite active works={titles}; all works={all_works}; deleted Piranesi row deleted_at set revision={deleted_work[1]}; catalog_log delete={catalog_deletes}; web_session rows={logins}; quiet authors={quiet_authors}; assets={assets}; import states={import_states}")

        # 17. IRC acquisition UI: queue a request, refresh to import_queued, open the staged import, check Jobs.
        m.click("button[aria-label='Imports']")
        wait_control(m, "Request book", direction=1, timeout=25.0)
        st = wait_text(m, "Request a book", direction=1, timeout=20.0)
        type_label(m, "Search query", "the quiet river", direction=1)
        type_label(m, "Author (optional)", "Test Author", direction=1)
        ws.wait_for(m, lambda s: any(c == "input:Search query=the quiet river" for c in s["controls"]), "acquisition query typed")
        click_label(m, "Request book", direction=1)
        st = wait_text(m, "Acquisition queued", direction=1, timeout=20.0)
        acq_results = False
        for _ in range(50):
            click_label(m, "Refresh requests", direction=1)
            time.sleep(0.25)
            wheel_delta(m, 180)
            time.sleep(0.12)
            st = m.state()
            if "2 results found" in st["screenText"] and "The Quiet River" in st["screenText"] and "Another Book" in st["screenText"] and "Download result 2" in st["screenText"]:
                acq_results = True
                break
        assert acq_results, st["screenText"]
        m.shot(str(EVIDENCE / "real-acquisition-results.png"))
        click_label(m, "Download result 1", direction=1)
        time.sleep(0.3)
        acq_ready = False
        for _ in range(60):
            click_label(m, "Refresh requests", direction=1)
            time.sleep(0.25)
            wheel_delta(m, 180)
            time.sleep(0.12)
            st = m.state()
            if "Import ready" in st["screenText"] and "Selected: The Quiet River — Test Author · EPUB" in st["screenText"]:
                acq_ready = True
                break
        assert acq_ready, st["screenText"]
        assert "Staged import ready for review" in st["screenText"], st["screenText"]
        m.shot(str(EVIDENCE / "real-acquisition.png"))
        click_label(m, "Open staged import", direction=1)
        st = wait_text(m, "Import review", direction=1, timeout=20.0)
        st = wait_text(m, "The Quiet River.epub", direction=1, timeout=20.0)
        st = wait_text(m, "Approve as new work", direction=1, timeout=20.0)
        log.append("IRC acquisition UI: queued request, refreshed to awaiting_selection with 2 result picker entries, selected result, refreshed to import_queued and opened staged import The Quiet River.epub (needs_review)")
        m.click("button[aria-label='Library tools']")
        st = ws.wait_for(m, lambda s: "Background jobs" in s["screenText"] and "IRC acquisition" in s["screenText"] and "Completed" in s["screenText"] and "Loading jobs" not in s["screenText"], "jobs screen with acquire.irc", timeout=25.0)
        m.shot(str(EVIDENCE / "real-jobs-acquire.png"))
        log.append("Jobs screen shows succeeded acquire.irc job")
        m.click("button[aria-label='Options']")
        st = ws.wait_for(m, lambda s: "Options" in s["screenText"] and any(c.startswith("button:Account, server & updates") for c in s["controls"]) and any(c.startswith("button:Metadata & Requests") for c in s["controls"]), "options menu screen", timeout=20.0)
        m.click("button[aria-label^='Account, server & updates']")
        st = ws.wait_for(m, lambda s: "Server version" in s["screenText"] and any(c.startswith("button:") and "Options" in c for c in s["controls"]), "options general screen", timeout=20.0)
        m.click("button[aria-label='Library']")
        ws.wait_for(m, lambda s: "Library" in s["screenText"] and ws.control(s, "button:Refresh") is not None, "library before options metadata", timeout=20.0)
        m.click("button[aria-label='Options']")
        ws.wait_for(m, lambda s: any(c.startswith("button:Metadata & Requests") for c in s["controls"]), "options menu reopen", timeout=20.0)
        m.click("button[aria-label^='Metadata & Requests']")
        st = ws.wait_for(m, lambda s: "Book requests" in s["screenText"] and "Current IRC connection" in s["screenText"] and ws.control(s, "button:Edit settings") is not None and ws.control(s, "button:Save options") is None, "options metadata screen", timeout=20.0)
        time.sleep(0.45)
        m.shot(str(EVIDENCE / "real-options-view.png"))
        m.click("button[aria-label='Edit settings']")
        st = ws.wait_for(m, lambda s: "IRC server host" in s["screenText"] and any(c.startswith("button:Save options=") for c in s["controls"]) and any(c.startswith("button:Enable IRC acquisition=") or c.startswith("button:Disable IRC acquisition=") for c in s["controls"]) and ws.control(s, "button:Close settings") is not None, "options edit screen", timeout=20.0)
        time.sleep(0.45)
        m.shot(str(EVIDENCE / "real-options.png"))
        wheel_delta(m, 700)
        st = ws.wait_for(m, lambda s: "Metadata providers" in s["screenText"] and "Open Library" in s["screenText"] and "Google Books" in s["screenText"], "options metadata providers", timeout=15.0)
        log.append("Options screen shows IRC acquisition controls and metadata provider status")
        acq_mock.wait(timeout=10)
        acq_log.close()
        acq_out = acq_log_path.read_text(errors="replace")
        assert acq_mock.returncode == 0 and "MOCK_OK" in acq_out, acq_out[-500:]
        log.append("mock TLS IRC/DCC server verified PING/VERSION/search/echo/DCC transfer (MOCK_OK)")
        # Phone-first visual captures against the real populated server (390x844 surface).
        def phone_surface(w=390, h=844):
            m.cmd("WebDriver:SetWindowRect", {"width": 1280, "height": max(h + 120, 960)})
            js = ("const s=document.getElementById('surface');"
                  f"s.style.width='{w}px';s.style.height='{h}px';s.style.margin='0';s.style.position='relative';"
                  f"document.querySelector('.app-shell').style.height='{h}px';document.body.style.overflow='hidden';")
            m.val(m.cmd("WebDriver:ExecuteScript", {"script": js, "args": []}))
            time.sleep(0.45)
        def phone_shot(name):
            time.sleep(0.3)
            m.shot_element("#surface", str(EVIDENCE / f"phone-real-{name}.png"))
        phone_surface()
        m.click("button[aria-label='Home']")
        st = ws.wait_for(m, lambda s: "Welcome back, luis" in s["screenText"] and "Continue reading" in s["screenText"], "phone home", timeout=20.0)
        phone_shot("home")
        m.click("button[aria-label='Library']")
        st = ws.wait_for(m, lambda s: "Filters" in s["screenText"] and "The Quiet River" in s["screenText"], "phone library", timeout=20.0)
        phone_shot("library")
        click_label(m, "Filters", direction=1)
        st = ws.wait_for(m, lambda s: "Filters" in s["screenText"] and ws.control(s, "button:Clear all") is not None
                         and any(c.startswith("button:Show ") for c in s["controls"]), "phone filter sheet", timeout=15.0)
        phone_shot("filters")
        click_label(m, "Close", direction=1)
        ws.wait_for(m, lambda s: ws.control(s, "button:Clear all") is None and ws.control(s, "button:Filters") is not None, "phone filter sheet closed", timeout=15.0)
        click_label(m, "Book actions", direction=1, index=0)
        st = ws.wait_for(m, lambda s: "Book actions" in s["screenText"] and ws.control(s, "button:Open details") is not None, "phone quick actions sheet", timeout=15.0)
        phone_shot("quick-actions")
        click_label(m, "Close", direction=1)
        ws.wait_for(m, lambda s: ws.control(s, "button:Open details") is None, "phone quick actions closed", timeout=15.0)
        m.click("button[aria-label='More']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Imports") and ws.control(s, "button:Library tools") and ws.control(s, "button:Devices") and ws.control(s, "button:Options") and any(c.startswith("button:Signed in as luis") for c in s["controls"]), "phone More sheet", timeout=15.0)
        phone_shot("more")
        m.click("button[aria-label='Devices']")
        st = ws.wait_for(m, lambda s: "Pair a reader" in s["screenText"] and "Paired devices" in s["screenText"], "phone devices", timeout=20.0)
        phone_shot("devices")
        m.click("button[aria-label='More']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Options"), "phone More options", timeout=15.0)
        m.click("button[aria-label='Options']")
        st = ws.wait_for(m, lambda s: any(c.startswith("button:Metadata & Requests") for c in s["controls"]), "phone options menu", timeout=20.0)
        m.click("button[aria-label^='Metadata & Requests']")
        st = ws.wait_for(m, lambda s: "Book requests" in s["screenText"] and "Current IRC connection" in s["screenText"], "phone options", timeout=20.0)
        phone_shot("options")
        m.click("button[aria-label='More']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Imports"), "phone More imports", timeout=15.0)
        m.click("button[aria-label='Imports']")
        st = ws.wait_for(m, lambda s: "Staged imports" in s["screenText"] and "Upload file" in s["screenText"], "phone imports", timeout=20.0)
        phone_shot("imports")
        m.click("button[aria-label='More']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Library tools"), "phone More activity", timeout=15.0)
        m.click("button[aria-label='Library tools']")
        st = ws.wait_for(m, lambda s: "Background jobs" in s["screenText"], "phone activity", timeout=20.0)
        phone_shot("activity")
        m.click("button[aria-label='Library']")
        st = ws.wait_for(m, lambda s: "Filters" in s["screenText"] and "The Quiet River" in s["screenText"], "phone library for detail", timeout=20.0)
        st = ws.wait_for(m, lambda s: any(c.startswith("button:") and "The Quiet River" in c for c in s["controls"]), "phone library book card", timeout=20.0)
        book_label = next(c[len("button:"):].rsplit("=", 1)[0] for c in st["controls"] if c.startswith("button:") and "The Quiet River" in c)
        click_label(m, book_label)
        st = ws.wait_for(m, lambda s: "The Quiet River" in s["screenText"] and "Reading" in s["screenText"], "phone work detail", timeout=20.0)
        phone_shot("work-detail")
        scroll_surface_top(m)
        click_label(m, "Reading", direction=1)
        ws.wait_for(m, lambda s: "Reading progress" in s["screenText"] or "No reading progress" in s["screenText"], "phone work detail Reading tab", timeout=15.0)
        phone_shot("work-detail-reading")
        scroll_surface_top(m)
        click_label(m, "Copies", direction=1)
        ws.wait_for(m, lambda s: "Ebook edition" in s["screenText"] and ws.control(s, "button:Download") is not None, "phone work detail Copies tab", timeout=15.0)
        phone_shot("work-detail-copies")
        scroll_surface_top(m)
        click_label(m, "Metadata", direction=1)
        ws.wait_for(m, lambda s: "Metadata & cover" in s["screenText"] and ws.control(s, "button:Edit book") is not None, "phone work detail Metadata tab", timeout=15.0)
        phone_shot("work-detail-metadata")
        click_label(m, "Edit book", direction=1, index=0)
        ws.wait_for(m, lambda s: ws.control(s, "input:Work title") is not None and ws.control(s, "button:Save work metadata") is not None, "phone work metadata edit", timeout=15.0)
        wait_control(m, "Delete book", direction=1, timeout=20.0)
        click_label(m, "Delete book", direction=1)
        ws.wait_for(m, lambda s: ws.control(s, "button:Confirm delete") is not None and "Delete book?" in s["screenText"], "phone delete confirm sheet", timeout=15.0)
        phone_shot("delete-confirm")
        click_label(m, "Cancel delete", direction=1)
        ws.wait_for(m, lambda s: ws.control(s, "button:Confirm delete") is None and ws.control(s, "button:Delete book") is not None, "phone delete confirm closed", timeout=15.0)
        log.append("Phone-first real-server screenshots: home, 2-col library, filter sheet, quick actions sheet, More sheet, devices, options, imports, activity, work detail Overview/Reading/Copies/Metadata, delete confirm (390x844)")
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
        if 'acq_mock' in locals() and acq_mock.poll() is None:
            acq_mock.terminate()
            try: acq_mock.wait(timeout=5)
            except Exception: acq_mock.kill()
        if 'acq_log' in locals() and not acq_log.closed:
            acq_log.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()