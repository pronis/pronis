"""A tiny expense ledger: `python -m ledger --help`."""

from __future__ import annotations

import argparse
import os
from datetime import date
from pathlib import Path

from ledger import store
from ledger.models import Entry


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ledger")
    parser.add_argument(
        "--file", type=Path, default=Path(os.environ.get("LEDGER_FILE", "ledger.json"))
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="record one expense")
    add.add_argument("amount", type=float)
    add.add_argument("category")
    add.add_argument("--note", default="")
    add.add_argument("--day", type=date.fromisoformat, default=None)

    sub.add_parser("list", help="every expense, oldest first")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    entries = store.load(args.file)

    if args.command == "add":
        entries.append(Entry(args.day or date.today(), args.amount, args.category, args.note))
        store.save(args.file, entries)
        return 0

    if args.command == "list":
        for e in sorted(entries, key=lambda e: e.day):
            print(f"{e.day.isoformat()}\t{e.category}\t{e.amount:.2f}\t{e.note}".rstrip("\t"))
        return 0

    return 2
