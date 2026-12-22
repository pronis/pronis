"""What takes the space on this computer, and the few caches it is safe to clean.

    python machine/system/space.py --json         the largest known folders, biggest first
    python machine/system/space.py --clean uv     one cache, by its own tool

Only a cache whose own tool empties it can be cleaned from here, and only when a person asks
(the cockpit's Clean takes two presses). Everything else is listed with what it is, since a
folder of worktrees or models holds work or downloads someone chose to keep.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

#: A folder smaller than this is not where the space went.
LEAST_BYTES = 10**9
DU_TIMEOUT_S = 120
CLEAN_TIMEOUT_S = 900
#: For asking git about every working copy together; one not reached says git cannot tell. With
#: `du` and Docker's 30 seconds it stays under the 3 minutes the cockpit waits for a scan.
GIT_TIMEOUT_S = 15


@dataclass(frozen=True)
class Cache:
    id: str
    folder: str
    what: str
    #: The tool's own command; nothing here ever deletes a file itself.
    argv: tuple[str, ...]
    says: str


CACHES = (
    Cache("uv", "~/.cache/uv", "Python packages uv downloaded",
          ("uv", "cache", "prune"), "Removes the packages no longer in use; uv downloads one again when needed."),
    Cache("npm", "~/.npm/_cacache", "JavaScript packages npm downloaded",
          ("npm", "cache", "clean", "--force"), "Empties the cache; npm downloads a package again when needed."),
)
DOCKER = Cache("docker", "", "Docker images",
               ("docker", "image", "prune", "--all", "--force"),
               "Removes every image no container uses. One built on this computer has to be built again.")
DOCKER_BUILD = Cache("docker-build", "", "What Docker kept from building images, to build them faster next time",
                     ("docker", "builder", "prune", "--force"),
                     "Removes what no image build uses now; the next build of an image takes longer.")

#: What a folder is, where its name does not say. A folder not here is listed all the same.
KNOWN = {
    "~/.cache/pronis": "What this system downloaded and built for itself",
    "~/.cache/pronis-routing": "AI models kept for comparing which one fits which task",
    "~/.cache/huggingface": "AI models downloaded from Hugging Face",
    "~/.cache/worktrees": "Smaller working copies of code, with work that may not be saved elsewhere",
    "~/.cache/ms-playwright": "Browsers for automated checks; Playwright downloads them again",
    "~/.local/share/Trash": "The trash",
    "~/.local/share/docker": "Docker's own files",
    "~/.ollama": "AI models downloaded by Ollama",
    "~/Downloads": "Downloads",
    "~/Documents/models": "AI models",
    "~/.local/share/pronis/context": "Every request to an AI model with its answer, and app updates kept for guests",
    "~/.local/state/pronis/coder": "Past runs of the coding lane, each with its copy of the code",
    "~/.config/Claude": "The Claude desktop app and its virtual machine",
    "~/.android/avd": "Simulated phones for testing apps",
    "~/.thunderbird": "Mail kept by Thunderbird",
    "~/.claude": "Claude Code, with its past conversations",
    "~/.steam": "Steam itself, without its games",
}
#: Places outside the home folder that grow; what only the system may read is measured short.
OUTSIDE = {
    "/tmp": "Temporary files, coding agents' scratch folders among them",
    "/var/tmp": "Temporary files kept over a restart",
    "/var/log": "System logs",
    "/var/lib/systemd/coredump": "Memory saved from programs that crashed",
    "/var/lib/snapd": "Snap apps and their older versions",
    "/var/lib/flatpak": "Flatpak apps",
}
#: Each folder in these gets a row of its own, and the folder itself one for what is left, the
#: folders too small for a row included.
OPENED = ("~", "~/.cache", "~/.cache/worktrees", "~/.config", "~/.local", "~/.local/share",
          "~/.local/state", "~/Documents", "~/.steam/steam/steamapps/common")
WORKTREES = "~/.cache/worktrees"
#: Every scan's sizes by day, so the next one can say what grew.
HISTORY = "~/.local/state/pronis/space.json"
HISTORY_DAYS = 30
GREW_DAYS = 7


def place(name: str) -> Path:
    """The real folder behind a name: the home folder or a cache can be a link to another place."""
    return Path(name).expanduser().resolve()


def children(folder: Path) -> list[Path]:
    """What is in a folder. A name that is not UTF-8 makes `du` refuse the whole list, and one with
    a line break splits its answer, so those are left out and count in the folder around them."""
    try:
        return [p for p in folder.iterdir() if "\n" not in p.name and os.fsencode(p.name).decode(errors="ignore") == p.name]
    except OSError:  # gone, or not ours to read: `du` still says what it can of the folder itself
        return []


def devices(paths: set[Path]) -> dict[Path, int]:
    """The device each real folder is on; a link, or a folder gone since it was listed, is left out."""
    found = {}
    for path in paths:
        try:
            info = path.lstat()
        except OSError:
            continue
        if stat.S_ISDIR(info.st_mode):
            found[path] = info.st_dev
    return found


def disk_size(path: Path) -> int | None:
    try:
        return shutil.disk_usage(path).total
    except OSError:
        return None


def sizes(folders: list[Path]) -> dict[Path, int]:
    """Bytes on disk per folder, by one idle-priority `du`, so the scan never makes a busy
    computer slower. Out of time, the folder it was in and those after it are left out. `du`
    counts a file once, so a folder given after one inside it is measured without that one."""
    if not folders:
        return {}
    argv = ["nice", "-n", "19", "du", "-s", "-x", "-B1", "--", *map(str, folders)]
    if shutil.which("ionice"):
        argv = ["ionice", "-c", "3", *argv]
    try:
        # An unreadable file inside makes du exit 1 and still print the total.
        out = subprocess.run(argv, capture_output=True, timeout=DU_TIMEOUT_S).stdout
    except subprocess.TimeoutExpired as late:
        out = late.stdout or b""
    found = {}
    # Split on "\n" alone: reading it as text would also break a name at a carriage return and its like.
    for line in out.decode(errors="replace").split("\n"):
        size, _, name = line.partition("\t")
        if size.isdigit():
            found[Path(name)] = int(size)
    return found


def docker() -> list[dict]:
    """What Docker's images and its build cache take, each with how much of it nothing uses;
    none without Docker."""
    try:
        done = subprocess.run(["docker", "system", "df", "--format", "{{json .}}"],
                              capture_output=True, text=True, timeout=30)
        kinds = {kind.get("Type"): kind for kind in map(json.loads, done.stdout.splitlines())}
    except (OSError, subprocess.TimeoutExpired, ValueError, AttributeError):
        return []
    found = []
    for type_, name, cache in (("Images", "Docker", DOCKER), ("Build Cache", "Docker build cache", DOCKER_BUILD)):
        try:
            size = parse_size(kinds[type_]["Size"])
            free = parse_size(kinds[type_]["Reclaimable"].split(" ")[0])
        except (KeyError, ValueError, AttributeError):
            continue
        found.append(row(cache.id, name, size, cache.what, cache, frees=free))
    return found


def parse_size(text: str) -> int:
    """Docker's own `29.3GB`."""
    for unit, scale in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6), ("kB", 1e3), ("B", 1)):
        if text.endswith(unit):
            return int(float(text[: -len(unit)]) * scale)
    raise ValueError(f"not a size: {text!r}")


def row(id_: str, name: str, size: int, what: str, cache: Cache | None = None,
        frees: int | None = None) -> dict:
    return {"id": id_, "name": name, "bytes": size, "what": what, "frees": frees,
            "clean": {"says": cache.says, "command": " ".join(cache.argv)} if cache else None}


def shown_name(folder: Path) -> str:
    home = place("~")
    if folder == home:
        return "~"
    return f"~/{folder.relative_to(home)}" if folder.is_relative_to(home) else str(folder)


def is_saved(worktree: Path, until: float) -> bool | None:
    """Whether a working copy has no uncommitted change and no commit missing from its remote;
    None when git cannot say by `until`, a time.monotonic(). A worktree's other branches and its
    stashes stay in the repository it came from; a clone of its own takes them along."""
    commits = ["HEAD"]
    if (worktree / ".git").is_dir():
        commits += ["--branches", "--glob=refs/stas[h]"]  # without a wildcard git looks below it
    # A copy's own settings can name programs for git to run: no fsmonitor, and `rev-list`, which
    # unlike `log` checks no signature.
    git = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(worktree)]
    try:
        asked = [subprocess.run([*git, *rest], capture_output=True, text=True,
                                timeout=max(0, until - time.monotonic()))
                 for rest in (("status", "--porcelain", "--untracked-files=normal"),
                              ("rev-list", "-n1", *commits, "--not", "--remotes"))]
    except (OSError, subprocess.TimeoutExpired):
        return None
    if any(done.returncode for done in asked):
        return None
    return not any(done.stdout.strip() for done in asked)


def held_open(devices: set[int]) -> list[dict]:
    """Deleted files a running program still holds: no folder shows them, and their space comes
    back when the program closes them. A file several programs hold counts once, for the oldest.
    Another user's programs cannot be read."""
    held: dict[tuple[str, str], int] = {}
    seen: set[tuple[int, int]] = set()
    for fd in sorted(Path("/proc").glob("[0-9]*/fd/*"), key=lambda fd: int(fd.parts[2])):
        try:
            info = fd.stat()
            if info.st_nlink or info.st_dev not in devices or not stat.S_ISREG(info.st_mode):
                continue
            who = (fd.parts[2], (fd.parents[1] / "comm").read_text().strip())
        except OSError:
            continue
        if (info.st_dev, info.st_ino) not in seen:
            seen.add((info.st_dev, info.st_ino))
            held[who] = held.get(who, 0) + info.st_blocks * 512
    return [row(f"held:{pid}", f"{program} (process {pid})", size,
                "Deleted files this program still holds open; the space comes back when it closes")
            for (pid, program), size in held.items() if size >= LEAST_BYTES]


def fold(sizes: dict[Path, int]) -> dict[Path, int]:
    """The rows: a folder too small for one counts in the nearest folder around it that was
    measured, or many of them would go unseen."""
    rows = dict(sizes)
    for folder in sorted(sizes, key=lambda p: -len(p.parts)):
        around = next((p for p in folder.parents if p in rows), None)
        if around and rows[folder] < LEAST_BYTES:
            rows[around] += rows.pop(folder)
    return rows


def growth(measured: dict[str, int], today: str) -> tuple[dict[str, int], str | None]:
    """How much each row changed since the oldest scan of the last week, and that scan's day.
    Keeps today's sizes for the next one, with those of an earlier scan today for the folders
    this one had no time for."""
    file = Path(HISTORY).expanduser()
    try:
        days = json.loads(file.read_text())
        if not isinstance(days, dict) or not all(isinstance(day, dict) for day in days.values()):
            raise ValueError("not a table of days")
    except FileNotFoundError:
        days = {}
    except (OSError, ValueError) as exc:
        print(f"{HISTORY} cannot be read, so nothing is compared: {exc}", file=sys.stderr)
        return {}, None
    oldest = (date.fromisoformat(today) - timedelta(days=GREW_DAYS)).isoformat()
    since = min((day for day in days if oldest <= day < today), default=None)
    kept = {day: days[day] for day in sorted(days)[-HISTORY_DAYS:]}
    fresh = file.with_suffix(f".{os.getpid()}.tmp")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        fresh.write_text(json.dumps({**kept, today: {**days.get(today, {}), **measured}}))
        fresh.replace(file)
    except OSError as exc:  # a full disk is when this runs: the list matters more
        print(f"{HISTORY} is not written: {exc}", file=sys.stderr)
        with contextlib.suppress(OSError):
            fresh.unlink()
    before = days[since] if since else {}
    now = fold({Path(name): size for name, size in measured.items()})
    # The earlier day in today's rows, so both sides of each number hold the same folders.
    was = dict.fromkeys(now, 0)
    for folder, size in ((Path(name), size) for name, size in before.items()):
        if around := next((p for p in (folder, *folder.parents) if p in now), None):
            was[around] += size
    return {str(p): size - was[p] for p, size in now.items() if str(p) in before}, since


def scan() -> dict:
    home = place("~")
    caches = {place(cache.folder): cache for cache in CACHES}
    known = {place(name): what for name, what in {**KNOWN, **OUTSIDE}.items()}
    opened = {place(name) for name in OPENED}
    games, worktrees = place("~/.steam/steam/steamapps/common"), place(WORKTREES)
    found = devices({home, *caches, *known, *opened, *(c for o in opened for c in children(o))})
    # Parts of one btrfs disk have a device number each, and the same total size.
    folders = {p for p, device in found.items() if device == found[home] or disk_size(p) == disk_size(home)}
    rows = held_open({found[p] for p in folders})
    # The deepest first, so each folder is measured without those inside it that have a row. The
    # places outside home share no folder with it, so a second `du` measures them meanwhile: after
    # home in one `du`, a home too large to walk in time left them out.
    deepest = sorted(folders, key=lambda p: (-len(p.parts), p))
    with ThreadPoolExecutor(2) as pool:
        inside, outside = pool.map(sizes, ([p for p in deepest if p.is_relative_to(home)],
                                           [p for p in deepest if not p.is_relative_to(home)]))
    measured = {**inside, **outside}
    grew, since = growth({shown_name(p): size for p, size in measured.items()}, date.today().isoformat())
    git_until = time.monotonic() + GIT_TIMEOUT_S
    for folder, size in fold(measured).items():
        if size < LEAST_BYTES:
            continue
        name = shown_name(folder)
        cache = caches.get(folder)
        usable = cache if cache and shutil.which(cache.argv[0]) else None
        what = cache.what if cache else known.get(folder, "Not a known folder: look before you delete")
        if folder == home:
            what = "Everything else in your home folder"
        elif folder in opened and folder not in known:
            what = "Everything else in this folder, smaller folders together"
        elif folder.parent == games:
            what = "A Steam game or tool; uninstall it in Steam"
        elif folder.parent == worktrees:
            what = {True: "A working copy of code; its work is committed and pushed, files git ignores not checked",
                    False: "A working copy of code, with work that is NOT saved elsewhere",
                    None: "A working copy of code; git cannot say whether its work is saved"}[is_saved(folder, git_until)]
        rows.append({**row(cache.id if cache else name, name, size, what, usable),
                     "grew": grew.get(name)})
    rows += [found for found in docker() if found["bytes"] >= LEAST_BYTES]
    disk = shutil.disk_usage(home)
    return {"at": time.time(), "free": disk.free, "total": disk.total, "since": since,
            "folders": sorted(rows, key=lambda r: -r["bytes"]),
            "unmeasured": [shown_name(folder) for folder in sorted(folders - measured.keys())],
            "other_disks": [shown_name(folder) for folder in sorted(found.keys() - folders)]}


def clean(id_: str) -> dict:
    """Runs one cache's own cleaning command, and measures what came free."""
    cache = next((c for c in (*CACHES, DOCKER, DOCKER_BUILD) if c.id == id_), None)
    if cache is None:
        return {"error": f"{id_!r} is not a cache this can clean"}
    before = shutil.disk_usage(Path.home()).free
    try:
        done = subprocess.run(cache.argv, capture_output=True, text=True, timeout=CLEAN_TIMEOUT_S,
                              stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return {"error": f"{cache.argv[0]} is not installed"}
    except subprocess.TimeoutExpired:
        return {"error": f"{' '.join(cache.argv)} did not finish in {CLEAN_TIMEOUT_S // 60} minutes"}
    if done.returncode:
        return {"error": (done.stderr.strip() or f"exit {done.returncode}")[-300:]}
    return {"cleaned": id_, "freed": max(0, shutil.disk_usage(Path.home()).free - before)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--clean", metavar="ID", help="clean one cache: uv, npm, docker or docker-build")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    # A service's PATH is the system's; uv and npm are often in the person's own.
    os.environ["PATH"] = f"{Path.home()}/.local/bin:{os.environ.get('PATH', '')}"
    answer = clean(args.clean) if args.clean else scan()
    if args.json:
        print(json.dumps(answer))
    elif args.clean:
        print(answer.get("error") or f"{answer['freed'] / 1e9:.1f} GB freed")
    else:
        print(f"{answer['free'] / 1e9:.0f} GB free of {answer['total'] / 1e9:.0f} GB")
        for r in answer["folders"]:
            mark = f"  (clean: {r['clean']['command']})" if r["clean"] else ""
            grew = r.get("grew") or 0
            more = f"  ({grew / 1e9:+.1f} GB since {answer['since']})" if abs(grew) >= 10**8 else ""
            print(f"{r['bytes'] / 1e9:8.1f} GB  {r['name']}  {r['what']}{more}{mark}")
        for name in answer["unmeasured"]:
            print(f"       ?     {name}  not measured in {DU_TIMEOUT_S} seconds")
        for name in answer["other_disks"]:
            print(f"       -     {name}  not on this disk, so it takes nothing from it")
    return 1 if "error" in answer else 0


if __name__ == "__main__":
    sys.exit(main())
