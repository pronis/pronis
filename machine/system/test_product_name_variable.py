"""The system's display name lives in `NAME`: no code file spells it out.

The check walks every tracked `.py .js .kt .sh` file in pronis, in each nested
sidecar repo and in EvolveJarvis's Android sources, and fails on the name's
literal. Files that cannot read a variable are listed in STATIC, which asserts
each still holds the current name so a rename names the ones left to edit.
Plan: docs/plans/2026-11-27-product-name-variable.md.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from machine.name import NAME

ROOT = Path(__file__).resolve().parents[2]
SUFFIXES = (".py", ".js", ".kt", ".sh")
ANDROID = "engine/frontend/src-tauri-android"

#: Path from the pronis root -> why that file holds the literal name.
STATIC = {
    "background/jobs.toml": "job descriptions are data the scheduler shows as written",
    "docs/hai-os-blueprint.json": "prose data of the blueprint page",
    "voice/pyproject.toml": "package description; TOML cannot read a variable",
    "voice/units/pronis-wake.service": "systemd Description= line",
    "surface/terminals.toml": "a terminal's title, data the cockpit shows as written",
    f"{ANDROID}/tauri.conf.json": "the app's product name, read by the Tauri build",
    f"{ANDROID}/gen/android/app/src/main/res/values/strings.xml": "app_name, which Kotlin reads as R.string.app_name",
}
#: Files that may hold the literal because they define or serve it.
NAME_MODULES = ("name.py", "name.js")


def tracked(repo: Path, *pathspec: str) -> list[str]:
    done = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "--", *pathspec],
                          capture_output=True, text=True, check=True)
    return [p for p in done.stdout.split("\0") if p.endswith(SUFFIXES) and Path(p).name not in NAME_MODULES]


def sidecars() -> list[Path]:
    """Nested git repos on this box; one missing here is skipped, not failed."""
    repos = {d.parent.resolve(): d.parent for d in sorted(ROOT.glob("*/.git"), reverse=True)}
    repos.pop((ROOT / "engine").resolve(), None)  # an upstream fork: only its Android sources are walked
    return sorted(repos.values())


def offenders(repo: Path, rel_prefix: str, files: list[str]) -> list[str]:
    found = []
    for rel in files:
        try:
            lines = (repo / rel).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        found += [f"{rel_prefix}{rel}:{n}" for n, line in enumerate(lines, 1) if NAME in line]
    return found


def test_pronis_code_holds_no_literal_name():
    files = tracked(ROOT)
    assert files, "the walk found no tracked code files in pronis"
    assert offenders(ROOT, "", files) == []


def test_sidecar_code_holds_no_literal_name():
    walked, found = 0, []
    for repo in sidecars():
        files = tracked(repo)
        walked += len(files)
        found += offenders(repo, f"{repo.name}/", files)
    evolve = ROOT / "engine"
    if (evolve / ".git").exists():
        files = tracked(evolve, "frontend/src-tauri-android")
        walked += len(files)
        found += offenders(evolve, "engine/", files)
    assert walked, "the walk found no tracked code files in the sidecars"
    assert found == []


def test_static_files_still_hold_the_current_name():
    stale = []
    for rel in STATIC:
        path = ROOT / rel
        if not (ROOT / rel.split("/")[0]).exists():
            continue  # its repo is not on this box
        if NAME not in path.read_text(encoding="utf-8"):
            stale.append(rel)
    assert stale == [], "still to rename by hand (or drop from STATIC once they read a variable)"
