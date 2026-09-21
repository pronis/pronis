"""Composing the constitution for one audience at a time.

The assertions that matter here are the negative ones: a section carries an
audience line so that some audiences do *not* get it, and a composer that
silently passed everything through would look identical to a working one from
inside a turn.
"""

from __future__ import annotations

import pytest

from compose import (
    AUDIENCES,
    ComposeError,
    audiences_of,
    compose,
    preamble,
    sections,
)

SOUL = """# SOUL.md — constitution

Preamble, which everyone gets.

## Priorities, in order

**Audience:** owner, trusted, unknown, judge, synth.

1. Do no harm.

## Working with the owner

**Audience:** owner.

- Partner, not assistant.

## What you are running on

**Audience:** owner.

Memory is five stores behind one interface.

## Seeding

**Audience:** none.

Provenance for a human reader.
"""


def test_every_audience_is_a_tier_or_a_lane():
    """The vocabulary is the fork's TrustTier plus the two loopless lanes —
    never a sixth name invented here."""
    assert AUDIENCES == ("owner", "trusted", "unknown", "judge", "synth")


def test_sections_are_parsed_with_their_audiences():
    parsed = sections(SOUL)
    assert [s.heading for s in parsed] == [
        "Priorities, in order", "Working with the owner",
        "What you are running on", "Seeding",
    ]
    assert audiences_of(parsed[0]) == frozenset(AUDIENCES)
    assert audiences_of(parsed[3]) == frozenset()


def test_the_preamble_reaches_every_audience():
    """Text above the first heading belongs to the file, not to a section."""
    for audience in AUDIENCES:
        assert "Preamble, which everyone gets." in compose(SOUL, audience)


def test_an_audience_gets_only_its_own_sections():
    owner = compose(SOUL, "owner")
    assert "Do no harm" in owner and "Memory is five stores" in owner

    unknown = compose(SOUL, "unknown")
    assert "Do no harm" in unknown
    assert "Memory is five stores" not in unknown, "the box's map reached a stranger"
    assert "Partner, not assistant" not in unknown


def test_a_section_for_nobody_reaches_nobody():
    for audience in AUDIENCES:
        assert "Provenance for a human reader" not in compose(SOUL, audience)


def test_the_audience_line_itself_never_ships():
    """It is filing, not instruction: a model told "Audience: owner" learns
    nothing it can act on and may well act on it wrongly."""
    for audience in AUDIENCES:
        assert "**Audience:**" not in compose(SOUL, audience)


def test_an_unknown_audience_is_refused_rather_than_composed_empty():
    with pytest.raises(ComposeError, match="not an audience"):
        compose(SOUL, "root")


def test_a_section_with_no_audience_line_is_refused():
    """The failure mode this guards is a new section nobody tagged silently
    reaching everyone — or nobody. Either way it must be loud."""
    with pytest.raises(ComposeError, match="no \\*\\*Audience:\\*\\* line"):
        compose(SOUL.replace("**Audience:** owner.\n\n- Partner", "- Partner"), "owner")


def test_an_unparseable_audience_name_is_refused():
    with pytest.raises(ComposeError, match="not an audience"):
        compose(SOUL.replace("**Audience:** owner.", "**Audience:** admin."), "owner")


def test_the_real_soul_and_user_compose_for_every_audience():
    """The shipped files, not a fixture: every section tagged, every name known."""
    from compose import SOUL_MD, user_source

    for path in (SOUL_MD, user_source()):
        text = path.read_text(encoding="utf-8")
        for audience in AUDIENCES:
            compose(text, audience)  # raises on an untagged or misspelled section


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


def test_an_editing_note_never_reaches_the_prompt():
    """SOUL.md opens with an HTML comment explaining the split. The preamble is
    shipped verbatim at the top of the system prompt, so the comment has to be
    stripped or the model reads it as an instruction."""
    text = "# T\n\n<!-- do not ship me -->\n\nReal preamble.\n\n## S\n\n**Audience:** owner.\n\nBody.\n"
    assert "do not ship me" not in preamble(text)
    assert "Real preamble." in preamble(text)
    assert "do not ship me" not in compose(text, "owner")
