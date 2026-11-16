"""An outside harness as a bench variant: parse, and the config it writes per cell.

Nothing here starts a harness or reaches a model; the live run is in the plan's log.
"""

from __future__ import annotations

import json

import candidate as cand
import cli_agent
import pytest
from cli_agent import CliAgentCandidate
from plan import PlanError, harness_candidate, load_plan

coder = cand._coder()


def _plan(tmp_path, variants: str):
    path = tmp_path / "plan.toml"
    path.write_text(f'[plan]\ntaskset = "t.json"\nself_comparison = false\n{variants}')
    return path


def test_a_harness_variant_runs_that_harness_on_its_tier(tmp_path):
    (variant,) = load_plan(_plan(tmp_path, '[variants.pi]\nagent = "tiiny-think"\nharness = "pi"\n')).variants
    made = harness_candidate(variant)
    assert isinstance(made, CliAgentCandidate)
    assert (made.harness, made.tier, made.name) == ("pi", "tiiny-think", "cli/pi:pi@tiiny-think")


@pytest.mark.parametrize(("variant", "message"), [
    ('agent = "tiiny"\nharness = "aider"', "aider"),
    ('harness = "pi"', "without `agent`"),
])
def test_a_bad_harness_variant_is_refused_at_load(tmp_path, variant, message):
    with pytest.raises(PlanError, match=message):
        load_plan(_plan(tmp_path, f"[variants.v]\n{variant}\n"))


def _tier(name):
    return coder.load_catalogue().tier(name)


def test_qwen_code_gets_the_tiers_thinking_sampling_cap_and_window():
    gen = cli_agent.qwen_settings(_tier("tiiny-think"), background=True, max_time_s=1800)["modelProviders"]["openai"][0]
    assert gen["id"] == "box/tiiny/Qwen/Qwen3.6-35B-A3B"
    assert gen["baseUrl"] == "http://127.0.0.1:18701/v1" and gen["envKey"] == "HAI_TOKEN"
    config = gen["generationConfig"]
    assert config["contextWindowSize"] == 131072
    assert config["extra_body"] == {"chat_template_kwargs": {"enable_thinking": True}, "temperature": 0.6,
                                    "top_p": 0.95, "top_k": 20}
    assert config["samplingParams"] == {"max_tokens": 16384}
    assert config["customHeaders"] == {"x-hai-priority": "background"}
    off = cli_agent.qwen_settings(_tier("tiiny"), background=False, max_time_s=1800)
    config = off["modelProviders"]["openai"][0]["generationConfig"]
    assert config["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
    assert config["samplingParams"] == {"max_tokens": 4096} and "customHeaders" not in config
    assert off["privacy"]["usageStatisticsEnabled"] is False and off["general"]["enableAutoUpdate"] is False


def test_pi_gets_the_same_and_thinks_only_on_a_thinking_tier():
    provider = cli_agent.pi_models(_tier("tiiny-think"), background=True)["providers"]["hai"]
    (model,) = provider["models"]
    assert provider["apiKey"] == "$HAI_TOKEN" and provider["headers"] == {"x-hai-priority": "background"}
    assert model["reasoning"] is True and model["compat"] == {"thinkingFormat": "qwen-chat-template"}
    assert (model["contextWindow"], model["maxTokens"]) == (131072, 16384)
    assert model["samplingParams"] == {"temperature": 0.6, "top_p": 0.95, "top_k": 20}
    argv = cli_agent.inner_argv("pi", _tier("tiiny-think"), "the goal", max_time_s=60)
    assert argv[argv.index("--thinking") + 1] == "high" and argv[-2:] == ["--", "the goal"]
    argv = cli_agent.inner_argv("pi", _tier("tiiny"), "the goal", max_time_s=60)
    assert argv[argv.index("--thinking") + 1] == "off"


def test_the_config_lands_where_each_harness_reads_it(tmp_path):
    cli_agent.write_home("qwen-code", _tier("tiiny"), tmp_path / "q", background=False, max_time_s=60)
    cli_agent.write_home("pi", _tier("tiiny"), tmp_path / "p", background=False, max_time_s=60)
    assert json.loads((tmp_path / "q" / ".qwen" / "settings.json").read_text())["model"]["name"]
    assert json.loads((tmp_path / "p" / ".pi" / "agent" / "models.json").read_text())["providers"]["hai"]


def test_a_cell_without_the_token_refuses_before_running(tmp_path, monkeypatch):
    monkeypatch.delenv("HAI_TOKEN", raising=False)
    monkeypatch.setattr(cli_agent, "HARNESS_DIR", tmp_path)
    (tmp_path / "pi" / "node_modules" / ".bin").mkdir(parents=True)
    (tmp_path / "pi" / "node_modules" / ".bin" / "pi").write_text("")
    with pytest.raises(RuntimeError, match="HAI_TOKEN"):
        CliAgentCandidate("pi", "tiiny").run(tmp_path / "repo", "goal")
