"""The lexicon: one source, no dead words, and the handbook says what the source says.

`docs/lexicon.md` is read by the cockpit's library (hover text) and rendered into
`docs/pronis.html`. A word nobody uses is clutter in the hover list; a handbook section that
drifted from the source tells a newcomer something the library contradicts.
"""

import re
from collections import Counter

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
