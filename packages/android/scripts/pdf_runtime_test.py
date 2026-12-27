#!/usr/bin/env python3
"""End-to-end runtime verification for Redspine Reader Android PDF (fixed_pages) reading.

Starts the real Blood server on a temp SQLite DB, uploads the 2-page PDF fixture through the
real upload/import/approve pipeline, verifies the fixed_pages asset coordinate space, pairs
the Android app, opens the PDF (PDFium raster + Vulkan image), turns pages with controlled
dwell, verifies server fixed_pages positions/evidence, and checks resume after relaunch.
Evidence lands in packages/android/evidence/pdf/.
"""
import hashlib
import http.cookies
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = Path(os.environ.get("TMPDIR", tempfile.gettempdir()))
SDK = Path(os.environ.get("ANDROID_HOME", os.environ.get("ANDROID_SDK_ROOT", str(Path.home() / "Android" / "Sdk"))))
ADB = Path(os.environ.get("ADB", str(SDK / "platform-tools" / "adb")))
EMULATOR = SDK / "emulator" / "emulator"
JAVA_HOME = SDK / "jdk" / "21"
AVD = os.environ.get("AVD", "redspine35x")
SERVER_BIN = Path(os.environ.get("REDSPINE_SERVER", str(TMP_ROOT / "redspine-server")))
APK = ROOT / "artifacts" / "redspine-android-debug.apk"
PDF_FIXTURE = ROOT / "core" / "fixtures" / "pdf_outline_2page.pdf"
PKG = "dev.luis.redspine.app"
ACT = PKG + "/.RedspineActivity"
FILES = "/data/user/0/dev.luis.redspine.app/files"
CONF = FILES + "/redspine.conf"
STATUS = FILES + "/status.txt"
OUTBOX = FILES + "/outbox.txt"
PORT = int(os.environ.get("PDF_RUNTIME_PORT", "18092"))
RUN_DIR = Path(os.environ.get("PDF_RUNTIME_DIR", str(TMP_ROOT / "redspine-android-pdf-rt")))
EVIDENCE = ROOT / "evidence" / "pdf"
SHOTS = EVIDENCE / "shots"

# Tap coordinates for 1080x2400 @ 420dpi portrait.
NAV_Y = 2288
SHELL_NAV_LIBRARY_2 = 810
SHELL_BOOK_FIRST = (275, 1200)
SHELL_READ_BOOK = (500, 280)
TAP_READ_FIRST = (270, 1190)
TAP_PREV = (284, 2305)
TAP_NEXT = (794, 2305)
TAP_LIBRARY = (127, 154)
TAP_PDF_CONTENTS = (285, 380)
TAP_PDF_SEARCH = (794, 380)
TAP_PDF_ZOOM_OUT = (200, 474)
TAP_PDF_ZOOM_IN = (540, 474)
TAP_PDF_ZOOM_RESET = (878, 474)
TAP_PDF_TOC_FIRST = (540, 582)
TAP_PDF_SEARCH_FIELD = (270, 582)
TAP_PDF_SEARCH_FIND = (794, 582)
TAP_PDF_PAN_LEFT = (160, 569)
TAP_PDF_PAN_RIGHT = (413, 569)
TAP_PDF_PAN_UP = (666, 569)
TAP_PDF_PAN_DOWN = (919, 569)

log_lines = []
checks = []


def log(msg=""):
    print(msg, flush=True)
    log_lines.append(msg)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "pdf-runtime-test.txt").write_text("\n".join(log_lines) + "\n")


def check(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    mark = "PASS" if cond else "FAIL"
    log(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        raise AssertionError(f"{name}: {detail}")


def run(cmd, check_rc=True, input_bytes=None, timeout=120):
    p = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    if check_rc and p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(map(str, cmd))}\n{out}")
    return out


def adb(*args, check_rc=True, input_bytes=None, timeout=120):
    return run([str(ADB), *map(str, args)], check_rc=check_rc, input_bytes=input_bytes, timeout=timeout)


def adb_shell(*args, check_rc=True, input_bytes=None, timeout=120):
    return adb("shell", *map(str, args), check_rc=check_rc, input_bytes=input_bytes, timeout=timeout)


def screenshot(name):
    time.sleep(0.8)
    data = subprocess.run([str(ADB), "exec-out", "screencap", "-p"], stdout=subprocess.PIPE, check=True).stdout
    path = SHOTS / name
    path.write_bytes(data)
    w = int.from_bytes(data[16:20], "big")
    h = int.from_bytes(data[20:24], "big")
    log(f"screenshot {path.relative_to(ROOT)} ({w}x{h}, {len(data)} bytes)")
    return w, h


def parse_kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.rstrip("\r")
    return out


def get_status():
    txt = adb_shell("run-as", PKG, "cat", STATUS, check_rc=False)
    if "state=" not in txt:
        return None, txt
    return parse_kv(txt), txt


def wait_status(pred, desc, timeout=25.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        st, txt = get_status()
        last = txt
        if st is not None and pred(st):
            return st, txt
        time.sleep(0.25)
    raise AssertionError(f"timed out waiting for {desc}; last status:\n{last}")


def shell_nav_library():
    st, _ = get_status()
    if st and st.get("shared_screen") == "catalog" and st.get("shared_works_loaded") == "1":
        return st
    x = 270 if st and st.get("shared_manage_mode") == "1" else SHELL_NAV_LIBRARY_2
    adb_shell("input", "tap", x, NAV_Y)
    st, _ = wait_status(lambda v: v.get("shared_screen") == "catalog" and v.get("shared_works_loaded") == "1",
                        "shared Library", timeout=12.0)
    return st


def shell_open_work_detail():
    st, _ = get_status()
    if not (st and st.get("shared_screen") == "work" and st.get("shared_work_detail_loaded") == "1"):
        shell_nav_library()
        adb_shell("input", "tap", *SHELL_BOOK_FIRST)
        st, _ = wait_status(lambda v: v.get("shared_screen") == "work" and v.get("shared_work_detail_loaded") == "1",
                            "shared work detail", timeout=12.0)
    return st


def open_reader_with_retries(pred, desc, timeout=12.0):
    shell_open_work_detail()
    last = None
    for _ in range(4):
        st, _ = get_status()
        if not (st and st.get("screen") == "reader"):
            adb_shell("input", "tap", *SHELL_READ_BOOK)
        try:
            return wait_status(pred, desc, timeout=timeout)
        except AssertionError as e:
            last = e
            time.sleep(0.4)
    raise last


def launch_app():
    adb("logcat", "-c", check_rc=False)
    out = adb_shell("am", "start", "-W", "-n", ACT, timeout=60)
    m = re.search(r"TotalTime:\s*(\d+)", out)
    time.sleep(1.0)
    return int(m.group(1)) if m else -1, out


def stop_app():
    adb_shell("am", "force-stop", PKG, check_rc=False)
    time.sleep(0.3)


def pid_of():
    out = adb_shell("pidof", PKG, check_rc=False).strip()
    return out.split()[0] if out else ""


def crash_log():
    return adb("logcat", "-d", "-b", "crash", check_rc=False)


def ensure_emulator():
    serials = []
    try:
        out = adb("devices")
        serials = [line.split("\t")[0] for line in out.splitlines()[1:] if "\tdevice" in line]
    except Exception:
        pass
    if not serials:
        log(f"starting headless emulator {AVD}…")
        env = os.environ.copy()
        env["ANDROID_HOME"] = str(SDK)
        env["ANDROID_SDK_ROOT"] = str(SDK)
        env["JAVA_HOME"] = str(JAVA_HOME)
        env["PATH"] = f"{JAVA_HOME}/bin:{SDK}/cmdline-tools/latest/bin:{SDK}/emulator:{SDK}/platform-tools:{env.get('PATH','')}"
        emu_log = open(str(TMP_ROOT / "redspine-emulator-pdf.log"), "wb")
        subprocess.Popen(
            [str(EMULATOR), "-avd", AVD, "-no-window", "-no-audio", "-no-boot-anim",
             "-no-snapshot", "-gpu", "swiftshader_indirect", "-memory", "3072", "-cores", "4"],
            stdout=emu_log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        adb("wait-for-device", timeout=180)
    deadline = time.time() + 180
    while time.time() < deadline:
        if adb_shell("getprop", "sys.boot_completed", check_rc=False).strip() == "1":
            break
        time.sleep(1)
    else:
        raise RuntimeError("emulator did not finish booting")
    abi = adb_shell("getprop", "ro.product.cpu.abilist").strip()
    rel = adb_shell("getprop", "ro.build.version.release").strip()
    size = adb_shell("wm", "size").strip()
    log(f"emulator ready: Android {rel}; abilist={abi}; {size}")
    check("emulator can run arm64-v8a", "arm64-v8a" in abi, abi)
    check("emulator screen is 1080x2400", "1080x2400" in size, size)
    adb_shell("settings", "put", "system", "accelerometer_rotation", "0", check_rc=False)
    adb_shell("settings", "put", "system", "user_rotation", "0", check_rc=False)
    time.sleep(1.5)


def stop_emulator():
    try:
        out = adb("devices")
        for line in out.splitlines()[1:]:
            if "\tdevice" in line:
                serial = line.split("\t")[0]
                if serial.startswith("emulator-"):
                    log(f"stopping emulator {serial}…")
                    adb("-s", serial, "emu", "kill", check_rc=False, timeout=30)
    except Exception as e:
        log(f"emulator stop note: {e}")


def start_server():
    if RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True)
    env = os.environ.copy()
    env["REDSPINE_DB"] = str(RUN_DIR / "redspine.db")
    env["REDSPINE_WEB_DIR"] = str(RUN_DIR / "no-web-assets")
    logf = open(RUN_DIR / "server.log", "wb")
    proc = subprocess.Popen([str(SERVER_BIN), "--port", str(PORT)], stdout=logf, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/healthz", timeout=1) as r:
                if r.status == 200:
                    log(f"server ready on 127.0.0.1:{PORT} (pid {proc.pid}, db {RUN_DIR / 'redspine.db'})")
                    return proc
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("server did not become healthy")


class Api:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}"
        self.cookie = ""
        self.csrf = ""

    def req(self, method, path, body=None, bearer=None, raw=None, extra_headers=None):
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        h = {"Accept": "application/json"}
        if raw is not None:
            h["Content-Type"] = "application/octet-stream"
        elif body is not None:
            h["Content-Type"] = "application/json"
        if extra_headers:
            h.update(extra_headers)
        if self.cookie:
            h["Cookie"] = self.cookie
        if self.csrf:
            h["X-CSRF-Token"] = self.csrf
        if bearer:
            h["Authorization"] = "Bearer " + bearer
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=20) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def login(self, username, password):
        s, h, b = self.req("POST", "/api/v1/auth/web-login", {"username": username, "password": password})
        if s != 200:
            raise RuntimeError(f"login failed {s}: {b!r}")
        c = http.cookies.SimpleCookie()
        c.load(h.get("Set-Cookie"))
        self.cookie = "redspine_admin=" + c["redspine_admin"].value
        self.csrf = json.loads(b)["csrf_token"]

    def pairing_code(self):
        s, _, b = self.req("POST", "/api/v1/devices/pairing-codes", {})
        if s != 200:
            raise RuntimeError(f"pairing code failed {s}: {b!r}")
        return json.loads(b)["code"]

    def sync_status(self, token):
        s, _, b = self.req("GET", "/api/v1/sync/status", bearer=token)
        if s != 200:
            raise RuntimeError(f"sync status failed {s}: {b!r}")
        return json.loads(b)

    def work_reading(self, token, work_id):
        s, _, b = self.req("GET", f"/api/v1/works/{work_id}/reading", bearer=token)
        if s != 200:
            raise RuntimeError(f"reading failed {s}: {b!r}")
        return json.loads(b)

    def work_detail(self, token, work_id):
        s, _, b = self.req("GET", f"/api/v1/works/{work_id}", bearer=token)
        if s != 200:
            raise RuntimeError(f"work detail failed {s}: {b!r}")
        return json.loads(b)

    def upload_pdf(self, path):
        data = Path(path).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        size = len(data)
        s, _, b = self.req("POST", "/api/v1/uploads", {"filename": Path(path).name, "byte_size": size, "sha256": sha})
        if s != 201:
            raise RuntimeError(f"upload create failed {s}: {b!r}")
        uid = json.loads(b)["upload_id"]
        s, _, b = self.req("PUT", f"/api/v1/uploads/{uid}", raw=data,
                           extra_headers={"Content-Range": f"bytes 0-{size - 1}/{size}"})
        if s != 200:
            raise RuntimeError(f"upload chunk failed {s}: {b!r}")
        s, _, b = self.req("POST", f"/api/v1/uploads/{uid}/complete", None)
        if s != 201:
            raise RuntimeError(f"upload complete failed {s}: {b!r}")
        comp = json.loads(b)
        sid = comp["staged_import_id"]
        state = comp.get("state")
        for _ in range(100):
            if state != "awaiting_analysis":
                break
            time.sleep(0.1)
            s, _, b = self.req("GET", f"/api/v1/imports/{sid}")
            if s == 200:
                state = json.loads(b).get("state")
        log(f"uploaded pdf_outline_2page.pdf ({size} bytes sha256 {sha[:12]}…) -> import {sid} state={state}")
        s, _, b = self.req("PATCH", f"/api/v1/imports/{sid}", {"authors": ["PDF Fixture Author"]})
        if s != 200:
            raise RuntimeError(f"import patch failed {s}: {b!r}")
        s, _, b = self.req("POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"})
        if s != 200:
            raise RuntimeError(f"import approve failed {s}: {b!r}")
        appr = json.loads(b)
        log(f"approved import -> work {appr['work_id']} asset {appr['asset_id']}")
        return appr, sha


def wait_server(pred, desc, timeout=15.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            last = pred()
            if last is not None:
                return last
        except Exception as e:
            last = str(e)
        time.sleep(0.25)
    raise AssertionError(f"timed out waiting for server {desc}; last={last}")


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    if SHOTS.exists():
        shutil.rmtree(SHOTS)
    SHOTS.mkdir(parents=True)
    (EVIDENCE / "pdf-runtime-test.txt").write_text("")
    log(f"Redspine Reader Android PDF runtime test — {time.strftime('%Y-%m-%d %H:%M:%S %z')}")
    log(f"APK: {APK.relative_to(ROOT)} ({APK.stat().st_size} bytes, sha256 {hashlib.sha256(APK.read_bytes()).hexdigest()})")
    check("APK exists", APK.exists(), str(APK.relative_to(ROOT)))
    check("server binary exists", SERVER_BIN.exists(), str(SERVER_BIN))
    check("pdf_outline_2page.pdf fixture exists", PDF_FIXTURE.exists(), str(PDF_FIXTURE.relative_to(ROOT.parent.parent)))

    server = None
    try:
        ensure_emulator()
        server = start_server()
        db_path = RUN_DIR / "redspine.db"
        api = Api(PORT)

        s, _, b = api.req("POST", "/api/v1/setup", {"username": "owner", "password": "correct-horse-battery",
                                                     "server_name": "Android PDF Test Library", "library_name": "PDF Test"})
        check("server setup creates owner (201)", s == 201, f"status={s}")
        api.login("owner", "correct-horse-battery")
        appr, pdf_sha = api.upload_pdf(PDF_FIXTURE)
        work_id = appr["work_id"]
        asset_id = appr["asset_id"]
        code = api.pairing_code()
        log(f"pairing code created: {code}")

        out = adb("install", "-r", str(APK), timeout=180)
        check("adb install succeeds with libpdfium.so in APK", "Success" in out, out.strip().splitlines()[-1])
        adb_shell("pm", "clear", PKG, check_rc=False)
        adb_shell("run-as", PKG, "mkdir", "-p", FILES)
        adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
        conf_text = f"server_url=http://127.0.0.1:{PORT}\npair_code={code}\ndevice_name=Android Reader\ntoken=\ndevice_id=\nreader_continuous=0\n"
        adb_shell(f"run-as {PKG} sh -c 'cat > {CONF}'", input_bytes=conf_text.encode())
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "paired shared shell with uploaded PDF")
        (EVIDENCE / "status-after-pair.txt").write_text(status_txt)
        cfg_txt = adb_shell("run-as", PKG, "cat", CONF)
        cfg = parse_kv(cfg_txt)
        enc = cfg.get("token_enc", "")
        token = ""  # server API checks use the web-session cookie; token stays Keystore-encrypted
        device_id = cfg.get("device_id", "")
        check("app paired and saved encrypted token/device_id", enc.startswith("v1:") and cfg.get("token") is None and "sng_" not in cfg_txt and len(device_id) > 0,
              f"enc_len={len(enc)} device={device_id[:13]}…")
        st_detail = shell_open_work_detail()
        check("shared work detail shows the uploaded PDF work", st_detail.get("shared_work_detail_title", "").strip() != "", st_detail.get("shared_work_detail_title", ""))
        screenshot("01-catalog.png")

        # Verify server fixed_pages asset metadata and download headers.
        detail = api.work_detail(token, work_id)
        assets = [a for e in detail["editions"] for c in e["copies"] for a in c["assets"]]
        asset = [a for a in assets if a["id"] == asset_id][0]
        check("server asset is fixed_pages PDF with 2 pages",
              asset["format"] == "pdf" and asset["coord_space"] == "fixed_pages" and asset["coord_total"] == 2,
              f"format={asset['format']} space={asset['coord_space']} total={asset['coord_total']} version={asset.get('coord_version')}")
        s, hdr, fbytes = api.req("GET", f"/api/v1/assets/{asset_id}/file", bearer=token)
        check("server asset file endpoint serves the original PDF bytes",
              s == 200 and fbytes == PDF_FIXTURE.read_bytes() and hdr.get("ETag", "") != "",
              f"status={s} bytes={len(fbytes)} etag={hdr.get('ETag','')}")

        # --- Open PDF -> download/cache, PDFium page count validation + raster ---
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1"
            and x.get("reader_kind") == "pdf" and x.get("loading") == "0"
            and x.get("pdf_image_ready") == "1",
            "PDF reader with rasterized first page", timeout=12.0)
        check("tapping Read book opens the PDF reader with a rendered page image", True)
        (EVIDENCE / "status-pdf-open.txt").write_text(status_txt)
        log("--- files/status.txt on PDF open ---\n" + status_txt.strip())
        check("PDF reader loaded two fixed pages", st.get("reader_page_count") == "2" and st.get("reader_page") == "1",
              f"count={st.get('reader_page_count')} page={st.get('reader_page')}")
        check("first PDF page canonical range is [0,1)", st.get("reader_range_start") == "0" and st.get("reader_range_end") == "1",
              f"range={st.get('reader_range_start')}..{st.get('reader_range_end')}")
        check("PDF page raster image is 1024x768 (400x300 fixture at max dim 1024)",
              st.get("pdf_image_w") == "1024" and st.get("pdf_image_h") == "768",
              f"image={st.get('pdf_image_w')}x{st.get('pdf_image_h')} renders={st.get('pdf_render_count')}")
        check("PDF reader reports pdf_pages_v1 evidence enabled and no render error",
              st.get("reader_evidence_disabled") == "0" and st.get("pdf_error") == ""
              and st.get("reader_diagnostic") == "" and st.get("reader_excerpt") == "PDF page 1",
              f"disabled={st.get('reader_evidence_disabled')} error={st.get('pdf_error')} excerpt={st.get('reader_excerpt')!r}")
        check("PDF outline + text layer extracted by PDFium shim",
              st.get("pdf_content_loaded") == "1" and st.get("pdf_has_text") == "1"
              and st.get("epub_toc_count") == "3"
              and "Introduction@1" in st.get("epub_toc_titles", "")
              and "Chapter Two@2" in st.get("epub_toc_titles", "")
              and "Details@2" in st.get("epub_toc_titles", ""),
              f"content={st.get('pdf_content_loaded')} text={st.get('pdf_has_text')} toc={st.get('epub_toc_titles')!r}")
        cached = adb_shell("run-as", PKG, "ls", "-l", FILES + "/books", check_rc=False)
        check("PDF cached app-privately under files/books/<asset>.pdf", f"{asset_id}.pdf" in cached, cached.strip())
        w, h = screenshot("02-pdf-page1.png")
        check("PDF reader screenshot portrait 1080x2400", (w, h) == (1080, 2400), f"{w}x{h}")

        def initial_pos():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            if len(a["positions"]) >= 1 and a["covered_units"] == 0:
                return rd
            return None
        rd0 = wait_server(initial_pos, "initial fixed_pages position sync")
        (EVIDENCE / "reading-after-open.json").write_text(json.dumps(rd0, indent=2))
        a0 = [x for x in rd0["assets"] if x["asset_id"] == asset_id][0]
        p0 = sorted(a0["positions"], key=lambda p: p["seq"])[-1]
        check("initial PDF position synced as fixed_pages page 1 global_offset 0",
              p0["page"] == 1 and p0["global_offset"] == 0 and p0["kind"] == "fixed_pages"
              and p0["progression_milli"] == 0 and p0["reason"] in ("open", "jump"),
              f"kind={p0['kind']} page={p0['page']} offset={p0['global_offset']} reason={p0['reason']}")
        check("no PDF evidence claimed before any dwell", a0["covered_units"] == 0 and len(a0["ranges"]) == 0,
              f"covered={a0['covered_units']}")
        sync_before = api.sync_status(token)["personal_seq"]

        # --- Dwell >= 2s on page 1, tap Next -> evidence [0,1) + position page 2 ---
        time.sleep(2.5)
        adb_shell("input", "tap", *TAP_NEXT)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "2" and x.get("loading") == "0"
            and x.get("pdf_image_ready") == "1" and x.get("pdf_image_page") == "1"
            and int(x.get("pdf_render_count", "0")) >= 2,
            "PDF reader second page rasterized")
        (EVIDENCE / "status-pdf-page2.txt").write_text(status_txt)
        log("--- files/status.txt after PDF Next ---\n" + status_txt.strip())
        check("Next advances PDF to page 2 range [1,2) progression 500",
              st.get("reader_page") == "2" and st.get("reader_range_start") == "1" and st.get("reader_range_end") == "2"
              and st.get("reader_progression") == "500",
              f"page={st.get('reader_page')} range={st.get('reader_range_start')}..{st.get('reader_range_end')} prog={st.get('reader_progression')}")
        screenshot("03-pdf-page2.png")

        def after_next():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            if a["covered_units"] == 1 and a["ranges"] == [{"start": 0, "end": 1}]:
                return rd
            return None
        rd1 = wait_server(after_next, "PDF page 1 evidence and page 2 position")
        (EVIDENCE / "reading-after-next.json").write_text(json.dumps(rd1, indent=2))
        a1 = [x for x in rd1["assets"] if x["asset_id"] == asset_id][0]
        check("server evidence covers PDF page 1 canonical range [0,1)",
              a1["ranges"] == [{"start": 0, "end": 1}] and a1["covered_units"] == 1 and a1["contiguous_frontier_end"] == 1,
              f"ranges={a1['ranges']} covered={a1['covered_units']}")
        p1 = sorted(a1["positions"], key=lambda p: p["seq"])[-1]
        check("server position advanced to fixed_pages page 2 global_offset 1 progression 500",
              p1["kind"] == "fixed_pages" and p1["page"] == 2 and p1["global_offset"] == 1
              and p1["progression_milli"] == 500 and p1["reason"] == "page_turn",
              f"kind={p1['kind']} page={p1['page']} offset={p1['global_offset']} prog={p1['progression_milli']}")
        sync_after_next = api.sync_status(token)
        check("server personal_seq increased after PDF page turn sync", sync_after_next["personal_seq"] > sync_before,
              f"{sync_before} -> {sync_after_next['personal_seq']}")

        # --- Short dwell Prev: new position only, no extra PDF evidence ---
        adb_shell("input", "tap", *TAP_PREV)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "1" and x.get("loading") == "0"
            and x.get("pdf_image_ready") == "1" and int(x.get("pdf_render_count", "0")) >= 3,
            "PDF reader back to page 1")
        (EVIDENCE / "status-pdf-prev.txt").write_text(status_txt)
        check("Prev re-renders PDF page 1", st.get("reader_range_start") == "0" and st.get("reader_range_end") == "1")
        screenshot("04-pdf-page1-again.png")
        seq_before_prev = sync_after_next["personal_seq"]

        def after_prev():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 1 and api.sync_status(token)["personal_seq"] > seq_before_prev:
                return rd
            return None
        rd2 = wait_server(after_prev, "PDF position back on page 1")
        (EVIDENCE / "reading-after-prev.json").write_text(json.dumps(rd2, indent=2))
        a2 = [x for x in rd2["assets"] if x["asset_id"] == asset_id][0]
        p2 = sorted(a2["positions"], key=lambda p: p["seq"])[-1]
        check("Prev syncs fixed_pages page 1 offset 0 with short dwell",
              p2["kind"] == "fixed_pages" and p2["page"] == 1 and p2["global_offset"] == 0 and p2["reason"] == "page_turn",
              f"page={p2['page']} offset={p2['global_offset']} reason={p2['reason']}")
        check("short PDF dwell adds no evidence range for page 2",
              a2["covered_units"] == 1 and a2["ranges"] == [{"start": 0, "end": 1}],
              f"covered={a2['covered_units']} ranges={a2['ranges']}")

        # --- Jump to page 2, leave before dwell, relaunch and resume page 2 ---
        adb_shell("input", "tap", *TAP_NEXT)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "2" and x.get("pdf_image_ready") == "1"
            and int(x.get("pdf_render_count", "0")) >= 4,
            "PDF page 2 again before leaving")

        def pos_page2_again():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 2 and latest["global_offset"] == 1 and latest["seq"] > p2["seq"]:
                return rd
            return None
        wait_server(pos_page2_again, "PDF page 2 position before leaving", timeout=5.0)
        adb_shell("input", "tap", *TAP_LIBRARY)
        st, status_txt = wait_status(
            lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work"
            and x.get("shared_work_detail_loaded") == "1",
            "shared work detail after PDF reader")
        (EVIDENCE / "status-back-library.txt").write_text(status_txt)
        check("Library returns to shared work detail and clears PDF reader state",
              st.get("shared_screen") == "work" and st.get("reader_kind") == "epub"
              and st.get("pdf_image_ready") == "0", f"shell={st.get('shared_screen')} kind={st.get('reader_kind')} image={st.get('pdf_image_ready')}")
        screenshot("05-catalog-after-back.png")

        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "relaunch shared shell")
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_kind") == "pdf"
            and x.get("reader_loaded") == "1" and x.get("loading") == "0"
            and x.get("reader_page") == "2" and x.get("pdf_image_ready") == "1",
            "resumed PDF page 2", timeout=12.0)
        resumed = True
        check("reopen resumes PDF at server-saved page 2 (offset 1)",
              resumed and st.get("reader_resumed") == "1" and st.get("reader_range_start") == "1"
              and st.get("reader_range_end") == "2" and st.get("reader_progression") == "500",
              f"page={st.get('reader_page')} resumed={st.get('reader_resumed')} range={st.get('reader_range_start')}..{st.get('reader_range_end')}")
        (EVIDENCE / "status-pdf-resumed.txt").write_text(status_txt)
        log("--- files/status.txt after relaunch + PDF reopen ---\n" + status_txt.strip())
        screenshot("06-pdf-resumed-page2.png")

        def resumed_pos():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 2 and latest["reason"] == "jump":
                return rd
            return None
        rd3 = wait_server(resumed_pos, "PDF resume jump position")
        (EVIDENCE / "reading-after-resume.json").write_text(json.dumps(rd3, indent=2))
        a3 = [x for x in rd3["assets"] if x["asset_id"] == asset_id][0]
        p3 = sorted(a3["positions"], key=lambda p: p["seq"])[-1]
        check("resume emits fixed_pages jump position at page 2",
              p3["kind"] == "fixed_pages" and p3["page"] == 2 and p3["global_offset"] == 1 and p3["reason"] == "jump",
              f"page={p3['page']} offset={p3['global_offset']} reason={p3['reason']} kind={p3['kind']}")

        # --- PDF contents, search, zoom and pan -------------------------------
        adb_shell("input", "tap", *TAP_PDF_CONTENTS)
        st, status_txt = wait_status(
            lambda x: x.get("epub_toc_open") == "1" and x.get("epub_toc_count") == "3",
            "PDF contents panel open")
        (EVIDENCE / "status-pdf-toc-open.txt").write_text(status_txt)
        check("Contents lists the PDF outline with page numbers",
              st.get("epub_toc_titles") == "Introduction@1 | Chapter Two@2 | Details@2",
              st.get("epub_toc_titles"))
        screenshot("07-pdf-toc-open.png")
        adb_shell("input", "tap", *TAP_PDF_TOC_FIRST)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "1" and x.get("epub_toc_open") == "0"
            and x.get("pdf_image_ready") == "1" and x.get("pdf_image_page") == "0",
            "PDF contents jump to page 1")
        (EVIDENCE / "status-pdf-toc-jump.txt").write_text(status_txt)
        check("PDF contents entry jumps to page 1 and closes the panel",
              st.get("reader_page") == "1" and st.get("reader_range_start") == "0"
              and st.get("reader_range_end") == "1" and st.get("epub_toc_open") == "0")
        screenshot("08-pdf-toc-jump.png")

        adb_shell("input", "tap", *TAP_PDF_SEARCH)
        st, status_txt = wait_status(lambda x: x.get("epub_search_open") == "1", "PDF search panel open")
        screenshot("09-pdf-search-open.png")
        adb_shell("input", "tap", *TAP_PDF_SEARCH_FIELD)
        time.sleep(0.3)
        adb_shell("input", "text", "second%spage")
        st, status_txt = wait_status(lambda x: x.get("epub_search_query") == "second page", "PDF search query typed")
        adb_shell("input", "tap", *TAP_PDF_SEARCH_FIND)
        st, status_txt = wait_status(
            lambda x: x.get("epub_search_ran") == "1" and x.get("epub_search_hits") == "1"
            and x.get("epub_search_index") == "0" and x.get("reader_page") == "2"
            and x.get("pdf_image_ready") == "1" and x.get("pdf_image_page") == "1",
            "PDF search result and jump to page 2")
        (EVIDENCE / "status-pdf-search-result.txt").write_text(status_txt)
        check("PDF search finds 'second page' on page 2 and jumps there",
              st.get("epub_search_hits") == "1" and "1 of 1" in st.get("epub_search_result", "")
              and "p.2" in st.get("epub_search_result", "") and st.get("reader_page") == "2",
              st.get("epub_search_result"))
        screenshot("10-pdf-search-result.png")
        adb_shell("input", "tap", *TAP_PDF_SEARCH)
        st, status_txt = wait_status(lambda x: x.get("epub_search_open") == "0", "PDF search panel closed")
        check("PDF search toggle closes the search panel", st.get("epub_search_open") == "0")

        rc0 = int(st.get("pdf_render_count", "0"))
        adb_shell("input", "tap", *TAP_PDF_ZOOM_IN)
        st, status_txt = wait_status(
            lambda x: x.get("pdf_zoom_percent") == "125"
            and int(x.get("pdf_render_count", "0")) >= rc0 + 1
            and x.get("pdf_image_ready") == "1" and x.get("pdf_image_w") == "2048"
            and x.get("pdf_image_h") == "1536",
            "PDF zoom 125% re-render")
        check("Zoom + renders 125% at 2048x1536", st.get("pdf_zoom_percent") == "125"
              and st.get("pdf_image_w") == "2048" and st.get("pdf_image_h") == "1536")
        adb_shell("input", "tap", *TAP_PDF_ZOOM_IN)
        rc1 = int(st.get("pdf_render_count", "0"))
        st, status_txt = wait_status(
            lambda x: x.get("pdf_zoom_percent") == "150"
            and int(x.get("pdf_render_count", "0")) >= rc1 + 1
            and x.get("pdf_image_ready") == "1",
            "PDF zoom 150% re-render")
        screenshot("11-pdf-zoomed.png")
        rc_pan = int(st.get("pdf_render_count", "0"))
        adb_shell("input", "tap", *TAP_PDF_PAN_LEFT)
        wait_status(lambda x: x.get("pdf_pan_x") == "400", "PDF pan left")
        adb_shell("input", "tap", *TAP_PDF_PAN_RIGHT)
        wait_status(lambda x: x.get("pdf_pan_x") == "500", "PDF pan right to center")
        adb_shell("input", "tap", *TAP_PDF_PAN_RIGHT)
        wait_status(lambda x: x.get("pdf_pan_x") == "600", "PDF pan right")
        adb_shell("input", "tap", *TAP_PDF_PAN_UP)
        wait_status(lambda x: x.get("pdf_pan_y") == "400", "PDF pan up")
        adb_shell("input", "tap", *TAP_PDF_PAN_DOWN)
        st, status_txt = wait_status(
            lambda x: x.get("pdf_pan_y") == "500" and x.get("pdf_pan_x") == "600"
            and int(x.get("pdf_render_count", "0")) >= rc_pan + 1 and x.get("pdf_image_ready") == "1",
            "PDF pan down and re-render")
        (EVIDENCE / "status-pdf-zoomed-panned.txt").write_text(status_txt)
        check("Pan buttons move the 150% viewport and clamp around center",
              st.get("pdf_zoom_percent") == "150" and st.get("pdf_pan_x") == "600" and st.get("pdf_pan_y") == "500",
              f"zoom={st.get('pdf_zoom_percent')} pan={st.get('pdf_pan_x')},{st.get('pdf_pan_y')}")
        screenshot("12-pdf-panned.png")
        check("Pan re-render changes the zoomed page raster",
              (SHOTS / "12-pdf-panned.png").read_bytes() != (SHOTS / "11-pdf-zoomed.png").read_bytes())
        adb_shell("input", "tap", *TAP_PDF_ZOOM_OUT)
        st, status_txt = wait_status(lambda x: x.get("pdf_zoom_percent") == "125", "PDF zoom out to 125%")
        rc2 = int(st.get("pdf_render_count", "0"))
        adb_shell("input", "tap", *TAP_PDF_ZOOM_OUT)
        st, status_txt = wait_status(
            lambda x: x.get("pdf_zoom_percent") == "100" and x.get("pdf_pan_x") == "500"
            and x.get("pdf_pan_y") == "500" and int(x.get("pdf_render_count", "0")) >= rc2 + 1
            and x.get("pdf_image_ready") == "1" and x.get("pdf_image_w") == "1024"
            and x.get("pdf_image_h") == "768",
            "PDF zoom out to 100%")
        (EVIDENCE / "status-pdf-zoom-reset.txt").write_text(status_txt)
        check("Zoom - returns to 100% with centered pan and 1024x768 raster",
              st.get("pdf_zoom_percent") == "100" and st.get("pdf_pan_x") == "500"
              and st.get("pdf_pan_y") == "500" and st.get("pdf_image_w") == "1024"
              and st.get("pdf_image_h") == "768")
        adb_shell("input", "tap", *TAP_PDF_ZOOM_IN)
        st, status_txt = wait_status(
            lambda x: x.get("pdf_zoom_percent") == "125" and x.get("pdf_image_ready") == "1",
            "PDF zoom in before reset")
        rc_reset = int(st.get("pdf_render_count", "0"))
        adb_shell("input", "tap", *TAP_PDF_ZOOM_RESET)
        st, status_txt = wait_status(
            lambda x: x.get("pdf_zoom_percent") == "100" and x.get("pdf_pan_x") == "500"
            and x.get("pdf_pan_y") == "500" and int(x.get("pdf_render_count", "0")) >= rc_reset + 1
            and x.get("pdf_image_ready") == "1" and x.get("pdf_image_w") == "1024"
            and x.get("pdf_image_h") == "768",
            "PDF zoom reset button")
        check("100% reset button restores centered 100% raster",
              st.get("pdf_zoom_percent") == "100" and st.get("pdf_pan_x") == "500"
              and st.get("pdf_pan_y") == "500" and st.get("pdf_image_w") == "1024"
              and st.get("pdf_image_h") == "768")

        # --- Crash/log/token/DB hygiene ---
        crash = crash_log()
        (EVIDENCE / "crash.log").write_text(crash)
        check("logcat crash buffer empty", crash.strip() == "", crash.strip()[:200])
        pid = pid_of()
        check("app process alive at end", pid != "")
        adb_out = adb("logcat", "-d", "--pid=" + pid, check_rc=False) if pid else ""
        (EVIDENCE / "app-logcat.txt").write_text(adb_out)
        check("app logcat has no FATAL/AndroidRuntime crash",
              "FATAL EXCEPTION" not in adb_out and "AndroidRuntime" not in adb_out)
        check("no token/ciphertext in app logcat", enc not in adb_out and "sng_" not in adb_out)
        check("no token/ciphertext in status.txt", enc not in status_txt and "sng_" not in status_txt)
        server_log = (RUN_DIR / "server.log").read_text(errors="replace")
        (EVIDENCE / "server.log").write_text(server_log)
        check("server log contains no bearer token/ciphertext", enc not in server_log and "sng_" not in server_log)
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        rows = con.execute("select id, token_hash from devices").fetchall()
        con.close()
        check("relaunch reused device token (one device row, 64-hex hash only)",
              len(rows) == 1 and rows[0][0] == device_id and len(rows[0][1]) == 64
              and all(c in "0123456789abcdef" for c in rows[0][1]) and rows[0][1] != enc and "sng_" not in rows[0][1],
              f"rows={len(rows)}")

        passed = sum(1 for _, ok, _ in checks if ok)
        log("")
        log(f"SUMMARY: {passed}/{len(checks)} checks passed, {len(checks) - passed} failed")
        log("Evidence: evidence/pdf/pdf-runtime-test.txt, evidence/pdf/shots/*.png, evidence/pdf/*.json")
        return 0
    except Exception as e:
        log(f"ERROR: {e}")
        try:
            crash = crash_log()
            (EVIDENCE / "crash.log").write_text(crash)
            pid = pid_of()
            if pid:
                (EVIDENCE / "app-logcat.txt").write_text(adb("logcat", "-d", "--pid=" + pid, check_rc=False))
        except Exception:
            pass
        log(f"SUMMARY: FAILED ({len(checks)} checks attempted)")
        return 1
    finally:
        if server is not None:
            try:
                server.terminate()
                server.wait(timeout=5)
            except Exception:
                try:
                    server.kill()
                except Exception:
                    pass
        stop_emulator()


if __name__ == "__main__":
    sys.exit(main())
