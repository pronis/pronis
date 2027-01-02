#!/usr/bin/env python3
"""What an existing engine config lacks, and the one way to add it.

`install.sh` writes the engine config whole on a fresh box and never edits one
that exists: a config may carry the owner's own hand edits, and a script that
rewrites it on every run is how a live setting gets reset (the trust dial did,
once). So a box installed before a key was introduced keeps running without
it — the sandboxed bar of 2026-09-27 is the latest, and the coder lane's
confined runs then ask the owner about every call.

This module is the single table of those keys. Three callers read it:

* `setup_state.py` grades the config with `missing()`, so the cockpit's setup
  card names each absent key and what its absence costs;
* `install.sh` prints `notes` for each absent key, and still writes nothing;
* the cockpit's setup card applies the keys the owner ticked, with `apply`.

Ticking a key is the owner's consent to that one key, which is the consent the
installer never had. An apply copies the file aside first, adds only the ticked
keys, re-parses the result and refuses to write a file that no longer parses.
With `--restart` it then restarts `pronis-gateway.service`, because the engine
reads its config once, at start.

    engine_config.py missing              # [{"id": ..., "why": ...}, ...]
    engine_config.py notes                # install.sh's text, one key per block
    engine_config.py apply ID... [--restart]
    engine_config.py plugins | tools      # the fresh-config lists (core, then enabled addons)

Stdlib only, and the dial's bars come from `background/trust.py`, the one place
they may live. `--config` overrides where the config is looked for, and
`PRONIS_DREAM_TOML` which `dream.toml` names the lit dial.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "background"))

from machine.pronis_env import env as pronis_env  # noqa: E402
from trust import Dial, budget_for, load_dream  # noqa: E402

sys.path.insert(0, str(ROOT / "machine/install"))
import rename_runtime  # noqa: E402

#: The core's PROXY, ENABLED_TOOLS and PLUGIN_MODULES. install.sh no longer restates the
#: last two: it asks `engine_config.py tools|plugins`, which add the enabled addons'.
PROXY = "http://127.0.0.1:18701"
#: The SearXNG `install.sh` starts (RULES.md); the engine's `web_search` reads it
#: from `[tools.web_search]`, since the gateway unit sets no tool environment.
SEARXNG_URL = "http://127.0.0.1:18711"
ENABLED_TOOLS = (
    '["think", "calculator", "web_search", "notify", "code", "learn", "remember",'
    ' "knowledge_search", "docs", "system_status", "recent_commits", "git_sync", "tab_messages", "past_talks", "chat_messages", "today", "mail", "imap_draft",'
    ' "document_write", "image_generate", "video_generate", "bluetooth", "myst_status", "myst_restart", "setup_log", "panel_new",'
    ' "browser_navigate", "browser_extract", "browser_axtree", "browser_screenshot", "browser_click", "browser_type",'
    # Google tools are hidden from the model until their account is connected (`BaseTool.available`).
    ' "gmail_search_emails", "gmail_get_thread", "gmail_list_unread", "gmail_draft", "gmail_move",'
    ' "calendar_get_events_today", "calendar_search_events", "calendar_next_meeting", "calendar_add_event",'
    ' "gdrive_search_files", "gdrive_get_document", "gdrive_list_recent", "gdrive_save", "gdrive_bin",'
    ' "gdocs_append", "gdocs_replace", "contacts_find", "contacts_get_info"]'
)
PLUGIN_MODULES = (
    '["senses.plugin", "context.memory.plugin", "background.plugin"]'
)
def _with_addons(core: str, extra: list[str]) -> str:
    """The core JSON list, then the addons' entries not already in it; the core string itself when none."""
    held = json.loads(core)
    added = [e for e in dict.fromkeys(extra) if e not in held]
    return json.dumps(held + added) if added else core


def _addon_engine() -> dict:
    spec = importlib.util.spec_from_file_location("addons", ROOT / "machine/addons/addons.py")
    addons = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(addons)
    return addons.current()["engine"]


def plugin_modules() -> str:
    # An addon pinned before its manifest took the plain name still lists the package under its earlier name; `plain_module` maps it.
    return _with_addons(PLUGIN_MODULES, [rename_runtime.plain_module(m) for m in _addon_engine()["plugins"]])


def enabled_tools() -> str:
    return _with_addons(ENABLED_TOOLS, _addon_engine()["tools"])


def identity_prompt() -> str:
    """`[agent] default_system_prompt`, as a TOML string: upstream's text has the model
    "identify yourself as OpenJarvis", the engine's name, so Talk answered as it (2026-11-28).
    No apostrophe, since install.sh pastes it into a quoted heredoc."""
    name = (ROOT / "NAME").read_text(encoding="utf-8").strip()
    return json.dumps(
        f"You are {name}, a personal AI that runs locally on the hardware of the person it "
        "belongs to. You are not a cloud service, and you are not Claude, ChatGPT, Gemini or any "
        "other branded assistant. OpenJarvis is the open-source engine you run on, not your name: "
        f"asked who or what you are, you are {name}. Respond helpfully, concisely and accurately, "
        "in the language the user writes in, even when a tool result or a document is in another.")


#: `machine/alignment/config.example.toml`'s budgets: the composed owner persona
#: fits whole (`test_alignment.py` builds the prompt at these numbers).
PROMPT_CAPS = {
    "soul_max_chars": "12000",
    "memory_max_chars": "2500",
    "user_max_chars": "3000",
    "truncation_strategy": '"head_tail"',
}


@dataclass(frozen=True)
class Key:
    """One thing a config can lack, and the lines that supply it.

    `check` is the key whose presence answers "is it there"; without one, the
    table itself is the test. `contains` narrows that to a value holding a
    substring — the proxy is present only when the host names its port.
    `includes` makes a list setting count as present only while it holds every
    one of those items; adding it then appends the absent ones and keeps the
    owner's own, so a tool introduced later reaches a box installed earlier.
    A whole table is checked by its `enabled` key rather than by existing: a
    `[channel.identity]` makes `channel` exist, and ticking `sandboxed` alone
    makes `security.approval_policy` exist, with nothing else in either.
    """

    id: str
    table: str
    lines: dict[str, str]
    why: str
    check: str | None = None
    contains: str = ""
    includes: tuple[str, ...] = ()


def gpu_speech() -> bool:
    """Whether install.sh enabled the GPU transcription worker (it does on a box with an NVIDIA card)."""
    return (Path.home() / ".config/systemd/user/pronis.target.wants/pronis-whisper.socket").exists()


def keys(dial: Dial) -> tuple[Key, ...]:
    """Every key, in the order `install.sh` has always checked them."""
    bars = budget_for(dial).approval_bars
    # Only where the door has the GPU worker: elsewhere it may have no transcriber, and the
    # engine's own Whisper on the CPU is the one that works. Any backend already set is kept.
    speech = (Key("speech", "speech", {"backend": '"openai"'},
                  "the engine transcribes with its own copy of Whisper instead of the door's GPU "
                  "worker: slower, on the CPU or held on the card",
                  check="backend"),) if gpu_speech() else ()
    return (
        Key("proxy", "engine.llamacpp", {"host": f'"{PROXY}"'},
            "the engine still talks to its own default, not context",
            check="host", contains="18701"),
        Key("tools", "tools", {"enabled": enabled_tools()},
            "some of notify, code, learn, remember and "
            "knowledge_search are registered but never offered to the agent",
            check="enabled", includes=tuple(json.loads(enabled_tools()))),
        Key("web_search", "tools.web_search",
            {"engine": '"searxng"', "searxng_url": f'"{SEARXNG_URL}"'},
            "web_search goes to a vendor or DuckDuckGo instead of your own SearXNG",
            check="searxng_url"),
        Key("plugins", "plugins", {"modules": plugin_modules()},
            "no sidecar registers with the engine"),
        Key("channel", "channel", {"enabled": "true", "default_channel": '"senses"'},
            "the senses queue never drains", check="enabled"),
        Key("analytics", "analytics", {"enabled": "false"},
            "upstream's usage analytics stay on", check="enabled"),
        Key("approval_policy", "security.approval_policy", {
            "enabled": "true",
            "interactive": f'"{bars.interactive}"',
            "autonomous": f'"{bars.autonomous}"',
            "headless": f'"{bars.headless}"',
            "sandboxed": f'"{bars.sandboxed}"',
        }, "no approval bars: the dial decides nothing", check="enabled"),
        Key("taint_tracking", "security", {"taint_tracking": "true"},
            "external content is not stamped", check="taint_tracking"),
        Key("sink_policy_asks", "security", {"sink_policy_asks": "true"},
            "a sink-policy hit is refused rather than put to you", check="sink_policy_asks"),
        Key("trust_local_mcp", "security", {"trust_local_mcp": "true"},
            "every MCP result counts as external", check="trust_local_mcp"),
        Key("require_auth", "security", {"require_auth": "true"},
            "any local process can answer an approval", check="require_auth"),
        Key("policy_decide_endpoint", "security", {"policy_decide_endpoint": "true"},
            "the omp launcher blocks every tool call", check="policy_decide_endpoint"),
        Key("policy_write_principals", "security", {"policy_write_principals": '["cockpit"]'},
            "the gate panel can read the bar but not change it",
            check="policy_write_principals"),
        Key("memory_wrap_principals", "security", {"memory_wrap_principals": '["scheduler"]'},
            "the dream tick cannot land its anneal wrap", check="memory_wrap_principals"),
        Key("memory_write_principals", "security", {"memory_write_principals": '["surface", "cockpit"]'},
            "every caller's chats write long-term facts, test runs included, or your OpenJarvis page's do not",
            check="memory_write_principals", includes=("surface", "cockpit")),
        Key("mail_read_principals", "security", {"mail_read_principals": '["cockpit"]'},
            "the Morning page cannot show the mail accounts connected to the engine",
            check="mail_read_principals"),
        Key("connectors_write_principals", "security", {"connectors_write_principals": '["cockpit"]'},
            "any agent's token can connect or disconnect your mail and other accounts",
            check="connectors_write_principals"),
        Key("always_ask_approvers", "security", {"always_ask_approvers": '["cockpit"]'},
            "nobody can approve a search of your private notes or a request to send private data to a model",
            check="always_ask_approvers"),
        Key("sandboxed", "security.approval_policy", {"sandboxed": f'"{bars.sandboxed}"'},
            "the coder lane's sandboxed runs ask you about every call",
            check="sandboxed"),
        Key("acp_permissions", "acp.permissions", {"enabled": "true", "context": '"autonomous"'},
            "an ACP agent's permission request is judged as the owner at a terminal",
            check="enabled"),
        Key("identity", "channel.identity",
            {"enabled": "true", "owner": "[]", "trusted": "[]"},
            "a stranger and the owner are the same principal", check="enabled"),
        Key("persona", "memory_files", {"persona_name": '"owner"'},
            "the chat agent reads no composed constitution: a fresh box answers as "
            "plain OpenJarvis, an older one sees the raw drafts' tag headings",
            check="persona_name", contains="owner"),
        Key("prompt_caps", "system_prompt", PROMPT_CAPS,
            "upstream's 4000-character cap cuts the middle out of the constitution",
            check="soul_max_chars"),
        Key("context_in_turn", "memory", {"context_in_turn": "true"},
            "every turn whose retrieved memory differs re-reads the whole system prompt "
            "and tool list, because the local model caches nothing before the first "
            "user message (D.112)", check="context_in_turn"),
        Key("lessons", "memory", {"lessons": "true"},
            "the assistant does not ask whether to remember what you correct or tell it, and the next "
            "talk starts without it (D.225)", check="lessons"),
        Key("max_turns", "agent", {"max_turns": "30"},
            "a chat answer that needs more than upstream's 10 tool calls stops short; past the "
            "cap the engine asks the model once more, with no tools, for its answer",
            check="max_turns"),
        Key("identity_prompt", "agent", {"default_system_prompt": identity_prompt()},
            "asked who it is, the chat answers that it is OpenJarvis, the engine's name",
            check="default_system_prompt"),
        Key("connector_sync", "server", {"connector_sync_minutes": "5"},
            "your connected accounts (Google, mail, files) sync only when you "
            "connect them or press Sync on Data Sources",
            check="connector_sync_minutes"),
        *speech,
    )


class ConfigError(RuntimeError):
    """The config could not be read, parsed or safely rewritten."""


def engine_config_path() -> Path:
    """Where OpenJarvis reads its config — `setup_state`'s own resolution."""
    from setup_state import engine_config_path as resolve

    return resolve()


def lit_dial(dream_toml: Path | None = None) -> Dial:
    """The dial `dream.toml` and its overlay have lit, or Assistant, install.sh's default."""
    path = dream_toml or Path(pronis_env("PRONIS_DREAM_TOML") or ROOT / "background/dream.toml")
    try:
        gates = load_dream(path)["operator"]["gates"]
        return Dial(gates["dial"])
    except (OSError, KeyError, ValueError, tomllib.TOMLDecodeError):
        return Dial.ASSISTANT


def _table(parsed: dict, dotted: str) -> dict | None:
    node: object = parsed
    for part in dotted.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node if isinstance(node, dict) else None


def _parse(text: str) -> dict:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"the engine config is not valid TOML: {exc}") from None


def missing(text: str, dial: Dial) -> list[Key]:
    """The keys `text` lacks, in table order."""
    parsed = _parse(text)
    absent = []
    for key in keys(dial):
        table = _table(parsed, key.table)
        if table is None:
            absent.append(key)
        elif key.check is not None and (
            key.check not in table or key.contains not in str(table[key.check])
        ):
            absent.append(key)
        elif key.includes and not set(key.includes) <= set(_held(table[key.check])):
            absent.append(key)
    return absent


def _held(value: object) -> list:
    return list(value) if isinstance(value, list) else []


def _value_end(lines: list[str], start: int) -> int:
    """The last line of the setting that begins at `start`: a multi-line array
    runs until its brackets close. Strings holding brackets would miscount;
    `apply` re-parses the result and refuses to write one that broke."""
    depth = 0
    for i in range(start, len(lines)):
        code = lines[i].split("#", 1)[0]
        depth += code.count("[") - code.count("]")
        if depth <= 0:
            return i
    return start


def _header(table: str) -> re.Pattern[str]:
    return re.compile(rf"^\[{re.escape(table)}\][ \t]*(#.*)?$", re.MULTILINE)


def add(text: str, key: Key, stamp: str) -> str:
    """`text` with `key`'s lines in its table: a line already there is replaced,
    a table that exists grows them after its last setting, and a table that does
    not is appended whole. Line-level, so every comment the owner wrote stays."""
    lines = text.splitlines()
    head = next((i for i, line in enumerate(lines) if _header(key.table).match(line)), None)
    comment = f"# {stamp}: without this, {key.why}."
    values = dict(key.lines)
    if key.includes:
        held = _held((_table(_parse(text), key.table) or {}).get(key.check))
        values[key.check] = json.dumps(held + [i for i in key.includes if i not in held])
    if head is None:
        block = ["", comment, f"[{key.table}]", *(f"{k} = {v}" for k, v in values.items())]
        return "\n".join(lines + block) + "\n"
    end = next((i for i in range(head + 1, len(lines)) if lines[i].lstrip().startswith("[")),
               len(lines))
    last = head
    for i in range(head + 1, end):
        if lines[i].strip() and not lines[i].lstrip().startswith("#"):
            last = i
    inserted = [comment]
    for name, value in values.items():
        setting = re.compile(rf"^{re.escape(name)}[ \t]*=")
        found = next((i for i in range(head + 1, end) if setting.match(lines[i])), None)
        if found is None:
            inserted.append(f"{name} = {value}")
        else:
            stop = _value_end(lines, found)
            lines[found:stop + 1] = [f"{name} = {value}"]
            end -= stop - found
            last -= stop - found if last >= stop else 0
    if len(inserted) > 1:
        lines[last + 1:last + 1] = inserted
    return "\n".join(lines) + "\n"


def apply(ids: list[str], *, path: Path | None = None, dial: Dial | None = None,
          now: datetime | None = None) -> dict:
    """Add the keys named by `ids` to the config at `path`; what landed and where
    the previous file went. An id that is unknown, or already present, is refused
    rather than skipped: the cockpit sent it because it believed otherwise."""
    path = path or engine_config_path()
    dial = dial or lit_dial()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"cannot read {path}: {exc.strerror}") from None
    by_id = {key.id: key for key in missing(text, dial)}
    known = {key.id for key in keys(dial)}
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise ConfigError(f"unknown key {', '.join(unknown)}")
    present = [i for i in ids if i not in by_id]
    if present:
        raise ConfigError(f"{', '.join(present)} already set in {path} — nothing written")
    if not ids:
        raise ConfigError("no key named — nothing written")
    when = now or datetime.now()
    stamp = f"added {when:%Y-%m-%d} from the cockpit's setup card (trust dial {dial.value})"
    rewritten = text
    for i in ids:
        rewritten = add(rewritten, by_id[i], stamp)
    still = {key.id for key in missing(rewritten, dial)} & set(ids)
    if still:
        raise ConfigError(f"{', '.join(sorted(still))} still missing after the edit — nothing written")
    backup = path.with_name(f"{path.name}.bak-{when:%Y%m%dT%H%M%S}")
    shutil.copy2(path, backup)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(rewritten, encoding="utf-8")
    tmp.replace(path)
    return {"applied": list(ids), "config": str(path), "backup": str(backup), "dial": dial.value}


def notes(text: str, dial: Dial, path: Path) -> list[str]:
    """install.sh's lines for an existing config: one block per absent key."""
    out = [f"{path} exists and is not overwritten; key by key:"]
    absent = {key.id for key in missing(text, dial)}
    for key in keys(dial):
        if key.id not in absent:
            out.append(f"{path} sets {key.id} — unchanged")
            continue
        out.append(f"{path} lacks {key.id} — {key.why}. Under [{key.table}]:")
        out.extend(f"    {k} = {v}" for k, v in key.lines.items())
    if absent:
        out.append("Tick them on the cockpit's setup card to add them, or add them by hand;")
        out.append("either way, restart pronis-gateway afterwards.")
    return out


def restart_gateway() -> str:
    """The engine reads its config once, at start. `try-restart` leaves a
    stopped gateway stopped: starting the composition is the owner's call.
    `--no-block` queues it and returns: the gateway takes longer to come up
    than a caller waiting on this answer should, and the cockpit's strip is
    where its health shows."""
    proc = subprocess.run(
        ["systemctl", "--user", "--no-block", "try-restart", "pronis-gateway.service"],
        capture_output=True, text=True, check=False,
    )
    return "restarting" if proc.returncode == 0 else (proc.stderr.strip() or f"exit {proc.returncode}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("missing", "notes", "apply", "plugins", "tools", "identity"))
    parser.add_argument("ids", nargs="*")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--restart", action="store_true")
    # Intermixed: `apply --restart -- ID...` is how the cockpit calls it, and
    # plain parse_args has already closed `ids` by the time `--` arrives.
    args = parser.parse_intermixed_args(argv)
    try:
        if args.command in ("plugins", "tools", "identity"):  # install.sh's fresh-config values
            print({"plugins": plugin_modules, "tools": enabled_tools,
                   "identity": identity_prompt}[args.command]())
            return 0
    except (ValueError, OSError) as exc:
        print(f"engine_config: {exc}", file=sys.stderr)
        return 1
    path = args.config or engine_config_path()
    dial = lit_dial()
    try:
        if args.command == "apply":
            result = apply(args.ids, path=path, dial=dial)
            if args.restart:
                result["gateway"] = restart_gateway()
            print(json.dumps(result))
            return 0
        text = path.read_text(encoding="utf-8")
        if args.command == "notes":
            print("\n".join(notes(text, dial, path)))
        else:
            print(json.dumps([{"id": k.id, "table": k.table, "why": k.why,
                               "lines": k.lines} for k in missing(text, dial)]))
        return 0
    except (ConfigError, OSError) as exc:
        print(f"engine_config: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
