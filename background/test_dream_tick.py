"""One full dream tick against fakes, and each refusal on its own.

Nothing here reaches a network, a real vault, a real anneal or the real
Conductor.md — a task's sandbox has its own network namespace, and the review
directory, the conductor file and the state file are all tmp_path.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

import dream_tick
from dream_tick import (
    AUTO_APPROVE_EVENT,
    CostCeilingReached,
    CostLedger,
    DreamPorts,
    Episode,
    GitReviewDir,
    ReviewPass,
    Suppression,
    TickBlocked,
    TickConfig,
    TickState,
    append_parked_line,
    check_gates,
    episodes_from_failures,
    land_wrap,
    mechanical_checklist,
    proposal_text,
    run_tick,
    state_from_json,
    state_to_json,
    suppression_page,
)
from hooks_policy import LayerPaths
from memory_policy import MemoryWrite, Provenance, StagedProposal, Target
from trust import Dial, TriggerKind, budget_for, caps_for

NOW = datetime(2026, 9, 4, 3, 0, tzinfo=UTC)


# --------------------------------------------------------------------------
# Fakes
# --------------------------------------------------------------------------


class FakeTrace:
    def __init__(self, trace_id, result, started_at, artefacts=()):
        self.trace_id = trace_id
        self.result = result
        self.query = ""
        self.started_at = started_at
        self.metadata = {"loaded_artefacts": list(artefacts)}


class FakeTraceStore:
    def __init__(self, traces):
        self._traces = traces
        self.calls = []

    def list_traces(self, *, outcome=None, since=None, **_):
        self.calls.append((outcome, since))
        return [t for t in self._traces if since is None or t.started_at >= since]


class FakeObsidian:
    """Stands in for the Obsidian Local REST plugin."""

    def __init__(self):
        self.notes = {}

    def put_note(self, path, content):
        self.notes[path] = content


class FakeAnneal:
    """The anneal MCP session. `hang` names the step that never returns."""

    def __init__(self, hang=None):
        self.hang = hang
        self.calls = []

    def prepare_wrap(self, timeout):
        self.calls.append("prepare_wrap")
        if self.hang == "prepare_wrap":
            raise TimeoutError(f"no answer in {timeout}s")
        return "wrap-token-1"

    def compress(self, wrap_token, timeout):
        self.calls.append("compress")
        if self.hang == "compress":
            raise TimeoutError(f"no answer in {timeout}s")
        if self.hang == "compress_error":
            raise RuntimeError("anneal MCP session dropped")
        return "" if self.hang == "compress_empty" else "compressed summary"

    def save_continuity(self, summary, wrap_token, timeout):
        self.calls.append("save_continuity")
        self.saved = (summary, wrap_token)


class FakeAction:
    def __init__(self, action_id):
        self.id = action_id


class FakeApprovalStore:
    def __init__(self):
        self.queued = []

    def queue_action(self, **kwargs):
        self.queued.append(kwargs)
        return FakeAction(f"act{len(self.queued)}")


class FakeEdit:
    def __init__(self, edit_id, target):
        self.id = edit_id
        self.target = target
        self.rationale = "raises the gate score on cluster 3"
        self.references = ["trace-a"]


class FakeSpecSearch:
    def __init__(self, edits):
        self._edits = edits
        self.runs = 0

    def run(self):
        self.runs += 1
        return type("LoopResult", (), {"review_edits": self._edits})()


def make_ports(tmp_path, **overrides):
    traces = overrides.pop(
        "traces",
        FakeTraceStore([FakeTrace("t1", "tool call failed", NOW.timestamp(), ("skills/x/SKILL.md",))]),
    )
    ports = DreamPorts(
        change_gate=overrides.pop("change_gate", lambda: True),
        afk_gate=overrides.pop("afk_gate", lambda: True),
        cost_so_far=overrides.pop("cost_so_far", lambda: 0.0),
        briefing=overrides.pop("briefing", lambda: "# Briefing\n\n- two syncs landed https://example.invalid/a\n"),
        obsidian=overrides.pop("obsidian", FakeObsidian()),
        traces=traces,
        review=overrides.pop("review", GitReviewDir(tmp_path / "review")),
        reviewer=overrides.pop("reviewer", ReviewPass(generator_family="nemotron")),
        approvals=overrides.pop("approvals", FakeApprovalStore()),
        now=lambda: NOW,
        **overrides,
    )
    return ports


def make_config(tmp_path, **overrides):
    return TickConfig(
        conductor_path=tmp_path / "Conductor.md",
        review_dir=tmp_path / "review",
        **overrides,
    )


# --------------------------------------------------------------------------
# Gates
# --------------------------------------------------------------------------


def test_change_gate_blocks_before_the_afk_round_trip():
    """The zero-token gate answers first, so a quiet tick never calls AW."""
    afk_calls = []

    def afk():
        afk_calls.append(1)
        return True

    with pytest.raises(TickBlocked) as caught:
        check_gates(
            change_gate=lambda: False,
            afk_gate=afk,
            ledger=CostLedger(1.0, lambda: 0.0),
        )
    assert caught.value.gate == "change"
    assert afk_calls == []


def test_unreachable_activitywatch_blocks_rather_than_assuming_away():
    """C6 answers None when AW cannot answer. None is never a guessed True."""
    with pytest.raises(TickBlocked) as caught:
        check_gates(
            change_gate=lambda: True,
            afk_gate=lambda: None,
            ledger=CostLedger(1.0, lambda: 0.0),
        )
    assert caught.value.gate == "afk"
    assert "cannot answer" in caught.value.detail


def test_owner_present_blocks():
    with pytest.raises(TickBlocked) as caught:
        check_gates(
            change_gate=lambda: True,
            afk_gate=lambda: False,
            ledger=CostLedger(1.0, lambda: 0.0),
        )
    assert caught.value.gate == "afk"


def test_battery_gate_blocks_before_the_afk_round_trip():
    """Same cheap-first ordering as change: a local upower read beats the AW round trip."""
    afk_calls = []

    def afk():
        afk_calls.append(1)
        return True

    with pytest.raises(TickBlocked) as caught:
        check_gates(
            change_gate=lambda: True,
            afk_gate=afk,
            ledger=CostLedger(1.0, lambda: 0.0),
            battery_gate=lambda: False,
        )
    assert caught.value.gate == "battery"
    assert afk_calls == []


# `upower -d` as this Galaxy Book printed it on mains power: the battery sits at its
# charge limit as pending-charge, and a Logitech mouse is a second "battery".
UPOWER_DUMP_ON_MAINS = """\
Device: /org/freedesktop/UPower/devices/battery_BAT1
  native-path:          BAT1
  power supply:         yes
  battery
    state:               pending-charge
    percentage:          89%

Device: /org/freedesktop/UPower/devices/battery_hidpp_battery_0
  model:                MX Vertical Advanced Ergonomic Mouse
  power supply:         no
  battery
    state:               discharging

Daemon:
  daemon-version:  1.91.1
  on-battery:      no
  lid-is-closed:   no
"""


@pytest.mark.parametrize(
    ("stdout", "returncode", "expected"),
    [
        (UPOWER_DUMP_ON_MAINS, 0, True),
        (UPOWER_DUMP_ON_MAINS.replace("on-battery:      no", "on-battery:      yes"), 0, False),
        ("Device: /org/freedesktop/UPower/devices/DisplayDevice\n", 0, None),
        ("", 1, None),
    ],
)
def test_battery_gate_reads_upowers_on_battery_flag(monkeypatch, stdout, returncode, expected):
    """A battery held at its charge limit reads pending-charge while plugged in, which
    skipped every job as "battery" on mains; the daemon's own flag is the AC answer."""
    calls = []

    def fake_run(argv, **_kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(dream_tick.subprocess, "run", fake_run)
    assert dream_tick.upower_battery_gate()() is expected
    assert calls == [["upower", "-d"]]


def test_battery_gate_unknown_blocks_rather_than_assuming_ac():
    with pytest.raises(TickBlocked) as caught:
        check_gates(
            change_gate=lambda: True,
            afk_gate=lambda: True,
            ledger=CostLedger(1.0, lambda: 0.0),
            battery_gate=lambda: None,
        )
    assert caught.value.gate == "battery"
    assert "not assuming AC" in caught.value.detail


def test_signed_in_gate_blocks_when_no_session_is_logged_in():
    with pytest.raises(TickBlocked) as caught:
        check_gates(
            change_gate=lambda: True,
            afk_gate=lambda: True,
            ledger=CostLedger(1.0, lambda: 0.0),
            signed_in_gate=lambda: False,
        )
    assert caught.value.gate == "signed_in"


def test_signed_in_gate_unknown_blocks_rather_than_assuming_signed_in():
    with pytest.raises(TickBlocked) as caught:
        check_gates(
            change_gate=lambda: True,
            afk_gate=lambda: True,
            ledger=CostLedger(1.0, lambda: 0.0),
            signed_in_gate=lambda: None,
        )
    assert caught.value.gate == "signed_in"


def test_default_gates_preserve_the_pre_r9_behaviour():
    """battery_gate and signed_in_gate default to a pass, so an old caller is unaffected."""
    check_gates(change_gate=lambda: True, afk_gate=lambda: True, ledger=CostLedger(1.0, lambda: 0.0))


def test_daily_dollar_cap_blocks_the_tick(tmp_path):
    result = run_tick(
        make_config(tmp_path, dial=Dial.OBSERVER),
        make_ports(tmp_path, cost_so_far=lambda: budget_for(Dial.OBSERVER).caps.per_day_usd),
        TickState(),
    )
    assert result.ran is False
    assert result.blocked_by == "budget"


def test_cap_reached_mid_tick_stops_where_it_is(tmp_path):
    """The briefing is paid for; the steps after it are not attempted."""
    over = budget_for(Dial.ASSISTANT).caps.per_day_usd + 0.05
    spend = iter([0.0, 0.0, over, over, over, over])
    ports = make_ports(tmp_path, cost_so_far=lambda: next(spend))
    result = run_tick(make_config(tmp_path, dial=Dial.ASSISTANT), ports, TickState())
    assert result.ran is True
    assert result.stopped_on_budget is True
    assert result.briefing_commit is not None
    assert result.spec_search_ran is False and result.approvals_queued == []


# --------------------------------------------------------------------------
# R7/R9: the trust dial, the daily soft line, proactive items, reporting
# --------------------------------------------------------------------------


def test_the_dial_decides_the_dollar_cap_the_ledger_holds(tmp_path):
    """A tick given no number is held to its level's own daily cap (2026-09-17).
    Observer's cap with a spend under it runs; the same spend at Observer's cap
    does not, and Partner's cap is far above it."""
    config = TickConfig.from_dial(
        Dial.OBSERVER, conductor_path=tmp_path / "Conductor.md", review_dir=tmp_path / "review"
    )
    assert config.dial is Dial.OBSERVER
    assert config.daily_usd == budget_for(Dial.OBSERVER).caps.per_day_usd
    assert not hasattr(config, "cost_ceiling_usd")

    under = budget_for(Dial.OBSERVER).caps.per_day_usd - 0.01
    assert run_tick(config, make_ports(tmp_path, cost_so_far=lambda: under), TickState()).ran
    over = budget_for(Dial.OBSERVER).caps.per_day_usd
    stopped = run_tick(config, make_ports(tmp_path, cost_so_far=lambda: over), TickState())
    assert stopped.ran is False and stopped.blocked_by == "budget"
    # Partner's own cap is far above that spend — the number really does move
    # with the dial rather than being one constant for every position.
    partner = TickConfig.from_dial(
        Dial.PARTNER, conductor_path=tmp_path / "Conductor.md", review_dir=tmp_path / "review"
    )
    assert run_tick(partner, make_ports(tmp_path, cost_so_far=lambda: over), TickState()).ran
    # And the owner's own number for a level wins over that level's preset —
    # this is the control the cockpit writes into `[operator.budget.<dial>]`.
    his = TickConfig.from_dial(
        Dial.PARTNER,
        conductor_path=tmp_path / "Conductor.md",
        review_dir=tmp_path / "review",
        daily_usd=caps_for(Dial.PARTNER, {"partner": {"per_day_usd": over}}).per_day_usd,
    )
    stopped_at_his = run_tick(his, make_ports(tmp_path, cost_so_far=lambda: over), TickState())
    assert stopped_at_his.ran is False and stopped_at_his.blocked_by == "budget"


def test_daily_budget_hard_stop_blocks_before_any_step_runs(tmp_path):
    config = make_config(tmp_path, dial=Dial.OBSERVER)
    ports = make_ports(tmp_path, daily_tokens_spent=lambda: budget_for(Dial.OBSERVER).daily_tokens)
    result = run_tick(config, ports, TickState())
    assert result.ran is False
    assert result.blocked_by == "daily_budget"


def test_crossing_the_soft_daily_line_sets_terse_mode_without_blocking(tmp_path):
    budget = budget_for(Dial.ASSISTANT)
    config = make_config(tmp_path, dial=Dial.ASSISTANT)
    ports = make_ports(tmp_path, daily_tokens_spent=lambda: budget.daily_tokens * 0.9)
    result = run_tick(config, ports, TickState())
    assert result.ran is True
    assert result.terse_mode is True


def test_under_the_soft_line_is_not_terse(tmp_path):
    budget = budget_for(Dial.ASSISTANT)
    config = make_config(tmp_path, dial=Dial.ASSISTANT)
    ports = make_ports(tmp_path, daily_tokens_spent=lambda: budget.daily_tokens * 0.1)
    result = run_tick(config, ports, TickState())
    assert result.terse_mode is False


def test_proactive_items_are_capped_at_one_even_with_a_proposal_and_a_repo_line(tmp_path):
    """Assistant's table entry allows one; a proposal plus a conductor line is two."""
    config = make_config(tmp_path, dial=Dial.ASSISTANT)
    ports = make_ports(
        tmp_path,
        repo_work=lambda: [("~/Documents/GitHub/pronis", "Retry it", "Read RULES.md first.")],
    )
    result = run_tick(config, ports, TickState())
    assert len(result.proposals) == 1 and len(result.conductor_lines) == 0
    assert result.proactive_items_dropped == 1


def test_observer_dial_drops_every_proactive_item(tmp_path):
    config = make_config(tmp_path, dial=Dial.OBSERVER)
    ports = make_ports(tmp_path)
    result = run_tick(config, ports, TickState())
    assert len(result.proposals) == 0
    assert result.proactive_items_dropped == 1


def test_observer_dial_never_appends_to_the_real_conductor_file(tmp_path):
    """The cap used to run after `_conductor_step` had already written the
    parked line to disk — the gate fired after the side effect it exists to
    prevent. This drives a real Observer tick and reads the real file back."""
    config = make_config(tmp_path, dial=Dial.OBSERVER)
    config.conductor_path.write_text("### Dream proposals\n")
    ports = make_ports(
        tmp_path,
        repo_work=lambda: [("~/Documents/GitHub/pronis", "Retry it", "Read RULES.md first.")],
    )
    run_tick(config, ports, TickState())
    assert config.conductor_path.read_text() == "### Dream proposals\n"


def test_heartbeat_stays_quiet_with_nothing_actionable(tmp_path):
    config = make_config(tmp_path)
    ports = make_ports(
        tmp_path,
        trigger=TriggerKind.HEARTBEAT,
        traces=FakeTraceStore([]),
        reviewer=ReviewPass(generator_family="nemotron"),
    )
    result = run_tick(config, ports, TickState())
    assert result.episodes == []
    assert result.reported is False


def test_heartbeat_speaks_once_there_is_a_proposal(tmp_path):
    config = make_config(tmp_path)
    ports = make_ports(tmp_path, trigger=TriggerKind.HEARTBEAT)
    result = run_tick(config, ports, TickState())
    assert result.proposals
    assert result.reported is True


def test_cron_reports_even_with_nothing_actionable(tmp_path):
    config = make_config(tmp_path)
    ports = make_ports(tmp_path, trigger=TriggerKind.CRON, traces=FakeTraceStore([]))
    result = run_tick(config, ports, TickState())
    assert result.reported is True


def test_spec_search_auto_approve_follows_the_dial(tmp_path):
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
    )
    run_tick(config, ports, TickState())
    assert approvals.queued[0]["auto_approve"] is True

    config = make_config(tmp_path, dial=Dial.ASSISTANT, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
    )
    run_tick(config, ports, TickState())
    assert approvals.queued[0]["auto_approve"] is False


def test_auto_approved_edit_is_marked_on_the_result(tmp_path):
    """`partner` self-approves a config edit — that must stay visible downstream."""
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
    )
    result = run_tick(config, ports, TickState())
    assert result.approvals_queued == ["act1"]
    assert result.auto_approved == ["act1"]


def test_human_reviewed_edit_is_not_marked_auto_approved(tmp_path):
    """`assistant` still queues the same edit for a human — no self-approval to flag."""
    config = make_config(tmp_path, dial=Dial.ASSISTANT, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
    )
    result = run_tick(config, ports, TickState())
    assert result.approvals_queued == ["act1"]
    assert result.auto_approved == []


# --------------------------------------------------------------------------
# P1's hooks_policy in front of the dial
# --------------------------------------------------------------------------


def _hook_layer(tmp_path, verdict, *, matcher=None, name="project"):
    """A real Cursor-shaped hook answering `verdict`, plus the layer file naming
    it — the subprocess/stdio contract is the seam under test, so no mocks."""
    script = tmp_path / f"{name}_hook.py"
    script.write_text(
        "import sys, json\n"
        "json.loads(sys.stdin.read())\n"
        f"print(json.dumps({{'permission': {verdict!r}}}))\n"
    )
    entry = {"command": f"{sys.executable} {script}"}
    if matcher is not None:
        entry["matcher"] = matcher
    layer = tmp_path / f"{name}.json"
    layer.write_text(
        json.dumps({"version": 1, "hooks": {AUTO_APPROVE_EVENT: [entry]}})
    )
    return layer


def test_a_policy_deny_blocks_an_action_the_dial_would_auto_approve(tmp_path):
    """The dial says yes at `partner`; the hook says no; the action never happens."""
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
        hook_layers=LayerPaths(project=_hook_layer(tmp_path, "deny")),
    )
    result = run_tick(config, ports, TickState())
    assert result.policy_blocked == ["spec_search:agents.simple.system_prompt"]
    assert approvals.queued == []
    assert result.approvals_queued == []
    assert result.auto_approved == []


def test_the_same_edit_is_auto_approved_when_no_hook_denies_it(tmp_path):
    """The control for the deny above: same dial, same edit, an allowing layer."""
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
        hook_layers=LayerPaths(project=_hook_layer(tmp_path, "allow")),
    )
    result = run_tick(config, ports, TickState())
    assert result.policy_blocked == []
    assert approvals.queued[0]["auto_approve"] is True
    assert result.auto_approved == ["act1"]


def test_a_system_layer_deny_outranks_a_project_layer_allow(tmp_path):
    """Strictest-wins across layers reaches the tick unchanged — a project file
    cannot buy back what the system layer denied."""
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
        hook_layers=LayerPaths(
            system=_hook_layer(tmp_path, "deny", name="system"),
            project=_hook_layer(tmp_path, "allow", name="project"),
        ),
    )
    result = run_tick(config, ports, TickState())
    assert result.policy_blocked == ["spec_search:agents.simple.system_prompt"]
    assert approvals.queued == []


def test_a_policy_ask_queues_the_edit_for_the_owner_instead(tmp_path):
    """`ask` is not `deny`: the edit still reaches the queue, without the nod."""
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
        hook_layers=LayerPaths(project=_hook_layer(tmp_path, "ask")),
    )
    result = run_tick(config, ports, TickState())
    assert result.policy_asked == ["spec_search:agents.simple.system_prompt"]
    assert approvals.queued[0]["auto_approve"] is False
    assert result.auto_approved == []


def test_a_matcher_scopes_the_deny_to_the_action_it_names(tmp_path):
    """The permission key is the matcher subject, so a layer can deny one target."""
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.tools")]),
        hook_layers=LayerPaths(
            project=_hook_layer(tmp_path, "deny", matcher="spec_search:agents.simple.system_prompt")
        ),
    )
    result = run_tick(config, ports, TickState())
    assert result.policy_blocked == []
    assert result.auto_approved == ["act1"]


def test_the_dial_alone_still_decides_when_no_layer_is_configured(tmp_path):
    """Pre-P1 behaviour is the no-layers case, not a special branch."""
    config = make_config(tmp_path, dial=Dial.PARTNER, spec_search_every_k=1)
    ports = make_ports(
        tmp_path,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
    )
    result = run_tick(config, ports, TickState())
    assert result.auto_approved == ["act1"]
    assert result.policy_blocked == []


def test_a_hook_is_not_consulted_for_an_edit_the_owner_will_see_anyway(tmp_path):
    """`assistant` does not auto-approve `review`, so there is nothing to gate —
    a deny does not remove the owner's own chance to approve it."""
    config = make_config(tmp_path, dial=Dial.ASSISTANT, spec_search_every_k=1)
    approvals = FakeApprovalStore()
    ports = make_ports(
        tmp_path,
        approvals=approvals,
        spec_search=FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")]),
        hook_layers=LayerPaths(project=_hook_layer(tmp_path, "deny")),
    )
    result = run_tick(config, ports, TickState())
    assert result.policy_blocked == []
    assert approvals.queued[0]["auto_approve"] is False


# --------------------------------------------------------------------------
# The wrap
# --------------------------------------------------------------------------


def test_compress_timeout_still_lands_the_wrap():
    """A wrap left open blocks every later session, so the timeout closes it."""
    anneal = FakeAnneal(hang="compress")
    wrap = land_wrap(anneal, timeout_s=5.0)
    assert wrap.landed is True
    assert wrap.degraded is True
    assert anneal.calls == ["prepare_wrap", "compress", "save_continuity"]
    assert anneal.saved == ("", None)


def test_compress_error_still_lands_the_wrap():
    """Not every anneal failure is a timeout — the wrap still has to close."""
    anneal = FakeAnneal(hang="compress_error")
    wrap = land_wrap(anneal, timeout_s=5.0)
    assert wrap.landed is True
    assert wrap.degraded is True
    assert anneal.calls == ["prepare_wrap", "compress", "save_continuity"]
    assert anneal.saved == ("", None)


def test_an_empty_reply_is_degraded_so_its_step_is_cancelled():
    anneal = FakeAnneal(hang="compress_empty")
    wrap = land_wrap(anneal, timeout_s=5.0)
    assert (wrap.landed, wrap.degraded) == (True, True)
    assert anneal.saved == ("", None)


def test_prepare_wrap_timeout_leaves_nothing_to_land():
    anneal = FakeAnneal(hang="prepare_wrap")
    wrap = land_wrap(anneal, timeout_s=5.0)
    assert (wrap.landed, wrap.degraded) == (False, False)
    assert anneal.calls == ["prepare_wrap"]


def test_healthy_wrap_saves_the_compressed_summary():
    anneal = FakeAnneal()
    assert land_wrap(anneal, timeout_s=5.0).landed is True
    assert anneal.saved == ("compressed summary", "wrap-token-1")


# --------------------------------------------------------------------------
# Spec 5's loop guards
# --------------------------------------------------------------------------


def test_a_proposal_names_the_artefacts_and_attributes_nothing():
    episode = Episode("t9", "the run failed", NOW, ("skills/deploy/SKILL.md", "USER.md"))
    text = proposal_text(episode, expires_at=NOW + timedelta(days=30))
    assert "skills/deploy/SKILL.md" in text and "USER.md" in text
    assert "Which of them should change?" in text
    assert "have not attributed a cause" in text
    for blamed in ("because", "caused by", "the cause"):
        assert blamed not in text.lower()


def test_suppressions_expire_and_the_listing_page_shows_the_dates():
    state = TickState()
    state.suppressions = [
        Suppression("weekend reminders", NOW - timedelta(days=40), NOW - timedelta(days=10)),
        Suppression("inbox digests", NOW - timedelta(days=2), NOW + timedelta(days=28)),
    ]
    state.graduated_principles = [("ask before sending", NOW - timedelta(days=5))]
    assert [s.topic for s in state.active_suppressions(NOW)] == ["inbox digests"]
    page = suppression_page(state, NOW)
    assert "weekend reminders" not in page
    assert "inbox digests" in page and "2026-10-02" in page
    assert "ask before sending" in page


def _proposal(source: str, staged_at: datetime, expires_at: datetime) -> StagedProposal:
    write = MemoryWrite(
        text="reply in short sentences",
        provenance=Provenance.MODEL_INFERRED,
        target=Target.PRINCIPLE,
        source=source,
    )
    return StagedProposal(write=write, reason="model_inferred may not become a principle", staged_at=staged_at, expires_at=expires_at)


def test_staged_proposals_expire_and_the_listing_page_shows_the_dates():
    state = TickState()
    state.staged_proposals = [
        _proposal("trace:t1", NOW - timedelta(days=40), NOW - timedelta(days=10)),
        _proposal("trace:t2", NOW - timedelta(days=2), NOW + timedelta(days=28)),
    ]
    assert [p.write.source for p in state.active_staged_proposals(NOW)] == ["trace:t2"]
    page = suppression_page(state, NOW)
    assert "trace:t1" not in page
    assert "trace:t2" in page and "2026-10-02" in page


def test_default_suppression_expiry_is_thirty_days():
    state = TickState()
    entry = state.suppress("nightly nudges", NOW)
    assert (entry.expires_at - entry.suppressed_at).days == 30


def test_approval_rate_alarms_only_once_it_has_samples(tmp_path):
    state = TickState()
    ports = make_ports(tmp_path, decisions_since_last_tick=lambda: [True] * 9)
    assert run_tick(make_config(tmp_path), ports, state).approval_rate_alarm is False

    ports = make_ports(tmp_path, decisions_since_last_tick=lambda: [True] * 3)
    result = run_tick(make_config(tmp_path), ports, state)
    assert state.approvals_seen == 12
    assert result.approval_rate_alarm is True


def test_a_same_family_reviewer_falls_back_to_the_checklist():
    """There is no branch where a model grades its own family's output."""
    judged = []

    def judge(text):
        judged.append(text)
        return True, ()

    verdict = ReviewPass("nemotron", reviewer_family="nemotron", judge=judge).review("- claim\n")
    assert verdict.reviewer == "mechanical"
    assert judged == []


def test_a_different_family_reviewer_is_used():
    verdict = ReviewPass(
        "nemotron", reviewer_family="claude", judge=lambda _: (False, ("thin",))
    ).review("- claim\n")
    assert (verdict.ok, verdict.reviewer, verdict.findings) == (False, "claude", ("thin",))


def test_the_mechanical_checklist_is_three_observables():
    ok, findings = mechanical_checklist("- a claim with no source\n", word_budget=50)
    assert ok is False and "no source URL" in findings[0]

    ok, findings = mechanical_checklist("- sourced https://example.invalid/a\n", word_budget=50)
    assert (ok, findings) == (True, ())

    ok, findings = mechanical_checklist("word " * 60, word_budget=50)
    assert ok is False and "over a budget" in findings[0]

    ok, findings = mechanical_checklist(
        "- sourced https://example.invalid/a\n\nThis failed because the config was wrong.\n",
        word_budget=50,
    )
    assert ok is False and "because" in findings[0]


def test_the_mechanical_checklist_because_check_is_a_word_not_a_substring():
    """"became" must not trip the because-clause check it sits inside."""
    ok, findings = mechanical_checklist(
        "- sourced https://example.invalid/a\n\nThe cluster became unreachable.\n",
        word_budget=50,
    )
    assert (ok, findings) == (True, ())

    ok, findings = mechanical_checklist(
        "- sourced https://example.invalid/a\n\nSlow BECAUSE of a cold cache.\n",
        word_budget=50,
    )
    assert ok is False and "because" in findings[0]


# --------------------------------------------------------------------------
# Review directory, conductor, state
# --------------------------------------------------------------------------


def test_every_written_file_is_its_own_commit_and_restores(tmp_path):
    review = GitReviewDir(tmp_path / "review")
    first = review.write("proposals", "t1.md", "first\n", note="t1")
    second = review.write("proposals", "t1.md", "second\n", note="t1 again")
    assert first != second

    log = subprocess.run(
        ["git", "-C", str(review.root), "log", "--format=%s"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("\n")
    assert log[:2] == ["proposals: t1 again", "proposals: t1"]

    review.restore(first, "proposals/t1.md")
    assert (review.root / "proposals" / "t1.md").read_text() == "first\n"


def test_an_unchanged_write_adds_no_commit(tmp_path):
    review = GitReviewDir(tmp_path / "review")
    head = review.write("briefings", "b.md", "same\n")
    assert review.write("briefings", "b.md", "same\n") == head


def test_repo_work_lands_parked_under_the_top_heading(tmp_path):
    path = tmp_path / "Conductor.md"
    path.write_text("### Pronis week\n\n- [ ] existing line\n")
    append_parked_line(path, "~/Documents/GitHub/pronis", "Fix the thing", "Read RULES.md first.")
    lines = path.read_text().splitlines()
    assert lines[0] == "### Pronis week"
    assert lines[1].startswith("- [/] ~/Documents/GitHub/pronis | Fix the thing |")
    assert "- [ ] existing line" in lines


def test_a_multiline_instruction_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="one line"):
        append_parked_line(tmp_path / "Conductor.md", "repo", "title", "two\nlines")


# ---------------------------------------------------------------------------
# The entrypoint, subprocessed the way `runner.run_job` invokes it


def test_entrypoint_run_the_way_run_job_does_blocks_and_exits_zero(tmp_path):
    """`run_job` subprocesses a job's entrypoint as `[python, script]`,
    cwd=repo, `check=True`. Before this file had a `__main__` guard, that
    invocation silently imported the module and exited 0 without ever
    running or printing anything -- `run_job` recorded `ran: True` for a
    tick that never happened. Here `dream.toml`'s own `change_gate` points
    at a script that answers `wakeAgent: false`, so a real gate -- not a
    mock -- is what blocks it; `--dream-toml`/`--repos-base`/`--review-dir`
    only pin down *which* config and state dir are real, they don't change
    the subprocess shape `run_job` uses.
    """
    fake_repo = tmp_path / "fakerepo"
    (fake_repo / "adapters").mkdir(parents=True)
    change_script = fake_repo / "adapters" / "change_gate.sh"
    change_script.write_text('#!/bin/sh\necho \'{"wakeAgent": false}\'\n')
    change_script.chmod(0o755)
    dream_toml = tmp_path / "dream.toml"
    dream_toml.write_text(
        "[operator.gates]\n"
        'change_gate = "fakerepo:adapters/change_gate.sh"\n'
        'battery_gate = "upower"\n'
        'signed_in_gate = "loginctl"\n'
        'afk_gate = "fakerepo:adapters.dream_gate.away_for_at_least"\n'
        "afk_minutes = 10.0\n"
        'dial = "assistant"\n'
        "spec_search_every_k = 6\n"
        "wrap_timeout_s = 120.0\n"
    )
    review_dir = tmp_path / "review"
    script = Path(__file__).with_name("dream_tick.py")

    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--dream-toml", str(dream_toml),
            "--repos-base", str(tmp_path),
            "--review-dir", str(review_dir),
        ],
        cwd=script.parent,
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.returncode == 0
    assert "dream-tick: blocked by change" in result.stdout
    assert not review_dir.exists()  # a blocked tick never touches the review dir
    assert not (tmp_path / "dream-state.json").exists()  # nor writes a state file


def test_cli_prints_the_dials_daily_cap(tmp_path):
    """The entrypoint reports the cap it is actually held to, per dial.

    Until 2026-09-08 the parse defaulted the (then per-tick) ceiling to a
    literal 0.25 — Assistant's — so a `dream.toml` naming any other dial ran
    the ledger on the wrong budget and nothing said so. Driven through the
    real entrypoint because that defect lived in the argument the entrypoint
    passed, not in `TickConfig`.
    """
    fake_repo = tmp_path / "fakerepo"
    (fake_repo / "adapters").mkdir(parents=True)
    change_script = fake_repo / "adapters" / "change_gate.sh"
    change_script.write_text('#!/bin/sh\necho \'{"wakeAgent": false}\'\n')
    change_script.chmod(0o755)
    dream_toml = tmp_path / "dream.toml"
    dream_toml.write_text(
        "[operator.gates]\n"
        'change_gate = "fakerepo:adapters/change_gate.sh"\n'
        'battery_gate = "upower"\n'
        'signed_in_gate = "loginctl"\n'
        'afk_gate = "fakerepo:adapters.dream_gate.away_for_at_least"\n'
        "afk_minutes = 10.0\n"
        'dial = "partner"\n'
        "spec_search_every_k = 6\n"
        "wrap_timeout_s = 120.0\n"
    )
    script = Path(__file__).with_name("dream_tick.py")

    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--dream-toml", str(dream_toml),
            "--repos-base", str(tmp_path),
            "--review-dir", str(tmp_path / "review"),
        ],
        cwd=script.parent,
        capture_output=True,
        text=True,
        check=True,
    )

    expected = budget_for(Dial.PARTNER).caps.per_day_usd
    assert f"dial=partner cap=${expected:.2f}/day" in result.stdout
    assert f"cap=${budget_for(Dial.ASSISTANT).caps.per_day_usd:.2f}/day" not in result.stdout


def test_shipped_dream_toml_leaves_every_budget_to_the_dial(tmp_path):
    """The config this box actually runs names a dial and no spend override.

    Guards the pair, not the value: whichever dial the owner sets, the ledger
    gets that dial's daily cap rather than one that has to be edited in step
    with it. `cost_ceiling_usd` is gone for good — the key is no longer read,
    so a line left behind in this file would be silently inert.
    """
    gates = tomllib.loads(
        Path(__file__).with_name("dream.toml").read_text()
    )["operator"]["gates"]

    assert Dial(gates["dial"])
    assert "cost_ceiling_usd" not in gates


def test_state_round_trips(tmp_path):
    state = TickState(tick_index=4, last_tick_at=NOW, approvals_seen=3, approvals_approved=2)
    state.suppress("nudges", NOW)
    state.graduated_principles = [("ask first", NOW)]
    state.staged_proposals = [_proposal("trace:t3", NOW, NOW + timedelta(days=30))]
    restored = state_from_json(state_to_json(state))
    assert restored.tick_index == 4
    assert restored.last_tick_at == NOW
    assert restored.approval_rate == pytest.approx(2 / 3)
    assert restored.suppressions[0].topic == "nudges"
    assert restored.graduated_principles == [("ask first", NOW)]
    assert restored.staged_proposals[0].write.source == "trace:t3"
    assert restored.staged_proposals[0].expires_at == NOW + timedelta(days=30)


def test_failures_become_episodes_carrying_their_artefacts():
    episodes = episodes_from_failures([FakeTrace("t2", "boom", NOW.timestamp(), ("SOUL.md",))])
    assert episodes[0].trace_id == "t2"
    assert episodes[0].loaded_artefacts == ("SOUL.md",)
    assert episodes[0].occurred_at == NOW


# --------------------------------------------------------------------------
# One full tick
# --------------------------------------------------------------------------


def test_one_full_tick_against_every_fake(tmp_path):
    config = make_config(tmp_path, spec_search_every_k=1)
    obsidian = FakeObsidian()
    approvals = FakeApprovalStore()
    spec_search = FakeSpecSearch([FakeEdit("e1", "agents.simple.system_prompt")])
    ports = make_ports(
        tmp_path,
        obsidian=obsidian,
        approvals=approvals,
        spec_search=spec_search,
        decisions_since_last_tick=lambda: [True, False],
        repo_work=lambda: [
            ("~/Documents/GitHub/pronis", "Retry the failing tool", "Read RULES.md first.")
        ],
    )
    state = TickState()

    result = run_tick(config, ports, state)

    assert result.ran is True and result.stopped_on_budget is False
    # (2) briefing through the REST plugin, and the same text committed for review
    assert config.briefing_note in obsidian.notes
    assert result.briefing_commit
    # (4) reflection: the failure became an episode and a proposal that asks
    assert [e.trace_id for e in result.episodes] == ["t1"]
    proposal = (ports.review.root / "proposals" / "t1.md").read_text()
    assert "skills/x/SKILL.md" in proposal and "Which of them should change?" in proposal
    assert (ports.review.root / "listing" / "SUPPRESSED.md").exists()
    # (5) spec search's review tier reached the approvals API
    assert spec_search.runs == 1
    assert approvals.queued[0]["tier"] == "review"
    assert approvals.queued[0]["action_type"] == "config_edit"
    assert result.approvals_queued == ["act1"]
    # (6) R9 caps proactive items at one per tick; the proposal already
    # claimed the slot, so the repo-work line is dropped, never parked
    assert not config.conductor_path.exists()
    assert result.proactive_items_dropped == 1
    # (7) every review write is its own commit, so the pass is one restore away
    subjects = subprocess.run(
        ["git", "-C", str(ports.review.root), "log", "--format=%s"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip().split("\n")
    assert len(subjects) == 3
    assert any(s.startswith("proposals: trace t1") for s in subjects)
    assert state.tick_index == 1 and state.last_tick_at == NOW


def test_spec_search_runs_only_every_k_ticks(tmp_path):
    config = make_config(tmp_path, spec_search_every_k=3)
    spec_search = FakeSpecSearch([])
    state = TickState()
    for _ in range(3):
        result = run_tick(config, make_ports(tmp_path, spec_search=spec_search), state)
    assert spec_search.runs == 1
    assert result.spec_search_ran is True


def test_reflection_reads_only_failures_since_the_last_tick(tmp_path):
    traces = FakeTraceStore([])
    state = TickState(last_tick_at=NOW - timedelta(hours=2))
    run_tick(make_config(tmp_path), make_ports(tmp_path, traces=traces), state)
    outcome, since = traces.calls[0]
    assert outcome == "failure"
    assert since == (NOW - timedelta(hours=2)).timestamp()


def test_a_ledger_over_its_ceiling_raises():
    with pytest.raises(CostCeilingReached, match="briefing"):
        CostLedger(0.10, lambda: 0.11).check("briefing")


def test_the_review_directory_never_leaves_the_tmp_tree(tmp_path):
    """Guard-rail for the fixture itself: no test may touch the real review dir."""
    review = GitReviewDir(tmp_path / "review")
    assert Path(review.root).is_relative_to(tmp_path)


def test_the_cli_hands_the_soft_budget_gate_the_real_meter(tmp_path, monkeypatch):
    """The port that used to be `lambda: float("inf")`.

    An unreadable meter means "spent everything" to `daily_budget_mode`, so
    while this was a stand-in the dream tick refused itself on every run it
    ever made — a gate that can only say no. `runner.read_daily_tokens_spent`
    still fails closed, but only when the meter actually cannot be read.
    """
    import dream_tick
    import runner
    from test_runner import _write_dream_toml

    seen: dict = {}

    def capture(**kwargs):
        seen.update(kwargs)
        raise SystemExit(99)

    monkeypatch.setattr(dream_tick, "DreamPorts", capture)
    with pytest.raises(SystemExit):
        dream_tick.main(
            [
                "--dream-toml", str(_write_dream_toml(tmp_path)),
                "--repos-base", str(tmp_path),
                "--conductor-path", str(tmp_path / "Conductor.md"),
                "--review-dir", str(tmp_path / "review"),
            ]
        )

    assert seen["daily_tokens_spent"] is runner.read_daily_tokens_spent


def _cli_ports(tmp_path, monkeypatch):
    """The keyword arguments `main` builds `DreamPorts` with, without running a tick."""
    import dream_tick
    from test_runner import _write_dream_toml

    seen: dict = {}

    def capture(**kwargs):
        seen.update(kwargs)
        raise SystemExit(99)

    monkeypatch.setattr(dream_tick, "DreamPorts", capture)
    with pytest.raises(SystemExit):
        dream_tick.main(
            [
                "--dream-toml", str(_write_dream_toml(tmp_path)),
                "--repos-base", str(tmp_path),
                "--conductor-path", str(tmp_path / "Conductor.md"),
                "--review-dir", str(tmp_path / "review"),
                "--vault", str(tmp_path / "vault"),
            ]
        )
    return seen


def test_run_by_the_runner_the_tick_does_not_ask_the_gates_again(tmp_path, monkeypatch):
    """The runner's change gate already stamped the marker, so the tick asking
    it again read "nothing changed" on every run the runner let through."""
    import dream_tick
    from runner import GATED_ENV

    monkeypatch.setenv(GATED_ENV, "dream-tick")
    seen = _cli_ports(tmp_path, monkeypatch)
    for gate in ("change_gate", "afk_gate", "battery_gate", "signed_in_gate"):
        assert seen[gate] is dream_tick._default_true, gate


def test_run_by_hand_the_tick_gates_itself(tmp_path, monkeypatch):
    import dream_tick
    from runner import GATED_ENV

    monkeypatch.delenv(GATED_ENV, raising=False)
    seen = _cli_ports(tmp_path, monkeypatch)
    for gate in ("change_gate", "afk_gate", "battery_gate", "signed_in_gate"):
        assert seen[gate] is not dream_tick._default_true, gate


def test_the_cli_wires_a_real_adapter_behind_every_port(tmp_path, monkeypatch):
    import dream_ports

    seen = _cli_ports(tmp_path, monkeypatch)
    assert isinstance(seen["traces"], dream_ports.TraceReader)
    assert isinstance(seen["cost_so_far"], dream_ports.CloudSpend)
    assert isinstance(seen["approvals"], dream_ports.ApprovalQueue)
    assert isinstance(seen["obsidian"], dream_ports.VaultNotes)
    assert callable(seen["briefing"])


# --------------------------------------------------------------------------
# Harvest: page candidates are staged, never written
# --------------------------------------------------------------------------


def test_harvest_stages_page_candidates_in_the_review_dir_and_moves_the_watermark(tmp_path):
    asked = []

    def harvest(since, read_to):
        asked.append(since)
        return [
            ("/s/quiet.jsonl", NOW.timestamp() - 7200, ""),
            ("/s/busy.jsonl", NOW.timestamp() - 3600, "## omp moved to mise\n\nThe bun copy is gone."),
        ]

    state = TickState()
    ports = make_ports(tmp_path, harvest=harvest, traces=FakeTraceStore([]), trigger=TriggerKind.HEARTBEAT)
    result = run_tick(make_config(tmp_path), ports, state)

    assert asked == [(NOW - timedelta(days=1)).timestamp()]  # first tick looks back a day
    assert len(result.page_candidates) == 1
    staged = (tmp_path / "review" / "pages" / "busy.md").read_text()
    assert "<!-- source: /s/busy.jsonl -->" in staged
    assert "## omp moved to mise" in staged
    assert not (tmp_path / "review" / "pages" / "quiet.md").exists()
    assert state.harvested_through == NOW.timestamp() - 3600
    assert result.reported is True  # a staged candidate is something to show

    asked.clear()
    run_tick(make_config(tmp_path), make_ports(tmp_path, harvest=harvest), state)
    assert asked == [NOW.timestamp() - 3600]  # the next tick starts where this one stopped


def test_a_candidate_found_again_is_marked_with_every_session_it_was_found_in(tmp_path):
    pages = tmp_path / "review" / "pages"
    pages.mkdir(parents=True)
    (pages / "old.md").write_text("<!-- source: /s/old.jsonl -->\n\n## omp moved to mise\n\nThe bun copy is gone.\n")
    ports = make_ports(tmp_path, harvest=lambda since, read_to: [("/s/new.jsonl", NOW.timestamp() - 3600, "")],
                       seen_again=lambda: {"## omp moved to mise": {"old", "new"}},
                       traces=FakeTraceStore([]), trigger=TriggerKind.HEARTBEAT)
    run_tick(make_config(tmp_path), ports, TickState())
    assert (pages / "old.md").read_text() == (
        "<!-- source: /s/old.jsonl -->\n\n## omp moved to mise\n<!-- seen in 2 sessions: new, old -->\n\nThe bun copy is gone.\n"
    )


def test_a_tick_with_nothing_harvested_keeps_its_watermark(tmp_path):
    state = TickState(harvested_through=123.0)
    run_tick(make_config(tmp_path), make_ports(tmp_path, harvest=lambda since, read_to: ()), state)
    assert state.harvested_through == 123.0


def test_the_harvest_watermark_survives_serialisation():
    state = TickState(tick_index=4, harvested_through=1_790_000_000.5)
    again = state_from_json(state_to_json(state))
    assert (again.tick_index, again.harvested_through) == (4, 1_790_000_000.5)
    assert state_from_json("{}").harvested_through is None  # a state file from before harvest


def test_a_resumed_session_is_staged_beside_its_first_candidates_and_its_offset_is_kept(tmp_path):
    """A session read once and resumed later is read only from where harvest
    stopped; its new candidates go in their own file, since the first may still
    wait for review, and the offset survives the state file."""

    def harvest(since, read_to):
        read_to["/s/long.jsonl"] = 9000
        return [("/s/long.jsonl", NOW.timestamp() - 3600, "## later\n\nB.")]

    review = tmp_path / "review" / "pages"
    review.mkdir(parents=True)
    (review / "long.md").write_text("## first\n\nA.\n")
    state = TickState(harvested_chars={"/s/long.jsonl": 4000})
    run_tick(make_config(tmp_path), make_ports(tmp_path, harvest=harvest, traces=FakeTraceStore([])), state)

    assert (review / "long.md").read_text() == "## first\n\nA.\n"  # untouched
    assert "## later" in (review / "long+4000.md").read_text()
    assert state_from_json(state_to_json(state)).harvested_chars == {"/s/long.jsonl": 9000}
    assert state_from_json("{}").harvested_chars == {}


def test_a_tick_stopped_before_reflection_leaves_its_window_for_the_next(tmp_path):
    over = budget_for(Dial.ASSISTANT).caps.per_day_usd + 0.05
    spend = iter([0.0, 0.0, over, over, over, over])
    before = NOW - timedelta(hours=2)
    state = TickState(last_tick_at=before)
    result = run_tick(make_config(tmp_path, dial=Dial.ASSISTANT),
                      make_ports(tmp_path, cost_so_far=lambda: next(spend)), state)
    assert result.stopped_on_budget is True and result.episodes == []
    assert state.last_tick_at == before  # reflection never read that window's failures
    # A tick that gets past reflection moves it on.
    run_tick(make_config(tmp_path), make_ports(tmp_path), state)
    assert state.last_tick_at == NOW


def _waiting_session(root: Path, mtime: float) -> Path:
    path = root / "project" / "s.jsonl"  # finished_sessions reads <root>/<project>/<id>.jsonl
    path.parent.mkdir(parents=True)
    path.write_text("{}\n")
    import os

    os.utime(path, (mtime, mtime))
    return path


def test_a_session_past_the_watermark_counts_as_a_change(tmp_path):
    """The senses queue moves only while the owner works, so a harvest backlog
    waited for his next absence (19 sessions through an hour away, 2026-11-10)."""
    roots = [tmp_path / "sessions"]
    roots[0].mkdir()
    state = tmp_path / "dream-state.json"
    now = datetime.now(UTC).timestamp()
    _waiting_session(roots[0], now - 3600)  # quiet past the settle time
    state.write_text(json.dumps({"harvested_through": now - 7200}))
    assert dream_tick.sessions_waiting_gate(state, max_sessions=3, roots=roots)() is True
    state.write_text(json.dumps({"harvested_through": now - 1800}))  # already read
    assert dream_tick.sessions_waiting_gate(state, max_sessions=3, roots=roots)() is False
    state.write_text(json.dumps({"harvested_through": now - 7200}))
    assert dream_tick.sessions_waiting_gate(state, max_sessions=0, roots=roots)() is False  # harvest off
    state.write_text("{not json")
    assert dream_tick.sessions_waiting_gate(state, max_sessions=3, roots=roots)() is False  # cannot answer


def test_change_on_sessions_wakes_the_tick_only_when_the_dream_toml_asks(tmp_path, monkeypatch):
    repo = tmp_path / "fakerepo" / "adapters"
    repo.mkdir(parents=True)
    (repo / "change_gate.sh").write_text('#!/bin/sh\necho \'{"wakeAgent": false}\'\n')
    (repo / "change_gate.sh").chmod(0o755)
    monkeypatch.setattr(dream_tick, "sessions_waiting_gate", lambda *a, **k: lambda: True)
    base = (
        "[operator.gates]\n"
        'change_gate = "fakerepo:adapters/change_gate.sh"\n'
        'battery_gate = "upower"\nsigned_in_gate = "loginctl"\n'
        'afk_gate = "fakerepo:adapters.dream_gate.away_for_at_least"\n'
        'dial = "assistant"\n'
    )
    toml = tmp_path / "dream.toml"
    toml.write_text(base)
    assert dream_tick.load_gate_adapters(toml, repos_base=tmp_path).change() is False
    toml.write_text(base + "change_on_sessions = true\n")
    assert dream_tick.load_gate_adapters(toml, repos_base=tmp_path).change() is True


def test_the_shipped_dream_toml_wakes_the_tick_on_waiting_sessions():
    raw = tomllib.loads(Path(__file__).with_name("dream.toml").read_text())
    assert raw["operator"]["gates"]["change_on_sessions"] is True
