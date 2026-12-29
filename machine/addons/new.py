"""Start a box-local addon that adds one cockpit panel: its folder, its git repo and its catalogue row.

    engine/.venv/bin/python machine/addons/new.py <id> [--title "Disk space"] [--category System]

For whoever adds a panel to their own cockpit: a person, a coding agent, or a local model through
the `cockpit-panel` skill. It writes `<repos>/<id>/` beside the other repos with an `addon.toml`
(one grid panel, no `js`) and `<id>.py`, an `@panel` function that answers with a small a2ui tree
(surface `cockpit/LAYOUT.md`, "The Panel class"), commits it in a new git repo, and adds the
addon's row to this box's own `~/.config/pronis/catalogue.local.toml`, which no other box reads.
Nothing is enabled or restarted: the next steps it prints are the check
(`surface/cockpit/panelcheck.py <folder>`), the switch in the cockpit's Addons panel or
`addons.py enable <id>`, and a restart of the surface service, which imports a panel's Python at start.

The repo has no remote, so the daily sync leaves it alone (`git_sync` skips a repo without one) and
the row carries no pin (`commit = ""`), so `addons.py sync` never moves it. Refused, with nothing
written: an id that is not a plain name, one the catalogue already has, or a folder that exists.
Prints the folder and files as JSON on success.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import addons
from machine.name import NAME

DEFAULT_CATEGORY = "System"

PANEL_PY = '''"""The {id} panel: what it shows, read when the cockpit asks (`@panel`, surface `panels.py`)."""

from surface.panels import panel


@panel("{id}")
def {fn}(action, message):
    """Answer the cockpit: `action` is "read" on every refresh, or a button's action when pressed.

    Return {{"tree": <a2ui tree>, "data": <values its {{"path": ...}} bindings read>}}, or
    {{"error": "..."}}; an exception is shown on the panel. Keep what must survive a restart under
    `surface.panels.state_dir("{id}")`."""
    return {{
        "data": {{"status": "ready"}},
        "tree": {{"component": "panel", "children": [
            {{"component": "stat", "props": {{"label": "Status", "value": {{"path": "/status"}}}}}},
        ]}},
    }}
'''


def manifest_text(aid: str, title: str, category: str) -> str:
    q = json.dumps  # a TOML basic string accepts JSON's escapes for these characters
    return (f"id = {q(aid)}\ncore_api = {addons.CORE_API}\nname = {q(title)}\n"
            f"description = {q(f'The {title} panel in the cockpit.')}\n"
            'slots = ["surface"]\ntier = "community"\n\n'
            f"[[panels]]\nid = {q(aid)}\ntitle = {q(title)}\ncategory = {q(category)}\n\n"
            f"[surface]\nhandlers = [{q(module(aid))}]\n")


def module(aid: str) -> str:
    return aid.replace("-", "_")


def add_row(path: Path, aid: str) -> None:
    """Append the addon's row to the local catalogue, atomically, after checking the result parses."""
    before = path.read_text(encoding="utf-8") if path.is_file() else ""
    row = f'\n[addons.{aid}]\nrepo = "{aid}"\ncommit = ""\ndir = "{aid}"\ndefault = false\n'
    text = before.rstrip("\n") + ("\n" if before.strip() else "") + row
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".catalogue.local.")
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(text)
    try:
        addons._read_catalogue(Path(tmp))
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def new(aid: str, title: str, category: str) -> dict:
    if not addons.ID.fullmatch(aid):
        raise addons.Refused(f"{aid!r}: an id is lowercase letters, digits and dashes")
    if aid in addons.load_catalogue():
        raise addons.Refused(f"{aid}: the catalogue already has an addon with this id")
    folder = addons.repos_root() / aid
    if folder.exists():
        raise addons.Refused(f"{folder} already exists")
    if not category.strip() or not title.strip():
        raise addons.Refused("a title and a category are text")
    folder.mkdir(parents=True)
    files = {"addon.toml": manifest_text(aid, title, category),
             f"{module(aid)}.py": PANEL_PY.format(id=aid, fn=module(aid)),
             # Loading the panel (panelcheck, the surface) writes bytecode beside it; never part of the panel.
             ".gitignore": "__pycache__/\n"}
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    addons.load_manifest(aid, folder)  # what this writes must pass the validation enable runs
    git = ["git", "-C", str(folder)]
    for step in (["init", "--quiet", "--initial-branch=main"], ["add", "--", *files],
                 ["-c", f"user.name={NAME}", "-c", "user.email=pronis@localhost",
                  "commit", "--quiet", "-m", f"{aid}: a cockpit panel, started by addons/new.py"]):
        subprocess.run([*git, *step], check=True, capture_output=True, timeout=30)
    add_row(addons.local_catalogue_path(), aid)
    return {"folder": str(folder), "files": sorted(files), "catalogue": str(addons.local_catalogue_path())}


def main(argv: list[str]) -> int:
    args, opts = [], {"--title": "", "--category": DEFAULT_CATEGORY}
    it = iter(argv)
    for a in it:
        if a in opts:
            opts[a] = next(it, "")
        else:
            args.append(a)
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    aid = args[0]
    try:
        out = new(aid, opts["--title"] or aid.replace("-", " ").capitalize(), opts["--category"])
    except (addons.Refused, addons.ManifestError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=1))
    print(f"next: surface/cockpit/panelcheck.py {out['folder']}; then enable it in the Addons panel "
          f"(or addons.py enable {aid}) and restart {NAME} surface", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
