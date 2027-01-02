"""The setup card's apply: an existing config gains only the keys ticked.

Run against configs in the shapes old boxes actually carry — one written before
the sandboxed bar existed, one whose `[security]` is only implied by a subtable,
one pointed at the engine's own default host — because the apply is what the
installer refused to do for fear of a hand-edited file, and those are the files.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from datetime import datetime
from pathlib import Path

import pytest

from machine.name import NAME

sys.path.insert(0, str(Path(__file__).resolve().parent))

import engine_config  # noqa: E402
from engine_config import ConfigError, Dial  # noqa: E402

INSTALL_SH = Path(__file__).resolve().parent / "install.sh"
NOW = datetime(2026, 9, 27, 20, 0, 0)


@pytest.fixture(autouse=True)
def _no_addons_of_this_box(monkeypatch, tmp_path_factory):
    """The wanted lists include the enabled addons' tools, read from the home folder: a box with
    one of its own switched on would lack a key these configs never had."""
    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)


#: A box installed before 2026-09-27: every key but the sandboxed bar.
BEFORE_SANDBOXED = f"""\
# the owner's own note, which must survive
[engine.llamacpp]
host = "http://127.0.0.1:18701"

[security]
taint_tracking = true
trust_local_mcp = true
sink_policy_asks = true
require_auth = true
policy_decide_endpoint = true
policy_write_principals = ["cockpit"]
memory_wrap_principals = ["scheduler"]
memory_write_principals = ["surface", "cockpit"]
mail_read_principals = ["cockpit"]
connectors_write_principals = ["cockpit"]
always_ask_approvers = ["cockpit"]

[security.approval_policy]
enabled = true
interactive = "write"
autonomous = "network"
headless = "read"
# a trailing comment that belongs to the next table

[acp.permissions]
enabled = true
context = "autonomous"

[tools]
enabled = ["think", "calculator", "web_search", "research", "notify", "code", "learn", "remember",
           "research_private", "vault_find", "vault_read", "knowledge_search", "docs", "system_status", "recent_commits", "git_sync", "tab_messages", "past_talks", "chat_messages", "today", "mail", "imap_draft", "document_write", "image_generate", "video_generate", "bluetooth", "myst_status", "myst_restart", "setup_log", "panel_new",
           "browser_navigate", "browser_extract", "browser_axtree", "browser_screenshot", "browser_click", "browser_type",
           "gmail_search_emails", "gmail_get_thread", "gmail_list_unread", "gmail_draft", "gmail_move",
           "calendar_get_events_today", "calendar_search_events", "calendar_next_meeting", "calendar_add_event",
           "gdrive_search_files", "gdrive_get_document", "gdrive_list_recent", "gdrive_save", "gdrive_bin",
           "gdocs_append", "gdocs_replace", "contacts_find", "contacts_get_info"]
[tools.web_search]
engine = "searxng"
searxng_url = "http://127.0.0.1:18711"
[plugins]
modules = []
[channel]
enabled = true
[analytics]
enabled = false
[channel.identity]
enabled = true
owner = []
trusted = []
[memory_files]
persona_name = "owner"
[system_prompt]
soul_max_chars = 12000
[memory]
context_in_turn = true
lessons = true
[agent]
max_turns = 30
default_system_prompt = "You are {NAME}, a personal AI that runs locally on the hardware of the person it belongs to. You are not a cloud service, and you are not Claude, ChatGPT, Gemini or any other branded assistant. OpenJarvis is the open-source engine you run on, not your name: asked who or what you are, you are {NAME}. Respond helpfully, concisely and accurately, in the language the user writes in, even when a tool result or a document is in another."
[server]
connector_sync_minutes = 5
"""


def test_missing_approver_explains_both_blocks_and_offers_the_owner(tmp_path):
    config = tmp_path / "config.toml"
    old = BEFORE_SANDBOXED.replace('always_ask_approvers = ["cockpit"]\n', '')
    config.write_text(old)
    key = next(k for k in engine_config.missing(old, Dial.PARTNER) if k.id == "always_ask_approvers")
    assert "private notes" in key.why and "model" in key.why
    assert config.read_text() == old
    engine_config.apply([key.id], path=config, dial=Dial.PARTNER, now=NOW)
    assert tomllib.loads(config.read_text())["security"][key.id] == ["cockpit"]


def test_an_old_config_lacks_only_the_sandboxed_bar():
    assert [k.id for k in engine_config.missing(BEFORE_SANDBOXED, Dial.PARTNER)] == ["sandboxed"]


def test_apply_adds_the_bar_inside_its_table_and_keeps_everything_else(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text(BEFORE_SANDBOXED)
    result = engine_config.apply(["sandboxed"], path=config, dial=Dial.PARTNER, now=NOW)

    text = config.read_text()
    parsed = tomllib.loads(text)
    assert parsed["security"]["approval_policy"]["sandboxed"] == "destructive"
    assert engine_config.missing(text, Dial.PARTNER) == []
    # Line-level: the original is a subsequence of the result, comments and all.
    assert [line for line in text.splitlines() if line in BEFORE_SANDBOXED.splitlines()] \
        == BEFORE_SANDBOXED.splitlines()
    # Inserted after the table's last setting, not after the next table's comment.
    lines = text.splitlines()
    assert lines.index('sandboxed = "destructive"') < lines.index(
        "# a trailing comment that belongs to the next table")
    assert Path(result["backup"]).read_text() == BEFORE_SANDBOXED
    assert result["applied"] == ["sandboxed"]


def test_the_observer_dial_adds_its_own_bar(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text(BEFORE_SANDBOXED)
    engine_config.apply(["sandboxed"], path=config, dial=Dial.OBSERVER, now=NOW)
    assert tomllib.loads(config.read_text())["security"]["approval_policy"]["sandboxed"] == "none"


@pytest.mark.parametrize("ids, reason", [
    (["sandboxed", "nonsense"], "unknown key nonsense"),
    (["require_auth"], "already set"),
    ([], "no key named"),
])
def test_a_refused_apply_writes_nothing(tmp_path, ids, reason):
    config = tmp_path / "config.toml"
    config.write_text(BEFORE_SANDBOXED)
    with pytest.raises(ConfigError, match=reason):
        engine_config.apply(ids, path=config, dial=Dial.PARTNER, now=NOW)
    assert config.read_text() == BEFORE_SANDBOXED
    assert sorted(p.name for p in tmp_path.iterdir()) == ["config.toml"]


def test_an_implied_table_gets_its_own_header(tmp_path):
    """`[security.approval_policy]` alone makes `security` exist with no header of
    its own; a key under `[security]` then needs one, appended at the end."""
    config = tmp_path / "config.toml"
    config.write_text('[security.approval_policy]\nenabled = true\nsandboxed = "none"\n')
    engine_config.apply(["taint_tracking", "require_auth"], path=config, dial=Dial.PARTNER, now=NOW)
    text = config.read_text()
    assert text.count("[security]") == 1
    security = tomllib.loads(text)["security"]
    assert security["taint_tracking"] is True and security["require_auth"] is True


def test_the_wrong_host_is_replaced_not_duplicated(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('[engine.llamacpp]\nhost = "http://127.0.0.1:8080"\n')
    engine_config.apply(["proxy"], path=config, dial=Dial.PARTNER, now=NOW)
    assert tomllib.loads(config.read_text())["engine"]["llamacpp"]["host"] == engine_config.PROXY


def test_a_config_that_does_not_parse_is_refused(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text("[security\n")
    with pytest.raises(ConfigError, match="not valid TOML"):
        engine_config.apply(["sandboxed"], path=config, dial=Dial.PARTNER, now=NOW)


def test_the_values_are_install_sh_s_own(tmp_path):
    """PROXY is still restated in the script; the two lists are read from engine_config.py itself."""
    text = INSTALL_SH.read_text()
    found = re.search(r"""^PROXY=(["'])(.+)\1$""", text, re.MULTILINE)
    assert found and found.group(2) == engine_config.PROXY
    for name, command in (("ENABLED_TOOLS", "tools"), ("PLUGIN_MODULES", "plugins")):
        assert f'{name}="$(python3 "$HERE/engine_config.py" {command})"' in text, name
        ran = subprocess.run([sys.executable, str(INSTALL_SH.with_name("engine_config.py")), command],
                             capture_output=True, text=True, env={**os.environ, "HOME": str(tmp_path)})
        # The core list plus the enabled addons' (the catalogue defaults, here): what a fresh config gets.
        want = engine_config.enabled_tools() if name == "ENABLED_TOOLS" else engine_config.plugin_modules()
        assert ran.stdout.strip() == want, (name, ran.stderr)


#: A box installed before `remember` existed, with the owner's own tool added
#: and the list spread over lines the way a hand edit leaves it.
OLD_TOOLS = """\
[tools]
enabled = [
    "think",
    "my_own_tool",  # the owner's
]

[plugins]
modules = []
"""


def test_a_tool_introduced_later_is_missing_and_merged_in(tmp_path):
    assert "tools" in [k.id for k in engine_config.missing(OLD_TOOLS, Dial.PARTNER)]
    config = tmp_path / "config.toml"
    config.write_text(OLD_TOOLS)
    engine_config.apply(["tools"], path=config, dial=Dial.PARTNER, now=NOW)

    parsed = tomllib.loads(config.read_text())
    enabled = parsed["tools"]["enabled"]
    assert enabled[:2] == ["think", "my_own_tool"]
    assert set(enabled) == {"my_own_tool", *engine_config.json.loads(engine_config.enabled_tools())}
    assert parsed["plugins"] == {"modules": []}
    assert "tools" not in [k.id for k in engine_config.missing(config.read_text(), Dial.PARTNER)]


def test_a_box_from_before_the_openjarvis_page_is_offered_its_memory_writes():
    old = BEFORE_SANDBOXED.replace('memory_write_principals = ["surface", "cockpit"]\n',
                                   'memory_write_principals = ["surface"]\n')
    assert "memory_write_principals" in [k.id for k in engine_config.missing(old, Dial.PARTNER)]
    key = next(k for k in engine_config.keys(Dial.PARTNER) if k.id == "memory_write_principals")
    upgraded = engine_config.add(old, key, "test")
    assert tomllib.loads(upgraded)["security"]["memory_write_principals"] == ["surface", "cockpit"]
    assert "memory_write_principals" not in [k.id for k in engine_config.missing(upgraded, Dial.PARTNER)]


def test_memory_writes_are_limited_to_the_cockpit():
    text = BEFORE_SANDBOXED.replace('memory_write_principals = ["surface", "cockpit"]\n', "")
    assert "memory_write_principals" in [k.id for k in engine_config.missing(text, Dial.PARTNER)]


def test_web_search_is_pointed_at_searxng_and_the_engine_reads_it(tmp_path):
    before = BEFORE_SANDBOXED.replace(
        '[tools.web_search]\nengine = "searxng"\nsearxng_url = "http://127.0.0.1:18711"\n', ""
    )
    assert before != BEFORE_SANDBOXED
    assert "web_search" in [k.id for k in engine_config.missing(before, Dial.PARTNER)]
    config = tmp_path / "config.toml"
    config.write_text(before)
    engine_config.apply(["web_search"], path=config, dial=Dial.PARTNER, now=NOW)

    parsed = tomllib.loads(config.read_text())
    assert parsed["tools"]["web_search"] == {
        "engine": "searxng",
        "searxng_url": engine_config.SEARXNG_URL,
    }
    assert parsed["tools"]["enabled"], "the [tools] list the owner had must survive"
    assert "web_search" not in [k.id for k in engine_config.missing(config.read_text(), Dial.PARTNER)]
    # What the engine's own loader makes of it: the seam the setting must cross.
    engine = Path(__file__).resolve().parents[2] / "EvolveJarvis"
    code = (
        "from openjarvis.core.config import load_config;"
        "c=load_config().tools.web_search;print(c.engine, c.searxng_url)"
    )
    out = subprocess.run(
        [str(engine / ".venv/bin/python"), "-c", code],
        env={"OPENJARVIS_CONFIG": str(config), "OPENJARVIS_HOME": str(tmp_path), "PATH": "/usr/bin"},
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert out == ["searxng", engine_config.SEARXNG_URL]


#: This box before 2026-11-03: the raw drafts named by path, budgets already raised.
RAW_DRAFTS = BEFORE_SANDBOXED.replace(
    '[memory_files]\npersona_name = "owner"\n',
    '[memory_files]\nsoul_path = "/repo/machine/alignment/proposals/SOUL.md"\nmemory_path = ""\n',
)


def test_a_box_on_the_raw_drafts_is_offered_the_composed_persona(tmp_path):
    assert RAW_DRAFTS != BEFORE_SANDBOXED
    absent = [k.id for k in engine_config.missing(RAW_DRAFTS, Dial.PARTNER)]
    assert "persona" in absent and "prompt_caps" not in absent
    config = tmp_path / "config.toml"
    config.write_text(RAW_DRAFTS)
    engine_config.apply(["persona"], path=config, dial=Dial.PARTNER, now=NOW)
    assert "persona" not in [k.id for k in engine_config.missing(config.read_text(), Dial.PARTNER)]
    # The engine's own resolution: the name wins over the raw path left beside it.
    engine = Path(__file__).resolve().parents[2] / "EvolveJarvis"
    code = (
        "from openjarvis.core.config import load_config;"
        "from openjarvis.prompt.builder import SystemPromptBuilder as B;"
        "print(B._resolve_persona(load_config().memory_files).soul_path)"
    )
    out = subprocess.run(
        [str(engine / ".venv/bin/python"), "-c", code],
        env={"OPENJARVIS_CONFIG": str(config), "OPENJARVIS_HOME": str(tmp_path), "PATH": "/usr/bin"},
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert out == str(tmp_path / "personas/owner/SOUL.md")


def test_the_prompt_budgets_are_the_alignment_example_s():
    example = Path(__file__).resolve().parents[1] / "alignment/config.example.toml"
    budgets = tomllib.loads(example.read_text())["system_prompt"]
    assert budgets, "config.example.toml has no [system_prompt]"
    assert {k: tomllib.loads(f"v = {v}")["v"] for k, v in engine_config.PROMPT_CAPS.items()} == budgets


def test_memory_in_the_turn_lands_in_the_owner_s_memory_table(tmp_path):
    before = BEFORE_SANDBOXED.replace("[memory]\ncontext_in_turn = true\nlessons = true\n", "[memory]\nenabled = true\n")
    assert before != BEFORE_SANDBOXED
    assert "context_in_turn" in [k.id for k in engine_config.missing(before, Dial.PARTNER)]
    config = tmp_path / "config.toml"
    config.write_text(before)
    engine_config.apply(["context_in_turn"], path=config, dial=Dial.PARTNER, now=NOW)

    assert tomllib.loads(config.read_text())["memory"] == {"enabled": True, "context_in_turn": True}
    # The engine's own loader: [memory] is an alias it maps onto its storage config.
    engine = Path(__file__).resolve().parents[2] / "EvolveJarvis"
    code = "from openjarvis.core.config import load_config;print(load_config().memory.context_in_turn)"
    out = subprocess.run(
        [str(engine / ".venv/bin/python"), "-c", code],
        env={"OPENJARVIS_CONFIG": str(config), "OPENJARVIS_HOME": str(tmp_path), "PATH": "/usr/bin"},
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert out == ["True"]


def test_the_turn_cap_lands_where_the_engine_reads_it(tmp_path):
    # Upstream's 10 ended an @jarvis answer on its tenth tool call with nothing said (2026-11-15).
    before = BEFORE_SANDBOXED.replace("[agent]\nmax_turns = 30\n", "[agent]\ndefault_agent = \"simple\"\n")
    assert before != BEFORE_SANDBOXED
    assert "max_turns" in [k.id for k in engine_config.missing(before, Dial.PARTNER)]
    config = tmp_path / "config.toml"
    config.write_text(before)
    engine_config.apply(["max_turns"], path=config, dial=Dial.PARTNER, now=NOW)
    engine = Path(__file__).resolve().parents[2] / "EvolveJarvis"
    code = "from openjarvis.core.config import load_config;print(load_config().agent.max_turns)"
    out = subprocess.run(
        [str(engine / ".venv/bin/python"), "-c", code],
        env={"OPENJARVIS_CONFIG": str(config), "OPENJARVIS_HOME": str(tmp_path), "PATH": "/usr/bin"},
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert out == ["30"]


def test_the_today_tool_is_offered_to_the_agent_by_both_setup_paths():
    tools = engine_config.json.loads(engine_config.ENABLED_TOOLS)
    assert tools and "today" in tools
    # install.sh's copy is pinned equal by test_the_values_are_install_sh_s_own.
    assert "imap_draft" in tools
    # The owner asked for documents in the chat on every platform (2026-11-12).
    assert "document_write" in tools
    # The browser tools, AgenticSeek's missing part; click and type always ask (owner, 2026-11-18).
    assert {"browser_navigate", "browser_extract", "browser_click", "browser_type"} <= set(tools)
    # His mail, read from Thunderbird's cache (owner, 2026-11-12).
    assert "mail" in tools
    # Pictures from the owner's own engine, drawn by a Tiiny through context (2026-11-14).
    assert "image_generate" in tools
    # Videos from the owner's own engine, made on the Tiiny through context (D.214, 2026-12-26).
    assert "video_generate" in tools
    # His speaker and headset, connected from a chat (owner, 2026-11-15).
    assert "bluetooth" in tools
    # The Mysterium node, managed from chat; the restart always asks (owner, 2026-11-26).
    assert {"myst_status", "myst_restart"} <= set(tools)
    # Setup's own log, read back by the local AI as Claude reads it (owner, 2026-12-07).
    assert "setup_log" in tools


def test_the_chat_names_itself_after_the_system_not_the_engine(tmp_path):
    # Upstream's default_system_prompt says "identify yourself as OpenJarvis"; Talk answered so (2026-11-28).
    before = BEFORE_SANDBOXED.replace(f"default_system_prompt = {engine_config.identity_prompt()}\n", "")
    assert before != BEFORE_SANDBOXED
    assert "identity_prompt" in [k.id for k in engine_config.missing(before, Dial.PARTNER)]
    config = tmp_path / "config.toml"
    config.write_text(before)
    engine_config.apply(["identity_prompt"], path=config, dial=Dial.PARTNER, now=NOW)
    engine = Path(__file__).resolve().parents[2] / "EvolveJarvis"
    code = "from openjarvis.core.config import load_config;print(load_config().agent.default_system_prompt)"
    out = subprocess.run(
        [str(engine / ".venv/bin/python"), "-c", code],
        env={"OPENJARVIS_CONFIG": str(config), "OPENJARVIS_HOME": str(tmp_path), "PATH": "/usr/bin"},
        capture_output=True, text=True, check=True,
    ).stdout
    name = (Path(__file__).resolve().parents[2] / "NAME").read_text().strip()
    assert name and f"you are {name}." in out
    assert "identify yourself as OpenJarvis" not in out


def _whisper_socket(home: Path) -> None:
    link = home / ".config/systemd/user/pronis.target.wants/pronis-whisper.socket"
    link.parent.mkdir(parents=True)
    link.touch()


def test_speech_goes_to_the_door_only_where_the_gpu_worker_runs(tmp_path, monkeypatch):
    """A box with no GPU worker may have no transcriber behind the door: its engine keeps its own."""
    monkeypatch.setenv("HOME", str(tmp_path))
    assert "speech" not in [k.id for k in engine_config.missing("", Dial.PARTNER)]
    _whisper_socket(tmp_path)
    assert "speech" in [k.id for k in engine_config.missing("", Dial.PARTNER)]


def test_speech_apply_lands_where_the_engine_reads_it_and_keeps_a_chosen_backend(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    _whisper_socket(tmp_path)
    config = tmp_path / "config.toml"
    config.write_text(BEFORE_SANDBOXED)
    engine_config.apply(["speech"], path=config, dial=Dial.PARTNER, now=NOW)
    assert tomllib.loads(config.read_text())["speech"] == {"backend": "openai"}
    # An owner who picked a backend keeps it: the key counts as present.
    chosen = '[speech]\nbackend = "faster-whisper"\n'
    assert "speech" not in [k.id for k in engine_config.missing(chosen, Dial.PARTNER)]


def test_a_fresh_gpu_box_gets_the_same_speech_line_as_the_key():
    text = INSTALL_SH.read_text()
    block = text[text.index('if [ "$HAS_GPU" = 1 ]; then\n    run "cat >> $ENGINE_CONFIG'):]
    assert '[speech]\nbackend = \\"openai\\"' in block[:300]
