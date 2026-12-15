"""What takes the space on this computer, and the few caches it is safe to clean.

    python machine/system/space.py --json         the largest known folders, biggest first
    python machine/system/space.py --clean uv     one cache, by its own tool

Only a cache whose own tool empties it can be cleaned from here, and only when a person asks
(the cockpit's Clean takes two presses). Everything else is listed with what it is, since a
folder of worktrees or models holds work or downloads someone chose to keep.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

#: A folder smaller than this is not where the space went.
LEAST_BYTES = 500 * 10**6
DU_TIMEOUT_S = 120
CLEAN_TIMEOUT_S = 900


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

#: What a folder is, where its name does not say. A folder not here is listed all the same.
KNOWN = {
    "~/.cache/pronis": "What this system downloaded and built for itself",
    "~/.cache/pronis-routing": "AI models kept for comparing which one fits which task",
    "~/.cache/huggingface": "AI models downloaded from Hugging Face",
    "~/.cache/worktrees": "Working copies of code, with work that may not be saved elsewhere",
    "~/.cache/ms-playwright": "Browsers for automated checks; Playwright downloads them again",
    "~/.local/share/Trash": "The trash",
    "~/.local/share/docker": "Docker's own files",
    "~/.ollama": "AI models downloaded by Ollama",
    "~/Downloads": "Downloads",
    "~/Documents/models": "AI models",
}


def sizes(folders: list[Path]) -> dict[Path, int]:
    """Bytes on disk per folder, by one idle-priority `du`, so the scan never makes a busy
    computer slower. Out of time, the folder it was in and those after it are left out."""
    if not folders:
        return {}
    argv = ["nice", "-n", "19", "du", "-s", "-x", "-B1", "--", *map(str, folders)]
    if shutil.which("ionice"):
        argv = ["ionice", "-c", "3", *argv]
    try:
        # An unreadable file inside makes du exit 1 and still print the total.
        out = subprocess.run(argv, capture_output=True, text=True, timeout=DU_TIMEOUT_S).stdout
    except subprocess.TimeoutExpired as late:
        out = (late.stdout or b"").decode(errors="replace")
    found = {}
    for line in out.splitlines():
        size, _, name = line.partition("\t")
        if size.isdigit():
            found[Path(name)] = int(size)
    return found


def docker() -> dict | None:
    """What Docker's images take and how much no container uses; None without Docker."""
    try:
        done = subprocess.run(["docker", "system", "df", "--format", "{{json .}}"],
                              capture_output=True, text=True, timeout=30)
        rows = [json.loads(line) for line in done.stdout.splitlines()]
        images = next(row for row in rows if row.get("Type") == "Images")
        size, free = parse_size(images["Size"]), parse_size(images["Reclaimable"].split(" ")[0])
    except (OSError, subprocess.TimeoutExpired, ValueError, StopIteration, KeyError):
        return None
    return row(DOCKER.id, "Docker", size, DOCKER.what, DOCKER, frees=free)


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


def scan() -> dict:
    home = Path.home()
    caches = {Path(cache.folder).expanduser(): cache for cache in CACHES}
    known = {Path(name).expanduser(): what for name, what in KNOWN.items()}
    cache_root = home / ".cache"
    inside = [p for p in cache_root.iterdir() if p.is_dir()] if cache_root.is_dir() else []
    folders = {p for p in (*caches, *known, *inside) if p.is_dir() and not p.is_symlink()}
    rows = []
    measured = sizes(sorted(folders))
    for folder, size in measured.items():
        if size < LEAST_BYTES:
            continue
        name = f"~/{folder.relative_to(home)}"
        cache = caches.get(folder)
        usable = cache if cache and shutil.which(cache.argv[0]) else None
        what = cache.what if cache else known.get(folder, "Not a known folder: look before you delete")
        rows.append(row(cache.id if cache else name, name, size, what, usable))
    if (images := docker()) and images["bytes"] >= LEAST_BYTES:
        rows.append(images)
    disk = shutil.disk_usage(home)
    return {"at": time.time(), "free": disk.free, "total": disk.total,
            "folders": sorted(rows, key=lambda r: -r["bytes"]),
            "unmeasured": [f"~/{folder.relative_to(home)}" for folder in sorted(folders - measured.keys())]}


def clean(id_: str) -> dict:
    """Runs one cache's own cleaning command, and measures what came free."""
    cache = next((c for c in (*CACHES, DOCKER) if c.id == id_), None)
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
    parser.add_argument("--clean", metavar="ID", help="clean one cache: uv, npm or docker")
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
            print(f"{r['bytes'] / 1e9:8.1f} GB  {r['name']}  {r['what']}{mark}")
        for name in answer["unmeasured"]:
            print(f"       ?     {name}  not measured in {DU_TIMEOUT_S} seconds")
    return 1 if "error" in answer else 0


if __name__ == "__main__":
    sys.exit(main())
