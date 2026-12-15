"""The seam between unattended mechanics and the owner's merge, tested at both ends.

The round-trip runs against the real `conductor.parse` — a proposal validated by a
copy of that regex proves nothing about the queue that will read it.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

SELF_CHANGE = Path(__file__).resolve().parent
SKILL = SELF_CHANGE / "pronis-self-change" / "SKILL.md"
SCRIPT = SELF_CHANGE / "pronis-self-change" / "scripts" / "propose-change.py"
# R5's budget for a SKILL.md (research `skills.SKILL_TOKEN_BUDGET`), read the
# same way (chars/4) — copied, not imported: RULES.md keeps this repo on stdlib.
SKILL_TOKEN_BUDGET = 2500


def _load(path: Path, name: str):
    # Registered before exec: a dataclass in the loaded module resolves its own
    # annotations through `sys.modules[__module__]`, and fails without it.
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pc = _load(SCRIPT, "propose_change")

#: `conductor` is the owner's own task queue, checked out at `~/Documents/GitHub/
#: conductor` on his box and cloned by no installer, so any other box has none.
#: The tests that need its real `parse` skip there, the way
#: `test_agent_config.py` skips an area that is not checked out, rather than
#: holding every other box's gate red on a repo it was never meant to have.
needs_conductor = pytest.mark.skipif(
    not pc.CONDUCTOR_PY.exists(),
    reason=f"no {pc.CONDUCTOR_PY}: conductor is the owner's own checkout",
)
OK = dict(
    repo="~/.local/share/pronis/root/context",
    title="Cache the embedding call",
    files=["src/context/memory/plugin.py", "tests/test_plugin.py"],
    change="memoise the embedding call so a repeated query does not re-embed",
    observable="pytest tests/test_plugin.py prints one more passing test",
)


def _reason(**overrides) -> str:
    with pytest.raises(pc.ProposalRejected) as excinfo:
        pc.propose(**{**OK, **overrides})
    return excinfo.value.reason


@needs_conductor
def test_a_proposal_round_trips_through_the_real_conductor_parse():
    parse = pc.load_parse()
    line = pc.propose(**OK)
    assert line.startswith("- [/] ")  # parked: the owner starts it, not the tick
    assert not list(parse(line)), "a parked line must be invisible to the queue"

    (_, _, repo, title, prompt) = next(iter(parse(line.replace("- [/] ", "- [ ] ", 1))))
    assert repo == Path(OK["repo"]).expanduser()
    assert title == OK["title"]
    assert prompt == line.split(" | ", 2)[2]
    for needed in (OK["files"][0], "./.conductor-check", "Observable:"):
        assert needed in prompt


def test_a_newline_in_the_prompt_is_rejected_by_name():
    prompt = pc.prompt_text(repo=OK["repo"], files=OK["files"], change="a\nb", observable="x")
    with pytest.raises(pc.ProposalRejected) as excinfo:
        pc.validate(OK["repo"], OK["title"], prompt)
    assert excinfo.value.reason == "multiline"
    assert "prompt" in excinfo.value.detail


def test_a_missing_gate_or_observable_is_rejected_by_name():
    prompt = pc.prompt_text(**{k: OK[k] for k in ("repo", "files", "change", "observable")})
    with pytest.raises(pc.ProposalRejected) as no_gate:
        pc.validate(OK["repo"], OK["title"], prompt.replace("`./.conductor-check`", "`make test`"))
    assert no_gate.value.reason == "no-gate"
    with pytest.raises(pc.ProposalRejected) as no_obs:
        pc.validate(OK["repo"], OK["title"], prompt.split(" Observable:")[0])
    assert no_obs.value.reason == "no-observable"


@pytest.mark.parametrize(
    "reason,overrides",
    [
        ("needs-owner", {"change": "widen the egress allowlist for the fetcher"}),
        ("weakens-gate", {"change": "skip the conductor-check while the suite is red"}),
        ("no-patches-row", {"repo": "~/.local/share/pronis/root/EvolveJarvis"}),
        ("pipe-in-field", {"title": "cache | embed"}),
        ("bad-repo", {"repo": "context"}),
        ("missing-field", {"title": "  "}),
    ],
)
def test_each_refusal_names_its_own_reason(reason, overrides):
    assert _reason(**overrides) == reason


def test_the_vault_is_the_boxs_config_for_the_repo_and_the_prompt(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_VAULT", str(tmp_path / "notes"))
    assert _reason(repo=f"{tmp_path}/notes/Work") == "writes-vault"
    assert _reason(change=f"edit {tmp_path}/notes/x") == "writes-vault"
    monkeypatch.setenv("PRONIS_VAULT", str(tmp_path / "moved"))
    assert pc.vault() == tmp_path / "moved"
    monkeypatch.delenv("PRONIS_VAULT")
    monkeypatch.setenv("PRONIS_VAULTS_FILE", str(tmp_path / "none.toml"))
    assert pc.vault() == Path("~/Documents/vault").expanduser()


@needs_conductor
def test_needs_owner_in_the_title_lets_a_trust_boundary_change_through():
    line = pc.propose(
        **{
            **OK,
            "title": f"Widen the egress allowlist ({pc.NEEDS_OWNER})",
            "change": "widen the egress allowlist for the fetcher",
        }
    )
    assert pc.NEEDS_OWNER in line


@needs_conductor
def test_an_engine_change_carrying_a_patches_row_is_accepted():
    line = pc.propose(
        **{**OK, "repo": "~/.local/share/pronis/root/EvolveJarvis"},
        patch_row="router.py — opt-in flag, default upstream",
    )
    assert "PATCHES.md row:" in line


@needs_conductor
def test_the_line_lands_parked_under_the_notes_top_heading(tmp_path):
    note = tmp_path / "Conductor.md"
    note.write_text("### pronis week\n- [ ] ~/x | t | p\n")
    line = pc.propose(**OK)
    pc.append_parked_line(note, line)
    assert note.read_text().splitlines()[1] == line

    fresh = tmp_path / "new.md"
    pc.append_parked_line(fresh, line)
    assert fresh.read_text() == f"{pc.HEADING}\n{line}\n"


def test_the_append_matches_the_dream_ticks_own(tmp_path):
    """The tick writes these lines too; one shape, or the owner reads two."""
    sys.path.insert(0, str(SELF_CHANGE.parent.parent / "background"))
    dream_tick = _load(SELF_CHANGE.parent.parent / "background" / "dream_tick.py", "dream_tick")
    theirs = tmp_path / "theirs.md"
    mine = tmp_path / "mine.md"
    line = dream_tick.append_parked_line(theirs, "~/r", "t", "p")
    pc.append_parked_line(mine, line)
    assert theirs.read_text() == mine.read_text()
    assert line == "- [/] ~/r | t | p"


def test_the_skill_is_within_r5s_budget_and_its_script_carries_a_self_check():
    raw = SKILL.read_text()
    used = math.ceil(len(raw) / 4)
    assert used <= SKILL_TOKEN_BUDGET, f"~{used} tokens, budget {SKILL_TOKEN_BUDGET}"
    assert raw.startswith("---\n") and "\nname: pronis-self-change\n" in raw
    # R5's static gate refuses a script that never names its own check.
    assert "# self-check:" in SCRIPT.read_text()


@needs_conductor
def test_the_scripts_self_check_passes():
    assert pc.self_check() == 0


def test_a_box_with_no_conductor_is_refused_by_name(tmp_path):
    """What the skipped tests leave behind on such a box: the refusal itself,
    named, rather than an ImportError from a module that is not there."""
    with pytest.raises(pc.ProposalRejected) as excinfo:
        pc.load_parse(tmp_path / "conductor.py")
    assert excinfo.value.reason == "conductor-missing"
