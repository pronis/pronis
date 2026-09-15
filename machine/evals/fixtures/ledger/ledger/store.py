from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from ledger.models import Entry


def load(path: Path) -> list[Entry]:
    """Every entry in the ledger file; a missing file is an empty ledger."""
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    return [
        Entry(date.fromisoformat(row["day"]), float(row["amount"]), row["category"], row.get("note", ""))
        for row in data.get("entries", [])
    ]


def save(path: Path, entries: list[Entry]) -> None:
    rows = [
        {"day": e.day.isoformat(), "amount": e.amount, "category": e.category, "note": e.note}
        for e in entries
    ]
    path.write_text(json.dumps({"entries": rows}, indent=2) + "\n")
