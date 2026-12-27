#!/usr/bin/env python3
"""UX runtime checks for the merged shared Web/Android app shell and native reader."""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reader_runtime_test as rt

ROOT = Path(__file__).resolve().parent.parent
SDK = Path(os.environ.get("ANDROID_HOME", "/tmp/opencode/android-sdk"))
ADB = Path(os.environ.get("ADB", str(SDK / "platform-tools" / "adb")))
PKG = "dev.luis.redspine.app"
ACT = PKG + "/.RedspineActivity"
FILES = "/data/user/0/dev.luis.redspine.app/files"
CONF = FILES + "/redspine.conf"
STATUS = FILES + "/status.txt"
APK = ROOT / "artifacts" / "redspine-android-debug.apk"
EVIDENCE = ROOT / "evidence" / "ux"
SHOTS = EVIDENCE / "shots"
PORT = int(os.environ.get("UX_RUNTIME_PORT", "18095"))
RUN_DIR = Path(os.environ.get("UX_RUNTIME_DIR", "/tmp/opencode/android-reader-rt-ux"))
TMP_ROOT = Path(os.environ.get("TMPDIR", "/tmp/opencode"))

NAV_Y = 2288
NAV_HOME_X = 116
NAV_LIBRARY_X = 328
NAV_IMPORTS_X = 539
NAV_ACTIVITY_X = 751
NAV_MORE_X = 963
MORE_DEVICES_Y = 1953
MORE_OPTIONS_Y = 2095
MORE_SIGNOUT_Y = 2237
# Work detail bottom action bar and tab row on 1080x2400.
WORK_READ_XY = (232, 2264)
WORK_EDIT_XY = (670, 2264)
WORK_MORE_XY = (983, 2264)
WORK_TAB_Y = 1400
WORK_TAB_OVERVIEW_X = 158
WORK_TAB_READING_X = 412
WORK_TAB_COPIES_X = 667
WORK_TAB_METADATA_X = 926
NOTICE_DISMISS_XY = (925, 2010)
SHEET_CANCEL_X = 286
SHEET_CONFIRM_X = 794
SHEET_ACTION_Y = 2237

log_lines = []
checks = []


def log(msg=""):
    print(msg, flush=True)
    log_lines.append(msg)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "ux-runtime-test.txt").write_text("\n".join(log_lines) + "\n")


def check(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    log(("[PASS] " if cond else "[FAIL] ") + name + (f" — {detail}" if detail else ""))
    if not cond:
        raise AssertionError(f"{name}: {detail}")


def adb(*args, check_rc=True, input_bytes=None, timeout=120):
    p = subprocess.run([str(ADB), *map(str, args)], input=input_bytes, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    if check_rc and p.returncode != 0:
        raise RuntimeError(f"adb failed: {' '.join(map(str, args))}\n{out}")
    return out


def adb_shell(*args, check_rc=True, input_bytes=None, timeout=120):
    return adb("shell", *args, check_rc=check_rc, input_bytes=input_bytes, timeout=timeout)


def tap(x, y, wait=1.2):
    adb_shell("input", "tap", x, y)
    time.sleep(wait)


def open_more_item(y, screen, desc, timeout=12.0):
    tap(NAV_MORE_X, NAV_Y, 0.8)
    wait_status(lambda x: x.get("shared_more_open") == "1", "More sheet open")
    tap(540, y, 1.0)
    res, _ = wait_status(lambda x: x.get("shared_screen") == screen and x.get("shared_more_open") == "0", desc, timeout=timeout)
    return res


def close_more_sheet():
    back(0.6)
    wait_status(lambda x: x.get("shared_more_open") == "0", "More sheet closed by Back")


def clear_notice(timeout=8.0):
    """Dismiss the shared notice rail when present, falling back to timer expiry."""
    st, _ = status()
    if not st or not st.get("shared_notice_text"):
        return
    tap(*NOTICE_DISMISS_XY, wait=0.5)
    deadline = time.time() + timeout
    while time.time() < deadline:
        st, _ = status()
        if st and not st.get("shared_notice_text"):
            return
        time.sleep(0.25)
    st, _ = status()
    raise AssertionError(f"notice rail did not clear: {st.get('shared_notice_text') if st else ''}")


def tap_work_read(wait=1.5):
    tap(*WORK_READ_XY, wait=wait)


def tap_work_edit(wait=1.0):
    tap(*WORK_EDIT_XY, wait=wait)


def tap_work_back(wait=1.0):
    tap(170, 385, wait=wait)


def swipe(x1, y1, x2, y2, wait=1.0):
    # Deterministic touch drag: pause before UP so Android does not fling past the target.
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


def back(wait=1.0):
    adb_shell("input", "keyevent", "4")
    time.sleep(wait)


def parse_kv(text):
    out = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.rstrip("\r")
    return out


def status():
    txt = adb_shell("run-as", PKG, "cat", STATUS, check_rc=False)
    if "state=" not in txt:
        return None, txt
    return parse_kv(txt), txt


def wait_status(pred, desc, timeout=30.0):
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        st, txt = status()
        last = txt
        if st is not None and pred(st):
            return st, txt
        time.sleep(0.25)
    raise AssertionError(f"timed out waiting for {desc}; last status:\n{last}")


def screenshot(name, wait=0.8):
    time.sleep(wait)
    data = subprocess.run([str(ADB), "exec-out", "screencap", "-p"], stdout=subprocess.PIPE, check=True).stdout
    path = SHOTS / name
    path.write_bytes(data)
    w = int.from_bytes(data[16:20], "big")
    h = int.from_bytes(data[20:24], "big")
    log(f"screenshot {path.relative_to(ROOT)} ({w}x{h}, {len(data)} bytes)")
    return w, h


def launch():
    adb("logcat", "-c", check_rc=False)
    adb_shell("am", "force-stop", PKG, check_rc=False)
    out = adb_shell("am", "start", "-W", "-n", ACT, timeout=60)
    time.sleep(1.0)
    return out


def write_config(url, code):
    adb_shell("run-as", PKG, "mkdir", "-p", FILES, check_rc=False)
    text = f"server_url={url}\npair_code={code}\ndevice_name=Android Review\ntoken=\ndevice_id=\n"
    subprocess.run([str(ADB), "shell", f"run-as {PKG} sh -c 'cat > {CONF}'"], input=text.encode(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=True)


def pairing_code_count():
    con = sqlite3.connect(str(RUN_DIR / "redspine.db"), timeout=5)
    try:
        return con.execute("select count(*) from pairing_code").fetchone()[0]
    finally:
        con.close()


def upload(api, path, authors):
    data = Path(path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    s, _, b = api.req("POST", "/api/v1/uploads", {"filename": Path(path).name, "byte_size": len(data), "sha256": sha})
    assert s == 201, (s, b)
    uid = json.loads(b)["upload_id"]
    s, _, b = api.req("PUT", f"/api/v1/uploads/{uid}", raw=data, extra_headers={"Content-Range": f"bytes 0-{len(data)-1}/{len(data)}"})
    assert s == 200, (s, b)
    s, _, b = api.req("POST", f"/api/v1/uploads/{uid}/complete", None)
    assert s == 201, (s, b)
    sid = json.loads(b)["staged_import_id"]
    for _ in range(80):
        s, _, b = api.req("GET", f"/api/v1/imports/{sid}")
        st = json.loads(b).get("state")
        if st == "needs_review":
            break
        if st in ("failed", "rejected"):
            raise RuntimeError(f"import failed: {b!r}")
        time.sleep(0.25)
    else:
        raise RuntimeError("import analysis timed out")
    s, _, b = api.req("PATCH", f"/api/v1/imports/{sid}", {"authors": authors})
    assert s == 200, (s, b)
    s, _, b = api.req("POST", f"/api/v1/imports/{sid}/approve", {"mode": "new"})
    assert s == 200, (s, b)
    d = json.loads(b)
    log(f"uploaded {Path(path).name} -> work {d['work_id']} asset {d['asset_id']}")
    return d


def ui_nodes():
    adb_shell("uiautomator", "dump", "/sdcard/redspine-ui.xml", check_rc=False, timeout=20)
    raw = adb_shell("cat", "/sdcard/redspine-ui.xml", check_rc=False)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return []
    return [n.attrib for n in root.iter("node")]


def wait_focus_contains(needles, desc, timeout=12.0):
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        last = adb_shell("dumpsys", "window", "windows", check_rc=False)
        if any(n in last for n in needles):
            return last
        time.sleep(0.25)
    raise AssertionError(f"timed out waiting for {desc}; focus dump tail:\n{last[-1200:]}")


def wait_focused_package(pkg, desc, timeout=12.0):
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        focus = adb_shell("dumpsys window | grep mCurrentFocus", check_rc=False)
        wins = adb_shell("dumpsys window windows | grep -ic documentsui", check_rc=False).strip()
        last = f"{focus} windows_documentsui={wins}"
        if pkg in focus and wins == "0":
            return last
        time.sleep(0.08)
    raise AssertionError(f"timed out waiting for {desc}; focus={last[-600:]}")


def pick_document(filename, tries=10):
    for _ in range(tries):
        nodes = ui_nodes()
        for a in nodes:
            desc = a.get("content-desc", "")
            named = a.get("text", "") == filename or desc.startswith(filename + ",") or desc.startswith(filename + " ")
            if not named or a.get("enabled") != "true":
                continue
            m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", a.get("bounds", ""))
            if not m:
                continue
            x1, y1, x2, y2 = map(int, m.groups())
            if y1 < 250 or y2 > 2300:
                continue
            tap((x1 + x2) // 2, (y1 + y2) // 2, wait=0.4)
            return True
        swipe(540, 1700, 540, 700, wait=0.5)
    return False


def scroll_to_top(swipes=10):
    for _ in range(swipes):
        swipe(540, 700, 540, 1800, wait=0.15)


def scroll_to_bottom(swipes=14):
    for _ in range(swipes):
        swipe(540, 1700, 540, 700, wait=0.15)


def write_cover_png(path):
    w, h = 240, 360
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            if x < 30:
                r, g, b = 150, 36, 52
            elif x in (30, 31) or y in (20, 21, h - 22, h - 21):
                r, g, b = 223, 173, 94
            else:
                r, g, b = 22, 94, 108
            raw += bytes((r, g, b))
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    Path(path).write_bytes(png)


def start_mock_irc():
    mock_dir = TMP_ROOT / f"redspine-ux-mock-{os.getpid()}"
    if mock_dir.exists():
        shutil.rmtree(mock_dir)
    mock_dir.mkdir(parents=True)
    certs = ROOT.parent / "egress" / "fixtures" / "tls"
    if not (certs / "server.crt").exists() or not (certs / "ca.crt").exists():
        subprocess.run(["bash", str(ROOT.parent / "egress" / "scripts" / "gen_fixtures.sh")], check=True, stdout=subprocess.DEVNULL)
    book = (ROOT.parent.parent / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub").read_bytes()
    results_path = mock_dir / "results.txt"
    book_path = mock_dir / "book.epub"
    book_path.write_bytes(book)
    expected_echo = f"!bookserver %hash42% Test Author - The Quiet River.epub ::INFO:: {len(book)}"
    results_path.write_text(
        "!helper Someone - Skip Me.exe ::INFO:: 123\n"
        + expected_echo + "\n"
        + "!bookserver Other - Another Book.pdf ::INFO:: 9999\n"
    )
    port_file = mock_dir / "mock.port"
    mock_log_path = mock_dir / "mock.log"
    mock_log = open(mock_log_path, "wb")
    mock = subprocess.Popen([
        sys.executable, str(ROOT.parent / "server" / "mock_irc_tls.py"),
        "--port-file", str(port_file), "--results", str(results_path), "--book", str(book_path),
        "--cert", str(certs / "server.crt"), "--key", str(certs / "server.key"),
        "--query", "the quiet river", "--expected-echo", expected_echo,
    ], stdout=mock_log, stderr=subprocess.STDOUT)
    deadline = time.time() + 10
    while not port_file.exists() and time.time() < deadline:
        time.sleep(0.05)
    if not port_file.exists():
        mock.terminate()
        raise RuntimeError("mock IRC server did not write port file: " + mock_log_path.read_text(errors="replace"))
    mock_port = int(port_file.read_text().strip())
    env = {
        "REDSPINE_METADATA_FIXTURE": "1",
        "REDSPINE_IRC_HOST": "127.0.0.1",
        "REDSPINE_IRC_PORT": str(mock_port),
        "REDSPINE_IRC_CHANNEL": "#ebooks",
        "REDSPINE_IRC_BOT": "search",
        "REDSPINE_IRC_NICK": "Redspine",
        "REDSPINE_IRC_CA_FILE": str(certs / "ca.crt"),
        "REDSPINE_IRC_ALLOW_LOOPBACK": "1",
        "REDSPINE_IRC_TIMEOUT_MS": "5000",
    }
    return mock, mock_log, mock_log_path, env


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / "ux-runtime-test.txt").write_text("")
    log("Redspine merged app UX runtime verification")
    check("APK exists", APK.exists(), str(APK.relative_to(ROOT)))
    check("server binary exists", Path(rt.SERVER_BIN).exists(), Path(rt.SERVER_BIN).name)

    rt.PORT = PORT
    rt.RUN_DIR = RUN_DIR
    rt.EVIDENCE = EVIDENCE
    mock, mock_log, mock_log_path, extra_env = start_mock_irc()
    server = rt.start_server(extra_env=extra_env)
    try:
        api = rt.Api(PORT)
        s, _, b = api.req("POST", "/api/v1/setup", {"username": "owner", "password": "correct-horse-battery", "server_name": "Android Reader Test Library", "library_name": "Reader Test"})
        check("server setup creates owner", s == 201, f"status={s}")
        api.login("owner", "correct-horse-battery")
        upload(api, ROOT / "core" / "fixtures" / "pdf_outline_2page.pdf", ["PDF Fixture Author"])
        epub_work = upload(api, ROOT.parent.parent / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub", ["Ursula K. Le Guin"])
        cover_png = (ROOT.parent.parent / "assets" / "redspine-logo-256.png").read_bytes()
        cover_status, _, _ = api.req("POST", f"/api/v1/works/{epub_work['work_id']}/cover/upload", raw=cover_png, extra_headers={"Content-Type": "image/png"})
        check("server uploads an EPUB cover for merged library", cover_status == 200, f"status={cover_status}")

        adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
        adb("install", "-r", str(APK), timeout=180)
        log("installed APK")
        mini_src = ROOT.parent.parent / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub"
        mini_bytes = mini_src.read_bytes()
        large_path = RUN_DIR / "parity-large.epub"
        large_path.write_bytes(mini_bytes + b"\0" * (31 * 1024 * 1024 - len(mini_bytes)))
        adb("push", str(mini_src), "/sdcard/Download/mini.epub")
        adb("push", str(ROOT / "core" / "fixtures" / "medium.epub"), "/sdcard/Download/medium.epub")
        cover_test = RUN_DIR / "parity-cover.png"
        write_cover_png(cover_test)
        adb("push", str(cover_test), "/sdcard/Download/parity-cover.png")
        adb("push", str(large_path), "/sdcard/Download/parity-large.epub")
        adb_shell("am", "broadcast", "-a", "android.intent.action.MEDIA_SCANNER_SCAN_FILE", "-d", "file:///sdcard/Download/parity-cover.png", check_rc=False)
        log("pushed upload/cover/size-cancel fixtures to /sdcard/Download")

        # Native pairing screen opens directly when no token is saved.
        adb_shell("run-as", PKG, "rm", "-f", CONF, check_rc=False)
        launch()
        time.sleep(1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "pairing" and x.get("state") == "pairing", "pairing screen")
        check("pairing screen shown without saved device", st["screen"] == "pairing" and st["state"] == "pairing", str(st.get("state")))
        screenshot("01-pairing.png")

        # Pairing opens the same shared shell as Web, with books, covers and overview loaded.
        code = api.pairing_code()
        write_config(f"http://127.0.0.1:{PORT}", code)
        launch()
        st, _ = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "home" and x.get("shared_works_loaded") == "1" and x.get("shared_overview_loaded") == "1", "merged shared home after pairing")
        check("app launches into the shared Home shell", st["shared_screen"] == "home" and st["shared_manage_mode"] == "0", str({k: st.get(k) for k in ("shared_screen", "shared_manage_mode")}))
        check("shared shell loads both books without Manage", st["shared_works"] == "2" and st["shared_overview_entries"] == "2", f"works={st['shared_works']} overview={st['shared_overview_entries']}")
        check("app platform identifies Android build", st.get("shared_app_version") == "0.2.0", st.get("shared_app_version", ""))
        check("shared shell receives Android system-bar insets", float(st.get("shared_inset_top", "0")) >= 16.0, st.get("shared_inset_top", ""))
        screenshot("02-merged-home.png")

        # Phone shell: five-tab bottom nav plus the More sheet (Devices, Options, Account).
        tap(NAV_MORE_X, NAV_Y, 0.8)
        st, _ = wait_status(lambda x: x.get("shared_more_open") == "1", "More sheet open")
        check("More sheet opens from phone bottom navigation", st.get("shared_screen") == "home", st.get("shared_screen", ""))
        screenshot("02b-more-sheet.png")
        close_more_sheet()
        check("hardware Back closes the More sheet", True)

        # Library is a first-class main view, not hidden under Manage.
        tap(NAV_LIBRARY_X, NAV_Y)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog", "merged Library screen")
        check("Library opens from the main bottom navigation", st["shared_screen"] == "catalog" and st["shared_manage_mode"] == "0", st.get("shared_screen", ""))
        screenshot("03-merged-library.png")
        tap(127, 661, 0.8)
        st, _ = wait_status(lambda x: x.get("shared_organize_panel_open") == "1", "Catalog filter sheet")
        check("Catalog Filters opens the shared phone filter sheet", st.get("shared_screen") == "catalog")
        screenshot("03b-filters-sheet.png")
        tap(SHEET_CONFIRM_X, SHEET_ACTION_Y, 0.8)
        st, _ = wait_status(lambda x: x.get("shared_organize_panel_open") == "0", "Filter sheet Show closes")
        check("Filter sheet Show button closes the sheet", st.get("shared_screen") == "catalog")

        # Work detail shows native platform Read actions and Back returns to Library.
        tap(275, 1200)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "work detail")
        check("tapping a book opens shared work detail", "Quiet River" in st.get("shared_work_detail_title", ""), st.get("shared_work_detail_title", ""))
        screenshot("04-work-detail.png")
        tap(WORK_TAB_READING_X, WORK_TAB_Y, 0.7)
        st, _ = wait_status(lambda x: x.get("shared_work_tab") == "1", "Work detail Reading tab")
        check("Work detail opens Reading tab", st.get("shared_work_tab") == "1")
        tap(WORK_TAB_COPIES_X, WORK_TAB_Y, 0.7)
        st, _ = wait_status(lambda x: x.get("shared_work_tab") == "2", "Work detail Copies tab")
        check("Work detail opens Copies tab", st.get("shared_work_tab") == "2")
        tap(WORK_TAB_OVERVIEW_X, WORK_TAB_Y, 0.7)
        st, _ = wait_status(lambda x: x.get("shared_work_tab") == "0", "Work detail Overview tab")
        tap(965, 385, 0.8)
        st, _ = wait_status(lambda x: x.get("shared_work_actions_open") == "1", "Work detail Book actions sheet")
        check("Work detail More opens the shared Book actions sheet", st.get("shared_work_actions_open") == "1")
        screenshot("04b-work-actions.png")
        back(0.7)
        st, _ = wait_status(lambda x: x.get("shared_work_actions_open") == "0", "Book actions sheet closed")
        check("Hardware Back closes the Book actions sheet", st.get("shared_work_actions_open") == "0")
        back()
        st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog", "Back returns to Library")
        check("hardware Back closes work detail to Library", st["shared_screen"] == "catalog")

        # Open EPUB through the shared work detail's Read action.
        tap(275, 1200)
        wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "work detail before reading")
        tap_work_read(1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1" and x.get("reader_kind") == "epub", "EPUB reader", timeout=15.0)
        check("Read book launches the native EPUB reader", st["reader_loaded"] == "1" and st["reader_chrome_open"] == "0", f"chrome={st['reader_chrome_open']}")
        check("EPUB reader opened The Quiet River", "Quiet River" in st.get("reader_title", "") and st["reader_page_count"] == "4", st.get("reader_title", ""))
        screenshot("05-reader-immersive.png")

        # Reader chrome, display, theme, search and contents remain native Android features.
        tap(540, 900, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "1", "reader chrome open")
        screenshot("06-reader-chrome.png")
        check("tapping reading text opens native reader options", st["reader_chrome_open"] == "1")
        tap(1000, 136, 1.0)
        st, _ = wait_status(lambda x: x.get("reader_display_open") == "1", "display panel")
        screenshot("07-reader-display.png")
        tap(780, 365, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_theme") == "1", "sepia theme")
        screenshot("08-reader-sepia-chrome.png")
        check("display panel switches reader to sepia", st["reader_theme"] == "1")
        tap(540, 1100, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "0" and x.get("reader_display_open") == "0", "immersive sepia")
        screenshot("09-reader-sepia-immersive.png")
        check("tapping text hides native reader chrome", st["reader_chrome_open"] == "0" and st["reader_display_open"] == "0")
        tap(540, 900, 1.2)
        wait_status(lambda x: x.get("reader_chrome_open") == "1", "chrome open for search")
        tap(339, 2320, 1.2)
        st, _ = wait_status(lambda x: x.get("epub_search_open") == "1", "search panel", timeout=10.0)
        screenshot("10-reader-search.png")
        check("reader Search tool opens search panel", st["epub_search_open"] == "1")
        tap(540, 1500, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "0", "search closed with chrome")
        check("closing chrome also closes search", st["epub_search_open"] == "0")
        tap(540, 900, 1.2)
        wait_status(lambda x: x.get("reader_chrome_open") == "1", "chrome open for contents")
        tap(131, 2320, 1.2)
        st, _ = wait_status(lambda x: x.get("epub_toc_open") == "1", "contents panel", timeout=10.0)
        screenshot("11-reader-contents.png")
        check("reader Contents tool opens TOC panel", st["epub_toc_open"] == "1")
        tap(540, 1500, 1.0)
        wait_status(lambda x: x.get("reader_chrome_open") == "0", "chrome closed")
        tap(540, 900, 1.0)
        wait_status(lambda x: x.get("reader_chrome_open") == "1", "chrome open for library")
        tap(105, 136, 1.5)
        st, _ = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "reader returns to shared work detail")
        check("reader Library returns to the shared shell", st["shared_active"] == "1" and st["shared_screen"] == "work")
        check("returning from reader refreshes work detail", "Quiet River" in st.get("shared_work_detail_title", ""), st.get("shared_work_detail_title", ""))
        screenshot("12-after-reader.png")

        # Back to Library refreshes overview and reading progress; Home shows Continue reading.
        back()
        st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_overview_reading") == "1", "library overview refreshed after reading", timeout=20.0)
        check("Library overview reflects reading progress", st["shared_overview_reading"] == "1" and st["shared_overview_entries"] == "2", f"reading={st['shared_overview_reading']}")
        screenshot("13-library-progress.png")
        tap(NAV_HOME_X, NAV_Y)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "home" and x.get("shared_overview_reading") == "1", "Home continue reading")
        screenshot("14-home-continue.png")
        # Resume reading on the app dashboard opens the native reader directly.
        tap(505, 1855, 1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1" and x.get("reader_kind") == "epub", "resume reading opens native reader", timeout=15.0)
        check("Continue reading on Home opens the native reader", st["reader_title"].find("Quiet River") >= 0)
        back()
        st, _ = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "home", "Back returns to shared Home")
        check("hardware Back returns to shared Home", st["shared_screen"] == "home")

        # PDF reader entry and Back chain.
        tap(NAV_LIBRARY_X, NAV_Y)
        wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works_loaded") == "1", "Library before PDF")
        tap(805, 1200)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "PDF work detail")
        check("PDF work detail opens from Library", "pdf_outline" in st.get("shared_work_detail_title", ""), st.get("shared_work_detail_title", ""))
        tap_work_read(1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1" and x.get("reader_kind") == "pdf", "PDF reader", timeout=15.0)
        check("Read launches native PDF reader", st["reader_kind"] == "pdf" and st["reader_chrome_open"] == "0")
        screenshot("15-pdf-immersive.png")
        tap(540, 1200, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "1", "PDF chrome")
        screenshot("16-pdf-chrome.png")
        tap(800, 2310, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_page") == "2", "PDF next page", timeout=10.0)
        check("PDF Next advances page in chrome", st["reader_page"] == "2")
        back()
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "0" and x.get("screen") == "reader", "back closes PDF chrome")
        check("hardware Back closes PDF chrome first", st["reader_chrome_open"] == "0")
        back()
        st, _ = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "work", "Back from PDF returns to shared shell")
        check("hardware Back from reader returns to shared work detail", st["shared_screen"] == "work" and st["screen"] == "catalog")

        # Platform-adapted Options: app panel, reader prefs, update check.
        tap(965, 193)
        st, _ = wait_status(lambda x: x.get("shared_manage_mode") == "1", "Manage toggled on")
        check("Manage toggles shared admin navigation", st["shared_manage_mode"] == "1")
        screenshot("17-manage-work-detail.png")
        back()
        wait_status(lambda x: x.get("shared_screen") == "catalog", "Back to Library before Options")
        st = open_more_item(MORE_OPTIONS_Y, "options", "merged Options screen")
        wait_status(lambda x: x.get("shared_options_loaded") == "1", "merged Options loaded")
        check("Options loads shared server settings with Android app panel", st["shared_options_server_version"] != "", st.get("shared_options_server_version", ""))
        screenshot("18-options-app.png")
        # Platform-adapted reader appearance controls persist into the native reader config.
        tap(540, 1252, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_reader_theme") == "1", "app options change reader theme")
        conf = adb_shell("run-as", PKG, "cat", CONF, check_rc=False)
        check("app reader theme updates native reader defaults", "reader_theme=1" in conf, conf.splitlines()[-1] if conf.splitlines() else "")
        tap(940, 1638, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_reader_font") == "18", "app options change reader font")
        conf = adb_shell("run-as", PKG, "cat", CONF, check_rc=False)
        check("app reader font updates native reader defaults", "reader_font=18" in conf)
        swipe(540, 1800, 540, 900)
        screenshot("19-options-updates.png")
        tap(540, 1672, 1.0)
        st, _ = wait_status(lambda x: x.get("update_checking") == "0" and (x.get("update_checked") == "1" or len(x.get("update_error", "")) > 0), "merged options update check", timeout=30.0)
        check("app update check runs inside shared Options", st.get("update_checked") == "1" or len(st.get("update_error", "")) > 0, str({k: st.get(k) for k in ("update_checked", "update_available", "update_error")}))
        screenshot("20-options-update-check.png")

        # Shared Devices screen with bearer pairing-code creation still works.
        st = open_more_item(MORE_DEVICES_Y, "devices", "merged Devices screen")
        wait_status(lambda x: x.get("shared_devices_loaded") == "1", "merged Devices loaded")
        check("Devices screen loads in shared shell with bearer auth", st["shared_devices_loaded"] == "1", str(st.get("shared_devices", "")))
        screenshot("21-devices.png")
        before_codes = pairing_code_count()
        tap(290, 786, 1.5)
        st, _ = wait_status(lambda x: x.get("shared_pairing_code", "") != "", "shared pairing code created", timeout=15.0)
        after_codes = pairing_code_count()
        check("shared Devices creates pairing code with device bearer", after_codes == before_codes + 1, f"{before_codes}->{after_codes}")
        screenshot("22-pairing-code.png")

        # --- Phase 4/5: management safety audit, native bridges and parity ----
        # Compact sync log, then revoke a seeded second device.
        scroll_to_bottom(8)
        tap(822, 1639, 1.5)
        st, _ = wait_status(lambda x: "Sync log compacted" in x.get("shared_sync_notice", ""), "shared Compact sync log")
        check("shared Compact sync log reports archived baseline", st.get("shared_sync_compact_busy") == "0", st.get("shared_sync_notice", ""))
        clear_notice()
        code2 = api.pairing_code()
        st_pair, _, b_pair = api.req("POST", "/api/v1/auth/pair", {"code": code2, "device": {"name": "Second Device", "platform": "android", "app_version": "0.2.0"}})
        check("server pairs seeded second device", st_pair == 200, f"status={st_pair}")
        second = json.loads(b_pair)
        second_token = second.get("token", "")
        second_id = second.get("device_id", "")
        tap(770, 193, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_devices") == "2" and x.get("shared_devices_loaded") == "1", "Devices refresh shows second device")
        check("Devices refresh shows two paired devices", st["shared_devices"] == "2", st.get("shared_devices", ""))
        scroll_to_bottom(8)
        tap(812, 1783, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_revoke_confirm") == "1", "revoke confirmation sheet")
        s_pre, _, b_pre = api.req("GET", "/api/v1/devices")
        pre_rev = [d for d in json.loads(b_pre).get("items", []) if d.get("id") == second_id]
        check("Revoke device first asks for confirmation without revoking", bool(pre_rev) and not pre_rev[0].get("revoked_at"), str(pre_rev)[:200])
        screenshot("23b-revoke-confirm.png")
        tap(SHEET_CONFIRM_X, SHEET_ACTION_Y, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_devices_notice") == "Device revoked" and x.get("shared_revoke_confirm") == "0", "device revoke")
        s_dev, _, b_dev = api.req("GET", "/api/v1/devices")
        devs = json.loads(b_dev).get("items", [])
        revoked = [d for d in devs if d.get("id") == second_id]
        check("Revoke device revokes the seeded second device", revoked and revoked[0].get("revoked_at"), str(revoked)[:200])
        s_rev, _, _ = api.req("GET", "/api/v1/sync/status", bearer=second_token)
        check("revoked device bearer token is rejected", s_rev == 401, f"status={s_rev}")
        screenshot("24-device-revoked.png")

        # Options keys: disable Amazon, save Google Books key, verify secret handling.
        st = open_more_item(MORE_OPTIONS_Y, "options", "Options for server settings")
        st, _ = wait_status(lambda x: x.get("shared_options_loaded") == "1", "Options loaded for server settings")
        if st.get("shared_options_edit_open") == "1":
            back(0.6)
            wait_status(lambda x: x.get("shared_options_edit_open") == "0", "Options edit closed before server settings")
            st, _ = wait_status(lambda x: x.get("shared_options_edit_open") == "0", "Options view before server settings")
        if st.get("shared_app_update_available") == "1":
            swipe(540, 1800, 540, 900, wait=0.4)
            swipe(540, 1800, 540, 1200, wait=0.4)
            tap(925, 2025, 1.0)
        else:
            swipe(540, 1800, 540, 900, wait=0.4)
            swipe(540, 1800, 540, 900, wait=0.4)
            tap(940, 1577, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_options_edit_open") == "1", "Options edit settings")
        scroll_to_bottom(12)
        tap(450, 652, 0.9)
        st, _ = wait_status(lambda x: x.get("shared_opt_amazon") == "0", "Amazon provider toggle")
        check("Options toggles Amazon provider metadata setting", st["shared_opt_amazon"] == "0")
        tap(540, 1164, 0.6)
        adb_shell("input", "text", "ux-google-key-123")
        time.sleep(0.5)
        screenshot("25-options-edit-keys.png")
        # Dismiss the IME so scroll drags reach the phone surface, return to the top of Options,
        # then scroll the Book requests panel into view where Save options sits above providers.
        back(0.4)
        for _ in range(8):
            swipe(540, 950, 540, 1800, wait=0.15)
        for _ in range(4):
            swipe(540, 1800, 540, 950, wait=0.2)
        tap(224, 1730, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_options_notice") == "Options saved", "Options save", timeout=10.0)
        check("shared Options saves provider settings", st.get("shared_options_notice") == "Options saved", st.get("shared_options_notice", ""))
        s_opt, _, b_opt = api.req("GET", "/api/v1/options")
        opt = json.loads(b_opt)
        check("saved options update Amazon and Google Books key on server", opt.get("metadata_amazon_enabled") is False and opt.get("metadata_googlebooks_configured") is True, str({k: opt.get(k) for k in ("metadata_amazon_enabled", "metadata_googlebooks_configured")}))
        status_raw = adb_shell("run-as", PKG, "cat", STATUS, check_rc=False)
        check("provider API key is not exposed in status.txt or options response", "ux-google-key-123" not in status_raw and b"ux-google-key-123" not in b_opt)
        screenshot("26-options-saved.png")

        # Upload via the Android document picker into shared Imports.
        tap(NAV_IMPORTS_X, NAV_Y, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "imports" and x.get("shared_imports_loaded") == "1", "Imports screen")
        time.sleep(0.5)
        imports_before = int(st.get("shared_imports", "0"))
        tap(230, 744, 0.8)
        wait_focus_contains(["documentsui", "DocumentsUI"], "document picker open")
        check("Upload file opens Android document picker", True)
        check("document picker selects medium.epub", pick_document("medium.epub"))
        st, _ = wait_status(lambda x: x.get("shared_upload_busy") == "0" and "Uploaded" in x.get("shared_upload_notice", ""), "book upload completion", timeout=40.0)
        check("picked EPUB uploads into shared Imports", "needs review" in st.get("shared_upload_notice", "") or "Uploaded" in st.get("shared_upload_notice", ""), st.get("shared_upload_notice", ""))
        st, _ = wait_status(lambda x: int(x.get("shared_imports", "0")) >= imports_before + 1, "import list includes uploaded EPUB", timeout=20.0)
        s_imp, _, b_imp = api.req("GET", "/api/v1/imports")
        imps = json.loads(b_imp).get("items", [])
        picked_imp = [i for i in imps if i.get("filename") == "medium.epub" and i.get("state") == "needs_review"]
        check("uploaded EPUB appears as needs_review import on server", len(picked_imp) >= 1, str([(i.get("filename"), i.get("state")) for i in imps])[:240])
        screenshot("27-upload-complete.png")

        # Cover upload through the shared work edit panel.
        tap(NAV_LIBRARY_X, NAV_Y, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works_loaded") == "1", "Library before cover upload")
        tap(275, 1200, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1" and "Quiet River" in x.get("shared_work_detail_title", ""), "Quiet River work detail for cover")
        if st.get("shared_manage_mode") != "1":
            tap(965, 193, 1.0)
            st, _ = wait_status(lambda x: x.get("shared_manage_mode") == "1", "manage mode before cover edit")
        s_wd, _, b_wd = api.req("GET", f"/api/v1/works/{epub_work['work_id']}")
        cover_before = json.loads(b_wd).get("cover_image_id", "")
        tap_work_edit(1.0)
        st, _ = wait_status(lambda x: x.get("shared_work_edit_open") == "1" and x.get("shared_work_tab") == "3" and x.get("shared_metadata_loaded") == "1", "work edit for cover")
        scroll_to_bottom(14)
        tap(540, 1685, 0.8)
        wait_focus_contains(["documentsui", "DocumentsUI"], "cover document picker open")
        check("Upload cover file opens Android document picker", True)
        check("document picker selects parity-cover.png", pick_document("parity-cover.png"))
        st, _ = wait_status(lambda x: x.get("shared_cover_busy") == "0" and x.get("shared_cover_notice") == "Cover uploaded", "cover upload completion", timeout=30.0)
        check("picked cover image uploads from work edit", st["shared_cover_notice"] == "Cover uploaded")
        s_cov, _, b_cov = api.req("GET", f"/api/v1/works/{epub_work['work_id']}")
        cover_after = json.loads(b_cov).get("cover_image_id", "")
        check("server work cover changes after upload", cover_after != "" and cover_after != cover_before, f"{cover_before[:8]}->{cover_after[:8]}")
        screenshot("28-cover-uploaded.png")
        back(1.0)
        wait_status(lambda x: x.get("shared_work_edit_open") == "0", "Back closes work edit")
        back(1.0)
        wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works_loaded") == "1", "Library before download")

        # Download/save/share bridge from the shared work detail Copies tab.
        tap(275, 1200, 1.2)
        wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "work detail before download")
        tap(WORK_TAB_COPIES_X, WORK_TAB_Y, 1.0)
        wait_status(lambda x: x.get("shared_work_tab") == "2", "Copies tab before download")
        tap(850, 1887, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_download_busy") == "0" and "Saved" in x.get("shared_download_notice", ""), "download saves to Downloads", timeout=30.0)
        check("shared Download saves EPUB through MediaStore", st.get("shared_download_saved_name") == "mini.epub" and st.get("shared_download_saved_uri", "").startswith("content://media/"), f"{st.get('shared_download_saved_name')} {st.get('shared_download_saved_uri')}")
        check("shared notice rail reports the completed download", "Saved mini.epub to Downloads" in st.get("shared_notice_text", ""), st.get("shared_notice_text", ""))
        saved_uri = st.get("shared_download_saved_uri", "")
        saved_raw = subprocess.run([str(ADB), "exec-out", "content", "read", "--uri", saved_uri], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=30).stdout if saved_uri else b""
        saved_md5 = hashlib.md5(saved_raw).hexdigest() if saved_raw else ""
        check("saved EPUB bytes match uploaded fixture", saved_md5 == hashlib.md5((ROOT.parent.parent / "spikes" / "s1-s2-reader" / "fixtures" / "mini.epub").read_bytes()).hexdigest(), saved_md5)
        screenshot("29-download-saved.png")
        st, _ = wait_status(lambda x: x.get("shared_notice_text", "") == "" and x.get("shared_notice_queue", "0") == "0", "notice auto-expires on Android timer", timeout=9.0)
        check("shared notice auto-expires via Android timer", st.get("shared_notice_text", "") == "")
        tap(850, 2018, 0.8)
        wait_focus_contains(["intentresolver", "ChooserActivity", "ResolverActivity"], "Android share chooser")
        check("Share opens Android share chooser for the saved EPUB", True)
        screenshot("30-share-chooser.png")
        back(0.8)
        back(1.0)
        wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works_loaded") == "1", "Library before metadata audit")
        tap(275, 1200, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "work detail before metadata audit")
        if st.get("shared_work_edit_open") != "1":
            if st.get("shared_manage_mode") != "1":
                tap(965, 193, 1.0)
                wait_status(lambda x: x.get("shared_manage_mode") == "1", "manage mode before metadata")
            tap_work_edit(1.0)
            st, _ = wait_status(lambda x: x.get("shared_work_edit_open") == "1" and x.get("shared_work_tab") == "3" and x.get("shared_metadata_loaded") == "1", "work edit for metadata")
        time.sleep(0.6)
        claims_before = int(st.get("shared_metadata_claims", "0"))
        for _ in range(3):
            swipe(540, 1700, 540, 700, wait=0.45)
        tap(347, 555, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_metadata_busy") == "0" and "Metadata enriched" in x.get("shared_metadata_notice", ""), "metadata enrich review", timeout=25.0)
        check("Re-enrich populates provider metadata claims", int(st.get("shared_metadata_claims", "0")) > claims_before, f"{claims_before}->{st.get('shared_metadata_claims')}")
        clear_notice()
        scroll_to_bottom(14)
        for _ in range(3):
            swipe(540, 700, 540, 1300, wait=0.35)
        tap(270, 1357, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_metadata_busy") == "0" and x.get("shared_metadata_notice") == "Metadata claim accepted and field locked", "Accept claim", timeout=15.0)
        check("Accept claim locks the accepted metadata field", int(st.get("shared_metadata_locked", "0")) >= 1, st.get("shared_metadata_notice", ""))
        s_meta, _, b_meta = api.req("GET", f"/api/v1/works/{epub_work['work_id']}/metadata")
        fp = [f for f in json.loads(b_meta).get("fields", []) if f.get("field") == "first_published"]
        check("server metadata first_published is locked after Accept claim", fp and fp[0].get("locked") is True and fp[0].get("needs_review") is False, str(fp)[:200])
        screenshot("31-metadata-accepted.png")
        tap(290, 1005, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_metadata_busy") == "0" and x.get("shared_metadata_notice") == "Metadata lock updated", "metadata unlock", timeout=15.0)
        check("metadata lock notice offers Undo in the shared notice rail", st.get("shared_notice_action") == "Undo", str({k: st.get(k) for k in ("shared_notice_text", "shared_notice_action")}))
        s_meta2, _, b_meta2 = api.req("GET", f"/api/v1/works/{epub_work['work_id']}/metadata")
        fp2 = [f for f in json.loads(b_meta2).get("fields", []) if f.get("field") == "first_published"]
        check("Unlock field updates server metadata lock", fp2 and fp2[0].get("locked") is False, str(fp2)[:200])
        back(0.8)
        wait_status(lambda x: x.get("shared_work_edit_open") == "0", "metadata edit closed")
        back(1.0)
        wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works_loaded") == "1", "Library before delete")
        clear_notice()

        # Destructive delete requires a two-step confirmation (delete the PDF work).
        tap(805, 1200, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "PDF work detail for delete")
        s_works, _, b_works = api.req("GET", "/api/v1/works")
        works_before = json.loads(b_works).get("items", [])
        pdf_work = [w for w in works_before if w.get("id") != epub_work["work_id"]]
        pdf_id = pdf_work[0]["id"] if pdf_work else ""
        if st.get("shared_manage_mode") != "1":
            tap(965, 193, 1.0)
            st, _ = wait_status(lambda x: x.get("shared_manage_mode") == "1", "manage mode before delete")
        tap_work_edit(1.0)
        wait_status(lambda x: x.get("shared_work_edit_open") == "1" and x.get("shared_work_tab") == "3", "edit open before delete")
        scroll_to_bottom(14)
        tap(200, 2050, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_delete_confirm") == "1", "delete confirmation step")
        s_keep, _, _ = api.req("GET", f"/api/v1/works/{pdf_id}")
        check("Delete book first asks for confirmation without deleting", st["shared_delete_confirm"] == "1" and s_keep == 200, f"status={s_keep}")
        screenshot("32-delete-confirm.png")
        tap(SHEET_CANCEL_X, SHEET_ACTION_Y, 0.8)
        st, _ = wait_status(lambda x: x.get("shared_delete_confirm") == "0", "Cancel delete")
        check("Cancel delete leaves the book intact", st.get("shared_screen") == "work")
        tap(200, 2050, 1.0)
        wait_status(lambda x: x.get("shared_delete_confirm") == "1", "delete confirmation again")
        tap(SHEET_CONFIRM_X, SHEET_ACTION_Y, 1.2)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_delete_busy") == "0" and int(x.get("shared_works", "0")) == len(works_before) - 1, "confirmed delete returns to catalog", timeout=20.0)
        s_gone, _, _ = api.req("GET", f"/api/v1/works/{pdf_id}")
        check("Confirm delete removes the work on server", s_gone == 404, f"status={s_gone}")

        # Upload progress + Cancel through native picker (large file).
        tap(NAV_IMPORTS_X, NAV_Y, 1.2)
        wait_status(lambda x: x.get("shared_screen") == "imports" and x.get("shared_imports_loaded") == "1", "Imports for cancel upload")
        time.sleep(0.5)
        tap(230, 744, 0.8)
        wait_focus_contains(["documentsui", "DocumentsUI"], "document picker open for cancel")
        check("document picker selects parity-large.epub", pick_document("parity-large.epub"))
        wait_focused_package(PKG, "app focus after selecting large EPUB")
        deadline = time.time() + 12.0
        st = None
        while time.time() < deadline:
            st, _ = status()
            if st and st.get("shared_upload_busy") == "1" and int(st.get("shared_upload_progress", "0")) > 0 and int(st.get("shared_upload_progress", "0")) < 100:
                break
            time.sleep(0.05)
        check("large upload shows progress before completion", st is not None and st.get("shared_upload_busy") == "1" and 0 < int(st.get("shared_upload_progress", "0")) < 100, str({k: st.get(k) for k in ("shared_upload_busy", "shared_upload_progress", "shared_upload_phase")}) if st else "no status")
        screenshot("33-upload-progress.png", wait=0.05)
        tap(908, 903, 0.05)
        st, _ = wait_status(lambda x: x.get("shared_upload_busy") == "0" and x.get("shared_upload_error") == "Upload canceled", "upload cancel", timeout=15.0)
        check("Cancel upload reports cancellation and stops upload", st["shared_upload_error"] == "Upload canceled", st.get("shared_upload_error", ""))
        con = sqlite3.connect(str(RUN_DIR / "redspine.db"), timeout=5)
        try:
            canceled_rows = con.execute("select count(*) from upload_session where filename like 'parity-large.epub' and canceled_at is not null").fetchone()[0]
        finally:
            con.close()
        check("server upload session is marked canceled", canceled_rows >= 1, f"canceled={canceled_rows}")

        # Acquisition search, result selection and staged import via mock IRC.
        scroll_to_bottom(12)
        time.sleep(0.4)
        tap(540, 1718, 0.6)
        adb_shell("input", "text", "the%squiet%sriver")
        time.sleep(0.5)
        back(0.7)
        scroll_to_bottom(12)
        time.sleep(0.4)
        tap(257, 1997, 1.0)
        try:
            st, _ = wait_status(lambda x: x.get("shared_acq_requests") != "0", "acquisition request queued", timeout=15.0)
        except AssertionError:
            st, _ = status()
        check("shared Request book queues an acquisition", st and st.get("shared_acq_requests") not in ("", "0") and st.get("shared_acq_state") == "queued", str({k: st.get(k) for k in ("shared_acq_requests", "shared_acq_state", "shared_acq_action_error", "shared_acq_notice")} if st else ""))
        items = []
        for _ in range(200):
            s_list, _, b_list = api.req("GET", "/api/v1/acquisition/requests")
            items = json.loads(b_list).get("items", [])
            if items and items[0].get("state") == "awaiting_selection":
                break
            time.sleep(0.1)
        else:
            raise AssertionError("acquisition search did not reach awaiting_selection: " + str(items[:1]))
        # Refresh requests to load results in shared UI.
        scroll_to_bottom(12)
        time.sleep(0.4)
        tap(590, 1578, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_acq_state") == "awaiting_selection" and int(x.get("shared_acq_results", "0")) >= 2, "acquisition results in shared UI", timeout=20.0)
        check("acquisition search shows selectable results", st["shared_acq_state"] == "awaiting_selection" and int(st["shared_acq_results"]) >= 2, str({k: st.get(k) for k in ("shared_acq_state", "shared_acq_results")}))
        clear_notice()
        scroll_to_bottom(12)
        time.sleep(0.4)
        screenshot("34-acquisition-results.png")
        tap(753, 1641, 1.0)
        staged_acq = ""
        final_req = {}
        for _ in range(200):
            s_list, _, b_list = api.req("GET", "/api/v1/acquisition/requests")
            items = json.loads(b_list).get("items", [])
            if items and items[0].get("state") == "import_queued":
                final_req = items[0]
                staged_acq = final_req.get("staged_import_id", "")
                break
            if items and items[0].get("state") == "failed":
                raise AssertionError("acquisition failed after select: " + str(items[0]))
            time.sleep(0.1)
        else:
            raise AssertionError("acquisition did not reach import_queued: " + str(items[:1]))
        check("Selecting an acquisition result downloads and queues the book import", bool(staged_acq) and final_req.get("selected_title") == "The Quiet River", str({k: final_req.get(k) for k in ("state", "selected_title", "staged_import_id")}))
        scroll_to_bottom(12)
        time.sleep(0.4)
        tap(590, 1578, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_acq_state") == "import_queued" and x.get("shared_acq_staged_import", "") != "", "acquisition staged import in shared UI", timeout=20.0)
        check("shared acquisition card shows staged import after refresh", st.get("shared_acq_staged_import", "") == staged_acq, st.get("shared_acq_staged_import", ""))
        s_ai, _, b_ai = api.req("GET", f"/api/v1/imports/{staged_acq}")
        a_imp = json.loads(b_ai) if s_ai == 200 else {}
        check("acquired book lands as staged needs_review import", s_ai == 200 and a_imp.get("state") == "needs_review" and a_imp.get("filename") == "The Quiet River.epub", str(a_imp)[:240])
        screenshot("35-acquisition-staged.png")
        mock.wait(timeout=15)
        mock_out = mock_log_path.read_text(errors="replace")
        check("mock TLS IRC/DCC server verified search/echo/download", mock.returncode == 0 and "MOCK_OK" in mock_out, mock_out[-400:])

        # Reduced-motion run: system animator scale 0 drives calm mode; sheets still open and close.
        adb_shell("settings", "put", "global", "animator_duration_scale", "0")
        time.sleep(0.3)
        tap(NAV_MORE_X, NAV_Y, 0.8)
        st, _ = wait_status(lambda x: x.get("shared_more_open") == "1", "More sheet under reduced motion")
        check("Reduced-motion run opens More sheet", st.get("shared_more_open") == "1")
        back(0.6)
        st, _ = wait_status(lambda x: x.get("shared_more_open") == "0", "More sheet closed under reduced motion")
        check("Reduced-motion run closes More sheet with Back", st.get("shared_more_open") == "0")
        adb_shell("settings", "put", "global", "animator_duration_scale", "1")
        time.sleep(0.2)

        # Unpair from the app Options panel returns to native pairing.
        clear_notice()
        open_more_item(MORE_OPTIONS_Y, "options", "Options before unpair")
        swipe(540, 1800, 540, 900)
        tap(540, 1905, 1.5)
        st, _ = wait_status(lambda x: x.get("state") == "pairing" and x.get("screen") == "pairing", "unpair returns to native pairing", timeout=15.0)
        conf_check = adb_shell("run-as", PKG, "cat", CONF, check_rc=False)
        check("Unpair device clears saved pairing config", "token_enc" not in conf_check, conf_check[:80])
        screenshot("23-pairing-after-unpair.png")

        crash = adb("logcat", "-d", "-b", "crash", check_rc=False)
        check("no app crash in logcat", "FATAL EXCEPTION" not in crash and PKG not in crash, crash[-300:])
        log("")
        log(f"UX_RUNTIME_OK checks={len(checks)} passed={sum(1 for _, ok, _ in checks if ok)}")
    finally:
        try:
            server.terminate()
        except Exception:
            pass
        try:
            if mock.poll() is None:
                mock.terminate()
            mock.wait(timeout=5)
        except Exception:
            try:
                mock.kill()
            except Exception:
                pass
        try:
            mock_log.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
