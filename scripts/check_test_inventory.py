#!/usr/bin/env python3
"""Regression gate: every Blood test file under packages/ must be run by verify-m2.sh."""
from __future__ import annotations
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERIFY = ROOT / "scripts/verify-m2.sh"
SKIP_PARTS = {".blood", "build", "vendor", "node_modules", "__pycache__"}
TEST_SUFFIXES = ("_tests.blood", "_test.blood", "_spec.blood")


def is_test_file(path: Path) -> bool:
    return path.name == "tests.blood" or path.name.endswith(TEST_SUFFIXES)


def discover_tests() -> set[Path]:
    found: set[Path] = set()
    base = ROOT / "packages"
    for path in base.rglob("*.blood"):
        rel = path.relative_to(ROOT)
        if any(part in SKIP_PARTS for part in rel.parts):
            continue
        if is_test_file(path):
            found.add(path.resolve())
    return found


def cover_directory(tests: set[Path], directory: Path, covered: set[Path]) -> None:
    directory = directory.resolve()
    for test in tests:
        if test.is_relative_to(directory):
            covered.add(test)


def main() -> int:
    if not VERIFY.is_file():
        print("FAIL: scripts/verify-m2.sh missing")
        return 1
    text = VERIFY.read_text(encoding="utf-8")
    tests = discover_tests()
    covered: set[Path] = set()

    # Android core tests need the clang wrapper in run-tests.sh; the gate delegates to it.
    android_runner = ROOT / "packages/android/run-tests.sh"
    if "run-tests.sh" in text and android_runner.is_file() and "test" in android_runner.read_text(encoding="utf-8"):
        cover_directory(tests, ROOT / "packages/android/core", covered)

    for line in text.splitlines():
        cwd = ROOT
        for part in re.split(r"&&|\|\||;", line):
            part = part.strip()
            cd = re.search(r"\bcd\s+([^\s\"']+)", part)
            if cd:
                cd_target = cd.group(1).strip("'\"()")
                if not cd_target.startswith("$"):
                    path = Path(cd_target)
                    cwd = path.resolve() if path.is_absolute() else (cwd / path).resolve()
            match = re.search(r"\bblood test\s+(.+)", part)
            if not match:
                continue
            for token in match.group(1).split():
                token = token.strip("'\"()")
                if not token or token.startswith("-") or token.startswith("$"):
                    continue
                target = (cwd / token).resolve()
                if target.is_file():
                    if target in tests:
                        covered.add(target)
                elif target.is_dir():
                    cover_directory(tests, target, covered)

    missing = sorted(tests - covered)
    if missing:
        for path in missing:
            print(f"FAIL: {path.relative_to(ROOT)} is not covered by scripts/verify-m2.sh")
        print(f"test inventory FAILED ({len(missing)} uncovered test file(s))")
        return 1
    print(f"ok: test inventory ({len(tests)} test files covered)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
