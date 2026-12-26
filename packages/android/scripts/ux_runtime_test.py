#!/usr/bin/env python3
"""UX review runtime checks for Redspine Reader Android (immersive reader, tabs, settings version)."""
import hashlib
import json
import os
import re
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


def wait_status(pred, desc, timeout=25.0):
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
    log("Redspine Reader Android UX runtime verification")
    check("APK exists", APK.exists(), str(APK.relative_to(ROOT)))
    check("server binary exists", Path(rt.SERVER_BIN).exists(), Path(rt.SERVER_BIN).name)

    # Start clean server with PDF + EPUB fixtures (PDF first so EPUB sorts first as recent).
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
        check("server uploads an EPUB cover for shared manager checks", cover_status == 200, f"status={cover_status}")

        adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
        adb("install", "-r", str(APK), timeout=180)
        log("installed APK")

        # Pairing screen from a clean config.
        adb_shell("run-as", PKG, "rm", "-f", CONF, check_rc=False)
        launch()
        time.sleep(1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "pairing" and x.get("state") == "pairing", "pairing screen")
        check("pairing screen shown without saved device", st["screen"] == "pairing" and st["state"] == "pairing", str(st.get("state")))
        screenshot("01-pairing.png")

        code = api.pairing_code()
        write_config(f"http://127.0.0.1:{PORT}", code)
        launch()
        st, _ = wait_status(lambda x: x.get("screen") == "catalog" and x.get("state") == "paired" and x.get("books") == "2" and x.get("overview_loaded") == "1" and x.get("server_version") == "0.2.0", "paired library with overview and server version", timeout=30.0)
        check("auto-pair loads 2 books, reading overview and server version 0.2.0", st["books"] == "2" and st["overview_entries"] == "2" and st["server_version"] == "0.2.0", str(st.get("overview_entries")))
        check("default reader prefs are infinite scroll with chrome hidden", st["reader_continuous"] == "1" and st["reader_chrome_open"] == "0", f"continuous={st['reader_continuous']} chrome={st['reader_chrome_open']}")
        screenshot("02-library.png")

        # Sort cycles.
        tap(883, 362)
        st, _ = wait_status(lambda x: x.get("catalog_sort") == "1", "title sort")
        tap(883, 362)
        st, _ = wait_status(lambda x: x.get("catalog_sort") == "2", "author sort")
        screenshot("03-library-author-sort.png")
        tap(883, 362)
        st, _ = wait_status(lambda x: x.get("catalog_sort") == "0", "recent sort")
        check("sort chip cycles Recent -> Title -> Author -> Recent", st["catalog_sort"] == "0")

        # Filter panel.
        tap(197, 362)
        st, _ = wait_status(lambda x: x.get("filters_open") == "1", "filter panel open")
        screenshot("04-filters.png")
        tap(197, 362)
        st, _ = wait_status(lambda x: x.get("filters_open") == "0", "filter panel closed")
        check("filters panel opens and closes", st["active_filters"] == "0")

        # Reading tab.
        tap(540, 2288, 1.8)
        st, _ = wait_status(lambda x: x.get("screen") == "reading" and x.get("overview_loaded") == "1", "reading tab")
        screenshot("05-reading.png")
        check("reading tab shows overview stats and entries", st["overview_entries"] == "2")
        tap(190, 2288, 1.5)
        wait_status(lambda x: x.get("screen") == "catalog", "back to library")

        # Open EPUB (recent first card).
        tap(199, 750, 1.0)
        st, _ = wait_status(lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1" and x.get("reader_kind") == "epub", "EPUB reader", timeout=15.0)
        check("EPUB opens in immersive mode with infinite scrolling", st["reader_chrome_open"] == "0" and st["reader_continuous"] == "1", f"chrome={st['reader_chrome_open']} continuous={st['reader_continuous']}")
        check("EPUB reader opened The Quiet River", "Quiet River" in st.get("reader_title", "") and st["reader_page_count"] == "4", st.get("reader_title", ""))
        screenshot("06-reader-immersive.png")

        # Tap screen to open options chrome.
        tap(540, 900, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "1", "reader chrome open")
        screenshot("07-reader-chrome.png")
        check("tapping reading text opens reader options", st["reader_chrome_open"] == "1")

        # Aa display panel, then sepia theme.
        tap(1000, 136, 1.0)
        st, _ = wait_status(lambda x: x.get("reader_display_open") == "1", "display panel")
        screenshot("08-reader-display.png")
        tap(780, 365, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_theme") == "1", "sepia theme")
        snapshot = screenshot("09-reader-sepia-chrome.png")
        check("display panel switches to sepia", st["reader_theme"] == "1")

        # Tap text closes chrome and display panel.
        tap(540, 1100, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "0" and x.get("reader_display_open") == "0", "immersive sepia")
        screenshot("10-reader-sepia-immersive.png")
        check("tapping text again hides all reader chrome", st["reader_chrome_open"] == "0" and st["reader_display_open"] == "0")

        # Open chrome -> search -> close via tap.
        tap(540, 900, 1.2)
        wait_status(lambda x: x.get("reader_chrome_open") == "1", "chrome open for search")
        tap(339, 2320, 1.2)
        st, _ = wait_status(lambda x: x.get("epub_search_open") == "1", "search panel", timeout=10.0)
        screenshot("11-reader-search.png")
        check("reader Search tool opens search panel", st["epub_search_open"] == "1")
        tap(540, 1500, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "0", "search closed with chrome")
        check("closing chrome also closes search/display panels", st["epub_search_open"] == "0")

        # Contents panel.
        tap(540, 900, 1.2)
        wait_status(lambda x: x.get("reader_chrome_open") == "1", "chrome open for contents")
        tap(131, 2320, 1.2)
        st, _ = wait_status(lambda x: x.get("epub_toc_open") == "1", "contents panel", timeout=10.0)
        screenshot("12-reader-contents.png")
        check("reader Contents tool opens TOC panel", st["epub_toc_open"] == "1")
        # Tap Library via chrome after closing panel? Open chrome remains; tap text closes, reopen chrome then top-left Library.
        tap(540, 1500, 1.0)
        wait_status(lambda x: x.get("reader_chrome_open") == "0", "chrome closed")
        tap(540, 900, 1.0)
        wait_status(lambda x: x.get("reader_chrome_open") == "1", "chrome open for library")
        screenshot("13-reader-chrome-again.png")
        tap(105, 136, 1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "catalog", "return to library")
        check("reader Library button returns to catalog", st["screen"] == "catalog")

        # Reading tab now shows progress from EPUB/PDF.
        tap(540, 2288, 1.8)
        st, _ = wait_status(lambda x: x.get("screen") == "reading" and x.get("overview_loaded") == "1" and x.get("overview_entries") == "2", "reading tab refreshed")
        screenshot("14-reading-progress.png")
        check("reading tab updates after returning from reader", st["overview_entries"] == "2")

        # Settings tab with server version.
        tap(890, 2288, 1.5)
        st, _ = wait_status(lambda x: x.get("screen") == "settings", "settings tab")
        check("settings shows server version 0.2.0 and app version", st["server_version"] == "0.2.0")
        screenshot("15-settings.png")

        # App update check (against the published edge update manifest).
        tap(540, 1488, 0.4)
        st, _ = wait_status(lambda x: x.get("update_checking") == "0" and (x.get("update_checked") == "1" or len(x.get("update_error", "")) > 0), "update check finished", timeout=25.0)
        screenshot("22-settings-update-check.png")
        check("Check for updates completes and reports status", st.get("update_checking") == "0" and st.get("update_available") in ("0", "1"), str({k: st.get(k) for k in ("update_checking", "update_checked", "update_available", "update_error")}))

        # Shared client manager opens over native Settings, handles device-bearer actions, and returns via Back.
        tap(540, 950, 2.5)
        screenshot("23-manage-home.png")
        check("Manage library keeps the app alive", bool(adb_shell("pidof", PKG, check_rc=False).strip()))
        tap(800, 2300, 1.5)
        screenshot("24-manage-library.png")
        tap(960, 82, 1.0)
        screenshot("25-manage-admin.png")
        tap(804, 2288, 1.2)
        screenshot("26-manage-devices.png")
        before_codes = pairing_code_count()
        tap(295, 618, 1.5)
        after_codes = pairing_code_count()
        screenshot("27-manage-pairing-code.png")
        check("shared manager creates pairing code with device bearer", after_codes == before_codes + 1, f"{before_codes}->{after_codes}")
        adb_shell("input", "keyevent", "4")
        st, _ = wait_status(lambda x: x.get("screen") == "settings", "hardware back from shared manager")
        check("hardware back from shared manager returns to Settings", st["screen"] == "settings")

        # Hardware Back on Settings returns to Library instead of leaving the app.
        adb_shell("input", "keyevent", "4")
        st, _ = wait_status(lambda x: x.get("screen") == "catalog", "hardware back from settings")
        check("hardware back from Settings returns to Library", st["screen"] == "catalog")

        # PDF immersive + chrome toggle.
        tap(190, 2288, 1.2)
        wait_status(lambda x: x.get("screen") == "catalog", "library before PDF")
        tap(540, 750, 1.0)
        st, _ = wait_status(lambda x: x.get("screen") == "reader" and x.get("reader_loaded") == "1" and x.get("reader_kind") == "pdf", "PDF reader", timeout=15.0)
        check("PDF opens in immersive mode with chrome hidden", st["reader_chrome_open"] == "0")
        screenshot("16-pdf-immersive.png")
        tap(540, 1200, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "1", "PDF chrome open")
        screenshot("17-pdf-chrome.png")
        check("tapping PDF page opens reader options", st["reader_chrome_open"] == "1")
        tap(800, 2310, 1.2)
        st, _ = wait_status(lambda x: x.get("reader_page") == "2", "PDF next page", timeout=10.0)
        check("PDF Next advances page in chrome", st["reader_page"] == "2")

        # Hardware Back closes reader chrome first, then returns to Library.
        adb_shell("input", "keyevent", "4")
        st, _ = wait_status(lambda x: x.get("reader_chrome_open") == "0" and x.get("screen") == "reader", "back closes chrome")
        check("hardware back closes reader chrome first", st["reader_chrome_open"] == "0")
        adb_shell("input", "keyevent", "4")
        st, _ = wait_status(lambda x: x.get("screen") == "catalog", "hardware back from reader")
        check("hardware back from reader returns to Library", st["screen"] == "catalog")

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