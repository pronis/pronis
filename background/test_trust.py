"""The trust dial table, the soft budget line, and the proactive-item cap.

Pure functions, no fakes needed — dream_tick's own tests cover the wiring.
"""

from __future__ import annotations

from trust import (
    SOFT_BUDGET_RATIO,
    TRUST_TABLE,
    Dial,
    TriggerKind,
    budget_for,
    cap_proactive_items,
    daily_budget_mode,
    should_report,
)


def test_every_dial_is_in_the_table_with_no_dial_exceeding_the_proactive_cap():
    assert set(TRUST_TABLE) == {Dial.OBSERVER, Dial.ASSISTANT, Dial.PARTNER}
    for budget in TRUST_TABLE.values():
        assert budget.max_proactive_items <= 1


def test_observer_auto_approves_nothing_and_never_surfaces_unprompted():
    observer = budget_for(Dial.OBSERVER)
    assert observer.auto_approve_tiers == frozenset()
    assert observer.max_proactive_items == 0
    assert observer.auto_approves("review") is False


def test_partner_has_the_largest_ceiling_and_widest_auto_approve():
    assistant, partner = budget_for(Dial.ASSISTANT), budget_for(Dial.PARTNER)
    assert partner.per_tick_ceiling_usd > assistant.per_tick_ceiling_usd
    assert partner.daily_tokens > assistant.daily_tokens
    assert partner.auto_approve_tiers >= assistant.auto_approve_tiers
    assert partner.auto_approves("review") and not assistant.auto_approves("review")


def test_daily_budget_mode_normal_terse_blocked():
    budget = budget_for(Dial.ASSISTANT)
    assert daily_budget_mode(0, budget) == "normal"
    assert daily_budget_mode(budget.daily_tokens * SOFT_BUDGET_RATIO, budget) == "terse"
    assert daily_budget_mode(budget.daily_tokens, budget) == "blocked"
    assert daily_budget_mode(budget.daily_tokens * 2, budget) == "blocked"


def test_daily_budget_mode_soft_ratio_is_the_only_extra_knob():
    budget = budget_for(Dial.PARTNER)
    just_under_default_soft_line = budget.daily_tokens * SOFT_BUDGET_RATIO - 1
    assert daily_budget_mode(just_under_default_soft_line, budget) == "normal"
    assert daily_budget_mode(just_under_default_soft_line, budget, soft_ratio=0.1) == "terse"


def test_cap_proactive_items_trims_and_counts_the_drop():
    kept, dropped = cap_proactive_items(["a", "b", "c"], budget_for(Dial.ASSISTANT))
    assert kept == ["a"]
    assert dropped == 2

    kept, dropped = cap_proactive_items(["a"], budget_for(Dial.OBSERVER))
    assert kept == []
    assert dropped == 1

    kept, dropped = cap_proactive_items([], budget_for(Dial.PARTNER))
    assert kept == []
    assert dropped == 0


def test_cron_always_reports_heartbeat_only_when_actionable():
    assert should_report(TriggerKind.CRON, actionable=False) is True
    assert should_report(TriggerKind.CRON, actionable=True) is True
    assert should_report(TriggerKind.HEARTBEAT, actionable=False) is False
    assert should_report(TriggerKind.HEARTBEAT, actionable=True) is True
