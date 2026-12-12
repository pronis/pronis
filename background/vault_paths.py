"""Where the owner's vault is, read from the box and never named in a tracked file.

The public copy of this code has the real path rewritten to a placeholder, so a path
written here would deny or read the wrong folder on the owner's own box. The one reader,
in this order:

1. `PRONIS_VAULT`, the variable `observe.py` and the notes reader already used;
2. `private = "..."` at the top of `~/.config/pronis/vaults.toml` (`PRONIS_VAULTS_FILE`
   overrides the file, as in hai-research), the file that already lists the owner's other vaults;
3. `~/Documents/vault`.

`denied()` is what an unattended agent must never read: those, plus every `[vaults]` entry and
the `denied = [...]` list of the same file (vaults that are never offered to a tool), plus every
vault Obsidian has registered on this box (`OBSIDIAN_JSON`: native, Flatpak or Snap;
`PRONIS_OBSIDIAN_JSON` overrides them), so a box whose config names no vault still denies its own. Read on
every call, so a guard sees the setting as it is now.

hai-surface and `propose-change.py` cannot import this and carry a copy of `private()`.
"""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402

DEFAULT = "~/Documents/vault"


def _path() -> Path:
    return Path(pronis_env("PRONIS_VAULTS_FILE") or str(pronis_home("config") / "vaults.toml")).expanduser()


def _file() -> dict:
    try:
        return tomllib.loads(_path().read_text(encoding="utf-8"))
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
    for name in [pronis_env("PRONIS_OBSIDIAN_JSON")] if pronis_env("PRONIS_OBSIDIAN_JSON") else OBSIDIAN_JSON:
        try:
            vaults = json.loads(Path(name).expanduser().read_text(encoding="utf-8")).get("vaults") or {}
        except (FileNotFoundError, json.JSONDecodeError, AttributeError):
            continue
        found += [v["path"] for v in vaults.values() if isinstance(v, dict) and isinstance(v.get("path"), str)]
    return found


def private() -> Path:
    named = pronis_env("PRONIS_VAULT") or _file().get("private") or DEFAULT
    return Path(named).expanduser()


def denied() -> list[Path]:
    cfg = _file()
    listed = [*(cfg.get("vaults") or {}).values(), *(cfg.get("denied") or []), *_obsidian()]
    return [private(), *(Path(p).expanduser() for p in listed if isinstance(p, str) and p.strip())]


def detect() -> str:
    """Name the private vault in vaults.toml on a box where nothing names it yet (install.sh).

    The pick is the one vault Obsidian has registered that holds an `AGENTS.md`, the file the
    doctor requires; with none or several it writes nothing and says how to name it by hand.
    Returns the line to print, "" when there is nothing to say."""
    if pronis_env("PRONIS_VAULT") or _file().get("private"):
        return ""
    if (Path(DEFAULT).expanduser() / "AGENTS.md").is_file():
        return ""
    ready = list(dict.fromkeys(p for p in _obsidian() if (Path(p).expanduser() / "AGENTS.md").is_file()))
    path = _path()
    if len(ready) != 1:
        found = f"several Obsidian vaults hold an AGENTS.md ({', '.join(ready)})" if ready else "no Obsidian vault with an AGENTS.md found"
        return f"vault: {found}; name yours with private = \"<path>\" at the top of {path}"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    # A top-level key must come before the file's first [table].
    text = f"private = {json.dumps(ready[0])}\n" + old
    tomllib.loads(text)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return f"vault: {ready[0]}, the Obsidian vault holding an AGENTS.md, written to {path} as the private vault"


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["detect"]:
        sys.exit("usage: vault_paths.py detect")
    said = detect()
    if said:
        print(said)
