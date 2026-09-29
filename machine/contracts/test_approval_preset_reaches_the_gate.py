"""Contract test: the dial's preset, once written, is a policy the gate obeys.

`machine/install/install.sh --trust` writes `security_toml(dial)` into
`~/.openjarvis/config.toml` and nothing else — the live gateway has run that
preset since 2026-09-07. Everything between the written bytes and a real
approval decision belongs to the fork, so an upstream sync can make the preset
inert without a single HAI OS test going red:

- the fragment names no `enforce_tool_confirmation`, so the policy is on only
  while upstream's default for it stays `True` (`is_policy_on` needs both);
- the bar names are the fork's own class names — one rename and `threshold()`
  reads them as unknown and silently returns `none`, so every gated call parks;
- `[acp.permissions] context = "autonomous"` is only a bar if `autonomous` is
  still one of `CONTEXTS`;
- `install` never auto-approving outside `sandboxed`, which `trust.py`'s
  docstring leans on rather than encoding, is upstream's invariant to keep;
  inside it, `install` follows the sandboxed bar (D.51: a sandboxed run just runs).

In-process against the fork's own loader and policy functions: no gateway, no
socket, no live config (RULES.md — a task's sandbox cannot reach one anyway).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from openjarvis.core.config import load_config
from openjarvis.security.approval_policy import (
    CLASSES,
    CONTEXTS,
    INSTALL,
    SANDBOXED,
    auto_approved,
    is_policy_on,
    rank,
    threshold,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "background"))
from trust import Dial, budget_for, security_toml  # noqa: E402


@pytest.fixture
def loaded(request, tmp_path, monkeypatch):
    """The dial's TOML as the engine reads it back off disk."""
    dial = request.param
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "openjarvis-home"))
    config_path = tmp_path / "config.toml"
    config_path.write_text(security_toml(dial), encoding="utf-8")
    return dial, load_config(config_path)


@pytest.mark.parametrize("loaded", list(Dial), indirect=True)
def test_the_written_preset_turns_the_gate_on(loaded):
    """`is_policy_on` also reads `enforce_tool_confirmation`, which the
    installer never writes — the preset rides upstream's default for it."""
    _, cfg = loaded
    assert is_policy_on(cfg.security) is True


@pytest.mark.parametrize("loaded", list(Dial), indirect=True)
def test_every_bar_is_a_threshold_the_policy_recognises(loaded):
    """A bar the policy does not know is not an error upstream: `threshold()`
    downgrades it to `none`. Compare against the dial, not against `none`."""
    dial, cfg = loaded
    bars = budget_for(dial).approval_bars
    policy = cfg.security.approval_policy
    for context in CONTEXTS:
        assert threshold(policy, context) == getattr(bars, context)


@pytest.mark.parametrize("loaded", list(Dial), indirect=True)
def test_each_bar_admits_exactly_the_classes_at_or_below_it(loaded):
    dial, cfg = loaded
    bars = budget_for(dial).approval_bars
    policy = cfg.security.approval_policy
    for context in CONTEXTS:
        bar = getattr(bars, context)
        for cls in CLASSES:
            # `rank(NONE)` is -1, so a `none` bar admits nothing without a case.
            gated_out = cls == INSTALL and context != SANDBOXED
            expected = not gated_out and rank(cls) <= rank(bar)
            assert auto_approved(policy, context, cls) is expected, (
                f"{dial.value}/{context} bar {bar}: {cls}"
            )


@pytest.mark.parametrize("loaded", list(Dial), indirect=True)
def test_install_asks_at_every_dial_outside_the_sandbox(loaded):
    """`trust.py` states this as a code invariant upstream instead of giving
    `install` a field of its own; nothing in HAI OS could restore it. Inside
    `sandboxed` the bar decides, so Observer's `none` still asks (D.51)."""
    dial, cfg = loaded
    policy = cfg.security.approval_policy
    for context in CONTEXTS:
        if context != SANDBOXED:
            assert auto_approved(policy, context, INSTALL) is False
    sandboxed_bar = budget_for(dial).approval_bars.sandboxed
    assert auto_approved(policy, SANDBOXED, INSTALL) is (sandboxed_bar != "none")


@pytest.mark.parametrize("loaded", list(Dial), indirect=True)
def test_the_acp_context_is_one_the_policy_ranks(loaded):
    """ACP requests are judged in the autonomous lane; a context name outside
    `CONTEXTS` would make every one of them ask, whatever the dial says."""
    _, cfg = loaded
    assert cfg.acp.permissions.enabled is True
    assert cfg.acp.permissions.context in CONTEXTS
