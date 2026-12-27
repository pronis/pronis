"""The `trim-model-log` job against a real HTTP server standing in for context, run as the runner runs it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import runner

SCRIPT = Path(__file__).with_name("trim_model_log.py")


@pytest.fixture
def context():
    class Context(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.server.asked.append((self.path, self.headers["Authorization"], body))
            status, answer = self.server.answers.pop(0)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Context)
    server.asked, server.answers = [], []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def run(context, tmp_path, **env):
    tokens = tmp_path / "tokens"
    tokens.mkdir(exist_ok=True)
    (tokens / "scheduler").write_text("runner-secret")
    (tokens / "gateway").write_text("gateway-secret")
    report = tmp_path / "report.txt"
    done = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=60, env={
        **{k: v for k, v in os.environ.items() if k != "PRONIS_MODEL_LOG_DAYS"},
        "PRONIS_TOKEN_DIR": str(tokens), "PRONIS_JOB_REPORT": str(report),
        "PRONIS_CONTEXT_URL": f"http://127.0.0.1:{context.server_port}/v1/tokens/spent", **env})
    return done, report.read_text() if report.exists() else ""


def test_it_asks_until_no_old_text_is_left_and_says_how_much_went(context, tmp_path):
    context.answers = [(200, b'{"emptied": 1200, "more": true}'), (200, b'{"emptied": 34, "more": false}')]
    done, report = run(context, tmp_path)
    assert done.returncode == 0, done.stderr
    assert context.asked == [("/v1/context/drop-text", "Bearer runner-secret", {"days": 7})] * 2
    assert report == "Emptied the text of 1,234 model calls older than 7 days."


def test_the_panels_number_of_days_is_sent_and_an_empty_pass_posts_no_notice(context, tmp_path):
    context.answers = [(200, b'{"emptied": 0, "more": false}')]
    done, report = run(context, tmp_path, PRONIS_MODEL_LOG_DAYS="30")
    assert (done.returncode, report) == (0, "")
    assert [body for _, _, body in context.asked] == [{"days": 30}]


@pytest.mark.parametrize("answer", [
    (404, b'{"error": "a context from before the route"}'), (503, b"busy"), (200, b"not json"), (200, b"{}"),
])
def test_an_answer_that_is_not_one_fails_the_run(context, tmp_path, answer):
    context.answers = [answer]
    done, report = run(context, tmp_path)
    assert (done.returncode, report) == (1, "")
    assert "trim-model-log: " in done.stderr


@pytest.mark.parametrize("days", ["0", "-3", "week"])
def test_days_that_are_no_number_ask_for_nothing(context, tmp_path, days):
    done, _ = run(context, tmp_path, PRONIS_MODEL_LOG_DAYS=days)
    assert done.returncode == 2
    assert context.asked == []


def test_it_ships_switched_off():
    # The tracked file alone: `load_jobs` merges this box's own switch over it.
    shipped = tomllib.loads(Path(runner.__file__).with_name("jobs.toml").read_text())
    assert shipped["jobs"]["trim-model-log"]["enabled"] is False


def test_a_reply_slower_than_the_timeout_is_asked_again(context, tmp_path, monkeypatch, capsys):
    """The first pass on a log from before incremental vacuum rewrites it whole, holding context's
    loop past one call's timeout (5 GB took about 105 s, 2026-12-26): the run asks again, not fails."""
    import time

    import trim_model_log

    handler = context.RequestHandlerClass
    answer_once = handler.do_POST

    def slow_first(self):
        if not context.asked:
            time.sleep(0.6)
        answer_once(self)

    monkeypatch.setattr(handler, "do_POST", slow_first)
    context.answers = [(200, b'{"emptied": 5, "more": false}'), (200, b'{"emptied": 0, "more": false}')]
    tokens = tmp_path / "tokens"
    tokens.mkdir()
    (tokens / "scheduler").write_text("runner-secret")
    monkeypatch.setattr(trim_model_log.runner, "TOKEN_DIR", tokens)  # read at import, so the env var comes too late
    monkeypatch.delenv("PRONIS_MODEL_LOG_DAYS", raising=False)
    monkeypatch.delenv("PRONIS_JOB_REPORT", raising=False)
    monkeypatch.setattr(trim_model_log, "TIMEOUT_S", 0.3)
    monkeypatch.setattr(trim_model_log, "RETRY_WAIT_S", 0.5)
    monkeypatch.setattr(trim_model_log, "URL", f"http://127.0.0.1:{context.server_port}/v1/context/drop-text")
    assert trim_model_log.main() == 0, capsys.readouterr().err
    assert len(context.asked) == 2
