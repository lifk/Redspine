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
    "api_covers", "api_deliver", "api_poll", "api_screen", "api_upload_cancelled", "api_upload_progress",
    "close_surface", "edit_surface", "open_surface",
    "read_surface_clips", "read_surface_controls", "read_surface_glyphs", "read_surface_icons",
    "read_surface_images", "read_surface_names", "read_surface_quads", "read_surface_runs",
    "read_surface_strokes", "read_surface_surfaces", "read_surface_text", "read_surface_tris",
    "step_surface",
]

UI_GRANTS = [
    'Grant { via: ["{root}", "ui"], allow_ffi: true, allow_callbacks: ["blood_ui_live_relayout_cb"], source: .Blood }',
    'Grant { via: ["{root}", "ui.android"], allow_ffi: true, source: .Blood }',
]

PACKAGES = [
    {
        "name": "redspine_android_core",
        "path": "packages/android/core",
        "extra": [],
        "grants": UI_GRANTS,
    },
    {
        "name": "redspine_sync_store",
        "path": "packages/sync-store",
        "extra": ["--caps", "Clock,Fs,Random,Stdio"],
        "grants": [
            'Grant { via: ["{root}", "sql.sqlite", "bsqlite"], caps: [.Clock, .Fs, .Random, .Stdio], source: .Blood }',
            'Grant { via: ["{root}", "redspine_sync_engine"], source: .Git { url: "https://github.com/lifk/Redspine.git", path: "packages/sync-engine" }, caps: [.Stdio] }',
            'Grant { via: ["{root}", "sql"], caps: [.Clock], source: .Blood }',
            'Grant { via: ["{root}", "sql.sqlite"], caps: [.Clock, .Fs, .Random, .Stdio], source: .Blood }',
        ],
    },
    {
        "name": "redspine_cli",
        "path": "packages/cli",
        "extra": ["--caps", "Clock,Env,Fs,Net,Process,Random,Scheduler,Stdio,Tty"],
        "grants": [
            'Grant { via: ["{root}", "redspine_egress_tls"], source: .Git { url: "https://github.com/lifk/Redspine.git", path: "packages/egress_tls" }, allow_ffi: true, caps: [.Env, .Stdio] }',
            'Grant { via: ["{root}", "redspine_metadata"], source: .Git { url: "https://github.com/lifk/Redspine.git", path: "packages/metadata" }, allow_ffi: true, caps: [.Env, .Stdio] }',
            'Grant { via: ["{root}", "redspine_pdf_probe"], source: .Git { url: "https://github.com/lifk/Redspine.git", path: "packages/pdf-probe" }, allow_ffi: true, caps: [.Env, .Fs, .Process, .Stdio] }',
            'Grant { via: ["{root}", "bsqlite"], source: .Blood, caps: [.Clock, .Fs, .Random, .Stdio] }',
            'Grant { via: ["{root}", "sql"], source: .Blood, caps: [.Clock] }',
            'Grant { via: ["{root}", "sql.sqlite"], source: .Blood, caps: [.Clock, .Fs, .Random, .Stdio] }',
        ],
        # Root CLI wrapper: `redspine_pdf_probe.PdfiumLib` FFI provider is only valid when built
        # as the root app; `pkg add` resolving the workspace siblings is the installability check.
        "check": False,
    },
    {
        "name": "redspine_web",
        "path": "packages/web",
        "extra": ["--allow-ffi"] + [x for cb in WEB_CALLBACKS for x in ("--allow-callback", cb)],
        "grants": UI_GRANTS + [
            'Grant { via: ["{root}", "redspine_client"], source: .Git { url: "https://github.com/lifk/Redspine.git", path: "packages/client" }, allow_ffi: true }',
            'Grant { via: ["{root}", "ui.web"], source: .Blood, allow_ffi: true }',
        ],
    },
    {
        "name": "redspine_android",
        "path": "packages/android",
        "extra": ["--allow-ffi"] + [x for cb in [
            "ANativeActivity_onCreate", "JNI_OnLoad", "blood_android_close", "blood_android_event",
            "blood_android_job_offline", "blood_android_job_offline_has_queued",
            "blood_android_job_refresh", "blood_android_open", "blood_android_snapshot",
        ] for x in ("--allow-callback", cb)],
        "grants": UI_GRANTS + [
            'Grant { via: ["{root}", "redspine_android_core"], source: .Git { url: "https://github.com/lifk/Redspine.git", path: "packages/android/core" }, allow_ffi: true }',
            'Grant { via: ["{root}", "redspine_client"], source: .Git { url: "https://github.com/lifk/Redspine.git", path: "packages/client" }, allow_ffi: true }',
        ],
        # Application cdylib: its platform service providers (Pdfium/WindowHost/JNI) are only
        # valid when built as the root app, so external `blood check` intentionally refuses
        # them; `pkg add` resolving the workspace sibling is the installability check here.
        "check": False,
    },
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
            grants = "\n".join("        " + g.replace("{root}", name) for g in spec["grants"])
            (proj / "package.blood").write_text(
                'Package {\n    name: "pkg_smoke"\n    version: "0.1.0"\n    src: "."\n    grants: [\n'
                + grants + '\n    ]\n}\n')
            (proj / "smoke.blood").write_text("namespace pkg_smoke\npub fn ok() -> u64 { 1u64 }\n")
            cmd = [args.blood, "pkg", "add", f"github:lifk/Redspine@{ref}", "--path", spec["path"], "--name", name] + spec["extra"]
            rc, out = run(cmd, proj, env)
            check_rc, check_out = (0, "")
            if rc == 0 and spec.get("check", True):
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