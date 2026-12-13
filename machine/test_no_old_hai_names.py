"""No tracked file says `hai` (a word, a prefix or a suffix, any case) outside a short allow list.

F7b of the rename (`docs/plans/2026-12-04-pronis-rename.md`): the old name is gone from readers and prose.
What may still say it is listed below with its reason; a new mention anywhere else turns this red. A path
(the file name) counts as a mention as well as the text inside it.
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# `hai` at a word start, followed by anything but the real words haiku, hair, hail, haiti: it catches `haictl` and `haiStore` too.
HAI = re.compile(r"(?<![a-z])hai(?!(?:ku|r|l|ti)[a-z]*\b)", re.I)

# (path glob, a regex a line must match to be allowed or None for the whole file, reason)
ALLOWED: list[tuple[str, str | None, str]] = [
    ("docs/plans/*", None, "dated plans record what was decided under the old name"),
    ("docs/research/*", None, "dated research notes"),
    ("DECISIONS.md", None, "the decision log is history"),
    ("PROGRESS.md", None, "dated progress log"),
    ("REPORT.md", None, "dated report log"),
    ("BATCH.md", None, "dated batch log"),
    (".claude/settings.json", None, "another session's unfinished edits; permission rules name the old MCP key"),
    ("machine/alignment/proposals/USER.template.md", None, "another session's unfinished edits"),
    (".mcp.json", None, "the MCP server key `hai-memory` stays: permission rules name it"),
    ("machine/install/rename_folders.py", None, "moves a box that skipped every release since November"),
    ("machine/install/test_rename_folders.py", None, "its test"),
    ("machine/box_paths.py", None, "names the old folders it falls back to"),
    ("machine/test_box_paths.py", None, "its test"),
    ("machine/install/migrate_pronis.py", None, "moves a box over from the old names"),
    ("machine/install/test_migrate_pronis.py", None, "its test"),
    ("machine/install/rename_runtime.py", None, "moves a box over from the old names"),
    ("machine/install/test_rename_runtime.py", None, "its test"),
    ("machine/install/rename_box.py", None, "moves a box over from the old names"),
    ("machine/install/test_rename_box.py", None, "its test"),
    ("machine/addons/test_unit_alias_carry.py", None, "builds a box whose addon services still run under the old names"),
    ("machine/boot/test_box_arrival.py", None, "builds a box left as the old names would leave it"),
    ("machine/test_no_old_hai_names.py", None, "this check names what it looks for"),
    ("machine/test_pronis_home.py", None, "proves the old folder is no longer read"),
    ("machine/test_pronis_env_readers.py", None, "proves the old variable is no longer read"),
    ("machine/scripts/test_publish_public.py", None, "proves the leak rules written under the old repository names still apply"),
    ("machine/install/test_setup_state.py", None, "builds boxes whose folders and files still carry the old names"),
    ("machine/THREAT_MODEL.md", None, "a dated reading of the composition under the old names"),
    ("machine/SPEC1-OPEN-ITEMS.md", None, "a dated list against the frozen vault spec"),
]
# File names that keep the old spelling: other repositories open them by path.
ALLOWED_NAMES: list[tuple[str, str]] = [
    ("machine/boot/haictl.py", "a tracked link: the old wrapper name and surface's older checkouts open it by path for one release"),
    ("machine/doctor/hai-doctor", "a tracked link: an older surface launches it by path for one release"),
    ("machine/doctor/hai-smoke", "a tracked link: an older surface launches it by path for one release"),
    ("machine/policy/claude_hai_settings.json", "a tracked link: an older surface reads it by path for one release"),
    ("docs/hai-os-blueprint.json", "a tracked link: an older surface reads it by path for one release"),
    ("docs/how-to/run-hai-os-in-a-vm.md", "a tracked link: an older surface's library names it for one release"),
    ("docs/how-to/share-hai-os-over-tailscale.md", "a tracked link: an older surface's library names it for one release"),
    ("docs/how-to/work-on-hai-os-with-a-coding-agent.md", "a tracked link: an older surface's library names it for one release"),
]
# Lines that may name an old thing anywhere, with the reason.
ALLOWED_LINES: list[tuple[str, str]] = [
    (r"haictl|\bhai-doctor|\bhai-smoke", "the old command and script names, kept as wrapper and links for one release"),
    (r"box_paths\.service\(|_under_home\(|\.hai-\" \+", "a reader's fallback to the folder or stamp name from before the rename"),
    (r"\"hais\"|\"haivoice\"", "blueprint ids that surface's tests and library match by name"),
    (r"hai\.push", "a git setting every clone of the owner holds"),
    (r"\.hai-shared", "a live Syncthing folder shared by two boxes"),
    (r"HAI-OS_latest\.apk", "the published app file name"),
    (r"[ \"'`(]hai/[\w{<$*.-]|providers\.hai|LOCAL_PROVIDER|hai-local|LLAMA_ARG_ALIAS", "the omp provider id and the llama alias other repositories read"),
    (r"hai-coder/|hai-drafted|hai-os-docs|system:hai-os", "branches and marks already written, stored source values"),
    (r"hai-memory\b|mcp__hai", "the MCP server key that permission rules name"),
    (r"hai-claude-\d|hai-omp-|hai-<tab>|-L hai\b|socket=.hai.|@hai_|hai_state|hai_held|hai_waiting_for|hai_session|hai_compact", "tmux session names, the socket and pane options of live sessions"),
    (r"hai\.invalid", "the forged loopback guest login"),
    (r"hai-companions:|hai-git-sync\.lock|\.hai-rust-build|\.hai-browser|hai-searxng|hai-ntfy|hai-micromamba", "setup output and stamps shared by installer and sync; containers a box may still hold"),
    (r"ANNEAL_OPERATOR=hai|remotes.*\bhai\b|node `?hai`?", "the anneal project name and the tailnet node name"),
    (r"HAI OS (?:Fabric Specs|Blueprint)|project-name \"HAI OS\"", "vault note names and the anneal project name"),
    (r"HAI_TOKEN|HAI_POLICY_URL|HAI_X=|hai_context\.memory", "deny and mask lists and the proof that the old plugin is not wired"),
    (r"providers.{0,6}\[?.hai.|^\s*hai:\\n|\\n  hai:|PROVIDER = .hai.|provider.{0,40}`hai`|`hai` (?:provider|model)|provider != .hai.|--provider., .hai.|provider\"\] == .hai.|provider: .hai.|provider === .hai.", "the omp provider id"),
    (r"home box, `hai`|now hai|`hai` with its|hai · now|hai in use|node `hai`", "the tailnet node name shown as a model row"),
    (r"skills/hai-|hai-mirror|90-hai-lid|50-hai-panel|hai-os-handbook|/opt/hai-tests|hai-model-backend|omp_hai", "names already written to a person's box or data"),
    (r"SOCKETS = |_SOCKETS|\"-L\", \"hai\"|\{\"hai\":|cockpit\|hai\)|`hai`|socket `hai`|\(\"cockpit\", \"hai\"\)", "the tmux socket an older surface still holds before setup"),
    (r"\$_kind/hai|\$1/hai|loses its `hai-`|90-hai-wakealarm|50-hai-openjarvis|PUBLIC_NAMES|UNPUBLISHED|repo_name\(.hai-|public_name\(.hai-|is_private\(.hai-|\.removeprefix\(.hai-", "migration bridges from the old folders and names"),
    (r"\{\"hai-\" \+ n\.removeprefix|hai-bridge@signal|^\s*\"hai-\*\"\], capture|active,activating hai-\*|\$DEST/hai\$\{name|running as hai-gateway|\{\"hai\" \+ p\.name|hai-<name>|f\"hai-\{name\}\"|\"hai-memoryfield\"|\.local/(?:share|state)/hai[/\"]|\"hai\": \"hai-install\"|still runs `hai` with `hai-`|hai-install|pre = \"hai-\" if old|ids=\[\"cockpit\", \"hai\"\]|== base / \"hai\"", "a box that skipped a release: its running services and its checkout are taken over, not doubled"),
    (r"1\.0\.5-hai\.1|desktop-hai-v", "the published desktop build's version and tag"),
    (r"OLD_PREFIX|\"HAI: ", "zed tasks an earlier run wrote"),
    (r"hai@|\[\"USER\"\] = \"hai\"", "the ssh login of the owner's home box in a test"),
    (r"Hai Hong", "a real cargo ship in a French news fixture"),
    (r"folders hai-os", "the live Syncthing folder id"),
    (r"hai-<x>|\*hai\*|hai\.target|old `hai-\*`|`hai-\*`|GitHub/hai-\*|startswith\(\"hai\"\)", "text that describes the old names to move"),
    (r"^/?hai-\*|hai-\*/|\.hai-memoryfield|^\s*hai-\*", "ignore rules for an unmigrated box's old checkouts and a lock"),
    (r"test_hai_money_gets_npm_ci", "a test id the CI skip list names"),
    (r"[ \"'`(]hai/|shared/hai/|hai:\\n|hai- prefix|pronis/hai-|Work/Plans/HAI OS", "provider ids, the old repository prefix in the tests that prove it is gone, a vault path"),
    (r"\"hai-os\"|/ \"hai\"\)|\.config\" / \"hai\"|\$REPOS/hai-surface|socket hai|NTFY_TOPIC=hai|hai-0123|hai_only_box|\"hai-surface\"|\"hai-texting\"\)\.symlink_to|hai-wake", "old-name fixtures for the boxes that arrive before setup"),
    (r"(?:\.local/(?:state|share)|\.cache|\$XDG_\w+_HOME|\$STATE|\$SHARE)/hai-\w+", "per-service data folders hold live databases"),
]


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def file_allowed(path: str) -> bool:
    return any(fnmatch.fnmatch(path, glob) and rx is None for glob, rx, _ in ALLOWED)


def mentions(path: str, text: str | None = None) -> list[str]:
    """Each place `path` says `hai`: its name, then every line that no allow rule covers."""
    named = HAI.search(path) and not any(g == path for g, _ in ALLOWED_NAMES)
    found = [f"{path} (name)"] if named else []
    if text is None:
        file = ROOT / path
        if file.is_symlink() or not file.is_file():
            return found
        data = file.read_bytes()
        if b"\0" in data:
            return found
        text = data.decode("utf-8", "replace")
    for number, line in enumerate(text.splitlines(), 1):
        if HAI.search(line) and not any(re.search(rx, line) for rx, _ in ALLOWED_LINES):
            found.append(f"{path}:{number}: {line.strip()[:100]}")
    return found


def test_nothing_outside_the_allow_list_says_hai():
    files = tracked()
    assert len(files) > 400 and any(p.startswith("machine/boot/units/") for p in files), "the scan saw no real tree"
    bad = [m for p in files if not file_allowed(p) for m in mentions(p)]
    assert not bad, f"{len(bad)} mentions of the old name:\n" + "\n".join(bad[:60])


def test_the_matcher_sees_each_spelling():
    for spelling in ("HAI_STATE", "hai-surface", "x-hai-foo", "/.config/hai/", "HAI OS", "claude_hai", "the hai", "haiStore", "window.haiPanels"):
        assert mentions("x.txt", spelling), spelling
    for clean in ("chain", "haiku", "Haitians", "hairpin", "hail", "pronis-hai" + "r", "shaikh"):
        assert not mentions("x.txt", clean), clean
    assert mentions("machine/boot/units/hai-x.service", "")
    assert HAI.search("haictl") and HAI.search("haictl.py")  # glued names are caught; the allow rows decide what stays


def test_the_allow_list_names_real_files():
    files = set(tracked())
    for glob, _, reason in ALLOWED:
        assert reason
        assert any(fnmatch.fnmatch(p, glob) for p in files) or glob.startswith((".mcp", "machine/test_no_old")), f"{glob} matches no tracked file"


def test_the_name_allow_list_names_real_files():
    files = set(tracked())
    for name, reason in ALLOWED_NAMES:
        assert reason and name in files, name
