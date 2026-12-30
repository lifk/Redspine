#!/usr/bin/env python3
"""Phase 4 end-to-end soak: runs the full device QA with an integrated soak window
inside the live server/paired unlocked app fixture.

Usage:
  ANDROID_HOME=$HOME/.cache/android-sdk JAVA_HOME=$HOME/.cache/android-sdk/jdk/21 \
  REDSPINE_SERVER=/tmp/opencode/redspine-server-qa PHASE4_PORT=18120 \
  python3 packages/android/scripts/phase4_soak_test.py --minutes 30 --interval 10

The soak navigates deep links (Search/Updates/Downloads/Continue), rotates, scrolls,
and switches fold/tablet widths while sampling PSS and checking the process stays
alive and crash-free. Results are written to evidence/phase4/soak.txt.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SDK = Path(os.environ.get("ANDROID_HOME", str(Path.home() / ".cache/android-sdk")))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=30.0)
    ap.add_argument("--interval", type=float, default=10.0)
    args = ap.parse_args()
    env = os.environ.copy()
    env.setdefault("ANDROID_HOME", str(SDK))
    env.setdefault("JAVA_HOME", str(SDK / "jdk" / "21"))
    env.setdefault("REDSPINE_SERVER", "/tmp/opencode/redspine-server-qa")
    env.setdefault("PHASE4_PORT", "18120")
    env["PHASE4_SOAK_MINUTES"] = str(args.minutes)
    env["PHASE4_SOAK_INTERVAL"] = str(args.interval)
    return subprocess.call([sys.executable, str(ROOT / "scripts" / "phase4_runtime_test.py")], env=env)


if __name__ == "__main__":
    raise SystemExit(main())
