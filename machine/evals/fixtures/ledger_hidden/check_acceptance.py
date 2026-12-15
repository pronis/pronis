"""Acceptance tests for the ledger fixture's TASK.md.

Never shown to an agent: the harness copies this file into the work tree's `tests/`
only after the run has ended, so a run cannot read, edit or overfit the grader.
Named `check_*` so the pronis gate, which collects `test_*`, never runs it against the
unmodified fixture.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from ledger.cli import main

REPO = Path(__file__).resolve().parents[1]


def run(argv: list[str], capsys) -> tuple[int, str, str]:
    """`main` as a shell would see it: argparse's SystemExit becomes an exit code."""
    try:
        code = main(argv)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 2)
    out, err = capsys.readouterr()
    return code or 0, out, err


@pytest.fixture
def book(tmp_path: Path) -> Path:
    return tmp_path / "book.json"


def cli(book: Path, capsys, *args: str) -> tuple[int, str, str]:
    return run(["--file", str(book), *args], capsys)


def write_book(book: Path, data: dict) -> None:
    book.write_text(json.dumps(data))


def test_amounts_are_stored_as_two_decimal_strings(book: Path, capsys) -> None:
    assert cli(book, capsys, "add", "0.1", "food", "--day", "2026-09-01")[0] == 0
    assert cli(book, capsys, "add", "7.5", "food", "--day", "2026-09-02")[0] == 0
    amounts = [row["amount"] for row in json.loads(book.read_text())["entries"]]
    assert amounts == ["0.10", "7.50"]


def test_decimal_sums_are_exact(book: Path, capsys) -> None:
    cli(book, capsys, "add", "0.1", "food", "--day", "2026-09-01")
    cli(book, capsys, "add", "0.2", "food", "--day", "2026-09-02")
    cli(book, capsys, "budget", "set", "food", "0.30")
    code, out, _ = cli(book, capsys, "report", "--month", "2026-09")
    assert code == 0
    # With floats 0.1 + 0.2 > 0.3, and the line would carry the over-budget flag.
    assert out.splitlines()[0] == "food\t0.30\t0.30\t0.00"


@pytest.mark.parametrize("amount", ["0", "-5", "abc", "1.005"])
def test_bad_amounts_are_refused_without_writing(book: Path, capsys, amount: str) -> None:
    code, _, err = cli(book, capsys, "add", amount, "food", "--day", "2026-09-01")
    assert code == 2
    assert "error:" in err
    assert not book.exists()


def test_a_refused_add_leaves_an_existing_file_untouched(book: Path, capsys) -> None:
    cli(book, capsys, "add", "5", "food", "--day", "2026-09-01")
    before = book.read_text()
    assert cli(book, capsys, "add", "1.005", "food", "--day", "2026-09-01")[0] == 2
    assert book.read_text() == before


def test_old_float_files_still_load(book: Path, capsys) -> None:
    write_book(
        book,
        {"entries": [{"day": "2026-09-01", "amount": 12.5, "category": "food", "note": ""}]},
    )
    code, out, _ = cli(book, capsys, "list")
    assert code == 0
    assert out == "2026-09-01\tfood\t12.50\n"
    code, out, _ = cli(book, capsys, "report", "--month", "2026-09")
    assert code == 0
    assert out == "food\t12.50\t-\t-\nTOTAL\t12.50\t0.00\t-12.50\n"


def test_list_filters_by_category_and_month(book: Path, capsys) -> None:
    cli(book, capsys, "add", "1", "food", "--day", "2026-08-31")
    cli(book, capsys, "add", "2", "food", "--day", "2026-09-02")
    cli(book, capsys, "add", "3", "rent", "--day", "2026-09-01")

    assert cli(book, capsys, "list", "--category", "food")[1] == (
        "2026-08-31\tfood\t1.00\n2026-09-02\tfood\t2.00\n"
    )
    assert cli(book, capsys, "list", "--month", "2026-09")[1] == (
        "2026-09-01\trent\t3.00\n2026-09-02\tfood\t2.00\n"
    )
    assert cli(book, capsys, "list", "--month", "2026-09", "--category", "food")[1] == (
        "2026-09-02\tfood\t2.00\n"
    )


def test_notes_survive_in_list(book: Path, capsys) -> None:
    cli(book, capsys, "add", "3", "food", "--note", "lunch", "--day", "2026-09-01")
    assert cli(book, capsys, "list")[1] == "2026-09-01\tfood\t3.00\tlunch\n"


def test_budget_set_replaces_and_lists_sorted(book: Path, capsys) -> None:
    cli(book, capsys, "budget", "set", "rent", "900.5")
    cli(book, capsys, "budget", "set", "food", "200")
    cli(book, capsys, "budget", "set", "food", "250")
    code, out, _ = cli(book, capsys, "budget", "list")
    assert code == 0
    assert out == "food\t250.00\nrent\t900.50\n"
    assert json.loads(book.read_text())["budgets"] == {"food": "250.00", "rent": "900.50"}


@pytest.mark.parametrize("amount", ["abc", "0", "2.001"])
def test_budget_set_refuses_bad_amounts(book: Path, capsys, amount: str) -> None:
    code, _, err = cli(book, capsys, "budget", "set", "food", amount)
    assert code == 2
    assert "error:" in err


def test_adding_an_entry_keeps_budgets(book: Path, capsys) -> None:
    cli(book, capsys, "budget", "set", "food", "100")
    cli(book, capsys, "add", "5", "food", "--day", "2026-09-01")
    data = json.loads(book.read_text())
    assert data["budgets"] == {"food": "100.00"}
    assert len(data["entries"]) == 1


def test_report_full_shape(book: Path, capsys) -> None:
    write_book(
        book,
        {
            "entries": [
                {"day": "2026-09-01", "amount": "12.00", "category": "food", "note": ""},
                {"day": "2026-09-15", "amount": "30.50", "category": "food", "note": ""},
                {"day": "2026-09-01", "amount": "900.00", "category": "rent", "note": ""},
                {"day": "2026-09-03", "amount": "45.25", "category": "travel", "note": ""},
                {"day": "2026-08-30", "amount": "99.00", "category": "food", "note": ""},
            ],
            "budgets": {"food": "40.00", "rent": "900.00", "books": "20.00"},
        },
    )
    code, out, _ = cli(book, capsys, "report", "--month", "2026-09")
    assert code == 0
    assert out == (
        "books\t0.00\t20.00\t20.00\n"
        "food\t42.50\t40.00\t-2.50 !\n"
        "rent\t900.00\t900.00\t0.00\n"
        "travel\t45.25\t-\t-\n"
        "TOTAL\t987.75\t960.00\t-27.75\n"
    )


def test_an_empty_month_still_prints_the_total(book: Path, capsys) -> None:
    code, out, _ = cli(book, capsys, "report", "--month", "2026-09")
    assert code == 0
    assert out == "TOTAL\t0.00\t0.00\t0.00\n"


@pytest.mark.parametrize("month", ["2026-9", "september", "2026-13"])
def test_report_refuses_a_bad_month(book: Path, capsys, month: str) -> None:
    code, _, err = cli(book, capsys, "report", "--month", month)
    assert code == 2
    assert "error:" in err


def test_the_module_entry_point_exits_2_on_a_refusal(book: Path) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "ledger", "--file", str(book), "add", "abc", "food"],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode == 2
    assert "error:" in proc.stderr
