#!/usr/bin/env python3
"""The companion apps (setup card), their pinned releases and the owner's ticks.

HAI OS works with a few side apps. The setup card offers each one; the ticked ids
live in `~/.config/hai/companions` (space separated) and `companions.sh` installs
what is ticked and missing. Unticking never uninstalls anything.

    machine/install/companions.py                 # {"companions": [...]}, each with its card image URL or null,
                                                  # and `outdated` (installed, older than its pin)
    machine/install/companions.py choose a,b      # stores the ids ("" for none), prints the same
    machine/install/companions.py add a           # adds the ids to those stored, prints the same
    machine/install/companions.py plan            # tab lines for companions.sh, ticked apps only
    machine/install/companions.py plan --update   # the same, plus every installed app older than its pin
    machine/install/companions.py outdated        # the installed apps older than their pin

The table below is the only place a pin or a sudo command is written; `companions.sh`
reads it back through `plan`. Each row carries a `release` (what to download
and where it unpacks under $HOME, no sudo), OR a `command` (printed for the owner to
run, never executed; the app's sudo-free `post_<id>` step in companions.sh still runs),
OR neither, when its `post_<id>` step is the whole install (voice syncs a uv environment).
A release url may start with `{git_base}`, the box's git organisation (HAI_GIT_BASE as install.sh reads it, else the
hai-os checkout's `forgejo` or `origin` remote's organisation); a box with neither gets an "install by hand" line instead. companions.sh
sends the box's stored git login for that server with the download, since the repo is private.
A row with `"offer": False` is left out of the setup card's list but installs through `add`. Rows sharing a `group`
are alternatives, so naming one in `choose` or `add` unticks the others of its group (the last named wins); each
installs to its own file, and unticking never uninstalls.
A row with `"section": "ai"` is an AI app: the Companions tab lists those apart from the others. A row with
`"addon": "<id>"` belongs to that addon (voice, actual): the addon's switch installs it, and the addons rows list it as `brings`
(addons.py). The Companions tab lists it too, tagged "Comes with <addon name>", since the app is useful alone; it stays in `read`
because git_sync heals a ticked row from there.
A `command` may be a {package manager: command} map; the first manager on the PATH wins.
`HAI_COMPANIONS_CATALOGUE` points at a JSON file with the same shape and replaces the
table, so a test can serve a fake release from a local server; `HAI_COMPANIONS_MIRROR` replaces the `https://github.com` prefix of every release URL.

Stdlib only; one JSON object on stdout, exit 2 on an id it does not know.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from machine.name import NAME  # noqa: E402

GITHUB = "https://github.com"

# Asset fields: arch (optional: the `uname -m` it was built for; `plan` skips it on any other),
# url, sha256, dest (relative to $HOME; a directory for zip/tar, the
# file for "file"), unpack ("zip" | "tar" | "file"), members (tar paths to keep,
# with `strip` leading components dropped).
# offer (optional, default true), group (optional), section (optional), addon (optional): see the docstring.
# image (optional): a file in companion-images/ shown on the Marketplace card (served at /companion-images/<file>);
# a row without one gets the card's initial-letter placeholder, or with `icon` the installed copy's own icon (app_icon()). A logo is used only with its source and license named in companion-images/SOURCES.md.
# docs: the project's official documentation, an https URL, shown on the card and carried through `read`.
# detect: "/abs/path", "which:cmd" or a path relative to $HOME; any hit = installed.
# current (optional): {"run": [program relative to $HOME, *args], "has": text}; an installed
# copy whose output lacks `has` is older than the pin, and `install.sh` offers the update.
TABLE: list[dict] = [
    {
        "id": "activitywatch",
        "label": "ActivityWatch",
        "docs": "https://docs.activitywatch.net/",
        "image": "activitywatch.png",
        "why": "Window and away-from-keyboard history the engine reads; its aw-sync shares it between boxes (D.93).",
        "version": "0.14.1",
        # aw-sync is what hai-aw-sync.service runs; a box serving :5600 from a bundled awatcher has it without aw-qt.
        "detect": ["activitywatch/aw-qt", "activitywatch/aw-server-rust/aw-sync"],
        # 0.13's aw-sync lacks --mode and writes the old folder layout the others never read (D.93).
        "current": {"run": ["activitywatch/aw-server-rust/aw-sync", "daemon", "--help"], "has": "--mode"},
        # One pin on every box, so aw-sync writes the same folder layout everywhere.
        "release": [
            {
                "url": f"{GITHUB}/ActivityWatch/activitywatch/releases/download/v0.14.1/activitywatch-v0.14.1-linux-x86_64.zip",
                "arch": "x86_64",
                "sha256": "211514a8912c0a399a8c7048101b699e0a2fedb5e81b5ed224304d5c8e091f2a",
                "dest": ".",
                "unpack": "zip",
            },
            {
                # The stock watchers only see X11 windows; awatcher also sees Wayland.
                "url": f"{GITHUB}/2e3s/awatcher/releases/download/v0.4.0/aw-awatcher.zip",
                "arch": "x86_64",
                "sha256": "8cdbb99916800bc509afc28785d85d5a1f74fdcea0d378d8019e2244df507eca",
                "dest": "activitywatch/aw-awatcher",
                "unpack": "zip",
            },
        ],
    },
    {
        "id": "syncthing",
        "label": "Syncthing",
        "docs": "https://docs.syncthing.net/",
        "image": "syncthing.png",
        "why": "Carries .hai-shared and ~/.claude between boxes.",
        "version": "2.1.7",
        "detect": ["which:syncthing", ".local/bin/syncthing"],
        "release": [
            {
                "url": f"{GITHUB}/syncthing/syncthing/releases/download/v2.1.7/syncthing-linux-amd64-v2.1.7.tar.gz",
                "arch": "x86_64",
                "sha256": "2edc416e7ed136b7c858ed5f3f02a3b8316589605e54c380228ceea7acbf0142",
                "dest": ".local/bin",
                "unpack": "tar",
                "members": ["syncthing"],
                "strip": 1,
            },
        ],
    },
    {
        "id": "obsidian",
        "label": "Obsidian",
        "docs": "https://help.obsidian.md/",
        "why": "Opens the vault notes the engine writes.",
        "version": "1.14.4",
        "detect": ["which:obsidian", "/opt/obsidian/obsidian", ".local/bin/Obsidian.AppImage"],
        "release": [
            {
                "url": f"{GITHUB}/obsidianmd/obsidian-releases/releases/download/v1.14.4/Obsidian-1.14.4.AppImage",
                "arch": "x86_64",
                "sha256": "6362ddbeeeebb7bbccb48fae009572cf2284ef92f5c919c1332aba48de6ffeaa",
                "dest": ".local/bin/Obsidian.AppImage",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "zed",
        "label": "Zed",
        "docs": "https://zed.dev/docs/",
        "why": "The code editor the cockpit opens a Ctrl+clicked file in, with tasks that start or join a cockpit tab from the open project.",
        "version": "1.29.3",
        # Zed's own installer's layout (~/.local/zed.app, linked from ~/.local/bin/zed); zeditor is Arch's package.
        "detect": ["which:zed", "which:zeditor", ".local/zed.app/bin/zed"],
        # No `current`: Zed updates itself, so a copy past this pin is not older than it.
        "release": [
            {
                "url": f"{GITHUB}/zed-industries/zed/releases/download/v1.29.3/zed-linux-x86_64.tar.gz",
                "arch": "x86_64",
                "sha256": "44b0f350aa7bf4551d1b0aaa2d3b673a6de2c03bc5e979b3592fd2180b4f77c1",
                "dest": ".local",
                "unpack": "tar",
            },
            {
                # Digest from the GitHub release's asset metadata, not downloaded here.
                "url": f"{GITHUB}/zed-industries/zed/releases/download/v1.29.3/zed-linux-aarch64.tar.gz",
                "arch": "aarch64",
                "sha256": "5f1de233ac02d8c9eff68e9ab4207274df3ddbd2cf9fa6f8a80ef5487f03e8ee",
                "dest": ".local",
                "unpack": "tar",
            },
        ],
    },
    {
        "id": "actual",
        "addon": "money",
        "label": "Actual Budget",
        "docs": "https://actualbudget.org/docs/",
        "image": "actual.png",
        "why": "The app to browse the budget the Bank statements addon fills: its accounts, categories and transactions. The addon's bin/open opens it.",
        "version": "26.11.0",
        "detect": ["which:actual", ".local/bin/Actual.AppImage"],
        "release": [
            {
                "url": f"{GITHUB}/actualbudget/actual/releases/download/v26.11.0/Actual-linux-x86_64.AppImage",
                "arch": "x86_64",
                "sha256": "cc4d555a8bde6f74a3dd0eb4c0dda9c13d44d69806874861d595b51e1e4b2080",
                "dest": ".local/bin/Actual.AppImage",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "thunderbird",
        "label": "Thunderbird",
        "docs": "https://support.mozilla.org/products/thunderbird",
        "why": f"{NAME} reads your mail and calendars from Thunderbird's offline copy (docs/mail.md).",
        "version": "161.0",
        "detect": ["which:thunderbird", "/usr/bin/thunderbird", "/snap/bin/thunderbird",
                   "/var/lib/flatpak/exports/bin/org.mozilla.Thunderbird",
                   ".local/share/flatpak/exports/bin/org.mozilla.Thunderbird", ".local/thunderbird/thunderbird"],
        # No `current`: Thunderbird updates itself, so a copy past this pin is not older than it.
        # No image: Mozilla's trademark policy gives no licence for the logo beyond naming its products. The card shows
        # the icon of the copy installed on the box instead (snap, flatpak, distro package, then Mozilla's tarball).
        "icon": ["desktop:thunderbird_thunderbird", "desktop:org.mozilla.Thunderbird", "desktop:thunderbird",
                 ".local/thunderbird/chrome/icons/default/default128.png"],
        "release": [
            {
                # sha256 from the release's SHA256SUMS and confirmed by download (2026-11-28).
                "url": "https://download-installer.cdn.mozilla.net/pub/thunderbird/releases/161.0/linux-x86_64/en-US/thunderbird-161.0.tar.xz",
                "arch": "x86_64",
                "sha256": "dabba4ad768d14d3d840947ed966377a0978e3c16546fe429ac371ca2ae5c055",
                "dest": ".local",
                "unpack": "tar",
            },
        ],
    },
    {
        "id": "omp",
        "section": "ai",
        "label": "oh-my-pi (omp)",
        "docs": "https://omp.sh/docs",
        "image": "omp.png",
        "why": "The coding agent behind the cockpit's omp, omp-hai and omp-cloud tabs, and the Coder panel's runs.",
        "version": "18.18.1",
        # Where omp lands when installed by hand (bun, mise, npm), and where the cockpit's tabs look.
        "detect": ["which:omp", ".bun/bin/omp", ".local/bin/omp", ".local/share/mise/shims/omp",
                   ".npm-global/bin/omp"],
        "release": [
            {
                # A single static binary with bun inside; no runtime to install.
                "url": f"{GITHUB}/can1357/oh-my-pi/releases/download/v18.18.1/omp-linux-x64",
                "arch": "x86_64",
                "sha256": "2a75e16550676783b3bc8be0e06513478dd5881efc647954642ab30db8f9be06",
                "dest": ".local/bin/omp",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "claude",
        "section": "ai",
        "label": "Claude Code",
        "docs": "https://code.claude.com/docs/en/overview",
        "image": "claude-code.png",
        "why": "The coding agent behind the cockpit's claude and claude-hai tabs; signs in with your own Claude account.",
        "version": "2.1.311",
        # The native installer's symlink, mise's shim (both ~/.local/bin) and the old npm-local install.
        "detect": ["which:claude", ".local/bin/claude", ".claude/local/claude"],
        "release": [
            {
                # The native build the official installer fetches; `claude install` afterwards
                # moves it under its own updater. Checksum from that version's manifest.json.
                "url": "https://storage.googleapis.com/claude-code-dist-86c565f3-f756-42ad-8dfa-d59b1c096819"
                "/claude-code-releases/2.1.311/linux-x64/claude",
                "arch": "x86_64",
                "sha256": "86dc1fcc69498159eaf15f446613e847010f9036bfbbdffd4c49350be8489ada",
                "dest": ".local/bin/claude",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "openjarvis",
        "section": "ai",
        "label": "OpenJarvis desktop",
        "docs": "https://open-jarvis.github.io/OpenJarvis/",
        "image": "openjarvis.png",
        "why": f"The chat app for this box's engine, with {NAME}'s additions; it attaches to the gateway already serving on this box.",
        "version": "1.0.5-hai.1",
        "group": "openjarvis",
        "detect": [".local/bin/OpenJarvis.AppImage"],
        "release": [
            {
                # The fork's plain build (no guest door, updater off), a release of hai/EvolveJarvis on the box's git server.
                "url": "{git_base}/EvolveJarvis/releases/download/desktop-hai-v1.0.5-hai.1/OpenJarvis_1.0.5-hai.1_amd64.AppImage",
                "arch": "x86_64",
                "sha256": "4b90d068e10cb4db8b78bf2d2e3296e53db3b2370451a658faf0aa04521bc93b",
                "dest": ".local/bin/OpenJarvis.AppImage",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "openjarvis-upstream",
        "section": "ai",
        "label": "OpenJarvis desktop (upstream)",
        "docs": "https://open-jarvis.github.io/OpenJarvis/",
        "image": "openjarvis.png",
        "why": f"The upstream OpenJarvis release instead of the {NAME} build; ticking it unticks that one.",
        "version": "1.0.5",
        "offer": False,
        "group": "openjarvis",
        "detect": [".local/bin/OpenJarvis-upstream.AppImage"],
        "release": [
            {
                "url": f"{GITHUB}/open-jarvis/OpenJarvis/releases/download/desktop-v1.0.5/OpenJarvis_1.0.5_amd64.AppImage",
                "arch": "x86_64",
                "sha256": "636b924664a6972648c2dd02e0eff04884dcf0cec472b475418200e2a9fa2a1a",
                "dest": ".local/bin/OpenJarvis-upstream.AppImage",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "sunshine",
        "label": "Sunshine",
        "docs": "https://docs.lizardbyte.dev/projects/sunshine/",
        "why": "Streams this desktop to another device.",
        "version": "2026.516.143833",
        "detect": ["which:sunshine"],
        # Needs the uinput udev rule its package installs, so it stays a printed command.
        "command": {
            "apt": "# download the .deb for your distro from https://github.com/LizardByte/Sunshine/releases\n"
            "sudo apt install ./sunshine-*.deb",
            "pacman": "yay -S sunshine",
        },
    },
    {
        "id": "tailscale",
        "label": "Tailscale",
        "docs": "https://tailscale.com/kb",
        "image": "tailscale.png",
        "why": "Reaches this box from outside the LAN.",
        "version": "1.104.2",
        "detect": ["which:tailscale"],
        "command": "curl -fsSL https://tailscale.com/install.sh | sh\nsudo tailscale up",
    },
    {
        "id": "anneal",
        "section": "ai",
        "label": "anneal-memory",
        "docs": "https://github.com/phillipclapham/anneal-memory#readme",
        "image": "anneal-memory.png",
        "why": "The episodic memory the engine files episodes and dream wraps in (hai-gateway.service), and Claude Code's MCP memory.",
        "version": "1.0.1",
        # The path hai-gateway.service runs; any copy already there (e.g. levain's) is left alone.
        "detect": [".local/bin/anneal-memory"],
        "release": [
            {
                # No dependencies, so the one pinned wheel is the whole install; `uv tool install` puts it on the PATH.
                "url": "https://files.pythonhosted.org/packages/b2/59/12eba074ed20194e28f591c72e33b2fe4651f7c858f2c17bef36949cff51/anneal_memory-1.0.1-py3-none-any.whl",
                "sha256": "a744265a4b1076b032e5beebb3270cf68475d086538436f0d6f31a978f73303b",
                "dest": ".local/share/hai/wheels/anneal_memory-1.0.1-py3-none-any.whl",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "polybar",
        "label": "Polybar",
        "docs": "https://github.com/polybar/polybar/wiki",
        "image": "polybar.png",
        "why": "The owner's status bar: CPU, memory, temperature, NVIDIA card, power draw (X11 and XWayland).",
        "version": "3.7.2",
        # Installed = the bar's config is in place; companions.sh links the tracked one from polybar/.
        "detect": [".config/polybar/config.ini"],
        "command": "sudo apt install polybar dbus-bin qdbus-qt6\n"
        "# dbus-bin and qdbus-qt6 give the Plasma activity module dbus-monitor and qdbus6; without them it hides itself\n"
        "# the power-draw module on mains reads Intel's platform energy counter, root-only by default:\n"
        "echo 'ACTION==\"add\", SUBSYSTEM==\"powercap\", KERNEL==\"intel-rapl:1\", RUN+=\"/bin/chmod 0444 /sys%p/energy_uj\"'"
        " | sudo tee /etc/udev/rules.d/70-rapl-psys-readable.rules\n"
        "sudo udevadm trigger --action=add --subsystem-match=powercap",
    },
    {
        "id": "cinny",
        "addon": "messages",
        "label": "Cinny",
        "docs": "https://github.com/cinnyapp/cinny",
        # No image: see companion-images/SOURCES.md.
        "why": "The Matrix chat client the Messages panel shows, served on this box for its own Matrix server and for your own account.",
        # hai-texting's CINNY_VERSION (test_companions reads it back): that addon's install-cinny is the only
        # installer, with its sha256 and its patch to the bundle, so this row has no release of its own.
        "version": "4.12.7",
        "detect": [".local/share/hai-texting/cinny/index.html"],
        # No release and no command: companions.sh's post_cinny runs the Messages addon's install-cinny.
    },
    {
        "id": "voice",
        "addon": "voice",
        "label": "Voice",
        "docs": "https://huggingface.co/hexgrad/Kokoro-82M",
        "why": "Speech in and out: the \"hey jarvis\" wake word, Talk's microphone and its spoken replies. hai-voice's engines (Kokoro, Whisper, Silero), CPU builds.",
        # The size, not a release: the pins are hai-voice's uv.lock (live + stt groups), measured 2026-11-20.
        "version": "1.7 GB",
        # The interpreter hai-wake.service's condition and hai-surface's voice commands run.
        "detect": [".local/share/hai/root/hai-voice/.venv-live/bin/python"],
        # No release and no command: companions.sh's post_voice syncs the environment.
    },
    {
        "id": "gliner-pii-large",
        "section": "ai",
        "label": "GLiNER PII large (texting, recommended)",
        "docs": "https://huggingface.co/knowledgator/gliner-pii-large-v1.0",
        "image": "gliner.png",
        "why": "The personal-data model masking will use by default: finds names, phones, addresses, IBANs and more in chat text; best of three on a French and English test (docs/PII.md in hai-texting). Weights and tokenizer, 1.77 GB; nothing calls it yet.",
        # Hugging Face revision of knowledgator/gliner-pii-large-v1.0 (Apache-2.0); sha256 is the LFS oid, or the file's own for small git files.
        "version": "f847f54",
        "detect": [".local/share/hai/models/gliner-pii-large-v1.0/pytorch_model.bin"],
        "release": [
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-large-v1.0/resolve/f847f54fbc97ad6e78bfa20ed9c5e5d5c43327b9/gliner_config.json",
                "sha256": "0f85c68effd06bad4c3bd532d2094c1b83d3a765bfbaf1e702d8ee6c44083a97",
                "dest": ".local/share/hai/models/gliner-pii-large-v1.0/gliner_config.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-large-v1.0/resolve/f847f54fbc97ad6e78bfa20ed9c5e5d5c43327b9/pytorch_model.bin",
                "sha256": "5fa17d94fe963bb09de7cd747a7a02bc2f74898a9b72ecba001f0d884ab01ab2",
                "dest": ".local/share/hai/models/gliner-pii-large-v1.0/pytorch_model.bin",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-large-v1.0/resolve/f847f54fbc97ad6e78bfa20ed9c5e5d5c43327b9/special_tokens_map.json",
                "sha256": "b2f1b2f15f29a6b6d9d6ea4eca1675d2c231a71477f151d48f79cc83a625ba21",
                "dest": ".local/share/hai/models/gliner-pii-large-v1.0/special_tokens_map.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-large-v1.0/resolve/f847f54fbc97ad6e78bfa20ed9c5e5d5c43327b9/tokenizer.json",
                "sha256": "8ab96e6f4643bf269d56818f7f507c8ac1173adb28402704dfe7b7c1e6124ccf",
                "dest": ".local/share/hai/models/gliner-pii-large-v1.0/tokenizer.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-large-v1.0/resolve/f847f54fbc97ad6e78bfa20ed9c5e5d5c43327b9/tokenizer_config.json",
                "sha256": "884542579ae0063aaf25a0a19f66838428f3070b1740dc30c8dea20d79b51365",
                "dest": ".local/share/hai/models/gliner-pii-large-v1.0/tokenizer_config.json",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "gliner-pii-base",
        "section": "ai",
        "label": "GLiNER PII base (texting)",
        "docs": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0",
        "image": "gliner.png",
        "why": "A smaller, faster personal-data model for a box short on memory: more false alarms than the large one. Weights and tokenizer, 0.68 GB; nothing calls it yet.",
        # Hugging Face revision of knowledgator/gliner-pii-base-v1.0 (Apache-2.0); sha256 is the LFS oid, or the file's own for small git files.
        "version": "61726e0",
        "detect": [".local/share/hai/models/gliner-pii-base-v1.0/pytorch_model.bin"],
        "release": [
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0ad791dcab3e29339bbec3ad42ded65641/added_tokens.json",
                "sha256": "c358eb74586ab438484d8acf4534f67283b33041bc5ffee6b20a4a075cdc3cd6",
                "dest": ".local/share/hai/models/gliner-pii-base-v1.0/added_tokens.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0ad791dcab3e29339bbec3ad42ded65641/gliner_config.json",
                "sha256": "e33d3da38e0d369fa7574668d3798ca6c7d2b23cba7d628507112eeb426aaccb",
                "dest": ".local/share/hai/models/gliner-pii-base-v1.0/gliner_config.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0ad791dcab3e29339bbec3ad42ded65641/pytorch_model.bin",
                "sha256": "da21d12e61e3da22cb93d2663b8593e752c440479a68a647b061447bcd8f9e42",
                "dest": ".local/share/hai/models/gliner-pii-base-v1.0/pytorch_model.bin",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0ad791dcab3e29339bbec3ad42ded65641/special_tokens_map.json",
                "sha256": "b2f1b2f15f29a6b6d9d6ea4eca1675d2c231a71477f151d48f79cc83a625ba21",
                "dest": ".local/share/hai/models/gliner-pii-base-v1.0/special_tokens_map.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0ad791dcab3e29339bbec3ad42ded65641/spm.model",
                "sha256": "c679fbf93643d19aab7ee10c0b99e460bdbc02fedf34b92b05af343b4af586fd",
                "dest": ".local/share/hai/models/gliner-pii-base-v1.0/spm.model",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0ad791dcab3e29339bbec3ad42ded65641/tokenizer.json",
                "sha256": "ee028763434d18611c1c36356ea1d050e90a9fa94ede57fac48b39f85f818ad1",
                "dest": ".local/share/hai/models/gliner-pii-base-v1.0/tokenizer.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/knowledgator/gliner-pii-base-v1.0/resolve/61726e0ad791dcab3e29339bbec3ad42ded65641/tokenizer_config.json",
                "sha256": "3ec8a90d8758fbc56d50831990c3a3a65660f020c5b06534adf43b04091ffa9e",
                "dest": ".local/share/hai/models/gliner-pii-base-v1.0/tokenizer_config.json",
                "unpack": "file",
            },
        ],
    },
    {
        "id": "gliner-pii",
        "section": "ai",
        "label": "GLiNER PII urchade (texting)",
        "docs": "https://huggingface.co/urchade/gliner_multi_pii-v1",
        "image": "gliner.png",
        "why": "The first personal-data model offered, kept for boxes that ticked it: as many finds as the large one with more false alarms; fetches its tokenizer on first use. Weights only, 1.16 GB; nothing calls it yet.",
        # Hugging Face revision of urchade/gliner_multi_pii-v1 (Apache-2.0); the sha256 is the file's LFS oid.
        "version": "1fcf13e",
        "detect": [".local/share/hai/models/gliner_multi_pii-v1/pytorch_model.bin"],
        "release": [
            {
                "url": "https://huggingface.co/urchade/gliner_multi_pii-v1/resolve/1fcf13e85f4eef5394e1fcd406cf2ca9ea82351d/gliner_config.json",
                "sha256": "2088bee85f50849dea2ab4cf411ab5cf3aaaf7c8a45c23412035978b2bc02801",
                "dest": ".local/share/hai/models/gliner_multi_pii-v1/gliner_config.json",
                "unpack": "file",
            },
            {
                "url": "https://huggingface.co/urchade/gliner_multi_pii-v1/resolve/1fcf13e85f4eef5394e1fcd406cf2ca9ea82351d/pytorch_model.bin",
                "sha256": "3003753fba99e40645cf088c7367a2c6211fc174897dc64f1f9c147c29d18d2d",
                "dest": ".local/share/hai/models/gliner_multi_pii-v1/pytorch_model.bin",
                "unpack": "file",
            },
        ],
    },
]


def table() -> list[dict]:
    """The catalogue, or the test one `HAI_COMPANIONS_CATALOGUE` names; read when called."""
    override = os.environ.get("HAI_COMPANIONS_CATALOGUE")
    return json.loads(Path(override).read_text(encoding="utf-8")) if override else TABLE


def path() -> Path:
    return Path.home() / ".config/hai/companions"


def chosen() -> list[str]:
    try:
        return path().read_text(encoding="utf-8").split()
    except OSError:
        return []


def installed(row: dict) -> bool:
    for probe in row["detect"]:
        if probe.startswith("which:"):
            if shutil.which(probe[6:]):
                return True
        else:
            p = Path(probe) if probe.startswith("/") else Path.home() / probe
            if p.exists():
                return True
    return False


def outdated(row: dict) -> bool:
    """Installed, and its `current` probe says the copy is older than the pin. A probe
    that cannot run (program absent, error) proves nothing, so it never counts."""
    probe = row.get("current")
    if not probe or not installed(row):
        return False
    program, *args = probe["run"]
    try:
        out = subprocess.run([str(Path.home() / program), *args], capture_output=True, text=True,
                             timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return False
    return probe["has"] not in out.stdout + out.stderr


def command(row: dict) -> str:
    """The row's printed command; a {manager: command} row picks the first manager on the PATH."""
    cmd = row.get("command", "")
    if isinstance(cmd, str):
        return cmd
    return next((c for m, c in cmd.items() if shutil.which(m)), next(iter(cmd.values())))


def image_url(r: dict) -> str | None:
    """Where the Marketplace loads a row's card image from; None means the initial-letter placeholder."""
    if r.get("image"):
        return f"/companion-images/{r['image']}"
    return f"/app-icons/{r['id']}" if app_icon(r) else None


ICON_TYPES = {".png": "image/png", ".svg": "image/svg+xml"}
#: Flatpak's and snap's system exports: a systemd user unit's XDG_DATA_DIRS often lacks them.
SYSTEM_EXPORTS = [Path("/var/lib/flatpak/exports/share"), Path("/var/lib/snapd/desktop")]


def _data_dirs() -> list[Path]:
    """Where desktop entries and icon themes live (XDG), plus flatpak's and snap's exports."""
    home = Path.home()
    dirs = [Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")]
    dirs += [Path(d) for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if d]
    return dirs + [home / ".local/share/flatpak/exports/share", *SYSTEM_EXPORTS]


def _themed(name: str) -> Path | None:
    """The icon an app installed under `name`: from the hicolor theme (where apps put their own; any other theme is
    a redraw), its scalable copy else its largest, then pixmaps."""
    found = []
    for d in _data_dirs():
        for f in (d / "icons/hicolor").glob(f"*/apps/{name}.*"):
            size = re.match(r"(\d+)x", f.parts[-3])
            if f.suffix in ICON_TYPES:
                found.append((10_000 if f.parts[-3] == "scalable" else int(size[1]) if size else 0, str(f)))
    if found:
        return Path(max(found)[1])
    return next((p for d in _data_dirs() for ext in ICON_TYPES if (p := d / "pixmaps" / f"{name}{ext}").is_file()), None)


def _entry_icon(entry: str) -> Path | None:
    """The icon a desktop entry names: a file, or a name looked up as `_themed` does."""
    for d in _data_dirs():
        f = d / "applications" / f"{entry}.desktop"
        if not f.is_file():
            continue
        icon = next((line[5:].strip() for line in f.read_text(errors="replace").splitlines() if line.startswith("Icon=")), "")
        p = Path(icon)
        if p.is_absolute() and p.suffix in ICON_TYPES and p.is_file():
            return p
        if icon and not p.is_absolute() and (themed := _themed(icon)):
            return themed
    return None


def app_icon(row: dict) -> Path | None:
    """The installed copy's own icon, for a row whose logo cannot ship (`icon`): read from the box, never copied
    into the repo; None when no copy is installed. Each probe in turn: "desktop:<id>" reads that desktop entry's
    Icon=, anything else is a picture path relative to $HOME."""
    for probe in row.get("icon", []):
        if probe.startswith("desktop:"):
            p = _entry_icon(probe[8:])
        else:
            p = Path.home() / probe
            p = p if p.suffix in ICON_TYPES and p.is_file() else None
        if p:
            return p
    return None


def read() -> list[dict]:
    ticked = chosen()
    return [
        {
            "id": r["id"],
            "label": r["label"],
            "why": r["why"],
            "version": r["version"],
            "installed": installed(r),
            "chosen": r["id"] in ticked,
            "needs_sudo": "command" in r,
            "image": image_url(r),
            "docs": r.get("docs"),
            "outdated": outdated(r),
            "section": r.get("section"),
            "addon": r.get("addon"),
        }
        for r in table()
        if r.get("offer", True)
    ]


def parse(value: str) -> list[str]:
    """The ids a comma or space list names; an unknown one is refused."""
    known = [r["id"] for r in table()]
    ids = list(dict.fromkeys(i for i in re.split(r"[,\s]+", value) if i))
    for i in ids:
        if i not in known:
            raise ValueError(f"companions: unknown app {i!r}; known: {', '.join(known)}")
    return ids


def one_per_group(ids: list[str]) -> list[str]:
    """Of the ids sharing a `group`, only the last stays: they install to the same place."""
    group = {r["id"]: r.get("group") for r in table()}
    last = {group[i]: i for i in ids if group[i]}
    return [i for i in ids if not group[i] or last[group[i]] == i]


def choose(value: str) -> list[str]:
    ids = one_per_group(parse(value))
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(" ".join(ids) + "\n" if ids else "", encoding="utf-8")
    tmp.replace(target)
    return ids


def machine() -> str:
    return os.uname().machine


def git_base(root: Path | None = None) -> str:
    """The box's git server organisation, or "" when it has none: HAI_GIT_BASE (install.sh's variable), else
    the organisation of the hai-os checkout's `forgejo` remote, or its `origin` once there is none. One reader for release links and addon clones."""
    base = os.environ.get("HAI_GIT_BASE")
    if base:
        return base.rstrip("/")
    # A fresh clone of the public repo has only `origin` until install.sh renames it.
    for remote in ("forgejo", "origin"):
        try:
            url = subprocess.run(["git", "-C", str(root or Path(__file__).resolve().parents[2]), "remote", "get-url", remote],
                                 capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        return url.rsplit("/", 1)[0] if "/" in url else ""
    return ""


# The public organisation drops the hai- prefix (the composition root is `pronis`, the engine `engine`) and
# lacks the repos kept private; local directory names stay as they are.
PUBLIC_BASE = "https://github.com/pronis"
PUBLIC_NAMES = {"hai-os": "pronis", "EvolveJarvis": "engine"}
UNPUBLISHED = {"hai-texting", "hai-money", "hai-prospects", "hai-memoryfield", "hai-senses-sources"}
UNPUBLISHED |= {n.removeprefix("hai-") for n in UNPUBLISHED}  # the renamed directories, same repositories


def public_name(name: str) -> str:
    """The name local directory `name` has under the GitHub organisation, private repositories included."""
    return PUBLIC_NAMES.get(name, name.removeprefix("hai-"))


#: Tracked switch for the move to GitHub (machine/sync/README.md); git_sync reads it through `cutover`.
REMOTES_FILE = Path("machine") / "sync" / "remotes.toml"


def cutover(root: Path | None = None) -> bool:
    """Whether `remotes.toml` says boxes live on GitHub now. `HAI_CUTOVER_FILE` points a test box at another file."""
    path = Path(os.environ.get("HAI_CUTOVER_FILE") or (root or Path(__file__).resolve().parents[2]) / REMOTES_FILE)
    try:
        return tomllib.loads(path.read_text(encoding="utf-8")).get("cutover") is True
    except FileNotFoundError:
        return False


def remote_name() -> str:
    """The remote a fresh clone is made with: `forgejo` until the cutover (git_sync syncs that name), then `origin`."""
    return "origin" if cutover() else "forgejo"


def repo_name(name: str, base: str) -> str:
    """The name repository `name` has on the git server `base`; "" when that server does not carry it.

    The private repositories are on GitHub only after the cutover; their clone then needs a login (`LOGIN_HELP`)."""
    if base.rstrip("/") != PUBLIC_BASE:
        return name
    if name in UNPUBLISHED and not cutover():
        return ""
    return public_name(name)


def is_private(name: str) -> bool:
    return name in UNPUBLISHED


#: What a person sees when a private repository's clone is refused (install.sh and the addons' clone print it).
LOGIN_HELP = """\
The private repositories (texting, money, prospects, the shared memoryfield) are in the pronis GitHub organisation, readable by its members only, so git needs your GitHub login. Do one of these, then run the install again:
  gh auth login, then gh auth setup-git
  or make a fine-grained token (github.com/settings/personal-access-tokens, resource owner pronis, Contents: read), then run git config --global credential.helper store and git ls-remote https://github.com/pronis/memoryfield.git once, giving your login and the token as the password
Until then this box runs without that part; nothing else is affected."""

#: Fragments of the stderr git prints when a clone is refused for want of a login (GitHub answers "not found" to a stranger).
AUTH_REFUSED = ("could not read username", "authentication failed", "terminal prompts disabled",
                "repository not found", "permission denied", "invalid username or password")


def auth_refused(stderr: str) -> bool:
    return any(m in stderr.lower() for m in AUTH_REFUSED)


def repo_branch(branch: str, base: str) -> str:
    """The branch a repository worked on as `branch` has on the git server `base`: publish_public.py pushes
    every public copy to `main`, the engine's `evolve` included."""
    return "main" if base.rstrip("/") == PUBLIC_BASE else branch


def plan(update: bool = False) -> list[str]:
    """Tab lines for companions.sh, one app after another, ticked apps only; with
    `update`, also every installed app older than its pin, planned as not installed.

    `app id label installed(0|1) version`, then its `asset id url sha256 dest unpack
    strip members` lines, or one `cmd id line` per command line. "-" is an empty field.
    """
    mirror = os.environ.get("HAI_COMPANIONS_MIRROR")
    ticked = chosen()
    out = []
    for r in table():
        old = update and outdated(r)
        if r["id"] not in ticked and not old:
            continue
        have = installed(r) and not old
        out.append("\t".join(["app", r["id"], r["label"], "1" if have else "0", r["version"]]))
        built = [a for a in r.get("release", []) if a.get("arch", machine()) == machine()]
        if r.get("release") and not built:
            # An x86_64 binary on an aarch64 box (a Linux VM on an Apple-silicon Mac) extracts and then fails to run.
            out.append("\t".join(["cmd", r["id"], f"# no pinned {machine()} build: install {r['label']} by hand"]))
        if any("{git_base}" in a["url"] for a in built) and not git_base():
            out.append("\t".join(["cmd", r["id"], f"# no git base (HAI_GIT_BASE or a hai-os remote): install {r['label']} by hand"]))
            built = []
        for a in built:
            url = a["url"].replace("{git_base}", git_base())
            url = mirror.rstrip("/") + url[len(GITHUB):] if mirror and url.startswith(GITHUB) else url
            out.append("\t".join(["asset", r["id"], url, a["sha256"], a["dest"], a["unpack"],
                                  str(a.get("strip", 0)), " ".join(a.get("members", [])) or "-"]))
        for line in command(r).splitlines():
            out.append("\t".join(["cmd", r["id"], line]))
    return out


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["choose"] and len(argv) == 2:
            choose(argv[1])
        elif argv[:1] == ["add"] and len(argv) == 2:
            # A tab missing its program ticks that one app, keeping the others ticked.
            choose(" ".join([*chosen(), *parse(argv[1])]))
        elif argv in (["plan"], ["plan", "--update"]):
            print("\n".join(plan(update=len(argv) == 2)))
            return 0
        elif argv == ["outdated"]:
            # One `id<TAB>label<TAB>pinned version` line per installed app older than its pin.
            print("\n".join("\t".join([r["id"], r["label"], r["version"]]) for r in table() if outdated(r)))
            return 0
        elif argv == ["git-base"]:
            print(git_base())
            return 0
        elif argv[:1] == ["repo-name"] and len(argv) == 3:
            print(repo_name(argv[1], argv[2]))
            return 0
        elif argv == ["remote-name"]:
            print(remote_name())
            return 0
        elif argv == ["cutover"]:
            print("1" if cutover() else "0")
            return 0
        elif argv == ["login-help"]:
            print(LOGIN_HELP)
            return 0
        elif argv[:1] == ["is-private"] and len(argv) == 2:
            print("1" if is_private(argv[1]) else "0")
            return 0
        elif argv[:1] == ["repo-branch"] and len(argv) == 3:
            print(repo_branch(argv[1], argv[2]))
            return 0
        elif argv and argv != ["read"]:
            print("usage: companions.py [read | choose LIST | add LIST | plan [--update] | outdated | git-base | remote-name | cutover | login-help | is-private NAME | repo-name NAME BASE | repo-branch BRANCH BASE]", file=sys.stderr)
            return 2
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(json.dumps({"companions": read()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
