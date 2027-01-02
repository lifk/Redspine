#!/usr/bin/env python3
"""Architecture fitness gate: pure-core boundaries, reader-core sharing, batches, sizes."""
from __future__ import annotations
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors: list[str] = []

PURE_PACKAGES = [
    "packages/protocol/package.blood",
    "packages/egress/package.blood",
    "packages/sync-engine/package.blood",
    "packages/epub/package.blood",
    "packages/client/package.blood",
]
BATCH_PACKAGES = [
    "packages/client/package.blood",
    "packages/server/package.blood",
    "packages/android/core/package.blood",
    "packages/sync-store/package.blood",
    "packages/epub/package.blood",
    "packages/egress/package.blood",
    "packages/egress_tls/package.blood",
    "packages/protocol/package.blood",
    "packages/metadata/package.blood",
]
FORBIDDEN_DEPS = {
    "packages/client/package.blood": ["redspine_server", "redspine_web", "redspine_android", "redspine_android_core", "redspine_egress_tls"],
    "packages/server/package.blood": ["redspine_client", "redspine_web", "redspine_android_core"],
    "packages/android/core/package.blood": ["redspine_server", "redspine_web", "redspine_client", "redspine_egress_tls"],
    "packages/egress/package.blood": ["redspine_egress_tls", "redspine_server"],
    "packages/egress_tls/package.blood": ["redspine_server", "redspine_sync_store"],
    "packages/protocol/package.blood": ["redspine_server", "redspine_client", "redspine_sync_store"],
    "packages/sync-engine/package.blood": ["redspine_store", "redspine_sync_store", "redspine_server", "redspine_egress_tls"],
    "packages/epub/package.blood": ["redspine_server", "redspine_client", "redspine_android_core", "redspine_egress_tls"],
}
MAX_SOURCE_LINES = 1000
MAX_FUNCTION_LINES = 850

def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8", errors="ignore")

def deps_of(manifest: str) -> set[str]:
    # dep names only inside deps/test_deps blocks (line forms: Dep { name: "x" ... })
    return set(re.findall(r'Dep\s*\{\s*name:\s*"([^"]+)"', manifest))

def main() -> int:
    for rel in PURE_PACKAGES:
        manifest = read(rel)
        m = re.search(r'^\s*caps:\s*\[([^\]]*)\]', manifest, re.M)
        if m and m.group(1).strip():
            errors.append(f"{rel}: pure package declares caps [{m.group(1).strip()}]")
        if re.search(r'^\s*ffi:\s*Ffi', manifest, re.M):
            errors.append(f"{rel}: pure package declares FFI")
    for rel, banned in FORBIDDEN_DEPS.items():
        manifest = read(rel)
        present = deps_of(manifest)
        for dep in banned:
            if dep in present:
                errors.append(f"{rel}: forbidden dependency on {dep}")
    # reader core must be shared, not copied into Android core
    for stale in ["dom.blood", "text.blood", "flow.blood", "ranges.blood", "layout.blood", "epub.blood"]:
        if (ROOT / "packages/android/core" / stale).exists():
            errors.append(f"packages/android/core/{stale}: duplicate reader core file (must live in packages/epub)")
    core_manifest = read("packages/android/core/package.blood")
    if "redspine_epub" not in deps_of(core_manifest):
        errors.append("packages/android/core/package.blood: must depend on redspine_epub")
    epub_deps = deps_of(read("packages/epub/package.blood"))
    if "html" not in epub_deps:
        errors.append("packages/epub/package.blood: must depend on first-party html for shared XHTML parsing")
    if "blood_html" in epub_deps:
        errors.append("packages/epub/package.blood: must not depend on the removed vendored blood_html package")
    for rel in BATCH_PACKAGES:
        manifest = read(rel)
        if "batches:" not in manifest:
            errors.append(f"{rel}: missing production/test batches")
        elif ".Leaf" not in manifest:
            errors.append(f"{rel}: missing .Leaf test batch")
    # source and function size budgets (all non-vendor package files, tests included)
    import re as _re
    for p in sorted((ROOT / "packages").rglob("*.blood")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT).as_posix()
        if any(part.startswith(".") for part in p.relative_to(ROOT).parts):
            continue
        if "vendor" in p.relative_to(ROOT).parts:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        file_lines = text.splitlines()
        lines = len(file_lines)
        if lines > MAX_SOURCE_LINES:
            errors.append(f"{rel}: {lines} lines exceeds source budget {MAX_SOURCE_LINES}")
        for i, line in enumerate(file_lines):
            if not _re.match(r"^(?:pub |priv )?fn [A-Za-z0-9_.]+\(", line):
                continue
            if line.rstrip().endswith("}") and "{" in line:
                end = i
            else:
                end = i + 1
                while end < len(file_lines) and file_lines[end].rstrip() != "}":
                    end += 1
            fn_lines = end - i + 1
            if fn_lines > MAX_FUNCTION_LINES:
                name = line.split("fn ", 1)[1].split("(", 1)[0]
                errors.append(f"{rel}:{i+1}: function {name} is {fn_lines} lines, exceeds function budget {MAX_FUNCTION_LINES}")
    if errors:
        for e in errors:
            print(f"FAIL: {e}")
        print(f"architecture check FAILED ({len(errors)} problem(s))")
        return 1
    print(f"ok: architecture check (pure={len(PURE_PACKAGES)} batches={len(BATCH_PACKAGES)} size_budget={MAX_SOURCE_LINES} fn_budget={MAX_FUNCTION_LINES})")
    return 0

if __name__ == "__main__":
    sys.exit(main())
