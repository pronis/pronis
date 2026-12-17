"""Voluntary hints, not discovery or permission. Neither input text nor network names survive."""

import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

from .policy import require

WORDS = {
    "backup": "restic|borg|borgmatic|duplicity|backups?|time machine|snapshots?",
    "server": "server|servers|nas", "pi": "raspberry pi", "computer": "laptop|computer|desktop",
    "phone": "iphone|phone|android", "tablet": "tablet|ipad", "drive": "hdd|drive|disk",
    "photos": "photos|pictures", "mail": "email|mail", "database": "sqlite|database|postgres",
    "cloud": "cloud|nextcloud", "service": "docker|container", "papers": "documents|papers",
}


def tailnet():
    # Existing daemon's status only. Never ping, enumerate addresses or contact a peer.
    raw = subprocess.check_output(["/usr/bin/tailscale", "status", "--json"], timeout=5,
                                  stderr=subprocess.DEVNULL, env={"PATH": "/usr/bin"})
    return json.loads(raw)


def brief(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW), "rb") as f:
        info = os.fstat(f.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1)
        text = f.read(65537)
        require(len(text) <= 65536)
        return text.decode().lower()


def collect(consent, note):
    require(isinstance(consent, list) and len(consent) <= 5 and
            all(k in ("brief", "folders", "peers", "storage", "arrangements") for k in consent))
    rows = []
    for source in dict.fromkeys(consent):
        start = len(rows)
        try:
            if source == "brief":
                text = brief(note)
                for kind, terms in WORDS.items():
                    if re.search(r"\b(?:" + terms + r")\b", text):
                        rows.append(dict(source=source, kind=kind))
            elif source == "storage":
                rows.append(dict(source=source, kind="scratch", free=shutil.disk_usage(Path.home()).free // (1024 ** 3)))
            elif source == "arrangements":
                for name in ("borgmatic", "restic", "backintime", "duplicity"):
                    path = Path.home() / ".config" / name
                    if not path.is_symlink() and path.is_dir():
                        rows.append(dict(source=source, kind="backup", tool=name))
            elif source == "folders":
                for folder, kind in (("Pictures", "photos"), ("Documents", "papers"), ("Videos", "media")):
                    path = Path.home() / folder
                    if not path.is_symlink() and path.is_dir():
                        rows.append(dict(source=source, kind=kind))
            else:
                for peer in tailnet()["Peer"].values():
                    if len(rows) >= 99:
                        rows.append(dict(source=source, kind="truncated"))
                        break
                    kind = {"ios": "phone", "android": "phone", "windows": "computer",
                            "macos": "computer"}.get(peer["OS"].lower(), "other")
                    rows.append(dict(source=source, kind=kind, online=peer.get("Online") is True))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
            rows.append(dict(source=source, kind="unavailable"))
        if len(rows) == start:
            rows.append(dict(source=source, kind="empty"))
    return rows if len(rows) <= 100 else rows[:99] + [dict(source="inventory", kind="truncated")]
