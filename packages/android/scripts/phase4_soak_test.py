#!/usr/bin/env python3
"""Phase 4 hardware soak harness: repeated navigation, rotation and width changes.

Usage (emulator already booted and Phase 4 config paired):
  ANDROID_HOME=... PYTHONPATH= python3 packages/android/scripts/phase4_soak_test.py --minutes 30
For a quick smoke run use --minutes 0.5 --interval 5.
"""
import argparse
import hashlib
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SDK = Path(os.environ.get("ANDROID_HOME", str(Path.home() / ".cache/android-sdk")))
ADB = Path(os.environ.get("ADB", str(SDK / "platform-tools" / "adb")))
PKG = "dev.luis.redspine.app"
ACT = PKG + "/.RedspineActivity"
STATUS = "/data/user/0/dev.luis.redspine.app/files/status.txt"
RUN_DIR = Path(os.environ.get("PHASE4_RUN_DIR", "/tmp/opencode/phase4-runtime"))
OUT = Path(os.environ.get("PHASE4_SOAK_OUT", str(ROOT / "evidence" / "phase4" / "soak.txt")))


def adb(*args, check=True, timeout=60):
    p = subprocess.run([str(ADB), *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = p.stdout.decode("utf-8", "replace")
    if check and p.returncode != 0:
        raise RuntimeError(f"{' '.join(map(str, args))}: {out}")
    return out


def sh(*args, check=True, timeout=60):
    return adb("shell", *args, check=check, timeout=timeout)


def status():
    raw = sh("run-as", PKG, "cat", STATUS, check=False)
    out = {}
    for line in raw.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.rstrip("\r")
    return out if "state" in out else None


def pss_mb():
    raw = sh("dumpsys", "meminfo", PKG, check=False)
    m = re.search(r"TOTAL PSS:\s+(\d+)", raw)
    return int(m.group(1)) / 1024.0 if m else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--interval", type=float, default=10.0)
    args = ap.parse_args()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    lines = []

    def log(msg):
        lines.append(msg)
        print(msg, flush=True)
        OUT.write_text("\n".join(lines) + "\n")

    adb("install", "-r", str(ROOT / "artifacts" / "redspine-android-debug.apk"), check=False, timeout=180)
    sh("cmd", "statusbar", "collapse", check=False)
    sh("am", "force-stop", PKG, check=False)
    sh("am", "start", "-W", "-n", ACT, timeout=60)
    time.sleep(2.0)
    deadline = time.time() + max(args.minutes * 60.0, 1.0)
    cycle = 0
    peak_pss = 0.0
    while time.time() < deadline:
        cycle += 1
        if cycle % 4 == 1:
            sh("am", "start", "-a", "android.intent.action.VIEW", "-d", "redspine://search", "-n", ACT, check=False)
        elif cycle % 4 == 2:
            sh("am", "start", "-a", "android.intent.action.VIEW", "-d", "redspine://updates", "-n", ACT, check=False)
        elif cycle % 4 == 3:
            sh("am", "start", "-a", "android.intent.action.VIEW", "-d", "redspine://downloads", "-n", ACT, check=False)
        else:
            sh("am", "start", "-a", "android.intent.action.VIEW", "-d", "redspine://continue", "-n", ACT, check=False)
        time.sleep(0.7)
        if cycle % 3 == 0:
            sh("settings", "put", "system", "accelerometer_rotation", "0", check=False)
            sh("settings", "put", "system", "user_rotation", "1", check=False)
            time.sleep(0.6)
            sh("settings", "put", "system", "user_rotation", "0", check=False)
            time.sleep(0.4)
        if cycle % 5 == 0:
            sh("input", "swipe", "540", "1800", "540", "700", "300", check=False)
        if cycle % 7 == 0:
            size = "1800x2400" if cycle % 14 == 0 else "2800x2400"
            sh("wm", "size", size, check=False)
            time.sleep(0.5)
            sh("wm", "size", "reset", check=False)
            time.sleep(0.4)
        st = status()
        alive = st is not None and st.get("shared_active") == "1"
        pss = pss_mb()
        peak_pss = max(peak_pss, pss)
        crash = sh("logcat", "-d", "-b", "crash", check=False)
        if not alive or "FATAL EXCEPTION" in crash:
            log(f"FAIL cycle={cycle} active={alive} pss={pss:.1f}MB crash={'FATAL EXCEPTION' in crash}")
            sh("wm", "size", "reset", check=False)
            sh("settings", "put", "system", "user_rotation", "0", check=False)
            return 1
        log(f"ok cycle={cycle} screen={st.get('shared_screen')} layout={st.get('shared_layout_mode')} pss={pss:.1f}MB")
        time.sleep(args.interval)
    sh("wm", "size", "reset", check=False)
    sh("settings", "put", "system", "user_rotation", "0", check=False)
    log(f"SOAK OK cycles={cycle} peak_pss={peak_pss:.1f}MB elapsed={int(time.time() - (deadline - max(args.minutes * 60.0, 1.0)))}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
