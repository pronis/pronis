"""Composing the constitution for one reader and one kind of work (D.84).

The assertions that matter here are the negative ones: a heading is tagged so
that some readers or lanes do *not* get what is under it, and a composer that
silently passed everything through would look identical to a working one from
inside a turn.
"""

from __future__ import annotations

import pytest

from compose import (
    AUDIENCES,
    KINDS,
    ComposeError,
    compose,
    preamble,
    select,
    sections,
    tags_of,
)

SOUL = """# SOUL.md — constitution

Preamble, which everyone gets.

## Priorities, in order

1. Do no harm.

## Working with the owner

- Partner, not assistant.

### Code, Reasoning

Run the gate before saying done.

### Owner

He works mornings.

## What you are running on

### Trusted

Memory is five stores behind one interface.

## Steps

### Step 1

An ordinary heading stays.

```
## not a heading inside a fence
```

<!-- Seeding:
Provenance for a human reader.
-->
"""


def test_the_vocabulary_is_three_readers_and_five_kinds():
    assert AUDIENCES == ("owner", "trusted", "unknown")
    assert KINDS == ("code", "research", "reasoning", "human", "memory")


def test_only_a_heading_made_of_tags_is_a_tag_heading():
    assert tags_of("Code, Owner") == {"code", "owner"}
    assert tags_of(" research ,REASONING") == {"research", "reasoning"}
    assert tags_of("Step 1") is None and tags_of("Code review") is None
    with pytest.raises(ComposeError, match="two readers"):
        tags_of("Owner, Trusted")


def test_the_preamble_reaches_every_reader():
    for audience in AUDIENCES:
        assert "Preamble, which everyone gets." in compose(SOUL, audience)


def test_a_reader_gets_only_what_their_tag_allows():
    owner = compose(SOUL, "owner")
    assert "He works mornings" in owner and "Memory is five stores" in owner

    trusted = compose(SOUL, "trusted")
    assert "Memory is five stores" in trusted and "He works mornings" not in trusted

    unknown = compose(SOUL, "unknown")
    assert "Do no harm" in unknown and "Partner, not assistant" in unknown
    assert "Memory is five stores" not in unknown, "the box's map reached a stranger"
    assert "## What you are running on" not in unknown, "a heading with its body withheld"


def test_a_kind_gets_its_own_blocks_and_everything_untagged():
    code = compose(SOUL, "owner", "code")
    assert "Run the gate" in code and "Do no harm" in code
    research = compose(SOUL, "owner", "research")
    assert "Run the gate" not in research and "Do no harm" in research
    # The agent loop names no kind and gets every one.
    assert "Run the gate" in compose(SOUL, "owner")


def test_tag_headings_never_ship_and_ordinary_ones_do():
    """Tags are filing, not instruction."""
    for audience in AUDIENCES:
        text = compose(SOUL, audience)
        assert "### Owner" not in text and "### Trusted" not in text and "### Code" not in text
        assert "### Step 1" in text and "## not a heading inside a fence" in text


def test_a_note_for_nobody_reaches_nobody():
    for audience in AUDIENCES:
        for kind in (None, *KINDS):
            assert "Provenance for a human reader" not in compose(SOUL, audience, kind)


def test_an_unknown_reader_or_kind_is_refused_rather_than_composed_empty():
    with pytest.raises(ComposeError, match="not an audience"):
        compose(SOUL, "root")
    with pytest.raises(ComposeError, match="not a kind"):
        compose(SOUL, "owner", "poetry")


def test_the_old_audience_line_is_refused_rather_than_composed_for_everyone():
    with pytest.raises(ComposeError, match="D.30"):
        compose(SOUL.replace("1. Do no harm.", "**Audience:** owner.\n\n1. Do no harm."), "owner")


def test_a_tag_closes_at_the_next_heading_of_its_level():
    text = "# T\n\n## A\n\n### Owner\n\nsecret\n\n### Visible\n\nopen\n\n## B\n\nalso open\n"
    out = select(text, None, "unknown")
    assert "secret" not in out and "open" in out and "also open" in out


def test_the_real_soul_and_user_compose_for_every_audience():
    """The shipped files, not a fixture."""
    from compose import SOUL_MD, user_source

    for path in (SOUL_MD, user_source()):
        text = path.read_text(encoding="utf-8")
        for audience in AUDIENCES:
            for kind in (None, *KINDS):
                compose(text, audience, kind)  # raises on an old audience line or two readers


def test_the_stranger_gets_no_user_model_at_all():
    """SOUL says a stranger is answered from public knowledge only. This is
    what makes that true rather than written down."""
    from compose import user_source

    assert compose(user_source().read_text(encoding="utf-8"), "unknown").strip() == ""


def test_the_template_stands_in_for_an_absent_user_model():
    """A fresh checkout has no USER.md — only the template, which is tracked.

    Every section of it must still compose for every audience, or the first
    box someone else builds crashes on a file they were never given."""
    from compose import USER_MD, USER_TEMPLATE, user_source

    assert USER_TEMPLATE.exists(), "the template is tracked and must be present"
    text = USER_TEMPLATE.read_text(encoding="utf-8")
    for audience in AUDIENCES:
        compose(text, audience)
    assert compose(text, "unknown").strip() == ""
    if not USER_MD.exists():
        assert user_source() == USER_TEMPLATE


def test_the_shared_constitution_stands_alone_on_a_fresh_box():
    """A box whose owner has written nothing yet still gets a constitution.

    SOUL.md is not tracked, so a new checkout has only the shared file and the
    template. Joined, they must carry every section and compose for everyone."""
    from compose import SOUL_LOCAL_TEMPLATE, SOUL_SHARED

    assert SOUL_SHARED.exists() and SOUL_LOCAL_TEMPLATE.exists()
    text = SOUL_SHARED.read_text(encoding="utf-8") + SOUL_LOCAL_TEMPLATE.read_text(encoding="utf-8")
    for audience in AUDIENCES:
        compose(text, audience)
    assert "## Priorities, in order" in text


def test_the_fallback_join_ships_no_editing_note_and_drifts_nothing(monkeypatch):
    """`test_an_editing_note_never_reaches_the_prompt` covers the *preamble*,
    which is the only place a comment was expected to be. The template carries
    one too, and joining the file whole dropped its title and comment into the
    body of the last shared section — past the preamble stripper, into every
    audience's constitution, and reported by `shared_sections_drifted()` as
    soon as a box wrote the join out as its SOUL.md."""
    import compose as c

    monkeypatch.setattr(c, "SOUL_MD", c.HERE / "proposals" / "no-such-SOUL.md")
    text = c.soul_text()
    assert "## The owner's rulebook" in text, "the local sections have to survive"
    assert text.count("# SOUL.md") == 1, "the template's own title came along"
    # The shared file's own comment sits in the preamble, where the stripper
    # reaches it; the template's sat in a section body, where it does not.
    for audience in AUDIENCES:
        assert "<!--" not in compose(text, audience), f"editing note reached {audience}"
    scope = {s.heading: s.body for s in c.sections(text)}["Scope of this file"]
    canonical = {s.heading: s.body
                 for s in c.sections(c.SOUL_SHARED.read_text(encoding="utf-8"))}
    assert scope == canonical["Scope of this file"]


def test_a_shared_section_cannot_drift_on_one_box():
    """The reason the file is split at all: the sections that are the same
    everywhere are checkable, so editing one locally fails here instead of
    diverging quietly between two machines."""
    from compose import shared_sections_drifted

    assert shared_sections_drifted() == []


def test_a_reflowed_shared_section_is_not_drift_but_a_changed_word_is(monkeypatch, tmp_path):
    """Two boxes reformat their own SOUL.md at different times: line breaks alone are
    not drift, nor a stale word (composing takes the shared text); a missing section is."""
    import compose as c

    shared = c.sections(c.COMMENT.sub("", c.SOUL_SHARED.read_text(encoding="utf-8")))
    assert shared, "the template has shared sections"
    first = shared[0]
    words = first.body.split()
    assert len(words) > 3, "the first shared section has text to reflow"
    template = c.SOUL_SHARED.read_text(encoding="utf-8")
    wrapped = lambda ws: template.replace(  # noqa: E731
        first.body.strip("\n"), "\n".join(" ".join(ws[i:i + 3]) for i in range(0, len(ws), 3)), 1)
    assert wrapped(words) != template, "the rewrap changed the file"
    soul = tmp_path / "SOUL.md"
    monkeypatch.setattr(c, "SOUL_MD", soul)
    soul.write_text(wrapped(words), encoding="utf-8")
    assert c.shared_sections_drifted() == []
    soul.write_text(wrapped(words[:-1] + [words[-1] + "x"]), encoding="utf-8")
    assert c.shared_sections_drifted() == []
    soul.write_text(template.replace(f"## {first.heading}\n", "## Renamed here\n", 1), encoding="utf-8")
    assert c.shared_sections_drifted() == [first.heading]


def test_an_editing_note_never_reaches_the_prompt():
    """SOUL.md opens with an HTML comment explaining the split. The preamble is
    shipped verbatim at the top of the system prompt, so the comment has to be
    stripped or the model reads it as an instruction."""
    text = "# T\n\n<!-- do not ship me -->\n\nReal preamble.\n\n## S\n\nBody.\n"
    assert "do not ship me" not in preamble(text)
    assert "Real preamble." in preamble(text)
    assert "do not ship me" not in compose(text, "owner")


STRAY_FENCE = "# T\n\n## Intro\nhi\n\n```\nstray fence\n\n## owner\nSECRET\n"


def test_unclosed_fence_raises_instead_of_leaking_owner_section():
    with pytest.raises(ComposeError, match="fence"):
        compose(STRAY_FENCE, "unknown")


def test_check_surfaces_an_unclosed_fence():
    from compose import check

    with pytest.raises(ComposeError, match="fence"):
        check(STRAY_FENCE)


def test_a_box_soul_md_takes_every_shared_section_from_the_tracked_file(monkeypatch, tmp_path):
    """A SOUL.md written out once kept its shared sections frozen, so a new shared
    paragraph never reached that box's persona; local sections stay as written."""
    import compose as c

    shared = c.sections(c.COMMENT.sub("", c.SOUL_SHARED.read_text(encoding="utf-8")))
    assert len(shared) >= 2, "the template has shared sections"
    stale = "\n\n".join(f"## {s.heading}\n\nold words" for s in shared)
    soul = tmp_path / "SOUL.md"
    soul.write_text(f"# SOUL.md\n\nPreamble.\n\n{stale}\n\n## Mine\n\nmy own words\n", encoding="utf-8")
    monkeypatch.setattr(c, "SOUL_MD", soul)
    text = c.soul_text()
    assert "old words" not in text
    assert all(s.body in text for s in shared)
    assert "Preamble." in text and "## Mine\n\nmy own words" in text
