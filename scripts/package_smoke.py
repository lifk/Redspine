#!/usr/bin/env python3
"""Install Redspine's published Blood packages into throwaway projects, mirroring Blood Bank.

Runs `blood pkg add github:lifk/Redspine@<ref> --path <dir>` for each package that Blood Bank
indexes (core, sync-store, web, android), then `blood check` in the temp project. Requires the
commit to exist on GitHub (run after push, or in CI on push events).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WEB_CALLBACKS = [
    "api_covers", "api_deliver", "api_poll", "close_surface", "edit_surface", "open_surface",
    "read_surface_clips", "read_surface_controls", "read_surface_glyphs", "read_surface_icons",
    "read_surface_images", "read_surface_names", "read_surface_quads", "read_surface_runs",
    "read_surface_strokes", "read_surface_surfaces", "read_surface_text", "read_surface_tris",
    "step_surface",
]

PACKAGES = [
    {"name": "redspine_android_core", "path": "packages/android/core", "extra": []},
    {"name": "redspine_sync_store", "path": "packages/sync-store", "extra": ["--caps", "Clock,Fs,Stdio"]},
    {"name": "redspine_web", "path": "packages/web",
     "extra": ["--allow-ffi"] + [x for cb in WEB_CALLBACKS for x in ("--allow-callback", cb)]},
    {"name": "redspine_android", "path": "packages/android", "extra": ["--allow-ffi"]},
]


def run(cmd, cwd, env):
    p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
    return p.returncode, p.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default=os.environ.get("REDSPINE_PACKAGE_REF", ""))
    ap.add_argument("--blood", default=os.environ.get("BLOOD_BIN", "blood"))
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args()
    ref = args.ref.strip()
    if not ref:
        try:
            ref = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        except Exception:
            ref = ""
    if not ref:
        print("package smoke: no git ref (pass --ref <sha>)", file=sys.stderr)
        return 2
    root = Path(tempfile.mkdtemp(prefix="redspine-pkg-smoke-"))
    env = os.environ.copy()
    results = []
    failed = 0
    try:
        for spec in PACKAGES:
            name = spec["name"]
            proj = root / name
            proj.mkdir()
            (proj / "package.blood").write_text('Package { name: "pkg_smoke", version: "0.1.0", src: "." }\n')
            cmd = [args.blood, "pkg", "add", f"github:lifk/Redspine@{ref}", "--path", spec["path"], "--name", name] + spec["extra"]
            rc, out = run(cmd, proj, env)
            check_rc, check_out = (1, "")
            if rc == 0:
                check_rc, check_out = run([args.blood, "check"], proj, env)
            ok = rc == 0 and check_rc == 0
            if not ok:
                failed += 1
            tail = "\n".join([x for x in (out + "\n" + check_out).splitlines() if x.strip()][-8:])
            results.append({"name": name, "path": spec["path"], "ok": ok, "add_rc": rc, "check_rc": check_rc, "tail": tail})
            print(f"[{'PASS' if ok else 'FAIL'}] {name} ({spec['path']})")
            if not ok:
                print(tail)
    finally:
        if not args.keep:
            shutil.rmtree(root, ignore_errors=True)
        else:
            print(f"kept temp project at {root}")
    print("PACKAGE_SMOKE_OK packages=%d" % (len(PACKAGES) - failed) if failed == 0 else f"PACKAGE_SMOKE_FAILED failed={failed}")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())