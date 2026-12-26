#!/usr/bin/env python3
"""UX runtime checks for the merged shared Web/Android app shell and native reader."""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reader_runtime_test as rt

ROOT = Path(__file__).resolve().parent.parent
SDK = Path(os.environ.get("ANDROID_HOME", "/tmp/opencode/android-sdk"))
ADB = Path(os.environ.get("ADB", str(SDK / "platform-tools" / "adb")))
PKG = "dev.luis.redspine.app"
ACT = PKG + "/android.app.NativeActivity"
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
NAV2_HOME_X = 270
NAV2_LIBRARY_X = 810
NAV_HOME_X = 105
NAV_LIBRARY_X = 270
NAV_DEVICES_X = 785
NAV_OPTIONS_X = 960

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
    server = rt.start_server()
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
        screenshot("02-merged-home.png")

        # Library is a first-class main view, not hidden under Manage.
        tap(NAV2_LIBRARY_X, NAV_Y)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog", "merged Library screen")
        check("Library opens from the main bottom navigation", st["shared_screen"] == "catalog" and st["shared_manage_mode"] == "0", st.get("shared_screen", ""))
        screenshot("03-merged-library.png")

        # Work detail shows native platform Read actions and Back returns to Library.
        tap(275, 1200)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "work detail")
        check("tapping a book opens shared work detail", "Quiet River" in st.get("shared_work_detail_title", ""), st.get("shared_work_detail_title", ""))
        screenshot("04-work-detail.png")
        back()
        st, _ = wait_status(lambda x: x.get("shared_screen") == "catalog", "Back returns to Library")
        check("hardware Back closes work detail to Library", st["shared_screen"] == "catalog")

        # Open EPUB through the shared work detail's Read action.
        tap(275, 1200)
        wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "work detail before reading")
        tap(500, 280, 1.5)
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
        tap(NAV2_HOME_X, NAV_Y)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "home" and x.get("shared_overview_reading") == "1", "Home continue reading")
        screenshot("14-home-continue.png")
        # Resume reading on the app dashboard opens the native reader directly.
        tap(500, 1265, 1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1" and x.get("reader_kind") == "epub", "resume reading opens native reader", timeout=15.0)
        check("Continue reading on Home opens the native reader", st["reader_title"].find("Quiet River") >= 0)
        back()
        st, _ = wait_status(lambda x: x.get("shared_active") == "1" and x.get("shared_screen") == "home", "Back returns to shared Home")
        check("hardware Back returns to shared Home", st["shared_screen"] == "home")

        # PDF reader entry and Back chain.
        tap(NAV2_LIBRARY_X, NAV_Y)
        wait_status(lambda x: x.get("shared_screen") == "catalog" and x.get("shared_works_loaded") == "1", "Library before PDF")
        tap(805, 1200)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "work" and x.get("shared_work_detail_loaded") == "1", "PDF work detail")
        check("PDF work detail opens from Library", "pdf_outline" in st.get("shared_work_detail_title", ""), st.get("shared_work_detail_title", ""))
        tap(500, 280, 1.5)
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
        tap(965, 145)
        st, _ = wait_status(lambda x: x.get("shared_manage_mode") == "1", "Manage toggled on")
        check("Manage toggles shared admin navigation", st["shared_manage_mode"] == "1")
        screenshot("17-manage-work-detail.png")
        tap(NAV_OPTIONS_X, NAV_Y)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "options" and x.get("shared_options_loaded") == "1", "merged Options screen")
        check("Options loads shared server settings with Android app panel", st["shared_options_server_version"] != "", st.get("shared_options_server_version", ""))
        screenshot("18-options-app.png")
        # Platform-adapted reader appearance controls persist into the native reader config.
        tap(540, 1208, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_reader_theme") == "1", "app options change reader theme")
        conf = adb_shell("run-as", PKG, "cat", CONF, check_rc=False)
        check("app reader theme updates native reader defaults", "reader_theme=1" in conf, conf.splitlines()[-1] if conf.splitlines() else "")
        tap(940, 1417, 1.0)
        st, _ = wait_status(lambda x: x.get("shared_reader_font") == "18", "app options change reader font")
        conf = adb_shell("run-as", PKG, "cat", CONF, check_rc=False)
        check("app reader font updates native reader defaults", "reader_font=18" in conf)
        swipe(540, 1800, 540, 900)
        screenshot("19-options-updates.png")
        tap(540, 1330, 1.0)
        st, _ = wait_status(lambda x: x.get("update_checking") == "0" and (x.get("update_checked") == "1" or len(x.get("update_error", "")) > 0), "merged options update check", timeout=30.0)
        check("app update check runs inside shared Options", st.get("update_checked") == "1" or len(st.get("update_error", "")) > 0, str({k: st.get(k) for k in ("update_checked", "update_available", "update_error")}))
        screenshot("20-options-update-check.png")

        # Shared Devices screen with bearer pairing-code creation still works.
        tap(NAV_DEVICES_X, NAV_Y)
        st, _ = wait_status(lambda x: x.get("shared_screen") == "devices" and x.get("shared_devices_loaded") == "1", "merged Devices screen")
        check("Devices screen loads in shared shell with bearer auth", st["shared_devices_loaded"] == "1", str(st.get("shared_devices", "")))
        screenshot("21-devices.png")
        before_codes = pairing_code_count()
        tap(290, 675, 1.5)
        st, _ = wait_status(lambda x: x.get("shared_pairing_code", "") != "", "shared pairing code created", timeout=15.0)
        after_codes = pairing_code_count()
        check("shared Devices creates pairing code with device bearer", after_codes == before_codes + 1, f"{before_codes}->{after_codes}")
        screenshot("22-pairing-code.png")

        # Unpair from the app Options panel returns to native pairing.
        tap(NAV_OPTIONS_X, NAV_Y)
        wait_status(lambda x: x.get("shared_screen") == "options", "Options before unpair")
        swipe(540, 1800, 540, 900)
        tap(540, 1541, 1.5)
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


if __name__ == "__main__":
    main()
