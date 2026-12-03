"""Where the owner's vault is, read from the box and never named in a tracked file.

The public copy of this code has the real path rewritten to a placeholder, so a path
written here would deny or read the wrong folder on the owner's own box. The one reader,
in this order:

1. `HAI_VAULT`, the variable `observe.py` and the notes reader already used;
2. `private = "..."` at the top of `~/.config/hai/vaults.toml` (`HAI_VAULTS_FILE`
   overrides the file, as in hai-research), the file that already lists the owner's other vaults;
3. `~/Documents/vault`.

`denied()` is what an unattended agent must never read: those, plus every `[vaults]` entry and
the `denied = [...]` list of the same file (vaults that are never offered to a tool), plus every
vault Obsidian has registered on this box (`OBSIDIAN_JSON`: native, Flatpak or Snap;
`HAI_OBSIDIAN_JSON` overrides them), so a box whose config names no vault still denies its own. Read on
every call, so a guard sees the setting as it is now.

hai-surface and `propose-change.py` cannot import this and carry a copy of `private()`.
"""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path

DEFAULT = "~/Documents/vault"


def _file() -> dict:
    path = Path(os.environ.get("HAI_VAULTS_FILE") or "~/.config/hai/vaults.toml").expanduser()
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


#: Where Obsidian keeps its vault list: the native install, then the Flatpak and the Snap.
OBSIDIAN_JSON = (
    "~/.config/obsidian/obsidian.json",
    "~/.var/app/md.obsidian.Obsidian/config/obsidian/obsidian.json",
    "~/snap/obsidian/current/.config/obsidian/obsidian.json",
)


def _obsidian() -> list[str]:
    found = []
    for name in [os.environ["HAI_OBSIDIAN_JSON"]] if os.environ.get("HAI_OBSIDIAN_JSON") else OBSIDIAN_JSON:
        try:
            vaults = json.loads(Path(name).expanduser().read_text(encoding="utf-8")).get("vaults") or {}
        except (FileNotFoundError, json.JSONDecodeError, AttributeError):
            continue
        found += [v["path"] for v in vaults.values() if isinstance(v, dict) and isinstance(v.get("path"), str)]
    return found


def private() -> Path:
    named = os.environ.get("HAI_VAULT") or _file().get("private") or DEFAULT
    return Path(named).expanduser()


def denied() -> list[Path]:
    cfg = _file()
    listed = [*(cfg.get("vaults") or {}).values(), *(cfg.get("denied") or []), *_obsidian()]
    return [private(), *(Path(p).expanduser() for p in listed if isinstance(p, str) and p.strip())]
