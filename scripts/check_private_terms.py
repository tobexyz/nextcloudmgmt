#!/usr/bin/env python3
"""Block instance-specific names from being committed to this public repo.

Blocked terms are NOT stored in the repository (that would publish them).
They are read from:
  * the BLOCKED_TERMS environment variable (newline or comma separated),
    set in CI from a GitHub Actions secret of the same name, and
  * local/blocked-terms.txt (git-ignored), one term per line, '#' comments.

Matching is case-insensitive. Hits are reported by file/line and term index
only, so the terms never show up in public CI logs.

Besides the private list, generic checks flag strings that look like real
Nextcloud app passwords, e-mail addresses that are not no-reply/example
addresses, and (with --commits) commit author/committer e-mails that are not
no-reply addresses.

Usage:
  scripts/check_private_terms.py                 # scan all tracked files
  scripts/check_private_terms.py --staged        # scan staged files (pre-commit)
  scripts/check_private_terms.py --commits A..B  # also scan commit messages
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCAL_TERMS = ROOT / "local" / "blocked-terms.txt"
SELF = Path(__file__).resolve().relative_to(ROOT).as_posix()

# Nextcloud app passwords: 5 groups of 5 alphanumerics. Placeholders made of
# x/X only (as in envrc.example) are allowed.
APP_PW = re.compile(r"\b(?![xX-]{29}\b)[A-Za-z0-9]{5}(?:-[A-Za-z0-9]{5}){4}\b")

# Any e-mail address that is not a no-reply or example/test address.
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
SAFE_EMAIL = re.compile(
    r"(^|[.+@-])no-?reply[.@]|@(?:[a-z0-9-]+\.)*example\.(?:com|org|net)$|"
    r"@localhost$|\.(?:test|example|invalid|local)$", re.I)


def is_private_email(addr: str) -> bool:
    return bool(addr) and not SAFE_EMAIL.search(addr)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True,
                          capture_output=True, text=True).stdout


def load_terms() -> list[str]:
    raw = os.environ.get("BLOCKED_TERMS", "").replace(",", "\n").splitlines()
    if LOCAL_TERMS.is_file():
        raw += LOCAL_TERMS.read_text(encoding="utf-8").splitlines()
    terms = []
    for line in raw:
        t = line.split("#", 1)[0].strip()
        if t and t.lower() not in (x.lower() for x in terms):
            terms.append(t)
    return terms


def scan_text(label: str, text: str, terms: list[str]) -> int:
    hits = 0
    lowered = [t.lower() for t in terms]
    for n, line in enumerate(text.splitlines(), 1):
        low = line.lower()
        for i, t in enumerate(lowered, 1):
            if t in low:
                print(f"::error::{label}:{n}: matches blocked term #{i}")
                hits += 1
        if APP_PW.search(line):
            print(f"::error::{label}:{n}: looks like a Nextcloud app password")
            hits += 1
        if any(is_private_email(m) for m in EMAIL.findall(line)):
            print(f"::error::{label}:{n}: contains a non-noreply e-mail address")
            hits += 1
    return hits


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--staged", action="store_true",
                    help="scan the staged versions of changed files")
    ap.add_argument("--commits", metavar="RANGE",
                    help="also scan commit messages in this git range")
    args = ap.parse_args()

    terms = load_terms()
    if not terms:
        print("::warning::No blocked terms configured (set the BLOCKED_TERMS "
              "secret or create local/blocked-terms.txt); running generic "
              "checks only.")

    hits = 0
    if args.staged:
        files = git("diff", "--cached", "--name-only", "--diff-filter=ACMR").split("\n")
    else:
        files = git("ls-files").split("\n")
    for f in filter(None, files):
        if f == SELF:
            continue
        try:
            if args.staged:
                text = git("show", f":{f}")
            else:
                text = (ROOT / f).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, subprocess.CalledProcessError):
            continue
        hits += scan_text(f, text, terms)
        # File names can leak too.
        hits += scan_text(f"{f} (path)", f, terms)

    if args.commits:
        for sha in filter(None, git("rev-list", args.commits).split("\n")):
            hits += scan_text(f"commit {sha[:7]} message",
                              git("log", "-1", "--format=%B", sha), terms)
            for role, fmt in (("author", "%ae"), ("committer", "%ce")):
                if is_private_email(git("log", "-1", f"--format={fmt}", sha).strip()):
                    print(f"::error::commit {sha[:7]}: {role} e-mail is not a "
                          "no-reply address (use your GitHub noreply address)")
                    hits += 1

    if hits:
        print(f"Found {hits} problem(s). Replace instance-specific names with "
              "neutral placeholders (GroupA, example.com, ...) or move the file "
              "to local/.")
        return 1
    print(f"OK: no blocked terms ({len(terms)} configured), app passwords or private e-mails found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
