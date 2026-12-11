"""Give the names a box's own files hold their plain spelling: the box step of the runtime renames (F4).

One table, `ROWS`: each row reads a text and returns it rewritten, so a later chunk adds a row and no module.
The first row is `~/.openjarvis/config.toml`'s `[plugins] modules` list: the engine plugin modules
`hai_senses.plugin`, `hai_context.memory.plugin` and `hai_research.plugin` become `senses.plugin`,
`context.memory.plugin` and `research.plugin` (the packages answer both names since R2; `hai_*` goes at R7).

The second row is `[memory] default_backend = "hai"`, which becomes `"composite"` once the context checkout
registers that key (F4b; the door registers both, so a box that has not run it keeps working).

The third change is not a text row: the omp profile folder `~/.omp/profiles/hai` becomes `door` (F4c), moved by
`profile_run` with a relative link left at `hai` so a launcher or a friend's box still naming `hai` finds it. It
runs before install.sh links the profile's files, or those links would create `door` first; when both are real
folders it changes nothing and says so. The provider id `hai` inside `models.yml` keeps its name.

The fourth is the Docker containers `hai-searxng` and `hai-ntfy` (F4d), which install.sh replaces by `searxng` and
`ntfy` on the same mounts; `containers_pending` only names them on the card, from files, never from Docker.

The fifth is the cockpit's tmux server (F5, D.196): socket `hai` becomes `cockpit`, a tab `hai-claude-1` becomes
`claude-1`. `terminals_run` waits until every terminal and the surface are idle, saves the list of open tabs,
stops the surface, ends the old server, puts the record of tabs back as saved and starts the surface again; the next
page that connects restores every tab on the new socket under its plain name (surface's `restore_sessions`).
install.sh starts it after its own end, in a unit of its own, since its tab is one of the terminals that close.

A row is a text edit, never a TOML round trip: the file carries the owner's own edits and comments, and every
byte outside the renamed entries stays. The write is atomic, the result must still parse, a second run changes
nothing, and a name that ends up listed twice keeps its first entry. A missing file is reported, never created.
Only install.sh runs it, in the run the person started after the setup card named the change (`pending`); the
daily sync never does. Stdlib only: it runs on the system python3 before the engine exists.

Usage: rename_runtime.py [--dry-run] [--config PATH | --profiles | --terminals]
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rename_box  # noqa: E402

#: Old package name -> plain one, for the entries of the engine's plugin list.
PLUGIN_PACKAGES = {"hai_senses": "senses", "hai_context": "context", "hai_research": "research"}

_ENTRY = re.compile(r"^(hai_senses|hai_context|hai_research)\.(.+)$")
_SECTION = re.compile(r"^\[plugins\][ \t]*(#.*)?$", re.MULTILINE)
_KEY = re.compile(r"^modules[ \t]*=[ \t]*\[", re.MULTILINE)

#: The repos root: each plugin package's checkout sits in it under its plain or `hai-` folder name.
ROOT = Path(__file__).resolve().parents[2]

Rewrite = Callable[[str], tuple[str, list[str]]]


def config_path() -> Path:
    """Where OpenJarvis reads its config: `$OPENJARVIS_HOME`, then `$XDG_DATA_HOME/openjarvis`, then
    `~/.openjarvis`; a candidate that exists wins over one that merely comes first (the owner's shell exports no
    `XDG_DATA_HOME` and the systemd --user manager does)."""
    candidates = []
    if os.environ.get("OPENJARVIS_HOME"):
        candidates.append(Path(os.environ["OPENJARVIS_HOME"]) / "config.toml")
    if os.environ.get("XDG_DATA_HOME"):
        candidates.append(Path(os.environ["XDG_DATA_HOME"]) / "openjarvis/config.toml")
    candidates.append(Path("~/.openjarvis/config.toml").expanduser())
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


def _entries(text: str, start: int) -> tuple[list[tuple[int, int, str]], int]:
    """The string entries (start, end, value) of the array opened just before `start`, and where it closes.
    Strings and `#` comments are skipped, so a bracket or a quote inside a comment is not read."""
    found, i = [], start
    while i < len(text):
        c = text[i]
        if c == "#":
            i = text.find("\n", i)
            if i < 0:
                break
        elif c in "\"'":
            j = i + 1
            while j < len(text) and text[j] != c:
                j += 2 if c == '"' and text[j] == "\\" else 1
            found.append((i, j + 1, text[i + 1:j]))
            i = j
        elif c == "]":
            return found, i
        i += 1
    raise ValueError("the plugins list is not closed")


def _ready(package: str) -> bool:
    """The plain package is in its checkout. A sidecar whose pull was skipped, or an addon pinned before its
    package rename, has only `hai_<package>`: its old entry stays, since the engine would skip the plain one."""
    return any((ROOT / folder / "src" / package).is_dir() for folder in (package, f"hai-{package}"))


def plain_module(value: str) -> str:
    """`hai_senses.plugin` -> `senses.plugin` once the plain package is in its checkout; any other value as is."""
    match = _ENTRY.match(value)
    return f"{PLUGIN_PACKAGES[match[1]]}.{match[2]}" if match and _ready(PLUGIN_PACKAGES[match[1]]) else value


def plugins_row(text: str) -> tuple[str, list[str]]:
    """Rename the `hai_<x>.` entries of `[plugins] modules`; the entries it changed come back as `old`."""
    section = _SECTION.search(text)
    if not section:
        return text, []
    nxt = re.compile(r"^\[", re.MULTILINE).search(text, section.end())
    key = _KEY.search(text, section.end(), nxt.start() if nxt else len(text))
    if not key:
        return text, []
    entries, _ = _entries(text, key.end())
    seen: set[str] = set()
    edits: list[tuple[int, int, str]] = []
    changed: list[str] = []
    for start, end, value in entries:
        match = _ENTRY.match(value)
        new = plain_module(value)
        if new in seen:
            # Drop the entry, its comma and, when nothing else is on its line, the line.
            tail = re.compile(r"[ \t]*,?").match(text, end).end()
            head = text.rfind("\n", 0, start) + 1
            line_end = text.find("\n", tail)
            line_end = len(text) if line_end < 0 else line_end + 1
            alone = not text[head:start].strip() and not text[tail:line_end].strip()
            edits.append((head, line_end, "") if alone else (start, tail, ""))
            if match:
                changed.append(value)
            continue
        seen.add(new)
        if new != value:
            edits.append((start + 1, end - 1, new))
            changed.append(value)
    for start, end, repl in reversed(edits):
        text = text[:start] + repl + text[end:]
    return text, changed


def _plugins_card(changed: list[str]) -> str:
    return f"the engine plugins {', '.join(changed)} take their plain names"


_MEMORY = re.compile(r"^\[memory\][ \t]*(#.*)?$", re.MULTILINE)
_BACKEND = re.compile(r"^(default_backend[ \t]*=[ \t]*)([\"'])hai\2", re.MULTILINE)


def _backend_ready() -> bool:
    """The context checkout registers the plain key. Without it the engine would find no backend named
    `composite` and run without memory tiers, so a box whose context pull was skipped keeps `hai`."""
    for folder in ("context", "hai-context"):
        try:
            if 'KEYS = ("composite"' in (ROOT / folder / "src/context/memory/composite.py").read_text(encoding="utf-8"):
                return True
        except OSError:
            continue
    return False


def backend_row(text: str) -> tuple[str, list[str]]:
    """`default_backend = "hai"` in `[memory]` becomes `"composite"`; the key under `[tools.storage]` is another table's."""
    section = _MEMORY.search(text)
    if not section or not _backend_ready():
        return text, []
    nxt = re.compile(r"^\[", re.MULTILINE).search(text, section.end())
    end = nxt.start() if nxt else len(text)
    found = _BACKEND.search(text, section.end(), end)
    if not found:
        return text, []
    return text[:found.start()] + found[1] + found[2] + "composite" + found[2] + text[found.end():], ["hai"]


def _backend_card(changed: list[str]) -> str:
    return "the memory backend `default_backend = \"hai\"` takes its plain name \"composite\""


#: (name, rewrite, card line from what the rewrite changed). Later chunks (F4c-e, F8) add their rows here.
ROWS: list[tuple[str, Rewrite, Callable[[list[str]], str]]] = [
    ("plugins", plugins_row, _plugins_card),
    ("backend", backend_row, _backend_card),
    ("paths", rename_box.paths_row, rename_box.paths_card),
]


def _shown(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home())}"
    except ValueError:
        return str(path)


def _plan(path: Path) -> tuple[str, list[str], list[str]]:
    """The text after every row, the card line of each row that changes it, and what each changed."""
    text = path.read_text(encoding="utf-8")
    cards, changes = [], []
    for _name, rewrite, card in ROWS:
        text, changed = rewrite(text)
        if changed:
            cards.append(f"{_shown(path)}: {card(changed)}")
            changes.extend(changed)
    return text, cards, changes


def pending(path: Path | None = None) -> list[str]:
    """What a run would change in the config, one line per row, for the setup card; empty when nothing is
    held under an old name, the file is missing or it does not read as TOML (the engine step names that)."""
    path = path or config_path()
    try:
        return _plan(path)[1]
    except (OSError, ValueError):
        return []


def marketplace_pending() -> list[str]:
    """The card line for Claude Code's `hai-kit` marketplace while this box still has it registered:
    claude/install-plugins.sh (run by setup) re-adds it as `kit`. Read by name, nothing else in the file. `~/.claude`, never
    `$CLAUDE_CONFIG_DIR`: install.sh runs that script with it unset, so the card names the config the run migrates."""
    known = Path.home() / ".claude" / "plugins" / "known_marketplaces.json"
    try:
        has_old = "hai-kit" in json.loads(known.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return ["Claude Code's hai-kit plugins take their plain names (kit: dev, research, think, write)"] if has_old else []


#: The KDE shortcut components an older window wrote: the window moves each key to `voice-toggle.desktop` /
#: `window-toggle.desktop` when it next starts (F4e, D.194) and removes the old file; setup's restart of
#: the window is what runs it, so the card names it until then.
OLD_TOGGLE_DESKTOPS = ("hai-voice-toggle.desktop", "hai-window-toggle.desktop")


def toggle_pending(apps: Path | None = None) -> list[str]:
    """The card line for the old KDE shortcut files while they are still in the applications folder."""
    apps = apps or Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications"
    old = [name for name in OLD_TOGGLE_DESKTOPS if (apps / name).is_file()]
    if not old:
        return []
    return [f"the window's two KDE shortcuts ({', '.join(old)}) move to voice-toggle.desktop and window-toggle.desktop "
            "when the window restarts: the same keys, the old files removed"]


PROFILE_OLD, PROFILE_NEW = "hai", "door"


def _profiles() -> Path:
    return Path.home() / ".omp" / "profiles"


def _profile_move(profiles: Path) -> str:
    """`move` when the old folder is real and the new name is free, `look` when both are real, else ``."""
    old, new = profiles / PROFILE_OLD, profiles / PROFILE_NEW
    if old.is_symlink() or not old.is_dir():
        return ""
    return "look" if os.path.lexists(new) else "move"


def profile_pending(profiles: Path | None = None) -> list[str]:
    """The card line for the omp profile folder while it still has its old name and the new one is free."""
    if _profile_move(profiles or _profiles()) != "move":
        return []
    return [f"~/.omp/profiles/{PROFILE_OLD} (the omp profile of the door) takes the name {PROFILE_NEW}, "
            f"the old name kept as a link"]


def profile_run(profiles: Path | None = None, dry_run: bool = False) -> list[str]:
    """Move the profile folder and leave `hai -> door`; nothing when it is moved already or never existed, and
    nothing but a report when both are real folders (merging or deleting one is the owner's call)."""
    profiles = profiles or _profiles()
    state = _profile_move(profiles)
    if state == "look":
        return [f"{profiles}: both {PROFILE_OLD} and {PROFILE_NEW} are real folders, left as they are; "
                "needs a look (keep the one holding your files and move the other's)"]
    if state != "move":
        return []
    if dry_run:
        return [f"would move {profiles / PROFILE_OLD} to {PROFILE_NEW} and link {PROFILE_OLD} to it"]
    os.rename(profiles / PROFILE_OLD, profiles / PROFILE_NEW)
    os.symlink(PROFILE_NEW, profiles / PROFILE_OLD)  # relative: the folder survives a changed home path
    return [f"moved {profiles / PROFILE_OLD} to {PROFILE_NEW}, {PROFILE_OLD} now links to it"]


#: The Docker containers that lose their `hai-` prefix (F4d), each with the file a box that ran its step
#: holds under `~/.config/hai`: SearXNG's env file, ntfy's owner account file. install.sh swaps them.
CONTAINERS = {"hai-searxng": ("searxng", "searxng/env"), "hai-ntfy": ("ntfy", "ntfy/owner.env")}


def containers_pending(config: Path | None = None) -> list[str]:
    """The card line for the Docker containers while one could still have its old name. Docker is never
    asked from here (setup_state reads files only): a box that ran a container's step has its trace file
    (SearXNG's env, ntfy's owner file), and install.sh writes `containers-renamed` once Docker answers and
    no old-named container is left. No docker program, no trace or the stamp present: nothing to name."""
    config = config or Path.home() / ".config" / "hai"
    if shutil.which("docker") is None or (config / "containers-renamed").exists():
        return []
    held = [f"{old} takes the name {new}" for old, (new, trace) in CONTAINERS.items() if (config / trace).exists()]
    if not held:
        return []
    return [f"Docker: {'; '.join(held)}, started on the same mounts and port, the old container removed only after the new one answers"]


#: The cockpit's tmux socket before and after F5; surface keeps its records of what was open in the repos root's
#: `.hai-shared/terminals` (`terminals/records.py`).
TMUX_OLD, TMUX_NEW = "hai", "cockpit"
#: The surface's unit under its two names; only the active ones are stopped and started again.
SURFACE_UNITS = ("pronis-surface.service", "hai-surface.service")
#: Launchers whose tab is a setup run: never restored, or the switch would run setup a second time.
SETUP_KEYS = ("install", "update")


def _tmux_dir() -> Path:
    return Path(os.environ.get("TMUX_TMPDIR") or "/tmp") / f"tmux-{os.getuid()}"


def _surface_reads_new_socket(root: Path) -> bool:
    """The surface checkout finds the old server while it lives and restores old names under plain ones: without
    that, ending the old server would bring the tabs back under a surface that cannot list their new names."""
    for folder in ("surface", "hai-surface"):
        try:
            if "OLD_SOCKETS" in (root / folder / "src/surface/terminals/tmux.py").read_text(encoding="utf-8"):
                return True
        except OSError:
            continue
    return False


def _listens(path: Path) -> bool:
    """A server answers at `path`; tmux leaves the file behind when it exits."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(2.0)
        try:
            probe.connect(str(path))
        except OSError:
            return False
    return True


def terminals_pending(root: Path | None = None, tmux_dir: Path | None = None) -> list[str]:
    """The card line while the old tmux socket is there (its server, or the file one left) and the surface
    checkout in the repos root reads the new one. A file check only, as setup_state asks."""
    if not os.path.lexists((tmux_dir or _tmux_dir()) / TMUX_OLD) or not _surface_reads_new_socket(root or ROOT):
        return []
    return ["the cockpit's open terminals close once, after setup ends and once every terminal is idle, and come "
            "back by themselves when the cockpit reconnects, each resumed where it was: the tmux socket hai becomes "
            "cockpit and a tab hai-claude-1 becomes claude-1"]


def _records_file(state: Path) -> Path:
    """This box's record file, named as surface names it (`records._host_records_file`)."""
    host = re.sub(r"[^A-Za-z0-9._-]", "_", socket.gethostname()) or "host"
    return state / f"sessions-{host}.json"


def _write_json(path: Path, value: object) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


#: How often the switch looks again while something would be cut off, and when it gives up until the next
#: setup run schedules it again.
IDLE_POLL_S, IDLE_DEADLINE_S = 60.0, 6 * 3600.0


def _cut_off() -> list[str]:
    """What ending the old server and restarting the surface would cut off now: the surface's restart
    holders (`git_sync.holders`: a Talk turn, a coding goal or run, a research run, ...), a setup run
    still going, and every tab at work (`tabs_at_work`, from `pane_state.sh`'s state); tmux that does
    not say which tabs are at work counts as one at work. Empty when everything is idle."""
    code = Path(__file__).resolve().parents[2]  # this checkout's code, whichever repos root it serves
    for path in (code, code / "machine" / "sync"):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import git_sync  # noqa: PLC0415 — only the switch needs it
    from machine.policy import tabs_at_work  # noqa: PLC0415

    held = git_sync.holders("hai-surface")
    if git_sync.setup_running():
        held.append("setup is still running")
    panes = tabs_at_work.at_work(every_tab=True)
    if panes is None:
        held.append("tmux did not say which terminals are at work")
    elif panes:
        held.append(f"{len(panes)} terminal{'s' if len(panes) > 1 else ''} at work")
    return held


def _note(line: str) -> None:
    """The give-up line on the Activity panel; a surface that cannot be reached leaves it to the journal."""
    code = Path(__file__).resolve().parents[2]
    if str(code) not in sys.path:
        sys.path.insert(0, str(code))
    from machine import notify  # noqa: PLC0415

    with contextlib.suppress(OSError, subprocess.SubprocessError):
        notify.send("Terminals", line)


def terminals_run(root: Path | None = None, tmux_dir: Path | None = None, dry_run: bool = False,
                  run: Callable[..., subprocess.CompletedProcess] = subprocess.run, wait_s: float = 10.0,
                  cut_off: Callable[[], list[str]] = _cut_off, note: Callable[[str], None] = _note,
                  clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                  poll_s: float = IDLE_POLL_S, deadline_s: float = IDLE_DEADLINE_S) -> list[str]:
    """End the old tmux server once every terminal is idle and its tabs are saved, so the surface restores
    them on `cockpit`.

    Nothing is stopped while `cut_off` names anything: it looks again every `poll_s` and switches at the
    first idle moment, looking once more after the surface stopped; past `deadline_s` it gives up with a
    `note`, and the next setup run schedules it again. Idempotent: with no old socket left it does nothing.
    A file with no server behind it is removed. Nothing is ended unless the save was written; the surface
    is started again whatever happens after it was stopped."""
    root, folder = root or ROOT, tmux_dir or _tmux_dir()
    old, state = folder / TMUX_OLD, root / ".hai-shared" / "terminals"
    if not os.path.lexists(old):
        return []
    if not _surface_reads_new_socket(root):
        return [f"the cockpit's tmux stays on socket {TMUX_OLD}: the surface checkout does not read {TMUX_NEW} yet"]
    if not _listens(old):
        if not stat.S_ISSOCK(old.lstat().st_mode):
            return [f"{old} is not a socket, left as it is; needs a look"]
        if dry_run:
            return [f"would remove {old}, left by a tmux server that has ended"]
        old.unlink()
        return [f"removed {old}, left by a tmux server that has ended"]
    if dry_run:
        return [f"would wait until every terminal is idle, save them, end the tmux server {TMUX_OLD} and restart the surface"]
    records_file = _records_file(state)
    _read_records(records_file)  # one that does not read stops the switch before anything waits or stops
    deadline = clock() + deadline_s
    active: list[str] = []
    try:
        while True:
            held = cut_off()
            if not held:
                active = [unit for unit in SURFACE_UNITS
                          if run(["systemctl", "--user", "is-active", "--quiet", unit], timeout=10).returncode == 0]
                for unit in active:
                    run(["systemctl", "--user", "stop", unit], timeout=120)
                held = cut_off()  # work that started while the surface was stopping
                if not held:
                    break
                for unit in active:
                    run(["systemctl", "--user", "start", unit], timeout=120)
                active = []
            if clock() >= deadline:
                line = (f"the cockpit's terminals stay on the tmux server {TMUX_OLD}: not idle for "
                        f"{deadline_s / 3600:g} hours ({'; '.join(held)}); the next setup run tries again")
                note(line)
                return [line]
            sleep(poll_s)
        tmux = ["tmux", "-L", TMUX_OLD]
        listed = run([*tmux, "list-sessions", "-F", "#{session_name}"], capture_output=True, text=True, timeout=10)
        if listed.returncode:
            return [f"tmux did not list the sessions on {TMUX_OLD}, nothing ended: {(listed.stderr or '').strip()}"]
        live = [name for name in listed.stdout.splitlines() if name]
        records = _read_records(records_file)  # read again: the surface wrote it until it stopped
        state.mkdir(parents=True, exist_ok=True)
        saved = state / f"{records_file.stem}.before-{TMUX_NEW}.json"
        _write_json(saved, {"live": live, "records": records})
        run([*tmux, "kill-server"], capture_output=True, text=True, timeout=10)
        ends = time.monotonic() + wait_s
        while _listens(old) and time.monotonic() < ends:
            time.sleep(0.1)
        if _listens(old):
            return [f"the tmux server {TMUX_OLD} did not end; the tabs stay on it (saved in {saved})"]
        old.unlink(missing_ok=True)
        # The surface is stopped, so nothing wrote the record since the save; the setup launchers' tabs are dropped.
        kept = {name: record for name, record in records.items()
                if not (isinstance(record, dict) and record.get("key") in SETUP_KEYS)}
        _write_json(records_file, kept)
    finally:
        for unit in active:
            run(["systemctl", "--user", "start", unit], timeout=120)
    return [f"ended the tmux server {TMUX_OLD} after saving its {len(live)} terminals in {saved}; "
            f"the cockpit restores {len(kept)} on {TMUX_NEW} when it reconnects"]


def _read_records(path: Path) -> dict:
    """The surface's record of open tabs; a file that does not read is the surface's to set aside, and
    ending the server then could lose every tab, so it raises."""
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(records, dict):
        raise ValueError(f"{path} is not a JSON object")
    return records


def run(path: Path | None = None, dry_run: bool = False) -> list[str]:
    """Rewrite the config's old names; one line per row changed, none when it holds none."""
    path = path or config_path()
    if not path.is_file():
        return [f"{_shown(path)}: not found, nothing to rename"]
    text, cards, _ = _plan(path)
    if not cards:
        return []
    if dry_run:
        return [f"would change {line}" for line in cards]
    tomllib.loads(text)  # a rewrite that no longer parses is never written
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    try:
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return [f"changed {line}" for line in cards]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--config", type=Path, help="the engine config; default: where the engine reads it")
    ap.add_argument("--profiles", action="store_true", help="move the omp profile folder instead of editing the config")
    ap.add_argument("--terminals", action="store_true", help="move the cockpit's tmux server to its new socket")
    ap.add_argument("--box", action="store_true", help="the box's own files: HAI_ keys, drop-in folders, sharing.json (rename_box)")
    ap.add_argument("--repos", type=Path, help="with --terminals: the repos root holding surface; default: this checkout's")
    args = ap.parse_args(argv)
    try:
        lines = (rename_box.run(dry_run=args.dry_run) if args.box
                 else profile_run(dry_run=args.dry_run) if args.profiles
                 else terminals_run(args.repos, dry_run=args.dry_run) if args.terminals else run(args.config, args.dry_run))
        for line in lines:
            print(line)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"rename_runtime: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
