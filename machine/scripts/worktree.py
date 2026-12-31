"""Make a pronis worktree the gate can run in, and take it away again without touching the live checkouts.

A pronis worktree has none of the sidecars (each is its own git repo, ignored by the root) and none of the
owner's composed files, so its gate fails on missing paths. `add` makes the worktree on a new branch and links
each sidecar repo, and each old-name alias of one, to the live checkout, plus the owner files the alignment
tests read. It also gets an empty shared folder of its own, as setup gives a fresh checkout. A sidecar named with `--real` gets a worktree of its own instead, detached at its `origin/main`
(its HEAD when it has none), for a change that spans pronis and that sidecar.

A linked sidecar IS the live checkout: a git command run "inside" `<worktree>/surface` moves the live surface
repo the running services serve from. Change a sidecar only in a `--real` one, or in its own worktree. For the
same reason a plain `rm -r` or `git worktree remove --force` is never the way out: `remove` first refuses
uncommitted work anywhere in the worktree and commits a `--real` sidecar holds on no branch, then unlinks only
the links `add` recorded, removes `--real` sidecar worktrees through their own repo, and removes the worktree.
The branch is kept. A worktree whose folder is already gone is unregistered from the root's and the sidecars'
lists, and only it: another topic's missing worktree stays registered.

    engine/.venv/bin/python machine/scripts/worktree.py add <topic> [--base origin/main] [--real surface ...]
    engine/.venv/bin/python machine/scripts/worktree.py remove <topic>

Worktrees go under ~/.cache/worktrees/ (`PRONIS_WORKTREES` moves them). The live root is the main checkout
of the repo this script sits in (`PRONIS_ROOT` overrides it, for the tests). A relative `PRONIS_WORKTREES` is
read from the current folder, so `add` and `remove` must run from the same one.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

#: Ignored, composed per box (install.sh, or CI's compose.sh); the alignment tests read them.
OWNER_FILES = ("machine/alignment/proposals/SOUL.md", "machine/alignment/proposals/USER.md",
               "machine/alignment/proposals/SEEDING.md")
MANIFEST = "pronis-links"
TOPIC = re.compile(r"[A-Za-z0-9][\w.-]*")
FETCH_SECONDS = 60


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def live_root() -> Path:
    if env := os.environ.get("PRONIS_ROOT"):
        return Path(env)
    # shortcut: assumes the common git dir is `<root>/.git`, as every pronis clone has it.
    return Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=Path(__file__).parent)).parent


def worktree_path(topic: str) -> Path:
    if not TOPIC.fullmatch(topic):
        sys.exit(f"topic {topic!r}: letters, digits, '.', '_' and '-' only, so it is one folder and one branch name")
    return Path(os.environ.get("PRONIS_WORKTREES") or "~/.cache/worktrees").expanduser().absolute() / topic


def sidecars(root: Path) -> list[str]:
    """Top-level names the root ignores that are a git repo, or a link to one (an old-name alias)."""
    ignored = git("ls-files", "--others", "--ignored", "--exclude-standard", "--directory", cwd=root).splitlines()
    names = sorted({p.rstrip("/") for p in ignored if "/" not in p.rstrip("/")})
    return [n for n in names if (root / n).resolve().joinpath(".git").exists()]


def alias_of(root: Path, name: str, names: list[str]) -> str | None:
    """The sidecar an old-name alias stands for (`old-name -> surface`), or None when `name` is a sidecar itself.

    Judged by where the link lands, so an absolute alias counts too: a link to a real sidecar directory."""
    if not (root / name).is_symlink():
        return None
    target = (root / name).resolve()
    return next((n for n in names if n != name and not (root / n).is_symlink() and (root / n).resolve() == target),
                None)


def fetch(repo: Path) -> None:
    """Fetch origin with a deadline and no credential prompt; a failure is said, and the last fetch serves."""
    try:
        subprocess.run(["git", "fetch", "-q", "origin"], cwd=repo, check=True, capture_output=True, timeout=FETCH_SECONDS,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"})
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        print(f"fetch failed in {repo}: its origin is as of the last fetch", file=sys.stderr)


def add(topic: str, base: str, real: list[str]) -> Path:
    root, wt = live_root(), worktree_path(topic)
    if base.startswith("-"):
        sys.exit(f"--base {base!r} is not a commit")
    names = sidecars(root)
    if unknown := sorted(set(real) - set(names)):
        sys.exit(f"--real names no sidecar of {root}: {', '.join(unknown)}")
    if aliases := [f"{n} (-> {alias_of(root, n, names)})" for n in real if alias_of(root, n, names)]:
        sys.exit(f"--real names an old-name alias: {', '.join(aliases)}; name the sidecar it points at")
    if base.startswith("origin/"):
        fetch(root)
    git("worktree", "add", "-q", "--no-track", str(wt), "-b", topic, base, cwd=root)
    manifest, made = Path(git("rev-parse", "--absolute-git-dir", cwd=wt), MANIFEST), []
    try:
        for name in names:
            if name in real:
                side = root / name
                fetch(side)
                at = "origin/main" if subprocess.run(["git", "rev-parse", "-q", "--verify", "origin/main"], cwd=side,
                                                     capture_output=True, check=False).returncode == 0 else "HEAD"
                git("worktree", "add", "-q", "--detach", str(wt / name), at, cwd=side)
                made.append(f"real {name}")
                print(f"{name}: own worktree at {at} ({git('rev-parse', '--short', 'HEAD', cwd=wt / name)})")
                continue
            # An alias becomes a relative link to the sidecar's name, so it lands on the worktree's own copy.
            os.symlink(alias_of(root, name, names) or root / name, wt / name)
            made.append(f"link {name}")
        for rel in OWNER_FILES:
            if (root / rel).exists() and not (wt / rel).exists():
                os.symlink(root / rel, wt / rel)
                made.append(f"link {rel}")
        # As install.sh leaves a fresh checkout. The gate's install tests would make them midway, and each test
        # recorded before that (background/affected.py) would count as changed ever after.
        (wt / ".pronis-shared").mkdir()
        os.symlink(".pronis-shared", wt / ".hai-shared")
        made.append("link .hai-shared")
    finally:  # recorded even when a step failed, so `remove` can still undo what was made
        manifest.write_text("".join(f"{m}\n" for m in made))
    print(f"{wt}: branch {topic} from {base}; {len(names) - len(real)} sidecars linked to {root}")
    print("A linked sidecar is the live checkout: never run git in it. Done: worktree.py remove " + topic)
    return wt


def registered(repo: Path, field: str = "HEAD") -> dict[Path, str]:
    """Each worktree a repo has registered that carries `field` in `git worktree list --porcelain`, with its
    value (`HEAD`: the commit; `locked`: the reason, maybe empty), folder present or not."""
    out, path = {}, None
    for line in git("worktree", "list", "--porcelain", cwd=repo).splitlines():
        if line.startswith("worktree "):
            path = Path(line.split(" ", 1)[1]).resolve()
        elif path and line.split(" ", 1)[0] == field:
            out[path] = line.partition(" ")[2]
    return out


def remove(topic: str) -> None:
    root, wt = live_root(), worktree_path(topic).resolve()
    if wt not in registered(root):
        sys.exit(f"no worktree {wt} is registered in {root}")
    # The --real sidecar worktrees under it, read from each sidecar's own list, so a folder deleted by hand
    # (or the whole worktree gone) is still found and its commits still checked.
    reals = {(repo, path): head for repo in {(root / n).resolve() for n in sidecars(root)}
             for path, head in registered(repo).items() if path.is_relative_to(wt)}
    # Every refusal comes before the first change, so a refused remove leaves everything as it was.
    for (repo, path), head in reals.items():
        if head.strip("0") and (lost := git("rev-list", head, "--not", "--branches", "--remotes", cwd=repo)):
            sys.exit(f"{path} holds {len(lost.splitlines())} commit(s) on no branch; keep them first: "
                     f"git -C {repo} branch <name> {head}")
    if held := [str(p) for repo in {root} | {repo for repo, _ in reals} for p in registered(repo, "locked")
                if p == wt or (repo, p) in reals]:
        sys.exit(f"locked: {', '.join(held)}; `git worktree unlock` each first")
    if not wt.exists():
        # `remove` of a missing folder unregisters that one worktree; `prune` would drop every missing one.
        for repo, path in reals:
            git("worktree", "remove", str(path), cwd=repo)
        git("worktree", "remove", str(wt), cwd=root)
        return print(f"{wt} was already gone: it is unregistered; branch {topic} kept")
    manifest = Path(git("rev-parse", "--absolute-git-dir", cwd=wt), MANIFEST)
    if not manifest.exists():
        sys.exit(f"{wt} was not made by worktree.py add: it has no {MANIFEST} record, so which links are its own "
                 "is unknown. Unlink its untracked symlinks by hand, then `git worktree remove` it.")
    for here in [wt, *(path for _, path in reals if path.exists())]:
        if dirty := git("status", "--porcelain", cwd=here):
            sys.exit(f"{here} has uncommitted work; commit or drop it first:\n{dirty}")
    for kind, rel in (line.split(" ", 1) for line in manifest.read_text().splitlines()):
        if kind == "link" and (wt / rel).is_symlink():
            (wt / rel).unlink()
    for repo, path in reals:
        git("worktree", "remove", str(path), cwd=repo)
    git("worktree", "remove", str(wt), cwd=root)
    print(f"{wt} removed; branch {topic} kept (git branch -d {topic} once it is merged).")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="make ~/.cache/worktrees/<topic> on a new branch, sidecars linked")
    a.add_argument("topic")
    a.add_argument("--base", default="origin/main")
    a.add_argument("--real", action="append", default=[], metavar="SIDECAR",
                   help="give this sidecar its own worktree instead of a link to the live checkout")
    r = sub.add_parser("remove", help="unlink what add linked and remove the worktree, keeping its branch")
    r.add_argument("topic")
    args = ap.parse_args(argv)
    try:
        add(args.topic, args.base, args.real) if args.cmd == "add" else remove(args.topic)
    except (subprocess.CalledProcessError, OSError) as e:
        why = f"git {' '.join(e.cmd[1:])} failed: {e.stderr.strip()}" if isinstance(e, subprocess.CalledProcessError) else str(e)
        hint = f"\nwhat add made so far is recorded: worktree.py remove {args.topic}" if args.cmd == "add" else ""
        sys.exit(why + hint)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
