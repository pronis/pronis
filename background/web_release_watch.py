"""Job `web-release-watch`: say when Caddy or oauth2-proxy has a release newer than the pins in web.sh.

The browser site's two internet-facing programs are pinned and checksummed in `machine/install/web.sh`,
so a security fix upstream reaches the box only when someone moves the pin. This job tells; it installs
nothing, because a pin moves with its checksum and a person reading the release notes.

    engine/.venv/bin/python background/web_release_watch.py

Plain code, no model. Uses `release_gate.candidate` (a release is told only once it is a day old, so a
withdrawn one is not announced). Does nothing while the site is off (`~/.config/pronis/web.json` without
`"on": true`). Each version is told once per program in Activity. Exit 0: told, or nothing new, or the
site is off. Exit 1: GitHub or web.sh could not be read.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import release_gate  # noqa: E402
from machine import notify  # noqa: E402

#: repository -> (the variable web.sh pins it in, the name a person knows it by)
PROGRAMS = {"caddyserver/caddy": ("CADDY_VERSION", "Caddy"),
            "oauth2-proxy/oauth2-proxy": ("OAUTH2_PROXY_VERSION", "oauth2-proxy")}
SOAK_HOURS = 24.0


def pins(web_sh: Path) -> dict[str, str]:
    """repository -> pinned version; a pin web.sh lacks raises GateError so it never reads as "nothing new"."""
    text = web_sh.read_text()
    found = {}
    for repo, (var, _) in PROGRAMS.items():
        match = re.search(rf'^{var}="([0-9][0-9.]*)"', text, re.M)
        if not match:
            raise release_gate.GateError(f"{var} is not pinned in {web_sh.name}")
        found[repo] = match.group(1)
    return found


def site_is_on(config: Path) -> bool:
    try:
        return json.loads((config / "web.json").read_text()).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def run(web_sh: Path, config: Path, notice: Callable[..., bool] = notify.notice, *,
        fetch: release_gate.Fetch = release_gate._fetch, now: Callable = release_gate._now) -> tuple[int, str]:
    if not site_is_on(config):
        return 0, "The browser site is off: nothing to watch."
    try:
        pinned = pins(web_sh)
        told, said = [], []
        for repo, current in pinned.items():
            release, sentence = release_gate.candidate(repo, current, SOAK_HOURS, fetch=fetch, now=now)
            if release is None:
                said.append(sentence)
                continue
            tag, name = release["tag_name"], PROGRAMS[repo][1]
            title = f"{name} {tag.lstrip('v')} is out; the browser site runs {current}"
            body = (f"{name} {tag} was published {release['published_at']}; web.sh pins {current}. "
                    f"Read its release notes at https://github.com/{repo}/releases/tag/{tag}, then move "
                    f"{PROGRAMS[repo][0]} and its checksum in machine/install/web.sh. Nothing was installed.")
            notice(f"web-release-watch:{repo}:{tag}", title, body, escalate_s=365 * 86400.0)
            told.append(title)
    except release_gate.GateError as err:
        return 1, str(err)
    return 0, "\n".join(told or said)


if __name__ == "__main__":
    code, text = run(ROOT / "machine/install/web.sh", Path.home() / ".config/pronis")
    print(text)
    sys.exit(code)
