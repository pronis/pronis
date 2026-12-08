"""A copy of `env()` from the engine's `openjarvis/core/pronis.py`, for scripts that run on the system python.

`install.sh`, the unit for the night light and the tab sandbox run on `python3`, where
openjarvis cannot be imported. Keep this identical to the engine's function.

`PRONIS_*` names, read beside `HAI_*`.

The composition is being renamed (the new name: `machine/name.py`). A box on an older commit, a friend's box
and a guest app still send and set the old names, so every reader takes the new
spelling first and the old one second (plan
`docs/plans/2026-11-30-fosdem-and-going-public.md`, chunk 8.0; the old names go
in 8.7). One copy of the mechanism: callers ask by the old name and this module
adds the new one.
"""

from __future__ import annotations

import os


def env(name: str, default: str | None = None) -> str | None:
    """`PRONIS_X` if set, else `HAI_X`, else `default`.

    `name` is the old `HAI_X`; `PRONIS_X` is also accepted. A variable set to ""
    counts as set, as with `os.environ.get`.
    """
    prefix = "PRONIS_" if name.startswith("PRONIS_") else "HAI_"
    suffix = name.removeprefix(prefix)
    for key in (f"PRONIS_{suffix}", f"HAI_{suffix}"):
        if key in os.environ:
            return os.environ[key]
    return default
