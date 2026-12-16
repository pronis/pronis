"""The Talk limit at the `code` tool's door (D.207): a runner whose models are outside the limit
is refused at the precheck, before any card, and again at execute, because the limit can change
while an approval card waits. Journeys run the real `CodeTool` over the real tier catalogue."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from background import coder, plugin, talk_limit  # noqa: E402

OPTIONS = [
    {"key": "omp-door", "title": "omp through context"},
    {"key": "claude", "title": "Claude Code"},
    {"key": "omp-cloud", "title": "omp on the ChatGPT plan"},
    {"key": "omp", "title": "omp as configured"},
]


def _set(monkeypatch, tmp_path: Path, value) -> None:
    file = tmp_path / "talk-ceiling.json"
    if value is not None:
        file.write_text(json.dumps({"ceiling": value}))
    monkeypatch.setenv("PRONIS_TALK_CEILING_FILE", str(file))


def _tool() -> plugin.CodeTool:
    return plugin.CodeTool(list_launchers=lambda: OPTIONS, ask=lambda *a, **k: pytest.fail("it ran"))


def _call(tmp_path: Path, runner: str) -> dict:
    return {"levels": ["look"], "cwd": str(tmp_path), "runner": runner}


# runner -> the values at which it is refused; the catalogue's planner, judge and ladder
# use the subscription, so the lane is refused wherever the subscription is.
REFUSED_AT = {
    "lane": {"local", "cloud"},
    "ask": {"local", "cloud"},
    "claude": {"local", "cloud"},
    "claude-shared": {"local", "cloud"},
    "omp-cloud": {"local", "cloud"},
    "omp-door": {"local", "subscription"},
    "omp": {"local", "cloud", "subscription"},
}


@pytest.mark.parametrize("value", ["none", "local", "cloud", "subscription"])
@pytest.mark.parametrize("runner", sorted(REFUSED_AT))
def test_a_runner_is_refused_exactly_where_a_model_it_may_use_is_outside(value, runner, tmp_path, monkeypatch) -> None:
    _set(monkeypatch, tmp_path, value)
    why = talk_limit.refusal(runner, coder.load_catalogue)
    if value in REFUSED_AT[runner]:
        assert why and "Talk is limited to" in why and f"`{runner}`" in why
    else:
        assert why is None


def test_the_precheck_refuses_before_any_card_and_execute_does_not_run(tmp_path, monkeypatch) -> None:
    _set(monkeypatch, tmp_path, "local")
    call = _call(tmp_path, "ask")
    assert "Talk is limited to own computers" in _tool().precheck(call)
    assert not _tool().execute(**call).success


def test_a_limit_set_while_the_card_waits_stops_the_run(tmp_path, monkeypatch) -> None:
    _set(monkeypatch, tmp_path, "none")
    call = _call(tmp_path, "ask")
    assert _tool().precheck(call) is None
    (tmp_path / "talk-ceiling.json").write_text(json.dumps({"ceiling": "local"}))
    result = _tool().execute(**call)
    assert not result.success and "Talk is limited to" in result.content


def test_no_file_means_no_limit_and_a_damaged_one_means_local(tmp_path, monkeypatch) -> None:
    _set(monkeypatch, tmp_path, None)
    assert talk_limit.current() == "none"
    for bad in ("{not json", json.dumps({"ceiling": "everything"}), json.dumps(["local"])):
        (tmp_path / "talk-ceiling.json").write_text(bad)
        assert talk_limit.current() == "local"


def test_a_runner_it_cannot_place_is_outside_whenever_a_limit_is_set(tmp_path, monkeypatch) -> None:
    _set(monkeypatch, tmp_path, "subscription")
    assert talk_limit.refusal("new-launcher", coder.load_catalogue)
    (tmp_path / "talk-ceiling.json").write_text(json.dumps({"ceiling": "none"}))
    assert talk_limit.refusal("new-launcher", coder.load_catalogue) is None


def test_an_unreadable_catalogue_is_outside_never_open(tmp_path, monkeypatch) -> None:
    _set(monkeypatch, tmp_path, "subscription")

    def broken():
        raise coder.CoderError("no catalogue")

    assert talk_limit.refusal("lane", broken)


def test_the_default_catalogue_lane_is_classified_by_its_tiers() -> None:
    kinds = {t.name: talk_limit.tier_kind(t) for t in coder.load_catalogue().offered()}
    assert kinds and "plan" in kinds.values()
