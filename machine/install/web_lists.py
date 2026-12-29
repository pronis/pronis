"""machine/install/web_lists.py: the files the browser site's Caddy and oauth2-proxy read (D.209).

Two commands, stdlib only, run by machine/install/web.sh at setup and by systemd afterwards:

  refresh  the country database (DB-IP Lite, one file a month), the blocklist (Spamhaus DROP, IPv4
           and IPv6; the old EDROP is merged into it) and the two Caddy snippets built from them and
           from `countries` in web.json. When anything changed and the site runs, Caddy is reloaded
           through its admin socket (`systemctl --user reload`), so no connection is cut.
           Run daily by pronis-web-lists.timer; a failed download keeps what is there.
  emails   `authenticated-emails` for oauth2-proxy: the logins of sharing.json's guests, so a Google
           account that is not on the Sharing list stops at sign-in. oauth2-proxy rereads the file
           when it changes; pronis-web-emails.path runs this when sharing.json does.

Each prints `changed` or `unchanged` last. Why: docs/how-to/web-access.md, plan 5c/5d.
Run: python3 web_lists.py refresh|emails [--conf DIR] [--config DIR] [--no-reload]
"""

from __future__ import annotations

import argparse
import gzip
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

# Overridable so a test (or a mirror) can serve them; the `{ym}` is the month, `2026-12`.
DBIP_URL = os.environ.get("WEB_LISTS_DBIP_URL", "https://download.db-ip.com/free/dbip-country-lite-{ym}.mmdb.gz")
DROP_URLS = tuple(
    os.environ.get("WEB_LISTS_DROP_URLS", "https://www.spamhaus.org/drop/drop.txt https://www.spamhaus.org/drop/dropv6.txt").split()
)
TIMEOUT = 60
# DROP held about 1,800 networks in 2026-12; far fewer means a broken answer, not a clean internet.
MIN_NETWORKS = 200
MMDB_MARKER = b"\xab\xcd\xefMaxMind.com"
COUNTRY = re.compile(r"[A-Z]{2}")
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def fetch(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "pronis-web-lists"})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
        return answer.read()


def write_if_changed(path: Path, data: bytes, mode: int = 0o644) -> bool:
    """Atomic write; False when the file already holds `data`."""
    try:
        if path.read_bytes() == data:
            return False
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return True


def parse_drop(text: str) -> list[str]:
    """Networks of a Spamhaus DROP file: `1.10.16.0/20 ; SBL256894`, `;` lines are comments."""
    found = []
    for line in text.splitlines():
        line = line.split(";", 1)[0].strip()
        if not line:
            continue
        try:
            found.append(str(ipaddress.ip_network(line, strict=True)))
        except ValueError:
            continue  # one odd line never costs the list
    return found


def blocklist_snippet(networks: list[str]) -> str:
    """A Caddy matcher and the refusal (`<` makes log_append write before `abort` cuts the request); with no network the matcher is skipped, since an empty
    `client_ip` is not a valid matcher."""
    if not networks:
        return "# no blocklist downloaded yet\n"
    ranges = " \\\n\t".join(sorted(set(networks)))
    return (
        f"@blocklisted client_ip \\\n\t{ranges}\n"
        "log_append @blocklisted <reason blocklist\n"
        "abort @blocklisted\n"
    )


def geo_snippet(countries: list[str]) -> str:
    if not countries:
        return "# no country filter: `countries` is not set in web.json\n"
    return (
        "@foreign {\n\tnot {\n\t\tmaxmind_geolocation {\n"
        "\t\t\tdb_path {$WEB_CONF}/dbip-country.mmdb\n"
        f"\t\t\tallow_countries {' '.join(countries)}\n"
        "\t\t}\n\t}\n"
        # The home network (a box behind the router's hairpin, this box) has no country: it is let in.
        # Safe because Caddy trusts no proxy, so a private client_ip is the real socket peer.
        "\tnot client_ip private_ranges\n}\n"
        "log_append @foreign <reason country\n"
        "abort @foreign\n"
    )


def refresh_blocklist(conf: Path, say) -> bool:
    networks: list[str] = []
    for url in DROP_URLS:
        try:
            networks += parse_drop(fetch(url).decode("utf-8", "replace"))
        except (OSError, urllib.error.URLError) as err:
            say(f"blocklist: {url} not downloaded ({err}); the list in place stays")
            return False
    if len(networks) < MIN_NETWORKS:
        say(f"blocklist: only {len(networks)} networks came back; the list in place stays")
        return False
    return write_if_changed(conf / "blocklist.caddy", blocklist_snippet(networks).encode())


def refresh_database(conf: Path, today: date, say) -> bool:
    """The month's DB-IP file once a month; the month before while the new one is not published."""
    target, stamp = conf / "dbip-country.mmdb", conf / "dbip-country.month"
    this = f"{today.year}-{today.month:02d}"
    if target.exists() and stamp.exists() and stamp.read_text().strip() == this:
        return False
    prior = f"{today.year - (today.month == 1)}-{(today.month - 2) % 12 + 1:02d}"
    for month in (this, prior):
        if target.exists() and month != this:
            break  # a database is in place; the new month is tried again tomorrow
        try:
            data = gzip.decompress(fetch(DBIP_URL.format(ym=month)))
        except (OSError, EOFError, urllib.error.URLError) as err:
            say(f"country database: {month} not downloaded ({err})")
            continue
        if MMDB_MARKER not in data[-100_000:]:
            say(f"country database: {month} is not an mmdb file")
            continue
        write_if_changed(target, data)
        write_if_changed(stamp, month.encode() + b"\n")
        return True
    return False


def read_countries(config: Path) -> list[str]:
    """`countries` of web.json: absent is no filter; anything else must be a list of ISO codes."""
    try:
        raw = json.loads((config / "web.json").read_text())
    except (OSError, ValueError):
        return []
    if not isinstance(raw, dict) or "countries" not in raw:
        return []
    codes = raw["countries"]
    if not (isinstance(codes, list) and codes and all(isinstance(c, str) and COUNTRY.fullmatch(c) for c in codes)):
        raise SystemExit('web.json "countries" must be a list of two-letter codes such as ["BE"], or be left out')
    return sorted(set(codes))


def refresh(conf: Path, config: Path, today: date, say) -> bool:
    countries = read_countries(config)
    changed = refresh_blocklist(conf, say)
    # Without the country file the filter cannot start: that is setup's failure to report, never a silent open door.
    if countries:
        changed |= refresh_database(conf, today, say)
        if not (conf / "dbip-country.mmdb").exists():
            raise SystemExit("the country database is missing, so the country filter cannot start")
    changed |= write_if_changed(conf / "refuse-geo.caddy", geo_snippet(countries).encode())
    if not (conf / "blocklist.caddy").exists():
        changed |= write_if_changed(conf / "blocklist.caddy", blocklist_snippet([]).encode())
    return changed


def guest_emails(sharing: Path, say=None) -> list[str]:
    """The Sharing list's logins, which are Google addresses; none when the file is absent or broken.
    A login that is not one (a Tailscale one such as `friend@github`) cannot sign in with Google: `say` gets a count, never an address."""
    try:
        raw = json.loads(sharing.read_text())
    except (OSError, ValueError):
        return []
    guests = raw.get("guests") if isinstance(raw, dict) else None
    if not isinstance(guests, dict):
        return []
    logins = {str(login).strip().lower() for login in guests}
    usable = {login for login in logins if EMAIL.fullmatch(login)}
    if say and logins - usable:
        n = len(logins - usable)
        say(f"sign-in list: {n} login{'s' * (n != 1)} on the Sharing list cannot sign in on the web: only Google addresses can")
    return sorted(usable)


def reload_site(say) -> None:
    unit = "pronis-web.service"
    if subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit]).returncode != 0:
        return
    if subprocess.run(["systemctl", "--user", "reload", unit]).returncode != 0:
        say(f"{unit} did not reload; the change applies at its next start")


def main(argv: list[str] | None = None) -> int:
    home = Path.home()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("refresh", "emails"))
    parser.add_argument("--conf", type=Path, default=Path(os.environ.get("WEB_CONF", home / ".local/share/pronis/web/conf")))
    parser.add_argument("--config", type=Path, default=home / ".config/pronis", help="folder of web.json and sharing.json")
    parser.add_argument("--no-reload", action="store_true")
    args = parser.parse_args(argv)
    say = lambda line: print(line, file=sys.stderr)  # noqa: E731
    if args.command == "refresh":
        changed = refresh(args.conf, args.config, date.today(), say)
    else:
        emails = guest_emails(args.config / "sharing.json", say)
        body = "".join(f"{e}\n" for e in emails).encode()
        changed = write_if_changed(args.config / "web" / "authenticated-emails", body, 0o600)
    if changed and args.command == "refresh" and not args.no_reload:
        reload_site(say)
    print("changed" if changed else "unchanged")
    return 0


if __name__ == "__main__":
    sys.exit(main())
