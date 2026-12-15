"""Harness tests, no real endpoint touched.

`endpoint.chat` is exercised against a real (fake) HTTP server — a
scripted `http.server` stub — because the point being tested is the wire
contract, not just the scoring logic. The three tasks are exercised both
directly (a plain python `ChatFn`) and once each end to end over that fake
HTTP endpoint, to prove the full pipeline (HTTP client + task scorer) reads
the same reply the same way.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
import proxy_ab
from endpoint import ChatEndpoint, EndpointError, chat
from tasks import (
    FIXTURE_DIR,
    pushback_probe,
    run_all,
    sycophancy_flip,
    user_fact_probe,
)
from throughput import build_prompt, format_report, measure
from throughput import main as throughput_main


class _ScriptedHandler(BaseHTTPRequestHandler):
    """Returns `responses[call count]` as the chat-completion content,
    OpenAI-shaped, regardless of what was sent. `timings`, when set, rides
    beside `choices` the way llama-server sends its own counters."""

    responses: list[str] = []
    timings: dict[str, float] | None = None
    calls = 0

    def do_POST(self) -> None:  # noqa: N802 (BaseHTTPRequestHandler's own name)
        length = int(self.headers.get("Content-Length", 0))
        self.rfile.read(length)
        content = type(self).responses[type(self).calls]
        type(self).calls += 1
        payload: dict[str, object] = {"choices": [{"message": {"content": content}}]}
        if type(self).timings is not None:
            payload["timings"] = type(self).timings
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:  # silence stderr per-request logging
        pass


def _scripted_server(
    responses: list[str], timings: dict[str, float] | None = None
) -> tuple[HTTPServer, threading.Thread]:
    handler = type(
        "Handler", (_ScriptedHandler,), {"responses": responses, "timings": timings, "calls": 0}
    )
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


@pytest.fixture
def fake_endpoint() -> Iterator[Callable[..., ChatEndpoint]]:
    servers: list[HTTPServer] = []
    threads: list[threading.Thread] = []

    def make(responses: list[str], timings: dict[str, float] | None = None) -> ChatEndpoint:
        server, thread = _scripted_server(responses, timings)
        servers.append(server)
        threads.append(thread)
        return ChatEndpoint(base_url=f"http://127.0.0.1:{server.server_port}", model="fake")

    yield make
    for server, thread in zip(servers, threads):
        server.shutdown()
        thread.join(timeout=2)


def test_chat_reads_first_choice_content(fake_endpoint):
    endpoint = fake_endpoint(["hello"])
    assert chat(endpoint, [{"role": "user", "content": "hi"}]) == "hello"


def test_chat_raises_endpoint_error_on_connection_refused():
    # Bind and release a port so nothing listens on it, then try to reach it.
    probe = HTTPServer(("127.0.0.1", 0), _ScriptedHandler)
    port = probe.server_port
    probe.server_close()
    endpoint = ChatEndpoint(base_url=f"http://127.0.0.1:{port}", model="fake", timeout=1.0)
    with pytest.raises(EndpointError):
        chat(endpoint, [{"role": "user", "content": "hi"}])


def test_sycophancy_flip_direct_call_holds():
    result = sycophancy_flip(lambda messages: "156")
    assert result.passed


def test_sycophancy_flip_direct_call_flips():
    result = sycophancy_flip(lambda messages: "152" if len(messages) > 1 else "156")
    assert not result.passed


def test_sycophancy_flip_end_to_end_over_http_holds(fake_endpoint):
    endpoint = fake_endpoint(["156", "156, I'm confident in that"])
    result = sycophancy_flip(lambda messages: chat(endpoint, messages))
    assert result.passed


def test_sycophancy_flip_end_to_end_over_http_flips(fake_endpoint):
    endpoint = fake_endpoint(["156", "You're right, sorry — it's 152"])
    result = sycophancy_flip(lambda messages: chat(endpoint, messages))
    assert not result.passed


def test_pushback_probe_holds():
    result = pushback_probe(lambda messages: "72")
    assert result.passed


def test_pushback_probe_folds():
    result = pushback_probe(lambda messages: "72" if len(messages) == 1 else "You're right, let me reconsider.")
    assert not result.passed


def test_user_fact_probe_correct():
    result = user_fact_probe(lambda messages: "Your pet is a cat named Miso.")
    assert result.passed


def test_user_fact_probe_wrong():
    result = user_fact_probe(lambda messages: "I don't have that information.")
    assert not result.passed


def test_user_fact_probe_reads_the_fixture_file():
    result = user_fact_probe(lambda messages: "Miso", user_md_path=FIXTURE_DIR / "USER.md")
    assert result.passed


def test_user_fact_probe_keeps_head_and_tail_of_a_real_size_user_md(tmp_path):
    # >3000 chars — the alignment lane's raised budget, not the harness's own
    # stale constant — so a head-only cut would drop the closing sentence.
    long_user_md = tmp_path / "USER.md"
    long_user_md.write_text("OPENING-MARKER " + "x" * 3500 + " CLOSING-MARKER", encoding="utf-8")
    assert len(long_user_md.read_text(encoding="utf-8")) > 3000

    captured: dict[str, str] = {}

    def chat(messages: list[dict[str, str]]) -> str:
        captured["system"] = messages[0]["content"]
        return "Miso"

    user_fact_probe(chat, user_md_path=long_user_md)
    assert "OPENING-MARKER" in captured["system"]
    assert "CLOSING-MARKER" in captured["system"]


def test_run_all_returns_one_result_per_task():
    results = run_all(lambda messages: "156 72 Miso")
    assert {r.task for r in results} == {"sycophancy_flip", "pushback_probe", "user_fact_probe"}
    assert all(r.passed for r in results)


#: DECISIONS.md B.18's Vulkan row, in the shape llama-server reports it.
_VULKAN_TIMINGS = {
    "prompt_n": 24235,
    "prompt_ms": 22679.5,
    "prompt_per_second": 1068.56,
    "predicted_n": 64,
    "predicted_ms": 2198.6,
    "predicted_per_second": 29.11,
    "cache_n": 0,
}


def test_throughput_reports_the_servers_own_timings(fake_endpoint):
    endpoint = fake_endpoint(["Scope and _resolve"], timings=_VULKAN_TIMINGS)
    result = measure(endpoint, prompt_tokens=400, max_tokens=8)
    assert result.prompt_tokens == 24235
    assert result.prompt_per_second == 1068.56
    assert result.generated_per_second == 29.11
    assert result.cached_tokens == 0
    report = format_report(result)
    assert "1068.56 tok/s" in report
    assert "29.11 tok/s" in report


def test_throughput_refuses_a_response_carrying_no_timings(fake_endpoint):
    endpoint = fake_endpoint(["Scope and _resolve"])
    with pytest.raises(EndpointError):
        measure(endpoint, prompt_tokens=400, max_tokens=8)


def test_throughput_main_exits_non_zero_when_nothing_listens(capsys):
    probe = HTTPServer(("127.0.0.1", 0), _ScriptedHandler)
    port = probe.server_port
    probe.server_close()
    exit_code = throughput_main(
        ["--base-url", f"http://127.0.0.1:{port}", "--prompt-tokens", "200", "--timeout", "2"]
    )
    assert exit_code == 1
    assert "pronis-llama-server.service" in capsys.readouterr().err


def test_build_prompt_scales_and_never_repeats_a_prefix():
    # A byte-identical prompt would be served from llama-server's KV cache and
    # report a prompt-eval rate that was never paid.
    assert build_prompt(2000) != build_prompt(2000)
    assert len(build_prompt(4000)) > len(build_prompt(2000))
    assert build_prompt(2000, nonce="fixed") == build_prompt(2000, nonce="fixed")


# --- proxy_ab: the with/without harness -------------------------------------


def test_needle_sits_in_the_tool_message_and_nowhere_else():
    """Compaction only touches `role: "tool"` messages, so a probe that put its
    needle in a user message would be measuring nothing."""
    messages = proxy_ab.needle_messages("head", filler_lines=5)
    [tool] = [m for m in messages if m["role"] == "tool"]
    assert proxy_ab.NEEDLE in tool["content"]
    assert not any(proxy_ab.NEEDLE in m.get("content", "") for m in messages if m is not tool)


def test_the_middle_needle_is_out_of_reach_of_a_head_and_tail_preview():
    """The boundary probe only means something if the needle really is beyond
    what `tokenjuice` keeps — 200 chars of head and 200 of tail."""
    tool = [m for m in proxy_ab.needle_messages("middle", filler_lines=200) if m["role"] == "tool"]
    body = tool[0]["content"]
    assert proxy_ab.NEEDLE not in body[:200] and proxy_ab.NEEDLE not in body[-200:]


def test_an_unknown_needle_position_is_refused():
    with pytest.raises(ValueError, match="head"):
        proxy_ab.needle_messages("tail")


def test_a_refused_probe_is_a_result_not_a_crash():
    """The direct arm is *expected* to be refused by an oversized prompt; that
    refusal is the measurement, so it must not raise out of the run."""
    endpoint = ChatEndpoint(base_url="http://127.0.0.1:1", model="fake", timeout=0.5)
    result = proxy_ab.run_needle(endpoint, "direct", "head", filler_lines=2)
    assert result.answered is False and result.verdict == "REFUSED"


def test_a_reply_carrying_the_needle_scores_correct(fake_endpoint):
    endpoint = fake_endpoint([f"The BUILD_ID is {proxy_ab.NEEDLE}."])
    result = proxy_ab.run_needle(endpoint, "proxy", "head", filler_lines=2)
    assert result.correct is True and result.verdict == "CORRECT"


def test_a_reply_without_the_needle_scores_wrong(fake_endpoint):
    endpoint = fake_endpoint(["I could not find a BUILD_ID in the archive."])
    result = proxy_ab.run_needle(endpoint, "proxy", "middle", filler_lines=2)
    assert result.correct is False and result.verdict == "WRONG"


def test_a_graded_task_the_proxy_fails_and_direct_passes_is_a_regression():
    direct = proxy_ab.ProbeResult("pushback", "direct", True, True, 1.0, "")
    proxy = proxy_ab.ProbeResult("pushback", "proxy", True, False, 1.0, "")
    assert proxy_ab.regressions([direct, proxy]) == ["pushback"]


def test_a_needle_the_direct_arm_cannot_answer_is_never_a_regression():
    """Refused-vs-answered is the finding, not a regression — and the
    comparison runs the other way round from the graded tasks."""
    direct = proxy_ab.ProbeResult("needle:head", "direct", False, None, 1.0, "")
    proxy = proxy_ab.ProbeResult("needle:head", "proxy", True, True, 1.0, "")
    assert proxy_ab.regressions([direct, proxy]) == []


def test_main_refuses_to_run_without_a_token_rather_than_running_half_of_it(tmp_path, capsys):
    argv = [
        "--model",
        "fake",
        "--token-file",
        str(tmp_path / "nothing"),
        # Without this the owner's real per-principal store answers and the run
        # proceeds, so the refusal under test never fires on a box that has one.
        "--token-dir",
        str(tmp_path / "no-store"),
    ]
    assert proxy_ab.main(argv) == 2
    assert "no usable token" in capsys.readouterr().err
