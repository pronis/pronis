"""The box step of the HAI to PRONIS rename (F7a): the names the box's own files hold, rewritten in place.

Called by `rename_runtime.py --box` (install.sh, after migrate_pronis and boot/install.sh) and named on the setup card
by `pending` while something is still held under an old name. Four changes, each idempotent, each written whole
(temp file, then rename) so a run killed halfway is finished by the next one; stdlib only, since it runs on the
system python3 before the engine exists. Values are never printed: a line names a file and a key, never what it holds.

1. `HAI_X=` becomes `PRONIS_X=` in the box's env files (`~/.config/pronis/*.env`, the root's `local.env`), `~/.config/environment.d/*hai*.conf`
   and the `Environment=` lines of the unit drop-ins. Every other line, comment, order and the file's mode stay. A key
   present under both names keeps the new one's value and loses the old line. Readers take `PRONIS_X` first and `HAI_X`
   second, so a box mid-way keeps working; the new name matters because a drop-in saying `HAI_X` loses to a unit that
   now says `PRONIS_X`.
2. The drop-in folders `hai-<x>.<kind>.d`, `hai.target.d` and `hai.target.wants` become `pronis-...`, once the new unit
   link exists (systemd reads a drop-in folder only under a name the unit loads by, and `hai.target.wants` is read only
   for `hai.target`). Both folders present: merged, a differing file is never overwritten, both are kept and said. The
   old-name links the rename left (`hai-x.service`, `hai.target`, `hai-x.service.d`, old wants entries) are removed, each named in the
   output, never a real file. One `daemon-reload` after any drop-in change.
3. `sharing.json`'s `pages` categories (`skills/hai-dev`) take the kit's plain package names (`skills/dev`).
4. The checkout paths in `~/.openjarvis/config.toml` are a row of `rename_runtime.ROWS` (`paths_row` below).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

KIT_PACKAGES = ("dev", "research", "think", "write", "learned")
#: The checkout folders that lost their prefix (`hai-os` is the root, `EvolveJarvis` the engine).
CHECKOUTS = ("context", "surface", "senses", "voice", "research", "hands", "texting", "prospects", "money",
             "memoryfield")


def home_dir(home: Path | None = None) -> Path:
    return home or Path.home()


def config_dir(home: Path | None = None) -> Path:
    """`~/.config/pronis`, or `~/.config/hai` on a box whose folders have not moved yet."""
    base = home_dir(home) / ".config"
    return base / "pronis" if (base / "pronis").exists() else base / "hai"


def user_units(home: Path | None = None) -> Path:
    return home_dir(home) / ".config" / "systemd" / "user"


def write(path: Path, text: str) -> None:
    """Replace the file a path names (a link is followed) and keep its mode.

    The temp file is made 0600 from the start: a file holding keys is never readable by others, not even
    between its creation and the mode copy."""
    real = Path(os.path.realpath(path))
    tmp = real.with_name(f".{real.name}.tmp")
    tmp.unlink(missing_ok=True)
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        shutil.copymode(real, tmp)
        os.replace(tmp, real)
    finally:
        tmp.unlink(missing_ok=True)


# --- 1. HAI_X keys ------------------------------------------------------------------------------

_ASSIGN = re.compile(r"^(?P<lead>[ \t]*(?:export[ \t]+)?)(?P<key>HAI_[A-Za-z0-9_]+)(?P<eq>[ \t]*=)")
_NEW_ASSIGN = re.compile(r"^[ \t]*(?:export[ \t]+)?(PRONIS_[A-Za-z0-9_]+)[ \t]*=", re.MULTILINE)
_ENVIRONMENT = re.compile(r"^(?P<lead>[ \t]*Environment[ \t]*=)(?P<rest>.*)$")
_TOKEN = re.compile(r"""[ \t]*("(?:[^"\\]|\\.)*"|'[^']*'|\S+)""")
_TOKEN_NEW = re.compile(r"""^["']?(PRONIS_[A-Za-z0-9_]+)=""")
_TOKEN_KEY = re.compile(r"""^["']?(HAI_[A-Za-z0-9_]+)=""")


def _new(key: str) -> str:
    return "PRONIS_" + key.removeprefix("HAI_")


def rewrite_env(text: str, unit: bool = False) -> tuple[str, list[str]]:
    """The text with each `HAI_X=` renamed `PRONIS_X=` (or dropped, when `PRONIS_X=` is there already), and the
    keys it touched. `unit`: a systemd drop-in, where only `Environment=` lines carry assignments."""
    present = set(_NEW_ASSIGN.findall(text)) if not unit else {
        found[1] for line in text.splitlines() if (e := _ENVIRONMENT.match(line))
        for t in _TOKEN.findall(e["rest"]) if (found := _TOKEN_NEW.match(t))}
    changed: list[str] = []
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        tail = line[len(body):]
        if unit:
            env = _ENVIRONMENT.match(body)
            if not env:
                out.append(line)
                continue
            kept, hit = [], False
            for tok in _TOKEN.finditer(env["rest"]):
                key = _TOKEN_KEY.match(tok[1])
                if not key:
                    kept.append(tok[0])
                    continue
                hit = True
                changed.append(key[1])
                if _new(key[1]) not in present:
                    kept.append(tok[0].replace(key[1], _new(key[1]), 1))
            if not hit:
                out.append(line)
            elif kept:
                gap = env["rest"][:len(env["rest"]) - len(env["rest"].lstrip())]
                out.append(env["lead"] + gap + "".join(kept).lstrip() + tail)
            continue
        found = _ASSIGN.match(body)
        if not found:
            out.append(line)
            continue
        changed.append(found["key"])
        if _new(found["key"]) not in present:
            out.append(found["lead"] + _new(found["key"]) + body[found.end("key"):] + tail)
    return "".join(out), changed


def env_files(home: Path | None = None) -> list[tuple[Path, bool]]:
    """Every file that can hold a `HAI_X` key, each with whether it is a unit drop-in; one entry per real file."""
    home = home_dir(home)
    found: dict[Path, bool] = {}
    cfg = config_dir(home)
    candidates: list[tuple[Path, bool]] = [(p, False) for p in sorted(cfg.glob("*.env"))]
    candidates += [(p, False) for p in sorted((home / ".config" / "environment.d").glob("*hai*.conf"))]
    # The composition root's `local.env` (surface's shutdown minutes), through the box's root link.
    candidates += [(home / ".local" / "share" / d / "root" / "local.env", False) for d in ("pronis", "hai")]
    units = user_units(home)
    for folder in sorted(units.glob("*.d")) if units.is_dir() else []:
        if folder.name.startswith(("hai", "pronis")):
            candidates += [(p, True) for p in sorted(folder.glob("*.conf"))]
    for path, unit in candidates:
        if path.is_file():
            found.setdefault(Path(os.path.realpath(path)), unit)
    return list(found.items())


def _env_plan(home: Path | None) -> list[tuple[Path, str, list[str], bool]]:
    plan = []
    for path, unit in env_files(home):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        new, keys = rewrite_env(text, unit)
        if keys:
            plan.append((path, new, keys, unit))
    return plan


# --- 2. drop-in folders -------------------------------------------------------------------------

_DROPIN = re.compile(r"^hai(?P<x>(?:-[^/]+?)?\.(?:[a-z]+)\.d|\.target\.wants)$")


def _new_folder(name: str) -> str | None:
    found = _DROPIN.match(name)
    return "pronis" + found["x"] if found else None


def _unit_of(folder: str) -> str:
    return re.sub(r"\.(d|wants)$", "", folder)


def dropin_folders(home: Path | None = None) -> list[tuple[Path, Path]]:
    """(old, new) for each real old-named drop-in folder, in this box's user units."""
    units = user_units(home)
    if not units.is_dir():
        return []
    return [(old, units / new) for old in sorted(units.iterdir())
            if not old.is_symlink() and old.is_dir() and (new := _new_folder(old.name))]


def _same(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes()


def _merge(old: Path, new: Path, say: list[str]) -> bool:
    """Move what `old` holds into `new`; a differing file stays where it is. True when `old` is empty after."""
    for item in sorted(old.iterdir()):
        dest = new / item.name
        if not os.path.lexists(dest):
            os.rename(item, dest)
        elif item.is_dir() and not item.is_symlink() and dest.is_dir():
            if _merge(item, dest, say):
                item.rmdir()
        elif _same(item, dest) or (item.is_symlink() and dest.is_symlink() and os.readlink(item) == os.readlink(dest)):
            item.unlink()
        else:
            say.append(f"{dest}: both folders hold a different {item.name}, both kept; needs a look")
    return not any(old.iterdir())


def _unit_ready(units: Path, name: str) -> bool:
    """The user units folder holds `name`, or the template an instance of it comes from (`pronis-bridge@.service`)."""
    template = re.fullmatch(r"(.+@)[^@.]+(\.[a-z]+)", name)
    return any(os.path.lexists(units / n) for n in (name, template[1] + template[2] if template else name))


#: The folders whose links start a unit: the target's own, and the ones that start the target and its timers at login.
WANTS = ("pronis.target.wants", "default.target.wants", "timers.target.wants", "graphical-session.target.wants")


def _old_unit(name: str) -> bool:
    return name.startswith("hai-") or name == "hai.target"


def _wants_names(folder: Path, units: Path) -> None:
    """A wants link `hai-x.service` takes the name `pronis-x.service` once that unit (or its template) is linked.

    systemd takes the unit from the link's own name, so a link renamed before its new unit exists starts nothing at
    the next boot; it keeps its old name, which the hai alias still answers, and the next run renames it."""
    for link in sorted(folder.iterdir()):
        if not _old_unit(link.name):
            continue
        name = "pronis" + link.name.removeprefix("hai")
        new = folder / name
        if os.path.lexists(new):
            # the same unit twice: the old link goes when its name is an alias of the new one
            if os.path.realpath(link) == os.path.realpath(new) or (
                    os.path.exists(units / link.name) and os.path.realpath(units / link.name) == os.path.realpath(units / name)):
                link.unlink()
        elif _unit_ready(units, name):
            os.rename(link, new)


def _new_name(name: str) -> str:
    return "pronis" + name.removeprefix("hai")


def _own_link(link: Path) -> bool:
    """A symlink this repo made: an old unit name (or drop-in folder) aiming at its own file or its pronis twin.

    A real file or folder, or a link to anything else, is a person's and never listed. A link naming a file of the
    same name that still exists is a unit someone else (an addon not renamed yet) still supplies, so it stays."""
    if not link.is_symlink() or not (link.name.startswith(("hai-", "hai.")) or link.name == "hai"):
        return False
    target = os.readlink(link)
    base = os.path.basename(target.rstrip("/"))
    template = re.sub(r"@[^.]+\.", "@.", link.name)  # `hai-bridge@signal.service` links to the template's file
    if base in (_new_name(link.name), _new_name(template)):
        return True
    return base in (link.name, template) and not link.exists()


#: An old unit name in a line of a person's unit file or drop-in (`After=hai-surface.service`).
_OLD_UNIT_REF = re.compile(r"(?<![\w.@-])(hai(?:-[A-Za-z0-9_@-]+)?\.(?:service|socket|timer|target|path))\b")


def named_by_person(home: Path | None = None) -> dict[str, Path]:
    """Each old unit name a unit in the units folder still names outside a comment, with the first such file: a person's
    own unit or drop-in in a real folder, or a linked unit of an addon still at its old pin (setup moves the pins after
    this step). Removing that alias would drop their ordering, or their `Requires=`, silently."""
    units = user_units(home)
    if not units.is_dir():
        return {}
    files = [p for p in units.iterdir() if p.is_file() and not _own_link(p)]
    files += [f for d in units.glob("*.d") if d.is_dir() and not d.is_symlink()
              for f in d.glob("*.conf") if f.is_file() and not f.is_symlink()]
    found: dict[str, Path] = {}
    for f in sorted(files):
        try:
            lines = f.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for line in lines:
            if not line.lstrip().startswith(("#", ";")):
                for name in _OLD_UNIT_REF.findall(line):
                    found.setdefault(name, f)
    return found


def old_links(home: Path | None = None) -> list[Path]:
    """The old-name links in the user units folder (aliases, drop-in folders) and in its wants folders; an alias a
    person's own file still names stays (`named_by_person`)."""
    units = user_units(home)
    if not units.is_dir():
        return []
    named = named_by_person(home)
    found = []
    for link in sorted(units.iterdir()):
        if link.name in named or not _own_link(link):
            continue
        # boot/install.sh turns proven schedule links into relative aliases.
        # Do not undo its decision to keep a private link with a matching basename.
        if link.name in {"hai-scheduler.timer", "hai-scheduler.service", "hai-observe.timer", "hai-observe.service"}:
            if os.readlink(link) != _new_name(link.name):
                continue
        found.append(link)
    for folder in sorted(units.glob("*.wants")):
        if folder.is_dir() and not folder.is_symlink() and not folder.name.startswith("hai"):
            found += [p for p in sorted(folder.iterdir()) if _own_link(p) and os.path.lexists(folder / _new_name(p.name))]
    return found


def remove_old_links(home: Path | None = None, dry_run: bool = False) -> list[str]:
    """Remove the old unit-name links the rename left (`hai-x.service`, `hai.target`, `hai-x.service.d`, the old
    wants entries); each is a relative or dangling link of ours, and systemd read an absolute one as a second unit."""
    units = user_units(home)
    say: list[str] = []
    for link in old_links(home):
        if not dry_run:
            link.unlink()
        say.append(f"{'would remove' if dry_run else 'removed'} the old link {link.parent.name}/{link.name}")
    for name, path in sorted(named_by_person(home).items()):
        if not _own_link(units / name):
            continue
        if path.is_symlink():
            say.append(f"kept the old link {name}: the linked unit {path.name} still names it (its addon has not "
                       "moved to its new pin yet); a later setup run removes the link")
        else:
            say.append(f"kept the old link {name}: {path} names it; change it there to {_new_name(name)}, then the "
                       "next setup run removes the link")
    for folder in sorted(units.glob("hai*.wants")) if units.is_dir() else []:
        # the old wants folder: only when it is empty after the links above; a real file in it is a person's
        if folder.is_dir() and not folder.is_symlink() and not dry_run:
            for p in sorted(folder.iterdir()):
                if _own_link(p) and os.path.lexists(units / "pronis.target.wants" / _new_name(p.name)):
                    p.unlink()
                    say.append(f"removed the old link {folder.name}/{p.name}")
            if not any(folder.iterdir()):
                folder.rmdir()
                say.append(f"removed the empty folder {folder.name}")
    return say


def wants_waiting(home: Path | None = None) -> list[Path]:
    """The old-name links in the wants folders: renamed when a run finds their new unit linked."""
    units = user_units(home)
    return [link for name in ("hai.target.wants", *WANTS) if (folder := units / name).is_dir() and not folder.is_symlink()
            for link in sorted(folder.iterdir()) if _old_unit(link.name)]


def move_dropins(home: Path | None = None, dry_run: bool = False) -> tuple[list[str], bool]:
    """Move the old-named folders whose unit link exists under the new name; the report and whether any moved."""
    units = user_units(home)
    say: list[str] = []
    moved = False
    for old, new in dropin_folders(home):
        unit = _unit_of(new.name)
        if not _unit_ready(units, unit):
            say.append(f"{old}: waits for {unit}, which setup has not linked yet")
            continue
        if dry_run:
            say.append(f"would move {old} to {new.name}")
            continue
        if not os.path.lexists(new):
            os.rename(old, new)
            empty = True
        else:
            empty = _merge(old, new, say)
            if empty:
                old.rmdir()
        moved = True
        say.append(f"moved {old} to {new.name}" if empty else f"merged {old} into {new.name}")
    if units.is_dir() and (gone := remove_old_links(home, dry_run)):
        moved = True
        say += gone
    for wants in (units / name for name in WANTS):  # every run: a link whose unit was not linked last time may be now
        if not wants.is_dir() or dry_run:
            continue
        before = sorted(p.name for p in wants.iterdir())
        _wants_names(wants, units)
        if before != sorted(p.name for p in wants.iterdir()):
            moved = True
            say.append(f"{wants.name}: links took their pronis names")
    return say, moved


# --- 3. sharing.json ----------------------------------------------------------------------------

def _plain_category(value: str) -> str:
    return "/".join(part.removeprefix("hai-") if part.removeprefix("hai-") in KIT_PACKAGES and part.startswith("hai-")
                    else part for part in value.split("/"))


def _page_lists(node: object):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "pages" and isinstance(value, list):
                yield value
            else:
                yield from _page_lists(value)
    elif isinstance(node, list):
        for value in node:
            yield from _page_lists(value)


def rewrite_sharing(text: str) -> tuple[str, list[str]]:
    """The file's text with each old category in a `pages` list renamed; the other bytes stay."""
    old = sorted({v for lst in _page_lists(json.loads(text)) for v in lst
                  if isinstance(v, str) and _plain_category(v) != v})
    for category in old:
        text = text.replace(json.dumps(category), json.dumps(_plain_category(category)))
    return text, old


def sharing_file(home: Path | None = None) -> Path:
    return config_dir(home) / "sharing.json"


def _sharing_plan(home: Path | None) -> tuple[Path, str, list[str]] | None:
    path = sharing_file(home)
    try:
        text, old = rewrite_sharing(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return (path, text, old) if old else None


# --- 4. checkout paths in the engine config -----------------------------------------------------

_STRING = re.compile(r'("[^"\n]*"|\'[^\'\n]*\')')


def _plain_checkout(part: str) -> str | None:
    if part == "hai-os":
        return "pronis"
    if part == "EvolveJarvis":
        return "engine"
    return part.removeprefix("hai-") if part.startswith("hai-") and part.removeprefix("hai-") in CHECKOUTS else None


def paths_row(text: str) -> tuple[str, list[str]]:
    """A path through an old checkout folder name takes the new one, only when the new path exists on this box.

    The config is shared between the owner's boxes by Syncthing: a box that has not renamed its folders yet reads
    the new path only after its own setup, so the old names stay as links (rename_folders) until F7b."""
    changed: list[str] = []

    def fix(match: re.Match) -> str:
        quote, value = match[0][0], match[0][1:-1]
        if "/" not in value:
            return match[0]
        parts = value.split("/")
        plain = [_plain_checkout(p) for p in parts]
        last = max((i for i, p in enumerate(plain) if p), default=None)
        if last is None:
            return match[0]
        new = [p or old for p, old in zip(plain, parts)]
        if not Path("/".join(new[:last + 1])).expanduser().exists():
            return match[0]
        changed.extend(old for p, old in zip(plain, parts) if p)
        parts = new
        return quote + "/".join(parts) + quote

    return _STRING.sub(fix, text), changed


def paths_card(changed: list[str]) -> str:
    return f"paths through the old checkout folder names ({', '.join(sorted(set(changed)))}) take the new ones"


# --- the step -----------------------------------------------------------------------------------

def pending(home: Path | None = None) -> list[str]:
    """The card lines: what a run would change on this box, one line per kind, naming files and keys only."""
    lines = []
    env = _env_plan(home)
    if env:
        lines.append(f"{len(env)} of this box's settings files ({', '.join(sorted({k for *_, ks, _u in env for k in ks})[:3])} ...) "
                     "name HAI_ variables; Run setup gives each its PRONIS_ name, every other line kept")
    folders = dropin_folders(home)
    if folders:
        lines.append(f"{len(folders)} systemd drop-in folders ({', '.join(o.name for o, _ in folders[:3])} ...) take the pronis "
                     "name")
    links = wants_waiting(home)
    if links:
        lines.append(f"{len(links)} units started at login ({', '.join(p.name for p in links[:3])} ...) take the pronis name once "
                     "their unit is linked; one whose addon has not updated yet keeps its name until it has")
    links = old_links(home)
    if links:
        lines.append(f"{len(links)} old-name unit links ({', '.join(p.name for p in links[:3])} ...) are removed; each is a link setup "
                     "made, never a file a person wrote")
    if _sharing_plan(home):
        lines.append(f"{sharing_file(home)}: the lent pages take the kit's plain package names")
    return lines


def run(home: Path | None = None, dry_run: bool = False,
        reload: Callable[[], object] | None = None) -> list[str]:
    """Rewrite what `pending` names. One line per file or folder; no value is ever printed."""
    say: list[str] = []
    reload_needed = False
    for path, text, keys, unit in _env_plan(home):
        if dry_run:
            say.append(f"would change {len(keys)} HAI_ key(s) in {path}")
            continue
        write(path, text)
        reload_needed = reload_needed or unit
        say.append(f"changed {len(keys)} HAI_ key(s) in {path} ({', '.join(sorted(set(keys)))})")
    moved, did = move_dropins(home, dry_run)
    say += moved
    sharing = _sharing_plan(home)
    if sharing:
        path, text, old = sharing
        if dry_run:
            say.append(f"would rename {len(old)} lent page categories in {path}")
        else:
            json.loads(text)  # a rewrite that no longer parses is never written
            write(path, text)
            say.append(f"renamed {len(old)} lent page categories in {path}")
    if (reload_needed or did) and not dry_run:
        (reload or _daemon_reload)()
    return say


def _daemon_reload() -> None:
    try:
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False, timeout=60, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass  # no user manager here (a build, a container): nothing is loaded to refresh
