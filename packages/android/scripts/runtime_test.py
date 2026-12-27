#!/usr/bin/env python3
"""End-to-end runtime verification for Redspine Reader Android (v0.2.0).

Starts the real Blood server on a temp SQLite DB (port 18090 by default), boots the
redspine35x Android 15 emulator headless if needed, installs artifacts/redspine-android-debug.apk,
and drives the app through: config auto-pair into the shared client shell, shared Library/work
detail title fetch and overview, token hash DB checks, shared Refresh after a server-side work
add, relaunch token reuse, landscape rotation, shared Library check, shared Options Unpair,
manual Pair-button pairing via typed native fields (printable-key bridge), a 401 re-pair failure,
and recovery with a fresh code. Evidence lands in packages/android/evidence/.

Assumes the official 1080x2400 @ 420dpi AVD 'redspine35x' (x86_64 image with ARM64
translation). Tap coordinates below are for that screen.
"""
import hashlib
import http.cookies
import json
import os
import re
import shutil
import signal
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
PKG = "dev.luis.redspine.app"
ACT = PKG + "/.RedspineActivity"
FILES = "/data/user/0/dev.luis.redspine.app/files"
CONF = FILES + "/redspine.conf"
STATUS = FILES + "/status.txt"
PORT = int(os.environ.get("RUNTIME_PORT", "18090"))
RUN_DIR = Path(os.environ.get("RUNTIME_DIR", str(TMP_ROOT / "redspine-android-rt")))
EVIDENCE = ROOT / "evidence"
SHOTS = EVIDENCE / "screenshots"

# Tap targets for 1080x2400 @ 420dpi (portrait).
NAV_Y = 2288
NAV_OPTIONS_X = 960
SHELL_TOP_REFRESH = (770, 145)
SHELL_NAV_LIBRARY_2 = 810
SHELL_BOOK_FIRST = (275, 1200)
TAP_SERVER_URL = (540, 358)
TAP_PAIR_CODE = (540, 516)
TAP_PAIR_BUTTON = (540, 834)

log_lines = []
checks = []


def log(msg=""):
    print(msg, flush=True)
    log_lines.append(msg)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "runtime-test.txt").write_text("\n".join(log_lines) + "\n")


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
    # Let the compositor present the frame triggered by the latest event/state change.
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


def wait_status(pred, desc, timeout=20.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        st, txt = get_status()
        last = txt
        if st is not None and pred(st):
            return st, txt
        time.sleep(0.3)
    raise AssertionError(f"timed out waiting for {desc}; last status:\n{last}")


def write_config(server_url, pair_code, device_name="Android Reader"):
    text = f"server_url={server_url}\npair_code={pair_code}\ndevice_name={device_name}\ntoken=\ndevice_id=\n"
    adb_shell("run-as", PKG, "mkdir", "-p", FILES)
    adb_shell(f"run-as {PKG} sh -c 'cat > {CONF}'", input_bytes=text.encode())


def read_config():
    txt = adb_shell("run-as", PKG, "cat", CONF)
    return parse_kv(txt), txt


def config_exists():
    out = adb_shell("run-as", PKG, "cat", CONF, check_rc=False)
    return "token=" in out


def swipe(x1, y1, x2, y2, wait=1.0):
    adb_shell("input", "motionevent", "DOWN", x1, y1)
    steps = 8
    for i in range(1, steps + 1):
        xi = x1 + (x2 - x1) * i // steps
        yi = y1 + (y2 - y1) * i // steps
        adb_shell("input", "motionevent", "MOVE", xi, yi)
        time.sleep(0.03)
    time.sleep(0.2)
    adb_shell("input", "motionevent", "UP", x2, y2)
    time.sleep(wait)


def shell_nav_library():
    st, _ = get_status()
    if st and st.get("shared_screen") == "catalog" and st.get("shared_works_loaded") == "1":
        return st
    x = 270 if st and st.get("shared_manage_mode") == "1" else SHELL_NAV_LIBRARY_2
    adb_shell("input", "tap", x, NAV_Y)
    st, _ = wait_status(lambda v: v.get("shared_screen") == "catalog" and v.get("shared_works_loaded") == "1",
                        "shared Library")
    return st


def unpair_via_shared_shell():
    st, _ = get_status()
    if st and st.get("shared_manage_mode") != "1":
        adb_shell("input", "tap", 965, 145)
        wait_status(lambda v: v.get("shared_manage_mode") == "1", "manage mode for unpair")
    adb_shell("input", "tap", NAV_OPTIONS_X, NAV_Y)
    wait_status(lambda v: v.get("shared_screen") == "options" and v.get("shared_options_loaded") == "1",
                "Options before unpair")
    swipe(540, 1800, 540, 900)
    adb_shell("input", "tap", 540, 1541)
    return wait_status(lambda v: v.get("state") == "pairing" and v.get("screen") == "pairing",
                       "Unpair returns to native pairing", timeout=15.0)


def launch_app():
    adb("logcat", "-c", check_rc=False)
    out = adb_shell("am", "start", "-W", "-n", ACT, timeout=60)
    m = re.search(r"TotalTime:\s*(\d+)", out)
    time.sleep(1.0)  # let the activity transition/focus settle before input taps
    return int(m.group(1)) if m else -1, out


def tap_until(x, y, pred, desc, attempts=6, per_try=2.5):
    last = None
    for _ in range(attempts):
        adb_shell("input", "tap", x, y)
        end = time.time() + per_try
        while time.time() < end:
            st, txt = get_status()
            last = txt
            if st is not None and pred(st):
                return st, txt
            time.sleep(0.25)
    raise AssertionError(f"timed out waiting for {desc} after {attempts} taps at ({x},{y}); last status:\n{last}")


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
    started = False
    if not serials:
        log(f"starting headless emulator {AVD}…")
        env = os.environ.copy()
        env["ANDROID_HOME"] = str(SDK)
        env["ANDROID_SDK_ROOT"] = str(SDK)
        env["JAVA_HOME"] = str(JAVA_HOME)
        env["PATH"] = f"{JAVA_HOME}/bin:{SDK}/cmdline-tools/latest/bin:{SDK}/emulator:{SDK}/platform-tools:{env.get('PATH','')}"
        emu_log = open(str(TMP_ROOT / "redspine-emulator-product.log"), "wb")
        subprocess.Popen(
            [str(EMULATOR), "-avd", AVD, "-no-window", "-no-audio", "-no-boot-anim",
             "-no-snapshot", "-gpu", "swiftshader_indirect", "-memory", "3072", "-cores", "4"],
            stdout=emu_log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        started = True
        adb("wait-for-device", timeout=180)
    else:
        serial = serials[0]
        log(f"using running emulator/device {serial}")
    # Wait for boot even when the emulator was already running.
    deadline = time.time() + 180
    while time.time() < deadline:
        b = adb_shell("getprop", "sys.boot_completed", check_rc=False).strip()
        if b == "1":
            break
        time.sleep(1)
    else:
        raise RuntimeError("emulator did not finish booting")
    abi = adb_shell("getprop", "ro.product.cpu.abilist").strip()
    rel = adb_shell("getprop", "ro.build.version.release").strip()
    size = adb_shell("wm", "size").strip()
    dens = adb_shell("wm", "density").strip()
    log(f"emulator ready: Android {rel}; abilist={abi}; {size}; {dens}")
    check("emulator can run arm64-v8a", "arm64-v8a" in abi, abi)
    check("emulator screen is 1080x2400", "1080x2400" in size, size)
    # Force portrait for the fixed tap coordinates and screenshot assertions.
    adb_shell("settings", "put", "system", "accelerometer_rotation", "0", check_rc=False)
    adb_shell("settings", "put", "system", "user_rotation", "0", check_rc=False)
    time.sleep(1.5)
    return started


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

    def req(self, method, path, body=None, bearer=None):
        data = None if body is None else json.dumps(body).encode()
        h = {"Accept": "application/json"}
        if body is not None:
            h["Content-Type"] = "application/json"
        if self.cookie:
            h["Cookie"] = self.cookie
        if self.csrf:
            h["X-CSRF-Token"] = self.csrf
        if bearer:
            h["Authorization"] = "Bearer " + bearer
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def login(self, username, password):
        s, h, b = self.req("POST", "/api/v1/auth/web-login", {"username": username, "password": password})
        if s != 200:
            raise RuntimeError(f"login failed {s}: {b!r}")
        sc = h.get("Set-Cookie")
        c = http.cookies.SimpleCookie()
        c.load(sc)
        self.cookie = "redspine_admin=" + c["redspine_admin"].value
        self.csrf = json.loads(b)["csrf_token"]

    def pairing_code(self):
        s, _, b = self.req("POST", "/api/v1/devices/pairing-codes", {})
        if s != 200:
            raise RuntimeError(f"pairing code failed {s}: {b!r}")
        return json.loads(b)["code"]

    def create_work(self, title, authors):
        s, _, b = self.req("POST", "/api/v1/works", {"title": title, "authors": authors})
        if s != 201:
            raise RuntimeError(f"create work failed {s}: {b!r}")
        return json.loads(b)

    def sync_status(self, token):
        s, _, b = self.req("GET", "/api/v1/sync/status", bearer=token)
        if s != 200:
            raise RuntimeError(f"sync status failed {s}: {b!r}")
        return json.loads(b)


def db_rows(db_path, sql, params=()):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    if SHOTS.exists():
        shutil.rmtree(SHOTS)
    SHOTS.mkdir(parents=True)
    (EVIDENCE / "runtime-test.txt").write_text("")
    for f in ["crash.log", "app-logcat.txt", "meminfo.txt", "status-401.txt", "server.log"]:
        p = EVIDENCE / f
        if p.exists():
            p.unlink()
    log(f"Redspine Reader Android runtime test — {time.strftime('%Y-%m-%d %H:%M:%S %z')}")
    log(f"APK: {APK.relative_to(ROOT)} ({APK.stat().st_size} bytes, sha256 {hashlib.sha256(APK.read_bytes()).hexdigest()})")
    check("APK exists", APK.exists(), str(APK.relative_to(ROOT)))
    check("server binary exists", SERVER_BIN.exists(), str(SERVER_BIN))

    server = None
    started_emu = False
    try:
        started_emu = ensure_emulator()
        server = start_server()
        db_path = RUN_DIR / "redspine.db"
        api = Api(PORT)

        # --- Real server fixtures ------------------------------------------------
        s, _, b = api.req("POST", "/api/v1/setup", {"username": "owner", "password": "correct-horse-battery",
                                                     "server_name": "Android Test Library", "library_name": "Runtime Test"})
        check("server setup creates owner (201)", s == 201, f"status={s}")
        api.login("owner", "correct-horse-battery")
        w1 = api.create_work("The Left Hand of Darkness", ["Ursula K. Le Guin"])
        w2 = api.create_work("Piranesi", ["Susanna Clarke"])
        log(f"created works: {w1['id']} The Left Hand of Darkness; {w2['id']} Piranesi")
        code1 = api.pairing_code()
        log(f"pairing code 1 created: {code1}")

        # --- Install + config auto-pair -----------------------------------------
        out = adb("install", "-r", str(APK), timeout=120)
        check("adb install succeeds", "Success" in out, out.strip().splitlines()[-1])
        adb_shell("pm", "clear", PKG, check_rc=False)
        adb_shell("run-as", PKG, "mkdir", "-p", FILES)
        adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
        write_config(f"http://127.0.0.1:{PORT}", code1, "Android Reader")
        log("wrote files/redspine.conf with server_url + pair_code (no token); adb reverse active")
        stop_app()
        ms, _ = launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "2",
            "auto-pair shared shell with 2 books")
        log(f"cold launch/auto-pair total: {ms} ms")
        check("cold launch under 2 s", 0 < ms < 2000, f"{ms} ms")
        log("--- files/status.txt after auto-pair ---\n" + status_txt.strip())
        (EVIDENCE / "status-after-pair.txt").write_text(status_txt)
        check("status shows paired shared shell", st["state"] == "paired" and st["shared_active"] == "1" and st["shared_screen"] == "home")
        check("shared shell loaded both server works", st.get("shared_works") == "2", st.get("shared_works", ""))
        st_lib = shell_nav_library()
        adb_shell("input", "tap", *SHELL_BOOK_FIRST)
        st_detail, _ = wait_status(
            lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1",
            "shared work detail")
        check("shared Library shows a real server title", st_detail.get("shared_work_detail_title", "") in ("The Left Hand of Darkness", "Piranesi"), st_detail.get("shared_work_detail_title", ""))
        adb_shell("input", "keyevent", "4")
        wait_status(lambda x: x.get("shared_screen") == "catalog", "Back to shared Library")
        w, h = screenshot("01-catalog-auto-pair.png")
        check("catalog screenshot is portrait", h > w, f"{w}x{h}")

        cfg, cfg_raw = read_config()
        enc1 = cfg.get("token_enc", "")
        device1 = cfg.get("device_id", "")
        check("token encrypted in app-private config (Keystore token_enc, no plaintext)",
              enc1.startswith("v1:") and len(enc1) > 20 and cfg.get("token") is None and "sng_" not in cfg_raw,
              f"enc_len={len(enc1)} prefix={enc1[:3]!r}")
        check("device_id saved to config", len(device1) > 0, device1)
        check("config has normalized pair code", cfg.get("pair_code") == code1, cfg.get("pair_code", ""))
        check("status.txt never contains token/ciphertext", "sng_" not in status_txt and enc1 not in status_txt)
        applog = adb("logcat", "-d", check_rc=False)
        check("logcat never contains token/ciphertext", "sng_" not in applog and enc1 not in applog)

        # DB: exactly one device row; only SHA-256(token) stored.
        rows = db_rows(db_path, "select id,name,platform,app_version,token_hash,revoked_at from devices")
        check("devices table has exactly one row", len(rows) == 1, f"rows={len(rows)}")
        did, dname, dplat, dver, thash, revoked = rows[0]
        check("device row matches device_id", did == device1, did)
        check("device name/platform/app_version", (dname, dplat, dver) == ("Android Reader", "android", "0.2.0"), f"{dname}/{dplat}/{dver}")
        check("token_hash is 64-hex SHA-256 (not plaintext/ciphertext)",
              len(thash) == 64 and all(c in "0123456789abcdef" for c in thash) and thash != enc1 and "sng_" not in thash,
              f"hash_prefix={thash[:12]}…")
        all_vals = " ".join(str(v) for row in rows for v in row)
        check("token plaintext/ciphertext absent from devices table", "sng_" not in all_vals and enc1 not in all_vals)
        used = db_rows(db_path, "select used_at from pairing_code")
        check("pairing code marked single-use", len(used) == 1 and used[0][0] is not None, str(used))
        log(f"DB device: id={did} name={dname} platform={dplat} app_version={dver} token_hash={thash[:16]}… (len {len(thash)})")

        # Shared shell loads works + reading overview over the device bearer session.
        srv_sync = api.sync_status("")
        log(f"server /sync/status: personal_seq={srv_sync['personal_seq']} catalog_seq={srv_sync['catalog_seq']} epoch={srv_sync['log_epoch']} server_time={srv_sync['server_time']}")
        check("shared shell reachable with device bearer session", st.get("shared_active") == "1" and st.get("shared_overview_loaded") == "1",
              f"active={st.get('shared_active')} overview={st.get('shared_overview_loaded')}")

        # --- Refresh picks up a third work added via API -----------------------
        api.create_work("Kindred", ["Octavia E. Butler"])
        log("added work via API: Kindred / Octavia E. Butler")
        st, status_txt = tap_until(
            *SHELL_TOP_REFRESH,
            lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works") == "3"
            and x.get("shared_works_loaded") == "1",
            "shared Refresh to pick up third work")
        log("--- files/status.txt after Refresh ---\n" + status_txt.strip())
        (EVIDENCE / "status-after-refresh.txt").write_text(status_txt)
        check("shared Refresh fetched third work", st.get("shared_works") == "3", st.get("shared_works", ""))
        check("devices still one row after refresh", len(db_rows(db_path, "select id from devices")) == 1)
        screenshot("02-catalog-refresh-three-books.png")

        # --- Relaunch reuses saved token (no new device row) -------------------
        stop_app()
        ms2, _ = launch_app()
        st, status_txt = wait_status(
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "3", "relaunch with saved token")
        (EVIDENCE / "status-after-relaunch.txt").write_text(status_txt)
        cfg2, _ = read_config()
        rows2 = db_rows(db_path, "select id,token_hash from devices")
        check("relaunch reuses saved encrypted token", cfg2.get("token_enc") == enc1 and cfg2.get("device_id") == device1)
        check("relaunch creates no new device row", len(rows2) == 1 and rows2[0][0] == device1, f"rows={len(rows2)}")
        check("relaunch shows shared shell without re-pairing", st["device_id"] == device1 and st.get("shared_works") == "3")
        log(f"relaunch launch total: {ms2} ms; device rows still 1")
        check("pairing code rows still used once", db_rows(db_path, "select count(*) from pairing_code where used_at is not null")[0][0] == 1)
        screenshot("03-catalog-relaunch.png")

        # --- Rotation to landscape (state retained, no crash) ------------------
        adb_shell("settings", "put", "system", "accelerometer_rotation", "0")
        adb_shell("settings", "put", "system", "user_rotation", "1")
        time.sleep(2.0)
        w, h = screenshot("04-landscape.png")
        check("landscape screenshot is rotated", w > h, f"{w}x{h}")
        check("process alive after rotation", pid_of() != "")
        st_rot, _ = get_status()
        check("state retained across rotation", st_rot["state"] == "paired" and st_rot.get("shared_active") == "1" and st_rot.get("shared_works") == "3")
        adb_shell("settings", "put", "system", "user_rotation", "0")
        time.sleep(1.5)

        # --- Shared Library after rotation -------------------------------------
        st_lib = shell_nav_library()
        check("shared Library shows three works after rotation", st_lib.get("shared_screen") == "catalog" and st_lib.get("shared_works") == "3", st_lib.get("shared_works", ""))
        screenshot("05-library-three-books.png")

        # --- Unpair device clears config and returns to Pairing ----------------
        st, status_txt = unpair_via_shared_shell()
        (EVIDENCE / "status-after-forget.txt").write_text(status_txt)
        check("Unpair removes app-private config", not config_exists())
        check("shared shell cleared after Unpair", st.get("state") == "pairing" and st.get("screen") == "pairing")
        screenshot("06-pairing-after-forget.png")

        # --- Manual Pair button via typed fields -------------------------------
        code2 = api.pairing_code()
        log(f"pairing code 2 created: {code2}")
        adb_shell("input", "tap", *TAP_SERVER_URL)
        time.sleep(0.3)
        adb_shell("input", "keyevent", *([67] * len("http://127.0.0.1:8080")))
        adb_shell("input", "text", f"http://127.0.0.1:{PORT}")
        st, _ = wait_status(lambda x: x.get("server_url") == f"http://127.0.0.1:{PORT}", "typed server URL in field")
        check("typing server URL with ':' and '/' works", st["server_url"] == f"http://127.0.0.1:{PORT}", st["server_url"])
        adb_shell("input", "tap", *TAP_PAIR_CODE)
        time.sleep(0.3)
        adb_shell("input", "text", code2.lower())
        time.sleep(0.6)
        screenshot("07-pairing-manual-entry.png")
        st, status_txt = tap_until(
            *TAP_PAIR_BUTTON,
            lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
            and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
            and x.get("shared_works") == "3",
            "manual Pair button to pair and load shared shell")
        (EVIDENCE / "status-after-manual-pair.txt").write_text(status_txt)
        cfg3, cfg3_raw = read_config()
        enc2 = cfg3.get("token_enc", "")
        device2 = cfg3.get("device_id", "")
        check("manual Pair saved a new encrypted token + normalized code", enc2.startswith("v1:") and enc2 != enc1
              and cfg3.get("pair_code") == code2 and cfg3.get("token") is None and "sng_" not in cfg3_raw,
              f"code={cfg3.get('pair_code')} enc_len={len(enc2)}")
        rows3 = db_rows(db_path, "select id,name,token_hash from devices order by created_at")
        check("manual Pair created exactly one new device row", len(rows3) == 2 and rows3[1][0] == device2,
              f"rows={[(r[0][:8], r[1]) for r in rows3]}")
        check("new device token_hash is 64-hex SHA-256 (not ciphertext)",
              len(rows3[1][2]) == 64 and all(c in "0123456789abcdef" for c in rows3[1][2])
              and rows3[1][2] != enc2 and "sng_" not in rows3[1][2])
        log("--- files/status.txt after manual Pair ---\n" + status_txt.strip())
        screenshot("08-catalog-after-manual-pair.png")

        # --- 401 re-pair error (used code) then recovery ----------------------
        unpair_via_shared_shell()
        write_config(f"http://127.0.0.1:{PORT}", code2, "Android Reader")  # code2 already used
        stop_app()
        launch_app()
        st, status_txt = wait_status(lambda x: x.get("state") == "error" and x.get("screen") == "pairing"
                                     and x.get("loading") == "0" and "401" in x.get("error", ""),
                                     "reused pairing code shows 401 error")
        (EVIDENCE / "status-401.txt").write_text(status_txt)
        log("--- files/status.txt after 401 re-pair ---\n" + status_txt.strip())
        check("401 error rendered and app stayed in Pairing", "401" in st["error"] and st["screen"] == "pairing")
        check("no token saved after 401", read_config()[0].get("token_enc", "") == "" and read_config()[0].get("token", "") == "")
        check("process alive after 401", pid_of() != "")
        screenshot("09-pairing-error-401.png")

        # Recover with a fresh code via config + relaunch.
        code3 = api.pairing_code()
        write_config(f"http://127.0.0.1:{PORT}", code3, "Android Reader")
        stop_app()
        launch_app()
        st, status_txt = wait_status(lambda x: x.get("state") == "paired" and x.get("shared_active") == "1"
                                     and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1"
                                     and x.get("shared_works") == "3",
                                     "recovery pairing with fresh code")
        (EVIDENCE / "status-after-recovery.txt").write_text(status_txt)
        cfg4, cfg4_raw = read_config()
        enc3 = cfg4.get("token_enc", "")
        check("fresh pairing code recovers after 401", enc3.startswith("v1:") and enc3 != enc2 and cfg4.get("pair_code") == code3 and "sng_" not in cfg4_raw)
        rows4 = db_rows(db_path, "select id,token_hash,name,platform,app_version from devices")
        check("devices rows: initial + manual + recovery = 3 (expected from Forget+re-pair flow)", len(rows4) == 3, f"rows={len(rows4)}")
        check("every device stores 64-hex SHA-256 token hash only",
              all(len(r[1]) == 64 and all(c in "0123456789abcdef" for c in r[1]) and r[1] not in (enc1, enc2, enc3) for r in rows4))
        screenshot("10-catalog-recovered.png")

        # --- Crash/log/memory checks ------------------------------------------
        crash = crash_log()
        (EVIDENCE / "crash.log").write_text(crash)
        check("logcat crash buffer empty", crash.strip() == "", crash.strip()[:200])
        pid = pid_of()
        adb_out = adb("logcat", "-d", "--pid=" + pid, check_rc=False)
        filtered = "\n".join(line for line in adb_out.splitlines() if "MESA" not in line)
        (EVIDENCE / "app-logcat.txt").write_text(filtered)
        check("app logcat has no FATAL/AndroidRuntime crash",
              "FATAL EXCEPTION" not in adb_out and "AndroidRuntime" not in adb_out)
        for t in [enc1, enc2, enc3, "sng_"]:
            check("no token/ciphertext in final app logcat", t not in adb_out)
        mem = adb_shell("dumpsys", "meminfo", PKG, check_rc=False)
        mem_lines = [line.strip() for line in mem.splitlines() if re.search(r"TOTAL PSS|TOTAL RSS|Native Heap", line)]
        (EVIDENCE / "meminfo.txt").write_text("\n".join(mem_lines) + "\n")
        log("meminfo: " + " | ".join(mem_lines))
        check("meminfo captured", any("TOTAL PSS" in l for l in mem_lines) and any("TOTAL RSS" in l for l in mem_lines))
        server_log = (RUN_DIR / "server.log").read_text(errors="replace")
        (EVIDENCE / "server.log").write_text(server_log)
        check("server log contains no token/ciphertext/password",
              all(t not in server_log for t in [enc1, enc2, enc3, "sng_"]) and "correct-horse-battery" not in server_log)
        # Final status sanity: recovery state paired with shared shell and 3 works.
        check("final state is paired shared shell with 3 works", st["state"] == "paired" and st.get("shared_active") == "1" and st.get("shared_works") == "3")

        passed = sum(1 for _, ok, _ in checks if ok)
        log("")
        log(f"SUMMARY: {passed}/{len(checks)} checks passed, {len(checks)-passed} failed")
        log("Evidence: evidence/runtime-test.txt, evidence/screenshots/*.png, evidence/*.txt/log")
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
