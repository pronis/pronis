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
    assert gen["id"] == "box/tiiny/orcarouter/Qwen4-35B-A3B-Uncensored"
    assert gen["baseUrl"] == "http://127.0.0.1:18701/v1" and gen["envKey"] == "PRONIS_TOKEN"
    config = gen["generationConfig"]
    assert config["contextWindowSize"] == 131072
    assert config["extra_body"] == {"chat_template_kwargs": {"enable_thinking": True}, "temperature": 0.6,
                                    "top_p": 0.95, "top_k": 20}
    assert config["samplingParams"] == {"max_tokens": 16384}
    assert config["customHeaders"] == {"x-pronis-priority": "background"}
    off = cli_agent.qwen_settings(_tier("tiiny"), background=False, max_time_s=1800)
    config = off["modelProviders"]["openai"][0]["generationConfig"]
    assert config["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
    assert config["samplingParams"] == {"max_tokens": 4096} and "customHeaders" not in config
    assert off["privacy"]["usageStatisticsEnabled"] is False and off["general"]["enableAutoUpdate"] is False


def test_pi_gets_the_same_and_thinks_only_on_a_thinking_tier():
    provider = cli_agent.pi_models(_tier("tiiny-think"), background=True)["providers"]["hai"]
    (model,) = provider["models"]
    assert provider["apiKey"] == "$PRONIS_TOKEN" and provider["headers"] == {"x-pronis-priority": "background"}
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
    monkeypatch.delenv("PRONIS_TOKEN", raising=False)
    monkeypatch.setattr(cli_agent, "HARNESS_DIR", tmp_path)
    (tmp_path / "pi" / "node_modules" / ".bin").mkdir(parents=True)
    (tmp_path / "pi" / "node_modules" / ".bin" / "pi").write_text("")
    with pytest.raises(RuntimeError, match="PRONIS_TOKEN"):
        CliAgentCandidate("pi", "tiiny").run(tmp_path / "repo", "goal")


def test_little_coder_reaches_hai_context_with_the_tiers_settings_and_no_gate_or_probe():
    data = cli_agent.little_coder_models(_tier("tiiny-think"), background=True)
    provider = data["providers"]["hai"]
    (model,) = provider["models"]
    # little-coder hands apiKey to its Pi unread, and Pi expands only `$NAME`: a bare name was sent as the key (401).
    assert provider["apiKey"] == "$PRONIS_TOKEN" and provider["baseUrl"] == "http://127.0.0.1:18701/v1"
    # It drops provider-level headers, so the priority rides on the model entry.
    assert model["headers"] == {"x-pronis-priority": "background"} and "headers" not in provider
    assert model["reasoning"] is True and model["compat"] == {"thinkingFormat": "qwen-chat-template"}
    assert (model["contextWindow"], model["maxTokens"]) == (131072, 16384)
    assert data["default"] == "hai/box/tiiny/orcarouter/Qwen4-35B-A3B-Uncensored"
    assert "headers" not in cli_agent.little_coder_models(_tier("tiiny"), background=False)["providers"]["hai"]["models"][0]
    argv = cli_agent.inner_argv("little-coder", _tier("tiiny"), "the goal", max_time_s=60)
    assert argv[0].endswith("/node_modules/.bin/little-coder") and "-p" in argv
    assert argv[argv.index("--model") + 1] == "hai/box/tiiny/orcarouter/Qwen4-35B-A3B-Uncensored"
    assert argv[argv.index("--thinking") + 1] == "off" and argv[-1] == "the goal"
    # The Pi little-coder 1.20 bundles (0.83) has no `--` end of options: it read `--` as a flag and ran nothing.
    assert "--" not in argv
    # Its default permission gate refuses pytest; nobody is there to approve, so the cell would only fail.
    env = cli_agent.HARNESS_ENV["little-coder"]
    assert env["LITTLE_CODER_PERMISSION_MODE"] == "accept-all"
    assert env["LITTLE_CODER_NO_UPDATE_CHECK"] == "1" and env["LITTLE_CODER_NO_CTX_PROBE"] == "1"


def test_little_coders_config_lands_where_it_reads_it(tmp_path):
    cli_agent.write_home("little-coder", _tier("tiiny"), tmp_path, background=False, max_time_s=60)
    assert json.loads((tmp_path / ".config" / "little-coder" / "models.json").read_text())["providers"]["hai"]


def test_villani_runs_its_own_headless_cli_behind_the_relay_with_no_key_on_its_command_line():
    argv = cli_agent.inner_argv("villani", _tier("tiiny-think"), "the goal", max_time_s=60, background=True)
    split = argv.index("--")
    relay, villani = argv[:split], argv[split + 1:]
    assert relay[:3] == ["python3", "-I", cli_agent.SANDBOX_RELAY]
    listen, upstream, extra, background = relay[3:]
    assert upstream == "18701" and background == "1"
    assert json.loads(extra) == {"chat_template_kwargs": {"enable_thinking": True}, "temperature": 0.6,
                                 "top_p": 0.95, "top_k": 20}
    assert villani[:3] == [f"{cli_agent.SANDBOX_HARNESS}/villani-code/villani-code", "run", "the goal"]
    assert villani[villani.index("--base-url") + 1] == f"http://127.0.0.1:{listen}/v1"
    assert villani[villani.index("--model") + 1] == "box/tiiny/orcarouter/Qwen4-35B-A3B-Uncensored"
    assert villani[villani.index("--max-tokens") + 1] == "16384"
    assert "--auto-approve" in villani and "--api-key" not in villani
    assert "--no-stream" not in villani, "a reply streamed keeps Villani's 300 s read timeout from firing"
    off = cli_agent.inner_argv("villani", _tier("tiiny"), "g", max_time_s=60, background=False)
    assert off[off.index("--") - 1] == "0"


def test_the_relay_adds_the_key_and_priority_and_keeps_the_key_from_the_harness(tmp_path, monkeypatch):
    import subprocess
    import sys
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen = {}

    class Upstream(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["auth"], seen["priority"] = self.headers["Authorization"], self.headers.get("x-pronis-priority")
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *a):
            pass

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    child = ("import os, urllib.request, sys\n"
             "assert 'PRONIS_TOKEN' not in os.environ\n"
             "r = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18799/v1/chat/completions',"
             " b'{\"model\": \"m\"}', {'Content-Type': 'application/json'}))\n"
             "sys.exit(0 if r.status == 200 else 3)\n")
    relay = cli_agent.Path(cli_agent.__file__).with_name("header_relay.py")
    proc = subprocess.run([sys.executable, "-I", str(relay), "18799", str(upstream.server_address[1]),
                           '{"chat_template_kwargs": {"enable_thinking": false}}', "1", "--", sys.executable, "-c", child],
                          env={"PRONIS_TOKEN": "secret-for-test", "PATH": "/usr/bin"}, capture_output=True, text=True,
                          timeout=30, check=False)
    upstream.shutdown()
    assert proc.returncode == 0, proc.stderr
    assert seen == {"auth": "Bearer secret-for-test", "priority": "background",
                    "body": {"model": "m", "chat_template_kwargs": {"enable_thinking": False}}}


def test_the_relay_passes_a_streamed_reply_on_as_it_arrives():
    """Villani's client gives up after 300 s without a byte (run I, 3 cells): a relay that waited for the
    whole reply let a long generation kill it, though the model was still streaming."""
    import subprocess
    import sys
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Upstream(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # chunked, as hai-context streams

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for line in (b"data: first\n\n", b"data: [DONE]\n\n"):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(line), line))
                self.wfile.flush()
                time.sleep(1.5)  # each gap under the client's 2 s, the whole reply over it
            self.wfile.write(b"0\r\n\r\n")

        def log_message(self, *a):
            pass

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    # Times out after 2 s without a byte, as Villani's client does after 300 s.
    child = ("import socket, sys, time, urllib.request\n"
             "r = urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:18798/v1/chat/completions',"
             " b'{\"model\": \"m\"}', {'Content-Type': 'application/json'}), timeout=2)\n"
             "lines = [r.readline() for _ in range(4)]\n"
             "sys.exit(0 if lines == [b'data: first\\n', b'\\n', b'data: [DONE]\\n', b'\\n'] else 3)\n")
    relay = cli_agent.Path(cli_agent.__file__).with_name("header_relay.py")
    proc = subprocess.run([sys.executable, "-I", str(relay), "18798", str(upstream.server_address[1]), "{}", "0",
                           "--", sys.executable, "-c", child],
                          env={"PRONIS_TOKEN": "t", "PATH": "/usr/bin"}, capture_output=True, text=True, timeout=30, check=False)
    upstream.shutdown()
    assert proc.returncode == 0, proc.stderr[-800:]
