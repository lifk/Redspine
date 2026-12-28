#!/usr/bin/env python3
"""Phone-first visual smoke (390x844 and 360x740) of the shared stub-server UI.

Forces the Blood surface to the phone target size inside a headless Firefox window and
captures element screenshots of setup, Home, More sheet, Devices, Options, Library, work
detail, Imports and Activity so phone layout, safe gutters and 44pt controls stay reviewable.
"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(ROOT))
EVIDENCE = os.path.join(ROOT, "evidence")
sys.path.insert(0, HERE)
import stub_server  # noqa: E402
import web_smoke as ws  # noqa: E402


def set_surface(m, w, h):
    m.cmd("WebDriver:SetWindowRect", {"width": max(w + 40, 1280), "height": max(h + 120, 960)})
    js = "const s=document.getElementById('surface');s.style.width='%dpx';s.style.height='%dpx';s.style.margin='0';s.style.position='relative';document.querySelector('.app-shell').style.height='%dpx';document.body.style.overflow='hidden';" % (w, h, h)
    m.val(m.cmd("WebDriver:ExecuteScript", {"script": js, "args": []}))
    time.sleep(0.55)


def capture(m, w, h, name):
    set_surface(m, w, h)
    m.shot_element("#surface", os.path.join(EVIDENCE, f"phone-{w}x{h}-{name}.png"))


def main():
    os.makedirs(EVIDENCE, exist_ok=True)
    httpd, _, _ = stub_server.start_stub(0, os.path.join(ROOT, "web"))
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    profile = os.path.join(tempfile.gettempdir(), "redspine-web-ff-profile-phone")
    shutil.rmtree(profile, ignore_errors=True)
    os.makedirs(profile, exist_ok=True)
    mport = ws.free_port()
    with open(os.path.join(profile, "user.js"), "w") as f:
        f.write(f'user_pref("marionette.port", {mport});\n')
        f.write('user_pref("browser.shell.checkDefaultBrowser", false);\n')
        f.write('user_pref("datareporting.policy.dataSubmissionEnabled", false);\n')
    ff = subprocess.Popen(["firefox", "--headless", "--no-remote", "--marionette", "--profile", profile],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log = []
    try:
        m = ws.Marionette(mport)
        m.cmd("WebDriver:Navigate", {"url": f"{base}/admin/"})
        ws.wait_for(m, lambda s: ws.control(s, "input:Username") and ws.control(s, "button:Create library"), "setup")
        capture(m, 390, 844, "setup")
        m.type_into("input[aria-label='Username']", "luis")
        m.type_into("input[aria-label='Password']", "redspine-pass-123")
        m.type_into("input[aria-label='Library name']", "Luis Library")
        m.click("button[aria-label='Create library']")
        ws.wait_for(m, lambda s: "Welcome back, luis" in s["screenText"] and "Continue reading" in s["screenText"], "home")
        capture(m, 390, 844, "home")
        m.click("button[aria-label='More']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Devices") and ws.control(s, "button:Options") and ws.control(s, "button:Sign out"), "more sheet")
        capture(m, 390, 844, "more")
        m.click("button[aria-label='Devices']")
        st = ws.wait_for(m, lambda s: "Pair a reader" in s["screenText"] and "Paired devices" in s["screenText"], "phone devices")
        capture(m, 390, 844, "devices")
        m.click("button[aria-label='More']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Options"), "more for options")
        m.click("button[aria-label='Options']")
        st = ws.wait_for(m, lambda s: "General & Updates" in s["screenText"] and "Sources & Plugins" in s["screenText"] and "Metadata & Requests" in s["screenText"], "phone options menu")
        capture(m, 390, 844, "options")
        m.click("button[aria-label*='Sources & Plugins']")
        st = ws.wait_for(m, lambda s: "← Options" in s["screenText"] and "Sources & Plugins" in s["screenText"], "phone options sources")
        capture(m, 390, 844, "options-sources")
        m.click("button[aria-label='Library']")
        st = ws.wait_for(m, lambda s: "Filters" in s["screenText"] and "Piranesi" in s["screenText"], "phone library")
        capture(m, 390, 844, "library")
        capture(m, 344, 882, "library")
        capture(m, 360, 740, "library")
        capture(m, 712, 840, "library")
        m.click("button[aria-label*='Piranesi']")
        ws.wait_for(m, lambda s: "Back to library" in s["screenText"] and "Susanna Clarke" in s["screenText"], "foldable work detail")
        capture(m, 712, 840, "work")
        m.click("button[aria-label='Back to library']")
        ws.wait_for(m, lambda s: "Books, novels, manga and webtoons" in s["screenText"], "foldable back to library")
        capture(m, 1280, 800, "library")
        set_surface(m, 1440, 900)
        ws.wait_for(m, lambda s: ws.control(s, "button:Table") is not None, "desktop table toggle")
        m.click("button[aria-label='Table']")
        ws.wait_for(m, lambda s: "Piranesi" in s["screenText"] and "TITLE & AUTHOR" in s["screenText"], "desktop table view")
        capture(m, 1440, 900, "library-table")
        set_surface(m, 712, 840)
        m.click("button[aria-label='Home']")
        ws.wait_for(m, lambda s: "Welcome back, luis" in s["screenText"], "foldable home")
        capture(m, 712, 840, "home")
        set_surface(m, 1280, 800)
        m.click("button[aria-label='Home']")
        ws.wait_for(m, lambda s: "Welcome back, luis" in s["screenText"], "desktop home")
        capture(m, 1280, 800, "home")
        set_surface(m, 390, 844)
        m.click("button[aria-label='Explore']")
        st = ws.wait_for(m, lambda s: "Browse by format" in s["screenText"] and "Libraries & shelves" in s["screenText"], "phone explore")
        capture(m, 390, 844, "explore")
        m.click("button[aria-label='Home']")
        ws.wait_for(m, lambda s: "Welcome back, luis" in s["screenText"], "phone home before 344 capture")
        capture(m, 344, 882, "home")
        set_surface(m, 390, 844)
        m.click("button[aria-label='More']")
        st = ws.wait_for(m, lambda s: ws.control(s, "button:Imports") and ws.control(s, "button:Activity") and ws.control(s, "button:Devices") and ws.control(s, "button:Options"), "more imports")
        m.click("button[aria-label='Imports']")
        st = ws.wait_for(m, lambda s: "Staged imports" in s["screenText"] and "Upload file" in s["screenText"], "phone imports")
        capture(m, 390, 844, "imports")
        m.click("button[aria-label='More']")
        ws.wait_for(m, lambda s: ws.control(s, "button:Activity"), "more activity")
        m.click("button[aria-label='Activity']")
        st = ws.wait_for(m, lambda s: "Background jobs" in s["screenText"], "phone activity")
        capture(m, 390, 844, "activity")
        for c in st["controls"]:
            for need in ("button:Home=", "button:Library=", "button:Explore=", "button:More="):
                assert ws.control(st, need) is not None, f"missing phone nav control {need}: {st['controls']}"
        log.append("captured 344x882 home/library, 390x844 setup/home/explore/more/devices/options/library/imports/activity, 360x740 library, 712x840 home/library/work (foldable rail + 2-pane), 1280x800 home/library, and 1440x900 library-table (with inspector)")
        log.append("PHONE SHOTS OK")
        print("\n".join(log))
        with open(os.path.join(EVIDENCE, "web-phone-shots.txt"), "w") as f:
            f.write("\n".join(log) + "\n")
    finally:
        try:
            ff.send_signal(signal.SIGTERM)
            ff.wait(timeout=5)
        except Exception:
            ff.kill()
        httpd.shutdown()


if __name__ == "__main__":
    main()
