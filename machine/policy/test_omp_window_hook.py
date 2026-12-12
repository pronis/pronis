"""The omp window hook (`omp_window_hook.js`), against a stub hai-context.

Every case runs `omp_window_cases.mjs` under bun, which fires the hook's events
at a fake `pi` and prints the registerProvider/setModel calls it made. The
property that matters: a window that cannot be read changes nothing and never
throws into omp, and a changed one is applied to the active model only.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

import bun_runtime

HERE = Path(__file__).resolve().parent
CASES = HERE / "omp_window_cases.mjs"
pytestmark = pytest.mark.skipif(bun_runtime.RUNTIME is None, reason="bun is omp's runtime")


def run(case: str) -> dict:
    proc = subprocess.run(
        bun_runtime.argv(str(CASES), case),
        capture_output=True, text=True, timeout=60, cwd=HERE, env=bun_runtime.env(),
    )
    assert proc.returncode == 0, f"{case}: bun exited {proc.returncode}\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_a_new_window_re_registers_every_model_and_switches_once() -> None:
    out = run("differs")
    assert [c["fn"] for c in out["calls"]] == ["registerProvider", "setModel"]
    assert out["hits"] == [{"path": "/v1/window", "model": "any-local", "auth": "Bearer tok"}]
    register, switch = out["calls"]
    assert register["provider"] == "hai"
    assert register["config"]["apiKey"] == "PRONIS_TOKEN" and register["config"]["authHeader"] is True
    # Re-registering replaces the provider whole: without its headers a lane's calls stop
    # being background and hold the box as the owner (2026-12-12).
    assert register["config"]["headers"] == {"x-pronis-priority": "background", "x-pronis-kind": "code"}
    by_id = {m["id"]: m for m in register["config"]["models"]}
    assert sorted(by_id) == ["any-local", "any-shared", "hai-local"]
    assert by_id["any-local"]["contextWindow"] == 131072
    assert by_id["any-local"]["maxTokens"] == 8192
    assert by_id["hai-local"]["contextWindow"] == 32768
    assert by_id["any-shared"]["contextWindow"] == 65536
    assert by_id["any-local"]["compat"] == {"thinkingFormat": "qwen-chat-template"}
    assert switch["model"]["id"] == "any-local" and switch["model"]["fresh"] is True


def test_a_window_that_is_the_same_changes_nothing() -> None:
    out = run("same")
    assert out["calls"] == [] and len(out["hits"]) == 1


def test_before_agent_start_asks_too() -> None:
    # The stub registry does not take the new window, so both events see a
    # difference; a real one would see none on the second.
    out = run("two_events")
    assert len(out["hits"]) == 2
    assert [c["fn"] for c in out["calls"]].count("setModel") == 2


@pytest.mark.parametrize("case", ["server_down", "unauthorized", "garbage", "bad_window", "no_token"])
def test_an_unreadable_window_changes_nothing_and_never_throws(case: str) -> None:
    out = run(case)
    assert out["calls"] == [] and out["threw"] is False


def test_a_window_hai_context_only_has_configured_changes_nothing() -> None:
    # hai-context falls back to its one configured number for a model it cannot measure (a
    # cloud model, a box that is off), which would shrink a cloud model's 262k to 32k.
    out = run("configured")
    assert out["calls"] == [] and len(out["hits"]) == 1


def test_no_token_sends_no_request() -> None:
    assert run("no_token")["hits"] == []


def test_another_provider_is_never_asked() -> None:
    out = run("non_hai")
    assert out["calls"] == [] and out["hits"] == []
