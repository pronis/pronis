"""An outside coding agent (Qwen Code, Pi, little-coder, Villani Code) as a bench variant, in the lane's sandbox.

The bench's `agent` variant runs bare omp on one tier. This runs another harness on the
same tier instead, so a plan can compare harnesses with the model held fixed: same model
through hai-context, same window, same thinking switch and sampling (read from the tier's
`omp_model` table), same bwrap sandbox with only hai-context's port bridged in, same
locked `.venv`, and the same prompt (the task alone, as the bare omp agent gets it).

Each harness is installed by hand into its own npm prefix under `HARNESS_DIR`
(`npm install --prefix <dir>/<name> --ignore-scripts <package>@<version>`), never globally,
and mounted read-only. Villani Code is a release binary instead: its
`villani-runtime-v<version>-linux-x64.tar.gz`, checked against the release's `checksums.txt`
and unpacked into `<dir>/villani`. It runs its own headless `villani run`, not the Pi
extension: Pi's print mode answers every approval Villani asks for with a no. Its config is written per cell into a throwaway home beside the
repo copy, with telemetry and update checks off; the sandbox has no network anyway.
What differs from omp and is not held fixed: omp's tool-call gate (`omp_hook.js`), its
run monitor and its empty-stop detection; each harness runs with its own tools and its
own system prompt.
"""

from __future__ import annotations

import json
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import subprocess
from dataclasses import dataclass
from pathlib import Path

from bridge import port_bridge
from candidate import CandidateResult, _coder
from sandbox import bwrap_argv, pasta_problem, run_group

#: Where each harness's npm prefix lives on this box.
HARNESS_DIR = Path(pronis_env("PRONIS_HARNESS_DIR") or pronis_home("share") / "harnesses").expanduser()
#: hai-context, the only port a cell reaches.
CONTEXT_PORT = 18701
CONTEXT_URL = f"http://127.0.0.1:{CONTEXT_PORT}/v1"
SANDBOX_HARNESS = "/opt/harness"
SANDBOX_HOME = "/tmp/home"
SANDBOX_RELAY = "/opt/header_relay.py"
#: Where `header_relay.py` listens inside the sandbox, for a harness that cannot send our headers.
RELAY_PORT = 18719
#: The binary each harness's package installs, under its prefix.
BINARIES = {"qwen-code": "node_modules/.bin/qwen", "pi": "node_modules/.bin/pi",
            "little-coder": "node_modules/.bin/little-coder", "villani": "villani-code/villani-code"}
#: omp's own default reply cap, which `coder._with_model` writes unless the tier sets one.
DEFAULT_MAX_TOKENS = 4096


def _model_id(model: str) -> str:
    provider, _, model_id = model.partition("/")
    if provider != "hai" or not model_id:
        raise ValueError(f"an outside harness reaches hai-context only, so its tier names a hai/ model, not {model!r}")
    return model_id


def tier_settings(tier) -> dict:
    """What the tier holds fixed, in no harness's names: thinking, sampling, reply cap, window."""
    extra = dict(tier.omp_model or {})
    compat = dict(extra.get("compat") or {})
    return {
        "thinking": compat.get("thinkingFormat") == "qwen-chat-template",
        "sampling": dict(compat.get("extraBody") or {}),
        "max_tokens": int(extra.get("maxTokens", DEFAULT_MAX_TOKENS)),
        "window": int(tier.window or 32768),
    }


def qwen_settings(tier, *, background: bool, max_time_s: int) -> dict:
    """`~/.qwen/settings.json` for one cell."""
    held = tier_settings(tier)
    generation = {
        "contextWindowSize": held["window"],
        # Its default is 120 s a request; one long Tiiny prefill can take longer.
        "timeout": max_time_s * 1000,
        "extra_body": {"chat_template_kwargs": {"enable_thinking": held["thinking"]}, **held["sampling"]},
        "samplingParams": {"max_tokens": held["max_tokens"]},
    }
    if background:
        generation["customHeaders"] = {"x-pronis-priority": "background"}
    model_id = _model_id(tier.model)
    return {
        "modelProviders": {"openai": [{"id": model_id, "name": f"{model_id} through hai-context",
                                       "baseUrl": CONTEXT_URL, "envKey": "PRONIS_TOKEN",
                                       "generationConfig": generation}]},
        "security": {"auth": {"selectedType": "openai"}},
        "model": {"name": model_id},
        "privacy": {"usageStatisticsEnabled": False},
        "general": {"enableAutoUpdate": False},
        "telemetry": {"enabled": False},
    }


def pi_models(tier, *, background: bool) -> dict:
    """`~/.pi/agent/models.json` for one cell."""
    held = tier_settings(tier)
    provider = {
        "baseUrl": CONTEXT_URL,
        "api": "openai-completions",
        "apiKey": "$PRONIS_TOKEN",
        "models": [{
            "id": _model_id(tier.model),
            "reasoning": held["thinking"],
            "contextWindow": held["window"],
            "maxTokens": held["max_tokens"],
            # Sends chat_template_kwargs.enable_thinking, the switch llama.cpp reads, on or off.
            "compat": {"thinkingFormat": "qwen-chat-template"},
            "samplingParams": held["sampling"],
        }],
    }
    if background:
        provider["headers"] = {"x-pronis-priority": "background"}
    return {"providers": {"hai": provider}}


def little_coder_models(tier, *, background: bool) -> dict:
    """`~/.config/little-coder/models.json` for one cell: Pi's entry, in little-coder's dialect.

    little-coder runs Pi underneath but registers providers itself: it hands `apiKey` to Pi
    unread, so it is Pi's `$NAME`, and headers are kept only on a model entry. The provider is
    not named `llamacpp`, so it neither probes the server nor overrides the tier's sampling.
    """
    provider = pi_models(tier, background=background)["providers"]["hai"]
    if headers := provider.pop("headers", None):
        provider["models"][0]["headers"] = headers
    return {"providers": {"hai": provider}, "default": f"hai/{_model_id(tier.model)}"}


def write_home(harness: str, tier, home: Path, *, background: bool, max_time_s: int) -> None:
    """The harness's config, in the throwaway home the sandbox mounts as `SANDBOX_HOME`."""
    if harness == "qwen-code":
        path, data = home / ".qwen" / "settings.json", qwen_settings(tier, background=background, max_time_s=max_time_s)
    elif harness == "pi":
        path, data = home / ".pi" / "agent" / "models.json", pi_models(tier, background=background)
    elif harness == "little-coder":
        path, data = home / ".config" / "little-coder" / "models.json", little_coder_models(tier, background=background)
    elif harness == "villani":
        home.mkdir(parents=True, exist_ok=True)
        return  # configured on its command line and by the relay
    else:
        raise ValueError(f"no outside harness named {harness!r}; there are {sorted(BINARIES)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def inner_argv(harness: str, tier, prompt: str, *, max_time_s: int, background: bool = False) -> list[str]:
    """The harness's own command line inside the sandbox: one headless run, edits approved."""
    binary = f"{SANDBOX_HARNESS}/{BINARIES[harness]}"
    model_id = _model_id(tier.model)
    if harness == "qwen-code":
        return [binary, "--model", model_id, "--approval-mode", "yolo", "--output-format", "text",
                "--max-wall-time", f"{max_time_s}s", "-p", prompt]
    thinking = "high" if tier_settings(tier)["thinking"] else "off"
    if harness == "villani":
        # It takes the key only as an argument, readable in /proc, so the relay adds it instead.
        held = tier_settings(tier)
        extra = {"chat_template_kwargs": {"enable_thinking": held["thinking"]}, **held["sampling"]}
        relay = ["python3", "-I", SANDBOX_RELAY, str(RELAY_PORT), str(CONTEXT_PORT), json.dumps(extra),
                 "1" if background else "0", "--"]
        return [*relay, binary, "run", prompt, "--repo", ".", "--provider", "openai", "--model", model_id,
                "--base-url", f"http://127.0.0.1:{RELAY_PORT}/v1", "--auto-approve",
                "--max-tokens", str(held["max_tokens"])]
    if harness == "little-coder":
        # shortcut: its bundled Pi (0.83) has no `--`, so a prompt starting with `-` or `@` would read as an option; bench prompts never do.
        return [binary, "-p", "--model", f"hai/{model_id}", "--thinking", thinking, prompt]
    return [binary, "--offline", "--print", "--provider", "hai", "--model", model_id, "--thinking", thinking,
            "--", prompt]


#: Telemetry and update checks off; the sandbox has no route out, so this keeps them from waiting on one.
QUIET_ENV = {"QWEN_USAGE_STATISTICS_ENABLED": "false", "QWEN_TELEMETRY_ENABLED": "false",
             "PI_TELEMETRY": "0", "PI_SKIP_VERSION_CHECK": "1", "PI_OFFLINE": "1"}
#: A harness's own switches for an unattended run: little-coder's default gate asks before
#: running pytest, and nobody is there to answer.
HARNESS_ENV = {"little-coder": {"LITTLE_CODER_PERMISSION_MODE": "accept-all", "LITTLE_CODER_NO_UPDATE_CHECK": "1",
                                "LITTLE_CODER_NO_CTX_PROBE": "1"}}


@dataclass
class CliAgentCandidate:
    """One run of an outside harness on one tier of `background/tiers.toml`."""

    harness: str
    tier: str
    label: str = "cli"
    #: The internet through pasta, hai-context still bridged (`coder.WEB_EGRESS`); off, no network at all.
    web: bool = False

    @property
    def name(self) -> str:
        return f"cli/{self.label}:{self.harness}@{self.tier}"

    def run(self, repo_copy: Path, prompt: str) -> CandidateResult:
        coder = _coder()
        tier = coder.load_catalogue().tier(self.tier)
        prefix = HARNESS_DIR / self.harness
        if not (prefix / BINARIES[self.harness]).exists():
            raise FileNotFoundError(f"{self.harness} is not installed under {prefix} (see cli_agent.py)")
        token = pronis_env("PRONIS_TOKEN")
        if not token:
            # Without it every model call is refused and the cell grades an untouched tree.
            raise RuntimeError("PRONIS_TOKEN is not set; launch the plan from a unit that reads it (README)")
        max_time_s = tier.max_time_s or coder.DEFAULT_MAX_TIME_S
        if self.web and (problem := pasta_problem()):
            raise RuntimeError(f"{problem}; without it a web cell would share the host's network")
        coder.prepare_repo(repo_copy)
        home = repo_copy.parent / "harness-home"
        background = bool(pronis_env("PRONIS_RUNNER_JOB", "").strip())
        write_home(self.harness, tier, home, background=background, max_time_s=max_time_s)
        venv = coder._venv_base(repo_copy)
        env = {"PRONIS_TOKEN": token, "HOME": SANDBOX_HOME, **QUIET_ENV, **HARNESS_ENV.get(self.harness, {})}
        with port_bridge((CONTEXT_PORT,)) as sockets:
            argv = bwrap_argv(
                inner_argv(self.harness, tier, prompt, max_time_s=max_time_s, background=background), repo_copy,
                env=env,
                ro_binds=((prefix, SANDBOX_HARNESS), (coder.RUN_TESTS, coder.SANDBOX_TESTS),
                          (Path(__file__).with_name("header_relay.py"), SANDBOX_RELAY),
                          *((base, base) for base in [venv] if base)),
                rw_binds=((home, SANDBOX_HOME),),
                bridge=(sockets, (CONTEXT_PORT,)),
                egress_allowlist=coder.WEB_EGRESS if self.web else (),
            )
            try:
                # The whole group: under pasta, killing the first process leaves bwrap running.
                proc = run_group(argv, max_time_s + 120)
                out = f"exit {proc.returncode}\n{proc.stdout[-1500:]}\n{proc.stderr[-500:]}"
            except subprocess.TimeoutExpired:
                out = f"{self.harness} ran past {max_time_s + 120} s and was stopped"
        return CandidateResult(cost_usd=0.0, turns=1, stdout=out.strip())
