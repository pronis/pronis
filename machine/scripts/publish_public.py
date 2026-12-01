"""Publish scrubbed copies of the private repos to their public remotes, history kept.

The private repos are never rewritten: each publish clones one fresh, rewrites every
commit with git-filter-repo (text, messages, authors, dropped paths), refuses if any
rule's pattern still matches anywhere in the rewritten history, then pushes without
force. filter-repo is deterministic, so a later publish of the same history yields
the same commits and the push fast-forwards; a rejected push means a rule changed.

The rules hold the very strings they remove, so they live in the owner's config,
never in a tracked file: ~/.config/hai/publish/ (base-rules.txt applied everywhere,
name-rules.txt where repos.toml says names=true, binary-rules.txt for paths compiled into binaries, rename-<repo>.txt for file names, mailmap, drop-<repo>.txt, repos.toml).

    EvolveJarvis/.venv/bin/python machine/scripts/publish_public.py [--push] [repo ...]
"""

from __future__ import annotations

import argparse
import fcntl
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


Rule = tuple[re.Pattern[bytes], bytes, bool]  # pattern, its replacement (a placeholder may match it), is regex


def patterns(rules: Path) -> list[Rule]:
    """Each `--replace-text` line: its left-hand side as a regex over bytes, and its replacement."""
    out = []
    for line in rules.read_bytes().splitlines():
        if not line.strip() or line.startswith(b"#"):
            continue
        lhs, _, rhs = line.partition(b"==>")
        rhs = rhs or b"***REMOVED***"
        if lhs.startswith(b"regex:"):
            out.append((re.compile(lhs[6:]), rhs, True))
        elif lhs.startswith(b"glob:"):
            continue
        else:
            out.append((re.compile(re.escape(lhs.removeprefix(b"literal:"))), rhs, False))
    return out


def found(rule: Rule, text: bytes) -> bool:
    # A placeholder chosen to keep a value's shape (enx000000000000) matches its own rule: not a leak.
    pat, rhs, _ = rule
    if b"\\" not in rhs:
        text = text.replace(rhs, b"")
    return bool(pat.search(text))


def leftovers(repo: Path, pats: list[Rule], revs: list[str]) -> list[str]:
    """Every rule pattern still found in a blob, a commit message or an author line.

    The identities the mailmap writes are taken out of the author lines first: crediting
    someone under a public handle is a decision, while the same handle in text is a leak.
    A binary blob is checked against the literal rules only: a short name regex finds
    `a friend` in any mp3 or font by chance."""
    hits = []
    log = subprocess.run(["git", "-C", repo, "log", *revs, "--format=%H%n%an <%ae>%n%cn <%ce>%n%B%x00", "--"],
                         capture_output=True, check=True).stdout
    for line in (CONF / "mailmap").read_bytes().splitlines():
        if b">" in line and not line.startswith(b"#"):
            log = log.replace(line[:line.index(b">") + 1], b"")
    for rule in pats:
        if found(rule, log):
            hits.append(f"commit metadata: {rule[0].pattern!r}")
    objs = subprocess.run(["git", "-C", repo, "rev-list", "--objects", *revs, "--"],
                          capture_output=True, check=True).stdout.split(b"\n")
    paths = b"\n".join(o.split(b" ", 1)[1] for o in objs if b" " in o)
    for rule in pats:
        if found(rule, paths):
            hits.append(f"a file path: {rule[0].pattern!r}")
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
        binary = b"\0" in body[:8000]
        for rule in pats:
            if not (binary and rule[2]) and found(rule, body):
                hits.append(f"blob {sha.decode()[:10]}: {rule[0].pattern!r}")
    return hits


# --replace-text leaves binary blobs alone, so a build path compiled into a .wasm survives it.
# binary-rules.txt holds `old==>new` literals of equal length (offsets inside the file stay put).
BINARY_CALLBACK = """
import pathlib
pairs = [l.split(b"==>", 1) for l in pathlib.Path(%r).read_bytes().splitlines() if b"==>" in l]
if b"\\0" in blob.data[:8000]:
    for old, new in pairs:
        assert len(old) == len(new), "binary-rules.txt: a replacement must keep the length"
        blob.data = blob.data.replace(old, new)
"""


def pin_rules(name: str) -> bytes:
    """hai-os's addon catalogue pins commits by their private ids, which a public clone cannot check out:
    each pin its catalogue ever held becomes the rewritten id, from the addon's own commit-map in WORK.
    So the addons are published before hai-os, and a pin of a repo kept private stays as it was."""
    if name != "hai-os":
        return b""
    new = {}
    for cmap in WORK.glob("*/.git/filter-repo/commit-map"):
        for line in cmap.read_bytes().splitlines()[1:]:
            old, _, rewritten = line.partition(b" ")
            new[old] = rewritten
    log = subprocess.run(["git", "-C", ROOT, "log", "--format=", "-p", "--", "machine/addons/catalogue.toml"],
                         capture_output=True, check=True).stdout
    pins = set(re.findall(rb"\b[0-9a-f]{40}\b", log))
    print(f"hai-os: {sum(p in new for p in pins)} of {len(pins)} catalogue pins mapped to public commits")
    return b"".join(p + b"==>" + new[p] + b"\n" for p in sorted(pins) if p in new and new[p] != p)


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
    rules.write_bytes(text + b"\n" + pin_rules(name))
    cmd = [*FILTER_REPO, "--force", "--replace-text", str(rules), "--replace-message", str(rules),
           "--mailmap", str(CONF / "mailmap")]
    if (CONF / "binary-rules.txt").exists():
        cmd += ["--blob-callback", BINARY_CALLBACK % str(CONF / "binary-rules.txt")]
    rename = CONF / f"rename-{name}.txt"  # `old==>new` paths: replace-text never touches a file's name
    if rename.exists():
        for line in rename.read_text().splitlines():
            if "==>" in line:
                cmd += ["--path-rename", line.replace("==>", ":", 1)]
    drop = CONF / f"drop-{name}.txt"
    if drop.exists():
        cmd += ["--invert-paths", "--paths-from-file", str(drop)]
    revs = [branch]
    if spec.get("keep"):  # an upstream's commits stay byte for byte: rewriting drops their signatures and every id after them
        subprocess.run(["git", "-C", dest, "fetch", "--quiet", str(src), f"{spec['keep']}:refs/keep/upstream"], check=True)
        revs.append("^refs/keep/upstream")
        cmd += ["--refs", *revs]
    subprocess.run(cmd, cwd=dest, check=True)
    hits = leftovers(dest, patterns(rules), revs)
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
    # Each run wipes and re-clones WORK/<name>: a second run at once replaces the first's rewritten copy under it.
    WORK.mkdir(parents=True, exist_ok=True)
    lock = (WORK / ".lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"another publish_public run holds {WORK / '.lock'}; wait for it to end", file=sys.stderr)
        return 1
    repos = tomllib.loads((CONF / "repos.toml").read_text())
    names = sorted(args.repos or repos, key=lambda n: n == "hai-os")  # hai-os last: pin_rules reads the others' maps
    ok = all([publish(n, repos[n], args.push) for n in names])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
