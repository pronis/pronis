"""The docs reader keeps to the pages a person reads, finds the section that answers,
and a model-written name reads nothing else."""

from __future__ import annotations

import pytest

from machine.system import docs


def test_a_page_splits_at_headings_but_not_at_code_comments():
    text = "# Terminal\n\nIntro.\n\n## Launchers\n\nomp starts.\n\n```bash\n# a comment\nls\n```\n\n### Deep\n\nx"
    got = docs.sections(text)
    assert [h for h, _ in got] == ["Terminal", "Terminal / Launchers", "Terminal / Deep"]
    assert "# a comment" in got[1][1]


def test_the_launchers_section_answers_the_omp_question():
    """The owner's own question (2026-11-12): by store chunk it never ranked.

    It must reach the model, so it is among the sections the tier hands in; not first,
    because the coding lane's omp section scores within a hair of it and any edit to
    either page flips the order (2026-11-25).
    """
    hits = docs.search("How does omp work in this interface?")
    assert hits, "the pages on disk mention omp"
    assert ("docs/terminal.md", "The terminal / What each launcher starts") in \
        [(h["page"], h["heading"]) for h in hits[:docs.TIER_PAGES]]
    assert len({h["page"] for h in hits}) == len(hits), "one section a page"
    assert not any(h["page"].startswith(("docs/plans/", "docs/superpowers/")) for h in hits)


def test_one_page_gives_several_sections_and_filler_alone_still_searches():
    hits = docs.search("omp", page="docs/terminal.md", top_k=5)
    assert len(hits) > 1 and {h["page"] for h in hits} == {"docs/terminal.md"}
    assert docs.terms_of("How does omp work here?") == ["omp"]
    assert docs.terms_of("how does it work?") == ["how", "does", "it", "work"]
    assert docs.search("?!") == []


def test_an_excerpt_keeps_the_lines_with_the_question_s_words():
    text = "## Launchers\n" + "Rows of buttons scroll sideways.\n" * 40 + "- **omp** starts omp.\n"
    cut = docs.excerpt(text, ["omp"], 200)
    assert cut.startswith("## Launchers") and "**omp** starts omp." in cut and len(cut) < 260
    assert docs.excerpt("short", ["omp"], 200) == "short"


def test_an_excerpt_counts_a_bullet_s_sub_bullets_for_its_head():
    text = ("## Launchers\n" + "Rows of buttons scroll sideways.\n" * 40
            + "- **omp-door** starts it routed.\n  - Its omp context.\n  - Its omp notebook.\n"
            + "- **omp-cloud** starts omp on omp's cloud login, a much longer line.\n")
    cut = docs.excerpt(text, ["omp"], 110)
    assert "**omp-door** starts it routed." in cut and "omp-cloud" not in cut


def test_a_name_reads_only_a_page():
    pages = docs.pages()
    assert "docs/terminal.md" in pages and "docs/pronis.html" in pages
    assert not any(p.startswith(("docs/plans/", "docs/superpowers/")) for p in pages)
    assert docs.resolve("terminal") == docs.resolve("docs/terminal.md") is not None
    for name in ("../CLAUDE.md", "plans/" + next((docs.DOCS / "plans").glob("*.md")).name,
                 "/etc/passwd", "../../../.ssh/id_ed25519", ""):
        assert docs.resolve(name) is None, name
    assert docs.page_text("../CLAUDE.md").startswith("No page is called")


def test_a_long_page_is_cut_with_its_name():
    text = docs.page_text("talk")
    assert text.startswith("docs/talk.md\n\n# Talk")
    assert len(text) <= docs.PAGE_LIMIT + 200 and "goes on" in text


def test_the_tier_hands_in_one_item_naming_each_page():
    tier = docs.build_tier_class()()

    [item] = tier.retrieve("How does omp work in this interface?", top_k=5)
    assert "[docs/terminal.md, The terminal / What each launcher starts]" in item.content
    assert item.content.count("[docs/") == docs.TIER_PAGES
    assert "omp-door" in item.content
    assert not item.metadata or item.metadata.get("trust", "") == ""  # recallable, like any page
    assert tier.retrieve("zzzqqq", top_k=5) == []
    with pytest.raises(NotImplementedError):
        tier.store("x")
