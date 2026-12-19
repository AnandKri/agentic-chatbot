#!/usr/bin/env python3
"""Fail when text holds a banned word, an em dash or an en dash.

The banned words are private: they never live in this repository and this
script never prints them. It reads them from either or both of:

1. the BANNED_TERMS environment variable (in CI, a GitHub Actions secret);
2. a local file outside the repository: the path in BANNED_TERMS_FILE, or else
   ~/.config/agentic-chatbot/banned-terms.txt. Lines starting with # are ignored.

In both, put one word or phrase per line; commas also separate entries.
Matching is plain, case-insensitive substring search. A finding names only the
place (file and line), never the word. A file whose name holds a banned word is
shown by its position in the list instead of its name.

Usage:
  check_banned_terms.py --staged             files staged for commit (pre-commit hook)
  check_banned_terms.py --all                every file git tracks (CI)
  check_banned_terms.py --message FILE       a commit message file (commit-msg hook)
  check_banned_terms.py --commits BASE HEAD  messages of the commits after BASE up to HEAD (CI)
  check_banned_terms.py --stdin LABEL        text on standard input, such as a pull
                                             request's title and description (CI)

Exit codes: 0 clean, 1 findings, 2 no banned words configured.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable

DEFAULT_FILE = Path.home() / ".config" / "agentic-chatbot" / "banned-terms.txt"
MIN_TERM_LENGTH = 3
DASHES = {"\u2014": "em dash", "\u2013": "en dash"}
SCISSORS = "# ------------------------ >8 ------------------------"
NULL_SHA = "0" * 40


def load_terms() -> list[str]:
    """Banned words from the environment variable and the local file, lowercased."""
    raw = os.environ.get("BANNED_TERMS", "")
    path = Path(os.environ.get("BANNED_TERMS_FILE") or DEFAULT_FILE).expanduser()
    if path.is_file():
        lines = path.read_text(encoding="utf-8").splitlines()
        raw += "\n" + "\n".join(line for line in lines if not line.lstrip().startswith("#"))
    terms = {entry.strip().lower() for entry in raw.replace(",", "\n").splitlines()}
    terms.discard("")
    short = {term for term in terms if len(term) < MIN_TERM_LENGTH}
    if short:
        print(
            f"Ignoring {len(short)} banned-word entries shorter than {MIN_TERM_LENGTH} characters.",
            file=sys.stderr,
        )
    return sorted(terms - short)


def has_term(text: str, terms: list[str]) -> bool:
    lower = text.lower()
    return any(term in lower for term in terms)


def scan_text(label: str, text: str, terms: list[str], findings: list[str]) -> None:
    """Add one finding per line with a banned word, and one per dash kind."""
    for number, line in enumerate(text.splitlines(), start=1):
        if has_term(line, terms):
            findings.append(f"{label}:{number}: banned word")
        for dash, name in DASHES.items():
            if dash in line:
                findings.append(f"{label}:{number}: {name}")


def decode(data: bytes) -> str | None:
    """The text of a file, or None when it looks binary."""
    if b"\0" in data[:8000]:
        return None
    return data.decode("utf-8", errors="replace")


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def git_paths(*args: str) -> list[str]:
    return [path for path in git(*args).decode("utf-8", errors="replace").split("\0") if path]


def scan_files(
    paths: list[str],
    read: Callable[[str], bytes],
    what: str,
    terms: list[str],
    findings: list[str],
) -> None:
    total = len(paths)
    for index, path in enumerate(paths, start=1):
        label = path
        if has_term(path, terms):
            label = f"{what} {index} of {total} (name hidden)"
            findings.append(f"{label}: banned word in the file name")
        for dash, name in DASHES.items():
            if dash in path:
                findings.append(f"{label}: {name} in the file name")
        text = decode(read(path))
        if text is not None:
            scan_text(label, text, terms, findings)


def read_staged(path: str) -> bytes:
    return git("cat-file", "blob", ":" + path)


def read_working_tree(path: str) -> bytes:
    if os.path.islink(path):
        return os.readlink(path).encode("utf-8")
    try:
        return Path(path).read_bytes()
    except FileNotFoundError:  # tracked but deleted and not yet staged
        return b""


def message_text(raw: str) -> str:
    """A commit message as git will store it: comment lines blanked, the diff of
    `git commit --verbose` cut off. Blanking keeps the line numbers right."""
    lines = []
    for line in raw.splitlines():
        if line.rstrip() == SCISSORS:
            break
        lines.append("" if line.startswith("#") else line)
    return "\n".join(lines)


def commit_messages(base: str, head: str) -> list[tuple[str, str]]:
    """(short id, message) for each commit after BASE up to HEAD. With no usable
    BASE (a new branch, a manual run, a rewritten history), every commit up to HEAD."""
    try:
        if not base or base == NULL_SHA:
            raise ValueError
        ids = git("rev-list", f"{base}..{head}").decode().split()
    except (ValueError, subprocess.CalledProcessError):
        ids = git("rev-list", head).decode().split()
    return [
        (commit[:7], git("log", "-1", "--format=%B", commit).decode("utf-8", errors="replace"))
        for commit in ids
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="files staged for commit")
    mode.add_argument("--all", action="store_true", help="every file git tracks")
    mode.add_argument("--message", metavar="FILE", help="a commit message file")
    mode.add_argument("--commits", nargs=2, metavar=("BASE", "HEAD"), help="commit messages in a range")
    mode.add_argument("--stdin", metavar="LABEL", help="text on standard input")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # a file name the console cannot show must not crash the check
            stream.reconfigure(errors="replace")

    terms = load_terms()
    if not terms:
        print(
            "Banned-word check: no banned words configured. Set BANNED_TERMS, or create "
            f"{DEFAULT_FILE} (or the file named in BANNED_TERMS_FILE).",
            file=sys.stderr,
        )
        return 2

    findings: list[str] = []
    if args.staged:
        paths = git_paths("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
        scan_files(paths, read_staged, "staged file", terms, findings)
        checked = f"{len(paths)} staged files"
    elif args.all:
        paths = git_paths("ls-files", "-z")
        scan_files(paths, read_working_tree, "tracked file", terms, findings)
        checked = f"{len(paths)} tracked files"
    elif args.message:
        raw = Path(args.message).read_text(encoding="utf-8", errors="replace")
        scan_text("commit message", message_text(raw), terms, findings)
        checked = "the commit message"
    elif args.commits:
        messages = commit_messages(*args.commits)
        for short_id, text in messages:
            scan_text(f"commit {short_id} message", text, terms, findings)
        checked = f"{len(messages)} commit messages"
    else:
        # Read bytes and decode them as UTF-8, like every other mode. Reading text
        # would use the system's encoding (cp1252 on many Windows PCs), which turns
        # a dash into other characters and hides it.
        text = sys.stdin.buffer.read().decode("utf-8", errors="replace")
        scan_text(args.stdin, text, terms, findings)
        checked = args.stdin

    for finding in findings:
        print(finding)
    if findings:
        print(
            f"Banned-word check failed: {len(findings)} finding(s) in {checked}. "
            "Remove the word or dash at each place listed.",
            file=sys.stderr,
        )
        return 1
    print(f"Banned-word check passed: {checked}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
