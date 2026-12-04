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
    git hook (pre-push-check.sh):  publish_public.py --check-push < pre-push lines
                                   publish_public.py --check-main < pre-push lines   (hai-os only)
"""

from __future__ import annotations

import argparse
import fcntl
import fnmatch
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


def scan(repo: Path, pats: list[Rule], revs: list[str], conf: Path = CONF) -> list[tuple[str, str, str, int]]:
    """Every rule pattern found in a commit message, an author line, a path or a blob of `revs`.

    Returns (kind, sha, path, rule number from 1); kind is commit, path or blob and sha names the
    commit or the blob. The identities the mailmap writes are taken out of the author lines first:
    crediting someone under a public handle is a decision, while the same handle in text is a leak.
    A binary blob is checked against the literal rules only: a short name regex finds
    `a friend` in any mp3 or font by chance."""
    hits = []
    log = subprocess.run(["git", "-C", repo, "log", *revs, "--format=%H%n%an <%ae>%n%cn <%ce>%n%B%x00", "--"],
                         capture_output=True, check=True).stdout
    mailmap = conf / "mailmap"
    for line in mailmap.read_bytes().splitlines() if mailmap.exists() else []:
        if b">" in line and not line.startswith(b"#"):
            log = log.replace(line[:line.index(b">") + 1], b"")
    entries = [e.strip(b"\n") for e in log.split(b"\0") if e.strip(b"\n")]
    for n, rule in enumerate(pats, 1):
        if found(rule, log):  # one search over the whole log; per-commit only for a rule that hits
            hits += [("commit", e.split(b"\n", 1)[0].decode(), "", n) for e in entries if found(rule, e)]
    objs = subprocess.run(["git", "-C", repo, "rev-list", "--objects", *revs, "--"],
                          capture_output=True, check=True).stdout.split(b"\n")
    names = {sha: path for sha, _, path in (o.partition(b" ") for o in objs) if path}
    joined = b"\n".join(names.values())
    for n, rule in enumerate(pats, 1):
        if found(rule, joined):
            hits += [("path", sha.decode()[:10], "", n) for sha, path in names.items() if found(rule, path)]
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
        for n, rule in enumerate(pats, 1):
            if not (binary and rule[2]) and found(rule, body):
                hits.append(("blob", sha.decode(), names.get(sha, b"").decode(errors="replace"), n))
    return hits


def leftovers(repo: Path, pats: list[Rule], revs: list[str]) -> list[str]:
    label = {"commit": "commit metadata", "path": "a file path", "blob": "blob"}
    return [f"{label[k]}{' ' + sha[:10] if k == 'blob' else ''}: {pats[n - 1][0].pattern!r}"
            for k, sha, _, n in scan(repo, pats, revs)]


def dropped(path: str, entries: list[str]) -> bool:
    """Is `path` one of the drop list's entries (literal file or directory, glob:, regex:) as filter-repo reads it."""
    for e in entries:
        if e.startswith("regex:"):
            if re.search(e[6:], path):
                return True
        elif e.startswith("glob:"):
            if fnmatch.fnmatchcase(path, e[5:]):
                return True
        elif path == e.rstrip("/") or path.startswith(e.rstrip("/") + "/"):
            return True
    return False


def outgoing(repo: Path, lines: list[str]) -> list[list[str]]:
    """The rev arguments for each pre-push line `<local ref> <local sha> <remote ref> <remote sha>`:
    `local ^remote`, or `local --not --remotes` for a new branch (or a remote sha we do not have)."""
    out = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4 or set(parts[1]) == {"0"}:  # blank line, or a deletion: nothing is sent
            continue
        local, remote = parts[1], parts[3]
        have = set(remote) != {"0"} and subprocess.run(
            ["git", "-C", repo, "cat-file", "-e", remote + "^{commit}"], capture_output=True).returncode == 0
        out.append([local, f"^{remote}"] if have else [local, "--not", "--remotes"])
    return out


def check_push(lines: list[str], repo: Path = Path("."), conf: Path = CONF) -> list[str]:
    """One line per refusal for the outgoing commits; none of them holds a matched value."""
    if not conf.is_dir():
        return []
    top = Path(subprocess.run(["git", "-C", repo, "rev-parse", "--show-toplevel"],
                              capture_output=True, check=True, text=True).stdout.strip())
    name = "hai-os" if top == ROOT else top.name
    spec = (tomllib.loads((conf / "repos.toml").read_text()) if (conf / "repos.toml").exists() else {}).get(name, {})
    pats = patterns(conf / "base-rules.txt")
    if spec.get("names", True) and (conf / "name-rules.txt").exists():
        pats += patterns(conf / "name-rules.txt")
    drop = conf / f"drop-{name}.txt"
    entries = [l.strip() for l in drop.read_text().splitlines() if l.strip() and not l.startswith("#")] if drop.exists() else []
    msgs = set()
    for revs in outgoing(repo, lines):
        hits = scan(repo, pats, revs, conf)
        path_rules = {sha: n for k, sha, _, n in hits if k == "path"}
        for kind, sha, path, n in hits:
            if kind == "commit":
                msgs.add(f"commit {sha[:10]}: message or author matches rule {n}")
            elif kind == "path":
                msgs.add(f"object {sha}: a file path matches rule {n}")
            else:
                shown = "(path hidden)" if sha[:10] in path_rules else path
                msgs.add(f"blob {sha[:10]} in {_commit_of(repo, revs, sha)}: {shown} matches rule {n}")
        for o in subprocess.run(["git", "-C", repo, "rev-list", "--objects", *revs, "--"],
                                capture_output=True, check=True, text=True).stdout.splitlines():
            sha, _, path = o.partition(" ")
            if path and dropped(path, entries):
                msgs.add(f"object {sha[:10]}: path {path} is on the drop list")
    return sorted(msgs)


FIX = re.compile(r"fix(\([^)]*\))?!?: ")


def check_main(lines: list[str], repo: Path = Path(".")) -> list[str]:
    """`<short sha> <subject>` for each commit a push adds to main that is not a bug fix (CONTRIBUTING.md:
    anything else comes by pull request and is squash-merged on GitHub, so it never arrives by push)."""
    onto_main = [line for line in lines if line.split()[2:3] == ["refs/heads/main"]]
    out = []
    for revs in outgoing(repo, onto_main):
        log = subprocess.run(["git", "-C", repo, "log", "--no-merges", "--format=%h %s", *revs, "--"],
                             capture_output=True, check=True, text=True).stdout
        out += [line for line in log.splitlines() if not FIX.match(line.partition(" ")[2])]
    return out


def _commit_of(repo: Path, revs: list[str], blob: str) -> str:
    out = subprocess.run(["git", "-C", repo, "log", *revs, "--format=%h", "-1", f"--find-object={blob}", "--"],
                         capture_output=True, text=True).stdout.strip()
    return f"commit {out}" if out else "an outgoing commit"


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
    ap.add_argument("--check-push", action="store_true", help="refuse the pre-push lines on stdin if a rule matches")
    ap.add_argument("--check-main", action="store_true", help="refuse the pre-push lines on stdin if main gets a non-fix commit")
    args = ap.parse_args()
    if args.check_main:
        held = check_main(sys.stdin.read().splitlines())
        if held:
            print("main takes only bug fixes, one commit titled `fix:` or `fix(<area>):`; anything else goes on a branch"
                  " and a pull request (CONTRIBUTING.md). Not a fix:", *held, sep="\n  ", file=sys.stderr)
        return 1 if held else 0
    if args.check_push:
        refusals = check_push(sys.stdin.read().splitlines())
        print("\n".join(refusals))
        return 1 if refusals else 0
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
