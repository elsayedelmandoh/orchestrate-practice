"""Build and check the two archives the submission needs.

    python code/package.py --stage          # copy the solution into submission-stage/
    python code/package.py --code           # build code.zip from the staged files
    python code/package.py --transcript     # build chat_transcript.zip (log.txt + agent-trace.zip)
    python code/package.py --all

It refuses to ship the obvious mistakes: a missing README, a dataset folder, a virtual
environment, a nested archive, or anything that looks like an API key.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STAGE = ROOT / "submission-stage"
CODE_ZIP = ROOT / "code.zip"
TRANSCRIPT_ZIP = ROOT / "chat_transcript.zip"
TRACE_DIR = ROOT / "agent-trace"
EXCLUDE_DIRS = {"__pycache__", ".venv", "venv", ".git", "dataset", "runs", "logs", "node_modules", "dist"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".zip", ".tar", ".gz", ".tgz", ".7z"}
KEY_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),
    re.compile(r"sk-[0-9A-Za-z]{20,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def stage_solution() -> list[Path]:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)
    copied: list[Path] = []
    for path in sorted(HERE.rglob("*")):
        if path.is_dir() or any(part in EXCLUDE_DIRS for part in path.parts):
            continue
        if path.suffix in EXCLUDE_SUFFIXES or path.name.startswith(".env"):
            continue
        target = STAGE / path.relative_to(HERE)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        copied.append(target)
    readme = HERE / "README.md"
    if readme.is_file():
        shutil.copy2(readme, STAGE / "README.md")
        copied.append(STAGE / "README.md")
    requirements = HERE / "requirements.txt"
    if requirements.is_file():
        shutil.copy2(requirements, STAGE / "requirements.txt")
        copied.append(STAGE / "requirements.txt")
    if TRACE_DIR.is_dir():
        shutil.copytree(TRACE_DIR, STAGE / "agent-trace", dirs_exist_ok=True)
        copied.append(STAGE / "agent-trace")
    print(f"staged {len(copied)} file(s) in {STAGE}")
    return copied


def scan_keys(paths: list[Path]) -> list[str]:
    problems = []
    for path in paths:
        if path.is_dir():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pattern in KEY_PATTERNS:
            if pattern.search(text):
                problems.append(f"{path.relative_to(ROOT)} looks like it contains a key")
    return problems


def build_code_zip() -> int:
    if not STAGE.is_dir():
        print("stage first: python code/package.py --stage", file=sys.stderr)
        return 2
    members = [p for p in STAGE.rglob("*") if p.is_file()]
    problems = scan_keys(members)
    names = [str(p.relative_to(STAGE)) for p in members]
    if "README.md" not in names:
        problems.append("README.md is not at the root of the archive")
    nested = [n for n in names if Path(n).suffix in {".zip", ".tar", ".gz", ".tgz"}]
    if nested:
        problems.append(f"nested archives: {nested}")
    if CODE_ZIP.exists():
        CODE_ZIP.unlink()
    with zipfile.ZipFile(CODE_ZIP, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in members:
            archive.write(path, path.relative_to(STAGE))
    with zipfile.ZipFile(CODE_ZIP) as archive:
        bad = archive.testzip()
        listed = archive.namelist()
    size_mb = CODE_ZIP.stat().st_size / 1_048_576
    print(f"{CODE_ZIP.name}: {len(listed)} files, {size_mb:.1f} MB, integrity {'ok' if bad is None else 'BROKEN'}")
    for problem in problems:
        print(f"  problem: {problem}")
    if problems:
        return 1
    print("  no keys found, README at the root, no nested archives")
    return 0


def build_transcript_zip() -> int:
    log_path = ROOT / "log.txt"
    if not log_path.is_file():
        print("missing log.txt at the repository root", file=sys.stderr)
        return 2
    if not TRACE_DIR.is_dir():
        print(f"missing {TRACE_DIR}; export the OpenCode session into it first", file=sys.stderr)
        return 2
    trace_zip = ROOT / "agent-trace.zip"
    if trace_zip.exists():
        trace_zip.unlink()
    with zipfile.ZipFile(trace_zip, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(TRACE_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(ROOT))
    problems = scan_keys([log_path])
    text = log_path.read_text(encoding="utf-8", errors="ignore")
    if "SESSION START" not in text:
        problems.append("log.txt has no SESSION START entry")
    if "tool=" not in text:
        problems.append("log.txt has no tool= line")
    if TRANSCRIPT_ZIP.exists():
        TRANSCRIPT_ZIP.unlink()
    with zipfile.ZipFile(TRANSCRIPT_ZIP, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(log_path, "log.txt")
        archive.write(trace_zip, "agent-trace.zip")
    with zipfile.ZipFile(TRANSCRIPT_ZIP) as archive:
        listing = archive.namelist()
        bad = archive.testzip()
    print(f"{TRANSCRIPT_ZIP.name}: {listing} integrity {'ok' if bad is None else 'BROKEN'}")
    if listing != ["log.txt", "agent-trace.zip"]:
        problems.append(f"root entries should be log.txt and agent-trace.zip, got {listing}")
    for problem in problems:
        print(f"  problem: {problem}")
    if problems:
        return 1
    print("  log.txt and agent-trace.zip at the root, no keys in log.txt")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Package the submission.")
    parser.add_argument("--stage", action="store_true")
    parser.add_argument("--code", action="store_true")
    parser.add_argument("--transcript", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    status = 0
    if args.stage or args.all:
        stage_solution()
    if args.code or args.all:
        status |= build_code_zip()
    if args.transcript or args.all:
        status |= build_transcript_zip()
    return status


if __name__ == "__main__":
    raise SystemExit(main())
