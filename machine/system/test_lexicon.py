"""The lexicon: one source, no dead words, and the handbook says what the source says.

`docs/lexicon.md` is read by the cockpit's library (hover text) and rendered into
`docs/pronis.html`. A word nobody uses is clutter in the hover list; a handbook section that
drifted from the source tells a newcomer something the library contradicts.
"""

import importlib.util
import re
from collections import Counter

import pytest

import lexicon as lx

DOCS = lx.REPO / "docs"


def _found():
    found = lx.entries()
    # Assert the population before asserting over it: a changed entry format parses to nothing.
    assert len(found) >= 25, f"only {len(found)} lexicon entries parsed; did the format change?"
    return found


def _pattern(form: str) -> re.Pattern:
    """How the cockpit reads one form: a lowercase word also matches its capitalised start of a
    sentence, a capitalised one (Talk, Morning) only as written."""
    word = re.escape(form)
    if form[0].islower():
        word = f"[{form[0].upper()}{form[0]}]{re.escape(form[1:])}"
    return re.compile(rf"(?<![\w-]){word}(?![\w-])")


def _prose() -> str:
    """Every doc a person can open apart from the lexicon, the handbook outside its lexicon block."""
    texts = [p.read_text(encoding="utf-8") for p in sorted(DOCS.rglob("*.md"))
             if p != lx.SOURCE]
    handbook = lx.HANDBOOK.read_text(encoding="utf-8")
    block = lx.in_handbook(handbook)
    texts.append(handbook.replace(block, "") if block else handbook)
    return "\n".join(texts)


def test_every_entry_is_one_plain_sentence():
    for e in _found():
        assert e.text.endswith("."), f"{e.term}: the definition is a sentence ending in a full stop"
        assert not re.search(r"[`*\[\]]", e.text), f"{e.term}: markup in a definition shows in the hover"
        assert "\n" not in e.text


def test_no_word_is_defined_twice():
    seen = Counter(f.lower() for e in _found() for f in (e.term, *e.forms))
    assert [f for f, n in seen.items() if n > 1] == []


def test_every_word_is_used_by_some_page():
    prose = _prose()
    dead = [e.term for e in _found() if not any(_pattern(f).search(prose) for f in (e.term, *e.forms))]
    assert dead == [], f"defined but never used in a doc: {dead}"


def test_every_link_names_a_page_in_docs():
    links = [e for e in _found() if e.link]
    assert links, "no entry links to its page"
    missing = [e.term for e in links if not (DOCS / e.link).is_file()]
    assert missing == []


def test_the_handbook_carries_the_same_lexicon():
    text = lx.HANDBOOK.read_text(encoding="utf-8")
    assert lx.in_handbook(text) == lx.render(_found()), (
        "docs/pronis.html's lexicon section differs from docs/lexicon.md: "
        "run engine/.venv/bin/python machine/system/lexicon.py --write")


def test_the_lexicon_page_is_linked_from_its_hub():
    assert "(lexicon.md)" in (DOCS / "the-box.md").read_text(encoding="utf-8")


def test_a_flagged_word_is_defined_but_marked_no():
    by = {e.term: e for e in _found()}
    assert [t for t, e in by.items() if not e.mark] == ["box", "engine", "senses", "door", "guest", "lend"]
    assert by["box"].forms == ("boxes",) and by["senses"].forms == ()
    assert by["talk" if "talk" in by else "Talk"].mark


def test_the_flag_reads_with_or_without_other_forms():
    assert lx.brackets("boxes; mark: no") == (("boxes",), False)
    assert lx.brackets("mark: no") == ((), False)
    assert lx.brackets("lent, lending") == (("lent", "lending"), True)
    assert lx.brackets(None) == ((), True)


@pytest.mark.parametrize("bracket", ["mark: no", "Mark: No", "MARK:NO", "mark :  no", "boxes; Mark: No"])
def test_the_flag_reads_in_any_case_and_spacing(bracket):
    assert lx.brackets(bracket)[1] is False
    assert "mark" not in " ".join(lx.brackets(bracket)[0]).lower()


def test_the_handbook_escapes_markup_in_a_definition_and_a_link_target():
    entry = lx.Entry("a<b", ("c&d",), "x < y & z", "x\"y.md", "Sec <1>", True, "L & M")
    out = lx.render([entry])
    assert "<strong>a&lt;b</strong> (c&amp;d): x &lt; y &amp; z" in out
    assert 'data-doc="x&quot;y"' in out and "L &amp; M" in out and "<h3>Sec &lt;1&gt;</h3>" in out


def test_the_handbook_entry_reads_term_forms_colon_definition_and_keeps_its_link():
    lines = lx.render(_found()).splitlines()
    door = next(line for line in lines if "<strong>door</strong>" in line)
    assert door.startswith("<li><strong>door</strong> (doors): A narrow listener")
    assert door.endswith('<a data-doc="sharing">Sharing</a></li>')
    # An entry with no link, and one with no other forms, stay well-formed.
    assert any(line.startswith("<li><strong>cockpit</strong>: ") for line in lines)
    assert not any(" (): " in line or "<a data-doc=\"\"" in line for line in lines)


def _surface_reader():
    path = lx.REPO / "surface" / "src" / "surface" / "lexicon.py"
    if not path.is_file():
        pytest.skip("surface is not checked out beside this root")
    spec = importlib.util.spec_from_file_location("surface_lexicon_reader", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # stdlib only, so it loads without surface's package
    return module


def test_surface_reads_the_real_source_the_way_this_module_does():
    ours = [{"term": e.term, "forms": list(e.forms), "text": e.text, "mark": e.mark}
            for e in _found()]
    assert _surface_reader().terms(lx.SOURCE) == ours


def test_every_link_is_a_page_the_library_has():
    ids = {p.stem for p in DOCS.glob("*.md")}
    surface = lx.REPO / "surface" / "src"
    if surface.is_dir():
        import sys
        sys.path.insert(0, str(surface))
        try:
            from surface import library
            ids = {e.id for e in library.MANIFEST}
        finally:
            sys.path.remove(str(surface))
    unknown = [e.term for e in _found() if e.link and lx.Path(e.link).stem not in ids]
    assert unknown == [], f"the handbook would link {unknown} to a page the library does not have"
