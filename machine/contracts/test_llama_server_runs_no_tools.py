"""Contract: no llama-server this composition launches can run anything on the box.

llama.cpp's server ships built-in agent tools (`exec_shell_command`,
`write_file`, `edit_file`, ...) and MCP plumbing behind `--tools`,
`--mcp-servers-config` and `--ui-mcp-proxy`, or the matching `LLAMA_ARG_*`
environment variables. They run on the host. All are off by default, and the
owner shares this model with other people through the guest door
(`docs/plans/2026-10-30-sharing-inference.md`): one of these in a launcher would
let a guest's prompt execute commands on the owner's machine. So no tracked
launcher may name any of them.

The set is every tracked file under `machine/boot/` that launches llama-server
or writes its drop-ins, so a new launcher is covered the day it lands.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOOT = ROOT / "machine" / "boot"

#: Flags and env names from llama.cpp `common/arg.cpp` (build e4b9af0) that give
#: the server tools or MCP servers.
FORBIDDEN = re.compile(
    r"--tools\b|--tools-runtime|--mcp-servers-config|--mcp-servers-json"
    r"|--(?:web)?ui-mcp-proxy|LLAMA_ARG_TOOLS|LLAMA_ARG_MCP_SERVERS|LLAMA_ARG_UI_MCP_PROXY"
)

LAUNCHER = re.compile(r"llama-server|LLAMA_SLEEP_ARGS|LLAMA_EMBED_BIN")


def _launchers() -> list[Path]:
    out = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z", "machine/boot"],
        capture_output=True, text=True, check=True,
    ).stdout
    files = []
    for name in out.split("\0"):
        path = ROOT / name
        if not name or path.name.startswith("test_") or path.suffix not in {".service", ".sh", ".socket"}:
            continue
        if LAUNCHER.search(path.read_text(encoding="utf-8")):
            files.append(path)
    return files


def test_the_launchers_are_found():
    names = {p.name for p in _launchers()}
    assert {"pronis-llama-server.service", "pronis-llama-embed.service", "llama-embed.sh", "install.sh"} <= names


def test_no_launcher_turns_on_tools_or_mcp():
    hits = [
        f"{p.relative_to(ROOT)}:{n}: {line.strip()}"
        for p in _launchers()
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if FORBIDDEN.search(line)
    ]
    assert not hits, "a llama-server launcher enables host tools or MCP:\n" + "\n".join(hits)


#: What would make llama-server keep a guest's words where the owner can read them: a log
#: level above info (the request body and tokens at trace and debug), a log file, slot files
#: on disk, and `/slots` answering with the prompt and the generated text (it gives counts
#: only unless LLAMA_SERVER_SLOTS_DEBUG is set; llama.cpp e4b9af0 server-context.cpp).
RECORDS_CONTENT = re.compile(
    r"--verbose\b|--log-verbose|\s-lv\s|--(?:log-)?verbosity|LLAMA_ARG_LOG_VERBOSITY"
    r"|--log-file|LLAMA_ARG_LOG_FILE|--slot-save-path|LLAMA_SERVER_SLOTS_DEBUG"
)


def test_no_launcher_makes_the_server_record_what_it_is_asked():
    hits = [
        f"{p.relative_to(ROOT)}:{n}: {line.strip()}"
        for p in _launchers()
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if RECORDS_CONTENT.search(line)
    ]
    assert not hits, "a llama-server launcher records prompts or answers:\n" + "\n".join(hits)
