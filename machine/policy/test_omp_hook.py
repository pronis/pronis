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
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CASES = HERE / "omp_hook_cases.mjs"
BUN = Path.home() / ".bun" / "bin" / "bun"

pytestmark = pytest.mark.skipif(
    not (BUN.exists() or shutil.which("bun")),
    reason="bun is the runtime omp itself runs on; without it the hook cannot be driven",
)


def run(case: str) -> tuple[dict | None, list[str]]:
    """`decide()`'s answer for one case, and the requests the stub gate saw."""
    proc = subprocess.run(
        [str(BUN if BUN.exists() else "bun"), str(CASES), case],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=HERE,
    )
    assert proc.returncode == 0, f"{case}: bun exited {proc.returncode}\n{proc.stderr}"
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    return out["result"], out["hits"]


def blocked(result: dict | None) -> str:
    assert result is not None, "the call was let through"
    assert result["block"] is True
    return result["reason"]


def test_allow_lets_the_call_through() -> None:
    result, hits = run("allow")
    assert result is None
    assert hits == ["POST /v1/policy/decide"]


def test_deny_blocks_with_the_gate_s_own_reason() -> None:
    result, _ = run("deny")
    assert "outside the workspace" in blocked(result)


def test_ask_approved_in_the_cockpit_lets_the_call_through() -> None:
    result, hits = run("ask_approved_in_cockpit")
    assert result is None
    # Answered in the store, so nothing was written back from the terminal.
    assert not [h for h in hits if h.endswith(("/approve", "/deny"))]


def test_ask_denied_in_the_cockpit_blocks() -> None:
    result, _ = run("ask_denied_in_cockpit")
    assert "denied" in blocked(result)


def test_ask_approved_in_the_terminal_resolves_the_parked_row() -> None:
    result, hits = run("ask_approved_in_terminal")
    assert result is None
    assert "POST /v1/approvals/a1/approve" in hits


def test_ask_denied_in_the_terminal_resolves_the_parked_row() -> None:
    result, hits = run("ask_denied_in_terminal")
    assert "denied" in blocked(result)
    assert "POST /v1/approvals/a1/deny" in hits


def test_a_terminal_approval_the_store_refuses_is_not_an_approval() -> None:
    result, _ = run("ask_writeback_fails")
    assert "could not be written back" in blocked(result)


def test_an_ask_nobody_answers_blocks() -> None:
    result, _ = run("ask_nobody_answers")
    assert "nobody answered" in blocked(result)


def test_an_unreachable_gate_blocks() -> None:
    result, hits = run("server_down")
    assert "could not be reached" in blocked(result)
    assert hits == []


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
    assert "HAI_POLICY_URL" in blocked(result)


def test_no_token_blocks() -> None:
    result, _ = run("no_token")
    assert "HAI_TOKEN" in blocked(result)
