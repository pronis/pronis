"""The model catalogue: what each researched model is for, where to get it, what was measured.

    catalogue.py render     # the table docs/models.md carries, on stdout
    catalogue.py write      # put that table into docs/models.md between its markers

`catalogue.json` beside this file is the one copy. `estimate.py` hands a model's entry to the
judge instead of searching the web for it, so a model is researched once and written here.
Stdlib only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILE = HERE / "catalogue.json"
DOC = HERE.parents[1] / "docs" / "models.md"
START, END = "<!-- catalogue:start -->", "<!-- catalogue:end -->"
KINDS = ("code", "research", "reasoning", "human", "memory")
WEIGHTS = ("light", "heavy")
#: A cell counts as one the model is good at from this pass rate up: the battery's own bar.
BAR = 0.7


def load(path: Path = FILE) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def lookup(name: str, data: dict | None = None) -> dict | None:
    """The entry for a model's readable name (`Qwen3.5-4B`), matched without case, or None."""
    wanted = name.strip().lower()
    for entry in (data or load())["models"]:
        if wanted in (n.lower() for n in [entry["name"], *entry.get("names", [])]):
            return entry
    return None


def for_judge(entry: dict, data: dict | None = None) -> dict:
    """The entry with its run's description in place of the run's key, so the numbers carry where they were measured."""
    out = dict(entry)
    measured = entry.get("measured")
    if measured:
        out["measured"] = {**measured, "run": (data or load())["runs"][measured["run"]]}
    return out


def _cells(rates: dict, prefix: str = "") -> list[str]:
    good = {w for w in WEIGHTS if rates.get(f"{prefix}{w}", 0) >= BAR}
    return [] if not good else [""] if good == set(WEIGHTS) else [min(good)]


def good_at(entry: dict) -> str:
    """The cells the model passed at BAR or above, kind by kind, in words."""
    measured = entry.get("measured")
    if not measured:
        return "not measured"
    parts = []
    for kind in KINDS:
        parts += [f"{kind} {w}".strip() for w in _cells(measured.get("tasks", {}), f"{kind}/")]
    parts += [f"search {w}".strip() for w in _cells(measured.get("search", {}))]
    sorter = measured.get("sorter")
    if sorter is not None and sorter >= BAR:
        parts.append(f"sorting ({sorter:.2f})")
    if parts:
        return ", ".join(parts)
    return "nothing at the bar" + (f" (sorting {sorter:.2f})" if sorter is not None else "")


def render(data: dict | None = None) -> str:
    data = data or load()
    rows = ["| Model | Parameters | Built for | Measured good at | Get it | Licence |",
            "| --- | --- | --- | --- | --- | --- |"]
    for e in data["models"]:
        gguf = e.get("gguf")
        get = (f"[`{gguf['file']}`](https://huggingface.co/{gguf['repo']}) ({gguf['gb']:g} GB)" if gguf
               else e.get("get", ""))
        rows.append(f"| [{e['name']}]({e['card']}) | {e['params_b']:g}B | {e['built_for']} | {good_at(e)} | {get} "
                    f"| {e['licence']} |")
    return "\n".join(rows)


def write(doc: Path = DOC) -> None:
    text = doc.read_text(encoding="utf-8")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    doc.write_text(f"{head}{START}\n\n{render()}\n\n{END}{tail}", encoding="utf-8")


def main(argv: list[str]) -> int:
    if argv == ["render"]:
        print(render())
        return 0
    if argv == ["write"]:
        write()
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
