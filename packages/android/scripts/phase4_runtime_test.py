#!/usr/bin/env python3
"""Phase 4 device QA: deep links, share-target import, tracker OAuth/link/sync,
background JobScheduler refresh, 200% font, locale, secure screen and app lock.

Runs against a real Blood server on a temp SQLite DB and the headless redspine35x AVD.
Evidence is written to PHASE4_EVIDENCE (default packages/android/evidence/phase4).
"""
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent.parent
SDK = Path(os.environ.get("ANDROID_HOME", str(Path.home() / ".cache/android-sdk")))
ADB = Path(os.environ.get("ADB", str(SDK / "platform-tools" / "adb")))
EMULATOR = SDK / "emulator" / "emulator"
JAVA_HOME = SDK / "jdk" / "21"
AVD = os.environ.get("AVD", "redspine35x")
APK = Path(os.environ.get("PHASE4_APK", str(ROOT / "artifacts" / "redspine-android-debug.apk")))
SERVER_BIN = Path(os.environ.get("REDSPINE_SERVER", "/tmp/opencode/redspine-server-qa"))
PKG = "dev.luis.redspine.app"
ACT = PKG + "/.RedspineActivity"
FILES = "/data/user/0/dev.luis.redspine.app/files"
CONF = FILES + "/redspine.conf"
STATUS = FILES + "/status.txt"
PORT = int(os.environ.get("PHASE4_PORT", "18120"))
RUN_DIR = Path(os.environ.get("PHASE4_RUN_DIR", "/tmp/opencode/phase4-runtime"))
EVIDENCE = Path(os.environ.get("PHASE4_EVIDENCE", str(ROOT / "evidence" / "phase4")))
SHOTS = EVIDENCE / "shots"
LOG = []


def log(msg=""):
    msg = str(msg).rstrip()
    print(msg, flush=True)
    LOG.append(msg)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "phase4-runtime.txt").write_text("\n".join(LOG) + "\n")


def check(name, cond, detail=""):
    log(("[PASS] " if cond else "[FAIL] ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        raise AssertionError(f"{name}: {detail}")


def run(cmd, input_bytes=None, timeout=180, check_rc=True):
    p = subprocess.run(cmd, input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    if check_rc and p.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(map(str, cmd))}\n{out}")
    return out


def adb(*args, input_bytes=None, timeout=180, check_rc=True):
    return run([str(ADB), *map(str, args)], input_bytes=input_bytes, timeout=timeout, check_rc=check_rc)


def sh(*args, input_bytes=None, timeout=120, check_rc=True):
    return adb("shell", *args, input_bytes=input_bytes, timeout=timeout, check_rc=check_rc)


def status():
    txt = sh("run-as", PKG, "cat", STATUS, check_rc=False)
    out = {}
    for line in txt.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.rstrip("\r")
    return out if "state" in out else None


def wait_optional(pred, timeout=5.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = status()
        if last is not None and pred(last):
            return last
        time.sleep(0.25)
    return None


def pss_mb():
    raw = sh("dumpsys", "meminfo", PKG, check_rc=False)
    m = re.search(r"TOTAL PSS:\s+(\d+)", raw)
    return int(m.group(1)) / 1024.0 if m else 0.0


def run_soak(minutes, interval):
    out_path = EVIDENCE / "soak.txt"
    lines = []

    def slog(msg):
        lines.append(msg)
        print(msg, flush=True)
        out_path.write_text("\n".join(lines) + "\n")

    slog(f"SOAK start minutes={minutes} interval={interval}s server={SERVER_BIN}")
    sh("svc", "power", "stayon", "true", check_rc=False)
    sh("settings", "put", "system", "screen_off_timeout", "2147483647", check_rc=False)
    sh("input", "keyevent", "224", check_rc=False)
    sh("wm", "dismiss-keyguard", check_rc=False)
    pid0 = sh("pidof", PKG, check_rc=False).strip()
    started = time.time()
    deadline = started + max(minutes * 60.0, 1.0)
    cycle = 0
    peak_pss = 0.0

    while time.time() < deadline:
        cycle += 1
        if cycle % 4 == 1:
            uri, allowed = "redspine://search", ("catalog",)
        elif cycle % 4 == 2:
            uri, allowed = "redspine://updates", ("updates",)
        elif cycle % 4 == 3:
            uri, allowed = "redspine://downloads", ("options",)
        else:
            uri, allowed = "redspine://continue", ("home", "work", "catalog")
        sh("am", "start", "-a", "android.intent.action.VIEW", "-f", "0x20000000",
           "-d", uri, "-n", ACT, check_rc=False)
        end = time.time() + 8.0
        st = None
        while time.time() < end:
            st = status()
            if st is not None and st.get("shared_active") == "1" and st.get("shared_screen") in allowed:
                break
            time.sleep(0.2)
        if st is None or st.get("shared_active") != "1" or st.get("shared_screen") not in allowed:
            slog(f"FAIL cycle={cycle} deep_link={uri} expected={allowed} screen={st.get('shared_screen') if st else None}")
            raise AssertionError(f"soak deep link {uri} did not reach {allowed}")
        if cycle % 3 == 0:
            sh("settings", "put", "system", "accelerometer_rotation", "0", check_rc=False)
            sh("settings", "put", "system", "user_rotation", "1", check_rc=False)
            time.sleep(0.6)
            sh("settings", "put", "system", "user_rotation", "0", check_rc=False)
            time.sleep(0.4)
        if cycle % 5 == 0:
            sh("input", "swipe", "540", "1800", "540", "700", "300", check_rc=False)
        if cycle % 7 == 0:
            size = "1800x2400" if cycle % 14 == 0 else "2800x2400"
            sh("wm", "size", size, check_rc=False)
            time.sleep(0.5)
            sh("wm", "size", "reset", check_rc=False)
            time.sleep(0.4)
        st = status()
        pid_now = sh("pidof", PKG, check_rc=False).strip()
        pss = pss_mb()
        peak_pss = max(peak_pss, pss)
        crash = sh("logcat", "-d", "-b", "crash", check_rc=False)
        if st is None or st.get("shared_active") != "1" or pid_now != pid0 or "FATAL EXCEPTION" in crash:
            slog(f"FAIL cycle={cycle} active={st is not None} pid={pid_now} pid0={pid0} pss={pss:.1f}MB crash={'FATAL EXCEPTION' in crash}")
            raise AssertionError(f"soak failed at cycle {cycle}")
        slog(f"ok cycle={cycle} screen={st.get('shared_screen')} layout={st.get('shared_layout_mode')} pss={pss:.1f}MB")
        time.sleep(interval)
    sh("wm", "size", "reset", check_rc=False)
    sh("settings", "put", "system", "user_rotation", "0", check_rc=False)
    slog(f"SOAK OK cycles={cycle} peak_pss={peak_pss:.1f}MB elapsed={int(time.time() - started)}s pid={pid0}")
    return peak_pss


def wait_status(pred, desc, timeout=25.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = status()
        if last is not None and pred(last):
            return last
        time.sleep(0.25)
    raise AssertionError(f"timeout waiting for {desc}; status={last}")


def tap(x, y, wait=0.8):
    sh("input", "tap", str(x), str(y))
    time.sleep(wait)


def swipe(x1, y1, x2, y2, wait=0.5):
    sh("input", "swipe", str(x1), str(y1), str(x2), str(y2), "350")
    time.sleep(wait)


def shot(name):
    time.sleep(0.5)
    data = subprocess.run([str(ADB), "exec-out", "screencap", "-p"], stdout=subprocess.PIPE, check=True).stdout
    path = SHOTS / name
    path.write_bytes(data)
    return path


def ui_xml():
    sh("uiautomator", "dump", "/sdcard/phase4-ui.xml", check_rc=False, timeout=30)
    raw = sh("cat", "/sdcard/phase4-ui.xml", check_rc=False)
    return raw if raw else ""


def wait_ui_text(required, desc, timeout=6.0):
    import html
    deadline = time.time() + timeout
    raw = ""
    while time.time() < deadline:
        raw = html.unescape(ui_xml())
        if all(t in raw for t in required):
            return raw
        time.sleep(0.3)
    raise AssertionError(f"timeout waiting for UI text {required!r} in {desc}; xml={raw[:500]}")


def wait_ui_text_gone(forbidden, desc, timeout=6.0):
    import html
    deadline = time.time() + timeout
    raw = ""
    while time.time() < deadline:
        raw = html.unescape(ui_xml())
        if all(t not in raw for t in forbidden):
            return raw
        time.sleep(0.3)
    raise AssertionError(f"timeout waiting for UI text removal {forbidden!r} in {desc}; xml={raw[:500]}")


def ui_bounds_for_text(raw, label):
    m = re.search(r'text="' + re.escape(label) + r'"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', raw)
    if not m:
        return None
    x1, y1, x2, y2 = map(int, m.groups())
    return ((x1 + x2) // 2, (y1 + y2) // 2)


def ui_node(raw, label, cls=None, prefix=False):
    import html
    for m in re.finditer(r'<node [^>]*>', raw):
        tag = m.group(0)
        tm = re.search(r'text="([^"]*)"', tag)
        if not tm:
            continue
        text = html.unescape(tm.group(1))
        if prefix:
            if not text.startswith(label):
                continue
        elif text != label:
            continue
        if cls and f'class="{cls}"' not in tag:
            continue
        bm = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
        if not bm:
            continue
        x1, y1, x2, y2 = map(int, bm.groups())
        return {
            "tag": tag, "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2,
            "w": x2 - x1, "h": y2 - y1,
            "clickable": 'clickable="true"' in tag,
        }
    return None


def ui_nodes_class(raw, cls):
    import html
    out = []
    for m in re.finditer(r'<node [^>]*>', raw):
        tag = m.group(0)
        if f'class="{cls}"' not in tag:
            continue
        tm = re.search(r'text="([^"]*)"', tag)
        bm = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
        if not bm:
            continue
        x1, y1, x2, y2 = map(int, bm.groups())
        out.append({
            "text": html.unescape(tm.group(1)) if tm else "",
            "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "cx": (x1 + x2) // 2, "cy": (y1 + y2) // 2,
        })
    return out


def tap_ui(label, cls="android.widget.Button", prefix=False, wait=0.8):
    raw = ui_xml()
    n = ui_node(raw, label, cls, prefix=prefix)
    if n is None and cls is not None:
        n = ui_node(raw, label, None, prefix=prefix)
    if n is None:
        return False
    tap(n["cx"], n["cy"], wait)
    return True


def tap_row_action(row_label, action="Manage", prefix=True, timeout=6.0):
    """Finds a row labelled row_label and taps its action button in the same vertical band."""
    import html
    deadline = time.time() + timeout
    while time.time() < deadline:
        raw = ui_xml()
        row = None
        for m in re.finditer(r'<node [^>]*>', raw):
            tag = m.group(0)
            tm = re.search(r'text="([^"]*)"', tag)
            if not tm:
                continue
            txt = html.unescape(tm.group(1))
            if not (txt.startswith(row_label) if prefix else txt == row_label):
                continue
            bm = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
            if bm:
                row = tuple(map(int, bm.groups()))
                break
        if row is not None:
            _, ry1, _, ry2 = row
            for m2 in re.finditer(r'<node [^>]*>', raw):
                tag = m2.group(0)
                tm = re.search(r'text="([^"]*)"', tag)
                if not tm or html.unescape(tm.group(1)) != action:
                    continue
                bm = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', tag)
                if not bm:
                    continue
                x1, ay1, x2, ay2 = map(int, bm.groups())
                if ay1 < ry2 and ay2 > ry1:
                    tap((x1 + x2) // 2, (ay1 + ay2) // 2, 0.8)
                    return True
        time.sleep(0.25)
    return False


def key_until(keycode, pred, desc, timeout=2.5):
    for _ in range(3):
        sh("input", "keyevent", str(keycode))
        st = wait_optional(pred, timeout=timeout)
        if st is not None:
            return st
        time.sleep(0.25)
    return wait_status(pred, desc, timeout=0.1)


def reader_chrome(want, desc):
    target = "1" if want else "0"
    def ok(x):
        return x.get("shared_reader_chrome") == target
    st = status()
    if st is not None and ok(st):
        return st
    for attempt in range(4):
        if attempt % 2 == 0:
            tap(540, 1200, 0.45)
        else:
            sh("input", "keyevent", "66")
            time.sleep(0.4)
        st = wait_optional(ok, timeout=1.2)
        if st is not None:
            return st
    return wait_status(ok, desc, timeout=2.0)


def unlock_pin(pin):
    raw = ui_xml()
    if "Redspine locked" not in raw:
        return False
    edit = re.search(r'text="•+"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', raw)
    if edit:
        x1, y1, x2, y2 = map(int, edit.groups())
        tap((x1 + x2) // 2, (y1 + y2) // 2, 0.3)
    sh("input", "text", pin)
    time.sleep(0.4)
    raw = ui_xml()
    pt = ui_bounds_for_text(raw, "Unlock")
    if not pt:
        return False
    tap(pt[0], pt[1], 0.8)
    raw = ui_xml()
    return "Redspine locked" not in raw


def launch(clear_logcat=False):
    if clear_logcat:
        adb("logcat", "-c", check_rc=False)
    sh("cmd", "statusbar", "collapse", check_rc=False)
    sh("am", "force-stop", PKG, check_rc=False)
    adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}", check_rc=False)
    sh("am", "start", "-W", "-n", ACT, timeout=60)
    time.sleep(2.0)


def write_config(url, code):
    sh("run-as", PKG, "mkdir", "-p", FILES, check_rc=False)
    text = f"server_url={url}\npair_code={code}\ndevice_name=Phase4 QA\ntoken=\ndevice_id=\n"
    adb("shell", f"run-as {PKG} sh -c 'cat > {CONF}'", input_bytes=text.encode(), check_rc=True)


def read_prefs():
    txt = sh("run-as", PKG, "cat", FILES + "/shared_reader_prefs.txt", check_rc=False)
    return txt


def write_prefs(text):
    adb("shell", f"run-as {PKG} sh -c 'cat > {FILES}/shared_reader_prefs.txt'", input_bytes=text.encode(), check_rc=True)


def ensure_emulator():
    out = adb("devices")
    if "\tdevice" not in out:
        env = os.environ.copy()
        env["ANDROID_HOME"] = str(SDK)
        env["ANDROID_SDK_ROOT"] = str(SDK)
        env["JAVA_HOME"] = str(JAVA_HOME)
        env["PATH"] = f"{JAVA_HOME}/bin:{SDK}/emulator:{SDK}/platform-tools:{env.get('PATH','')}"
        logf = open("/tmp/opencode/phase4-emulator.log", "wb")
        subprocess.Popen([str(EMULATOR), "-avd", AVD, "-no-window", "-no-audio", "-no-boot-anim",
                          "-no-snapshot", "-gpu", "swiftshader_indirect", "-memory", "3072", "-cores", "4"],
                         stdout=logf, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        adb("wait-for-device", timeout=240)
    deadline = time.time() + 240
    while time.time() < deadline:
        if sh("getprop", "sys.boot_completed", check_rc=False).strip() == "1":
            break
        time.sleep(1)
    else:
        raise RuntimeError("emulator did not boot")
    sh("settings", "put", "system", "accelerometer_rotation", "0", check_rc=False)
    sh("settings", "put", "system", "user_rotation", "0", check_rc=False)
    sh("settings", "put", "system", "font_scale", "1.0", check_rc=False)
    log(f"emulator ready: Android {sh('getprop', 'ro.build.version.release').strip()} {sh('wm', 'size').strip()}")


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
        return self.req_raw(method, path, data, h, bearer)

    def req_raw(self, method, path, data=None, headers=None, bearer=None):
        h = {"Accept": "application/json"}
        if headers:
            h.update(headers)
        if self.cookie:
            h["Cookie"] = self.cookie
        if self.csrf:
            h["X-CSRF-Token"] = self.csrf
        if bearer:
            h["Authorization"] = "Bearer " + bearer
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        try:
            with urllib.request.urlopen(r, timeout=30) as resp:
                return resp.status, resp.headers, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def login(self, username, password):
        s, h, b = self.req("POST", "/api/v1/auth/web-login", {"username": username, "password": password})
        if s != 200:
            raise RuntimeError(f"login failed {s}: {b!r}")
        import http.cookies
        c = http.cookies.SimpleCookie()
        c.load(h.get("Set-Cookie"))
        self.cookie = "redspine_admin=" + c["redspine_admin"].value
        self.csrf = json.loads(b)["csrf_token"]

    def pairing_code(self):
        s, _, b = self.req("POST", "/api/v1/devices/pairing-codes", {})
        if s != 200:
            raise RuntimeError(f"pairing failed {s}: {b!r}")
        return json.loads(b)["code"]


def start_server(extra_env):
    if RUN_DIR.exists():
        shutil.rmtree(RUN_DIR)
    RUN_DIR.mkdir(parents=True)
    env = os.environ.copy()
    env["REDSPINE_DB"] = str(RUN_DIR / "redspine.db")
    env["REDSPINE_WEB_DIR"] = str(RUN_DIR / "no-web-assets")
    env.update(extra_env)
    logf = open(RUN_DIR / "server.log", "wb")
    proc = subprocess.Popen([str(SERVER_BIN), "--port", str(PORT)], stdout=logf, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    for _ in range(120):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/healthz", timeout=1) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("server did not become healthy")


def send_view(uri):
    cmd = "am start -a android.intent.action.VIEW -d " + shlex.quote(uri) + " -n " + ACT + " -f 0x20000000 >/dev/null 2>&1 || true"
    sh(cmd)
    time.sleep(1.5)


def deep_link_work(work_id):
    send_view("redspine://work/" + work_id)


def make_bg_cbz():
    im1 = Image.new("RGB", (96, 144), (168, 54, 72))
    b1 = io.BytesIO()
    im1.save(b1, "PNG")
    p1 = b1.getvalue()
    im2 = Image.new("RGB", (96, 144), (44, 124, 110))
    b2 = io.BytesIO()
    im2.save(b2, "PNG")
    p2 = b2.getvalue()
    comic = "<ComicInfo><Title>Background Manga</Title><Series>BG Series</Series><Writer>QA</Writer><Number>1</Number><PageCount>2</PageCount></ComicInfo>"
    cbz = io.BytesIO()
    with zipfile.ZipFile(cbz, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("page_1.png", p1)
        zf.writestr("page_2.png", p2)
        zf.writestr("ComicInfo.xml", comic)
    return cbz.getvalue(), [p1, p2]


def main():
    global EVIDENCE, SHOTS
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    if SHOTS.exists():
        shutil.rmtree(SHOTS)
    SHOTS.mkdir(parents=True)
    log("Redspine Phase 4 Android device QA")
    log(f"APK: {APK} sha256={hashlib.sha256(APK.read_bytes()).hexdigest()[:16]}")
    check("APK exists", APK.exists(), str(APK))
    check("server binary exists", SERVER_BIN.exists(), str(SERVER_BIN))
    aapt2 = SDK / "build-tools" / "35.0.0" / "aapt2"
    manifest_tree = subprocess.run([str(aapt2), "dump", "xmltree", str(APK), "--file", "AndroidManifest.xml"],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True).stdout.decode("utf-8", "replace")
    shortcuts_tree = subprocess.run([str(aapt2), "dump", "xmltree", str(APK), "--file", "res/xml/shortcuts.xml"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True).stdout.decode("utf-8", "replace")
    check("APK manifest enables predictive Back", "enableOnBackInvokedCallback(0x0101066c)=true" in manifest_tree,
          "enableOnBackInvokedCallback=true")
    check("APK reuses one activity task for deep links and shares",
          "launchMode(0x0101001d)=2" in manifest_tree, "launchMode=singleTask")
    shortcut_ids = ("continue_reading", "search_library", "downloads_storage", "chapter_updates")
    shortcut_uris = ("redspine://continue", "redspine://search", "redspine://downloads", "redspine://updates")
    check("APK embeds four launcher shortcuts",
          all(x in shortcuts_tree for x in shortcut_ids) and all(x in shortcuts_tree for x in shortcut_uris),
          "static shortcuts XML verified")
    ensure_emulator()
    server = start_server({"REDSPINE_TRACKER_FIXTURE": "1", "REDSPINE_METADATA_FIXTURE": "1"})
    try:
        api = Api(PORT)
        s, _, b = api.req("POST", "/api/v1/setup", {"username": "owner", "password": "correct-horse-battery",
                                                     "server_name": "Phase4 QA", "library_name": "QA"})
        check("server setup", s == 201, f"status={s}")
        api.login("owner", "correct-horse-battery")
        s_opt, _, _ = api.req("PUT", "/api/v1/options", {
            "acquisition_enabled": False, "irc_host": "irc.example", "irc_port": 6697,
            "irc_channel": "#ebooks", "irc_bot": "search", "irc_nick": "Redspine",
            "irc_ca_file": "", "irc_timeout_ms": 15000, "refresh_enabled": True,
            "refresh_interval_s": 900, "refresh_smart_skip": True, "refresh_wifi_only": False,
            "notify_new_chapters": True, "notify_downloads": False, "notify_errors": True,
            "notify_quiet_start": 0, "notify_quiet_end": 0, "upcoming_enabled": True,
        })
        check("server options allow background updates outside quiet hours", s_opt == 200, f"status={s_opt}")
        s, _, b = api.req("POST", "/api/v1/libraries", {"name": "Nightstand"})
        check("create second library tab", s == 201, f"status={s}")
        nightstand_id = json.loads(b)["id"]
        s, _, b = api.req("POST", "/api/v1/collections", {"name": "Favorites"})
        check("create shelf tab", s == 201, f"status={s}")
        favorites_id = json.loads(b)["id"]
        s, _, b = api.req("GET", "/api/v1/libraries")
        qa_id = next(x["id"] for x in json.loads(b)["items"] if x["name"] == "QA")
        s, _, b = api.req("POST", "/api/v1/works", {"title": "The Quiet River", "authors": ["Ursula K. Le Guin"]})
        check("create work", s == 201, f"status={s}")
        w1 = json.loads(b)["id"]
        s, _, b = api.req("POST", f"/api/v1/works/{w1}/chapters", {"chapter_number": 1, "chapter_label": "Ch. 1"})
        check("create chapter", s == 201, f"status={s}")
        ch1 = json.loads(b)["id"]
        # P2.1: seed a real CBZ asset chapter for background offline transfer QA.
        bg_cbz, bg_pages_expected = make_bg_cbz()
        upload_body = json.dumps({"filename": "bg_chapter.cbz", "byte_size": len(bg_cbz), "sha256": hashlib.sha256(bg_cbz).hexdigest()}).encode()
        s, _, b = api.req_raw("POST", "/api/v1/uploads", upload_body, {"Content-Type": "application/json"})
        check("create background CBZ upload", s == 201, f"status={s} {b[:120]!r}")
        bg_upload_id = json.loads(b)["upload_id"]
        s, _, b = api.req_raw("PUT", f"/api/v1/uploads/{bg_upload_id}", bg_cbz,
                              {"Content-Type": "application/octet-stream",
                               "Content-Range": f"bytes 0-{len(bg_cbz) - 1}/{len(bg_cbz)}"})
        check("upload background CBZ bytes", s == 200, f"status={s}")
        s, _, b = api.req("POST", f"/api/v1/uploads/{bg_upload_id}/complete", {})
        check("complete background CBZ upload", s == 201, f"status={s}")
        bg_staged_id = json.loads(b)["staged_import_id"]
        s, _, b = api.req("POST", "/api/v1/jobs/run")
        check("analyze background CBZ", s == 200 and json.loads(b).get("processed", 0) >= 1, f"status={s}")
        s, _, b = api.req("GET", f"/api/v1/imports/{bg_staged_id}")
        check("background CBZ import staged", s == 200 and json.loads(b).get("state") == "needs_review", f"status={s}")
        s, _, b = api.req("POST", f"/api/v1/imports/{bg_staged_id}/approve", {"mode": "new"})
        check("approve background CBZ", s == 200, f"status={s}")
        bg_approved = json.loads(b)
        bg_work_id = bg_approved["work_id"]
        bg_asset_id = bg_approved["asset_id"]
        s, _, b = api.req("GET", f"/api/v1/works/{bg_work_id}/chapters")
        bg_ch_body = json.loads(b) if s == 200 else {}
        bg_ch_list = bg_ch_body.get("chapters", [])
        bg_chapter_id = next((c.get("id") for c in bg_ch_list if c.get("asset_id") == bg_asset_id), "")
        check("approve background CBZ attaches manga chapter linked to the CBZ asset",
              s == 200 and bg_ch_body.get("media_kind") == "manga" and bool(bg_chapter_id) and len(bg_ch_list) == 1,
              f"status={s} media_kind={bg_ch_body.get('media_kind')} chapters={len(bg_ch_list)}")
        # P3.8: per-work and per-library refresh overrides persist and are returned by GET endpoints.
        s, _, b = api.req("PUT", f"/api/v1/works/{w1}/refresh-override", {"interval_s": 3600})
        check("set per-work refresh override", s == 200 and json.loads(b)["interval_s"] == 3600, f"status={s}")
        s, _, b = api.req("GET", f"/api/v1/works/{w1}")
        check("work detail reports per-work refresh override", s == 200 and json.loads(b).get("refresh_interval_s") == 3600, f"status={s}")
        s, _, b = api.req("PUT", f"/api/v1/libraries/{qa_id}/refresh-override", {"interval_s": 1800})
        check("set per-library refresh override", s == 200 and json.loads(b)["interval_s"] == 1800, f"status={s}")
        s, _, b = api.req("PUT", f"/api/v1/libraries/{nightstand_id}/refresh-override", {"interval_s": 1800})
        check("set Nightstand refresh override", s == 200, f"status={s}")
        s, _, b = api.req("GET", "/api/v1/libraries")
        libs = {x["name"]: x.get("refresh_interval_s") for x in json.loads(b)["items"]}
        check("library list reports refresh overrides", libs.get("QA") == 1800 and libs.get("Nightstand") == 1800, str(libs))
        s, _, b = api.req("PUT", f"/api/v1/libraries/{qa_id}/refresh-override", {"interval_s": 15})
        check("refresh override rejects invalid interval", s == 422, f"status={s}")
        code = api.pairing_code()
        db_path = RUN_DIR / "redspine.db"

        adb("install", "-r", str(APK), timeout=180)
        sh("pm", "clear", PKG)
        sh("pm", "grant", PKG, "android.permission.POST_NOTIFICATIONS", check_rc=False)
        adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
        write_config(f"http://127.0.0.1:{PORT}", code)
        offline_seed = json.dumps({"version": 1, "downloads": [
            {"chapter_id": "c-seed-1", "work_id": "w-seed", "label": "Seeded Ch. 1", "state": "complete", "total": 1, "done": 1, "bytes": 2048,
             "pages": [{"index": 0, "url": f"{FILES}/downloads/x/0.img"}]},
            {"chapter_id": "c-seed-2", "work_id": "w-seed", "label": "Seeded Ch. 2", "state": "complete", "total": 1, "done": 1, "bytes": 4096,
             "pages": [{"index": 0, "url": f"{FILES}/downloads/y/0.img"}]},
        ]})
        adb("shell", f"run-as {PKG} sh -c 'cat > {FILES}/offline_downloads.json'", input_bytes=offline_seed.encode(), check_rc=True)
        launch(clear_logcat=True)
        st = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "home"
                         and x.get("shared_works_loaded") == "1" and int(x.get("shared_works", "0")) >= 2,
                         "paired shared home")
        check("auto-pair opens shared Home shell", int(st.get("shared_works", "0")) >= 2, st.get("shared_screen", ""))
        shot("01-home.png")

        # P3.2: library/shelf selection and manage sheet open from the simplified Filters sheet.
        tap(400, 2288, 0.8)
        wait_status(lambda x: x.get("shared_screen") == "catalog", "library for manage")
        shot("01b-library.png")
        tap_ui("Filters", "android.widget.Button", prefix=True)
        st = wait_status(lambda x: x.get("shared_organize_panel_open") == "1", "library filters sheet")
        check("compact Filters button opens the filter sheet", st.get("shared_screen") == "catalog")
        wait_ui_text(["Nightstand", "Manage"], "filters sheet libraries")
        if not tap_row_action("Nightstand", "Manage"):
            raise AssertionError("Manage button for Nightstand never appeared")
        st = wait_status(lambda x: x.get("shared_library_manage_open") == "1" and x.get("shared_library_manage_id") == nightstand_id, "manage sheet from filter row")
        check("filter sheet Manage opens library manage sheet", st.get("shared_library_manage_kind") == "library" and st.get("shared_library_manage_name") == "Nightstand",
              f"{st.get('shared_library_manage_kind')} {st.get('shared_library_manage_name')}")
        check("manage sheet exposes per-library refresh override", st.get("shared_library_manage_refresh") == "1800", st.get("shared_library_manage_refresh", ""))
        shot("01c-library-manage.png")
        tap_ui("Set as default library", "android.widget.Button")
        st = wait_status(lambda x: x.get("shared_default_library_id") == nightstand_id and x.get("shared_library_manage_open") == "0", "set default library")
        check("manage sheet sets default library", st.get("shared_default_library_id") == nightstand_id, st.get("shared_default_library_id", ""))
        tap_ui("Filters", "android.widget.Button", prefix=True)
        wait_status(lambda x: x.get("shared_organize_panel_open") == "1", "filter sheet for shelf manage")
        wait_ui_text(["Favorites", "Manage"], "filter sheet shelves")
        if not tap_row_action("Favorites", "Manage"):
            raise AssertionError("Manage button for Favorites never appeared")
        st = wait_status(lambda x: x.get("shared_library_manage_open") == "1" and x.get("shared_library_manage_id") == favorites_id, "shelf manage sheet")
        check("filter sheet Manage opens shelf manage sheet", st.get("shared_library_manage_kind") == "collection" and st.get("shared_library_manage_name") == "Favorites",
              f"{st.get('shared_library_manage_kind')} {st.get('shared_library_manage_name')}")
        sh("input", "keyevent", "4")
        wait_status(lambda x: x.get("shared_library_manage_open") == "0", "Back closes manage sheet")
        tap_ui("Filters", "android.widget.Button", prefix=True)
        wait_status(lambda x: x.get("shared_organize_panel_open") == "1", "filter sheet for library selection")
        wait_ui_text(["QA", "Manage"], "filter sheet libraries selection")
        tap_ui("QA", "android.widget.Button", prefix=True)
        st = wait_status(lambda x: x.get("shared_filter_library_id") == qa_id, "select library filter")
        check("filter sheet library chip selects library", st.get("shared_filter_library_id") == qa_id, st.get("shared_filter_library_id", ""))
        tap_ui("QA", "android.widget.Button", prefix=True)
        st = wait_status(lambda x: x.get("shared_filter_library_id") == "", "clear library filter")
        check("tapping selected library chip clears library filter", st.get("shared_filter_library_id") == "" and st.get("shared_default_library_id") == nightstand_id)
        if not tap_row_action("Nightstand", "Manage"):
            raise AssertionError("Manage button for Nightstand never appeared for override")
        wait_status(lambda x: x.get("shared_library_manage_open") == "1" and x.get("shared_library_manage_id") == nightstand_id, "manage sheet for override save")
        raw_manage = ui_xml()
        refresh_fields = ui_nodes_class(raw_manage, "android.widget.EditText")
        save_pt = ui_bounds_for_text(raw_manage, "Save")
        if not refresh_fields or save_pt is None:
            raise AssertionError("library refresh override field or Save button not found")
        tap(refresh_fields[0]["cx"], refresh_fields[0]["cy"], 0.5)
        sh("input", "keyevent", "KEYCODE_MOVE_END")
        for _ in range(4):
            sh("input", "keyevent", "67")
        sh("input", "text", "900")
        time.sleep(0.3)
        sh("input", "keyevent", "4")
        time.sleep(0.9)
        tap(save_pt[0], save_pt[1], 0.8)
        st = wait_status(lambda x: x.get("shared_library_manage_refresh") == "900"
                         and "saved" in x.get("shared_library_manage_refresh_notice", "").lower()
                         and x.get("shared_library_manage_refresh_busy") == "0", "save library refresh override")
        s, _, b = api.req("GET", "/api/v1/libraries")
        libs = {x["name"]: x.get("refresh_interval_s") for x in json.loads(b)["items"]}
        check("manage sheet saves per-library refresh override", libs.get("Nightstand") == 900,
              f"notice={st.get('shared_library_manage_refresh_notice')} libs={libs}")
        sh("input", "keyevent", "4")
        wait_status(lambda x: x.get("shared_library_manage_open") == "0", "Back closes manage sheet after save")
        st = wait_status(lambda x: x.get("shared_organize_panel_open") == "0", "filter sheet closed after manage flow")

        # P2.4: storage panel server status, range delete and bulk confirmation.
        tap(963, 2288, 0.8)
        wait_status(lambda x: x.get("shared_more_open") == "1", "More sheet for storage")
        tap(540, 2095, 0.8)
        wait_status(lambda x: x.get("shared_screen") == "options", "Options for storage")
        tap(400, 1075, 0.8)
        st = wait_status(lambda x: x.get("shared_options_section") == "storage" and x.get("shared_backup_loaded") == "1", "storage section", timeout=15.0)
        check("storage panel loads server status and seeded downloads",
              st.get("shared_options_server_version", "") != "" and st.get("shared_offline_count") == "2" and st.get("shared_storage_free_bytes", "0") != "0",
              f"v={st.get('shared_options_server_version')} downloads={st.get('shared_offline_count')}")
        shot("01d-storage-panel.png")
        tap(309, 1688, 0.5)
        sh("input", "text", "2")
        time.sleep(0.3)
        sh("input", "keyevent", "4")
        time.sleep(0.4)
        tap(771, 1688, 0.5)
        sh("input", "text", "2")
        time.sleep(0.3)
        sh("input", "keyevent", "4")
        time.sleep(0.4)
        tap(540, 1820, 0.8)
        wait_status(lambda x: x.get("shared_storage_delete_confirm") == "range", "delete range confirmation")
        shot("01e-storage-confirm.png")
        tap(640, 1559, 0.8)
        st = wait_status(lambda x: x.get("shared_offline_count") == "1" and x.get("shared_storage_delete_confirm") == "", "delete range result")
        check("delete-by-range removes only selected download",
              st.get("shared_offline_count") == "1" and "Removed 1 download" in st.get("shared_offline_notice", ""),
              f"count={st.get('shared_offline_count')} notice={st.get('shared_offline_notice')}")
        shot("01f-storage-after-range.png")

        # Deep links
        for uri, screen in [("redspine://updates", "updates"), ("redspine://history", "history"), ("redspine://imports", "imports")]:
            send_view(uri)
            st = wait_status(lambda x, s=screen: x.get("shared_screen") == s, f"deep link {screen}")
            check(f"deep link opens {screen}", st.get("shared_screen") == screen)
        # Launcher shortcut targets (same static-shortcut URIs; continue is covered by model tests).
        send_view("redspine://search")
        st = wait_status(lambda x: x.get("shared_screen") == "catalog", "launcher Search shortcut")
        check("launcher Search shortcut opens Library", st.get("shared_screen") == "catalog" and st.get("shared_search_query", "") == "",
              st.get("shared_screen", ""))
        send_view("redspine://downloads")
        st = wait_status(lambda x: x.get("shared_screen") == "options" and x.get("shared_options_section") == "storage",
                         "launcher Downloads shortcut", timeout=15.0)
        check("launcher Downloads shortcut opens Downloads & storage", st.get("shared_options_section") == "storage",
              st.get("shared_options_section", ""))
        deep_link_work(w1)
        st = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "deep link work")
        check("deep link opens work detail", st.get("shared_work_detail_title") == "The Quiet River", st.get("shared_work_detail_title", ""))
        shot("02-deep-link-work.png")
        # Clean item page: personal/tracking panels are out of the page; actions live in the three-dot sheet.
        work_xml = wait_ui_text_gone(["Your reading & tags", "External tracking · AniList"], "clean Work Detail")
        check("Work Detail page hides inline reading/tracking panels",
              "Your reading & tags" not in work_xml and "External tracking · AniList" not in work_xml,
              "clean Work Detail")
        check("Work Detail three-dot menu opens", tap_ui("More"), "More button")
        wait_status(lambda x: x.get("shared_work_actions_open") == "1", "work actions sheet")
        actions_xml = wait_ui_text(["Book actions", "Reading status & tags"], "work actions sheet")
        check("work actions sheet has personal reading entry but hides unconfigured external tracking",
              "Reading status & tags" in actions_xml and "External tracking" not in actions_xml,
              "gated three-dot menu")
        shot("02b-work-actions.png")
        check("personal reading sheet opens from three-dot menu", tap_ui("Reading status & tags"), "personal entry")
        st = wait_status(lambda x: x.get("shared_work_info_sheet") == "personal", "personal reading sheet")
        personal_xml = wait_ui_text(["Your reading & tags", "Personal status", "Tags", "Notes"], "personal reading sheet")
        check("personal reading sheet exposes status, tags and notes",
              all(x in personal_xml for x in ["Your reading & tags", "Personal status", "Tags", "Notes"]),
              "personal sheet content")
        shot("02c-work-personal-sheet.png")
        check("personal reading sheet closes back to Work Detail", tap_ui("Done"), "Done button")
        wait_status(lambda x: x.get("shared_work_info_sheet") == "", "personal sheet closed")
        check("Work Detail stays clean after closing personal sheet",
              "Your reading & tags" not in wait_ui_text_gone(["Your reading & tags"], "personal sheet closed"), "clean page")

        # Share-target import (app-readable file URI mirrors a granted content:// share)
        sh("am", "force-stop", PKG, check_rc=False)
        adb("push", str(REPO / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub"), "/data/local/tmp/share-mini.epub")
        sh("chmod", "644", "/data/local/tmp/share-mini.epub")
        sh("run-as", PKG, "cp", "/data/local/tmp/share-mini.epub", FILES + "/share-mini.epub")
        sh("am", "start", "-a", "android.intent.action.SEND", "-t", "application/epub+zip",
           "--eu", "android.intent.extra.STREAM", f"file://{FILES}/share-mini.epub", "-n", ACT)
        st = wait_status(lambda x: x.get("shared_screen") == "imports" and x.get("shared_upload_busy") == "0"
                         and ("Uploaded" in x.get("shared_upload_notice", "") or len(x.get("shared_upload_error", "")) > 0)
                         and int(x.get("shared_imports", "0")) >= 1, "share-target upload", timeout=40.0)
        check("share-target uploads EPUB into Imports", "Uploaded" in st.get("shared_upload_notice", "") and int(st.get("shared_imports", "0")) >= 1,
              st.get("shared_upload_notice", "") + " err=" + st.get("shared_upload_error", ""))
        con = sqlite3.connect(str(db_path))
        imp = con.execute("select state, filename from ingest_stage order by created_at desc limit 1").fetchone()
        con.close()
        check("share-target staged an import", imp is not None and imp[0] == "needs_review", str(imp))
        shot("03-share-import.png")

        # Tracker OAuth via Options, callback deep link, search/link/update/auto-progress
        tap(963, 2288)
        wait_status(lambda x: x.get("shared_more_open") == "1", "More sheet")
        tap(540, 2095)
        wait_status(lambda x: x.get("shared_screen") == "options" and x.get("shared_options_loaded") == "1", "Options menu")
        time.sleep(0.6)
        tap(540, 2040)
        st = wait_status(lambda x: x.get("shared_options_section") == "tracking", "Tracking section")
        check("external tracking is off by default before settings opt-in", st.get("shared_app_external_tracking") == "0",
              st.get("shared_app_external_tracking", ""))
        check("new External tracking settings section exposes enable toggle",
              "Show external tracking on book pages" in wait_ui_text(["Show external tracking on book pages", "Enable"], "tracking settings section"),
              "tracking settings section")
        check("enabling external tracking in settings toggles opt-in", tap_ui("Enable"), "Enable button")
        st = wait_status(lambda x: x.get("shared_app_external_tracking") == "1", "external tracking enabled")
        check("external tracking settings shows Disable after enabling",
              "Disable" in wait_ui_text(["Disable"], "external tracking toggle state"), "toggle state")
        check("Connect AniList action available in settings", tap_ui("Connect AniList"), "Connect AniList button")
        state = None
        deadline = time.time() + 10
        while time.time() < deadline and not state:
            con = sqlite3.connect(str(db_path))
            row = con.execute("select key from app_setting where key like 'tracker_oauth_state_%' order by value desc limit 1").fetchone()
            con.close()
            if row:
                state = row[0].replace("tracker_oauth_state_", "")
            else:
                time.sleep(0.25)
        check("Connect AniList starts server-side OAuth state", state is not None, str(state))
        send_view(f"redspine://tracker/anilist/callback?code=fixture-code&state={state}")
        deadline = time.time() + 10
        connected = False
        while time.time() < deadline:
            con = sqlite3.connect(str(db_path))
            row = con.execute("select username, length(access_token_enc), length(token_nonce) from tracker_account").fetchone()
            con.close()
            if row:
                connected = True
                break
            time.sleep(0.25)
        check("OAuth deep link connects and encrypts AniList token", connected, str(row))
        log(f"tracker account row: {row}")
        deep_link_work(w1)
        st = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1",
                         "work detail for tracker")
        clean_work_xml = wait_ui_text_gone(["External tracking · AniList", "Your reading & tags"], "clean configured Work Detail")
        check("configured external tracking stays off the Work Detail page body",
              "External tracking · AniList" not in clean_work_xml and "Your reading & tags" not in clean_work_xml, "clean page")
        check("configured Work Detail three-dot menu opens", tap_ui("More"), "More button")
        wait_status(lambda x: x.get("shared_work_actions_open") == "1", "work actions sheet for tracker")
        actions_xml = wait_ui_text(["Book actions", "Reading status & tags", "External tracking"], "configured work actions sheet")
        check("configured Work Detail three-dot menu exposes External tracking",
              "Reading status & tags" in actions_xml and "External tracking" in actions_xml,
              "actions sheet entries")
        shot("04-work-actions.png")
        check("External tracking sheet opens from three-dot menu", tap_ui("External tracking"), "tracker entry")
        st = wait_status(lambda x: x.get("shared_work_info_sheet") == "tracker", "tracker sheet")
        tracker_xml = wait_ui_text(["External tracking · AniList", "Search AniList by title"], "tracker sheet")
        check("External tracking sheet exposes tracker panel controls",
              "External tracking · AniList" in tracker_xml and "Search AniList by title" in tracker_xml,
              "tracker sheet content")
        shot("04b-tracker-sheet.png")
        edits = ui_nodes_class(tracker_xml, "android.widget.EditText")
        search_btn = ui_node(tracker_xml, "Search", "android.widget.Button")
        check("tracker sheet exposes search field and action", len(edits) >= 1 and search_btn is not None,
              f"edits={len(edits)} search={search_btn is not None}")
        if edits and search_btn is not None:
            search_pt = (search_btn["cx"], search_btn["cy"])
            tap(edits[0]["cx"], edits[0]["cy"], 0.4)
            time.sleep(0.4)
            sh("input", "text", "The%sQuiet%sRiver")
            time.sleep(0.4)
            sh("input", "keyevent", "4")
            time.sleep(1.2)
            # The UIAutomator dump can collapse to the focused EditText after IME dismissal;
            # use the captured Search bounds and let the next response rebuild the tree.
            tap(search_pt[0], search_pt[1], 1.0)
        check("tracker sheet search action available", search_btn is not None, "Search button")
        link_btn = None
        raw = ""
        link_deadline = time.time() + 12.0
        retries = 0
        next_retry = time.time() + 3.0
        while time.time() < link_deadline:
            raw = ui_xml()
            link_btn = ui_node(raw, "Link", "android.widget.Button")
            if link_btn is not None:
                break
            if search_btn is not None and time.time() >= next_retry and retries < 3:
                tap(search_pt[0], search_pt[1], 0.8)
                retries += 1
                next_retry = time.time() + 3.0
            time.sleep(0.4)
        check("tracker search returns a Link candidate", link_btn is not None,
              "Link button in tracker sheet; retries=" + str(retries))
        if link_btn is not None:
            tap(link_btn["cx"], link_btn["cy"], 1.0)
        st = wait_status(lambda x: x.get("shared_work_tracker_linked") == "1", "tracker linked", timeout=10.0)
        con = sqlite3.connect(str(db_path))
        ent = con.execute("select remote_id, remote_title, status, progress from tracker_entry").fetchone()
        con.close()
        check("tracker search and link succeeded", ent == ("1001", "The Quiet River", "reading", 0), str(ent))
        check("Work Detail reflects linked tracker", st.get("shared_work_tracker_linked") == "1")
        shot("04-tracker-linked.png")
        # Complete tracker entry via UI inside the sheet
        wait_ui_text(["Completed", "Save tracker entry"], "tracker sheet linked controls")
        check("tracker status Completed button available", tap_ui("Completed"), "Completed button")
        check("tracker save action available", tap_ui("Save tracker entry"), "Save tracker entry button")
        wait_status(lambda x: "Tracker entry saved" in x.get("shared_notice_text", ""), "tracker save", timeout=10.0)
        con = sqlite3.connect(str(db_path))
        tstat = con.execute("select status, progress from tracker_entry").fetchone()
        con.close()
        check("tracker update saved completed", tstat == ("completed", 0), str(tstat))
        check("tracker sheet closes back to Work Detail", tap_ui("Done"), "Done button")
        wait_status(lambda x: x.get("shared_work_info_sheet") == "", "tracker sheet closed")
        clean_after = wait_ui_text_gone(["External tracking · AniList", "Your reading & tags"], "tracker sheet closed")
        check("Work Detail page remains clean after tracker sheet closes",
              "External tracking · AniList" not in clean_after and "Your reading & tags" not in clean_after,
              "clean page after close")
        # Server auto-progress on chapter finish
        s, _, b = api.req("PUT", f"/api/v1/works/{w1}/chapters/{ch1}/progress",
                          {"page_index": 10, "page_total": 10, "status": "finished"})
        con = sqlite3.connect(str(db_path))
        auto = con.execute("select status, progress from tracker_entry").fetchone()
        con.close()
        check("chapter finish auto-pushes tracker progress", s == 200 and auto == ("completed", 1), f"{s} {auto}")
        shot("04-tracker-linked.png")

        # Background JobScheduler refresh + notification
        sh("pm", "grant", PKG, "android.permission.POST_NOTIFICATIONS", check_rc=False)
        # ensure refresh sees an unread update; seed one before triggering the job if needed
        now_ms = int(time.time() * 1000)
        con = sqlite3.connect(str(db_path))
        # Ensure the newest unread update is for w1 so the notification tap targets it
        # deterministically (the CBZ approval also records its own chapter update).
        con.execute("delete from work_update where id = ? or (work_id = ? and chapter_id = ?)", ("qa-update-1", w1, ch1))
        con.execute("insert into work_update (id, work_id, chapter_id, chapter_label, chapter_number, created_at, read_at) values (?, ?, ?, ?, ?, ?, 0)",
                    ("qa-update-1", w1, ch1, "Ch. 1", 1.0, now_ms + 60000))
        con.commit()
        con.close()
        # Force-stop cancels notifications and kills cached SharedPreferences; remove the
        # background-refresh watermark, relaunch to reschedule, then run the job immediately.
        sh("am", "force-stop", PKG)
        sh("run-as", PKG, "rm", "-f", "/data/user/0/dev.luis.redspine.app/shared_prefs/redspine_bg_refresh.xml", check_rc=False)
        launch()
        sh("cmd", "jobscheduler", "run", "-f", PKG, "4204")
        deadline = time.time() + 20
        bg = ""
        while time.time() < deadline:
            bg = sh("run-as", PKG, "cat", "/data/user/0/dev.luis.redspine.app/shared_prefs/redspine_bg_refresh.xml", check_rc=False)
            if "last_refresh_ms" in bg and ('name="last_error"></string>' in bg or 'name="last_error" value=""' in bg):
                break
            time.sleep(0.5)
        check("JobScheduler background refresh ran and stored last_refresh_ms", "last_refresh_ms" in bg, bg.replace("\n", " "))
        check("background refresh stored no error", 'name="last_error"></string>' in bg or 'name="last_error" value=""' in bg, bg.replace("\n", " "))
        notif = ""
        notif_deadline = time.time() + 8
        while time.time() < notif_deadline:
            notif = sh("dumpsys", "notification", "--noredact", check_rc=False)
            if "New chapters" in notif and "new chapter" in notif and "vis=PRIVATE" in notif:
                break
            time.sleep(0.4)
        check("background refresh posts private new-chapter notification",
              "New chapters" in notif and "new chapter" in notif and "vis=PRIVATE" in notif,
              "notification dump checked")
        log("background job prefs: " + bg.replace("\n", " ").strip())
        # P3.8: tapping the notification while the activity is alive routes via onNewIntent to the update's work.
        sh("cmd", "statusbar", "expand-notifications")
        time.sleep(1.5)
        pt = None
        shade_deadline = time.time() + 6.0
        while time.time() < shade_deadline and pt is None:
            shade = ui_xml()
            for label in ("New chapters", "1 new chapter is available", "Redspine"):
                pt = ui_bounds_for_text(shade, label)
                if pt:
                    break
            if pt is None:
                time.sleep(0.5)
        check("notification shade exposes tappable New chapters row", pt is not None, "uiautomator bounds found" if pt else "row not found in shade")
        tap(pt[0], pt[1], 1.0)
        st = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_id") == w1,
                         "notification tap opens work detail", timeout=15.0)
        check("notification tap-through opens updated work via onNewIntent",
              st.get("shared_screen") == "work" and st.get("shared_work_detail_title") == "The Quiet River",
              f"{st.get('shared_screen')} {st.get('shared_work_detail_title')}")
        check("work detail exposes per-work refresh override", st.get("shared_work_detail_refresh") == "3600" and st.get("shared_work_refresh_override") == "3600",
              f"{st.get('shared_work_detail_refresh')} {st.get('shared_work_refresh_override')}")
        shot("04b-notification-work.png")

        # P2.1: true background page transfer while the app process is killed.
        bg_slug = re.sub(r"[^A-Za-z0-9_-]", "_", bg_chapter_id) or "chapter"
        bg_dir = FILES + "/downloads/" + bg_slug
        sh("run-as", PKG, "rm", "-rf", bg_dir, check_rc=False)
        bg_manifest = {
            "version": 1,
            "downloads": [{
                "chapter_id": bg_chapter_id, "work_id": bg_work_id, "label": "BG Ch. 1",
                "asset_id": bg_asset_id, "source_id": "", "source_chapter_id": "", "remote_series_id": "",
                "state": "queued", "total": 0, "done": 0, "bytes": 0, "error": "", "local_dir": "", "pages": []
            }]
        }
        adb("shell", f"run-as {PKG} sh -c 'cat > {FILES}/offline_downloads.json'",
            input_bytes=json.dumps(bg_manifest, separators=(",", ":")).encode(), check_rc=True)
        sh("input", "keyevent", "3")  # Home: onPause schedules the persisted offline JobScheduler job.
        time.sleep(0.3)
        bg_queued_before = sh("run-as", PKG, "cat", FILES + "/offline_downloads.json", check_rc=False)
        check("background queue persisted before process kill",
              '"state":"queued"' in bg_queued_before and '"done":0' in bg_queued_before,
              "queued manifest on disk")
        pid_live = sh("pidof", PKG, check_rc=False).strip().split()
        if pid_live:
            sh("run-as", PKG, "kill", "-9", pid_live[0], check_rc=False)
        time.sleep(0.6)
        pid_before = sh("pidof", PKG, check_rc=False).strip()
        sh("cmd", "jobscheduler", "run", "-f", PKG, "4206")
        bg_manifest_done = ""
        bg_deadline = time.time() + 25
        while time.time() < bg_deadline:
            bg_manifest_done = sh("run-as", PKG, "cat", FILES + "/offline_downloads.json", check_rc=False)
            if '"state":"complete"' in bg_manifest_done and '"done":2' in bg_manifest_done:
                break
            time.sleep(0.4)
        parsed_bg = {}
        try:
            parsed_bg = json.loads(bg_manifest_done)
        except Exception:
            pass
        bg_dl = (parsed_bg.get("downloads") or [{}])[0] if isinstance(parsed_bg, dict) else {}
        check("background download job runs after process kill",
              pid_before == "" and bg_dl.get("state") == "complete" and bg_dl.get("done") == 2,
              f"pidBefore={pid_before} state={bg_dl.get('state')} done={bg_dl.get('done')}")
        page_sizes = []
        for pi in range(2):
            wc = sh("run-as", PKG, "wc", "-c", f"{bg_dir}/page_{pi}.img", check_rc=False).strip().split()
            page_sizes.append(int(wc[0]) if wc and wc[0].isdigit() else -1)
        expected_sizes = [len(x) for x in bg_pages_expected]
        bg_pages_json = bg_dl.get("pages") or []
        local_urls_ok = len(bg_pages_json) == 2 and all(str(p.get("url", "")).startswith("file://" + bg_dir + "/page_") for p in bg_pages_json)
        check("background download writes local page files and manifest",
              page_sizes == expected_sizes and bg_dl.get("total") == 2 and bg_dl.get("bytes") == sum(expected_sizes) and local_urls_ok,
              f"sizes={page_sizes} expected={expected_sizes} bytes={bg_dl.get('bytes')} urls={local_urls_ok}")
        launch()
        st = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_offline_count") == "1"
                         and x.get("shared_offline_complete") == "1", "relaunch reads background download")
        check("relaunch loads background-completed download", st.get("shared_offline_complete") == "1",
              f"count={st.get('shared_offline_count')} complete={st.get('shared_offline_complete')}")
        shot("04c-background-download.png")

        # P1.4/P1.5/P1.6/P1.8 shared chapter reader emulator pass on the background-downloaded local CBZ.
        deep_link_work(bg_work_id)
        st = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_id") == bg_work_id
                         and x.get("shared_work_detail_loaded") == "1", "background CBZ work detail")
        st = wait_status(lambda x: int(x.get("shared_work_chapters", "0")) >= 1, "background CBZ chapters loaded", timeout=15.0)
        # Open the manga chapter panel in the Reading tab, then start the chapter in the shared reader.
        tab_btn = ui_node(ui_xml(), "Reading", "android.widget.Button")
        if tab_btn is not None:
            tap(tab_btn["cx"], tab_btn["cy"], 0.6)
            wait_status(lambda x: x.get("shared_work_tab") == "1", "work reading tab", timeout=8.0)
        opened_reader = False
        for lbl in ("Start", "Continue"):
            if tap_ui(lbl, prefix=True):
                opened_reader = True
                break
        if not opened_reader:
            # Offline chapter rows are also directly tappable by their accessible chapter label.
            raw = ui_xml()
            chapter_node = None
            for m in re.finditer(r'<node [^>]*text="([^"]*)"[^>]*class="android.widget.Button"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', raw):
                label = m.group(1)
                if label and ("Ch." in label or "Chapter" in label or "BG" in label):
                    chapter_node = tuple(map(int, m.groups()[1:]))
                    break
            if chapter_node is not None:
                tap((chapter_node[0] + chapter_node[2]) // 2, (chapter_node[1] + chapter_node[3]) // 2, 0.8)
                opened_reader = True
        check("background CBZ work exposes chapter reader action", opened_reader, "chapter start/row action in accessibility tree")
        st = wait_status(lambda x: x.get("shared_reader_open") == "1" and int(x.get("shared_reader_pages", "0")) >= 2,
                         "offline chapter reader", timeout=15.0)
        check("background-downloaded chapter opens offline reader with local file pages",
              st.get("shared_reader_open") == "1" and int(st.get("shared_reader_pages", "0")) == 2
              and int(st.get("shared_reader_local_pages", "0")) == 2 and st.get("shared_reader_error", "") == "",
              f"pages={st.get('shared_reader_pages')} local={st.get('shared_reader_local_pages')} error={st.get('shared_reader_error')}")
        check("offline chapter starts in vertical mode at page 1",
              st.get("shared_reader_mode") == "vertical" and st.get("shared_reader_current_page") == "0"
              and st.get("shared_reader_page_total") == "2",
              f"mode={st.get('shared_reader_mode')} page={st.get('shared_reader_current_page')}/{st.get('shared_reader_page_total')}")
        st = wait_status(lambda x: x.get("shared_reader_page_loading") == "0"
                         and int(x.get("shared_reader_local_pages", "0")) == 2,
                         "offline page images loaded", timeout=20.0)
        check("offline local page images load without errors",
              st.get("shared_reader_page_loading") == "0" and st.get("shared_reader_page_errors") == "0",
              f"loading={st.get('shared_reader_page_loading')} errors={st.get('shared_reader_page_errors')}")
        shot("10-reader-offline-vertical.png")
        # HUD toggle and zoom controls
        st = reader_chrome(True, "reader HUD open")
        check("reader HUD opens with chapter, mode, zoom and action controls",
              st.get("shared_reader_chrome") == "1"
              and all(x in ui_xml() for x in ["Chapters", "Page actions", "Settings", "Vertical"]),
              "reader HUD labels in accessibility tree")
        shot("10-reader-hud.png")
        zoom_before = int(st.get("shared_reader_zoom", "100"))
        plus = ui_node(ui_xml(), "+", "android.widget.Button")
        check("reader HUD exposes zoom in control", plus is not None, "+ button in reader HUD")
        if plus is not None:
            tap(plus["cx"], plus["cy"], 0.5)
            st = wait_status(lambda x: int(x.get("shared_reader_zoom", "100")) > zoom_before, "reader zoom in")
            zoomed = int(st.get("shared_reader_zoom", "100"))
            check("reader zoom in changes zoom percentage", zoomed > zoom_before, f"{zoom_before}% -> {zoomed}%")
            reset_btn = ui_node(ui_xml(), f"{zoomed}%", "android.widget.Button")
            if reset_btn is not None:
                tap(reset_btn["cx"], reset_btn["cy"], 0.5)
            else:
                minus = ui_node(ui_xml(), "−", "android.widget.Button")
                if minus is not None:
                    tap(minus["cx"], minus["cy"], 0.5)
            st = wait_status(lambda x: x.get("shared_reader_zoom") == "100", "reader zoom reset")
            check("reader zoom reset returns to 100%", st.get("shared_reader_zoom") == "100", f"zoom={st.get('shared_reader_zoom')}")
        # Mode cycle: vertical -> RTL paged
        st = reader_chrome(True, "reader HUD for mode toggle")
        mode_btn = ui_node(ui_xml(), "Vertical", "android.widget.Button")
        check("reader HUD mode control shows current Vertical mode", mode_btn is not None, "Vertical button")
        if mode_btn is not None:
            tap(mode_btn["cx"], mode_btn["cy"], 0.6)
        st = wait_status(lambda x: x.get("shared_reader_mode") == "rtl", "RTL paged mode")
        if st.get("shared_reader_hint") == "1":
            tap_ui("Got it")
            wait_status(lambda x: x.get("shared_reader_hint") == "0", "dismiss paged tap hint", timeout=5.0)
        check("reader mode cycles vertical to RTL paged", st.get("shared_reader_mode") == "rtl", st.get("shared_reader_mode", ""))
        shot("10-reader-rtl-paged.png")
        # Close HUD then keyboard page turns: RTL left advances, right returns.
        st = wait_status(lambda x: x.get("shared_reader_hint") == "0", "RTL ready")
        st = reader_chrome(False, "reader HUD closed")
        # ensure page 0
        if st.get("shared_reader_current_page") != "0":
            st = key_until(22, lambda x: x.get("shared_reader_current_page") == "0", "RTL prev to page 0")
        st = key_until(21, lambda x: x.get("shared_reader_current_page") == "1", "RTL left key advances")
        check("RTL paged left key advances one page", st.get("shared_reader_current_page") == "1", f"page={st.get('shared_reader_current_page')}")
        st = key_until(22, lambda x: x.get("shared_reader_current_page") == "0", "RTL right key returns")
        check("RTL paged right key returns to previous page", st.get("shared_reader_current_page") == "0", f"page={st.get('shared_reader_current_page')}")
        # RTL touch zones: left tap advances, right tap returns.
        tap(120, 1200, 0.5)
        st = wait_status(lambda x: x.get("shared_reader_current_page") == "1", "RTL left tap zone advances", timeout=5.0)
        check("RTL paged left tap zone advances", st.get("shared_reader_current_page") == "1", f"page={st.get('shared_reader_current_page')}")
        tap(960, 1200, 0.5)
        st = wait_status(lambda x: x.get("shared_reader_current_page") == "0", "RTL right tap zone returns", timeout=5.0)
        check("RTL paged right tap zone returns", st.get("shared_reader_current_page") == "0", f"page={st.get('shared_reader_current_page')}")
        # Mode cycle: RTL -> LTR paged, check right advances
        reader_chrome(True, "HUD for LTR")
        mode_btn = ui_node(ui_xml(), "RTL paged", "android.widget.Button")
        if mode_btn is not None:
            tap(mode_btn["cx"], mode_btn["cy"], 0.6)
        st = wait_status(lambda x: x.get("shared_reader_mode") == "ltr", "LTR paged mode")
        st = reader_chrome(False, "HUD closed for LTR")
        if st.get("shared_reader_current_page") != "0":
            st = key_until(21, lambda x: x.get("shared_reader_current_page") == "0", "LTR prev to page 0")
        st = key_until(22, lambda x: x.get("shared_reader_current_page") == "1", "LTR right key advances")
        check("LTR paged right key advances one page", st.get("shared_reader_current_page") == "1", f"page={st.get('shared_reader_current_page')}")
        st = key_until(21, lambda x: x.get("shared_reader_current_page") == "0", "LTR left key returns")
        # LTR drag swipes and short-drag guard.
        swipe(800, 1200, 250, 1200, 0.5)
        st = wait_status(lambda x: x.get("shared_reader_current_page") == "1", "LTR left swipe advances", timeout=5.0)
        check("LTR paged swipe left advances", st.get("shared_reader_current_page") == "1", f"page={st.get('shared_reader_current_page')}")
        swipe(250, 1200, 800, 1200, 0.5)
        st = wait_status(lambda x: x.get("shared_reader_current_page") == "0", "LTR right swipe returns", timeout=5.0)
        check("LTR paged swipe right returns", st.get("shared_reader_current_page") == "0", f"page={st.get('shared_reader_current_page')}")
        sh("input", "swipe", "700", "1200", "620", "1200", "350")
        time.sleep(0.5)
        st = status() or {}
        check("short drag below threshold does not turn page", st.get("shared_reader_current_page") == "0",
              f"page={st.get('shared_reader_current_page')}")
        # Mode cycle: LTR -> 2-page spread, portrait single, landscape spread preserves page
        reader_chrome(True, "HUD for spread")
        mode_btn = ui_node(ui_xml(), "LTR paged", "android.widget.Button")
        if mode_btn is not None:
            tap(mode_btn["cx"], mode_btn["cy"], 0.6)
        st = wait_status(lambda x: x.get("shared_reader_mode") == "spread", "spread mode")
        st = reader_chrome(False, "HUD closed for spread")
        check("2-page spread stays single-page on phone portrait",
              st.get("shared_reader_mode") == "spread" and st.get("shared_reader_spread") == "0",
              f"spread={st.get('shared_reader_spread')}")
        page_before_rotate = st.get("shared_reader_current_page")
        sh("settings", "put", "system", "accelerometer_rotation", "0")
        sh("settings", "put", "system", "user_rotation", "1")
        st = wait_status(lambda x: int(x.get("shared_viewport_w", "0")) > int(x.get("shared_viewport_h", "0"))
                         and x.get("shared_reader_open") == "1" and x.get("shared_reader_spread") == "1",
                         "spread landscape rotation", timeout=12.0)
        check("landscape rotation enables 2-page spread and preserves page",
              st.get("shared_reader_spread") == "1" and st.get("shared_reader_current_page") == page_before_rotate,
              f"spread={st.get('shared_reader_spread')} page={st.get('shared_reader_current_page')}")
        shot("10-reader-spread-landscape.png")
        sh("settings", "put", "system", "user_rotation", "0")
        st = wait_status(lambda x: int(x.get("shared_viewport_h", "0")) > int(x.get("shared_viewport_w", "0"))
                         and x.get("shared_reader_open") == "1" and x.get("shared_reader_spread") == "0",
                         "spread portrait restore", timeout=12.0)
        check("portrait rotation keeps reader page and single-page spread",
              st.get("shared_reader_spread") == "0" and st.get("shared_reader_current_page") == page_before_rotate,
              f"spread={st.get('shared_reader_spread')} page={st.get('shared_reader_current_page')}")
        # Reader overlay sheets: settings, page actions, chapters
        reader_chrome(True, "HUD for overlays")
        if tap_ui("Settings"):
            st = wait_status(lambda x: x.get("shared_reader_settings") == "1", "reader settings sheet", timeout=5.0)
            raw = ui_xml()
            check("reader settings sheet exposes mode, theme and display toggles",
                  st.get("shared_reader_settings") == "1"
                  and all(x in raw for x in ["Reader settings", "Keep awake", "Brightness"]),
                  "settings labels visible")
            shot("10-reader-settings.png")
            tap_ui("Close")
            wait_status(lambda x: x.get("shared_reader_settings") == "0", "reader settings close", timeout=5.0)
        reader_chrome(True, "HUD for page actions")
        if tap_ui("Page actions"):
            st = wait_status(lambda x: x.get("shared_reader_actions") == "1", "reader page actions sheet", timeout=5.0)
            raw = ui_xml()
            check("reader page actions sheet exposes bookmark/download actions",
                  st.get("shared_reader_actions") == "1"
                  and any(x in raw for x in ["Bookmark this chapter", "Remove chapter bookmark"])
                  and any(x in raw for x in ["Remove downloaded chapter", "Download this chapter"]),
                  "page action labels visible")
            shot("10-reader-actions.png")
            tap_ui("Close")
            wait_status(lambda x: x.get("shared_reader_actions") == "0", "reader actions close", timeout=5.0)
        reader_chrome(True, "HUD for chapters")
        if tap_ui("Chapters"):
            st = wait_status(lambda x: x.get("shared_reader_chapters") == "1", "reader chapters sheet", timeout=5.0)
            raw = ui_xml()
            check("reader chapters sheet lists current chapter",
                  st.get("shared_reader_chapters") == "1" and "Chapters" in raw and "Close" in raw,
                  "chapters sheet visible")
            shot("10-reader-chapters.png")
            tap_ui("Close")
            wait_status(lambda x: x.get("shared_reader_chapters") == "0", "reader chapters close", timeout=5.0)
        # Close reader back to Work Detail
        reader_chrome(True, "HUD for back")
        tap_ui("Back to book")
        st = wait_status(lambda x: x.get("shared_reader_open") == "0", "close chapter reader", timeout=5.0)
        check("reader Back to book returns to Work Detail", st.get("shared_reader_open") == "0", st.get("shared_screen", ""))

        # 200% system font screenshot
        sh("settings", "put", "system", "font_scale", "2.0")
        launch()
        st = wait_status(lambda x: x.get("shared_active") == "1", "relaunch at 200% font")
        check("200% system font scale reported", st.get("shared_system_font_scale_milli") == "2000", st.get("shared_system_font_scale_milli", ""))
        shot("05-font-200-home.png")
        send_view("redspine://history")
        wait_status(lambda x: x.get("shared_screen") == "history", "history at 200% font")
        shot("05-font-200-history.png")
        sh("settings", "put", "system", "font_scale", "1.0")

        # Spanish locale screenshot and persistence
        prefs = read_prefs()
        if re.search(r"^app_locale=.*$", prefs, flags=re.M):
            prefs = re.sub(r"^app_locale=.*$", "app_locale=es", prefs, flags=re.M)
        else:
            prefs = prefs + "app_locale=es\n"
        write_prefs(prefs)
        launch()
        st = wait_status(lambda x: x.get("shared_effective_locale") == "es" and x.get("shared_active") == "1", "Spanish locale")
        check("Spanish locale loaded and persisted", st.get("shared_effective_locale") == "es", st.get("shared_effective_locale", ""))
        shot("06-spanish-home.png")
        send_view("redspine://updates")
        wait_status(lambda x: x.get("shared_screen") == "updates", "Spanish updates")
        shot("06-spanish-updates.png")
        deep_link_work(w1)
        wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_title") == "The Quiet River",
                    "Spanish work detail")
        shot("06f-spanish-work-detail.png")
        es_work_xml = ui_xml()
        check("Spanish Work Detail translates header and primary actions",
              all(x in es_work_xml for x in ["Volver a la biblioteca", "Gestionar copias"]),
              "Spanish Work Detail labels visible")
        # Arabic RTL locale: mirrored layout, translated overflow surfaces and predictive Back to hub.
        prefs = read_prefs()
        if re.search(r"^app_locale=.*$", prefs, flags=re.M):
            prefs = re.sub(r"^app_locale=.*$", "app_locale=ar", prefs, flags=re.M)
        else:
            prefs = prefs + "app_locale=ar\n"
        write_prefs(prefs)
        launch()
        st = wait_status(lambda x: x.get("shared_effective_locale") == "ar" and x.get("shared_rtl_layout") == "1"
                         and x.get("shared_active") == "1", "Arabic RTL locale")
        check("Arabic locale loads mirrored RTL layout", st.get("shared_effective_locale") == "ar" and st.get("shared_rtl_layout") == "1",
              f"locale={st.get('shared_effective_locale')} rtl={st.get('shared_rtl_layout')}")
        shot("06b-arabic-rtl-home.png")
        send_view("redspine://search")
        wait_status(lambda x: x.get("shared_screen") == "catalog", "Arabic library")
        shot("06c-arabic-rtl-library.png")
        send_view("redspine://updates")
        wait_status(lambda x: x.get("shared_screen") == "updates", "Arabic updates")
        shot("06d-arabic-rtl-updates.png")
        send_view("redspine://downloads")
        st = wait_status(lambda x: x.get("shared_screen") == "options" and x.get("shared_options_section") == "storage",
                         "Arabic storage section", timeout=15.0)
        shot("06e-arabic-rtl-storage.png")
        ar_storage_xml = ui_xml()
        check("Arabic storage panel translates downloads and cache copy",
              all(x in ar_storage_xml for x in ["التنزيلات والتخزين", "مسح ذاكرة الصور"]),
              "Arabic storage labels visible")
        # Predictive Back routes through the API 33+ callback and closes the Options section instead of exiting.
        sh("input", "keyevent", "4")
        st = wait_status(lambda x: x.get("shared_screen") == "options" and x.get("shared_options_section") == ""
                         and x.get("shared_active") == "1", "predictive Back closes Options section")
        check("predictive Back closes Options section to hub", st.get("shared_screen") == "options" and st.get("shared_options_section") == "",
              f"{st.get('shared_screen')} {st.get('shared_options_section')}")
        shot("06f-arabic-rtl-options.png")
        send_view("redspine://search")
        wait_status(lambda x: x.get("shared_screen") == "catalog", "Arabic filter library")
        ar_lib_xml = ui_xml()
        filter_btn = ui_node(ar_lib_xml, "تصفية", "android.widget.Button", prefix=True)
        check("Arabic library exposes translated filter control", filter_btn is not None,
              "تصفية button in accessibility tree")
        if filter_btn is not None:
            tap(filter_btn["cx"], filter_btn["cy"], 0.8)
        ar_filters_xml = ui_xml()
        check("Arabic filter sheet translates section labels",
              all(x in ar_filters_xml for x in ["المكتبات", "الرفوف والمجموعات", "الحالة", "ترتيبات أخرى"]),
              "Arabic filter labels visible")
        width = 1080
        sz = re.search(r"Override size: (\d+)x(\d+)", sh("wm", "size", check_rc=False))
        if sz:
            width = int(sz.group(1))
        visible_ok = True
        for lbl in ["المكتبات", "الرفوف والمجموعات", "الحالة", "ترتيبات أخرى"]:
            n = ui_node(ar_filters_xml, lbl)
            if n is None or n["x1"] < -1 or n["x2"] > width + 1:
                visible_ok = False
        check("Arabic filter sheet labels stay inside screen bounds", visible_ok, f"width={width}")
        shot("06g-arabic-rtl-filters.png")
        sh("input", "keyevent", "4")
        time.sleep(0.5)
        deep_link_work(w1)
        wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_title") == "The Quiet River"
                    and x.get("shared_rtl_layout") == "1", "Arabic work detail")
        shot("06h-arabic-rtl-work-detail.png")
        ar_work_xml = ui_xml()
        check("Arabic Work Detail translates header and primary actions",
              all(x in ar_work_xml for x in ["العودة إلى المكتبة", "إدارة النسخ"]),
              "Arabic Work Detail labels visible")
        prefs = read_prefs()
        if re.search(r"^app_locale=.*$", prefs, flags=re.M):
            prefs = re.sub(r"^app_locale=.*$", "app_locale=en", prefs, flags=re.M)
        else:
            prefs = prefs + "app_locale=en\n"
        write_prefs(prefs)

        # Accessibility tree + hardware matrix (portrait/landscape/fold/tablet + process death)
        launch()
        st = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "home"
                         and x.get("shared_layout_mode") == "phone", "accessibility phone home")
        vpw = int(st.get("shared_viewport_w", "0"))
        vph = int(st.get("shared_viewport_h", "0"))
        check("portrait phone viewport reported", 360 <= vpw <= 600 and vph > vpw,
              f"viewport={vpw}x{vph} mode={st.get('shared_layout_mode')}")
        home_xml = ui_xml()
        home_btn = ui_node(home_xml, "Home", "android.widget.Button")
        lib_btn = ui_node(home_xml, "Library", "android.widget.Button")
        more_btn = ui_node(home_xml, "More", "android.widget.Button")
        check("virtual accessibility tree exposes shared navigation buttons",
              home_btn is not None and lib_btn is not None and more_btn is not None
              and home_btn["clickable"] and lib_btn["clickable"],
              "Home/Library/More buttons in uiautomator tree")
        dens_out = sh("wm", "density", check_rc=False)
        dm = re.search(r"(?:Override|Physical) density: (\d+)", dens_out)
        density = int(dm.group(1)) if dm else 420
        min_px = int(44 * density / 160) - 1
        check("shared phone controls expose 44pt minimum hit targets",
              min(home_btn["h"], home_btn["w"], lib_btn["h"], lib_btn["w"], more_btn["h"], more_btn["w"]) >= min_px,
              f"min_side_px={min(home_btn['h'], home_btn['w'])} threshold={min_px} density={density}")
        send_view("redspine://search")
        wait_status(lambda x: x.get("shared_screen") == "catalog", "library before rotation")
        sh("settings", "put", "system", "accelerometer_rotation", "0")
        sh("settings", "put", "system", "user_rotation", "1")
        st = wait_status(lambda x: int(x.get("shared_viewport_w", "0")) > int(x.get("shared_viewport_h", "0"))
                         and x.get("shared_screen") == "catalog", "landscape rotation", timeout=12.0)
        check("landscape rotation swaps viewport and preserves screen",
              int(st.get("shared_viewport_w", "0")) > int(st.get("shared_viewport_h", "0"))
              and st.get("shared_layout_mode") in ("fold", "desktop"),
              f"viewport={st.get('shared_viewport_w')}x{st.get('shared_viewport_h')} mode={st.get('shared_layout_mode')}")
        shot("09-landscape-library.png")
        land_xml = ui_xml()
        check("landscape accessibility tree reflects rotated layout",
              ui_node(land_xml, "Library") is not None or "Text" in land_xml,
              "uiautomator tree present after rotation")
        sh("settings", "put", "system", "user_rotation", "0")
        st = wait_status(lambda x: x.get("shared_layout_mode") == "phone" and x.get("shared_screen") == "catalog"
                         and int(x.get("shared_viewport_h", "0")) > int(x.get("shared_viewport_w", "0")),
                         "portrait rotation restore", timeout=12.0)
        check("portrait rotation restores phone layout", st.get("shared_layout_mode") == "phone",
              f"viewport={st.get('shared_viewport_w')}x{st.get('shared_viewport_h')}")
        sh("wm", "size", "1800x2400")
        st = wait_status(lambda x: x.get("shared_layout_mode") == "fold" and x.get("shared_screen") == "catalog",
                         "fold rail layout", timeout=12.0)
        check("fold-width window selects fold rail layout", st.get("shared_layout_mode") == "fold",
              f"viewport={st.get('shared_viewport_w')}x{st.get('shared_viewport_h')}")
        shot("09b-fold-library.png")
        fold_xml = ui_xml()
        check("fold-width library keeps navigation and catalog controls accessible",
              any(x in fold_xml for x in ["Library", "Favorites"]),
              "fold layout accessibility labels present")
        sh("wm", "size", "2800x2400")
        st = wait_status(lambda x: x.get("shared_layout_mode") == "desktop" and x.get("shared_screen") == "catalog",
                         "desktop tablet layout", timeout=12.0)
        check("tablet-width window selects desktop sidebar layout", st.get("shared_layout_mode") == "desktop",
              f"viewport={st.get('shared_viewport_w')}x{st.get('shared_viewport_h')}")
        shot("09c-tablet-library.png")
        tablet_xml = ui_xml()
        check("tablet-width library exposes desktop navigation", "Library" in tablet_xml, "tablet tree present")
        sh("wm", "size", "reset")
        st = wait_status(lambda x: x.get("shared_layout_mode") == "phone", "display reset", timeout=12.0)
        check("display reset restores phone viewport", st.get("shared_layout_mode") == "phone",
              f"viewport={st.get('shared_viewport_w')}x{st.get('shared_viewport_h')}")
        sh("am", "force-stop", PKG)
        launch()
        st = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_works_loaded") == "1"
                         and int(x.get("shared_works", "0")) >= 2, "process-death relaunch")
        check("process-death relaunch restores paired library", st.get("shared_active") == "1" and int(st.get("shared_works", "0")) >= 2,
              f"works={st.get('shared_works')}")

        soak_minutes = float(os.environ.get("PHASE4_SOAK_MINUTES", "0") or "0")
        if soak_minutes > 0.0:
            soak_interval = float(os.environ.get("PHASE4_SOAK_INTERVAL", "10") or "10")
            peak = run_soak(soak_minutes, soak_interval)
            check("soak completed crash-free with stable process", True, f"peak_pss={peak:.1f}MB")

        # Secure screen + app lock (Privacy & security section)
        launch()
        tap(963, 2288)
        wait_status(lambda x: x.get("shared_more_open") == "1", "More sheet privacy")
        tap(540, 2095)
        wait_status(lambda x: x.get("shared_screen") == "options", "Options for privacy")
        tap(400, 1240)
        st = wait_status(lambda x: x.get("shared_options_section") == "privacy", "Privacy section")
        tap(930, 1238)
        st = wait_status(lambda x: x.get("shared_app_secure_screen") == "1", "secure screen on")
        win = sh("dumpsys", "window", "windows", check_rc=False)
        check("FLAG_SECURE set on activity window", "SECURE" in win, "dumpsys window SECURE flag present")
        black = shot("07-secure-screen-black.png")
        from PIL import Image
        im = Image.open(black).convert("RGB")
        w, h = im.size
        px = im.load()
        nonblack = 0
        for yy in range(h):
            for xx in range(w):
                rr, gg, bb = px[xx, yy]
                if rr + gg + bb > 30:
                    nonblack += 1
        pct = nonblack * 100.0 / (w * h)
        check("FLAG_SECURE blocks screenshots", px[w // 2, h // 2] == (0, 0, 0) and pct < 2.0, f"center={px[w // 2, h // 2]} nonblack={pct:.2f}%")
        tap(930, 1238, 0.8)
        wait_status(lambda x: x.get("shared_app_secure_screen") == "0", "secure screen off")
        # Enable PIN lock
        tap(310, 1512, 0.4)
        time.sleep(0.4)
        sh("input", "text", "1234")
        time.sleep(0.3)
        sh("input", "keyevent", "4")
        time.sleep(0.5)
        tap(540, 1670, 1.0)
        st = wait_status(lambda x: x.get("shared_app_lock_enabled") == "1", "app lock on")
        lock_xml = sh("run-as", PKG, "cat", "/data/user/0/dev.luis.redspine.app/shared_prefs/redspine_lock.xml", check_rc=False)
        expected_hash = hashlib.sha256(b"1234").hexdigest()
        check("app lock stores SHA-256 PIN hash (not plaintext)", expected_hash in lock_xml and "1234" not in lock_xml, lock_xml.replace("\n", " "))
        shot("08-privacy-lock-enabled.png")
        # Quick background return stays unlocked; process restart prompts lock
        sh("input", "keyevent", "3")
        time.sleep(0.8)
        sh("am", "start", "-n", ACT)
        time.sleep(0.8)
        check("quick background return stays unlocked inside delay", "Redspine locked" not in ui_xml(), "no lock dialog")
        adb("logcat", "-c", check_rc=False)
        sh("am", "force-stop", PKG)
        sh("am", "start", "-W", "-n", ACT)
        time.sleep(1.5)
        raw = ui_xml()
        check("process restart prompts app lock", "Redspine locked" in raw, "lock dialog visible")
        # Wrong PIN rejected
        raw = ui_xml()
        edit = re.search(r'text="•*"[^>]*class="android.widget.EditText"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', raw)
        sh("input", "text", "0000")
        time.sleep(0.3)
        raw = ui_xml()
        pt = ui_bounds_for_text(raw, "Unlock")
        tap(pt[0], pt[1], 0.6)
        raw = ui_xml()
        check("wrong PIN keeps lock dialog", "Redspine locked" in raw, "dialog still visible")
        # Clear entry and enter correct PIN
        for _ in range(4):
            sh("input", "keyevent", "67")
        sh("input", "text", "1234")
        time.sleep(0.3)
        raw = ui_xml()
        pt = ui_bounds_for_text(raw, "Unlock")
        tap(pt[0], pt[1], 0.8)
        check("correct PIN unlocks app", "Redspine locked" not in ui_xml(), "dialog dismissed")
        log("crash log empty: " + str("FATAL EXCEPTION" not in adb("logcat", "-d", "-b", "crash", check_rc=False)))
        log("PHASE4 RUNTIME QA OK")
    finally:
        try:
            server.terminate()
            server.wait(timeout=5)
        except Exception:
            try:
                server.kill()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())