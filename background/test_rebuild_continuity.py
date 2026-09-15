"""The by-rule continuity rebuild, against a fake engine. No anneal store is opened."""

from __future__ import annotations

import rebuild_continuity

OBSERVATION = {
    "content": "Restarted the gateway and confirmed three tools registered.",
    "metadata": {"tier": "anneal", "episode_id": "527e26d5", "episode_type": "observation",
                 "at": "2026-09-14T10:00:00Z"},
}
DECISION = {
    "content": "Continuity rebuilt by rule on 2026-09-15.",
    "metadata": {"tier": "anneal", "episode_id": "aaaa1111", "episode_type": "decision",
                 "at": "2026-09-15T18:00:00Z"},
}
PAGE = {"content": "a memoryfield page, not an episode", "metadata": {"tier": "memoryfield"}}


def _section(text: str, heading: str) -> str:
    return text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]


class FakeEngine:
    def __init__(self, *, save_fails: bool = False) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.save_fails = save_fails

    def __call__(self, path: str, body: dict, timeout: float) -> dict:
        self.calls.append((path, body))
        if path == "/v1/memory/search":
            return {"results": [DECISION, PAGE, OBSERVATION]}
        if path == "/v1/memory/wrap/prepare":
            return {"ready": True, "package": "package", "wrap_token": "tok"}
        if path == "/v1/memory/wrap/save" and self.save_fails:
            raise RuntimeError("anneal refused the continuity")
        return {}


def test_build_keeps_every_episode_in_its_section_and_graduates_nothing():
    text = rebuild_continuity.build([OBSERVATION, DECISION], "2026-09-15", "it invented patterns")

    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == ["## State", "## Patterns", "## Decisions", "## Context"]
    assert "aaaa1111" in _section(text, "Decisions")
    assert "527e26d5" not in _section(text, "Decisions")
    assert "527e26d5" in _section(text, "Context")
    assert "None graduated" in _section(text, "Patterns")


def test_main_records_first_then_saves_only_episodes_into_the_wrap_it_opened():
    engine = FakeEngine()

    assert rebuild_continuity.main(["it invented patterns"], call=engine) == 0

    assert [path for path, _ in engine.calls] == [
        "/v1/memory/store",
        "/v1/memory/search",
        "/v1/memory/wrap/prepare",
        "/v1/memory/wrap/save",
    ]
    assert engine.calls[0][1]["metadata"] == {"tier": "anneal", "episode_type": "decision"}
    saved = engine.calls[-1][1]
    assert saved["wrap_token"] == "tok"
    assert "527e26d5" in saved["text"]
    assert "memoryfield page" not in saved["text"]


def test_a_refused_save_cancels_the_wrap_and_exits_nonzero():
    engine = FakeEngine(save_fails=True)

    assert rebuild_continuity.main(["it invented patterns"], call=engine) == 1
    assert engine.calls[-1][0] == "/v1/memory/wrap/cancel"
