"""Publish scrubbed copies of the private repos to their public remotes, history kept.

The private repos are never rewritten: each publish clones one fresh, rewrites every
commit with git-filter-repo (text, messages, authors, dropped paths), refuses if any
rule's pattern still matches anywhere in the rewritten history, then pushes without
force. filter-repo is deterministic, so a later publish of the same history yields
the same commits and the push fast-forwards; a rejected push means a rule changed.

The rules hold the very strings they remove, so they live in the owner's config,
never in a tracked file: ~/.config/hai/publish/ (base-rules.txt applied everywhere,
name-rules.txt where repos.toml says names=true, mailmap, drop-<repo>.txt, repos.toml).

    EvolveJarvis/.venv/bin/python machine/scripts/publish_public.py [--push] [repo ...]
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONF = Path.home() / ".config/hai/publish"
WORK = Path.home() / ".cache/hai/publish"
FILTER_REPO = ["uvx", "git-filter-repo"]


def patterns(rules: Path) -> list[re.Pattern[bytes]]:
    """The left-hand side of each `--replace-text` line, as a regex over bytes."""
    out = []
    for line in rules.read_bytes().splitlines():
        if not line.strip() or line.startswith(b"#"):
            continue
        lhs = line.split(b"==>", 1)[0]
        if lhs.startswith(b"regex:"):
            out.append(re.compile(lhs[6:]))
        elif lhs.startswith(b"glob:"):
            continue
        else:
            out.append(re.compile(re.escape(lhs.removeprefix(b"literal:"))))
    return out


def leftovers(repo: Path, pats: list[re.Pattern[bytes]], branch: str) -> list[str]:
    """Every rule pattern still found in a blob, a commit message or an author line."""
    hits = []
    log = subprocess.run(["git", "-C", repo, "log", branch, "--format=%H%n%an <%ae>%n%cn <%ce>%n%B%x00"],
                         capture_output=True, check=True).stdout
    for p in pats:
        if p.search(log):
            hits.append(f"commit metadata: {p.pattern!r}")
    objs = subprocess.run(["git", "-C", repo, "rev-list", "--objects", branch],
                          capture_output=True, check=True).stdout.split(b"\n")
    shas = b"\n".join(o.split(b" ", 1)[0] for o in objs if o) + b"\n"
    batch = subprocess.run(["git", "-C", repo, "cat-file", "--batch"], input=shas,
                           capture_output=True, check=True).stdout
    i = 0
    while i < len(batch):
        nl = batch.index(b"\n", i)
        sha, kind, size = batch[i:nl].split(b" ")
        body = batch[nl + 1: nl + 1 + int(size)]
        i = nl + 1 + int(size) + 1
        if kind != b"blob":
            continue
        for p in pats:
            if p.search(body):
                hits.append(f"blob {sha.decode()[:10]}: {p.pattern!r}")
    return hits


def publish(name: str, spec: dict, push: bool) -> bool:
    src = ROOT if name == "hai-os" else ROOT / name
    dest = WORK / name
    shutil.rmtree(dest, ignore_errors=True)
    branch = spec.get("branch", "main")
    subprocess.run(["git", "clone", "--quiet", "--no-local", "--single-branch", "--branch", branch,
                    str(src), str(dest)], check=True)
    rules = WORK / f"{name}.rules"
    text = (CONF / "base-rules.txt").read_bytes()
    if spec.get("names", True):
        text += b"\n" + (CONF / "name-rules.txt").read_bytes()
    rules.write_bytes(text)
    cmd = [*FILTER_REPO, "--force", "--replace-text", str(rules), "--replace-message", str(rules),
           "--mailmap", str(CONF / "mailmap")]
    drop = CONF / f"drop-{name}.txt"
    if drop.exists():
        cmd += ["--invert-paths", "--paths-from-file", str(drop)]
    subprocess.run(cmd, cwd=dest, check=True)
    hits = leftovers(dest, patterns(rules), branch)
    print(f"{name}: {len(hits)} leftover matches")
    for h in hits[:20]:
        print("  ", h)
    if hits:
        return False
    if push:
        subprocess.run(["git", "-C", dest, "push", spec["remote"], f"{branch}:{spec.get('public_branch', 'main')}"],
                       check=True)
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("repos", nargs="*")
    ap.add_argument("--push", action="store_true")
    args = ap.parse_args()
    repos = tomllib.loads((CONF / "repos.toml").read_text())
    ok = all([publish(n, repos[n], args.push) for n in (args.repos or repos)])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
