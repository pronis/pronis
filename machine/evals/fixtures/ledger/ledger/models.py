from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Entry:
    """One expense."""

    day: date
    amount: float
    category: str
    note: str = ""
