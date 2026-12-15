"""catalogue.json and catalogue.py: the entries are well formed, the names the judge looks up find them,
and docs/models.md carries the table rendered from the file."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalogue  # noqa: E402
import estimate  # noqa: E402

DATA = catalogue.load()
MODELS = DATA["models"]
REQUIRED = {"name", "params_b", "licence", "card", "built_for", "weaknesses"}
# The battery's GGUF stems as ~/.cache/pronis-routing/fetch.sh names them, and the embedder in the models folder.
STEMS = ["Qwen3.5-0.8B-Q4_K_M", "Qwen3.5-2B-Q4_K_M", "Qwen3.5-4B-Q4_K_M", "Qwen3.5-9B-Q4_K_M",
         "granite-4.1-3b-Q4_K_M", "granite-4.1-8b-Q4_K_M", "Ministral-3-3B-Instruct-2512-Q4_K_M",
         "Ministral-3-8B-Instruct-2512-Q4_K_M", "Lucy-Q4_K_M", "Lucy-Q8_0", "nomic-embed-text-v1.5.Q8_0"]


def test_the_catalogue_is_not_empty():
    assert len(MODELS) >= 10 and DATA["runs"]


@pytest.mark.parametrize("entry", MODELS, ids=[m["name"] for m in MODELS])
def test_every_entry_is_well_formed(entry):
    assert REQUIRED <= set(entry), REQUIRED - set(entry)
    assert entry.get("gguf") or entry.get("get"), "no way to get it"
    if entry.get("gguf"):
        assert set(entry["gguf"]) == {"repo", "file", "gb"} and entry["gguf"]["file"].endswith(".gguf")
    measured = entry.get("measured")
    if measured:
        assert measured["run"] in DATA["runs"]
        cells = {f"{k}/{w}" for k in catalogue.KINDS for w in catalogue.WEIGHTS}
        assert set(measured.get("tasks", {})) <= cells
        assert set(measured.get("search", {})) <= set(catalogue.WEIGHTS)
        rates = [*measured.get("tasks", {}).values(), *measured.get("search", {}).values()]
        rates += [measured["sorter"]] if "sorter" in measured else []
        assert rates and all(0 <= r <= 1 for r in rates)


def test_no_two_entries_share_a_name():
    names = [n.lower() for m in MODELS for n in [m["name"], *m.get("names", [])]]
    assert len(names) == len(set(names))


@pytest.mark.parametrize("entry", [m for m in MODELS if m.get("gguf")], ids=lambda m: m["name"])
def test_the_judge_finds_each_entry_from_the_file_it_says_to_download(entry):
    """A box holding the entry's own download is read from the catalogue, never searched (review, 2026-12-13)."""
    stem = entry["gguf"]["file"].removesuffix(".gguf")
    assert catalogue.lookup(estimate.readable_name(f"local/{stem}"), DATA) is entry


@pytest.mark.parametrize("stem", STEMS)
def test_the_judge_finds_each_downloaded_model_by_its_readable_name(stem):
    assert catalogue.lookup(estimate.readable_name(f"local/{stem}"), DATA) is not None


def test_an_unknown_model_has_no_entry():
    assert catalogue.lookup("Tiny-4B", DATA) is None


def test_the_judge_gets_where_the_numbers_were_measured():
    entry = catalogue.for_judge(catalogue.lookup("Qwen3.5-9B", DATA), DATA)
    assert entry["measured"]["run"] == DATA["runs"]["laptop-2026-12-12"]
    assert "RTX 4050" in entry["measured"]["run"]["where"]


def test_good_at_names_cells_at_the_bar_and_says_when_none_were_measured():
    entry = {"measured": {"tasks": {"code/light": 0.7, "code/heavy": 0.9, "human/heavy": 0.69,
                                    "memory/light": 0.8}, "search": {"light": 1.0}, "sorter": 0.82}}
    assert catalogue.good_at(entry) == "code, memory light, search light, sorting (0.82)"
    assert catalogue.good_at({}) == "not measured"
    assert catalogue.good_at({"measured": {"tasks": {"code/light": 0.1}}}) == "nothing at the bar"
    assert catalogue.good_at({"measured": {"sorter": 0.5}}) == "nothing at the bar (sorting 0.50)"


def test_docs_carry_the_rendered_table():
    text = catalogue.DOC.read_text(encoding="utf-8")
    assert catalogue.START in text and catalogue.END in text
    section = text.split(catalogue.START, 1)[1].split(catalogue.END, 1)[0]
    assert _cells_of(section) == _cells_of(catalogue.render(DATA)), "run `machine/bench/catalogue.py write`"


def _cells_of(table: str) -> list[list[str]]:
    # Prettier pads cells and dash rows to align the columns; only the content is compared.
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in table.strip().splitlines()]
    return [["---" if set(c) <= {"-", ":"} else c for c in row] for row in rows]
