#!/usr/bin/env python3
"""End-to-end runtime verification for Redspine Reader Android EPUB reader + progress sync.

Starts the real Blood server on a temp SQLite DB, uploads fixtures/mini.epub through the real
upload/import/approve pipeline, sets authors via PATCH, pairs the Android app, opens the book,
reads/turns pages with controlled dwell, verifies server reading state and evidence, checks
resume after relaunch, and exercises outbox persistence + retry after a temporary offline period.
Evidence lands in packages/android/evidence/reader/ and screenshots in evidence/reader/shots/.
"""
import hashlib
import http.cookies
import json
import os
import re
import shutil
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
MINI_EPUB = ROOT.parent.parent / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub"
PKG = "dev.luis.redspine.app"
ACT = PKG + "/.RedspineActivity"
FILES = "/data/user/0/dev.luis.redspine.app/files"
CONF = FILES + "/redspine.conf"
STATUS = FILES + "/status.txt"
OUTBOX = FILES + "/outbox.txt"
PORT = int(os.environ.get("READER_RUNTIME_PORT", "18091"))
RUN_DIR = Path(os.environ.get("READER_RUNTIME_DIR", str(TMP_ROOT / "redspine-android-reader-rt")))
EVIDENCE = ROOT / "evidence" / "reader"
SHOTS = EVIDENCE / "shots"

# Tap coordinates for 1080x2400 @ 420dpi portrait.
TAP_READ_FIRST = (540, 820)
TAP_REFRESH = (284, 498)
TAP_PREV = (284, 2305)
TAP_NEXT = (794, 2305)
TAP_LIBRARY = (124, 290)
TAP_HIGHLIGHT = (284, 640)
TAP_READER_REFRESH = (794, 640)
TAP_CONTENTS = (284, 755)
TAP_SEARCH = (794, 755)
TAP_TOC_FIRST = (540, 870)
TAP_SEARCH_FIELD = (400, 880)
TAP_SEARCH_FIND = (900, 880)
TAP_SEARCH_NEXT = (794, 1045)
TAP_NOTE_FIELD = (540, 705)
TAP_SAVE_HIGHLIGHT = (284, 808)
TAP_DELETE_HIGHLIGHT = (540, 2085)
TAP_MARKS = (776, 292)
TAP_BOOKMARK_ADD = (949, 292)
TAP_BOOKMARK_JUMP = (290, 2110)
TAP_BOOKMARK_DELETE = (790, 2110)
LINE_TAP_YS = [900, 960, 980, 994, 1000, 1020, 1050, 1080, 1110, 1140, 1170, 1200, 1230, 1260]
NAV_Y = 2288
SHELL_NAV_LIBRARY_2 = 810
SHELL_BOOK_FIRST = (275, 1200)
SHELL_READ_BOOK = (500, 280)
SHELL_TOP_REFRESH = (770, 145)

log_lines = []
checks = []


def log(msg=""):
    print(msg, flush=True)
    log_lines.append(msg)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "reader-runtime-test.txt").write_text("\n".join(log_lines) + "\n")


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
    return adb("shell", *args, check_rc=check_rc, input_bytes=input_bytes, timeout=timeout)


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
    st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works_loaded") == "1",
                        "shared Library", timeout=12.0)
    return st


def shell_open_work_detail():
    st, _ = get_status()
    if not (st and st.get("shared_screen") == "work" and st.get("shared_work_detail_loaded") == "1"):
        shell_nav_library()
        adb_shell("input", "tap", *SHELL_BOOK_FIRST)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1",
                            "shared work detail", timeout=12.0)
    return st


def open_reader_with_retries(pred, desc, timeout=10.0):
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
        emu_log = open(str(TMP_ROOT / "redspine-emulator-reader.log"), "wb")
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


def start_server(extra_env=None):
    if RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True)
    env = os.environ.copy()
    env["REDSPINE_DB"] = str(RUN_DIR / "redspine.db")
    env["REDSPINE_WEB_DIR"] = str(RUN_DIR / "no-web-assets")
    if extra_env:
        env.update(extra_env)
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

    def upload_epub(self, path):
        data = Path(path).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        size = len(data)
        s, _, b = self.req("POST", "/api/v1/uploads", {"filename": Path(path).name, "byte_size": size, "sha256": sha})
        if s != 201:
            raise RuntimeError(f"upload create failed {s}: {b!r}")
        up = json.loads(b)
        uid = up["upload_id"]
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
        log(f"uploaded mini.epub ({size} bytes sha256 {sha[:12]}…) -> import {sid} state={state}")
        s, _, b = self.req("PATCH", f"/api/v1/imports/{sid}", {"authors": ["Ursula K. Le Guin"]})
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
    (EVIDENCE / "reader-runtime-test.txt").write_text("")
    log(f"Redspine Reader Android READING runtime test — {time.strftime('%Y-%m-%d %H:%M:%S %z')}")
    log(f"APK: {APK.relative_to(ROOT)} ({APK.stat().st_size} bytes, sha256 {hashlib.sha256(APK.read_bytes()).hexdigest()})")
    check("APK exists", APK.exists(), str(APK.relative_to(ROOT)))
    check("server binary exists", SERVER_BIN.exists(), str(SERVER_BIN))
    check("mini.epub fixture exists", MINI_EPUB.exists(), str(MINI_EPUB.relative_to(ROOT.parent.parent)))

    server = None
    try:
        ensure_emulator()
        server = start_server()
        db_path = RUN_DIR / "redspine.db"
        api = Api(PORT)

        s, _, b = api.req("POST", "/api/v1/setup", {"username": "owner", "password": "correct-horse-battery",
                                                     "server_name": "Android Reader Test Library", "library_name": "Reader Test"})
        check("server setup creates owner (201)", s == 201, f"status={s}")
        api.login("owner", "correct-horse-battery")
        appr, epub_sha = api.upload_epub(MINI_EPUB)
        work_id = appr["work_id"]
        asset_id = appr["asset_id"]

        # Pairing code for the app.
        code = api.pairing_code()
        log(f"pairing code created: {code}")

        out = adb("install", "-r", str(APK), timeout=120)
        check("adb install succeeds", "Success" in out, out.strip().splitlines()[-1])
        adb_shell("pm", "clear", PKG, check_rc=False)
        adb_shell("run-as", PKG, "mkdir", "-p", FILES)
        adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
        conf_text = f"server_url=http://127.0.0.1:{PORT}\npair_code={code}\ndevice_name=Android Reader\ntoken=\ndevice_id=\nreader_continuous=0\n"
        adb_shell(f"run-as {PKG} sh -c 'cat > {CONF}'", input_bytes=conf_text.encode())
        log("wrote files/redspine.conf with server_url + pair_code (no token); adb reverse active")
        stop_app()
        launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "paired shared shell with The Quiet River")
        (EVIDENCE / "status-after-pair.txt").write_text(status_txt)
        cfg_txt = adb_shell("run-as", PKG, "cat", CONF)
        cfg = parse_kv(cfg_txt)
        enc = cfg.get("token_enc", "")
        token = ""  # server API checks use the web-session cookie; token stays Keystore-encrypted
        device_id = cfg.get("device_id", "")
        check("app paired and saved encrypted token/device_id", enc.startswith("v1:") and cfg.get("token") is None and "sng_" not in cfg_txt and len(device_id) > 0,
              f"enc_len={len(enc)} device={device_id[:13]}…")
        st_detail = shell_open_work_detail()
        check("shared work detail shows uploaded work The Quiet River", "The Quiet River" in st_detail.get("shared_work_detail_title", ""), st_detail.get("shared_work_detail_title", ""))
        check("status.txt never contains token/ciphertext", enc not in status_txt and "sng_" not in status_txt)
        screenshot("01-catalog-quiet-river.png")

        # --- Open book -> download/paginate -> reader screen -------------------
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1"
            and x.get("reader_page_count", "0") != "0" and x.get("loading") == "0",
            "reader screen with pages", timeout=10.0)
        check("tapping Read book opens the EPUB reader", True, st.get("reader_title", ""))
        (EVIDENCE / "status-reader-open.txt").write_text(status_txt)
        log("--- files/status.txt on reader open ---\n" + status_txt.strip())
        check("reader loaded correct work/asset", st["reader_work_id"] == work_id and st["reader_asset_id"] == asset_id)
        check("reader paginated mini.epub into 4 pages", st["reader_page_count"] == "4", st["reader_page_count"])
        check("reader starts on page 1 of 4", st["reader_page"] == "1" and st["reader_range_start"] == "0" and st["reader_range_end"] == "302",
              f"page={st['reader_page']} range={st['reader_range_start']}..{st['reader_range_end']}")
        check("reader status exposes excerpt and progress", len(st["reader_excerpt"]) > 0 and st["reader_progression"] == "0",
              f"excerpt={st['reader_excerpt']!r}")
        check("status still never contains token/ciphertext", enc not in status_txt and "sng_" not in status_txt)
        cached = adb_shell("run-as", PKG, "ls", "-l", FILES + "/books", check_rc=False)
        check("EPUB cached app-privately under files/books/<asset>.epub", f"{asset_id}.epub" in cached, cached.strip())
        w, h = screenshot("02-reader-page1.png")
        check("reader screenshot portrait 1080x2400", (w, h) == (1080, 2400), f"{w}x{h}")

        # Initial open sync: position page 1 offset 0.
        def initial_pos():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            if len(a["positions"]) >= 1 and a["contiguous_frontier_end"] == 0:
                return rd
            return None
        rd0 = wait_server(initial_pos, "initial position.open sync")
        (EVIDENCE / "reading-after-open.json").write_text(json.dumps(rd0, indent=2))
        a0 = [x for x in rd0["assets"] if x["asset_id"] == asset_id][0]
        p0 = sorted(a0["positions"], key=lambda p: p["seq"])[-1]
        check("initial position synced as page 1 global_offset 0 (open/jump)",
              p0["page"] == 1 and p0["global_offset"] == 0 and p0["kind"] == "epub_flow" and p0["reason"] in ("open", "jump"),
              f"reason={p0['reason']} seq={p0['seq']}")
        check("no evidence claimed before any dwell", a0["covered_units"] == 0 and len(a0["ranges"]) == 0,
              f"covered={a0['covered_units']}")
        page1_range = {"start": int(st["reader_range_start"]), "end": int(st["reader_range_end"])}
        sync_before = api.sync_status(token)["personal_seq"]

        # --- Dwell >= 2s, tap Next -> evidence for page 1 + position page 2 ---
        time.sleep(2.5)
        t_next_tap = time.time()
        adb_shell("input", "tap", *TAP_NEXT)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "2" and x.get("loading") == "0" and x.get("reader_page_count") == "4",
            "reader next page")
        (EVIDENCE / "status-reader-page2.txt").write_text(status_txt)
        log("--- files/status.txt after Next (dwell >=2s) ---\n" + status_txt.strip())
        check("Next advances to page 2 range 302..537",
              st["reader_page"] == "2" and st["reader_range_start"] == "302" and st["reader_range_end"] == "537" and st["reader_resumed"] == "0",
              f"page={st['reader_page']} range={st['reader_range_start']}..{st['reader_range_end']}")
        screenshot("03-reader-page2.png")

        def after_next():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            if a["covered_units"] == 302 and a["ranges"] == [page1_range]:
                return rd
            return None
        rd1 = wait_server(after_next, "evidence for page 1 and position page 2")
        (EVIDENCE / "reading-after-next.json").write_text(json.dumps(rd1, indent=2))
        a1 = [x for x in rd1["assets"] if x["asset_id"] == asset_id][0]
        check("server evidence ranges match page 1 canonical range", a1["ranges"] == [page1_range],
              f"ranges={a1['ranges']} expected=[{page1_range}]")
        check("server covered_units == 302 after 2s dwell on page 1", a1["covered_units"] == 302,
              f"covered={a1['covered_units']}")
        check("server contiguous frontier == 302", a1["contiguous_frontier_end"] == 302)
        p1 = sorted(a1["positions"], key=lambda p: p["seq"])[-1]
        check("server position advanced to page 2 with locator global_offset/progression",
              p1["page"] == 2 and p1["global_offset"] == 302 and p1["kind"] == "epub_flow"
              and p1["progression_milli"] == 302 * 1000 // 704 and p1["reason"] == "page_turn",
              f"page={p1['page']} offset={p1['global_offset']} prog={p1['progression_milli']} reason={p1['reason']}")
        sync_after_next = api.sync_status(token)
        (EVIDENCE / "sync-status-after-next.json").write_text(json.dumps(sync_after_next, indent=2))
        check("server personal_seq increased after page turn sync", sync_after_next["personal_seq"] > sync_before,
              f"{sync_before} -> {sync_after_next['personal_seq']}")
        log(f"server reading after Next: covered={a1['covered_units']} ranges={a1['ranges']} positions={[(p['page'], p['global_offset'], p['seq']) for p in sorted(a1['positions'], key=lambda p: p['seq'])]}")

        # --- Prev after a short dwell (<2s): position only, no extra evidence ---
        dwell_since_page2 = time.time() - t_next_tap
        log(f"elapsed since Next tap before Prev: {dwell_since_page2:.2f}s")
        seq_before_prev = sync_after_next["personal_seq"]
        adb_shell("input", "tap", *TAP_PREV)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "1" and x.get("loading") == "0",
            "reader back to page 1")
        screenshot("04-reader-page1-after-prev.png")

        def after_prev():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 1 and api.sync_status(token)["personal_seq"] > seq_before_prev:
                return rd
            return None
        rd2 = wait_server(after_prev, "position sync after Prev")
        (EVIDENCE / "reading-after-prev.json").write_text(json.dumps(rd2, indent=2))
        a2 = [x for x in rd2["assets"] if x["asset_id"] == asset_id][0]
        p2 = sorted(a2["positions"], key=lambda p: p["seq"])[-1]
        check("Prev syncs new position page 1 (short dwell)", p2["page"] == 1 and p2["global_offset"] == 0 and p2["reason"] == "page_turn",
              f"page={p2['page']} offset={p2['global_offset']} reason={p2['reason']} seq={p2['seq']}")
        check("short dwell adds NO evidence range/covered units",
              a2["covered_units"] == a1["covered_units"] and a2["ranges"] == a1["ranges"]
              and not any(r["start"] == 302 for r in a2["ranges"]),
              f"covered={a2['covered_units']} ranges={a2['ranges']}")
        check("Prev position increased position seq / personal_seq", p2["seq"] > p1["seq"]
              and api.sync_status(token)["personal_seq"] > seq_before_prev,
              f"pos_seq={p1['seq']}->{p2['seq']} personal={seq_before_prev}->{api.sync_status(token)['personal_seq']}")

        # --- Jump back to page 2 without 2s dwell, Back, relaunch and resume page 2 ---
        adb_shell("input", "tap", *TAP_NEXT)
        st, status_txt = wait_status(lambda x: x.get("reader_page") == "2" and x.get("loading") == "0",
                                     "page 2 again before Back")
        # Wait for position page 2 sync, but return must happen before 2s dwell on page 2.
        def pos_page2_again():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 2 and latest["global_offset"] == 302 and latest["seq"] > p2["seq"]:
                return rd
            return None
        wait_server(pos_page2_again, "position page 2 before leaving reader", timeout=5.0)
        adb_shell("input", "tap", *TAP_LIBRARY)
        st, status_txt = wait_status(
            lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work"
            and x.get("shared_work_detail_loaded") == "1",
            "shared work detail after reader")
        (EVIDENCE / "status-back-library.txt").write_text(status_txt)
        check("Library button returns to shared work detail", st.get("shared_screen") == "work")
        screenshot("05-catalog-after-back.png")

        stop_app()
        ms, _ = launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "1",
            "relaunch shared shell")
        log(f"relaunch shared shell loaded in {ms} ms")
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1"
            and x.get("loading") == "0" and x.get("reader_page") == "2",
            "resumed reader page 2", timeout=12.0)
        check("reopen resumes at server-saved page 2 offset 302",
              st["screen"] == "reader" and st["reader_page"] == "2" and st["reader_resumed"] == "1"
              and st["reader_range_start"] == "302" and st["reader_range_end"] == "537",
              f"page={st.get('reader_page')} resumed={st.get('reader_resumed')} range={st.get('reader_range_start')}..{st.get('reader_range_end')}")
        (EVIDENCE / "status-reader-resumed.txt").write_text(status_txt)
        log("--- files/status.txt after relaunch + reopen (resume) ---\n" + status_txt.strip())
        screenshot("06-reader-resumed-page2.png")
        # Wait for the resume jump position to sync.
        def resumed_pos():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 2 and latest["reason"] == "jump":
                return rd
            return None
        rd3 = wait_server(resumed_pos, "resume jump position")
        (EVIDENCE / "reading-after-resume.json").write_text(json.dumps(rd3, indent=2))
        a3 = [x for x in rd3["assets"] if x["asset_id"] == asset_id][0]
        p3 = sorted(a3["positions"], key=lambda p: p["seq"])[-1]
        check("resume emits position.update reason jump at saved page 2",
              p3["page"] == 2 and p3["global_offset"] == 302 and p3["reason"] == "jump",
              f"page={p3['page']} offset={p3['global_offset']} reason={p3['reason']}")

        # --- Offline outbox persistence and retry on Refresh -------------------
        time.sleep(2.4)  # dwell >=2s on resumed page 2
        adb("reverse", "--remove", f"tcp:{PORT}", check_rc=False)
        log("removed adb reverse to simulate offline reader")
        adb_shell("input", "tap", *TAP_NEXT)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "3" and x.get("outbox", "0") != "0" and x.get("sync_offline") == "1",
            "offline page turn queues outbox", timeout=15.0)
        (EVIDENCE / "status-offline-outbox.txt").write_text(status_txt)
        log("--- files/status.txt while offline after Next ---\n" + status_txt.strip())
        check("offline page turn keeps reader responsive and queues ops",
              st["screen"] == "reader" and st["reader_page"] == "3" and int(st["outbox"]) >= 2
              and st["sync_offline"] == "1" and len(st["sync_error"]) > 0,
              f"outbox={st['outbox']} sync_error={st['sync_error']}")
        outbox_disk = adb_shell("run-as", PKG, "cat", OUTBOX, check_rc=False)
        check("outbox persisted to app-private files/outbox.txt",
              len(outbox_disk.strip().splitlines()) == int(st["outbox"]) and "read.evidence" in outbox_disk,
              f"lines={len(outbox_disk.strip().splitlines())}")
        screenshot("07-reader-offline-page3.png")
        # Back to library (short dwell), restore network, Refresh retries outbox.
        adb_shell("input", "tap", *TAP_LIBRARY)
        st, status_txt = wait_status(
            lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work"
            and x.get("shared_work_detail_loaded") == "1",
            "shared work detail while still offline")
        check("offline outbox survives leaving reader", int(st["outbox"]) >= 2 and st["sync_offline"] == "1")
        adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
        log("restored adb reverse; tapping shared Refresh to retry outbox + shell")
        for _ in range(4):
            adb_shell("input", "tap", *SHELL_TOP_REFRESH)
            try:
                st, status_txt = wait_status(
                    lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work"
                    and x.get("outbox") == "0" and x.get("sync_valid") == "1"
                    and x.get("sync_offline") == "0",
                    "Refresh flushes outbox", timeout=10.0)
                break
            except AssertionError:
                pass
        (EVIDENCE / "status-after-offline-retry.txt").write_text(status_txt)
        log("--- files/status.txt after reconnect + Refresh ---\n" + status_txt.strip())
        check("Refresh retries and clears pending outbox", st["outbox"] == "0" and st["sync_offline"] == "0",
              f"outbox={st['outbox']} sync_error={st['sync_error']}")
        retry_status = api.sync_status(token)
        (EVIDENCE / "sync-status-final.json").write_text(json.dumps(retry_status, indent=2))

        def final_reading():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            if a["covered_units"] == 537 and a["ranges"] == [{"start": 0, "end": 537}]:
                return rd
            return None
        rd4 = wait_server(final_reading, "offline evidence flushed after retry")
        (EVIDENCE / "reading-final.json").write_text(json.dumps(rd4, indent=2))
        a4 = [x for x in rd4["assets"] if x["asset_id"] == asset_id][0]
        check("retried evidence covers page 1+2 [0,537) with 537 units", a4["covered_units"] == 537 and a4["ranges"] == [{"start": 0, "end": 537}],
              f"covered={a4['covered_units']} ranges={a4['ranges']}")
        latest4 = sorted(a4["positions"], key=lambda p: p["seq"])[-1]
        check("offline page 3 position flushed after retry", latest4["page"] == 3 and latest4["global_offset"] == 537,
              f"latest page={latest4['page']} offset={latest4['global_offset']} seq={latest4['seq']}")
        log(f"final server reading: covered={a4['covered_units']} ranges={a4['ranges']} frontier={a4['contiguous_frontier_end']} positions={[(p['page'], p['global_offset'], p['reason'], p['seq']) for p in sorted(a4['positions'], key=lambda p: p['seq'])]}")

        # --- Highlight / note annotations with sync ---------------------------
        log("--- highlight/note annotation flow ---")
        log(f"shared shell before highlight flow: {st.get('shared_screen')}")
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1"
            and x.get("loading") == "0" and x.get("highlights") == "0",
            "reader reopened for highlight flow", timeout=10.0)
        opened_hl = True
        check("reopen reader for highlight flow", opened_hl,
              f"page={st.get('reader_page')} range={st.get('reader_range_start')}..{st.get('reader_range_end')}")
        if st.get("reader_page") == "3":
            adb_shell("input", "tap", *TAP_NEXT)
            st, status_txt = wait_status(
                lambda x: x.get("reader_page") == "4" and x.get("loading") == "0",
                "reader page 4 before highlight")
            check("Next moves to text page 4 for line highlight", st["reader_page"] == "4",
                  f"page={st['reader_page']} range={st['reader_range_start']}..{st['reader_range_end']}")
        (EVIDENCE / "status-reader-before-highlight.txt").write_text(status_txt)
        screenshot("08-reader-before-highlight.png")

        # Enter highlight mode.
        mode_on = False
        for _ in range(3):
            adb_shell("input", "tap", *TAP_HIGHLIGHT)
            try:
                st, status_txt = wait_status(
                    lambda x: x.get("highlight_mode") == "1" and x.get("loading") == "0",
                    "highlight mode on", timeout=4.0)
                mode_on = True
                break
            except AssertionError:
                pass
        check("Highlight button enters highlight mode", mode_on, f"highlight_mode={st.get('highlight_mode')}")
        screenshot("09-highlight-mode.png")

        # Tap a text line to select it (single-line selection).
        selected = False
        for y in LINE_TAP_YS:
            adb_shell("input", "tap", 540, y)
            time.sleep(0.35)
            st, status_txt = get_status()
            if st and st.get("highlight_mode") == "1" and st.get("highlight_sel_start", "-1") != "-1" \
                    and st.get("highlight_sel_end", "-1") != "-1" and len(st.get("highlight_selection_quote", "")) > 0:
                selected = True
                break
        screenshot("10-highlight-selected.png")
        check("tapping a line selects a canonical line range", selected,
              f"line={st.get('highlight_sel_start')}..{st.get('highlight_sel_end')} quote={st.get('highlight_selection_quote')!r}")
        line_start = int(st["highlight_sel_start"])
        line_end = int(st["highlight_sel_end"])
        (EVIDENCE / "status-highlight-selected.txt").write_text(status_txt)

        # Focus the note field and type a short note via adb input text.
        adb_shell("input", "tap", *TAP_NOTE_FIELD)
        time.sleep(0.3)
        adb_shell("input", "text", "note42")
        st, status_txt = wait_status(lambda x: x.get("highlight_note") == "note42", "note field text")
        check("note field accepts adb input text", st.get("highlight_note") == "note42", st.get("highlight_note"))
        screenshot("11-highlight-note.png")

        # Save the highlight.
        sync_before_hl = api.sync_status(token)["personal_seq"]
        adb_shell("input", "tap", *TAP_SAVE_HIGHLIGHT)
        st, status_txt = wait_status(
            lambda x: x.get("highlights") == "1" and x.get("highlight_mode") == "0"
            and x.get("highlights_on_page") == "1" and x.get("loading") == "0",
            "highlight saved locally")
        (EVIDENCE / "status-highlight-saved.txt").write_text(status_txt)
        log("--- files/status.txt after saving highlight ---\n" + status_txt.strip())
        check("Save highlight creates one local highlight and exits mode",
              st["highlights"] == "1" and st["highlight_mode"] == "0" and st["highlights_on_page"] == "1",
              f"highlights={st['highlights']} on_page={st['highlights_on_page']}")
        hl_list = st.get("highlight_list", "")
        check("status.txt highlight list shows quote, line range and note",
              "note42" in hl_list and "|" in hl_list and len(st.get("highlight_selection_quote", "")) == 0,
              f"highlight_list={hl_list!r}")
        parts = hl_list.split("|")
        check("highlight list has annotation id, canonical range, quote and note", len(parts) >= 4,
              f"parts={parts}")
        ann_id = parts[0]
        range_start, range_end = [int(v) for v in parts[1].split("-")]
        saved_quote = parts[2]
        saved_note = parts[3]
        check("highlight annotation id is UUIDv7 and range is valid canonical offsets",
              len(ann_id) == 36 and ann_id[14] == "7" and 0 <= range_start < range_end <= 704
              and saved_note == "note42" and len(saved_quote) > 0,
              f"id={ann_id} range={range_start}..{range_end} quote={saved_quote!r} note={saved_note!r}")
        screenshot("12-highlight-saved.png")

        def created_annotation():
            rd = api.work_reading(token, work_id)
            for a in rd.get("annotations", []):
                if a.get("annotation_id") == ann_id and not a.get("deleted"):
                    return rd if (a.get("asset_id") == asset_id and a.get("kind") == "highlight"
                                  and a.get("range") == {"start": range_start, "end": range_end}
                                  and a.get("quote") == saved_quote and a.get("note") == saved_note
                                  and a.get("style") == "yellow"
                                  and a.get("anchor") == f"lines:{line_start}-{line_end}"
                                  and a.get("chapter_title") == "ch3.xhtml"
                                  and a.get("conflict_of") == "") else None
            return None
        rd_hl = wait_server(created_annotation, "annotation.create synced")
        (EVIDENCE / "reading-after-highlight.json").write_text(json.dumps(rd_hl, indent=2))
        hl_entry = [a for a in rd_hl["annotations"] if a["annotation_id"] == ann_id][0]
        check("server reading returns synced highlight with matching range/quote/note/anchor",
              hl_entry["asset_id"] == asset_id and hl_entry["kind"] == "highlight"
              and hl_entry["range"] == {"start": range_start, "end": range_end}
              and hl_entry["quote"] == saved_quote and hl_entry["note"] == "note42"
              and hl_entry["style"] == "yellow" and hl_entry["anchor"] == f"lines:{line_start}-{line_end}"
              and hl_entry["chapter_title"] == "ch3.xhtml" and not hl_entry["deleted"],
              f"entry={hl_entry}")
        sync_after_create = api.sync_status(token)
        (EVIDENCE / "sync-status-after-highlight.json").write_text(json.dumps(sync_after_create, indent=2))
        check("server personal_seq advanced after annotation.create",
              sync_after_create["personal_seq"] > sync_before_hl,
              f"{sync_before_hl} -> {sync_after_create['personal_seq']}")
        outbox_after_create = adb_shell("run-as", PKG, "cat", OUTBOX, check_rc=False)
        check("annotation.create accepted cleared from outbox",
              st.get("outbox") == "0" and ann_id not in outbox_after_create,
              f"outbox={st.get('outbox')} disk={outbox_after_create.strip()!r}")

        # Navigate away/back: reopen reader and verify annotation loaded from /reading.
        adb_shell("input", "tap", *TAP_LIBRARY)
        st, status_txt = wait_status(
            lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work"
            and x.get("shared_work_detail_loaded") == "1",
            "shared work detail after highlight")
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1"
            and x.get("loading") == "0" and x.get("highlights") == "1"
            and x.get("highlights_on_page") == "1",
            "highlight reloaded from server reading", timeout=10.0)
        reopened = True
        (EVIDENCE / "status-highlight-reloaded.txt").write_text(status_txt)
        log("--- files/status.txt after Library + reopen (highlight reloaded) ---\n" + status_txt.strip())
        check("highlight persists across Library + reopen (loaded from /reading)",
              reopened and st.get("highlights") == "1" and st.get("highlights_on_page") == "1"
              and ann_id in st.get("highlight_list", "") and "note42" in st.get("highlight_list", ""),
              f"highlights={st.get('highlights')} on_page={st.get('highlights_on_page')} list={st.get('highlight_list')!r}")
        screen01 = st.get("reader_page")
        screenshot("13-highlight-reloaded.png")

        # Refresh reader via GET /reading again.
        fetch_before = int(st.get("reading_annotations_fetches", "0"))
        adb_shell("input", "tap", *TAP_READER_REFRESH)
        st, status_txt = wait_status(
            lambda x: int(x.get("reading_annotations_fetches", "0")) > fetch_before and x.get("loading") == "0",
            "reader refresh fetches reading")
        check("Reader Refresh fetches /reading while keeping highlight visible",
              st.get("highlights") == "1" and int(st.get("reading_annotations_fetches", "0")) > fetch_before,
              f"fetches={st.get('reading_annotations_fetches')} highlights={st.get('highlights')}")
        (EVIDENCE / "status-highlight-refreshed.txt").write_text(status_txt)

        # Delete the highlight; verify local removal, server delete op and seq advance.
        sync_before_delete = api.sync_status(token)["personal_seq"]
        adb_shell("input", "tap", *TAP_DELETE_HIGHLIGHT)
        st, status_txt = wait_status(
            lambda x: x.get("highlights") == "0" and x.get("highlight_mode") == "0"
            and x.get("loading") == "0" and x.get("outbox") == "0",
            "highlight deleted locally and synced")
        (EVIDENCE / "status-highlight-deleted.txt").write_text(status_txt)
        log("--- files/status.txt after deleting highlight ---\n" + status_txt.strip())
        check("Delete highlight removes it locally and syncs delete",
              st.get("highlights") == "0" and st.get("highlight_list") == "" and st.get("outbox") == "0",
              f"highlights={st.get('highlights')} outbox={st.get('outbox')} last={st.get('last_sync_result')}")
        screenshot("14-highlight-deleted.png")

        def deleted_annotation():
            rd = api.work_reading(token, work_id)
            active = [a for a in rd.get("annotations", []) if a.get("annotation_id") == ann_id and not a.get("deleted")]
            if len(active) == 0 and api.sync_status(token)["personal_seq"] > sync_before_delete:
                return rd
            return None
        rd_del = wait_server(deleted_annotation, "annotation.delete synced")
        (EVIDENCE / "reading-after-delete.json").write_text(json.dumps(rd_del, indent=2))
        remaining = [a for a in rd_del.get("annotations", []) if a.get("annotation_id") == ann_id]
        check("server reading no longer returns active deleted highlight (tombstone only)",
              all(a.get("deleted") for a in remaining),
              f"remaining={remaining}")
        sync_after_delete = api.sync_status(token)
        (EVIDENCE / "sync-status-after-delete.json").write_text(json.dumps(sync_after_delete, indent=2))
        check("server personal_seq advanced after annotation.delete",
              sync_after_delete["personal_seq"] > sync_before_delete,
              f"{sync_before_delete} -> {sync_after_delete['personal_seq']}")
        # Refresh again after deletion: tombstoned/ deleted server entry must stay hidden.
        fetch_before2 = int(st.get("reading_annotations_fetches", "0"))
        adb_shell("input", "tap", *TAP_READER_REFRESH)
        st, status_txt = wait_status(
            lambda x: int(x.get("reading_annotations_fetches", "0")) > fetch_before2 and x.get("loading") == "0",
            "reader refresh after delete")
        check("deleted highlight stays hidden after reader refresh (tombstone ignored)",
              st.get("highlights") == "0" and st.get("highlight_list") == "",
              f"highlights={st.get('highlights')} list={st.get('highlight_list')!r}")
        (EVIDENCE / "status-highlight-after-delete-refresh.txt").write_text(status_txt)

        # --- EPUB contents (TOC) and in-book search ---------------------------
        adb_shell("input", "tap", *TAP_CONTENTS)
        st, status_txt = wait_status(
            lambda x: x.get("epub_toc_open") == "1" and x.get("epub_toc_count") == "4"
            and "The Quiet River@1" in x.get("epub_toc_titles", "")
            and "Chapter Three@4" in x.get("epub_toc_titles", ""),
            "EPUB contents panel open")
        (EVIDENCE / "status-epub-toc-open.txt").write_text(status_txt)
        check("Contents lists 4 EPUB chapters with page numbers",
              st.get("epub_toc_titles") == "The Quiet River@1 | Maps and Marks@2 | Plate@3 | Chapter Three@4",
              st.get("epub_toc_titles"))
        screenshot("15-epub-contents.png")

        adb_shell("input", "tap", *TAP_TOC_FIRST)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "1" and x.get("epub_toc_open") == "0"
            and x.get("reader_range_start") == "0" and x.get("reader_range_end") == "302",
            "TOC jump to first chapter")
        (EVIDENCE / "status-epub-toc-jump.txt").write_text(status_txt)
        check("TOC entry jumps to The Quiet River page 1 and closes contents",
              st.get("reader_page") == "1" and st.get("reader_range_start") == "0" and st.get("epub_toc_open") == "0")
        screenshot("16-epub-toc-jump.png")

        def toc_jump_pos():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 1 and latest["global_offset"] == 0 and latest["reason"] == "jump":
                return rd
            return None
        rd_toc = wait_server(toc_jump_pos, "TOC jump position synced")
        (EVIDENCE / "reading-after-toc-jump.json").write_text(json.dumps(rd_toc, indent=2))
        check("TOC jump syncs position.update reason jump page 1 offset 0", True)

        adb_shell("input", "tap", *TAP_SEARCH)
        st, status_txt = wait_status(lambda x: x.get("epub_search_open") == "1", "EPUB search panel open")
        screenshot("17-epub-search-open.png")
        adb_shell("input", "tap", *TAP_SEARCH_FIELD)
        time.sleep(0.3)
        adb_shell("input", "text", "quiet%sriver")
        st, status_txt = wait_status(lambda x: x.get("epub_search_query") == "quiet river", "search query typed")
        adb_shell("input", "tap", *TAP_SEARCH_FIND)
        st, status_txt = wait_status(
            lambda x: x.get("epub_search_ran") == "1" and x.get("epub_search_hits") == "3"
            and x.get("epub_search_index") == "0" and x.get("reader_page") == "1",
            "EPUB search results and jump to first hit")
        (EVIDENCE / "status-epub-search-results.txt").write_text(status_txt)
        check("Search 'quiet river' finds 3 pages and jumps to first hit page 1",
              st.get("epub_search_hits") == "3" and st.get("epub_search_index") == "0"
              and st.get("reader_page") == "1" and "1 of 3" in st.get("epub_search_result", "")
              and "p.1:" in st.get("epub_search_result", ""),
              st.get("epub_search_result"))
        screenshot("18-epub-search-results.png")

        adb_shell("input", "tap", *TAP_SEARCH_NEXT)
        st, status_txt = wait_status(
            lambda x: x.get("epub_search_index") == "1" and x.get("reader_page") == "2",
            "next search hit jumps to page 2")
        (EVIDENCE / "status-epub-search-next.txt").write_text(status_txt)
        check("Next hit advances to page 2 (2 of 3)",
              st.get("epub_search_index") == "1" and st.get("reader_page") == "2"
              and "2 of 3" in st.get("epub_search_result", ""), st.get("epub_search_result"))
        screenshot("19-epub-search-next-hit.png")

        def search_jump_pos():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 2 and latest["global_offset"] == 302 and latest["reason"] == "jump":
                return rd
            return None
        rd_search = wait_server(search_jump_pos, "search hit jump position synced")
        (EVIDENCE / "reading-after-search-jump.json").write_text(json.dumps(rd_search, indent=2))
        check("Search hit jump syncs position.update reason jump page 2 offset 302", True)

        adb_shell("input", "tap", *TAP_SEARCH)
        st, status_txt = wait_status(lambda x: x.get("epub_search_open") == "0", "EPUB search panel closed")
        check("Search toggle closes the search panel", st.get("epub_search_open") == "0")

        # --- EPUB bookmarks ---------------------------------------------------
        sync_before_bm = api.sync_status(token)["personal_seq"]
        adb_shell("input", "tap", *TAP_BOOKMARK_ADD)
        st, status_txt = wait_status(
            lambda x: x.get("bookmarks") == "1" and x.get("bookmarks_on_page") == "1"
            and x.get("bookmark_panel_open") == "1" and x.get("outbox") == "0"
            and x.get("loading") == "0" and x.get("bookmark_error") == "",
            "bookmark added and synced")
        (EVIDENCE / "status-bookmark-saved.txt").write_text(status_txt)
        bm_parts = st.get("bookmark_list", "").split("|")
        bm_id = bm_parts[0] if bm_parts else ""
        check("Bookmark creates one page bookmark and opens panel",
              st.get("bookmarks") == "1" and st.get("bookmarks_on_page") == "1"
              and st.get("bookmark_panel_open") == "1" and len(bm_parts) >= 4
              and bm_parts[1] == "302-303" and bm_parts[2] == "page:2"
              and bm_parts[3] == "Maps and Marks",
              f"bookmarks={st.get('bookmarks')} list={st.get('bookmark_list')!r}")
        check("bookmark annotation id is UUIDv7", len(bm_id) == 36 and bm_id[14] == "7", bm_id)
        screenshot("20-epub-bookmark-saved.png")

        def created_bookmark():
            rd = api.work_reading(token, work_id)
            for a in rd.get("annotations", []):
                if a.get("annotation_id") == bm_id and not a.get("deleted"):
                    return rd if (a.get("asset_id") == asset_id and a.get("kind") == "bookmark"
                                  and a.get("anchor") == "page:2" and a.get("range") == {"start": 302, "end": 303}
                                  and a.get("quote") == "Maps and Marks" and a.get("chapter_title") == "ch2.xhtml") else None
            return None
        rd_bm = wait_server(created_bookmark, "bookmark.create synced")
        (EVIDENCE / "reading-after-bookmark.json").write_text(json.dumps(rd_bm, indent=2))
        sync_after_bm = api.sync_status(token)
        check("server reading returns synced page bookmark with page anchor and single-unit range",
              sync_after_bm["personal_seq"] > sync_before_bm,
              f"seq {sync_before_bm} -> {sync_after_bm['personal_seq']}")
        outbox_after_bm = adb_shell("run-as", PKG, "cat", OUTBOX, check_rc=False)
        check("bookmark op accepted cleared from outbox", st.get("outbox") == "0" and bm_id not in outbox_after_bm)

        # Reopen the reader: bookmark is loaded from /reading and stays distinct from highlights.
        adb_shell("input", "tap", *TAP_LIBRARY)
        st, status_txt = wait_status(
            lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work"
            and x.get("shared_work_detail_loaded") == "1",
            "shared work detail after bookmark")
        st, status_txt = open_reader_with_retries(
            lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1"
            and x.get("loading") == "0" and x.get("bookmarks") == "1"
            and bm_id in x.get("bookmark_list", "") and x.get("highlights") == "0",
            "bookmark reloaded from server reading", timeout=10.0)
        reopened = True
        (EVIDENCE / "status-bookmark-reloaded.txt").write_text(status_txt)
        check("bookmark persists across Library + reopen and is not counted as a highlight",
              reopened and st.get("bookmarks") == "1" and st.get("highlights") == "0"
              and "page:2" in st.get("bookmark_list", ""),
              f"bookmarks={st.get('bookmarks')} highlights={st.get('highlights')} list={st.get('bookmark_list')!r}")
        adb_shell("input", "tap", *TAP_MARKS)
        st, status_txt = wait_status(lambda x: x.get("bookmark_panel_open") == "1",
                                     "bookmarks panel opened")
        screenshot("21-epub-bookmarks-panel.png")
        check("Marks button opens the bookmarks panel", st.get("bookmark_panel_open") == "1")
        # Jump from another page: Prev to page 1, then tap Jump in the panel.
        adb_shell("input", "tap", *TAP_PREV)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "1" and x.get("bookmark_panel_open") == "1"
            and x.get("loading") == "0", "moved to page 1 with bookmarks panel open")
        adb_shell("input", "tap", *TAP_BOOKMARK_JUMP)
        st, status_txt = wait_status(
            lambda x: x.get("reader_page") == "2" and x.get("bookmark_panel_open") == "0"
            and x.get("loading") == "0", "bookmark jump to page 2")
        check("Jump bookmark goes to page 2 and closes the panel",
              st.get("reader_page") == "2" and st.get("bookmark_panel_open") == "0"
              and st.get("reader_range_start") == "302", st.get("reader_page"))

        def bookmark_jump_pos():
            rd = api.work_reading(token, work_id)
            a = [x for x in rd["assets"] if x["asset_id"] == asset_id][0]
            latest = sorted(a["positions"], key=lambda p: p["seq"])[-1]
            if latest["page"] == 2 and latest["global_offset"] == 302 and latest["reason"] == "jump":
                return rd
            return None
        rd_bm_jump = wait_server(bookmark_jump_pos, "bookmark jump position synced")
        (EVIDENCE / "reading-after-bookmark-jump.json").write_text(json.dumps(rd_bm_jump, indent=2))
        check("Bookmark jump syncs position.update reason jump page 2 offset 302", True)

        # Delete the bookmark from the panel and verify server tombstone.
        sync_before_bm_del = api.sync_status(token)["personal_seq"]
        adb_shell("input", "tap", *TAP_MARKS)
        st, status_txt = wait_status(lambda x: x.get("bookmark_panel_open") == "1",
                                     "bookmarks panel reopened for delete")
        adb_shell("input", "tap", *TAP_BOOKMARK_DELETE)
        st, status_txt = wait_status(
            lambda x: x.get("bookmarks") == "0" and x.get("bookmark_list") == ""
            and x.get("outbox") == "0" and x.get("loading") == "0",
            "bookmark deleted locally and synced")
        (EVIDENCE / "status-bookmark-deleted.txt").write_text(status_txt)
        check("Delete bookmark removes it locally and syncs delete",
              st.get("bookmarks") == "0" and st.get("bookmark_list") == ""
              and st.get("bookmarks_on_page") == "0" and st.get("outbox") == "0",
              f"bookmarks={st.get('bookmarks')} outbox={st.get('outbox')}")
        screenshot("22-epub-bookmark-deleted.png")

        def deleted_bookmark():
            rd = api.work_reading(token, work_id)
            active = [a for a in rd.get("annotations", []) if a.get("annotation_id") == bm_id and not a.get("deleted")]
            if len(active) == 0 and api.sync_status(token)["personal_seq"] > sync_before_bm_del:
                return rd
            return None
        rd_bm_del = wait_server(deleted_bookmark, "bookmark.delete synced")
        (EVIDENCE / "reading-after-bookmark-delete.json").write_text(json.dumps(rd_bm_del, indent=2))
        bm_remaining = [a for a in rd_bm_del.get("annotations", []) if a.get("annotation_id") == bm_id]
        check("server reading no longer returns active bookmark (tombstone only)",
              all(a.get("deleted") for a in bm_remaining), f"remaining={bm_remaining}")

        # --- Crash / log / token / DB checks ----------------------------------
        crash = crash_log()
        (EVIDENCE / "crash.log").write_text(crash)
        check("logcat crash buffer empty", crash.strip() == "", crash.strip()[:200])
        pid = pid_of()
        check("app process alive at end", pid != "")
        adb_out = adb("logcat", "-d", "--pid=" + pid, check_rc=False) if pid else ""
        filtered = "\n".join(line for line in adb_out.splitlines() if "MESA" not in line)
        (EVIDENCE / "app-logcat.txt").write_text(filtered)
        check("app logcat has no FATAL/AndroidRuntime crash",
              "FATAL EXCEPTION" not in adb_out and "AndroidRuntime" not in adb_out)
        check("no token/ciphertext in app logcat", enc not in adb_out and "sng_" not in adb_out)
        check("no token/ciphertext in status.txt at end", enc not in status_txt and "sng_" not in status_txt)
        all_reading_txt = "".join(p.read_text() for p in EVIDENCE.glob("*.txt"))
        check("no token/ciphertext in any evidence text file", enc not in all_reading_txt and "sng_" not in all_reading_txt)
        # DB: two devices (one from auto-pair; relaunch reused token), only token hash stored.
        import sqlite3
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        rows = con.execute("select id, token_hash from devices").fetchall()
        con.close()
        check("relaunch reused device token (no duplicate device row)", len(rows) == 1 and rows[0][0] == device_id,
              f"rows={len(rows)}")
        check("server stores 64-hex token hash only (not ciphertext)", rows and len(rows[0][1]) == 64
              and all(c in "0123456789abcdef" for c in rows[0][1]) and rows[0][1] != enc and "sng_" not in rows[0][1])
        server_log = (RUN_DIR / "server.log").read_text(errors="replace")
        (EVIDENCE / "server.log").write_text(server_log)
        check("server log contains no bearer token/ciphertext", enc not in server_log and "sng_" not in server_log)

        passed = sum(1 for _, ok, _ in checks if ok)
        log("")
        log(f"SUMMARY: {passed}/{len(checks)} checks passed, {len(checks) - passed} failed")
        log("Evidence: evidence/reader/reader-runtime-test.txt, evidence/reader/shots/*.png, evidence/reader/*.txt/json")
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
