"""Reference solution for the ledger fixture's TASK.md: proof the hidden tests can pass."""

from __future__ import annotations

import argparse
import os
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from ledger import store
from ledger.models import Entry

ZERO = Decimal("0.00")


def amount(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not a number: {text!r}") from None
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError(f"amount must be positive: {text!r}")
    if value.as_tuple().exponent < -2:
        raise argparse.ArgumentTypeError(f"at most two decimal places: {text!r}")
    return value.quantize(store.CENT)


def month(text: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}", text) or not 1 <= int(text[5:]) <= 12:
        raise argparse.ArgumentTypeError(f"month must be YYYY-MM: {text!r}")
    return text


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ledger")
    parser.add_argument(
        "--file", type=Path, default=Path(os.environ.get("LEDGER_FILE", "ledger.json"))
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="record one expense")
    add.add_argument("amount", type=amount)
    add.add_argument("category")
    add.add_argument("--note", default="")
    add.add_argument("--day", type=date.fromisoformat, default=None)

    listing = sub.add_parser("list", help="expenses, oldest first")
    listing.add_argument("--category")
    listing.add_argument("--month", type=month)

    budget = sub.add_parser("budget", help="monthly budgets per category")
    budget_sub = budget.add_subparsers(dest="budget_command", required=True)
    budget_set = budget_sub.add_parser("set")
    budget_set.add_argument("category")
    budget_set.add_argument("amount", type=amount)
    budget_sub.add_parser("list")

    report = sub.add_parser("report", help="spending against budgets for one month")
    report.add_argument("--month", type=month, required=True)
    return parser


def _in_month(entry: Entry, wanted: str) -> bool:
    return entry.day.strftime("%Y-%m") == wanted


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    entries, budgets = store.load(args.file)

    if args.command == "add":
        entries.append(Entry(args.day or date.today(), args.amount, args.category, args.note))
        store.save(args.file, entries, budgets)
        return 0

    if args.command == "list":
        for e in sorted(entries, key=lambda e: e.day):
            if args.category is not None and e.category != args.category:
                continue
            if args.month is not None and not _in_month(e, args.month):
                continue
            print(f"{e.day.isoformat()}\t{e.category}\t{e.amount:.2f}\t{e.note}".rstrip("\t"))
        return 0

    if args.command == "budget":
        if args.budget_command == "set":
            budgets[args.category] = args.amount
            store.save(args.file, entries, budgets)
        else:
            for name, value in sorted(budgets.items()):
                print(f"{name}\t{value:.2f}")
        return 0

    if args.command == "report":
        spent: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for e in entries:
            if _in_month(e, args.month):
                spent[e.category] += e.amount
        for name in sorted(set(spent) | set(budgets)):
            used = spent[name]
            if name in budgets:
                flag = " !" if used > budgets[name] else ""
                print(f"{name}\t{used:.2f}\t{budgets[name]:.2f}\t{budgets[name] - used:.2f}{flag}")
            else:
                print(f"{name}\t{used:.2f}\t-\t-")
        total_spent = sum(spent.values(), ZERO)
        total_budget = sum(budgets.values(), ZERO)
        print(f"TOTAL\t{total_spent:.2f}\t{total_budget:.2f}\t{total_budget - total_spent:.2f}")
        return 0

    return 2
