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

The second pass (F9a, F9b of the plan) moves the per-service folders under the box folders (`~/.local/state/hai-surface`
to `~/.local/state/pronis/surface`, and the rest of `SERVICE_FOLDERS`), the checkout's `.hai-shared` to `.pronis-shared`
(Syncthing's folder paused around the move) and the window class in the owner's KWin rule. Marker `migrated-2`, written
last. It starts only once `migrated-1` exists, so it never moves a folder through a bridge link.

Every run then points a Syncthing folder that reaches the checkout through a link at the checkout itself
(`syncthing_root_path`), so the old checkout name can go.

Usage: migrate_pronis.py [--dry-run | --bridge]
"""

import json
import os
import shutil
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from machine import box_paths  # noqa: E402 — stdlib: install.sh runs this on python3

#: The folder name and unit prefix setup must also recognise before migration runs.
LEGACY_NAME = "hai"
#: Parents under HOME where the box folder becomes `<parent>/pronis`.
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
    return [(home / parent / LEGACY_NAME, home / parent / "pronis") for parent in FOLDERS]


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


def pending(home: Path, root: Path | None = None) -> list[str]:
    """The folders still under the hai name that this would move, for the setup card; read without the links.

    The first pass's four folders, then what the second pass would change (`pending2`)."""
    first = [] if _marker(home).exists() else [f"~/{old.relative_to(home)}" for old, new in _todo(home)[0] if _real(old)]
    return [*first, *pending2(home, root)]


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


def _stopped(home: Path, journal: Path | None = None) -> list[str]:
    try:
        return json.loads((journal or _journal(home)).read_text(encoding="utf-8"))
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


def _start(home: Path, held: list[str], systemctl: Systemctl, journal: Path | None = None) -> list[str]:
    """Start what was stopped, dependencies first; the journal stays while one will not start.

    A pull can remove a unit's old-name file before this runs. Such a unit waits in the journal until boot/install.sh
    has linked its new name; install.sh runs this script again after that, and it starts under that name."""
    units = home / ".config" / "systemd" / "user"
    failed, waiting = [], []
    for old in reversed(held):
        new = old if old.startswith("pronis") else "pronis" + old.removeprefix(LEGACY_NAME)
        if old.startswith("pronis"):  # the second pass holds units that already have their pronis names
            if systemctl("start", old) != 0:
                failed.append(old)
        elif (units / old).is_symlink() and not (units / old).exists() and not (units / new).exists():
            waiting.append(old)
        elif systemctl("start", new if (units / new).exists() else old) != 0:
            failed.append(old)
    if not failed and not waiting:
        (journal or _journal(home)).unlink(missing_ok=True)
    return [*(f"{u}: starts under its new name once setup has linked it" for u in waiting),
            *(f"{u}: failed to start, run setup again" for u in failed)]


#: The second table: (parent under HOME, old folder, new folder under the parent), each old name left as a relative link.
SERVICE_FOLDERS = (
    (".local/state", "hai-surface", "pronis/surface"),
    (".local/state", "hai-senses", "pronis/senses"),
    (".local/state", "hai-texting", "pronis/texting"),
    (".local/state", "hai-os", "pronis/dream"),
    (".local/share", "hai-texting", "pronis/texting"),
    (".local/share", "hai-window", "pronis/window"),
    (".cache", "hai-voice", "pronis/voice"),
    (".cache", "hai-window", "pronis/window"),
    (".cache", "hai-gate", "pronis/gate"),
    (".cache", "hai-micromamba", "pronis/micromamba"),
)

#: Under the old name and read by nothing (checked 2026-12-13 in every repository and in `~/.config`): reported, never moved or deleted.
UNREAD = (".local/state/hai-os-purge-backup", ".cache/hai-wt", ".cache/hai-build-tmp", ".cache/hai-soul-eval",
          ".local/state/hai-tmux-resize.log")

#: The units whose process opens one of `SERVICE_FOLDERS`, in stop order (started in reverse: Tuwunel before the bridges
#: that register with it): the surface (`sessions.db`) and the window it launches (WebKit storage), the scheduler whose
#: jobs hold `dream-state.json`, the senses (`queue.db`, `context_files`), the wake word (`~/.cache/pronis/voice`), and
#: Matrix's Cinny, bridges and Tuwunel (`pronis/texting`). `pronis-bridge@<network>` instances are listed at run time.
SERVICE_UNITS = ("pronis-window.service", "pronis-surface.service", "pronis-scheduler.timer", "pronis-scheduler.service",
                 "pronis-senses-watchdog.service", "pronis-senses-dbus-notify.service",
                 "pronis-senses-activitywatch.service", "pronis-senses-machine.service", "pronis-senses.service",
                 "pronis-wake.service", "pronis-bridge@*", "pronis-cinny.service", "pronis-tuwunel.service")

SHARED_OLD, SHARED_NEW = ".hai-shared", ".pronis-shared"
Client = Callable[[str, str, object], object]


class Down(Exception):
    """Syncthing is not running (its port refuses the connection) or this box has no Syncthing settings."""


def _marker2(home: Path) -> Path:
    return home / ".local" / "state" / "pronis" / "migrated-2"


def _journal2(home: Path, name: str = "stopped") -> Path:
    return home / ".local" / "state" / f".pronis-migration-2-{name}"


def _rel(old: Path, new: Path) -> str:
    return os.path.relpath(new, old.parent)


def _linked(old: Path, new: Path) -> bool:
    return old.is_symlink() and os.readlink(old) in (_rel(old, new), str(new))


def _service_pairs(home: Path) -> list[tuple[Path, Path]]:
    return [(home / parent / old, home / parent / new) for parent, old, new in SERVICE_FOLDERS]


def _todo2(home: Path) -> tuple[list[tuple[Path, Path]], list[str]]:
    todo, left = [], []
    for old, new in _service_pairs(home):
        if not os.path.lexists(old) or _linked(old, new):
            continue
        if old.is_symlink() or not old.is_dir():
            left.append(f"{old}: left as it is, it is not a folder or a link to {new}")
        elif os.path.lexists(new) and (new.is_symlink() or not new.is_dir()):
            left.append(f"{old}: left as it is, {new} is not a folder")
        else:
            todo.append((old, new))
    return todo, left


def _real(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _kwin_rules(home: Path) -> Path:
    return home / ".config" / "kwinrulesrc"


def _kwin_pending(home: Path) -> bool:
    try:
        return "wmclass=hai-window" in _kwin_rules(home).read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, UnicodeDecodeError):
        return False


def _default_root(home: Path) -> Path:
    return ROOT


def pending2(home: Path, root: Path | None = None) -> list[str]:
    """What the second pass would change, for the setup card: folders, the shared folder, the window rule."""
    if _marker2(home).exists():
        return []
    root = root or _default_root(home)
    lines = [f"~/{old.relative_to(home)}" for old, _ in _todo2(home)[0]]
    if _real(root / SHARED_OLD) and not os.path.lexists(root / SHARED_NEW):
        lines.append(f"{SHARED_OLD} in the checkout (shared with the other box: until it has run setup too, "
                     "the two boxes share nothing new under the shared folder)")
    if _kwin_pending(home):
        lines.append("~/.config/kwinrulesrc (the window class hai-window becomes pronis)")
    return lines


def _instances(systemctl_list: Callable[[], str] | None = None) -> list[str]:
    """The `pronis-bridge@<network>` instances systemd knows now (an instance has no unit file of its own)."""
    if systemctl_list is None:
        def systemctl_list() -> str:
            return subprocess.run(["systemctl", "--user", "list-units", "pronis-bridge@*", "--plain", "--no-legend"],
                                  capture_output=True, text=True, check=False).stdout
    return [line.split()[0] for line in systemctl_list().splitlines() if line.split()]


def _service_units(systemctl: Systemctl, instances: Callable[[], list[str]]) -> list[str]:
    """The active ones among `SERVICE_UNITS`, bridge instances where `pronis-bridge@*` stands."""
    out = []
    for unit in SERVICE_UNITS:
        for name in (instances() if unit == "pronis-bridge@*" else [unit]):
            if systemctl("is-active", "--quiet", name) == 0:
                out.append(name)
    return out


def _move_folder(old: Path, new: Path, cache: bool = False) -> tuple[str, bool]:
    """Move `old` to `new` (entry by entry into a real folder, a same-name entry left) and link `old` to it.

    In a cache folder the same-name entry on the old side is dropped instead: the new side's copy is the one the code
    now writes (the gate's `gst-registry.bin`), and either rebuilds when missing."""
    new.parent.mkdir(parents=True, exist_ok=True)
    if not os.path.lexists(new):
        os.rename(old, new)
        os.symlink(_rel(old, new), old)
        return f"{old}: moved to {new}, the old name links to it", True
    kept = []
    for entry in sorted(os.listdir(old)):
        if os.path.lexists(new / entry) and cache:
            (shutil.rmtree if (old / entry).is_dir() and not (old / entry).is_symlink() else os.unlink)(old / entry)
        elif os.path.lexists(new / entry):
            kept.append(entry)
        else:
            os.rename(old / entry, new / entry)
    if kept:
        return (f"{old}: {', '.join(kept)} exist on both sides and stay where they are; "
                f"the rest moved to {new}; merge them by hand"), False
    old.rmdir()
    os.symlink(_rel(old, new), old)
    return f"{old}: moved into {new}, the old name links to it", True


def _texting_paths(home: Path) -> list[str]:
    """Rewrite the old texting folder's absolute prefix in each bridge `config.yaml` and `tuwunel.toml` (they name their
    databases by path and hold tokens: the text is replaced in-process, never printed). Idempotent."""
    old, new = f"{home}/.local/share/hai-texting/", f"{home}/.local/share/pronis/texting/"
    files = sorted((home / ".local/share/pronis/texting/bridges").glob("*/config.yaml"))
    files.append(home / ".config/pronis/tuwunel/tuwunel.toml")
    changed = 0
    for file in files:
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8")
        if old not in text:
            continue
        mode = file.stat().st_mode & 0o7777
        tmp = file.with_name(f".{file.name}.{os.getpid()}.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(text.replace(old, new))
        os.chmod(tmp, mode)
        os.replace(tmp, file)
        changed += 1
    return [f"{changed} texting settings file(s) now name {new} for their databases"] if changed else []


def _kwin_reload() -> None:
    for tool in ("qdbus6", "qdbus"):
        if shutil.which(tool):
            subprocess.run([tool, "org.kde.KWin", "/KWin", "reconfigure"], check=False, capture_output=True, timeout=10)
            return


def _kwin_step(home: Path, reload: Callable[[], None]) -> list[str]:
    path = _kwin_rules(home)
    if not _kwin_pending(home):
        return []
    real = path.resolve()
    lines = real.read_text(encoding="utf-8").split("\n")
    _write(real, "\n".join("wmclass=pronis" if line == "wmclass=hai-window" else line for line in lines))
    reload()
    return [f"{path}: the window class hai-window is now pronis, nothing else changed"]


def syncthing_client(home: Path) -> Client:
    """A request function for Syncthing's REST API on the address its own `config.xml` names.

    The key is read here and put only in the request header: never printed, never on a command line. Raises `Down`
    when no settings are found or the port refuses the connection; any other failure propagates as it is."""
    for cfg in (home / ".local/state/syncthing/config.xml", home / ".config/syncthing/config.xml"):
        if cfg.is_file():
            break
    else:
        raise Down("no Syncthing settings")
    gui = ET.parse(cfg).getroot().find("gui")
    key = gui.findtext("apikey") if gui is not None else None
    address = (gui.findtext("address") or "127.0.0.1:8384") if gui is not None else ""
    host, _, port = address.rpartition(":")
    if not key or host.strip("[]") not in ("127.0.0.1", "localhost", "::1", "0.0.0.0", ""):
        raise Down("Syncthing's API is not on this machine")
    scheme = "https" if gui.get("tls") == "true" else "http"
    base = f"{scheme}://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}"
    context = ssl._create_unverified_context() if scheme == "https" else None  # loopback, its own certificate

    # no proxy: this is the loopback, and a proxy from the environment would carry the key elsewhere
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))

    def call(method: str, path: str, body: object = None) -> object:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(base + path, data=data, method=method,
                                         headers={"X-API-Key": key, "Content-Type": "application/json"})
        try:
            with opener.open(request, timeout=10) as reply:
                raw = reply.read()
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ConnectionRefusedError):
                raise Down("Syncthing is not running") from exc
            raise
        return json.loads(raw) if raw else None

    return call


def _syncthing_folders(client: Client, home: Path, root: Path) -> list[dict]:
    here = os.path.realpath(root)
    out = []
    for folder in client("GET", "/rest/config/folders", None):
        path = folder["path"]
        path = str(home) + path[1:] if path.startswith("~") else path
        if os.path.realpath(path) == here:
            out.append(folder)
    return out


def _shared_step(home: Path, root: Path, client: Client | None, after: Callable[[str], None]) -> tuple[list[str], bool]:
    """Move `.hai-shared` to `.pronis-shared`, link the old name, rewrite an existing `.stignore`; the lines and whether it is finished.

    Syncthing's folder is paused first, so the move is never read as a deletion and carried to the other box; the
    folder id is journaled beside the folders, so a run killed while paused unpauses it next time. A reachable
    Syncthing that cannot pause the folder stops the move; one that is not running does not."""
    old, new, journal = root / SHARED_OLD, root / SHARED_NEW, _journal2(home, "paused")
    lines, done = [], True
    if _real(old) and os.path.lexists(new):
        return [f"{old}: left as it is, {new.name} is already beside it; merge them by hand"], False
    ids = json.loads(journal.read_text(encoding="utf-8")) if journal.exists() else []
    if _real(old):
        try:
            folders = _syncthing_folders(client or syncthing_client(home), home, root)
        except Down as exc:
            folders = []
            lines.append(f"{old}: {exc}; moved without pausing a Syncthing folder")
        except (OSError, ValueError, KeyError) as exc:
            return [f"{old}: left as it is, Syncthing answered but its folder could not be read ({exc})"], False
        if not folders and not lines:
            lines.append(f"{old}: no Syncthing folder has this path; moved without pausing one")
        todo = [f["id"] for f in folders if not f.get("paused") and f["id"] not in ids]
        if todo:
            _write(journal, json.dumps([*ids, *todo]))
            ids = [*ids, *todo]
            try:
                for fid in todo:
                    (client or syncthing_client(home))("PATCH", f"/rest/config/folders/{fid}", {"paused": True})
            except (OSError, Down) as exc:
                return [*lines, f"{old}: left as it is, Syncthing's folder could not be paused ({exc}); run setup again"], False
        after("pause")
        os.rename(old, new)
        os.symlink(SHARED_NEW, old)
        after("shared moved")
        lines.append(f"{old}: moved to {new.name}, the old name links to it")
    elif _real(new) and not os.path.lexists(old):
        os.symlink(SHARED_NEW, old)
    # Only a root Syncthing carries holds `.stignore` (git_sync refreshes it the same way): a checkout without
    # one (another person's box, CI) gets no stray untracked file.
    if _real(new) and (root / ".stignore").is_file():
        text = box_paths.stignore(root)
        if (root / ".stignore").read_text(encoding="utf-8") != text:
            _write(root / ".stignore", text)
            lines.append(f"{root / '.stignore'}: written from machine/sync/pronis.stignore, it names {new.name}")
    if ids:
        try:
            for fid in ids:
                (client or syncthing_client(home))("PATCH", f"/rest/config/folders/{fid}", {"paused": False})
            journal.unlink(missing_ok=True)
        except (OSError, Down) as exc:
            lines.append(f"Syncthing's folder stays paused ({exc}); run setup again")
            done = False
    return lines, done


def syncthing_root_path(home: Path, root: Path, client: Client | None = None, dry_run: bool = False) -> list[str]:
    """Point a Syncthing folder that reaches this checkout through a link (the old `hai-os` name) at the checkout itself.

    Its id stays, so the other boxes keep sharing it; only this box's path changes, and a label that was the link's
    name takes the checkout's. Syncthing indexes a folder by id and by the names inside it, so the same files under
    the new path are no change: nothing is rescanned as new or sent to the other box as deleted (checked on a
    throwaway instance, 2026-12-13). Once every box has run it, the old link carries nothing and can go."""
    real = os.path.realpath(root)
    try:
        call = client or syncthing_client(home)
        folders = _syncthing_folders(call, home, root)
    except Down:
        return []
    except (OSError, ValueError, KeyError) as exc:
        return [f"Syncthing's folder for {real}: path left as it is, its settings could not be read ({exc})"]
    lines = []
    for folder in folders:
        path = folder["path"]
        shown = os.path.normpath(str(home) + path[1:] if path.startswith("~") else path)
        if shown == real:
            continue
        new = "~" + real[len(str(home)):] if path.startswith("~") and real.startswith(str(home) + os.sep) else real
        body = {"path": new}
        if folder.get("label") == os.path.basename(shown) != os.path.basename(real):
            body["label"] = os.path.basename(real)
        if dry_run:
            lines.append(f"Syncthing's folder {folder['id']}: would point at {new} instead of the link {path}")
            continue
        try:
            call("PATCH", f"/rest/config/folders/{folder['id']}", body)
        except (OSError, Down) as exc:
            lines.append(f"Syncthing's folder {folder['id']}: still at {path} ({exc}); run setup again")
            continue
        lines.append(f"Syncthing's folder {folder['id']}: now at {new} instead of the link {path}, the same files")
    return lines


def run2(home: Path, root: Path | None = None, dry_run: bool = False, systemctl: Systemctl = _systemctl,
         instances: Callable[[], list[str]] = _instances, client: Client | None = None,
         reload: Callable[[], None] = _kwin_reload, after: Callable[[str], None] = lambda step: None) -> list[str]:
    """The second pass: per-service folders, the shared folder, the window class; marker `migrated-2` last.

    `after(step)` is called once each step is done (`stop`, `move <old>`, `pause`, `shared moved`, `start`)."""
    if _marker2(home).exists():
        return []
    if not _marker(home).exists():
        return ["the per-service folders move once the folder rename above has finished"]
    root = root or _default_root(home)
    todo, left = _todo2(home)
    unread = [f"{home / rel}: left as it is, nothing reads it; delete it by hand when you no longer want it"
              for rel in UNREAD if os.path.lexists(home / rel)]
    held = _stopped(home, _journal2(home))
    if dry_run:
        stops = _service_units(systemctl, instances) if todo else []
        shared = pending2(home, root)
        return [*(f"would stop {u}" for u in stops),
                *(f"{old}: would move to {new}, the old name links to it" for old, new in todo),
                *(f"would start {u}" for u in reversed([*held, *stops])),
                *(f"{root / SHARED_OLD}: would be moved to {SHARED_NEW} with Syncthing's folder paused, the old name links to it"
                  for line in shared if line.startswith(SHARED_OLD)),
                *(f"{_kwin_rules(home)}: would change the window class hai-window to pronis"
                  for line in shared if line.startswith("~/.config/kwinrulesrc")),
                *left, *unread]
    lines: list[str] = []
    if todo:
        held = [*held, *(u for u in _service_units(systemctl, instances) if u not in held)]
        _write(_journal2(home), json.dumps(held))
        for unit in held:
            systemctl("stop", unit)
        after("stop")
        stuck = [u for u in held if systemctl("is-active", "--quiet", u) == 0]
        if stuck:
            return [*_start(home, held, systemctl, _journal2(home)),
                    f"nothing moved: {', '.join(stuck)} is still running; stop it and run setup again", *left]
    complete = not left
    for old, new in todo:
        line, ok = _move_folder(old, new, cache=old.parent == home / ".cache")
        lines.append(line)
        complete = complete and ok
        after(f"move {old}")
    lines += _texting_paths(home)
    lines += _start(home, held, systemctl, _journal2(home))
    after("start")
    shared, finished = _shared_step(home, root, client, after)
    lines += shared
    complete = complete and finished and not _journal2(home).exists()
    if complete:
        lines += _kwin_step(home, reload)
        _write(_marker2(home), "2\n")
        # The window picks its class from the marker when it starts, and it was started above: restarted, it matches
        # the KWin rule just rewritten.
        if systemctl("is-active", "--quiet", "pronis-window.service") == 0:
            systemctl("restart", "pronis-window.service")
    return [*lines, *left, *unread]


def main(argv: list[str]) -> int:
    if argv not in ([], ["--dry-run"], ["--bridge"]):
        print("usage: migrate_pronis.py [--dry-run | --bridge]", file=sys.stderr)
        return 2
    if argv == ["--bridge"]:
        for line in bridge(Path.home()):
            print(line, flush=True)
        return 0
    lines = run(Path.home(), dry_run="--dry-run" in argv) + run2(Path.home(), ROOT, dry_run="--dry-run" in argv)
    lines += syncthing_root_path(Path.home(), ROOT, dry_run="--dry-run" in argv)
    for line in lines:
        print(line, flush=True)
    return 1 if any(line.endswith("failed to start, run setup again") for line in lines) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
