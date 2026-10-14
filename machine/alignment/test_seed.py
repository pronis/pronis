"""seed.py: every quote it pulls carries a checkable source:line, and it
refuses to seed silence rather than produce an empty addendum.

Runs against the live `~/.claude/CLAUDE.md` and the writing-style skill —
both files RULES.md names as legitimate, non-vault sources — so this only
asserts properties of the extraction mechanism, never byte-equality against
either file's current prose: that content is expected to keep moving, the
citation contract around it is not.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import seed

pytestmark = pytest.mark.skipif(
    not seed.CLAUDE_MD.is_file() or not seed.VOICE_SKILL.is_file(),
    reason="seed.py's sources are outside this repo; skip where they don't exist",
)

PROPOSALS = Path(__file__).parent / "proposals"

#: USER.md and SEEDING.md describe one particular person — they are generated
#: from that person's own global configuration and are not tracked, so a
#: checkout belonging to anyone else has neither. Only the template is shipped.
owner_proposals_only = pytest.mark.skipif(
    not (PROPOSALS / "USER.md").is_file()
    or not (PROPOSALS / "SEEDING.md").is_file()
    or not (PROPOSALS / "SOUL.md").is_file(),
    reason="USER.md and SEEDING.md are per-owner and untracked",
)


def test_extract_section_cites_source_and_line():
    quotes = seed.extract_section(seed.CLAUDE_MD, seed.CLAUDE_MD_DISPLAY, seed.SOUL_SECTIONS[0])
    assert quotes
    for quote in quotes:
        assert quote.source == seed.CLAUDE_MD_DISPLAY
        assert quote.line >= 1
        cited = quote.cited()
        assert cited.startswith("> ")
        assert cited.endswith(f"{seed.CLAUDE_MD_DISPLAY}:{quote.line}")


def test_extract_section_missing_heading_raises():
    with pytest.raises(ValueError, match="not found"):
        seed.extract_section(seed.CLAUDE_MD, seed.CLAUDE_MD_DISPLAY, "No Such Heading At All")


def test_extract_section_matches_the_source_lines_verbatim():
    quotes = seed.extract_section(seed.VOICE_SKILL, seed.VOICE_SKILL_DISPLAY, seed.VOICE_SECTION)
    lines = seed.VOICE_SKILL.read_text(encoding="utf-8").splitlines()
    for quote in quotes:
        assert lines[quote.line - 1].strip() == quote.text


def test_seed_addendum_refuses_to_seed_nothing():
    with pytest.raises(ValueError, match="no quotes"):
        seed.seed_addendum("empty", [])


@pytest.mark.parametrize(
    "seeder",
    [seed.seed_user_addendum, seed.seed_soul_addendum, seed.seed_voice_addendum],
)
def test_each_addendum_cites_every_line(seeder):
    text = seeder()
    assert text.startswith("## Seeded from")
    quote_lines = [line for line in text.splitlines() if line.startswith(">")]
    citation_lines = [line for line in text.splitlines() if line.strip().startswith("—")]
    assert quote_lines and len(quote_lines) == len(citation_lines)
    for citation in citation_lines:
        source_and_line = citation.strip().lstrip("—").strip()
        source, _, line = source_and_line.rpartition(":")
        assert source
        assert line.isdigit()


@owner_proposals_only
def test_soul_and_user_proposals_point_at_the_seeding_evidence():
    here = Path(__file__).parent
    soul = (here / "proposals" / "SOUL.md").read_text(encoding="utf-8")
    user = (here / "proposals" / "USER.md").read_text(encoding="utf-8")
    seeding = (here / "proposals" / "SEEDING.md").read_text(encoding="utf-8")
    assert "<!-- Seeding:" in soul
    assert "<!-- Seeding:" in user
    assert "proposals/SEEDING.md" in soul
    assert "proposals/SEEDING.md" in user
    assert seeding.count("— ~/.claude/") > 0
