#!/usr/bin/env python3
"""Fast syntax gate for Python and shell scripts in active project trees."""
from __future__ import annotations
import ast
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_DIRS = ("scripts", "packages", "spikes")
SKIP_PARTS = {
    ".git", ".blood", "build", "dist", "node_modules", "__pycache__",
    "target", "vendor", "third_party", "evidence",
}


def iter_files(suffix: str):
    for base in BASE_DIRS:
        root = ROOT / base
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*" + suffix)):
            if not path.is_file():
                continue
            rel = path.relative_to(ROOT)
            if any(part in SKIP_PARTS for part in rel.parts):
                continue
            yield path, rel


def main() -> int:
    errors: list[str] = []
    py_count = 0
    for path, rel in iter_files(".py"):
        py_count += 1
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(rel))
        except SyntaxError as exc:
            errors.append(f"{rel}: {exc.msg} (line {exc.lineno})")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"{rel}: {exc}")

    shell_paths: dict[Path, Path] = {p: rel for p, rel in iter_files(".sh")}
    clang_wrapper = ROOT / "packages/android/tools/clang-gnu"
    if clang_wrapper.is_file():
        shell_paths[clang_wrapper] = clang_wrapper.relative_to(ROOT)
    bash = shutil.which("bash")
    sh_count = 0
    if bash:
        for path, rel in sorted(shell_paths.items(), key=lambda item: item[1].as_posix()):
            sh_count += 1
            res = subprocess.run([bash, "-n", str(path)], capture_output=True, text=True)
            if res.returncode != 0:
                detail = (res.stderr or res.stdout).strip().replace("\n", "; ")
                errors.append(f"{rel}: {detail}")

    if errors:
        for line in errors:
            print(f"FAIL: {line}")
        print(f"script syntax check FAILED ({len(errors)} problem(s))")
        return 1
    print(f"ok: script syntax ({py_count} python, {sh_count} shell)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
