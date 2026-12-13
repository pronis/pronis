"""The omp permission gate (`omp_hook.js`), against a stub gate.

Every case runs `omp_hook_cases.mjs` under bun: that file stands a fake engine
up on 127.0.0.1:0, calls the hook's `decide()` against it, and prints what came
back. Nothing here reaches the real gateway, and nothing opens a window.

The point of most of these is the same one property: a gate that cannot be
reached, cannot be parsed, or never answers must come out as a block. An
ungoverned agent that looks governed is the failure this file exists to catch.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

import bun_runtime

HERE = Path(__file__).resolve().parent
CASES = HERE / "omp_hook_cases.mjs"
pytestmark = pytest.mark.skipif(
    bun_runtime.RUNTIME is None,
    reason="bun is the runtime omp itself runs on; without it the hook cannot be driven",
)


def run(case: str) -> tuple[dict | None, list[str]]:
    """`decide()`'s answer for one case, and the requests the stub gate saw."""
    return run_full(case)[:2]


def run_full(case: str) -> tuple[dict | None, list[str], list[list[str]]]:
    """As `run`, plus the notifier argv the case recorded instead of spawning."""
    out = _out(case)
    return out["result"], out["hits"], out["notified"]


def _out(case: str, env: dict | None = None) -> dict:
    """Everything the case printed."""
    proc = subprocess.run(
        bun_runtime.argv(str(CASES), case),
        capture_output=True,
        text=True,
        timeout=60,
        cwd=HERE,
        env=bun_runtime.env(env),
    )
    assert proc.returncode == 0, f"{case}: bun exited {proc.returncode}\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def blocked(result: dict | None) -> str:
    assert result is not None, "the call was let through"
    assert result["block"] is True
    return result["reason"]


def test_allow_lets_the_call_through() -> None:
    result, hits = run("allow")
    assert result is None
    assert hits == ["POST /v1/policy/decide"]


def test_the_engine_context_is_autonomous_unless_the_runner_names_one() -> None:
    # The coder lane sets PRONIS_POLICY_CONTEXT=sandboxed for a bwrap run, which the
    # engine judges against its own bar; everything else sends none (autonomous).
    assert _out("allow")["contexts"] == [None]
    assert _out("sandboxed_context")["contexts"] == ["sandboxed"]


def test_the_approval_names_the_launcher_that_raised_it() -> None:
    # omp-cloud carries the same gate; its card must not read as omp-door's.
    assert _out("allow")["agents"] == ["omp-door"]
    assert _out("named_agent")["agents"] == ["omp-cloud"]


@pytest.mark.skipif(shutil.which("tmux") is None, reason="the tab is read from tmux")
@pytest.mark.parametrize(("socket", "tab"), [("cockpit", "omp-3"), ("hai", "hai-omp-3")])
def test_a_call_from_a_cockpit_tab_names_it(socket: str, tab: str) -> None:
    # The cockpit dims the approval once this tab is on screen; outside the
    # cockpit's own tmux server (`cockpit`, or `hai` before setup's switch,
    # plan F5) the call names none.
    assert _out("allow")["terminals"] == [None]
    folder = tempfile.mkdtemp(prefix="omh-")  # short: a socket path is capped near 108 bytes
    server = ["tmux", "-S", f"{folder}/{socket}", "-f", "/dev/null"]
    try:
        subprocess.run([*server, "new-session", "-d", "-s", tab, "--", "sleep", "60"],
                       check=True, timeout=5)
        pane = subprocess.run([*server, "display-message", "-p", "-t", tab, "#{pane_id}"],
                              capture_output=True, text=True, check=True, timeout=5).stdout.strip()
        env = {**os.environ, "PRONIS_TEST_TMUX": f"{folder}/{socket},0,0", "PRONIS_TEST_TMUX_PANE": pane}
        assert _out("allow", env)["terminals"] == [tab]
    finally:
        subprocess.run([*server, "kill-server"], capture_output=True, timeout=5)
        shutil.rmtree(folder, ignore_errors=True)


def test_deny_blocks_with_the_gate_s_own_reason() -> None:
    result, _ = run("deny")
    assert "outside the workspace" in blocked(result)


def test_ask_approved_in_the_cockpit_lets_the_call_through() -> None:
    result, hits = run("ask_approved_in_cockpit")
    assert result is None
    # Answered in the store, so nothing was written back from the terminal.
    assert not [h for h in hits if h.endswith(("/approve", "/deny", "/withdraw"))]


def test_ask_denied_in_the_cockpit_blocks() -> None:
    result, _ = run("ask_denied_in_cockpit")
    assert "denied" in blocked(result)


def test_a_denial_with_a_message_hands_the_message_to_the_model() -> None:
    result, _ = run("ask_denied_with_a_message")
    assert "use mkdir instead" in blocked(result)


def test_ask_approved_in_the_terminal_resolves_the_parked_row() -> None:
    result, hits = run("ask_approved_in_terminal")
    assert result is None
    # Withdrawn, never approved: the engine refuses an answer from the row's own principal.
    assert "POST /v1/approvals/a1/withdraw" in hits
    assert not [h for h in hits if h.endswith(("/approve", "/deny"))]


def test_a_terminal_yes_after_a_cockpit_no_keeps_the_cockpits_answer() -> None:
    result, hits = run("ask_approved_in_terminal_after_a_cockpit_denial")
    assert "denied" in blocked(result)
    assert "POST /v1/approvals/a1/withdraw" in hits


def test_ask_denied_in_the_terminal_resolves_the_parked_row() -> None:
    result, hits = run("ask_denied_in_terminal")
    assert "denied" in blocked(result)
    assert "POST /v1/approvals/a1/withdraw" in hits


def test_a_terminal_approval_the_store_refuses_is_not_an_approval() -> None:
    result, _ = run("ask_writeback_fails")
    assert "could not be written back" in blocked(result)


def test_an_ask_nobody_answers_blocks() -> None:
    result, _ = run("ask_nobody_answers")
    reason = blocked(result)
    assert "nobody answered" in reason
    # The block is "not yet", not "never": the row it names is what the retry resumes.
    assert "a1" in reason


def run_retry(case: str) -> tuple[dict | None, dict | None, list[str]]:
    """The same call decided twice in one process: its block, its retry, the hits."""
    proc = subprocess.run(
        bun_runtime.argv(str(CASES), case),
        capture_output=True,
        text=True,
        timeout=60,
        cwd=HERE,
        env=bun_runtime.env(),
    )
    assert proc.returncode == 0, f"{case}: bun exited {proc.returncode}\n{proc.stderr}"
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    return out["result"], out["retry"], out["hits"]


def test_a_retry_resumes_the_row_the_owner_answered_meanwhile() -> None:
    """The wait has to fit inside omp's 30s handler ceiling, which is shorter
    than a person. What makes that honest rather than a refusal is this: the row
    stays open, and the model's retry finds the answer that arrived late."""
    result, retry, hits = run_retry("retry_resumes_an_answered_row")
    assert "nobody answered" in blocked(result)
    assert retry is None, "the answered row did not let the retry through"
    assert [h for h in hits if h == "POST /v1/policy/decide"] == ["POST /v1/policy/decide"], (
        "the retry parked a second row instead of resuming the first"
    )


def test_a_retry_of_a_still_unanswered_call_blocks_without_parking_again() -> None:
    result, retry, hits = run_retry("retry_while_still_pending")
    assert "nobody answered" in blocked(result)
    assert "still parked" in blocked(retry)
    assert [h for h in hits if h == "POST /v1/policy/decide"] == ["POST /v1/policy/decide"]


def test_an_unreachable_gate_blocks() -> None:
    result, hits = run("server_down")
    assert "could not be reached" in blocked(result)
    assert hits == []


def test_a_gate_back_from_a_restart_within_the_budget_answers_the_call() -> None:
    # 2026-12-08: an install run restarted the gateway for 80 s, five lane calls in
    # a row came back "could not be reached", and the run monitor stopped the agent.
    result, hits = run("gate_back_after_restart")
    assert result is None
    assert hits == ["POST /v1/policy/decide"]


def test_a_malformed_answer_blocks() -> None:
    result, _ = run("malformed")
    assert "could not be reached" in blocked(result)


def test_an_unknown_decision_word_blocks() -> None:
    result, _ = run("not_a_decision")
    assert "not a decision this understands" in blocked(result)


def test_a_gate_that_never_answers_blocks_on_the_timeout() -> None:
    result, _ = run("timeout")
    assert "could not be reached" in blocked(result)


def test_no_base_url_blocks_rather_than_guessing_one() -> None:
    result, _ = run("no_base_url")
    assert "PRONIS_POLICY_URL" in blocked(result)


def test_no_token_blocks() -> None:
    result, _ = run("no_token")
    assert "PRONIS_TOKEN" in blocked(result)


# An unattended run (`omp -p`) has no terminal to raise a dialog in — verified
# 2026-09-13, omp v18.1.17 fires hooks in print mode with `ctx.hasUI === false`.
# Without an announcement the row waits out APPROVAL_WAIT_MS and the run dies
# closed, with the owner never told it was asked.


def test_an_unattended_ask_announces_the_parked_row() -> None:
    result, _, notified = run_full("ask_unattended_notifies")
    assert result is None, "the cockpit answer should still let the call through"
    assert len(notified) == 1, f"expected exactly one notification, got {notified}"
    argv = notified[0]
    assert argv[0] == "notify-send"
    # The tool name has to be in the summary: a phone or a shade shows that line
    # and not the body.
    assert any("bash" in part for part in argv[1:])


def test_an_unattended_ask_reaches_the_surface_alone_when_it_is_up() -> None:
    # On Omarchy the shell owns the desktop's notification name, so a
    # notify-send beside the surface's own toast showed every notice twice.
    proc = subprocess.run(
        bun_runtime.argv(str(CASES), "ask_unattended_reaches_surface"),
        capture_output=True, text=True, timeout=60, env=bun_runtime.env(),
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["notified"] == [], "a surface that took the notice must not also toast"
    assert len(out["surfaced"]) == 1
    message = out["surfaced"][0]
    assert message["type"] == "notify" and message["urgency"] == 2
    assert "bash" in message["summary"]


def test_an_attended_ask_does_not_also_toast() -> None:
    # The dialog is already in front of him; a toast beside it is noise.
    _, _, notified = run_full("ask_approved_in_terminal")
    assert notified == []


def test_a_slow_gate_cannot_hold_the_handler_past_its_budget() -> None:
    """omp abandons a handler at 30s and runs the tool; every call, the wait and
    the last poll must fit inside one budget (D.40's wait alone did not)."""
    out = _out("ask_slow_gate_within_budget")
    assert "nobody answered" in blocked(out["result"])
    # 700ms budget; the slack is timer and process jitter, not a poll's 270ms.
    assert out["elapsedMs"] <= out["budgetMs"] + 60, out["elapsedMs"]
    assert out["hits"][0] == "POST /v1/policy/decide"


def test_a_block_on_budget_leaves_the_row_for_the_retry() -> None:
    out = _out("retry_slow_gate_keeps_the_row")
    assert "nobody answered" in blocked(out["result"])
    assert "still parked and unanswered" in blocked(out["retry"])
