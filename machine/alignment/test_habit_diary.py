"""habit_diary.py: append-only recording, the two-floor graduation rule (N
occurrences over >= M days, both from config), the 30-day suppression
expiry it inherits from `memory_policy.SUPPRESSION_DAYS`, and the listing
page Spec 5 requires.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from habit_diary import (
    GraduationConfig,
    HabitDiary,
    HabitEntry,
    graduation_candidates,
    habit_listing_page,
    stage_graduation,
)
from memory_policy import SUPPRESSION_DAYS, MemoryPolicy

CONFIG_PATH = Path(__file__).parent / "config.example.toml"


def _entry(pattern: str, day: int, kind: str = "correction") -> HabitEntry:
    return HabitEntry(
        pattern=pattern,
        kind=kind,
        detail=f"day {day} instance",
        ts=datetime(2026, 9, 1, tzinfo=UTC) + timedelta(days=day),
    )


def test_diary_is_append_only(tmp_path):
    diary = HabitDiary(tmp_path / "habits.jsonl")
    diary.record(_entry("no git commit -a", 0))
    diary.record(_entry("no git commit -a", 1))
    raw_before = (tmp_path / "habits.jsonl").read_text(encoding="utf-8")
    diary.record(_entry("no git commit -a", 2))
    raw_after = (tmp_path / "habits.jsonl").read_text(encoding="utf-8")
    assert raw_after.startswith(raw_before)
    assert len(diary.entries()) == 3


def test_graduation_config_reads_numbers_from_the_example_config():
    config = GraduationConfig.from_toml(CONFIG_PATH)
    assert config.min_occurrences == 3
    assert config.min_days == 7


def test_graduation_needs_both_floors_not_either():
    config = GraduationConfig(min_occurrences=3, min_days=7)
    now = datetime(2026, 9, 10, tzinfo=UTC)

    # Three occurrences, all in one sitting: fails the day-span floor.
    same_day = [_entry("p", 0, "override") for _ in range(3)]
    assert graduation_candidates(same_day, config, now) == []

    # Spread over more than a week, but only two occurrences: fails the count floor.
    two_spread = [_entry("p", 0), _entry("p", 8)]
    assert graduation_candidates(two_spread, config, now) == []

    # Three occurrences spread over more than a week: clears both floors.
    enough = [_entry("p", 0), _entry("p", 4), _entry("p", 8)]
    candidates = graduation_candidates(enough, config, now)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.pattern == "p"
    assert candidate.occurrences == 3


def test_graduation_drops_a_currently_suppressed_pattern():
    config = GraduationConfig(min_occurrences=2, min_days=1)
    now = datetime(2026, 9, 10, tzinfo=UTC)
    entries = [_entry("p", 0), _entry("p", 5)]
    assert graduation_candidates(entries, config, now, suppressed_patterns={"p"}) == []
    assert graduation_candidates(entries, config, now, suppressed_patterns=set()) != []


def test_stage_graduation_always_stages_never_installs():
    config = GraduationConfig(min_occurrences=2, min_days=1)
    now = datetime(2026, 9, 10, tzinfo=UTC)
    candidate = graduation_candidates([_entry("p", 0), _entry("p", 5)], config, now)[0]
    policy = MemoryPolicy(now=lambda: now)
    proposal = stage_graduation(candidate, policy)
    assert proposal.expires_at - proposal.staged_at == timedelta(days=SUPPRESSION_DAYS)
    assert proposal in policy.staged
    # Never auto-approved: the write reaching the store would need OWNER_DECISION
    # provenance and a decision_ref, neither of which stage_graduation sets.
    assert not policy.allows(proposal.write)


def test_habit_listing_page_lists_candidates_and_staged_with_dates():
    config = GraduationConfig(min_occurrences=2, min_days=1)
    now = datetime(2026, 9, 10, tzinfo=UTC)
    candidates = graduation_candidates([_entry("p", 0), _entry("p", 5)], config, now)
    policy = MemoryPolicy(now=lambda: now)
    staged = [stage_graduation(c, policy) for c in candidates]
    page = habit_listing_page(candidates, staged, now)
    assert "# Habit diary" in page
    assert "## Approaching graduation" in page
    assert "## Staged proposals" in page
    assert "p — 2x, 2026-09-01 to 2026-09-06" in page
    assert "staged 2026-09-10" in page
    assert "expires 2026-10-10" in page


def test_habit_listing_page_reads_in_a_minute_when_empty():
    now = datetime(2026, 9, 10, tzinfo=UTC)
    page = habit_listing_page([], [], now)
    assert "(none)" in page


def test_graduation_config_requires_both_numbers(tmp_path):
    incomplete = tmp_path / "incomplete.toml"
    incomplete.write_text("[habit_diary]\nmin_occurrences = 3\n", encoding="utf-8")
    with pytest.raises(KeyError):
        GraduationConfig.from_toml(incomplete)
