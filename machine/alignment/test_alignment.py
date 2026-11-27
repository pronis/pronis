"""The SOUL/USER proposals fit SystemPromptBuilder under the example config's
budgets and would not under upstream's defaults; nothing touches
~/.openjarvis. Real builder, real config loader, no fakes."""

from __future__ import annotations

from pathlib import Path

import pytest
from openjarvis.core.config import MemoryFilesConfig, SystemPromptConfig, load_config
from openjarvis.prompt.builder import SystemPromptBuilder
from openjarvis.security.trust import TrustTier

HERE = Path(__file__).parent
REPO = HERE.parent.parent
EXAMPLE_CONFIG = HERE / "config.example.toml"
SOUL = HERE / "proposals" / "SOUL.md"
USER = HERE / "proposals" / "USER.md"
USER_TEMPLATE = HERE / "proposals" / "USER.template.md"


@pytest.fixture
def cfg(monkeypatch, tmp_path):
    # load_config creates its config dir; point that at tmp so the test can
    # never write under ~/.openjarvis, which is exactly what "proposal" means.
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "openjarvis-home"))
    return load_config(EXAMPLE_CONFIG)


def _memory_files(cfg) -> MemoryFilesConfig:
    mf = cfg.memory_files
    resolve = lambda p: str(REPO / p) if p else ""  # noqa: E731
    return MemoryFilesConfig(
        soul_path=resolve(mf.soul_path),
        memory_path=resolve(mf.memory_path),
        user_path=resolve(mf.user_path),
    )


def test_example_config_points_inside_the_repo_not_the_home_dir(cfg):
    for p in (cfg.memory_files.soul_path, cfg.memory_files.user_path):
        assert not Path(p).is_absolute() and (REPO / p).is_file(), p
    assert cfg.memory_files.memory_path == ""


def test_drafts_fit_the_raised_budgets_untruncated(cfg):
    builder = SystemPromptBuilder(
        agent_template="",
        memory_files_config=_memory_files(cfg),
        system_prompt_config=cfg.system_prompt,
    )
    sections = {s.name: s for s in builder.sections()}
    assert set(sections) == {"soul", "user", "current_time"}
    assert sections["soul"].content == "## Agent Persona\n\n" + SOUL.read_text(encoding="utf-8")
    assert sections["user"].content == "## User Profile\n\n" + USER.read_text(encoding="utf-8")
    assert sections["soul"].cache_segment == sections["user"].cache_segment == "frozen_prefix"
    assert "truncated" not in builder.build()


def test_upstream_defaults_would_truncate_both_which_is_why_the_config_raises_them(cfg):
    defaults = SystemPromptConfig()
    assert len(SOUL.read_text(encoding="utf-8")) > defaults.soul_max_chars
    # USER.md is each box's own and may be short; the template a fresh box copies is not.
    assert len(USER_TEMPLATE.read_text(encoding="utf-8")) > defaults.user_max_chars
    builder = SystemPromptBuilder(
        agent_template="", memory_files_config=_memory_files(cfg), system_prompt_config=defaults
    )
    over = 1 + (len(USER.read_text(encoding="utf-8")) > defaults.user_max_chars)
    assert builder.build().count("truncated") == over


def test_soul_names_the_forks_trust_tiers():
    soul = SOUL.read_text(encoding="utf-8")
    for tier in TrustTier:
        assert f"**{tier.value}**" in soul, tier


def test_unknown_sender_still_gets_the_constitution(cfg):
    builder = SystemPromptBuilder(
        agent_template="",
        memory_files_config=_memory_files(cfg),
        system_prompt_config=cfg.system_prompt,
    )
    builder.private_session = True
    # The constitution stays; the owner's profile does not (EvolveJarvis 09011bb4).
    assert [s.name for s in builder.sections()] == ["soul", "current_time"]
