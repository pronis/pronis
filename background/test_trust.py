"""The trust dial table, the soft budget line, and the proactive-item cap.

Pure functions, no fakes needed — dream_tick's own tests cover the wiring.
"""

from __future__ import annotations

import math
import tomllib
from pathlib import Path

import pytest
from openjarvis.core.config import load_config

from trust import (
    DREAM_TOML,
    claude_acts,
    MAX_CAP_USD,
    SOFT_BUDGET_RATIO,
    TRUST_TABLE,
    CloudCaps,
    Dial,
    TriggerKind,
    budget_for,
    cap_proactive_items,
    caps_for,
    daily_budget_mode,
    effective_dial,
    lock_unsafe,
    set_claude_acts,
    unlock_unsafe,
    unsafe_unlocked,
    load_dream,
    read_overrides,
    security_toml,
    should_report,
    valid_cap,
)


def test_every_dial_is_in_the_table_with_no_dial_exceeding_the_proactive_cap():
    assert set(TRUST_TABLE) == {
        Dial.OBSERVER,
        Dial.ASSISTANT,
        Dial.PARTNER,
        Dial.EXPERIMENTAL,
    }
    for budget in TRUST_TABLE.values():
        assert budget.max_proactive_items <= 1


def test_every_dial_presets_all_three_caps_and_experimental_is_capped_too():
    """The dial presets what a level may spend per task, per day and per month
    (2026-09-17). A tick is not one of those periods, which is why the per-tick
    ceiling it replaced could not be reasoned about; and Experimental — the
    position that drops the token stop on purpose — is capped in money like
    every other level."""
    for dial in Dial:
        caps = budget_for(dial).caps
        for name in CloudCaps.FIELDS:
            value = getattr(caps, name)
            assert isinstance(value, float) and value > 0, (dial, name, value)
        assert caps.per_task_usd <= caps.per_day_usd <= caps.per_month_usd, dial
    for name in CloudCaps.FIELDS:
        rising = [getattr(budget_for(dial).caps, name) for dial in Dial]
        assert rising == sorted(rising) and rising[0] < rising[-1], (name, rising)
    # There is no per-tick number left anywhere on a dial.
    assert not hasattr(budget_for(Dial.EXPERIMENTAL), "per_tick_ceiling_usd")
    assert "per_tick" not in str(CloudCaps.FIELDS)


def test_an_owner_cap_wins_per_field_and_the_rest_stay_on_the_preset():
    """He edits one number on one level; the other two must not freeze at
    whatever the preset said the day he edited it."""
    partner = budget_for(Dial.PARTNER).caps
    caps = caps_for(Dial.PARTNER, {"partner": {"per_day_usd": 7.5}})
    assert caps.per_day_usd == 7.5
    assert caps.per_task_usd == partner.per_task_usd
    assert caps.per_month_usd == partner.per_month_usd
    # Another level is untouched by it.
    assert caps_for(Dial.OBSERVER, {"partner": {"per_day_usd": 7.5}}) == budget_for(Dial.OBSERVER).caps
    assert caps_for(Dial.PARTNER) == partner


def test_unusable_caps_are_ignored_rather_than_taking_the_file_down(tmp_path):
    """A cap that is not a cap leaves that level on its preset. Read on every
    tick and every budget poll, so a bad line must never be a tick that cannot
    start."""
    toml = tmp_path / "dream.toml"
    toml.write_text(
        "[operator.budget.partner]\n"
        "per_day_usd = 7.5\n"
        "per_task_usd = -1\n"
        "per_month_usd = 99999\n"
        "\n[operator.budget.observer]\n"
        'per_day_usd = "free"\n'
    )
    overrides = read_overrides(toml)
    assert overrides == {"partner": {"per_day_usd": 7.5}}
    assert caps_for(Dial.OBSERVER, overrides) == budget_for(Dial.OBSERVER).caps
    assert read_overrides(tmp_path / "absent.toml") == {}
    for bad in ("2.5", -1, 0, 5000.0, True, float("inf"), float("nan"), []):
        with pytest.raises(ValueError):
            valid_cap(bad)


def test_experimental_is_the_only_dial_with_no_daily_token_stop():
    for dial in (Dial.OBSERVER, Dial.ASSISTANT, Dial.PARTNER):
        assert budget_for(dial).daily_tokens is not None
    budget = budget_for(Dial.EXPERIMENTAL)
    assert budget.daily_tokens is None
    # No number means no line of any kind: not the soft one, not the hard
    # one, and not the `inf` that an unreadable spend figure answers with.
    assert daily_budget_mode(0, budget) == "normal"
    assert daily_budget_mode(10**12, budget) == "normal"
    assert daily_budget_mode(math.inf, budget) == "normal"
    assert daily_budget_mode(10**12, budget, soft_ratio=0.01) == "normal"


def test_experimental_is_the_only_dial_that_skips_local_permissions():
    for dial in (Dial.OBSERVER, Dial.ASSISTANT, Dial.PARTNER):
        assert budget_for(dial).skip_local_permissions is False
    assert budget_for(Dial.EXPERIMENTAL).skip_local_permissions is True
    # It does not loosen the gateway's own bars past Partner's — only the
    # local Claude Code launcher changes.
    assert budget_for(Dial.EXPERIMENTAL).approval_bars == budget_for(Dial.PARTNER).approval_bars


def test_observer_auto_approves_nothing_and_never_surfaces_unprompted():
    observer = budget_for(Dial.OBSERVER)
    assert observer.auto_approve_tiers == frozenset()
    assert observer.max_proactive_items == 0
    assert observer.auto_approves("review") is False


def test_partner_has_the_largest_ceiling_and_widest_auto_approve():
    assistant, partner = budget_for(Dial.ASSISTANT), budget_for(Dial.PARTNER)
    assert partner.caps.per_day_usd > assistant.caps.per_day_usd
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


def test_security_toml_parses_and_its_bars_are_the_dial_table():
    expected = {
        Dial.OBSERVER: ("write", "none", "none"),
        Dial.ASSISTANT: ("write", "read", "none"),
        Dial.PARTNER: ("write", "write", "read"),
        Dial.EXPERIMENTAL: ("write", "write", "read"),
    }
    for dial in Dial:
        parsed = tomllib.loads(security_toml(dial))
        policy = parsed["security"]["approval_policy"]
        assert policy["enabled"] is True
        interactive, autonomous, headless = expected[dial]
        assert (policy["interactive"], policy["autonomous"], policy["headless"]) == (
            interactive,
            autonomous,
            headless,
        )
        bars = budget_for(dial).approval_bars
        assert (bars.interactive, bars.autonomous, bars.headless) == expected[dial]
        assert policy["sandboxed"] == bars.sandboxed == (
            "none" if dial is Dial.OBSERVER else "destructive"
        )
        # ACP requests are judged in the autonomous context, never as the owner at a TTY.
        assert parsed["acp"]["permissions"] == {"enabled": True, "context": "autonomous"}
        # D.17: an engine that answers /v1/approvals/<id>/approve to anyone has
        # no gate at all, whatever the bars above say. Every dial writes both.
        assert parsed["security"]["require_auth"] is True
        assert parsed["security"]["policy_decide_endpoint"] is True
        # The cockpit alone may loosen the coding agent's gate; the agent's
        # own child authenticates as `surface` and must not be on this list.
        assert parsed["security"]["policy_write_principals"] == ["cockpit"]


@pytest.mark.parametrize("dial", list(Dial))
def test_security_toml_round_trips_through_the_real_config_loader(dial, tmp_path, monkeypatch):
    """The 2026-09-07 bug: the fork's loader skipped the ``[acp]`` table, so
    written permissions never reached ``cfg.acp`` even though the TOML itself
    was correct. Load the printed TOML with the engine's own loader, not
    tomllib, so a regression here is caught the way the bug actually hid.
    """
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "openjarvis-home"))
    config_path = tmp_path / "config.toml"
    config_path.write_text(security_toml(dial), encoding="utf-8")

    cfg = load_config(config_path)

    bars = budget_for(dial).approval_bars
    policy = cfg.security.approval_policy
    assert policy.enabled is True
    assert (policy.interactive, policy.autonomous, policy.headless) == (
        bars.interactive,
        bars.autonomous,
        bars.headless,
    )
    assert policy.sandboxed == bars.sandboxed
    assert cfg.acp.permissions.enabled is True
    assert cfg.security.require_auth is True
    assert cfg.security.policy_decide_endpoint is True
    assert cfg.security.policy_write_principals == ["cockpit"]
    assert cfg.acp.permissions.context == "autonomous"
    # Both default false in the fork and neither varies with the dial: a fresh
    # box is safe before anyone tunes it, and MCP results from a server running
    # on this machine are not treated as the outside world (D.11, D.12).
    assert cfg.security.taint_tracking is True
    assert cfg.security.trust_local_mcp is True


def test_no_dial_lowers_the_bar_of_a_less_trusted_one():
    try:
        from openjarvis.security.approval_policy import CLASSES
    except ImportError:  # gate venv absent — the order is the engine's, copied
        CLASSES = ("read", "write", "network", "install", "destructive")
    rank = {"none": -1, **{cls: i for i, cls in enumerate(CLASSES)}}
    ladder = [Dial.OBSERVER, Dial.ASSISTANT, Dial.PARTNER, Dial.EXPERIMENTAL]
    assert set(ladder) == set(Dial)
    for context in ("interactive", "autonomous", "headless", "sandboxed"):
        bars = [getattr(budget_for(dial).approval_bars, context) for dial in ladder]
        ranks = [rank[bar] for bar in bars]
        assert ranks == sorted(ranks), (context, bars)


def _surface(name: str, monkeypatch):
    """One hai-surface module, imported as part of its package: the modules
    import their siblings (`dreamfile`), so a file loaded alone cannot run."""
    import importlib
    import sys

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parent.parent / "hai-surface/src"))
    # The root's `surface/` checkout folder, imported earlier as a namespace package, hides the real one.
    if getattr(sys.modules.get("surface"), "__file__", True) is None:
        monkeypatch.delitem(sys.modules, "surface")
    return importlib.import_module(f"hai_surface.{name}")


def test_the_surfaces_restated_caps_are_still_this_tables(monkeypatch):
    """hai-surface's venv cannot import hai-os, so `caps.py` restates the
    money of every level. This repo's venv can read both, so this is where a
    table edited here but not there is caught (hai-surface/CLAUDE.md)."""
    surface = _surface("caps", monkeypatch)
    assert set(surface.PRESETS) == {dial.value for dial in Dial}
    for dial in Dial:
        assert surface.PRESETS[dial.value] == budget_for(dial).caps.as_dict(), dial
    assert surface.FIELDS == CloudCaps.FIELDS
    assert surface.MAX_CAP_USD == MAX_CAP_USD


def test_the_surfaces_restated_bars_are_still_this_tables(monkeypatch):
    """A dial click sets the engine's bars from `dial.py`'s copy of them."""
    from dataclasses import asdict

    surface = _surface("dial", monkeypatch)
    assert set(surface.BARS) == {dial.value for dial in Dial}
    for dial in Dial:
        assert surface.BARS[dial.value] == asdict(budget_for(dial).approval_bars), dial


def test_the_owner_s_overlay_wins_over_the_tracked_dream_toml(tmp_path):
    """D.59: the tracked file is the default, `dream.local.toml` is the owner's."""
    tracked = tmp_path / "dream.toml"
    tracked.write_text('[operator.gates]\ndial = "assistant"\nafk_minutes = 10.0\n')
    assert load_dream(tracked)["operator"]["gates"]["dial"] == "assistant"

    (tmp_path / "dream.local.toml").write_text(
        '[operator.gates]\ndial = "experimental"\n\n'
        "[operator.budget.experimental]\nper_day_usd = 2.0\n"
    )

    assert load_dream(tracked)["operator"]["gates"] == {"dial": "experimental", "afk_minutes": 10.0}
    assert read_overrides(tracked) == {"experimental": {"per_day_usd": 2.0}}


def test_a_broken_overlay_yields_the_lowest_caps_not_the_presets(tmp_path, capsys):
    tracked = tmp_path / "dream.toml"
    tracked.write_text('[operator.budget.partner]\nper_day_usd = 1.5\n')
    (tmp_path / "dream.local.toml").write_text("this is [not toml")
    lowest = budget_for(Dial.OBSERVER).caps
    overrides = read_overrides(tracked)
    assert set(overrides) == {dial.value for dial in Dial}
    for dial in Dial:
        assert caps_for(dial, overrides) == lowest
    assert (lowest.per_task_usd, lowest.per_day_usd, lowest.per_month_usd) == (0.05, 0.25, 2.0)
    assert "unreadable" in capsys.readouterr().err


def test_unsafe_is_locked_until_the_flag_is_written_and_locks_again(tmp_path, monkeypatch):
    monkeypatch.setenv("HAI_UNSAFE_UNLOCK_FILE", str(tmp_path / "cfg" / "unsafe-unlocked"))
    assert not unsafe_unlocked()
    assert effective_dial(Dial.EXPERIMENTAL) is Dial.PARTNER
    assert effective_dial(Dial.ASSISTANT) is Dial.ASSISTANT
    unlock_unsafe()
    assert unsafe_unlocked()
    assert effective_dial(Dial.EXPERIMENTAL) is Dial.EXPERIMENTAL
    assert not list((tmp_path / "cfg").glob("*.tmp"))
    lock_unsafe()
    lock_unsafe()  # a second lock is not an error
    assert effective_dial(Dial.EXPERIMENTAL) is Dial.PARTNER


def test_claude_may_act_only_when_turned_on_and_the_dial_is_on_unsafe(tmp_path, monkeypatch):
    monkeypatch.setenv("HAI_UNSAFE_UNLOCK_FILE", str(tmp_path / "unsafe-unlocked"))
    monkeypatch.setenv("HAI_CLAUDE_ACTS_FILE", str(tmp_path / "cfg" / "claude-acts"))
    dream = tmp_path / "dream.toml"
    dream.write_text('[operator.gates]\ndial = "assistant"\n')
    local = tmp_path / "dream.local.toml"
    local.write_text('[operator.gates]\ndial = "experimental"\n')
    unlock_unsafe()
    assert not claude_acts(dream)  # off until turned on, even on unsafe
    set_claude_acts(True)
    assert claude_acts(dream)
    lock_unsafe()
    assert not claude_acts(dream)  # a locked unsafe runs as partner
    unlock_unsafe()
    local.write_text('[operator.gates]\ndial = "partner"\n')
    assert not claude_acts(dream)
    local.write_text("not toml [")
    assert not claude_acts(dream)  # unreadable is off
    local.unlink()
    assert not claude_acts(dream)
    local.write_text('[operator.gates]\ndial = "experimental"\n')
    assert claude_acts(dream)
    set_claude_acts(False)
    set_claude_acts(False)
    assert not claude_acts(dream)


def test_the_tracked_dial_is_read_where_the_cockpit_writes_it():
    assert "dial" in load_dream(DREAM_TOML)["operator"]["gates"]
