#!/usr/bin/env python3
"""The addons (marketplace seam): catalogue, manifests, the owner's enabled set, contributions.

An addon is a repo carrying `addon.toml`; `catalogue.toml` lists the supported ones.
The enabled ids live in `~/.config/pronis/addons` (space separated). No file means a fresh
box: the catalogue's `default = true` ids are on. A file, even an empty one, is exactly
what it says. See README.md for the manifest schema.

    machine/addons/addons.py                  # {"addons": [rows]}
    machine/addons/addons.py enable ID        # clones when there is no checkout, validates, then stores; prints the rows
    machine/addons/addons.py disable ID       # stores without ID; prints the rows
    machine/addons/addons.py switch FROM TO   # one atomic swap, only if TO passes every enable check
    machine/addons/addons.py dismiss ID [ID...]  # marks ids addressed (the "new" mark and setup step go); prints the rows
    machine/addons/addons.py contributions    # what the enabled addons add, deterministic JSON
    machine/addons/addons.py clone            # clone every enabled addon that has no checkout (install.sh, apply.sh)
    machine/addons/addons.py apply            # rewrite env file and target drop-in, then link/unlink units
    machine/addons/addons.py inputs           # per unit, the files whose change means it runs stale addon code (git_sync)
    machine/addons/addons.py sync             # clone missing enabled addons, then apply only if something changed (git_sync)
    machine/addons/addons.py seen             # marks the whole catalogue seen (install.sh on a fresh box: nothing is adopted)
    machine/addons/addons.py install-scripts  # the enabled addons' install hooks, one path per line (install.sh runs them)

`~/.config/pronis/addons-addressed` holds the ids the owner has switched or dismissed; the rest are "new".

`PRONIS_ADDONS_CATALOGUE` replaces the catalogue path (and then the box-local `catalogue.local.toml`, `PRONIS_ADDONS_LOCAL_CATALOGUE`, is not read) and `PRONIS_REPOS` the repos root (tests).
Stdlib only; one JSON object on stdout; exit 2 on a refusal, 1 on corrupt state or manifests.
"""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402

ID = re.compile(r"[a-z][a-z-]*")
MODULE = re.compile(r"[a-z_][a-z0-9_.]*")
SLOTS = {"core", "router", "context", "memory", "knowledge", "senses", "connectors", "hands", "surface",
         "voice", "security", "alignment", "background", "knowhow", "owner", "machine"}
TIERS = {"supported", "community"}
#: How far along an addon is, the catalogue's own judgement, shown as a coloured chip on its card.
STABILITY = ("stable", "beta", "experimental")
CORE_API = 1  # bumped when a seam changes incompatibly; an addon built for another number is refused
KEYS = {"id", "core_api", "provides", "name", "description", "slots", "tier", "requires", "panels", "jobs", "engine", "units", "setup",
        "install", "sync", "doctor", "overrides", "surface", "senses", "image", "docs", "pages"}
#: The cockpit library tabs an addon's own pages may join (the Instructions tab is the owner's files).
PAGE_TABS = ("documentation", "how-to")
#: A card picture: a file the page shows in an <img>. No SVG (it can carry script) and a size bound, so one addon cannot bloat the Marketplace.
IMAGE_TYPES = {".png", ".webp", ".jpg", ".jpeg"}
IMAGE_MAX = 150 * 1024


class ManifestError(ValueError):
    """A catalogue or manifest that breaks its schema; the message names the file and key."""


class StateError(ValueError):
    """A corrupt enabled-ids file; never read as empty."""


class Refused(ValueError):
    """An enable or disable the rules turn down."""


# --- locations, read when called -------------------------------------------------------------

def catalogue_path() -> Path:
    return Path(pronis_env("PRONIS_ADDONS_CATALOGUE") or HERE / "catalogue.toml")


def local_catalogue_path() -> Path:
    return Path(pronis_env("PRONIS_ADDONS_LOCAL_CATALOGUE") or pronis_home("config") / "catalogue.local.toml")


def repos_root() -> Path:
    return Path(pronis_env("PRONIS_REPOS") or HERE.parents[1])


def state_path() -> Path:
    return pronis_home("config") / "addons"


def _companions():
    spec = importlib.util.spec_from_file_location("pronis_companions", HERE.parent / "install/companions.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _job_settings(root: Path) -> Path:
    """This box's own job settings, wherever `background/job_files.py` says they are."""
    spec = importlib.util.spec_from_file_location("pronis_job_files", HERE.parents[1] / "background/job_files.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.settings(root / "background/jobs.toml")


def ticked_apps() -> list[str]:
    """The companion ids the owner ticked, read through companions.py so there is one reader."""
    return _companions().chosen()


# --- catalogue and manifests -----------------------------------------------------------------

def load_catalogue(path: Path | None = None) -> dict[str, dict]:
    """The shared catalogue; the default one also takes the box's own `catalogue.local.toml`, so an
    explicit path or PRONIS_ADDONS_CATALOGUE stays a full replacement."""
    out = _read_catalogue(path or catalogue_path())
    if path or pronis_env("PRONIS_ADDONS_CATALOGUE"):
        return out
    local = local_catalogue_path()
    if local.is_file():
        for aid, row in _read_catalogue(local).items():
            if aid in out:
                raise ManifestError(f"{local}: addons.{aid}: id is already in the shared catalogue")
            out[aid] = row
    return out


def _read_catalogue(path: Path) -> dict[str, dict]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ManifestError(f"{path}: {exc}") from exc
    if set(data) - {"addons"}:
        raise ManifestError(f"{path}: unknown key '{sorted(set(data) - {'addons'})[0]}'")
    out = {}
    for aid, row in data.get("addons", {}).items():
        if not ID.fullmatch(aid) or not isinstance(row, dict):
            raise ManifestError(f"{path}: addons.{aid}: bad id or not a table")
        if not {"repo", "commit", "dir", "default"} <= set(row) <= {"repo", "commit", "dir", "default", "adopts",
                                                                     "adopts_apps", "adopts_config", "name",
                                                                     "description", "from_core", "path",
                                                                     "adopts_unless_off", "adopts_all", "art", "stability",
                                                                     "suggests_apps", "includes", "uses", "commands", "warning"}:
            raise ManifestError(f"{path}: addons.{aid}: keys must be repo, commit, dir, default and optionally "
                                "adopts, adopts_apps, adopts_config, name, description, from_core, path, adopts_unless_off, adopts_all, art, stability, suggests_apps, includes, uses, commands, warning")
        if not all(isinstance(row[k], str) for k in ("repo", "commit", "dir")) or not row["repo"] or not row["dir"] \
                or "/" in row["dir"] or row["dir"] in (".", "..") or not isinstance(row["default"], bool):
            raise ManifestError(f"{path}: addons.{aid}: bad value")
        if not all(isinstance(row.get(k, ""), str) for k in ("name", "description")) \
                or not isinstance(row.get("from_core", False), bool):
            raise ManifestError(f"{path}: addons.{aid}: name and description are text, from_core true or false")
        sub = row.get("path")
        if "path" in row and (not isinstance(sub, str) or not sub or Path(sub).is_absolute() or ".." in Path(sub).parts):
            raise ManifestError(f"{path}: addons.{aid}: path must be a relative subfolder of the repo, without ..")
        if sub and row["commit"]:
            raise ManifestError(f"{path}: addons.{aid}: a row with a path follows its core repo and carries no pin "
                                "(commit must be empty)")
        adopts = row.get("adopts", [])
        if not isinstance(adopts, list) or not all(isinstance(j, str) and j for j in adopts):
            raise ManifestError(f"{path}: addons.{aid}: adopts must be a list of job ids")
        apps = row.get("adopts_apps", [])
        if not isinstance(apps, list) or not all(isinstance(a, str) and ID.fullmatch(a) for a in apps):
            raise ManifestError(f"{path}: addons.{aid}: adopts_apps must be a list of companion ids")
        suggests = row.get("suggests_apps", [])
        if not isinstance(suggests, list) or not all(isinstance(a, str) and ID.fullmatch(a) for a in suggests):
            raise ManifestError(f"{path}: addons.{aid}: suggests_apps must be a list of companion ids")
        for k in ("includes", "uses"):
            if not isinstance(row.get(k, []), list) or not all(isinstance(x, str) and x.strip() for x in row.get(k, [])):
                raise ManifestError(f"{path}: addons.{aid}: {k} must be a list of sentences")
        if not isinstance(row.get("warning", ""), str):
            raise ManifestError(f"{path}: addons.{aid}: warning is a sentence")
        for rx in row.get("commands", []):
            try:
                re.compile(rx)
            except (TypeError, re.error) as exc:
                raise ManifestError(f"{path}: addons.{aid}: commands must be a list of regular expressions: {exc}") from exc
        cfg = row.get("adopts_config", {})
        if not isinstance(cfg, dict) or not all(
                isinstance(k, str) and re.fullmatch(r"[a-z][a-z0-9-]*", k) and isinstance(v, list) and v
                and all(isinstance(x, str) and x for x in v) for k, v in cfg.items()):
            raise ManifestError(f"{path}: addons.{aid}: adopts_config maps a file name under ~/.config/pronis "
                                "to the list of words that adopt the addon")
        keep = row.get("adopts_unless_off", ["-"])
        if not isinstance(keep, list) or not keep or not all(isinstance(j, str) and j for j in keep):
            raise ManifestError(f"{path}: addons.{aid}: adopts_unless_off must be a non-empty list of job ids")
        if not isinstance(row.get("adopts_all", False), bool):
            raise ManifestError(f"{path}: addons.{aid}: adopts_all must be true or false")
        if "stability" in row and row["stability"] not in STABILITY:
            raise ManifestError(f"{path}: addons.{aid}: stability must be one of {', '.join(STABILITY)}")
        art = row.get("art")
        if "art" in row and not (isinstance(art, str) and art == Path(art).name and Path(art).suffix.lower() in IMAGE_TYPES
                                 and (path.parent / "art" / art).is_file()
                                 and (path.parent / "art" / art).stat().st_size <= IMAGE_MAX):
            raise ManifestError(f"{path}: addons.{aid}: art must name a png, webp or jpg of at most "
                                f"{IMAGE_MAX // 1024} KB in the art/ folder beside the catalogue")
        out[aid] = {"name": aid, "description": None, "from_core": False, "adopts_unless_off": [], "adopts_all": False, "warning": None,
                    **row, "adopts": adopts, "adopts_apps": apps, "adopts_config": cfg,
                    "suggests_apps": suggests, "includes": row.get("includes", []), "uses": row.get("uses", [])}
    return out


def _rel(base: Path, where: str, key: str, value, *, dir_: bool = False) -> Path:
    """An existing path inside the addon dir; absolute or escaping paths are errors."""
    if not isinstance(value, str) or not value or Path(value).is_absolute():
        raise ManifestError(f"{where}: {key}: must be a relative path")
    p = (base / value).resolve()
    if not p.is_relative_to(base.resolve()):
        raise ManifestError(f"{where}: {key}: '{value}' escapes the addon directory")
    if not (p.is_dir() if dir_ else p.is_file()):
        raise ManifestError(f"{where}: {key}: '{value}' does not exist")
    return p


def _table(data, where: str, key: str, allowed: set[str]) -> dict:
    if not isinstance(data, dict) or set(data) - allowed:
        extra = sorted(set(data) - allowed)[0] if isinstance(data, dict) and set(data) - allowed else ""
        raise ManifestError(f"{where}: {key}{'.' + extra if extra else ''}: unknown key or not a table")
    return data


def _pages(value, addon_dir: Path, where: str) -> list[dict]:
    """`[[pages]]`: the addon's own documentation pages, which the cockpit library lists only while it is enabled."""
    if not isinstance(value, list):
        raise ManifestError(f"{where}: pages: must be a list of tables")
    out = []
    for p in value:
        p = _table(p, where, "pages", {"id", "title", "blurb", "file", "tab", "hub", "panels"})
        if not ID.fullmatch(str(p.get("id"))):
            raise ManifestError(f"{where}: pages: needs an id matching [a-z][a-z-]*")
        key = f"pages.{p['id']}"
        for field in ("title", "blurb"):
            if not isinstance(p.get(field), str) or not p[field].strip():
                raise ManifestError(f"{where}: {key}.{field}: must be a non-empty string")
        file = _rel(addon_dir, where, f"{key}.file", p.get("file"))
        if file.suffix.lower() != ".md":
            raise ManifestError(f"{where}: {key}.file: must be a Markdown file (.md)")
        tab = p.get("tab", "documentation")
        if tab not in PAGE_TABS:
            raise ManifestError(f"{where}: {key}.tab: must be one of {', '.join(PAGE_TABS)}")
        hub = p.get("hub", "")
        if not isinstance(hub, str) or (hub and not ID.fullmatch(hub)):
            raise ManifestError(f"{where}: {key}.hub: must be a hub page's id")
        out.append({"id": p["id"], "title": p["title"], "blurb": p["blurb"], "file": str(file), "tab": tab,
                    "hub": hub, "panels": _strs(p.get("panels", []), where, f"{key}.panels", ID)})
    return out


def _strs(value, where: str, key: str, pattern: re.Pattern | None = None) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and (not pattern or pattern.fullmatch(v))
                                              for v in value):
        raise ManifestError(f"{where}: {key}: must be a list of valid strings")
    return value


MANIFEST_NAMES = ("addon.toml",)


def manifest_file(addon_dir: Path) -> Path | None:
    """The manifest file in `addon_dir`, or None when the checkout has none."""
    return next((f for name in MANIFEST_NAMES if (f := addon_dir / name).is_file()), None)


def load_manifest(addon_id: str, addon_dir: Path) -> dict | None:
    """The validated manifest with every path made absolute, or None when the checkout has none."""
    file = manifest_file(addon_dir)
    if file is None:
        return None
    where = str(file)
    try:
        m = tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ManifestError(f"{where}: {exc}") from exc
    for key in sorted(set(m) - KEYS):
        raise ManifestError(f"{where}: unknown key '{key}'")
    if m.get("id") != addon_id or not ID.fullmatch(str(m.get("id"))):
        raise ManifestError(f"{where}: id: must match [a-z][a-z-]* and equal the catalogue key '{addon_id}'")
    api = m.get("core_api")
    if not isinstance(api, int) or isinstance(api, bool) or api != CORE_API:
        raise ManifestError(f"{where}: core_api: addon says {api!r}, this core is {CORE_API}")
    if not isinstance(m.get("name"), str) or not m["name"].strip():
        raise ManifestError(f"{where}: name: must be a non-empty string")
    desc = m.get("description")
    if desc is not None and (not isinstance(desc, str) or not desc.strip() or len(desc) > 200):
        raise ManifestError(f"{where}: description: must be one sentence of at most 200 characters")
    image = None
    if "image" in m:
        image = _rel(addon_dir, where, "image", m["image"])
        if image.suffix.lower() not in IMAGE_TYPES or image.stat().st_size > IMAGE_MAX:
            raise ManifestError(f"{where}: image: must be a png, webp or jpg of at most {IMAGE_MAX // 1024} KB")
    docs = None
    if "docs" in m:
        docs = _rel(addon_dir, where, "docs", m["docs"])
        if docs.suffix.lower() != ".md":
            raise ManifestError(f"{where}: docs: must be a Markdown file (.md)")
    slots = m.get("slots")
    if not isinstance(slots, list) or not slots or not all(isinstance(s, str) and s in SLOTS for s in slots):
        raise ManifestError(f"{where}: slots: must be a non-empty list drawn from {sorted(SLOTS)}")
    if m.get("tier") not in TIERS:
        raise ManifestError(f"{where}: tier: must be one of {sorted(TIERS)}")
    req = _table(m.get("requires", {}), where, "requires", {"addons", "apps"})
    out = {"id": addon_id, "provides": _strs(m.get("provides", []), where, "provides", ID), "name": m["name"], "description": desc, "slots": slots, "tier": m["tier"],
           "image": str(image) if image else None, "docs": str(docs) if docs else None, "requires": {"addons": _strs(req.get("addons", []), where, "requires.addons", ID),
                        "apps": _strs(req.get("apps", []), where, "requires.apps", ID)}}
    panels = []
    for p in m.get("panels", []):
        p = _table(p, where, "panels", {"id", "category", "title", "html", "js", "css", "place"})
        if not ID.fullmatch(str(p.get("id"))) or not isinstance(p.get("category"), str) or not p["category"].strip():
            raise ManifestError(f"{where}: panels: needs a valid id and a category")
        if not isinstance(p.get("title", ""), str):
            raise ManifestError(f"{where}: panels.{p['id']}.title must be text")
        # A panel without js is drawn by the cockpit's generic Panel from its @panel handler's
        # answer; a page panel has nothing to draw it, so it still needs its script.
        if p.get("place") == "page" and "js" not in p:
            raise ManifestError(f"{where}: panels.{p['id']}: a page panel needs js")
        if p.get("place", "grid") not in ("grid", "page"):
            raise ManifestError(f"{where}: panels.{p['id']}.place must be grid or page")
        panels.append({"id": p["id"], "category": p["category"], **({"title": p["title"]} if p.get("title") else {}),
                       **{k: str(_rel(addon_dir, where, f"panels.{p['id']}.{k}", p[k])) if k in p else None
                          for k in ("html", "js", "css")},
                       **({"place": "page"} if p.get("place") == "page" else {})})
    out["panels"] = panels
    out["pages"] = _pages(m.get("pages", []), addon_dir, where)
    jobs = _table(m.get("jobs", {}), where, "jobs", {"file"})
    out["jobs_file"] = str(_rel(addon_dir, where, "jobs.file", jobs["file"])) if "file" in jobs else None
    eng = _table(m.get("engine", {}), where, "engine", {"plugins", "pythonpath", "tools", "restart"})
    if not isinstance(eng.get("restart", False), bool):
        raise ManifestError(f"{where}: engine.restart must be true or false")
    out["engine"] = {"plugins": _strs(eng.get("plugins", []), where, "engine.plugins", MODULE),
                     "pythonpath": [str(_rel(addon_dir, where, "engine.pythonpath", d, dir_=True))
                                    for d in _strs(eng.get("pythonpath", []), where, "engine.pythonpath")],
                     "tools": _strs(eng.get("tools", []), where, "engine.tools"),
                     # core engine code that reads this addon's switch only when the engine starts
                     "restart": eng.get("restart", False)}
    out["surface"] = None
    if "surface" in m:
        sf = _table(m["surface"], where, "surface", {"handlers", "pythonpath"})
        handlers = _strs(sf.get("handlers"), where, "surface.handlers", MODULE)
        if not handlers:
            raise ManifestError(f"{where}: surface.handlers: must be a non-empty list")
        out["surface"] = {"handlers": handlers,
                          "pythonpath": [str(_rel(addon_dir, where, "surface.pythonpath", d, dir_=True))
                                         for d in _strs(sf.get("pythonpath", ["."]), where, "surface.pythonpath")]}
    out["senses"] = None
    if "senses" in m:
        sn = _table(m["senses"], where, "senses", {"checks", "pythonpath"})
        checks = _strs(sn.get("checks"), where, "senses.checks", MODULE)
        if not checks:
            raise ManifestError(f"{where}: senses.checks: must be a non-empty list")
        out["senses"] = {"checks": checks,
                         "pythonpath": [str(_rel(addon_dir, where, "senses.pythonpath", d, dir_=True))
                                        for d in _strs(sn.get("pythonpath", ["."]), where, "senses.pythonpath")]}
    units = _table(m.get("units", {}), where, "units", {"files"})
    out["units"] = []
    for u in _strs(units.get("files", []), where, "units.files"):
        if not u.endswith((".service", ".socket", ".timer")):
            raise ManifestError(f"{where}: units.files: '{u}' must end in .service, .socket or .timer")
        out["units"].append(str(_rel(addon_dir, where, "units.files", u)))
    setup = _table(m.get("setup", {}), where, "setup", {"steps"})
    out["setup_steps"] = str(_rel(addon_dir, where, "setup.steps", setup["steps"])) if "steps" in setup else None
    inst = _table(m.get("install", {}), where, "install", {"script"})
    out["install_script"] = str(_rel(addon_dir, where, "install.script", inst["script"])) if "script" in inst else None
    sync = _table(m.get("sync", {}), where, "sync", {"script"})
    out["sync_script"] = str(_rel(addon_dir, where, "sync.script", sync["script"])) if "script" in sync else None
    out["doctor"] = []
    for d in m.get("doctor", []):
        d = _table(d, where, "doctor", {"name", "url", "note", "when_file", "when_words"})
        if not all(isinstance(d.get(k), str) and d[k] for k in ("name", "url")):
            raise ManifestError(f"{where}: doctor: needs a name and an http url")
        words = _strs(d.get("when_words", []), where, "doctor.when_words")
        if bool(words) != bool(d.get("when_file")) or (d.get("when_file") and "/" in d["when_file"]):
            raise ManifestError(f"{where}: doctor: when_file (a name under ~/.config/pronis) and when_words go together")
        out["doctor"].append({"name": d["name"], "url": d["url"], "note": d.get("note", ""),
                              "when_file": d.get("when_file", ""), "when_words": words})
    out["overrides"] = []
    for o in m.get("overrides", []):
        o = _table(o, where, "overrides", {"kind", "id"})
        if o.get("kind") not in ("panel", "job") or not ID.fullmatch(str(o.get("id"))):
            raise ManifestError(f"{where}: overrides: kind must be panel or job, id must match [a-z][a-z-]*")
        out["overrides"].append({"kind": o["kind"], "id": o["id"]})
    return out


def category_of(command: str, catalogue: dict[str, dict]) -> str | None:
    """The name of the first addon whose `commands` pattern matches a shell command, else None."""
    return next((row["name"] for row in catalogue.values()
                 if any(re.search(rx, command) for rx in row.get("commands", []))), None)


# --- state -----------------------------------------------------------------------------------

def enabled(catalogue: dict, state: Path | None = None) -> list[str]:
    """Sorted enabled ids: the stored file when present, else the catalogue defaults."""
    state = state or state_path()
    try:
        text = state.read_text(encoding="utf-8")
    except FileNotFoundError:
        return sorted(i for i, r in catalogue.items() if r["default"])
    ids = text.split()
    for i in ids:
        if not ID.fullmatch(i):
            raise StateError(f"{state}: '{i}' is not an addon id")
    return sorted(set(ids))


def _config_word(path: Path) -> str:
    """The first word of a config file; empty when it is absent."""
    try:
        return path.read_text(encoding="utf-8").split()[0]
    except (FileNotFoundError, IndexError):
        return ""


def adopt(catalogue: dict, root: Path, state: Path, seen: Path | None = None) -> list[str]:
    """Switch on, once per addon, each addon that took over something this box was using, so a pull
    that moves a feature out of core does not take it away. An addon is adopted when a job in its
    `adopts` is on in this box's job settings, any job in its `adopts_unless_off` is not switched off there (a job that ran by default), the row says `adopts_all`, a companion in its `adopts_apps` is installed
    here, or a file in its `adopts_config` (`~/.config/pronis/<name>`) holds one of the listed words, and only until this box has seen its catalogue row
    (`addons-seen`, which `news` writes after this): from then on the owner's switch stands. Returns the ids it added."""
    told = _told(seen or seen_path())[0]
    settings = _job_settings(root)
    try:
        local = tomllib.loads(settings.read_text(encoding="utf-8")).get("jobs", {})
    except FileNotFoundError:
        local = {}
    except tomllib.TOMLDecodeError as exc:
        raise ManifestError(f"{settings}: {exc}") from exc
    jobs = {j for j, t in local.items() if isinstance(t, dict) and t.get("enabled") is True}
    # shortcut: companions are read only when a row asks, so an ordinary box never loads companions.py here.
    apps = {r["id"] for r in _companions().read() if r["installed"]} if any(
        r.get("adopts_apps") for r in catalogue.values()) else set()
    off = {j for j, t in local.items() if isinstance(t, dict) and t.get("enabled") is False}
    on_now = enabled(catalogue, state)
    added = sorted(a for a, row in catalogue.items()
                   if a not in told and a not in on_now and (row.get("adopts_all")
                        or (row.get("adopts_unless_off") and not set(row["adopts_unless_off"]) <= off)
                        or jobs & set(row.get("adopts", ())) or apps & set(row.get("adopts_apps", ()))
                        or any(_config_word(state.parent / n) in w for n, w in row.get("adopts_config", {}).items())))
    if added:
        _store(sorted(on_now + added), state)
    return added


def seen_path() -> Path:
    return pronis_home("state") / "addons-seen"


def _told(seen: Path) -> tuple[set[str], bool]:
    """The ids in `addons-seen`, and whether the file was missing (a box's first run)."""
    try:
        return set(seen.read_text(encoding="utf-8").split()), False
    except FileNotFoundError:
        return set(), True


def mark_told(ids: list[str], seen: Path) -> None:
    """The owner switched these: that is a choice, even on a box whose first `sync` has not run, and
    neither `switched_off` nor `adopt` may read it as an addon the box has not heard of."""
    _store(sorted(_told(seen)[0] | set(ids)), seen)


def switched_off(aid: str, state: Path | None = None, seen: Path | None = None) -> bool:
    """Whether the owner switched `aid` off on this box, for core code that serves an addon.

    Only a known choice counts: with no stored set the defaults hold, and an addon this box has not
    been told about (a pull whose `sync` has not run) keeps working until `adopt` has had its say.
    context reads the same two files in `context.pronis.addon_off`."""
    try:
        on = (state or state_path()).read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return False
    return aid in _told(seen or seen_path())[0] and aid not in on


def switched_on(aid: str, state: Path | None = None) -> bool:
    """Whether an addon that is off by default is on here: only a stored choice (the owner's, or `adopt`'s)
    counts. context reads the same file in `context.pronis.addon_on`."""
    try:
        return aid in (state or state_path()).read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return False


def news(catalogue: dict, state: Path, seen: Path) -> list[str]:
    """One line per catalogue addon this box has not been told about yet, then all marked told.

    A feature that left core says where it went and whether it is still on here, so an update never
    takes something away without saying so; a new addon says it can be switched on. The first run
    on a box tells it only about what left core: the rest of the catalogue is what it installed with."""
    told, first = _told(seen)
    on = enabled(catalogue, state)
    out = []
    for aid, row in sorted(catalogue.items()):
        if aid in told or (first and not row["from_core"]):
            continue
        name = row["name"]
        if row["from_core"] and aid in on:
            out.append(f"{name} is now an addon. It stays on here; the Marketplace switches it off.")
        elif row["from_core"]:
            out.append(f"{name} is now an addon, and it is off on this box until you switch it on in the "
                       f"Marketplace. {row.get('description') or ''}".rstrip())
        else:
            out.append(f"New addon: {name}. It is off; the Marketplace switches it on.")
    if set(catalogue) - told:
        _store(sorted(told | set(catalogue)), seen)
    return out


def addressed_path(state: Path) -> Path:
    """`~/.config/pronis/addons-addressed`, beside the state file so a test's state path carries its own."""
    return state.with_name("addons-addressed")


def addressed(state: Path) -> set[str]:
    """Addon ids the owner has acted on (switched or dismissed). Unlike the state file, a missing
    file is empty: on a fresh box nothing has been addressed yet. A corrupt one is an error."""
    path = addressed_path(state)
    try:
        ids = path.read_text(encoding="utf-8").split()
    except FileNotFoundError:
        return set()
    for i in ids:
        if not ID.fullmatch(i):
            raise StateError(f"{path}: '{i}' is not an addon id")
    return set(ids)


def mark_addressed(ids: list[str], state: Path) -> None:
    _store(sorted(addressed(state) | set(ids)), addressed_path(state))


def dismiss(ids: list[str], catalogue: dict, state: Path) -> list[str]:
    """Mark ids addressed without changing what is enabled; all ids are checked before any is written."""
    for aid in ids:
        if aid not in catalogue:
            raise Refused(f"unknown addon '{aid}'")
    mark_addressed(ids, state)
    return sorted(addressed(state))


def _store(ids: list[str], state: Path) -> None:
    state.parent.mkdir(parents=True, exist_ok=True)
    tmp = state.with_name(state.name + ".tmp")
    tmp.write_text(" ".join(sorted(ids)) + "\n" if ids else "", encoding="utf-8")
    os.replace(tmp, state)


class CloneFailed(Refused):
    """The addon's repo could not be cloned or pinned; nothing was left on disk."""


class LoginNeeded(CloneFailed):
    """A private addon's clone was refused for want of a GitHub login; the box carries on without the addon."""


@functools.cache
def _git_sync():
    """git_sync.py, the one resolver of the remote a checkout syncs with."""
    spec = importlib.util.spec_from_file_location("pronis_git_sync", HERE.parent / "sync/git_sync.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def repo_url(repo: str, root: Path) -> str:
    """A catalogue `repo` holding no "/" is a name on the box's own git server: `PRONIS_GIT_BASE` when set
    (install.sh's variable), else the server the composition checkout itself pulls from (its sync remote),
    so a box built from one server takes its addons from the same one."""
    if "/" in repo:
        return repo
    base = _companions().git_base(root)
    if not base:
        raise CloneFailed(f"{repo}: no PRONIS_GIT_BASE and no git remote on {root} to take the git server from")
    return f"{base}/{_companions().repo_name(repo, base)}.git"


def checkout(row: dict, root: Path) -> Path:
    """The row's checkout, under its `dir` (where a clone goes when it does not exist yet)."""
    # As in system_map.repo_path, the composition is the root, never a child.
    if row["dir"] == "pronis" and row.get("path"):
        return root
    return root / row["dir"]


def clone(aid: str, catalogue: dict, root: Path) -> bool:
    """Clone the addon's repo into its dir and check out the pinned commit; False when a checkout exists.

    Any existing directory counts as a checkout and is never cloned over; `pin` moves a detached
    one to a newer catalogue commit. A failed clone or pin removes
    what this call created, so a retry starts clean."""
    row = catalogue[aid]
    dest = checkout(row, root)
    if dest == root or dest.exists():
        return False
    # A repo that wants credentials must fail: no tty wait, and no askpass window (SSH_ASKPASS) on the desktop.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}
    remote = _git_sync().remote_of(root) or "origin"
    steps = [("clone", ["git", "clone", "--quiet", "--origin", remote, repo_url(row["repo"], root), str(dest)])]
    if row["commit"]:
        steps.append(("checkout", ["git", "-C", str(dest), "checkout", "--quiet", row["commit"]]))
    for label, argv in steps:
        try:
            done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=100)
            failure = done.stderr.strip() or f"exit {done.returncode}" if done.returncode else None
        except (OSError, subprocess.TimeoutExpired) as exc:
            failure = str(exc)
        if failure:
            shutil.rmtree(dest, ignore_errors=True)
            if label == "clone" and _companions().auth_refused(failure):
                raise LoginNeeded(f"{aid}: git clone refused, no GitHub login\n{_companions().LOGIN_HELP}")
            raise CloneFailed(f"{aid}: git {label} failed: {failure.splitlines()[-1]}")
    return True


def pin(aid: str, catalogue: dict, root: Path) -> bool:
    """Move a detached checkout (what `clone` leaves) to the catalogue's commit; True when it moved.

    A checkout on a branch is someone's working clone, or one made before the addon left core,
    and git_sync keeps that one level with its remote; it is never touched here. So a pin bump in
    the catalogue reaches every box that took the addon from it."""
    row = catalogue[aid]
    dest = checkout(row, root)
    if not row["commit"] or not (dest / ".git").exists():
        return False
    git = ["git", "-C", str(dest)]
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}
    if subprocess.run([*git, "symbolic-ref", "-q", "HEAD"], capture_output=True).returncode == 0:
        return False
    head = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head == row["commit"]:
        return False
    for label, argv in (("fetch", [*git, "fetch", "--quiet", _git_sync().remote_of(dest) or "origin"]),
                        ("checkout", [*git, "checkout", "--quiet", row["commit"]])):
        try:
            done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=100)
            failure = (done.stderr.strip() or f"exit {done.returncode}") if done.returncode else None
        except (OSError, subprocess.TimeoutExpired) as exc:
            failure = str(exc)
        if failure:
            raise CloneFailed(f"{aid}: git {label} failed: {failure.splitlines()[-1]}")
    return True


def _checked(aid: str, on: list[str], catalogue: dict, root: Path, apps: list[str]) -> list[str]:
    """`_check` after cloning a missing checkout (a fresh clone that fails the check is removed again);
    the required apps `apps` does not hold, for the caller to tick once the whole change is allowed."""
    fresh = aid in catalogue and clone(aid, catalogue, root)
    try:
        return _check(aid, on, catalogue, root, apps)
    except (Refused, ManifestError):
        if fresh:
            # Only this call's own clone, always a real folder at the plain `dir`: never `checkout()`,
            # which could name a link into a box's older checkout.
            shutil.rmtree(root / catalogue[aid]["dir"], ignore_errors=True)
        raise


def addon_dir(row: dict, root: Path) -> Path:
    """Where the manifest sits: the checkout, or the subfolder of a core repo a row's `path` names."""
    return checkout(row, root) / row.get("path", "")


def _manifest(catalogue: dict, root: Path, aid: str) -> dict | None:
    return load_manifest(aid, addon_dir(catalogue[aid], root))


def _check(aid: str, on: list[str], catalogue: dict, root: Path, apps: list[str]) -> list[str]:
    """Raises Refused unless `aid` may join the enabled set `on`; returns the required apps not in `apps`.

    A required app is not a refusal: switching the addon on installs it (D.159)."""
    if aid not in catalogue:
        raise Refused(f"unknown addon '{aid}'")
    new = _manifest(catalogue, root, aid)
    if new is None:
        raise Refused(f"{aid}: no addon.toml in {addon_dir(catalogue[aid], root)}")
    missing = [r for r in new["requires"]["addons"] if r not in on]
    if missing:
        raise Refused(f"{aid} requires addon(s) not enabled: {', '.join(missing)}")
    for other in (o for o in on if o != aid):
        theirs = _manifest(catalogue, root, other)
        if theirs is None:
            continue
        for c in (x for x in new["overrides"] if x in theirs["overrides"]):
            raise Refused(f"{aid}: override {c['kind']} '{c['id']}' is already claimed by {other}")
        clash = {p["id"] for p in new["panels"]} & {p["id"] for p in theirs["panels"]}
        if clash:
            raise Refused(f"{aid}: panel id '{sorted(clash)[0]}' collides with a panel of {other}")
        both = set(new["provides"]) & set(theirs["provides"])
        if both:
            raise Refused(f"{aid}: capability '{sorted(both)[0]}' is already provided by {other}")
    # An app only a sudo command installs (Tailscale for Messages) is the exception: the switch cannot install it,
    # and the addon's own install would fail without it, so the refusal hands over the command instead.
    if new["requires"]["apps"]:
        comp = _companions()
        for row in comp.table():
            if row["id"] in new["requires"]["apps"] and "command" in row and not comp.installed(row):
                steps = "; then ".join(comp.command(row).splitlines())
                raise Refused(f"{new['name']} needs {row['label']}, which needs sudo to install. "
                              f"Run this in a terminal: {steps}. Then switch {new['name']} on again.")
    return [a for a in new["requires"]["apps"] if a not in apps]


def _tick(apps: list[str]) -> None:
    """Tick `apps` through companions' own `choose`, the one writer of the file; an id its table lacks is a refusal."""
    if not apps:
        return
    comp = _companions()
    try:
        comp.choose(" ".join([*comp.chosen(), *apps]))
    except ValueError as exc:
        raise Refused(str(exc)) from exc


def enable(aid: str, catalogue: dict, root: Path, state: Path, apps: list[str]) -> list[str]:
    on = enabled(catalogue, state)
    _tick(_checked(aid, on, catalogue, root, apps))
    _store([*on, aid], state)
    mark_addressed([aid], state)
    return enabled(catalogue, state)


def _blocked(aid: str, on: list[str], catalogue: dict, root: Path) -> None:
    for other in (o for o in on if o != aid):
        m = _manifest(catalogue, root, other)
        if m and aid in m["requires"]["addons"]:
            raise Refused(f"{other} requires {aid}; disable it first")


def switch(old: str, new: str, catalogue: dict, root: Path, state: Path, apps: list[str]) -> list[str]:
    """Replace `old` by `new` in one state write, only when `new` passes every enable check without `old`."""
    on = enabled(catalogue, state)
    if old not in on:
        raise Refused(f"{old} is not enabled")
    _blocked(old, on, catalogue, root)
    rest = [i for i in on if i != old]
    _tick(_checked(new, rest, catalogue, root, apps))
    _store([*rest, new], state)
    mark_addressed([old, new], state)
    return enabled(catalogue, state)


def disable(aid: str, catalogue: dict, root: Path, state: Path) -> list[str]:
    if aid not in catalogue:
        raise Refused(f"unknown addon '{aid}'")
    on = enabled(catalogue, state)
    _blocked(aid, on, catalogue, root)
    _store([i for i in on if i != aid], state)
    mark_addressed([aid], state)
    return enabled(catalogue, state)


def _adds(m: dict) -> dict:
    """What enabling the addon puts on the box, by name, for the Marketplace's details view."""
    jobs = []
    if m["jobs_file"]:
        try:
            table = tomllib.loads(Path(m["jobs_file"]).read_text(encoding="utf-8")).get("jobs", {})
        except (OSError, tomllib.TOMLDecodeError):
            table = {}
        jobs = [{"id": jid, "description": job.get("description", "")} for jid, job in table.items() if isinstance(job, dict)]
    return {"panels": [{"id": p["id"], "category": p["category"]} for p in m["panels"]], "jobs": jobs,
            "units": [Path(u).name for u in m["units"]], "tools": list(m["engine"]["tools"]),
            "restart": m["engine"]["restart"]}


SIZE = re.compile(r"\s*(\d+(?:\.\d+)?)\s*(GB|MB)\s*", re.IGNORECASE)


def download(sizes: list[str]) -> str | None:
    """The `version` strings that are sizes ("1.7 GB", "300 MB") summed as one; a pin like "0.14.1" counts for nothing."""
    mb = sum(float(m[1]) * (1000 if m[2].upper() == "GB" else 1) for v in sizes if (m := SIZE.fullmatch(v)))
    if not mb:
        return None
    return f"{round(mb / 1000, 1):g} GB" if mb >= 1000 else f"{round(mb):g} MB"


def _git(d: Path, *args: str) -> list[str]:
    done = subprocess.run(["git", "-C", str(d), *args], capture_output=True, text=True)
    return done.stdout.split() if done.returncode == 0 else []


def _bytes(d: Path) -> int:
    total = 0
    for top, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if x != ".git"]
        total += sum(os.lstat(os.path.join(top, f)).st_size for f in files)
    return total


def about(d: Path, cache: Path) -> dict:
    """What the details say of a downloaded addon: its folder's size on disk (with its own environment, not its
    git history), the dates of its first and latest commit, and the version checked out. Walking a folder of
    gigabytes on every read is slow, so the answer is kept in `cache` until the commit or the folder changes."""
    head = _git(d, "rev-parse", "--short", "HEAD")
    # shortcut: the folder's and its .venv's own mtimes stand for a change inside them; a file rewritten deeper
    # keeps the old size until the next commit or the next top-level change, fine for a size shown in MB.
    key = f"{head[:1]}:{d.stat().st_mtime_ns}:{(d / '.venv').stat().st_mtime_ns if (d / '.venv').exists() else 0}"
    try:
        kept = json.loads(cache.read_text())
    except (OSError, ValueError):
        kept = {}  # a missing or broken cache is only a miss: it is rebuilt below
    if not isinstance(kept, dict):
        kept = {}
    if isinstance(kept.get(str(d)), dict) and kept[str(d)].get("key") == key:
        return {k: v for k, v in kept[str(d)].items() if k != "key"}
    dates = _git(d, "log", "--format=%cs", "--", ".")
    fresh = {"size": _bytes(d), "created": dates[-1] if dates else None, "updated": dates[0] if dates else None,
             "version": head[0] if head else None}
    kept[str(d)] = {"key": key, **fresh}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(kept))
        os.replace(tmp, cache)
    except OSError:
        pass  # read-only state: the facts are still answered, only not kept
    return fresh


def _missing_apps(m: dict | None, apps: dict[str, dict]) -> list[dict]:
    return [apps[a] for a in (m["requires"]["apps"] if m else []) if a in apps and not apps[a]["installed"]]


def rows(catalogue: dict, root: Path, state: Path, seen: Path | None = None) -> list[dict]:
    """The Marketplace's cards. With `seen`, an `adopts_all` addon this box has not been told of shows
    as on: its feature still runs, and the next `sync` adopts it."""
    on, done = enabled(catalogue, state), addressed(state)
    if seen:
        told = _told(seen)[0]
        on += [a for a, r in catalogue.items() if r.get("adopts_all") and a not in told and a not in on]
    loaded = {}
    for aid in catalogue:
        try:
            loaded[aid] = _manifest(catalogue, root, aid), None
        except ManifestError as exc:
            loaded[aid] = None, str(exc)
    comp = _companions()
    table = comp.table()
    brought = {aid: [r["id"] for r in table if r.get("addon") == aid] for aid in catalogue}
    # Install state only for an app a manifest requires or a row brings or suggests.
    needed = {a for m, _ in loaded.values() if m for a in m["requires"]["apps"]}
    needed |= {a for ids in brought.values() for a in ids} | {a for row in catalogue.values() for a in row.get("suggests_apps", ())}
    apps = {r["id"]: {"id": r["id"], "label": r["label"], "version": r["version"], "installed": comp.installed(r), "image": comp.image_url(r)}
            for r in table if r["id"] in needed}

    def card(ids):
        return [{k: apps[a][k] for k in ("id", "label", "installed", "image")} for a in ids if a in apps]
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "pronis" / "addon-about.json"
    base = comp.git_base(root)

    def unpublished(row: dict, m: dict | None, err: str | None) -> bool:
        """On the public git server, an addon with no manifest on disk whose repo is already here without it
        (a part dropped from the public copy, like Desktop senses)."""
        if base != comp.PUBLIC_BASE or m or err:
            return False
        return checkout(row, root).exists()
    out = []
    for aid, row in sorted(catalogue.items()):
        m, err = loaded[aid]
        out.append({"id": aid, "image": f"/addons/{aid}/{Path(m['image']).name}" if m and m["image"] else None,
                    "art": f"/addon-art/{row['art']}" if row.get("art") else None, "stability": row.get("stability"),
                    "unpublished": unpublished(row, m, err),
                    # Said on the card while the addon is on, and by the installer: a power the person should know it has.
                    "warning": row.get("warning"),
                    "name": m["name"] if m else row["name"],
                    "description": m["description"] if m else row["description"], "default": row["default"], "enabled": aid in on, "new": aid not in done,
                    "installed": m is not None or err is not None, "slots": m["slots"] if m else [],
                    "tier": m["tier"] if m else None, "error": err,
                    "docs": bool(m and m["docs"]),
                    "adds": _adds(m) if m else None, "requires": m["requires"] if m else None,
                    # The required apps still to install (the page queues them) and what that downloads.
                    "missing_apps": [a["id"] for a in _missing_apps(m, apps)],
                    # needs: the required apps that have a companion card, so the page can show and point to them.
                    "brings": card(brought[aid]), "needs": card(m["requires"]["apps"] if m else ()),
                    "suggests": card(row.get("suggests_apps", ())),
                    "includes": row.get("includes", []), "uses": row.get("uses", []),
                    "download": download([a["version"] for a in _missing_apps(m, apps)]),
                    "about": about(addon_dir(row, root), cache) if m else None})
    return out


def docs(catalogue: dict, root: Path, state: Path) -> dict[str, str]:
    """`addon id -> documentation file` for every checked-out addon that declares one, enabled or not."""
    out = {}
    for aid in sorted(catalogue):
        try:
            m = _manifest(catalogue, root, aid)
        except ManifestError:
            continue
        if m and m["docs"]:
            out[aid] = m["docs"]
    return out


def images(catalogue: dict, root: Path, state: Path) -> dict[str, str]:
    """`addon id -> image file` for every checked-out addon that declares one, enabled or not (the Marketplace shows both)."""
    out = {}
    for aid in sorted(catalogue):
        try:
            m = _manifest(catalogue, root, aid)
        except ManifestError:
            continue
        if m and m["image"]:
            out[aid] = m["image"]
    return out


def contributions(catalogue: dict, root: Path, state: Path) -> dict:
    """Everything the enabled addons add; sorted by addon id then declaration order, so byte-stable."""
    out = {"addons": [], "panels": [], "jobs_files": [], "engine": {"plugins": [], "pythonpath": [], "tools": []},
           "units": [], "setup_steps": [], "install_scripts": [], "sync_scripts": [], "doctor": [], "overrides": [], "provides": {}, "jobs_owner": {},
           "surface": [], "senses": [], "pages": [], "missing": [], "broken": {}}
    for aid in enabled(catalogue, state):
        if aid not in catalogue:
            raise ManifestError(f"{state}: enabled addon '{aid}' is not in the catalogue")
        try:
            m = _manifest(catalogue, root, aid)
        except ManifestError as exc:
            # One addon's bad manifest costs only that addon; its Marketplace card shows the error (rows()).
            out["broken"][aid] = str(exc)
            continue
        if m is None:
            # Enabled before its checkout exists (a fresh box's defaults, an adoption, a clone that
            # failed, a pull of core that came before the addon's): it contributes nothing yet, and
            # every other addon's jobs and plugins still load. `sync` clones it and reports a failure.
            out["missing"].append(aid)
            continue
        out["addons"].append(aid)
        out["panels"] += [{"addon": aid, **p} for p in m["panels"]]
        out["pages"] += [{"addon": aid, **p} for p in m["pages"]]
        out["jobs_files"] += [m["jobs_file"]] if m["jobs_file"] else []
        out["jobs_owner"].update({m["jobs_file"]: aid} if m["jobs_file"] else {})
        for k in ("plugins", "pythonpath", "tools"):
            out["engine"][k] += m["engine"][k]
        out["provides"].update({c: aid for c in m["provides"]})
        out["units"] += m["units"]
        out["setup_steps"] += [m["setup_steps"]] if m["setup_steps"] else []
        out["install_scripts"] += [m["install_script"]] if m["install_script"] else []
        out["sync_scripts"] += [m["sync_script"]] if m["sync_script"] else []
        out["doctor"] += m["doctor"]
        out["overrides"] += [{**o, "addon": aid} for o in m["overrides"]]
        if m["surface"]:
            out["surface"].append({"addon": aid, **m["surface"]})
        if m["senses"]:
            out["senses"].append({"addon": aid, **m["senses"]})
    return out


# --- generated files: the seams core reads at start ------------------------------------------

#: The core's own gateway PYTHONPATH lives once, in the unit; the env file is core + addons.
GATEWAY_UNIT = HERE.parent / "boot/units/pronis-gateway.service"
TARGET = "pronis.target"


def current() -> dict:
    """The enabled addons' contributions: the one entry point for every seam's reader."""
    return contributions(load_catalogue(), repos_root(), state_path())


def env_path() -> Path:
    return pronis_home("config") / "addons.env"


def senses_env_path() -> Path:
    return pronis_home("config") / "senses-addons.env"


def dropin_path() -> Path:
    return Path.home() / ".config/systemd/user" / f"{TARGET}.d" / "addons.conf"


def _write_or_remove(path: Path, text: str | None) -> bool:
    """Atomic write, or removal when there is nothing to say, so zero addons leaves no file; True when it changed."""
    old = path.read_text(encoding="utf-8") if path.is_file() else None
    if text == old:
        return False
    if text is None:
        path.unlink(missing_ok=True)
        return True
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    return True


def core_pythonpath() -> str:
    found = re.search(r"^Environment=PYTHONPATH=(\S+)$", GATEWAY_UNIT.read_text(encoding="utf-8"), re.MULTILINE)
    if not found:
        raise ManifestError(f"{GATEWAY_UNIT}: no Environment=PYTHONPATH= line to take the core path from")
    return found.group(1).replace("%h", str(Path.home()))


def _env_line(name: str, value: str) -> str:
    if any(c in value for c in '"\n\\$'):
        raise ManifestError(f"addon {name.lower()} holds a character an EnvironmentFile cannot carry: {value}")
    return f'{name}="{value}"\n'


def write_env(contrib: dict, path: Path | None = None) -> bool:
    """The gateway's whole PYTHONPATH (core, then addons) as an EnvironmentFile.

    systemd.exec: Environment= does no variable expansion, but settings from EnvironmentFile=
    override Environment=. So the unit keeps the core path inline as the fallback and this file,
    present only while an addon adds a directory, replaces it whole."""
    extra = contrib["engine"]["pythonpath"]
    text = None
    if extra:
        text = _env_line("PYTHONPATH", ":".join([core_pythonpath(), *extra]))
    return _write_or_remove(path or env_path(), text)


def write_senses_env(contrib: dict) -> bool:
    """What pronis-senses-machine runs of the addons: the modules that bring checks, and where they are."""
    text = None
    if contrib["senses"]:
        text = (_env_line("PYTHONPATH", ":".join(d for e in contrib["senses"] for d in e["pythonpath"]))
                + _env_line("PRONIS_SENSES_CHECKS", " ".join(m for e in contrib["senses"] for m in e["checks"])))
    return _write_or_remove(senses_env_path(), text)


def unit_names(contrib: dict) -> list[str]:
    return [Path(u).name for u in contrib["units"]]


def startable(contrib: dict) -> list[str]:
    """The units a target `Wants=` and a start can name: a template (`pronis-bridge@.service`) is linked,
    but only its instances run, and systemd refuses the bare template name."""
    return [n for n in unit_names(contrib) if "@." not in n]


def write_target_dropin(contrib: dict, path: Path | None = None) -> bool:
    names = startable(contrib)
    return _write_or_remove(path or dropin_path(), f"[Unit]\nWants={' '.join(names)}\n" if names else None)


def sync_files(contrib: dict) -> bool:
    """Every generated file; True when one changed."""
    return write_env(contrib) | write_senses_env(contrib) | write_target_dropin(contrib)


def take_up(contrib: dict) -> bool:
    """`sync_files`, and the running checks read their new list: they load it only when they start."""
    env = senses_env_path()
    held = lambda: env.read_bytes() if env.exists() else None
    before = held()
    changed = sync_files(contrib)
    if held() != before and (systemctl := shutil.which("systemctl")):
        try:
            subprocess.run([systemctl, "--user", "try-restart", "pronis-senses-machine.service"],
                           check=False, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:  # systemd goes on with it; the switch itself is made
            print("pronis-senses-machine is slow to restart: its checks follow once it has", file=sys.stderr)
    return changed


def _checkout_heads(repo: Path) -> list[str]:
    """`.git/HEAD`, and the branch file it names: a commit on a checked-out branch moves only that file."""
    head = repo / ".git/HEAD"
    try:
        ref = head.read_text().strip()
    except OSError:
        return [str(head)]
    return [str(head), *([str(repo / ".git" / ref[5:])] if ref.startswith("ref: ") else [])]


def unit_inputs(contrib: dict, catalogue: dict, root: Path, state: Path) -> dict[str, list[str]]:
    """Per running unit, the files that, changed after it started, leave it on addon code it did not
    load (git_sync restarts it): the enabled set, the env file it reads, and for pronis-surface and
    pronis-senses-machine the checkout HEAD of each addon whose modules it imports (a clone or a new pin).

    shortcut: any enable or disable restarts these units, even for an addon neither loads; narrow
    it per contribution kind if toggles become frequent."""
    # An addon inside the surface checkout (morning) or the composition root (backup) is left to git_sync's
    # RUNS row for pronis-surface, which reads those repos' commits by path, tests left out: their branch
    # file moves on every commit, a docs-only one included, and each restarted the cockpit for nothing.
    own = {root.resolve(), (root / "surface").resolve()}
    heads = [p for e in contrib["surface"] for repo in [checkout(catalogue[e["addon"]], root)]
             if repo.resolve() not in own for p in _checkout_heads(repo)]
    checks = [p for e in contrib["senses"] for p in _checkout_heads(checkout(catalogue[e["addon"]], root))]
    out = {"pronis-gateway": [str(state), str(env_path())], "pronis-surface": [str(state), *heads],
           "pronis-senses-machine": [str(state), str(senses_env_path()), *checks]}
    # An addon's own unit restarts when its unit file changes (the file is a symlink target, so its
    # mtime moves with a checkout); the code the unit runs is git_sync's RUNS row for it.
    for unit in contrib["units"]:
        out[Path(unit).stem] = [unit]
    return out


def _repoint_dangling(contrib: dict, pairs: dict[str, str] | None = None) -> None:
    """A unit that left core leaves more dangling links than its own name: an instance of a template
    (`pronis-bridge@signal.service`) and the `pronis.target.wants/` entries `systemctl enable` made all point at
    the file the pull deleted, and `systemctl link` only recreates the template. Each dangling link whose
    target file name is one of the addon's units is pointed at the addon's file (made beside it, then
    renamed over it), so the instances stay enabled and nothing has to be stopped."""
    new = {Path(u).name: u for u in contrib["units"]}
    # Both spellings: a link may still name the file by its old name.
    new |= {old: new[n] for old, n in (pairs or {}).items() if n in new}
    base = Path.home() / ".config/systemd/user"
    for link in [*base.glob("*"), *base.glob("*.wants/*")]:
        if not link.is_symlink() or link.exists():
            continue
        target = new.get(Path(os.readlink(link)).name)
        if target:
            tmp = link.with_name(f".{link.name}.new")
            tmp.unlink(missing_ok=True)
            tmp.symlink_to(target)
            tmp.replace(link)


def _alias_pairs(contrib: dict) -> dict[str, str]:
    """Old unit name to the new one, for each of the manifest's `pronis-` units."""
    names = [Path(u).name for u in contrib["units"]]
    return {"hai-" + n.removeprefix("pronis-"): n for n in names if n.startswith("pronis-")}


def _renamed(name: str, pairs: dict[str, str]) -> str | None:
    """The new name of an old unit name or of one of its instances (`hai-bridge@signal.service`)."""
    if name in pairs:
        return pairs[name]
    head, at, rest = name.partition("@")
    new = pairs.get(f"{head}@.service") if at else None
    return new.replace("@.", f"@{rest.removesuffix('.service')}.", 1) if new else None


def _alias_links(pairs: dict[str, str], base: Path) -> dict[Path, str]:
    """Every old-name link this box still has, with the target it must read: each name and instance in the user folder
    (relative, as boot/install.sh writes it; only that makes systemd load one unit, not two) and, in each
    `*.wants/` folder, the old entry and the new one beside it, pointing at the new file one folder up."""
    want: dict[Path, str] = {base / old: new for old, new in pairs.items() if (base / old).is_symlink()}
    for entry in base.glob("*@?*.service"):  # an instance linked in the folder itself, beside its template
        new = _renamed(entry.name, pairs)
        if new and "@." not in new and entry.is_symlink():
            want[entry] = new.partition("@")[0] + "@.service"
    for entry in base.glob("*.wants/*"):
        new = _renamed(entry.name, pairs)
        if new and entry.is_symlink():
            file = new.partition("@")[0] + "@.service" if "@" in new else new
            want[entry] = want[entry.with_name(new)] = f"../{file}"
    return want


def _set_link(link: Path, target: str) -> bool:
    """Point `link` at `target` (made beside it, then renamed over it); False when it already does."""
    if link.is_symlink() and os.readlink(link) == target:
        return False
    tmp = link.with_name(f".{link.name}.new")
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(target)
    tmp.replace(link)
    return True


def _held_path() -> Path:
    return pronis_home("state") / ".addons-units-stopped"


def apply(contrib: dict, catalogue: dict, root: Path) -> list[str]:
    """Write both files, link the enabled addons' units, unlink those of addons no longer enabled.

    A box that has not run setup since the units were renamed still runs them under the old name, which systemd
    takes for a second unit, so one bridge or one Tuwunel could run twice on one session. Those are stopped
    first and, once the old name is a relative link to the new file, started again under the new one: only what
    was running (a bridge the owner turned off stays off). rename_box then removes the old links.
    Returns what could not be done, one line each; the caller exits non-zero on any."""
    take_up(contrib)
    # Only a switched-off addon's folder is swept: an enabled addon owns every link into its own
    # folder, declared or not (bridge instances its sync enables, links its owner made), so an apply
    # never stops a unit of an addon that is still on (the 2026-11-24 bridge outage).
    on = set(contrib["addons"]) | set(contrib["missing"]) | set(contrib["broken"])
    kept = [addon_dir(catalogue[a], root).resolve() for a in on if a in catalogue]
    homes = [h for a, row in catalogue.items() if a not in on
             for h in [addon_dir(row, root).resolve()]
             if not any(h.is_relative_to(k) or k.is_relative_to(h) for k in kept)]
    base = Path.home() / ".config/systemd/user"
    stale = [p.name for p in sorted(base.glob("*"))
             if p.is_symlink() and any(p.resolve().is_relative_to(h) for h in homes)]
    systemctl = shutil.which("systemctl") or "systemctl"

    def ctl(*args: str) -> int:
        return subprocess.run([systemctl, "--user", *args], check=False).returncode

    for name in stale:
        subprocess.run([systemctl, "--user", "disable", "--now", name], check=False)
    pairs = _alias_pairs(contrib)
    moves = {k: v for k, v in _alias_links(pairs, base).items()
             if not (k.is_symlink() and os.readlink(k) == v)}
    journal = _held_path()
    try:
        held = json.loads(journal.read_text())
    except FileNotFoundError:
        held = []
    # A unit no addon ships any more (texting dropped cinny-other) never starts again: kept, it failed every run.
    shipped = {Path(u).name for u in contrib["units"]}
    held = [n for n in held if (n.split("@")[0] + "@.service" if "@" in n else n) in shipped]
    problems: list[str] = []
    blocked: set[str] = set()
    # Units whose old link exists: what the owner had running comes back, what was off is not started.
    moving = {n for k in moves if (k.is_symlink() or k.exists()) and (n := _renamed(k.name, pairs))} | set(held)
    # Asked of the manager, not read off the links: a unit keeps running after its link is gone, and one that is
    # already an alias is listed under its new name.
    out = subprocess.run([systemctl, "--user", "list-units", "--plain", "--no-legend", "--state=active,activating",
                          "hai-*"], capture_output=True, text=True, check=False).stdout if pairs else ""
    ran = sorted({n for n in (ln.split()[0] for ln in out.splitlines() if ln.split()) if _renamed(n, pairs)},
                 key=lambda n: ("@" not in n, n))
    if moves or held or ran:
        held = sorted({*held, *(_renamed(o, pairs) for o in ran)}, key=lambda n: ("@" in n, n))
        moving |= set(held)
        if ran:
            journal.parent.mkdir(parents=True, exist_ok=True)
            tmp = journal.with_name(journal.name + ".tmp")
            tmp.write_text(json.dumps(held))
            tmp.replace(journal)
            for o in ran:  # bridges before the Tuwunel they follow
                ctl("stop", o)
        stuck = [o for o in ran if ctl("is-active", "--quiet", o) == 0]
        if stuck:
            # Nothing moves: what was stopped runs again under the name it had, the new name starts nothing.
            for o in reversed(ran):
                if o not in stuck:
                    ctl("start", o)
            journal.unlink(missing_ok=True)
            problems.append(f"nothing moved: {', '.join(stuck)} is still running; stop it and run setup again")
            blocked, moves, held = moving | set(held), {}, []
    for unit in contrib["units"]:
        # A unit that left core (pronis-wake) is still linked to the file the pull deleted, and
        # `systemctl link` refuses a name that exists. A dangling link is cleared, and so is a live one
        # to an older copy of this unit inside the composition root (Desktop senses moved from
        # senses/addons/sources to its own repo before senses dropped the old files); a link
        # to a file outside the root is the owner's and is never touched.
        if Path(unit).name in blocked:
            continue
        old = base / Path(unit).name
        if old.is_symlink() and (not old.exists() or (
                old.resolve() != Path(unit).resolve() and old.resolve().is_relative_to(root.resolve()))):
            old.unlink()
        subprocess.run([systemctl, "--user", "link", unit], check=True)
    for link, target in moves.items():
        _set_link(link, target)
    _repoint_dangling(contrib, pairs)
    subprocess.run([systemctl, "--user", "daemon-reload"], check=True)
    # A running box starts what it just linked; during install.sh the target is not up yet and
    # starts them itself later, and starting pronis.target here would also restart core units stopped on purpose.
    names = [n for n in startable(contrib) if n not in moving]
    if names and ctl("is-active", "--quiet", "pronis.target") == 0:
        subprocess.run([systemctl, "--user", "start", "--no-block", *names], check=True)
    if held and not problems:
        failed = [n for n in held if ctl("start", n) != 0]
        problems += [f"{n}: failed to start, run setup again" for n in failed]
        if not failed:
            journal.unlink(missing_ok=True)
    return problems


def main(argv: list[str]) -> int:
    try:
        cat, root, state = load_catalogue(), repos_root(), state_path()
        if argv[:1] == ["switch"] and len(argv) == 3:
            switch(argv[1], argv[2], cat, root, state, ticked_apps())
            mark_told(argv[1:], seen_path())
            take_up(contributions(cat, root, state))
            argv = []
        elif argv[:1] in (["enable"], ["disable"]) and len(argv) == 2:
            if argv[0] == "enable":
                enable(argv[1], cat, root, state, ticked_apps())
            else:
                disable(argv[1], cat, root, state)
            mark_told(argv[1:], seen_path())
            take_up(contributions(cat, root, state))
            argv = []
        elif argv[:1] == ["dismiss"] and len(argv) > 1:
            dismiss(argv[1:], cat, state)
            argv = []
        if argv == ["contributions"]:
            print(json.dumps(contributions(cat, root, state), indent=1, sort_keys=True))
        elif argv == ["clone"]:
            # Not contributions(): on a fresh box the enabled addons have no checkout, hence no manifest, yet.
            cloned, no_login = [], []
            for a in enabled(cat, state):
                try:
                    if a in cat and clone(a, cat, root):
                        cloned.append(a)
                except LoginNeeded as exc:
                    print(exc, file=sys.stderr)
                    no_login.append(a)
            print(json.dumps({"cloned": cloned, **({"no_login": no_login} if no_login else {})}))
        elif argv == ["seen"]:
            # A fresh box has nothing to adopt; without this, adopt() keeps every `adopts_all` row on it.
            _store(sorted(_told(seen_path())[0] | set(cat)), seen_path())
            print(json.dumps({"seen": sorted(cat)}))
        elif argv in (["install-scripts"], ["sync-scripts"]):
            # One path a line and none for none: a lone blank line reads as a script named "".
            for path in contributions(cat, root, state)[argv[0].replace("-", "_")]:
                print(path)
        elif argv == ["sync"]:
            # git_sync after each pull: a pull can change the core PYTHONPATH, a pin or the catalogue's
            # defaults, and the gateway must not restart onto an addons.env that no longer matches.
            adopted = adopt(cat, root, state)
            cloned, pinned, errors = [], [], []
            for a in enabled(cat, state):
                try:
                    if a in cat and clone(a, cat, root):
                        cloned.append(a)
                    elif a in cat and pin(a, cat, root):
                        pinned.append(a)
                except CloneFailed as exc:
                    errors.append(str(exc))
            contrib = contributions(cat, root, state)
            changed = take_up(contrib)
            if changed or cloned:
                errors += apply(contrib, cat, root)
            print(json.dumps({"adopted": adopted, "news": news(cat, state, seen_path()), "cloned": cloned,
                              "pinned": pinned, "applied": bool(changed or cloned), "errors": errors}))
        elif argv == ["warnings"]:
            # The installer prints these: a fresh box has the default addons on without anyone pressing a switch.
            for a in enabled(cat, state):
                if a in cat and cat[a].get("warning"):
                    print(f"{cat[a]['name']}: {cat[a]['warning']}")
        elif argv == ["images"]:
            print(json.dumps(images(cat, root, state)))
        elif argv == ["docs"]:
            print(json.dumps(docs(cat, root, state)))
        elif argv == ["inputs"]:
            print(json.dumps(unit_inputs(contributions(cat, root, state), cat, root, state)))
        elif argv == ["apply"]:
            problems = apply(contributions(cat, root, state), cat, root)
            print(json.dumps({"applied": not problems, **({"problems": problems} if problems else {})}))
            if problems:
                print("\n".join(problems), file=sys.stderr)
                return 1
        elif not argv:
            print(json.dumps({"addons": rows(cat, root, state, seen_path())}))
        else:
            print("usage: addons.py [enable ID | disable ID | switch FROM TO | dismiss ID... | contributions | images | docs | seen | clone | apply | sync | inputs | warnings | install-scripts | sync-scripts]", file=sys.stderr)
            return 2
    except Refused as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    except (ManifestError, StateError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
