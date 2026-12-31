#!/usr/bin/env python3
"""Check agent documentation and tracked artifacts for drift.

Usage: python3 scripts/check_agent_docs.py [--skip-artifacts]

Checks:
  1. All relative Markdown links resolve.
  2. .blood-version == workspace.blood toolchain == blood-reference/AGENTS pin.
  3. Migration count in db.blood matches DEVELOPMENT.md, OPERATIONS.md, codebase-map.md and api_tests.
  4. Latest research note is referenced by AGENTS.md and indexed in DEVELOPMENT.md.
  5. Every server REDSPINE_* env var appears in .env.example and README.md.
  6. Tracked generated artifacts (surface.wasm, Android APK) are not older than their sources
     (git commit timestamps; skipped with --skip-artifacts or outside git).

Also runs in CI and in scripts/verify-m2.sh. Keep docs/artifacts in sync with code in the same commit.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {
    ".git", ".blood", "build", "dist", "data", "node_modules", "target",
    ".preview", "artifacts", "third_party", "vendor", "__pycache__",
}
errors: list[str] = []


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")


def expect(cond: bool, msg: str) -> None:
    if not cond:
        errors.append(msg)


def check_links() -> int:
    total = 0
    link_re = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
    for dirpath, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if not name.endswith(".md"):
                continue
            path = Path(dirpath) / name
            rel_dir = path.parent.relative_to(ROOT)
            text = path.read_text(encoding="utf-8", errors="ignore")
            for m in link_re.finditer(text):
                link = m.group(1).strip().split()[0].strip("<>")
                if not link or link.startswith("#"):
                    continue
                if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", link):
                    continue
                target_part = link.split("#", 1)[0]
                if not target_part:
                    continue
                total += 1
                target = (path.parent / target_part).resolve()
                if not target.exists():
                    errors.append(f"broken Markdown link in {path.relative_to(ROOT)}: {link}")
    return total


def check_pins() -> str:
    version = read(".blood-version").strip()
    expect(bool(re.fullmatch(r"\d+\.\d+\.\d+", version)), f".blood-version has unexpected value: {version!r}")
    workspace = read("workspace.blood")
    m = re.search(r'toolchain:\s*"([^"]+)"', workspace)
    expect(bool(m), "workspace.blood has no toolchain pin")
    if m:
        expect(m.group(1) == version, f"workspace.blood toolchain {m.group(1)} != .blood-version {version}")
    blood_ref = read("docs/agents/blood-reference.md")
    expect(f"pins **Blood {version}**" in blood_ref,
           f"docs/agents/blood-reference.md must state 'pins **Blood {version}**' (update on Blood upgrades)")
    expect(f"pinned to **{version}**" in read("AGENTS.md"),
           f"AGENTS.md must state 'pinned to **{version}**' (update on Blood upgrades)")
    return version


def check_migrations() -> int:
    db = read("packages/server/src/db.blood")
    schema = read("packages/store/src/schema.blood")
    product = read("packages/store/src/product_migrations.blood")
    if "pub fn all_migrations" not in db:
        errors.append("packages/server/src/db.blood: all_migrations() not found")
        return 0
    versions = [int(x) for x in re.findall(r"version:\s*(\d+)i64", schema + product)]
    if not versions:
        errors.append("packages/store: no migration versions parsed")
        return 0
    latest = max(versions)
    expect(sorted(versions) == list(range(1, latest + 1)) and len(versions) == latest,
           f"packages/store migrations 1..{latest} are not contiguous: {versions}")
    expect(f"fn migration_{latest}_up()" in product,
           f"packages/store/src/product_migrations.blood: missing fn migration_{latest}_up()")
    expect("redspine_store.migrations()" in db,
           "packages/server/src/db.blood: all_migrations() must delegate to redspine_store.migrations()")
    expect(f"migrations 1–{latest}" in read("docs/DEVELOPMENT.md"),
           f"docs/DEVELOPMENT.md must say 'migrations 1–{latest}' (migration count drifted)")
    expect(f"currently at migration {latest}" in read("OPERATIONS.md"),
           f"OPERATIONS.md must say 'currently at migration {latest}' (migration count drifted)")
    codebase = read("docs/agents/codebase-map.md")
    expect(f"migrations 1–{latest}" in codebase,
           f"docs/agents/codebase-map.md must say 'migrations 1–{latest}'")
    expect(f"migration **{latest}**" in codebase,
           f"docs/agents/codebase-map.md header must say 'migration **{latest}**'")
    api_tests = read("packages/server/src/api_tests.blood")
    applied = {int(x) for x in re.findall(r"(?:assert applied|assert prepare_database\(\)\?) == (\d+)u64", api_tests)}
    prepared = {x for x in applied if x > 0}
    expect(latest in applied and prepared == {latest},
           f"api_tests.blood expected migration count(s) {sorted(applied)} do not match latest migration {latest}")
    return latest


def check_research() -> str:
    notes = []
    for p in (ROOT / "docs/research").glob("*.md"):
        m = re.match(r"^(\d+)-", p.name)
        if m:
            notes.append((int(m.group(1)), p.name))
    if not notes:
        errors.append("docs/research has no numbered notes")
        return ""
    latest_num, latest_name = max(notes)
    agents = read("AGENTS.md")
    m = re.search(r"latest daily note: `([^`]+)`", agents)
    expect(bool(m) and m.group(1) == latest_name,
           f"AGENTS.md 'latest daily note' must point to the newest research note {latest_name}")
    dev = read("docs/DEVELOPMENT.md")
    expect(f"research notes 01–{latest_num}" in dev,
           f"docs/DEVELOPMENT.md must say 'research notes 01–{latest_num}'")
    expect(latest_name in dev,
           f"docs/DEVELOPMENT.md research index must reference {latest_name}")
    return latest_name


def check_env_vars() -> int:
    tokens: set[str] = set()
    for p in (ROOT / "packages/server/src").glob("*.blood"):
        tokens.update(re.findall(r"REDSPINE_[A-Z0-9_]+", p.read_text(encoding="utf-8", errors="ignore")))
    env_example = read(".env.example")
    readme = read("README.md")
    for token in sorted(tokens):
        if token not in env_example:
            errors.append(f"server env var {token} missing from .env.example")
        if token not in readme:
            errors.append(f"server env var {token} missing from README.md configuration docs")
    return len(tokens)


def last_commit_ts(paths: list[str]) -> int | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "log", "-1", "--format=%ct", "--", *paths],
            capture_output=True, text=True, check=False,
        )
    except OSError:
        return None
    if out.returncode != 0:
        return None
    value = out.stdout.strip()
    return int(value) if value.isdigit() else None


def check_artifacts() -> int:
    if subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--is-inside-work-tree"],
                      capture_output=True).returncode != 0:
        print("note: not a git checkout; skipping artifact freshness")
        return 0
    artifacts = [
        (
            "packages/web/web/surface.wasm",
            ["packages/client/src", "packages/web/src", "packages/protocol/src"],
            "cd packages/web && blood build redspine_web.web --target wasm32-unknown-unknown --emit cdylib -o web/surface.wasm",
        ),
        (
            "packages/android/artifacts/redspine-android-debug.apk",
            [
                "packages/android/abi.blood", "packages/android/abi_ffi.blood",
                "packages/android/abi_net.blood", "packages/android/abi_reader.blood",
                "packages/android/android", "packages/android/android_platform_shim.c",
                "packages/android/pdfium_shim.c", "packages/android/package.blood",
                "packages/android/host", "packages/android/core", "packages/android/vendor",
                "packages/epub", "packages/protocol/src", "packages/client/src", "packages/client/package.blood",
            ],
            "cd packages/android && ./build-apk.sh",
        ),
    ]
    checked = 0
    for artifact, sources, rebuild in artifacts:
        art_ts = last_commit_ts([artifact])
        src_ts = last_commit_ts(sources)
        if art_ts is None or src_ts is None:
            errors.append(f"artifact freshness: could not read git history for {artifact}")
            continue
        checked += 1
        if src_ts > art_ts:
            dirty = subprocess.run(
                ["git", "-C", str(ROOT), "status", "--porcelain", "--", artifact],
                capture_output=True, text=True, check=False,
            )
            if dirty.returncode == 0 and dirty.stdout.strip():
                print(f"note: {artifact} has an uncommitted rebuild (commit it together with its source change)")
            else:
                errors.append(
                    f"stale tracked artifact {artifact}: sources changed after it was last committed "
                    f"(rebuild with: {rebuild}; commit artifact + sources together)"
                )
    return checked


def main() -> int:
    skip_artifacts = "--skip-artifacts" in sys.argv[1:]
    links = check_links()
    check_pins()
    migrations = check_migrations()
    research = check_research()
    env_count = check_env_vars()
    artifacts = 0 if skip_artifacts else check_artifacts()
    if errors:
        for e in errors:
            print(f"FAIL: {e}")
        print(f"agent docs check FAILED ({len(errors)} problem(s))")
        return 1
    print(f"ok: agent docs check (links={links} migrations={migrations} env={env_count} research={research} artifacts={artifacts})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
