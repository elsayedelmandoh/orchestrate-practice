"""Build and check the submission zip.

The packaging rules: a README inside the zip is mandatory, nested archives are
rejected, `dataset/`, virtualenvs and `__pycache__` stay out, and no key may
appear anywhere in it. This builds the zip, refuses the first three, and scans
the result for the fourth.

    python scripts/package.py --root . --out dist/code.zip
    python scripts/package.py --root code --out code.zip      # when the starter repo uses code/
"""
from __future__ import annotations

import argparse
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _redact import contains_secret, env_secrets  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

EXCLUDE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
    "dataset",
    "logs",
    "output",
    "dist",
    ".idea",
    ".vscode",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".env"}
EXCLUDE_NAMES = {".env", "log.txt", ".DS_Store"}
ARCHIVE_SUFFIXES = {".zip", ".tar", ".gz", ".tgz", ".7z", ".rar", ".bz2", ".xz"}
LARGE_FILE_BYTES = 5 * 1024 * 1024


def collect(root: Path, include_log: bool = False, skip: set[Path] | None = None) -> list[Path]:
    skip = {item.resolve() for item in (skip or set())}
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.resolve() in skip:
            continue
        relative = path.relative_to(root)
        if any(part in EXCLUDE_DIRS for part in relative.parts[:-1]):
            continue
        if relative.name in EXCLUDE_NAMES and not (include_log and relative.name == "log.txt"):
            continue
        if path.suffix.lower() in EXCLUDE_SUFFIXES:
            continue
        files.append(path)
    return files


def build(root: Path, out: Path, include_log: bool = False) -> tuple[int, list[str]]:
    """Write the zip. Returns (exit code, problems)."""
    problems: list[str] = []
    root = root.resolve()
    files = collect(root, include_log, skip={out})

    names = {path.relative_to(root).as_posix() for path in files}
    if "README.md" not in names:
        problems.append("README.md is not in the zip; the packaging rules require it")

    nested = sorted(
        name for name in names if Path(name).suffix.lower() in ARCHIVE_SUFFIXES
    )
    if nested:
        problems.append("nested archives are rejected: " + ", ".join(nested))

    secrets = env_secrets(REPO / ".env") + env_secrets(root / ".env")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(root).as_posix())

    with zipfile.ZipFile(out) as archive:
        for member in archive.namelist():
            data = archive.read(member)
            found = contains_secret(data, secrets)
            if found:
                problems.append(f"{member} contains {found}")

    return (1 if problems else 0), problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build and check the submission zip.")
    parser.add_argument("--root", default=".", help="Folder to package, usually the repo root or code/.")
    parser.add_argument("--out", default="dist/code.zip", help="Zip to write.")
    parser.add_argument("--include-log", action="store_true", help="Also put log.txt in the zip (normally uploaded separately).")
    args = parser.parse_args(argv)

    root = (REPO / args.root).resolve() if not Path(args.root).is_absolute() else Path(args.root)
    out = (REPO / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out)
    if not root.is_dir():
        print(f"error: {root} is not a folder", file=sys.stderr)
        return 2

    code, problems = build(root, out, args.include_log)
    files = collect(root, args.include_log, skip={out})
    print(f"packaged {len(files)} files into {out} ({out.stat().st_size} bytes)")
    for path in files:
        print(f"  {path.relative_to(root).as_posix()}")
    large = [path for path in files if path.stat().st_size > LARGE_FILE_BYTES]
    for path in large:
        print(f"note: {path.relative_to(root).as_posix()} is over 5 MB; it is included, "
              f"so check you meant to ship it")
    if problems:
        print("\nproblems:")
        for problem in problems:
            print(f"  - {problem}")
        return code
    print("\nno keys found in the zip, README present, no nested archives")
    return 0


if __name__ == "__main__":
    sys.exit(main())
