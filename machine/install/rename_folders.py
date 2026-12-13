"""Give a composition root and each checkout in it its GitHub name, leaving a link at the old name (D.180).

`hai-os` becomes `pronis`, `hai-surface` becomes `surface`, `EvolveJarvis` becomes `engine` (`companions.public_name`).
The old name stays as a relative symlink until chunk 8.7 (docs/plans/2026-11-30-fosdem-and-going-public.md), so a
venv's shebangs and `.pth` files, a unit linked by its absolute path, the `~/.claude` links and an open shell keep
reaching the same files. Claude Code keys a project's memory (`~/.claude/projects`) and its local MCP servers
(`~/.claude.json`) by the real path, so the new path gets the old one's. Idempotent. Only install.sh runs it,
in the run that moves a box to GitHub or a later one, after the setup card has named the folders (`pending`); the
daily sync never does, so no folder changes name unseen.

Usage: rename_folders.py ROOT [--dry-run]
"""

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import companions  # noqa: E402 — the one map from a local name to the GitHub name


def _checkout(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink() and (path / ".git").exists()


#: Syncthing's scope for the root, the files it carries under both the old and the new folder name.
STIGNORE = Path(__file__).resolve().parents[1] / "sync" / "pronis.stignore"


def _take_back(old: Path, new: Path) -> None:
    """A `new` folder holding only files Syncthing carries is what it made from a box that renamed first,
    while taking them out of `old`: they go back, and the checkout is renamed over them. Any other
    folder is someone's and is left alone."""
    prefix = f"!/{new.name}/"
    carried = {line[len(prefix):] for line in STIGNORE.read_text(encoding="utf-8").splitlines() if line.startswith(prefix)}
    found = list(new.iterdir())
    if not found or any(p.is_symlink() or not p.is_file() or p.name not in carried for p in found):
        return
    for path in found:
        os.replace(path, old / path.name)
    new.rmdir()


def _rename(old: Path, new: Path, dry_run: bool) -> str:
    if not dry_run and new.is_dir() and not new.is_symlink() and not (new / ".git").exists():
        _take_back(old, new)
    if new.exists() or new.is_symlink():
        return f"{old.name}: left as it is, a {new.name} folder is already beside it"
    if dry_run:
        return f"{old.name}: would rename to {new.name}"
    # shortcut: the old path is missing between these two calls; renameat2(RENAME_EXCHANGE) would close that gap.
    os.rename(old, new)
    os.symlink(new.name, old)
    return f"{old.name}: renamed to {new.name}, the old name links to it"


def _moves(root: Path) -> list[tuple[Path, Path]]:
    """Each (old, new) real path the renames made, read back from the links they left, so a later run finds them."""
    old_roots = [p for p in root.parent.iterdir() if p.is_symlink() and p.resolve() == root]
    kids = [(link.name, link.resolve().name) for link in root.iterdir()
            if link.is_symlink() and link.resolve().parent == root and _checkout(link.resolve())]
    return [(old, root) for old in old_roots] + [
        (base / old, root / new) for base in (root, *old_roots) for old, new in kids]


def _key(path: Path) -> str:
    """Claude Code's directory name for a project: its real path, every other character a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def _claude(moves: list[tuple[Path, Path]]) -> list[str]:
    lines = []
    projects = Path.home() / ".claude" / "projects"
    for old, new in moves:
        source, target = projects / _key(old), projects / _key(new)
        if source.is_dir() and not source.is_symlink() and not (target.exists() or target.is_symlink()):
            target.symlink_to(source.name)
            lines.append(f"Claude Code memory of {old.name}: also found under {new}")
    config = Path.home() / ".claude.json"
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return lines
    except json.JSONDecodeError:  # caught mid-write by a running session; the next pass retries
        return [*lines, f"{config}: unreadable just now, its project entries are copied next pass"]
    entries = data.get("projects", {})
    added = [new for old, new in moves if str(old) in entries and str(new) not in entries]
    if not added:
        return lines
    for old, new in moves:
        if str(old) in entries and str(new) not in entries:
            entries[str(new)] = entries[str(old)]
    tmp = config.with_name(config.name + ".rename-tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.chmod(tmp, config.stat().st_mode & 0o777)
    tmp.replace(config)
    return [*lines, *(f"Claude Code settings of {new}: copied from the old path" for new in added)]


def _pairs(root: Path) -> list[tuple[Path, Path]]:
    """Each (old, new) still to rename under a resolved root: the checkouts, then the root itself."""
    pairs = [(kid, root / companions.public_name(kid.name)) for kid in sorted(root.iterdir())
             if _checkout(kid) and companions.public_name(kid.name) != kid.name]
    new_root = root.parent / companions.public_name(root.name)
    if root.name in companions.PUBLIC_NAMES and new_root != root:
        pairs.append((root, new_root))
    return pairs


def pending(root: Path) -> list[str]:
    """The folders still under their old name, which the setup card names before install.sh renames them."""
    return sorted(old.name for old, _ in _pairs(root.resolve()))


def run(root: Path, dry_run: bool = False) -> list[str]:
    """Rename what still has its old name; one line per change, none when everything is already renamed."""
    root = root.resolve()
    lines = []
    for old, new in _pairs(root):
        lines.append(_rename(old, new, dry_run))
        if old == root and not dry_run and new.is_dir() and not new.is_symlink():
            root = new
    if not dry_run:
        lines += _claude(_moves(root))
    return lines


def main(argv: list[str]) -> int:
    args = [a for a in argv if a != "--dry-run"]
    if len(args) != 1:
        print("usage: rename_folders.py ROOT [--dry-run]", file=sys.stderr)
        return 2
    for line in run(Path(args[0]), dry_run="--dry-run" in argv):
        print(line, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
