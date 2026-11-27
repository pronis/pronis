"""The system's display name, read once from `<hai-os root>/NAME`.

Code and cockpit text take it from here so a rename is one change to that file.
"""

from pathlib import Path

_FILE = Path(__file__).resolve().parents[1] / "NAME"

NAME = _FILE.read_text(encoding="utf-8").strip()
if not NAME:
    raise RuntimeError(f"{_FILE} is empty: it holds the system's display name")
