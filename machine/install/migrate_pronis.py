"""Move the box's four folders from the hai name to the pronis name, leaving a link at each old name.

`~/.config/hai`, `~/.local/state/hai`, `~/.local/share/hai` and `~/.cache/hai` become `.../pronis`, and the old
path is a relative symlink (it names its sibling, so it survives a renamed home or a bind mount, which an
absolute target does not). Everything that still spells the old path (units, venv shebangs, `.mcp.json`, the root
link inside `share/hai`, Claude Code hooks) reaches the same files. Processes outside units (shells, editor
sessions) keep their open files because a same-filesystem rename keeps descriptors, and the old path stays a link.
Only the units that hold state in those folders are stopped first, the gateway before the rest, because it owns
the anneal SQLite store; `hai-git-sync.timer` keeps running. `git_sync --restart-only` never starts a stopped unit,
so this starts the ones it stopped, and a journal outside the moved folders names them in case the run is killed.
Idempotent: a folder already moved is skipped, a pair of real folders is reported and never merged, and the marker
`~/.local/state/pronis/migrated-1` is written last. Only install.sh runs it, in the run the person starts after the
setup card named the folders (`pending`); the daily sync never does, so no folder changes name unseen. What both do
before any write is `bridge`.

Usage: migrate_pronis.py [--dry-run | --bridge]
"""

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

#: (parent under HOME, folder name stem): each box folder `<parent>/hai` that becomes `<parent>/pronis`.
FOLDERS = (".config", ".local/state", ".local/share", ".cache")

#: The units that hold state in those folders, in stop order (the gateway owns `anneal/memory.db`);
#: started again in the reverse order, so the context proxy is up before the gateway.
UNITS = ("hai-gateway.service", "hai-surface.service", "hai-cockpit.service", "hai-senses.service",
         "hai-senses-machine.service", "hai-aw-sync.service", "hai-context.service")

Systemctl = Callable[..., int]


def _systemctl(*args: str) -> int:
    return subprocess.run(["systemctl", "--user", *args], check=False).returncode


def _marker(home: Path) -> Path:
    return home / ".local" / "state" / "pronis" / "migrated-1"


def _journal(home: Path) -> Path:
    # Beside the folders, never inside one: it must survive a run killed between two moves.
    return home / ".local" / "state" / ".pronis-migration-stopped"


def _pairs(home: Path) -> list[tuple[Path, Path]]:
    return [(home / parent / "hai", home / parent / "pronis") for parent in FOLDERS]


def _is_link_to(old: Path, new: Path) -> bool:
    return old.is_symlink() and os.readlink(old) in (new.name, str(new))


def _real(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _todo(home: Path) -> tuple[list[tuple[Path, Path]], list[str]]:
    """The folders to move or link, and a line for each pair this must not touch."""
    todo, left = [], []
    for old, new in _pairs(home):
        if _is_link_to(old, new):
            continue
        if old.is_symlink() or (old.exists() and not old.is_dir()):
            left.append(f"{old}: left as it is, it is not a folder or a link to {new.name}")
        elif _real(old) and os.path.lexists(new) and not _is_link_to(new, old):
            left.append(f"{old}: left as it is, a {new.name} folder is already beside it; merge them by hand")
        else:
            todo.append((old, new))
    return todo, left


def pending(home: Path) -> list[str]:
    """The folders still under the hai name that this would move, for the setup card; read without the links."""
    if _marker(home).exists():
        return []
    return [f"~/{old.relative_to(home)}" for old, new in _todo(home)[0] if _real(old)]


def bridge(home: Path) -> list[str]:
    """Name each unmoved folder `pronis` too, by a link to it; `run` swaps the two names later.

    Code from after the rename knows only `pronis`. Before setup has moved the folders, its first write would make
    an empty one beside the real `hai` folder, a pair `run` refuses to merge: git_sync and install.sh call this first."""
    lines = []
    for old, new in _pairs(home):
        if _real(old) and not os.path.lexists(new):
            os.symlink(old.name, new)
            lines.append(f"{new}: links to {old.name} until setup renames that folder")
    return lines


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _stopped(home: Path) -> list[str]:
    try:
        return json.loads(_journal(home).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def run(home: Path, dry_run: bool = False, systemctl: Systemctl = _systemctl,
        after: Callable[[str], None] = lambda step: None) -> list[str]:
    """Move what still has the hai name; one line per change, none on a box that is already moved.

    `after(step)` is called once each step is done (`stop`, `move <old>`, `start`): the tests kill a run there."""
    if _marker(home).exists():
        return []
    todo, left = _todo(home)
    lines: list[str] = []
    held = _stopped(home)
    if dry_run:
        stops = [u for u in UNITS if systemctl("is-active", "--quiet", u) == 0]
        return [*(f"would stop {u}" for u in stops if todo),
                *(f"{old}: would move to {new.name}, the old name links to it" if old.exists()
                  else f"{old}: would be created as {new.name}, the old name links to it" for old, new in todo),
                *(f"would start {u}" for u in reversed([*held, *(u for u in stops if todo)])), *left]
    if todo:
        held = [*held, *(u for u in UNITS if u not in held and systemctl("is-active", "--quiet", u) == 0)]
        _write(_journal(home), json.dumps(held))
        for unit in held:
            systemctl("stop", unit)
        after("stop")
        stuck = [u for u in held if systemctl("is-active", "--quiet", u) == 0]
        if stuck:
            return [*_start(home, held, systemctl),
                    f"nothing moved: {', '.join(stuck)} is still running; stop it and run setup again", *left]
    for old, new in todo:
        if old.exists():
            if new.is_symlink():  # `bridge` left it
                new.unlink()
            os.rename(old, new)
            lines.append(f"{old}: moved to {new.name}, the old name links to it")
        else:
            new.mkdir(parents=True, exist_ok=True)
            lines.append(f"{old}: created as {new.name}, the old name links to it")
        os.symlink(new.name, old)
        after(f"move {old}")
    lines += _start(home, held, systemctl)
    after("start")
    if not _journal(home).exists() and not left:
        _write(_marker(home), "1\n")
    return [*lines, *left]


def _start(home: Path, held: list[str], systemctl: Systemctl) -> list[str]:
    """Start what was stopped, dependencies first; the journal stays while one will not start.

    A pull can remove a unit's old-name file before this runs. Such a unit waits in the journal until boot/install.sh
    has linked its new name; install.sh runs this script again after that, and it starts under that name."""
    units = home / ".config" / "systemd" / "user"
    failed, waiting = [], []
    for old in reversed(held):
        new = "pronis" + old.removeprefix("hai")
        if (units / old).is_symlink() and not (units / old).exists() and not (units / new).exists():
            waiting.append(old)
        elif systemctl("start", new if (units / new).exists() else old) != 0:
            failed.append(old)
    if not failed and not waiting:
        _journal(home).unlink(missing_ok=True)
    return [*(f"{u}: starts under its new name once setup has linked it" for u in waiting),
            *(f"{u}: failed to start, run setup again" for u in failed)]


def main(argv: list[str]) -> int:
    if argv not in ([], ["--dry-run"], ["--bridge"]):
        print("usage: migrate_pronis.py [--dry-run | --bridge]", file=sys.stderr)
        return 2
    if argv == ["--bridge"]:
        for line in bridge(Path.home()):
            print(line, flush=True)
        return 0
    lines = run(Path.home(), dry_run="--dry-run" in argv)
    for line in lines:
        print(line, flush=True)
    return 1 if any(line.endswith("failed to start, run setup again") for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
