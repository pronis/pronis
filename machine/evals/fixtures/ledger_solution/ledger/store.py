from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from ledger.models import Entry

CENT = Decimal("0.01")


def money(value: object) -> Decimal:
    """An amount as it is read from a file: `str` first, so a legacy float such as
    12.5 becomes Decimal("12.50") rather than its binary approximation."""
    return Decimal(str(value)).quantize(CENT)


def load(path: Path) -> tuple[list[Entry], dict[str, Decimal]]:
    """Every entry and budget in the ledger file; a missing file is an empty ledger."""
    if not path.exists():
        return [], {}
    data = json.loads(path.read_text())
    entries = [
        Entry(date.fromisoformat(row["day"]), money(row["amount"]), row["category"], row.get("note", ""))
        for row in data.get("entries", [])
    ]
    budgets = {name: money(value) for name, value in data.get("budgets", {}).items()}
    return entries, budgets


def save(path: Path, entries: list[Entry], budgets: dict[str, Decimal]) -> None:
    rows = [
        {"day": e.day.isoformat(), "amount": f"{e.amount:.2f}", "category": e.category, "note": e.note}
        for e in entries
    ]
    shaped = {name: f"{value:.2f}" for name, value in sorted(budgets.items())}
    path.write_text(json.dumps({"entries": rows, "budgets": shaped}, indent=2) + "\n")
