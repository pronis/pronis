"""machine/install/web_ddns.py: keeps the browser site's domain pointing at this connection (docs/how-to/web-access.md).

One command, stdlib only, run every five minutes by pronis-web-ddns.timer (Background panel: `web-ddns`):

  update  asks two independent services for this connection's public IPv4 address; when they agree
          and it is a public address, makes the domain's apex and `www.` `A` records hold exactly
          that address at the registrar. Nothing else in the zone is read for any purpose but this
          and nothing else is ever written: not AAAA, not TXT, not another name.

Off unless web.json has `"ddns": {"provider": "ingram-domains"}` and the token file exists
(`~/.config/pronis/web/ddns-token`, mode 600). The token is read inside this process and sent only
as the Authorization header: never an argument, an environment variable or a line of output.

Ingram Domains (https://domains.ingram.tech/api/v1/openapi.json) has no update route, so a changed
address is a POST of the new record and, only once a second read of the zone lists it, a DELETE of the old ones
(a POST is answered "Pending" and may fail later). The registrar's list route returns the zone as
its upstream holds it, so a record shows only once the upstream has it; a pending POST is not listed.
The one status file, `$WEB_STATE/ddns.json` (default ~/.local/state/pronis/web), says what happened
last: state ok / skipped / failed, the address, a message. Exit 1 only for a failure, so the unit
shows red where the owner looks; "skipped" (the two services disagree, no token) is exit 0.
The senses "Web door" check still alerts when the record is wrong for 10 minutes; this job is why
that normally never happens, and it raises no alert of its own.

Run: python3 web_ddns.py update [--config DIR]
"""

from __future__ import annotations

import argparse
import http.client
import ipaddress
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

PROVIDERS = ("ingram-domains",)
# Overridable (environment) so a test can serve them. ipify and icanhazip are run by unrelated parties.
API = "https://domains.ingram.tech"
# Both are IPv4-only hosts: a dual-stack answer (ifconfig.me, api64.ipify.org) would be IPv6 on most home lines.
IP_URLS = ("https://api.ipify.org", "https://ipv4.icanhazip.com")
TIMEOUT = 20
TRIES = 3  # a passing failure is tried this many times, RETRY_WAIT seconds apart
RETRY_WAIT = 5
DEFAULT_TTL = 300
HOSTS = ("", "www")  # the apex and www; "" is the apex's subdomain in the API
DOMAIN = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")


class Skip(Exception):
    """Nothing to do, and why; exit 0."""


class Failed(Exception):
    """Gave up; exit 1."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an error, never followed: urllib would copy the Authorization header to the target."""

    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(NoRedirect)


class Transient(Exception):
    """A failure worth another try (network, 5xx, 429)."""


def api_base() -> str:
    return os.environ.get("WEB_DDNS_API", API).rstrip("/")


def ip_urls() -> list[str]:
    return os.environ.get("WEB_DDNS_IP_URLS", " ".join(IP_URLS)).split()


def retry_wait() -> float:
    return float(os.environ.get("WEB_DDNS_RETRY_WAIT", RETRY_WAIT))


def retrying(fn):
    """fn() again after a Transient, up to TRIES; the last one propagates as Failed."""
    for attempt in range(TRIES):
        try:
            return fn()
        except Transient as err:
            if attempt == TRIES - 1:
                raise Failed(str(err)) from None
            time.sleep(retry_wait())


def read_setting(config: Path) -> tuple[str, int]:
    """(domain, ttl) when ddns is switched on; Skip says why not."""
    try:
        web = json.loads((config / "web.json").read_text())
    except OSError:
        raise Skip("ddns is off: no web.json") from None
    except ValueError:
        raise Skip("ddns is off: web.json is not valid JSON") from None
    if isinstance(web, dict) and web.get("on") is not True:
        # A leftover timer must not keep writing DNS for a site that is switched off.
        raise Skip("ddns is not used: the site is off in web.json")
    if not isinstance(web, dict) or "ddns" not in web:
        raise Skip("ddns is off: web.json has no ddns setting")
    ddns = web["ddns"]
    if not isinstance(ddns, dict) or ddns.get("provider") not in PROVIDERS:
        raise Skip(f'ddns is not used: web.json "ddns" must be {{"provider": "{PROVIDERS[0]}"}}')
    ttl = ddns.get("ttl", DEFAULT_TTL)
    if type(ttl) is not int or not 60 <= ttl <= 86400:
        raise Skip('ddns is not used: web.json ddns "ttl" must be a whole number from 60 to 86400')
    domain = web.get("domain")
    if not isinstance(domain, str) or not DOMAIN.fullmatch(domain):
        raise Skip("ddns is not used: web.json has no valid domain")
    return domain, ttl


def read_token(config: Path) -> str:
    path = config / "web" / "ddns-token"
    try:
        mode = path.stat().st_mode
    except OSError:
        raise Skip(f"ddns has no token: save one in {path}") from None
    if mode & 0o077:
        raise Skip(f"{path} is readable by others and is not used: chmod 600 it")
    try:
        token = path.read_text().strip()
    except (OSError, ValueError):
        raise Skip(f"ddns has no token: {path} could not be read") from None
    if not token:
        raise Skip(f"ddns has no token: {path} is empty")
    # One printable line: anything else would make the HTTP library raise with the token in its message.
    if not token.isascii() or not token.isprintable() or " " in token:
        raise Skip(f"{path} must hold the token alone on one line")
    return token


def fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "pronis-web-ddns"})
    try:
        with OPENER.open(request, timeout=TIMEOUT) as answer:
            return answer.read(256).decode("ascii", "replace").strip()
    except (urllib.error.URLError, OSError, http.client.HTTPException) as err:
        raise Transient(f"{urllib.parse.urlsplit(url).netloc} did not answer ({type(err).__name__})") from None


def public_ip() -> str:
    """The address both services report; Skip when they differ, one is silent or it is not public IPv4."""
    urls = ip_urls()
    if len(urls) < 2:
        raise Skip("two services are needed to read this connection's address")
    found = []
    for url in urls:
        try:
            text = retrying(lambda: fetch_text(url))
        except Failed as err:
            raise Skip(f"no address change made: {err}") from None
        try:
            ip = ipaddress.IPv4Address(text)
        except ValueError:
            raise Skip(f"{urllib.parse.urlsplit(url).netloc} did not answer with an IPv4 address") from None
        if not ip.is_global:
            raise Skip(f"{ip} (from {urllib.parse.urlsplit(url).netloc}) is not a public address")
        found.append(str(ip))
    if len(set(found)) != 1:
        raise Skip(f"the two address services disagree ({' and '.join(found)}); nothing changed")
    return found[0]


def api_call(method: str, domain: str, token: str, *, query: dict | None = None, body: dict | None = None, key: str | None = None) -> dict:
    url = f"{api_base()}/api/v1/domains/{urllib.parse.quote(domain)}/zone"
    if query:
        url += "?" + urllib.parse.urlencode(query)
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "pronis-web-ddns", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if key:
        headers["Idempotency-Key"] = key
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with OPENER.open(request, timeout=TIMEOUT) as answer:
            text = answer.read(1 << 20).decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        detail = ""
        try:
            detail = str(json.loads(err.read(4096).decode("utf-8", "replace")).get("error", ""))[:100]
        except (ValueError, AttributeError, OSError):
            pass
        message = f"registrar answered {err.code} to {method}" + (f": {detail}" if detail else "")
        raise (Transient if err.code >= 500 or err.code == 429 else Failed)(message) from None
    except (urllib.error.URLError, OSError, http.client.HTTPException) as err:
        raise Transient(f"registrar did not answer {method} ({type(err).__name__})") from None
    try:
        reply = json.loads(text)
    except ValueError:
        raise Failed(f"registrar answered {method} with something that is not JSON") from None
    if not isinstance(reply, dict):
        raise Failed(f"registrar answered {method} with an unexpected shape")
    # Mutations are asynchronous: "Pending" is accepted, "Failed" is not.
    status = (reply.get("result") or {}).get("STATUS") if isinstance(reply.get("result"), dict) else None
    if status in ("Failed", "Cancelled"):
        raise Failed(f"registrar reported the {method} as {status}")
    return reply


def host_of(record: dict, domain: str) -> str | None:
    """The record's name relative to the domain: "" for the apex, "www", ...; None when it names no host."""
    for field in ("subdomain", "name", "host"):
        raw = record.get(field)
        if isinstance(raw, str):
            break
    else:
        return None
    raw = raw.strip().lower().rstrip(".")
    if raw in ("@", domain):
        return ""
    if raw.endswith("." + domain):
        raw = raw[: -len(domain) - 1]
    return raw


def current_a_records(zone: dict, domain: str) -> dict[str, list[str]]:
    """The A values at each of HOSTS. A zone whose records name no type is a shape this does not know: Failed."""
    records = zone.get("records")
    if not isinstance(records, list):
        raise Failed("registrar listed the zone in a shape this job does not know")
    found: dict[str, list[str]] = {host: [] for host in HOSTS}
    typed = 0
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("type"), str):
            continue
        typed += 1
        host = host_of(record, domain)
        if host not in found:
            continue
        kind = record["type"].upper()
        if kind == "CNAME":
            raise Failed(f"{host or 'the apex'} is a CNAME at the registrar, which cannot sit beside an A record; nothing was changed")
        if kind == "A":
            value = next((record[f] for f in ("value", "content", "data") if isinstance(record.get(f), str)), None)
            if not value:
                # Never guess: an A record whose address cannot be read would be added again on every run.
                raise Failed("registrar listed an A record whose address this job cannot read; nothing was changed")
            found[host].append(value.strip())
    if records and not typed:
        raise Failed("registrar listed records in a shape this job does not know; nothing was changed")
    return found


def update(domain: str, ttl: int, token: str, ip: str) -> tuple[bool, list[str]]:
    """Make the apex and www hold exactly `ip`: (anything written, names whose new record is not listed yet).

    The API answers a POST with "Pending" and may fail it later, so an old record is deleted only once a second
    read of the zone lists the new one at that name; otherwise the next run deletes it.
    """
    zone = retrying(lambda: api_call("GET", domain, token))
    have = current_a_records(zone, domain)
    wrote = False
    todo = [host for host in HOSTS if have[host] != [ip]]
    posted = False
    for host in todo:
        if ip in have[host]:
            continue
        body = {"subdomain": host, "type": "A", "value": ip, "ttl": ttl}
        # Stable within the hour: a record still pending next run is posted again with the same key, which the
        # registrar replays instead of adding a second one. A fresh hour starts a fresh key.
        key = f"pronis-ddns-{host or '@'}-{ip}-{int(time.time() // 3600)}"
        retrying(lambda: api_call("POST", domain, token, body=body, key=key))
        wrote = posted = True
    if posted:
        have = current_a_records(retrying(lambda: api_call("GET", domain, token)), domain)
    waiting = []
    for host in todo:
        if ip not in have[host]:
            waiting.append(host or "the apex")
            continue
        for value in dict.fromkeys(have[host]):
            if value == ip:
                continue
            query = {"subdomain": host, "type": "A", "value": value}
            key = f"pronis-ddns-{uuid.uuid4()}"
            retrying(lambda: api_call("DELETE", domain, token, query=query, key=key))
            wrote = True
    return wrote, waiting


def write_status(state_dir: Path, state: str, message: str, ip: str | None = None, changed: bool = False) -> None:
    """Atomic; the one status file. Holds no secret: the message never carries the token."""
    state_dir.mkdir(parents=True, exist_ok=True)
    doc = {"state": state, "message": message, "ip": ip, "changed": changed, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    fd, tmp = tempfile.mkstemp(dir=state_dir, prefix="ddns.json.")
    try:
        with os.fdopen(fd, "w") as out:
            json.dump(doc, out)
        os.chmod(tmp, 0o600)
        os.replace(tmp, state_dir / "ddns.json")
    except BaseException:
        os.unlink(tmp)
        raise


def try_status(state_dir: Path, say, *args, **kwargs) -> None:
    """A status file that cannot be written is said, never a traceback over the real outcome."""
    try:
        write_status(state_dir, *args, **kwargs)
    except OSError as err:
        say(f"could not write {state_dir / 'ddns.json'} ({type(err).__name__})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("update",))
    parser.add_argument("--config", type=Path, default=Path.home() / ".config/pronis", help="folder of web.json and web/ddns-token")
    args = parser.parse_args(argv)
    state_dir = Path(os.environ.get("WEB_STATE") or Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "pronis/web")
    say = lambda line: print(line, file=sys.stderr)  # noqa: E731
    token = ""
    try:
        domain, ttl = read_setting(args.config)
        token = read_token(args.config)
        ip = public_ip()
        changed, waiting = update(domain, ttl, token, ip)
    except Skip as err:
        say(str(err))
        # "off" leaves no status file (and removes an old one): there is no job to report on.
        if str(err).startswith("ddns is off"):
            try:
                (state_dir / "ddns.json").unlink(missing_ok=True)
            except OSError:
                pass
        else:
            try_status(state_dir, say, "skipped", str(err))
        return 0
    except Exception as err:  # noqa: BLE001 -- last resort: a status file and no traceback, which could quote the token
        message = str(err) if isinstance(err, Failed) else f"unexpected {type(err).__name__}"
        message = message.replace(token, "***") if token else message
        say(message)
        try_status(state_dir, say, "failed", message)
        return 1
    message = f"the domain's A records were set to {ip}" if changed else f"the domain's A records already hold {ip}"
    if waiting:
        message += f"; the new record at {' and '.join(waiting)} is not listed yet, so the old one stays until the next run"
    say(message)
    try_status(state_dir, say, "ok", message, ip, changed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
