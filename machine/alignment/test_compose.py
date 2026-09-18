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
