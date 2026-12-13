"""Where a per-service folder and the shared folder are on this box, whether or not setup has moved them.

F9 of the rename moves `~/.local/state/hai-surface` to `~/.local/state/pronis/surface` and the checkout's `.hai-shared`
to `.pronis-shared`, in a setup run the person starts (`machine/install/migrate_pronis.py`). Until then, and on a box
that pulled the change without running setup, both spellings exist, so a reader asks here at each use. Stdlib only: the
installer, the sync and the engine's interpreter all import it.
"""

from __future__ import annotations

import os
from pathlib import Path

_BASES = {"state": ".local/state", "share": ".local/share", "cache": ".cache"}


def pick(new: Path, old: Path) -> Path:
    """The new path when it exists (a link counts), else the old path when that exists, else the new path."""
    if os.path.lexists(new):
        return new
    return old if os.path.lexists(old) else new


def service(kind: str, new: str, old: str, *rel: str) -> Path:
    """`~/.<kind base>/pronis/<new>/<rel>` or, while that file is absent, `~/.<kind base>/<old>/<rel>`.

    Picked per file, since a box can hold `pronis/surface/model.json` (new) beside `hai-surface/sessions.db` (old)."""
    base = Path.home() / _BASES[kind]
    return pick(base.joinpath("pronis", new, *rel), base.joinpath(old, *rel))


def shared_name(root: Path) -> str:
    """`.pronis-shared`, except on a box whose checkout still holds the real `.hai-shared` and no real `.pronis-shared`."""
    def real(name: str) -> bool:
        path = root / name
        return path.is_dir() and not path.is_symlink()
    return ".hai-shared" if real(".hai-shared") and not real(".pronis-shared") else ".pronis-shared"


def shared(root: Path, *rel: str) -> Path:
    """The shared folder of the checkout at `root`, resolved at each use."""
    return root.joinpath(shared_name(root), *rel)


def stignore(root: Path) -> str:
    """`machine/sync/pronis.stignore` as this box must hold it: it names the shared folder the box has now.

    A pull never switches what a box shares; only the setup step that moves the folder does."""
    text = (root / "machine/sync/pronis.stignore").read_text(encoding="utf-8")
    return text.replace(".pronis-shared", shared_name(root))
