from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Entry:
    """One expense."""

    day: date
    amount: Decimal
    category: str
    note: str = ""
