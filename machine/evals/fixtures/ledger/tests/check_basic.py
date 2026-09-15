from __future__ import annotations

import json
from pathlib import Path

from ledger.cli import main


def test_add_then_list(tmp_path: Path, capsys) -> None:
    book = tmp_path / "book.json"
    assert main(["--file", str(book), "add", "12.5", "food", "--day", "2026-09-01", "--note", "lunch"]) == 0
    assert main(["--file", str(book), "add", "3", "rent", "--day", "2026-08-31"]) == 0
    capsys.readouterr()

    assert main(["--file", str(book), "list"]) == 0
    assert capsys.readouterr().out == "2026-08-31\trent\t3.00\n2026-09-01\tfood\t12.50\tlunch\n"
    assert len(json.loads(book.read_text())["entries"]) == 2
