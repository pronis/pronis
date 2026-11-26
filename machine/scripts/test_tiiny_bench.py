"""tiiny_bench sends every answer through hai-context, so it waits in the box's queue (D.127)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import tiiny_bench


class FakeBox:
    """The box's own API: records each call; a launch succeeds, `running` lists `models`."""

    def __init__(self, models: list[str]) -> None:
        self.calls: list[tuple[str, str]] = []
        self.models = models

    def call(self, method: str, path: str, body=None, **_) -> dict:
        self.calls.append((method, path))
        if path == "/api/v1/models/running":
            rows = [{"model_id": m, "capabilities": ["main"]} for m in self.models]
            return {"status": 200, "body": json.dumps({"instances": {"running": rows}})}
        return {"status": 200, "body": "{}"}


def test_load_and_put_back_ask_their_answers_of_hai_context_never_of_the_box(monkeypatch):
    asked: list[str] = []

    def chat(model: str, body: dict, timeout: float = 600.0):
        asked.append(model)
        return {"choices": [{"message": {"content": "hi"}}]}, 0.1

    monkeypatch.setattr(tiiny_bench, "chat", chat)
    monkeypatch.setattr(tiiny_bench, "LOAD_SECONDS", 1.0)  # a regression fails, never hangs
    box = FakeBox(["Qwen/Q"])
    assert tiiny_bench.load(box, "tiiny", "Qwen/Q")["loaded"] is True
    report = tiiny_bench.put_back(box, [{"model_id": "Qwen/Q", "capabilities": ["main"]}], "tiiny")
    assert report["main_answers"] is True
    assert asked == ["box/tiiny/Qwen/Q", "box/tiiny/Qwen/Q"]
    assert not [p for _, p in box.calls if p.endswith("/chat/completions")]


class BusyBox(FakeBox):
    """A box loading a big model drops a launch sent meanwhile; only a later one takes."""

    def call(self, method: str, path: str, body=None, **_) -> dict:
        if path.endswith("/launch"):
            self.launches = getattr(self, "launches", 0) + 1
            if self.launches > 1:
                self.models.append(body["model_id"])
        return super().call(method, path, body)


def test_put_back_launches_again_a_model_whose_first_launch_was_dropped(monkeypatch):
    """Twice on 2026-11-26 the small models stayed off for all 900 s; a second launch took 15 s."""
    monkeypatch.setattr(tiiny_bench, "LOAD_SECONDS", 2.0)
    monkeypatch.setattr(tiiny_bench, "RELAUNCH_S", 0.0)
    monkeypatch.setattr(tiiny_bench.time, "sleep", lambda s: None)
    box = BusyBox([])
    report = tiiny_bench.put_back(box, [{"model_id": "Qwen/Embed"}], "tiiny")
    assert report["not_back"] == []


def test_put_back_asks_the_main_model_again_while_it_is_still_warming(monkeypatch):
    """On 2026-11-26 the 27B was listed running 36 s after its relaunch but did not answer yet;
    the same chat a minute later did, so a single try reported a working model as down."""
    answers = iter([({"error": "loading", "status": 503}, 0.1), ({"choices": [{}]}, 0.1)])
    monkeypatch.setattr(tiiny_bench, "chat", lambda model, body, timeout=600.0: next(answers))
    monkeypatch.setattr(tiiny_bench, "LOAD_SECONDS", 2.0)
    monkeypatch.setattr(tiiny_bench.time, "sleep", lambda s: None)
    report = tiiny_bench.put_back(FakeBox(["Qwen/Q"]), [{"model_id": "Qwen/Q", "capabilities": ["main"]}], "tiiny")
    assert report["main_answers"] is True
