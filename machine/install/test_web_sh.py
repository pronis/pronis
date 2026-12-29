"""machine/install/web.sh: the browser site's setup step (D.209), run under dash with stubbed
systemctl, curl and site build, so it never touches the box's units or the network."""

from __future__ import annotations

import base64
import gzip
import hashlib
import contextlib
import fcntl
import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

WEB_SH = Path(__file__).parent / "web.sh"
DOMAIN = "ai.example.org"
CLIENT = "123-abc.apps.googleusercontent.com"
NETWORKS = 260  # DROP held about 1,800 in 2026-12; web_lists refuses a list under 200


def tarball(members: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, text in members.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), 0o755
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def drop_file(version6: bool = False) -> str:
    """What Spamhaus serves: a `;` header, then `network ; SBL id` lines."""
    head = "; Spamhaus DROP List 2026/12/19 - (c) 2026 The Spamhaus Project SLU\n; https://www.spamhaus.org/drop/\n"
    if version6:
        return head + "2001:678:254::/48 ; SBL697648\n"
    return head + "".join(f"{10 + i // 250}.{i % 250}.16.0/20 ; SBL{256894 + i}\n" for i in range(NETWORKS))


class Box:
    """A home with a config folder, stub commands that log their calls, and a fake root.

    Go, xcaddy and the lists come from local files, so nothing reaches the network or the box's units.
    The fake xcaddy writes a Caddy that logs its calls, the way the real one is told what to build."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.cfg, self.share = tmp, tmp / "cfg", tmp / "share"
        self.log = tmp / "calls"
        self.state = tmp / "state"
        self.cfg.mkdir(parents=True)
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        fake_caddy = f"""#!/bin/sh
echo "caddy $*" >> {self.log}
[ "$1" != validate ] || echo "caddy-env WEB_STATE=[$WEB_STATE] WEB_SITE=[$WEB_SITE] DOOR=[${{PRONIS_WEB_DOOR_SECRET:+set}}]" >> {self.log}
[ ! -e {tmp}/caddy-rejects ] || {{ echo "Error: adapting config using caddyfile: refused"; exit 1; }}
"""
        fake_xcaddy = f"""#!/bin/sh
[ ! -e {tmp}/xcaddy-fails ] || exit 1
out=""; args=""
while [ $# -gt 0 ]; do case "$1" in --output) out="$2"; shift 2;; *) args="$args $1"; shift;; esac; done
echo "xcaddy$args | $(command -v go | sed 's|.*/go-|go-|') GOTOOLCHAIN=$GOTOOLCHAIN CGO_ENABLED=$CGO_ENABLED XCADDY_DEBUG=${{XCADDY_DEBUG-unset}}" >> {self.log}
printf '%s' '{fake_caddy}' > "$out"; chmod 755 "$out"
"""
        self.archives = {
            "go": tarball({"go/bin/go": "#!/bin/sh\necho fake go\n"}),
            "xcaddy": tarball({"xcaddy": fake_xcaddy}),
            "oauth2-proxy": tarball({"oauth2-proxy-v7.15.6.linux-amd64/oauth2-proxy": "#!/bin/sh\necho fake\n"}),
        }
        for name, data in self.archives.items():
            (tmp / f"{name}.tgz").write_bytes(data)
        stubs = {
            "systemctl": f'echo "systemctl $*" >> {self.log}',
            # The last argument is the URL; -o names the file.
            "curl": f'''out=""; url=""; while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2;; *) url="$1"; shift;; esac; done
echo "curl $url" >> {self.log}
case "$url" in *go.dev*) cp {tmp}/go.tgz "$out";; *xcaddy*) cp {tmp}/xcaddy.tgz "$out";; *) cp {tmp}/oauth2-proxy.tgz "$out";; esac''',
        }
        for name, body in stubs.items():
            (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
            (bin_dir / name).chmod(0o755)
        self.root = tmp / "root"
        (self.root / "machine" / "boot").mkdir(parents=True)
        (self.root / "machine" / "install" / "web").mkdir(parents=True)
        shutil.copy(WEB_SH.with_name("web_lists.py"), self.root / "machine" / "install")
        (self.root / "machine" / "install" / "web" / "Caddyfile").write_text("# stand-in; the fake caddy reads nothing\n")
        build = self.root / "machine" / "boot" / "build-webui.sh"
        build.write_text(f'echo "build $*" >> {self.log}\necho "PUBLIC=${{PRONIS_PUBLIC_BUILD:-}}" >> {self.log}\nmkdir -p "$1" && touch "$1/index.html"\n')
        # What the three lists would download: real-shaped, served from files.
        feeds = tmp / "feeds"
        feeds.mkdir()
        (feeds / "drop.txt").write_text(drop_file())
        (feeds / "dropv6.txt").write_text(drop_file(version6=True))
        for month in ("2026-11", "2026-12"):
            (feeds / f"dbip-{month}.mmdb.gz").write_bytes(gzip.compress(b"\0" * 64 + b"\xab\xcd\xefMaxMind.com" + b"\0" * 64))
        self.feeds = feeds
        self.path = f"{bin_dir}:/usr/bin:/bin"

    def config(self, **web) -> None:
        (self.cfg / "web.json").write_text(json.dumps(web))

    def secret(self, value: str = "s") -> None:
        (self.cfg / "web").mkdir(exist_ok=True)
        (self.cfg / "web" / "google-client-secret").write_text(value)

    def sharing(self, *logins: str) -> None:
        guests = {login: {"daily_tokens": None} for login in logins}
        (self.cfg / "sharing.json").write_text(json.dumps({"guests": guests}))

    def client_file(self, body) -> None:
        (self.cfg / "web").mkdir(exist_ok=True)
        f = self.cfg / "web" / "google-client.json"
        f.write_text(body if isinstance(body, str) else json.dumps(body))
        f.chmod(0o600)

    def run(self, pins: bool = True, after: str = "") -> tuple[str, list[str]]:
        """`after` is shell run after the pins are set, to change one."""
        sums = (
            f'GO_SHA256={box_sha(self, "go")}\n'
            f'XCADDY_SHA256={box_sha(self, "xcaddy")}\n'
            f'OAUTH2_PROXY_SHA256={box_sha(self, "oauth2-proxy")}\n'
        ) if pins else ""
        script = f"""set -eu
DRY=0; INCOMPLETE=""; ROOT={self.root}; CFG={self.cfg}; SHARE={self.share}
note() {{ echo "   $*"; }}
fail() {{ echo "FAIL $*"; exit 1; }}
run() {{ sh -c "$1" || fail "command failed: $1"; }}
. {WEB_SH}
{sums}{after}
web_resolve
web_install
echo "INCOMPLETE=[$INCOMPLETE]"
"""
        self.log.unlink(missing_ok=True)
        env = {**os.environ, "PATH": self.path, "XDG_CACHE_HOME": str(self.tmp / "cache"),
               "XDG_STATE_HOME": str(self.state), "XDG_RUNTIME_DIR": str(self.tmp / "run"),
               "WEB_LISTS_DROP_URLS": f"file://{self.feeds}/drop.txt file://{self.feeds}/dropv6.txt",
               "WEB_LISTS_DBIP_URL": f"file://{self.feeds}/dbip-{{ym}}.mmdb.gz"}  # fmt: skip
        out = subprocess.run(["dash", "-c", script], env=env, capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stdout + out.stderr
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return out.stdout + out.stderr, calls

    @property
    def conf(self) -> Path:
        return self.share / "web" / "conf"

    def on(self, **extra) -> None:
        self.secret()
        self.config(on=True, domain=DOMAIN, google_client_id=CLIENT, **extra)


def test_a_box_that_never_turned_it_on_does_nothing(tmp_path):
    box = Box(tmp_path)
    out, calls = box.run()
    assert calls == []
    assert "INCOMPLETE=[]" in out
    assert not (box.cfg / "web.env").exists()


def test_on_without_the_google_secret_stays_off_and_says_what_is_missing(tmp_path):
    box = Box(tmp_path)
    box.config(on=True, domain=DOMAIN, google_client_id=CLIENT)
    out, calls = box.run()
    assert calls == []
    assert "google-client-secret" in out and "INCOMPLETE=[\n   the browser site" in out


def test_a_domain_that_is_not_a_hostname_is_never_written_into_a_command(tmp_path):
    box = Box(tmp_path)
    box.secret()
    box.config(on=True, domain="x.org'; touch /tmp/pwned; '", google_client_id=CLIENT)
    out, calls = box.run()
    assert calls == []
    assert "needs a domain" in out


PINNED_BUILD = (
    "xcaddy build v2.11.9"
    " --with github.com/mholt/caddy-ratelimit@5625512f24f6f59d6f64fb3aafe5eecff0b286db"
    " --with github.com/porech/caddy-maxmind-geolocation@9066f91c9696fcf554a0230ea768301259708ff1"
)


def test_caddy_checks_the_caddyfile_with_values_that_hold_a_space_or_a_glob(tmp_path):
    box = Box(tmp_path)
    box.state = tmp_path / "my state *" / "x"  # a home folder name like a real person's
    box.on()
    _, calls = box.run()
    assert f"caddy-env WEB_STATE=[{box.state}/pronis/web] WEB_SITE=[{box.share}/web/site] DOOR=[set]" in calls


def test_on_builds_caddy_from_pinned_inputs_and_starts_both_units(tmp_path):
    box = Box(tmp_path)
    box.on()
    out, calls = box.run()
    assert "INCOMPLETE=[]" in out, out
    # Go and xcaddy come from the pinned downloads; the build is told exactly what to build.
    assert [c for c in calls if c.startswith("curl")] == [
        "curl https://go.dev/dl/go1.27.5.linux-amd64.tar.gz",
        "curl https://github.com/caddyserver/xcaddy/releases/download/v0.4.7/xcaddy_0.4.7_linux_amd64.tar.gz",
        "curl https://github.com/oauth2-proxy/oauth2-proxy/releases/download/v7.15.6/oauth2-proxy-v7.15.6.linux-amd64.tar.gz",
    ]
    (built,) = [c for c in calls if c.startswith("xcaddy")]
    # go from the pinned folder, no other toolchain fetched, no cgo, and no debug build (it drops -trimpath)
    assert built == f"{PINNED_BUILD} | go-1.27.5/go/bin/go GOTOOLCHAIN=local CGO_ENABLED=0 XCADDY_DEBUG=unset"
    caddy = box.share / "web" / "bin" / "caddy"
    assert caddy.stat().st_mode & 0o111
    stamp = (box.share / "web" / "bin" / ".caddy-build").read_text().splitlines()
    assert stamp[1] == hashlib.sha256(caddy.read_bytes()).hexdigest()
    assert all(pin in stamp[0] for pin in ("2.11.9", "5625512f", "9066f91c", "0.4.7", "1.27.5", box_sha(box, "go")))
    assert (box.share / "web" / "bin" / "oauth2-proxy").stat().st_mode & 0o111
    secret = box.cfg / "web" / "cookie-secret"
    assert len(secret.read_text()) == 32 and secret.stat().st_mode & 0o077 == 0
    env = (box.cfg / "web.env").read_text().splitlines()
    assert re.fullmatch(r"PRONIS_WEB_DOOR_SECRET=[0-9a-f]{64}", env.pop())
    assert env == [
        "PRONIS_WEB_PORT=18717",
        f"PRONIS_WEB_ORIGIN=https://{DOMAIN}",
        f"WEB_DOMAIN={DOMAIN}",
        f"WEB_SITE={box.share}/web/site",
        f"WEB_GOOGLE_CLIENT_ID={CLIENT}",
        f"WEB_CONF={box.share}/web/conf",
        f"WEB_STATE={tmp_path}/state/pronis/web",
        "WEB_RATE_PER_MINUTE=300",
        "WEB_RATE_BURST=60",
    ]
    assert f"build {box.share}/web/site VITE_REMOTE_AGENT=1 VITE_API_URL=https://{DOMAIN}/agent" in calls
    # Caddy's own check of the Caddyfile comes before any start
    check = [i for i, c in enumerate(calls) if c.startswith("caddy validate")]
    assert check and f"--config {box.root}/machine/install/web/Caddyfile" in calls[check[0]]
    assert check[0] < calls.index("systemctl --user try-restart pronis-context.service")
    assert any(c.startswith("systemctl --user enable pronis-web-auth.service pronis-web.service") for c in calls)
    assert "systemctl --user enable --now pronis-web-lists.timer pronis-web-emails.path" in calls

    # A second run with nothing changed downloads and builds nothing and leaves context running.
    kept = secret.read_text()
    _, again = box.run()
    assert not [c for c in again if c.startswith(("curl", "xcaddy"))]
    assert "systemctl --user try-restart pronis-context.service" not in again
    assert "systemctl --user enable --now pronis-web-auth.service pronis-web.service" in again
    assert "systemctl --user try-reload-or-restart pronis-web.service" not in again
    assert secret.read_text() == kept
    assert "systemctl --user restart pronis-web-auth.service" not in again

    # A new Google client secret (saved in the Sharing panel) restarts only oauth2-proxy.
    box.secret("another-secret")
    _, changed = box.run()
    assert "systemctl --user restart pronis-web-auth.service" in changed
    assert "systemctl --user try-restart pronis-context.service" not in changed
    _, settled = box.run()
    assert "systemctl --user restart pronis-web-auth.service" not in settled

    # A sync that changed the Caddyfile (a box already serving the site) restarts the edge once.
    edge = "systemctl --user daemon-reload && systemctl --user restart pronis-web-auth.service pronis-web.service"
    caddyfile = box.root / "machine/install/web/Caddyfile"
    caddyfile.write_text(caddyfile.read_text() + "\n# changed by a sync\n")
    _, synced = box.run()
    assert edge in " ".join(synced).replace("daemon-reload systemctl", "daemon-reload && systemctl"), synced
    _, quiet = box.run()
    assert "daemon-reload" not in " ".join(quiet), quiet


def box_sha(box: Box, name: str) -> str:
    return hashlib.sha256(box.archives[name]).hexdigest()


def test_caddy_is_built_again_only_when_a_pinned_input_changes_or_the_binary_does(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.run()
    caddy = box.share / "web" / "bin" / "caddy"
    # a newer pinned ratelimit commit
    out, calls = box.run(after='CADDY_RATELIMIT_REF=0123456789abcdef0123456789abcdef01234567')
    assert [c for c in calls if c.startswith("xcaddy")] and "ratelimit@0123456789abcdef" in "".join(calls)
    # a binary changed by hand
    caddy.write_bytes(b"#!/bin/sh\necho swapped\n")
    _, calls = box.run(after='CADDY_RATELIMIT_REF=0123456789abcdef0123456789abcdef01234567')
    assert [c for c in calls if c.startswith("xcaddy")]
    assert b"swapped" not in caddy.read_bytes()
    # the cached Go and xcaddy are reused, never downloaded again
    assert not [c for c in calls if c.startswith("curl")]


def test_a_build_that_fails_leaves_the_site_off_and_says_so(tmp_path):
    box = Box(tmp_path)
    box.on()
    (tmp_path / "xcaddy-fails").touch()
    out, calls = box.run()
    assert "INCOMPLETE=[\n   Caddy did not build" in out and "build.log" in out
    assert not (box.share / "web" / "bin" / "caddy").exists()
    assert not (box.cfg / "web.env").exists()
    assert not [c for c in calls if c.startswith("systemctl")]
    (tmp_path / "xcaddy-fails").unlink()
    out, _ = box.run()  # the next run builds
    assert "INCOMPLETE=[]" in out and (box.share / "web" / "bin" / "caddy").exists()


def test_a_download_whose_checksum_differs_installs_nothing(tmp_path):
    box = Box(tmp_path)
    box.on()
    out, calls = box.run(pins=False)  # the real pins, against the stub's fake tarballs
    assert "nothing installed" in out and "Caddy did not build" in out
    assert not (box.share / "web" / "bin" / "caddy").exists()
    assert not (box.cfg / "web.env").exists()
    assert not [c for c in calls if c.startswith(("systemctl", "xcaddy"))]


def test_a_caddyfile_caddy_rejects_starts_and_restarts_nothing(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.run()
    (tmp_path / "caddy-rejects").touch()
    box.config(on=True, domain=DOMAIN, google_client_id=CLIENT, rate_burst=5)
    before = (box.cfg / "web.env").read_text()
    out, calls = box.run()
    assert "Caddy rejects its Caddyfile: Error: adapting config" in out
    assert "INCOMPLETE=[\n   Caddy rejects" in out
    assert (box.cfg / "web.env").read_text() == before
    assert not [c for c in calls if c.startswith("systemctl")]


def test_turning_it_off_stops_the_units_and_closes_contexts_port(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.run()
    box.config(on=False, domain=DOMAIN, google_client_id=CLIENT)
    _, calls = box.run()
    assert calls == [
        "systemctl --user disable --now pronis-web.service pronis-web-auth.service pronis-web-lists.timer pronis-web-emails.path",
        "systemctl --user try-restart pronis-context.service",
    ]
    assert not (box.cfg / "web.env").exists()


def test_turning_it_off_removes_the_friends_addresses_and_the_cookie_secret_but_not_the_owners_google_secret(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.sharing("friend@example.org")
    box.run()
    web = box.cfg / "web"
    assert {"authenticated-emails", "cookie-secret", "door-secret", "secret-applied", "edge-applied"} <= {p.name for p in web.iterdir()}
    box.config(on=False, domain=DOMAIN, google_client_id=CLIENT)
    box.run()
    assert sorted(p.name for p in web.iterdir()) == ["google-client-secret"]


def test_without_countries_there_is_no_filter_and_no_database(tmp_path):
    box = Box(tmp_path)
    box.on()
    out, calls = box.run()
    assert "INCOMPLETE=[]" in out, out
    # 2026-12-24: the owner chose Belgium only, the key was never written, and nothing said so.
    assert "answers every country" in out, out
    assert "no country filter" in (box.conf / "refuse-geo.caddy").read_text()
    assert "maxmind" not in (box.conf / "refuse-geo.caddy").read_text()
    assert not (box.conf / "dbip-country.mmdb").exists()
    # the blocklist is on for everyone: a matcher over every network, then the refusal
    block = (box.conf / "blocklist.caddy").read_text()
    assert block.startswith("@blocklisted client_ip") and block.count("/20") == NETWORKS and "2001:678:254::/48" in block
    assert "abort @blocklisted" in block and "log_append @blocklisted <reason blocklist" in block


def test_countries_make_a_matcher_and_fetch_the_database(tmp_path):
    box = Box(tmp_path)
    box.on(countries=["BE"])
    out, _ = box.run()
    assert "INCOMPLETE=[]" in out, out
    assert "answers every country" not in out
    geo = (box.conf / "refuse-geo.caddy").read_text()
    assert "allow_countries BE" in geo and "abort @foreign" in geo and "log_append @foreign <reason country" in geo
    assert (box.conf / "dbip-country.mmdb").read_bytes().count(b"MaxMind.com") == 1


def test_a_country_list_that_is_not_two_letter_codes_sets_nothing_up(tmp_path):
    for n, wrong in enumerate(("Belgium", ["Belgium"], [], [3], ["be"])):
        box = Box(tmp_path / str(n))
        box.on(countries=wrong)
        out, calls = box.run()
        assert "wrong countries" in out and "INCOMPLETE=[\n   web.json has a wrong countries" in out, wrong
        assert calls == [] and not (box.cfg / "web.env").exists()


def test_the_rate_settings_reach_web_env_and_a_bad_one_is_named(tmp_path):
    box = Box(tmp_path / "a")
    box.on(rate_per_minute=120, rate_burst=20)
    box.run()
    env = (box.cfg / "web.env").read_text()
    assert "WEB_RATE_PER_MINUTE=120\n" in env and "WEB_RATE_BURST=20\n" in env
    for n, wrong in enumerate((0, -1, "fast", 1.5, True)):
        bad = Box(tmp_path / f"b{n}")
        bad.on(rate_burst=wrong)
        out, calls = bad.run()
        assert "wrong rate_burst" in out and calls == [], wrong


def test_a_lists_download_that_fails_keeps_the_site_as_it_was(tmp_path):
    box = Box(tmp_path)
    box.on(countries=["BE"])
    box.run()
    kept = (box.conf / "blocklist.caddy").read_text(), (box.conf / "dbip-country.mmdb").read_bytes()
    (box.feeds / "drop.txt").unlink()
    (box.feeds / "dbip-2026-11.mmdb.gz").unlink()
    (box.feeds / "dbip-2026-12.mmdb.gz").unlink()
    out, _ = box.run()
    assert "INCOMPLETE=[]" in out and "the list in place stays" in out
    assert ((box.conf / "blocklist.caddy").read_text(), (box.conf / "dbip-country.mmdb").read_bytes()) == kept


def test_a_web_json_that_does_not_parse_is_named_and_reads_as_off(tmp_path):
    box = Box(tmp_path)
    (box.cfg / "web.json").write_text('{"on": true, "domain": ')
    out, calls = box.run()
    assert f"WARNING: {box.cfg}/web.json could not be read" in out and "the browser site is off" in out
    assert not calls
    # a file that is not there is just off, and says nothing
    (box.cfg / "web.json").unlink()
    out, _ = box.run()
    assert "could not be read" not in out
    # valid JSON that is not an object is as unreadable
    (box.cfg / "web.json").write_text("[true]")
    out, _ = box.run()
    assert "could not be read" in out


def test_logins_without_a_google_address_are_counted_in_setups_output(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.sharing("friend@example.org", "tail@github", "other@github")
    out, _ = box.run()
    assert "sign-in list: 2 logins on the Sharing list cannot sign in on the web" in out
    assert "tail@github" not in out and "other@github" not in out


def test_the_sign_in_list_is_the_sharing_lists_logins(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.sharing("Friend.One@Example.org", "other@example.net", "not-an-address")
    box.run()
    emails = box.cfg / "web" / "authenticated-emails"
    assert emails.read_text().splitlines() == ["friend.one@example.org", "other@example.net"]
    assert emails.stat().st_mode & 0o077 == 0
    # no sharing file yet: an empty list, so nobody signs in, never an open door
    (box.cfg / "sharing.json").unlink()
    box.run()
    assert emails.read_text() == ""


def test_a_second_run_after_a_list_changed_reloads_instead_of_restarting(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.run()
    box.config(on=True, domain=DOMAIN, google_client_id=CLIENT, countries=["BE"])
    _, calls = box.run()
    assert "systemctl --user try-reload-or-restart pronis-web.service" in calls
    assert "systemctl --user restart pronis-web-auth.service pronis-web.service" not in calls


SECRET = "test-secret"


def download(kind: str = "web", uris=(f"https://{DOMAIN}/oauth2/callback",)) -> dict:
    return {kind: {"client_id": CLIENT, "client_secret": SECRET, "redirect_uris": list(uris), "auth_uri": "x"}}


def test_the_downloaded_client_file_gives_the_id_and_the_secret(tmp_path):
    box = Box(tmp_path)
    box.client_file(download())
    box.config(on=True, domain=DOMAIN)
    out, calls = box.run()
    assert "INCOMPLETE=[]" in out, out
    assert SECRET not in out
    assert f"WEB_GOOGLE_CLIENT_ID={CLIENT}" in (box.cfg / "web.env").read_text()
    sf = box.cfg / "web" / "google-client-secret"
    assert sf.read_text() == SECRET and sf.stat().st_mode & 0o777 == 0o600
    assert not list(sf.parent.glob("*.new"))
    mtime = sf.stat().st_mtime_ns
    out, _ = box.run()
    assert sf.stat().st_mtime_ns == mtime and SECRET not in out


def test_web_json_client_id_wins_over_the_file(tmp_path):
    box = Box(tmp_path)
    box.client_file(download())
    box.config(on=True, domain=DOMAIN, google_client_id="999-own.apps.googleusercontent.com")
    out, _ = box.run()
    assert "INCOMPLETE=[]" in out, out
    assert "WEB_GOOGLE_CLIENT_ID=999-own.apps.googleusercontent.com" in (box.cfg / "web.env").read_text()


def test_a_desktop_client_file_is_named_as_the_wrong_type(tmp_path):
    box = Box(tmp_path)
    box.client_file(download("installed"))
    box.config(on=True, domain=DOMAIN)
    out, calls = box.run()
    assert calls == [] and "Desktop client" in out and "create a Web application client" in out
    assert "INCOMPLETE=[\n   the browser site" in out
    assert not (box.cfg / "web" / "google-client-secret").exists() and SECRET not in out


def test_a_redirect_uri_missing_from_the_file_is_a_note_not_a_refusal(tmp_path):
    box = Box(tmp_path)
    box.client_file(download(uris=["https://other.example.org/oauth2/callback"]))
    box.config(on=True, domain=DOMAIN)
    out, _ = box.run()
    assert f"add the authorized redirect URI https://{DOMAIN}/oauth2/callback" in out
    assert "INCOMPLETE=[]" in out and SECRET not in out


def test_a_client_file_that_does_not_parse_is_named(tmp_path):
    box = Box(tmp_path)
    box.client_file('{"web": {"client_secret": "' + SECRET)
    box.config(on=True, domain=DOMAIN)
    out, calls = box.run()
    assert calls == [] and "google-client.json is not the JSON Google lets you download" in out
    assert "INCOMPLETE=[\n   the browser site" in out and SECRET not in out


def test_every_door_route_reaches_the_door_through_the_sign_in_proxy():
    """oauth2-proxy (7.15.6, checked with the real binary on 2026-12-19) matches an upstream
    whose path ends in `/` as a prefix and any other path exactly; the rest goes to the site."""
    unit = (Path(__file__).parents[1] / "boot" / "units" / "pronis-web-auth.service").read_text()
    door = [u.split("18717", 1)[1] for u in unit.split() if u.startswith("--upstream=http://127.0.0.1:18717")]
    assert door, "the unit names no upstream on the door"

    def to_door(path: str) -> bool:
        return any(path.startswith(p) if p.endswith("/") else path == p for p in door)

    # Every route context's web door answers for the browser app (guests.py's dispatcher).
    for path in ("/agent/", "/agent/v1/chat/completions", "/reviews", "/reviews/owner", "/queue"):
        assert to_door(path), path
    for path in ("/", "/index.html", "/assets/app.js", "/reviewsx", "/as/key/agent/"):
        assert not to_door(path), path


# The edge's hardening (adversarial review, 2026-12-19): each property read from the tracked files.
ROOT = Path(__file__).parents[2]


def caddyfile() -> str:
    """The Caddyfile without its comment lines, so a comment naming a directive proves nothing."""
    text = (ROOT / "machine" / "install" / "web" / "Caddyfile").read_text()
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def squash(text: str) -> str:
    return " ".join(text.split())


def test_caddy_trusts_no_proxy_so_a_visitor_cannot_choose_its_address():
    # Caddy is the edge; with trusted_proxies, any private-range peer's X-Forwarded-For became {client_ip}
    assert "trusted_proxies" not in caddyfile()


def test_caddy_refuses_a_host_that_is_not_the_sni_and_speaks_only_tcp_h1_h2():
    servers = squash(caddyfile().split("servers {", 1)[1].split("log {", 1)[0])
    assert "strict_sni_host on" in servers and "protocols h1 h2" in servers


def test_caddy_has_header_timeouts_but_none_that_cut_a_streaming_chat():
    servers = squash(caddyfile().split("servers {", 1)[1].split("log {", 1)[0])
    assert "timeouts { read_header 10s idle 2m }" in servers
    assert "read_body" not in servers and "write" not in servers


def test_caddy_caps_the_request_body():
    assert "request_body { max_size 64MB }" in squash(caddyfile())


def test_the_refused_log_drops_the_oauth_code_and_state():
    assert "request>uri query { delete code delete state }" in squash(caddyfile())


def test_caddy_strips_the_headers_only_oauth2_proxy_may_set():
    text = caddyfile()
    for field in ("-X-Auth-Request-*", "-X-Forwarded-Access-Token", "-X-Forwarded-User", "-X-Forwarded-Email",
                  "-X-Forwarded-Preferred-Username", "-Authorization"):
        assert f"request_header {field}" in text, field


def test_the_site_policy_runs_only_the_engines_close_tab_script():
    # The engine's sign-in return pages close their tab with one fixed script (EvolveJarvis
    # `CLOSE_TAB_SCRIPT`); the policy allows exactly that text by its hash and no other inline one.
    script = "setTimeout(()=>window.close(),3000)"
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    policy = re.search(r'Content-Security-Policy "([^"]*)"', caddyfile()).group(1)

    assert f"script-src 'self' 'sha256-{digest}';" in policy
    assert "script-src 'self' 'unsafe" not in policy


def test_the_site_does_not_serve_dotfiles():
    site = squash(caddyfile().split("http://:18740", 1)[1])
    assert "file_server { hide {$WEB_SITE}/.* }" in site


def test_both_web_units_cannot_gain_privileges():
    for unit in ("pronis-web.service", "pronis-web-auth.service"):
        assert "NoNewPrivileges=yes" in (ROOT / "machine" / "boot" / "units" / unit).read_text(), unit


def test_oauth2_proxy_trusts_only_loopback_to_set_forwarded_headers():
    unit = (ROOT / "machine" / "boot" / "units" / "pronis-web-auth.service").read_text()
    assert "--trusted-proxy-ip=127.0.0.1/32" in unit


def test_web_env_is_readable_by_its_owner_only(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.run()
    assert (box.cfg / "web.env").stat().st_mode & 0o777 == 0o600
    # a file an earlier release wrote loose is tightened by a run that changes nothing else
    (box.cfg / "web.env").chmod(0o644)
    box.run()
    assert (box.cfg / "web.env").stat().st_mode & 0o777 == 0o600


def build_tree(tmp_path: Path) -> tuple[Path, Path, dict]:
    """A copy of build-webui.sh beside a frontend that is a git repo, with a stub npx that records the VITE_ env it was run with."""
    boot = tmp_path / "machine" / "boot"
    boot.mkdir(parents=True)
    shutil.copy(ROOT / "machine" / "boot" / "build-webui.sh", boot)
    tools = tmp_path / "tools"
    tools.mkdir()
    (boot / "modern-node.sh").write_text(f"#!/bin/sh\necho {tools}\n")
    (boot / "modern-node.sh").chmod(0o755)
    (tmp_path / "out").mkdir()
    seen = tmp_path / "seen"
    (tools / "npx").write_text(f"""#!/bin/sh
echo "$PWD $*" >> {tmp_path / "npx-calls"}
case "$*" in
  *" ci "*) [ ! -e {tmp_path / "offline"} ] || {{ echo "npm error network"; exit 1; }}; mkdir -p node_modules ;;
  *"run build"*)
    env | grep "^VITE_" | sort > {seen}
    env | grep -E "^(TAURI_ENV_PLATFORM|NODE_ENV)=" > {tmp_path / "seen-mode"}
    ls -l /proc/$$/fd >> {tmp_path / "fds"}
    [ ! -e {tmp_path / "hang"} ] || exec sleep 30
    out="$(echo "$*" | sed 's/.*--outDir \\([^ ]*\\).*/\\1/')"
    tar --exclude=node_modules -cf - . | tar -xf - -C "$out"   # the stub's "bundle" is the tree it was run in
    echo '<html>' > "$out/index.html" ;;
esac
exit 0
""")
    (tools / "npx").chmod(0o755)
    (tools / "node").write_text(f'#!/bin/sh\ncat {tmp_path / "nodever"} 2>/dev/null || echo v22.0.0\n')
    (tools / "node").chmod(0o755)
    engine = tmp_path / "EvolveJarvis"
    (engine / "frontend" / "node_modules").mkdir(parents=True)
    (engine / "frontend" / "package-lock.json").write_text("{}")
    (engine / "frontend" / "src").mkdir()
    (engine / "frontend" / "src" / "app.txt").write_text("committed")
    (engine / ".gitignore").write_text("node_modules\n*.local.ts\n")
    (engine / "frontend" / "node_modules" / ".package-lock.json").write_text("{}")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(engine)]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-qm", "x"], check=True)
    env = {**os.environ, "PATH": f"{tools}:/usr/bin:/bin", "XDG_CACHE_HOME": str(tmp_path / "cache")}
    return boot / "build-webui.sh", engine / "frontend", env


def build(tmp_path: Path, script: Path, env: dict, public: bool = True) -> subprocess.CompletedProcess:
    """The site build as web.sh and git_sync run it (public), or the engine's own local one."""
    return subprocess.run(["sh", str(script), str(tmp_path / "out"), "VITE_REMOTE_AGENT=1"],
                          env={**env, "PRONIS_PUBLIC_BUILD": "1"} if public else env,
                          capture_output=True, text=True, timeout=60)


def test_the_site_build_drops_vite_variables_it_was_not_given(tmp_path):
    """A VITE_ variable in the caller's shell would be baked into the public bundle."""
    script, _, env = build_tree(tmp_path)
    out = build(tmp_path, script, {**env, "VITE_OPENJARVIS_API_KEY": "leak", "VITE_SUPABASE_URL": "leak"})
    assert out.returncode == 0, out.stdout + out.stderr
    seen = (tmp_path / "seen").read_text().splitlines()
    assert [l for l in seen if not l.startswith("VITE_BUILD_COMMIT=")] == ["VITE_REMOTE_AGENT=1"]


def head(frontend: Path) -> str:
    return subprocess.run(["git", "-C", str(frontend), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


def test_the_site_build_names_the_engine_commit_it_was_built_from(tmp_path):
    """A visitor rebuilds that commit with the engine's verify-website.sh and compares; only the public build carries it."""
    script, frontend, env = build_tree(tmp_path)
    assert build(tmp_path, script, env).returncode == 0
    assert f"VITE_BUILD_COMMIT={head(frontend)}\n" in (tmp_path / "seen").read_text()
    (tmp_path / "seen").unlink()
    assert build(tmp_path, script, env, public=False).returncode == 0
    assert "VITE_BUILD_COMMIT" not in (tmp_path / "seen").read_text()


def commit_all(frontend: Path, msg: str = "c") -> None:
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(frontend.parent)]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", msg], check=True)


def ci_runs(tmp_path: Path) -> list[str]:
    return [l for l in (tmp_path / "npx-calls").read_text().splitlines() if " ci " in l]


def test_a_public_build_is_the_commit_whatever_the_working_tree_holds(tmp_path):
    """An uncommitted edit and a gitignored file under frontend/ are on no verifier's clone, so they never reach the site; node_modules, dist and files outside frontend/ change nothing."""
    script, frontend, env = build_tree(tmp_path)
    (frontend / "src" / "app.txt").write_text("edited, not committed")
    (frontend / "src" / "secret.local.ts").write_text("export const a = 1")
    (frontend / "extra.txt").write_text("untracked")
    (frontend / "dist").mkdir()
    out = build(tmp_path, script, env)
    assert out.returncode == 0, out.stdout + out.stderr
    site = tmp_path / "out"
    assert (site / "src" / "app.txt").read_text() == "committed"
    assert not (site / "src" / "secret.local.ts").exists() and not (site / "extra.txt").exists()
    assert f"VITE_BUILD_COMMIT={head(frontend)}\n" in (tmp_path / "seen").read_text()


def test_a_public_build_never_touches_the_checkouts_node_modules(tmp_path):
    """The desktop and phone builds and vitest use frontend/node_modules; the site's npm ci works in its own folder."""
    script, frontend, env = build_tree(tmp_path)
    keep = frontend / "node_modules" / "keep.js"
    keep.write_text("x")
    assert build(tmp_path, script, env).returncode == 0
    assert keep.read_text() == "x"
    cwds = {l.split(" ", 1)[0] for l in (tmp_path / "npx-calls").read_text().splitlines()}
    assert cwds and all(not c.startswith(str(frontend.parent)) for c in cwds), cwds


def test_a_commit_outside_frontend_does_not_rebuild_a_frontend_commit_does(tmp_path):
    script, frontend, env = build_tree(tmp_path)
    assert build(tmp_path, script, env).returncode == 0
    first = head(frontend)
    (frontend.parent / "README.md").write_text("outside")
    commit_all(frontend, "outside frontend")
    calls = (tmp_path / "npx-calls").read_text()
    out = build(tmp_path, script, env)
    assert "web UI up to date" in out.stdout and (tmp_path / "npx-calls").read_text() == calls
    assert f"VITE_BUILD_COMMIT={first}\n" in (tmp_path / "seen").read_text(), "build.json keeps naming the commit it was built from"
    (frontend / "src" / "app.txt").write_text("v2")
    commit_all(frontend, "frontend")
    out = build(tmp_path, script, env)
    assert "web UI built" in out.stdout, out.stdout
    assert f"VITE_BUILD_COMMIT={head(frontend)}\n" in (tmp_path / "seen").read_text()
    assert (tmp_path / "out" / "src" / "app.txt").read_text() == "v2"


def test_a_public_build_runs_npm_ci_only_when_the_lockfile_changes_and_needs_no_network_otherwise(tmp_path):
    script, frontend, env = build_tree(tmp_path)
    assert build(tmp_path, script, env).returncode == 0
    assert len(ci_runs(tmp_path)) == 1
    (tmp_path / "offline").write_text("")
    (frontend / "src" / "app.txt").write_text("v2")
    commit_all(frontend)
    out = build(tmp_path, script, env)
    assert out.returncode == 0 and "web UI built" in out.stdout, "unchanged lockfile, no network: still builds"
    assert len(ci_runs(tmp_path)) == 1
    (frontend / "package-lock.json").write_text('{"changed": 1}')
    commit_all(frontend)
    out = build(tmp_path, script, env)
    assert out.returncode != 0 and "web UI build failed" in out.stdout, "a new lockfile needs the network"
    (tmp_path / "offline").unlink()
    assert build(tmp_path, script, env).returncode == 0, "a failed install is retried, not recorded as done"
    assert len(ci_runs(tmp_path)) == 3
    (frontend / "src" / "app.txt").write_text("v3")
    commit_all(frontend)
    assert build(tmp_path, script, env).returncode == 0 and len(ci_runs(tmp_path)) == 3


def git_in(engine: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(engine), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def publish(frontend: Path, tmp_path: Path) -> None:
    """Give the engine an origin and an upstream, as the real checkout has."""
    git_in(frontend.parent, "init", "-q", "--bare", str(tmp_path / "origin.git"))
    git_in(frontend.parent, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git_in(frontend.parent, "push", "-q", "-u", "origin", "HEAD")


def test_a_public_build_is_the_newest_published_commit_not_a_local_one(tmp_path):
    """A visitor clones the public repository: a local commit nobody can fetch is not what the site may name."""
    script, frontend, env = build_tree(tmp_path)
    publish(frontend, tmp_path)
    published = head(frontend)
    (frontend / "src" / "app.txt").write_text("local only")
    commit_all(frontend, "unpushed")
    out = build(tmp_path, script, env)
    assert out.returncode == 0, out.stdout + out.stderr
    assert f"VITE_BUILD_COMMIT={published}\n" in (tmp_path / "seen").read_text()
    assert (tmp_path / "out" / "src" / "app.txt").read_text() == "committed"
    assert "warning" not in out.stdout


def test_a_public_build_without_an_upstream_builds_head_and_warns(tmp_path):
    script, frontend, env = build_tree(tmp_path)
    out = build(tmp_path, script, env)
    assert out.returncode == 0, out.stdout + out.stderr
    assert f"VITE_BUILD_COMMIT={head(frontend)}\n" in (tmp_path / "seen").read_text()
    assert "warning" in out.stdout and "may not find" in out.stdout


def test_a_public_build_drops_the_modes_that_change_the_vite_output(tmp_path):
    """TAURI_ENV_PLATFORM turns the PWA plugin off and NODE_ENV changes the bundle; the verifier's shell has neither."""
    script, _, env = build_tree(tmp_path)
    out = build(tmp_path, script, {**env, "TAURI_ENV_PLATFORM": "linux", "NODE_ENV": "development"})
    assert out.returncode == 0, out.stdout + out.stderr
    assert (tmp_path / "seen-mode").read_text() == ""


def test_a_node_upgrade_reinstalls_node_modules(tmp_path):
    """node_modules holds native builds for the node that installed them."""
    script, frontend, env = build_tree(tmp_path)
    assert build(tmp_path, script, env).returncode == 0
    (frontend / "src" / "app.txt").write_text("v2")
    commit_all(frontend)
    assert build(tmp_path, script, env).returncode == 0 and len(ci_runs(tmp_path)) == 1
    (tmp_path / "nodever").write_text("v24.0.0\n")
    (frontend / "src" / "app.txt").write_text("v3")
    commit_all(frontend)
    assert build(tmp_path, script, env).returncode == 0 and len(ci_runs(tmp_path)) == 2


def test_a_build_waits_a_bounded_time_for_another_one_and_says_so(tmp_path):
    script, _, env = build_tree(tmp_path)
    lock = tmp_path / "cache" / "pronis" / "web-build" / "lock"
    lock.parent.mkdir(parents=True)
    with lock.open("w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        started = time.monotonic()
        out = build(tmp_path, script, {**env, "PRONIS_WEB_BUILD_LOCK_WAIT": "1"})
    assert out.returncode != 0 and "another build holds the lock" in out.stdout, out.stdout + out.stderr
    assert time.monotonic() - started < 10
    assert not (tmp_path / "npx-calls").exists()


def test_what_a_build_starts_does_not_hold_its_lock(tmp_path):
    """A hung npm that outlives a killed build must not keep every later build waiting."""
    script, _, env = build_tree(tmp_path)
    assert build(tmp_path, script, env).returncode == 0
    fds = (tmp_path / "fds").read_text()
    assert fds.strip() and "web-build/lock" not in fds, fds


def test_a_build_that_hangs_is_stopped_at_the_setting_and_fails_visibly(tmp_path):
    script, _, env = build_tree(tmp_path)
    (tmp_path / "hang").write_text("")
    started = time.monotonic()
    out = build(tmp_path, script, {**env, "PRONIS_WEB_BUILD_TIMEOUT": "1"})
    assert out.returncode != 0 and out.stdout.strip().splitlines()[-1] == "web UI build failed", out.stdout
    assert time.monotonic() - started < 20


def test_a_local_build_installs_only_when_node_modules_is_stale(tmp_path):
    """The engine's own page keeps the fast path in the checkout."""
    script, frontend, env = build_tree(tmp_path)
    calls = tmp_path / "npx-calls"
    os.utime(frontend / "package-lock.json", (1, 1))
    assert build(tmp_path, script, env, public=False).returncode == 0
    assert " ci " not in calls.read_text(), "fresh node_modules: no install locally"


def test_the_site_build_refuses_a_vite_key_in_a_frontend_env_file(tmp_path):
    """Vite reads .env, .env.local, .env.<mode> and .env.<mode>.local itself and bakes each VITE_ key into the public site."""
    script, frontend, env = build_tree(tmp_path)
    for name in (".env", ".env.local", ".env.production", ".env.production.local", ".env.staging"):
        for line in ("VITE_SECRET_THING=zq-value", "export VITE_SECRET_THING = zq-value", "  VITE_X="):
            (frontend / name).write_text(f"# a comment\nOTHER=1\n{line}\n")
            commit_all(frontend)
            out = build(tmp_path, script, env)
            assert out.returncode == 2, (name, line)
            assert out.stdout.strip().splitlines()[-1].startswith(f"build-webui: frontend/{name} defines"), out.stdout
            assert f"frontend/{name}" in out.stdout and "VITE_" in out.stdout and "public" in out.stdout, out.stdout
            assert "zq-value" not in out.stdout, "a value is never printed"
            assert not (tmp_path / "seen").exists(), "nothing was built"
        (frontend / name).unlink()
        commit_all(frontend)


def test_a_local_build_proceeds_with_the_same_env_file_the_public_build_refuses(tmp_path):
    """openjarvis-open.sh builds the engine's own page on every box; a developer's frontend/.env is theirs there."""
    script, frontend, env = build_tree(tmp_path)
    (frontend / ".env").write_text("VITE_SECRET_THING=abc\n")
    commit_all(frontend)
    assert build(tmp_path, script, env, public=True).returncode != 0
    out = build(tmp_path, script, env, public=False)
    assert out.returncode == 0, out.stdout + out.stderr


def test_web_sh_runs_the_site_build_as_a_public_one(tmp_path):
    box = Box(tmp_path)
    box.on()
    out, _ = box.run()
    assert "PUBLIC=1" in box.log.read_text()


def test_the_site_build_accepts_env_files_without_vite_keys(tmp_path):
    script, frontend, env = build_tree(tmp_path)
    (frontend / ".env").write_text("# VITE_COMMENTED=1\nNOT_VITE=1\nMY=VITE_IN_A_VALUE\n")
    out = build(tmp_path, script, env)
    assert out.returncode == 0, out.stdout + out.stderr


def door_secret(box: Box) -> str:
    (line,) = [l for l in (box.cfg / "web.env").read_text().splitlines() if l.startswith("PRONIS_WEB_DOOR_SECRET=")]
    return line.split("=", 1)[1]


def test_the_door_secret_is_made_once_kept_across_runs_and_never_on_a_command_line(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.run()
    file = box.cfg / "web" / "door-secret"
    assert re.fullmatch(r"[0-9a-f]{64}", file.read_text().strip()) and file.stat().st_mode & 0o077 == 0
    first = door_secret(box)
    assert first == file.read_text().strip()
    out, calls = box.run()
    assert door_secret(box) == first and file.read_text().strip() == first
    assert first not in out and not [c for c in calls if first in c]
    # a box whose web.env predates the secret gets it, and context restarts to read it
    text = (box.cfg / "web.env").read_text()
    (box.cfg / "web.env").write_text("".join(l + "\n" for l in text.splitlines() if "DOOR" not in l))
    _, calls = box.run()
    assert door_secret(box) == first and "systemctl --user try-restart pronis-context.service" in calls
    # a lost secret file is made again and reaches web.env: Caddy and context change together
    file.unlink()
    box.run()
    assert door_secret(box) == file.read_text().strip() != first


def test_turning_it_off_removes_the_door_secret(tmp_path):
    box = Box(tmp_path)
    box.on()
    box.run()
    box.config(on=False, domain=DOMAIN, google_client_id=CLIENT)
    box.run()
    assert not (box.cfg / "web" / "door-secret").exists() and not (box.cfg / "web.env").exists()


def test_caddy_validates_with_the_door_secret_in_its_environment(tmp_path):
    box = Box(tmp_path)
    box.on()
    _, calls = box.run()
    assert any("caddy-env" in c and "DOOR=[set]" in c for c in calls), calls


def test_caddy_sets_the_door_secret_after_stripping_any_a_visitor_sent():
    text = caddyfile()
    strip, put = "request_header -X-Door-Secret", "request_header X-Door-Secret {env.PRONIS_WEB_DOOR_SECRET}"
    assert strip in text and put in text
    # the secret is read when a request arrives, so it never enters Caddy's saved config
    assert "{$PRONIS_WEB_DOOR_SECRET}" not in text
    assert text.index(strip) < text.index(put) < text.index("reverse_proxy 127.0.0.1:18718")


def test_hsts_covers_subdomains_and_asks_for_no_preload():
    assert 'Strict-Transport-Security "max-age=31536000; includeSubDomains"' in caddyfile()


def test_sign_out_is_refused_unless_it_comes_from_the_site_itself():
    text = squash(caddyfile())
    assert ("@foreign_signout expression `{path} == '/oauth2/sign_out' && {header.Sec-Fetch-Site} != 'same-origin' && "
            "!({header.Sec-Fetch-Site} == '' && {header.Origin} == 'https://{$WEB_DOMAIN}')`") in text
    assert text.index("respond @foreign_signout 403") < text.index("reverse_proxy 127.0.0.1:18718")
    # past the log_skip, so a refused sign-out leaves no line in the refused log
    assert text.index("abort @proxy_internal log_skip @foreign_signout") < text.index("respond @foreign_signout 403")


def test_the_session_cookie_lasts_a_day_and_is_never_refreshed():
    unit = (ROOT / "machine" / "boot" / "units" / "pronis-web-auth.service").read_text()
    assert "--cookie-expire=24h" in unit
    # Google gives a refresh token only at first consent, and the Sharing list is checked on every request
    assert "--cookie-refresh" not in unit


# Options checked on 2026-12-19 with `systemd-run --user` and the real binaries, by what they refuse (not by exit
# status): each is enforced by seccomp or the no-new-privs bit, which the user manager applies. ProtectSystem,
# ProtectHome, PrivateTmp, ProtectKernel*, ProtectControlGroups and PrivateUsers exit 0 there too but changed nothing
# (same mount namespace, writes into $HOME and /tmp still worked: the Ubuntu user manager cannot make a namespace), so
# they are not set: what no box can show working would take the site down on a box where it does apply.
SANDBOX = ("NoNewPrivileges=yes", "RestrictNamespaces=yes", "LockPersonality=yes", "RestrictSUIDSGID=yes",
           "SystemCallArchitectures=native", "RestrictRealtime=yes", "MemoryDenyWriteExecute=yes")
FAMILIES = {"pronis-web.service": "AF_UNIX AF_INET AF_INET6 AF_NETLINK", "pronis-web-auth.service": "AF_UNIX AF_INET AF_INET6 AF_NETLINK",
            "pronis-web-lists.service": "AF_UNIX AF_INET AF_INET6 AF_NETLINK", "pronis-web-emails.service": "AF_UNIX"}


def test_every_web_unit_carries_the_sandbox_options_checked_under_the_user_manager():
    assert len(FAMILIES) == len(list((ROOT / "machine" / "boot" / "units").glob("pronis-web*.service")))
    for name, families in FAMILIES.items():
        lines = (ROOT / "machine" / "boot" / "units" / name).read_text().splitlines()
        for option in SANDBOX:
            assert option in lines, (name, option)
        assert f"RestrictAddressFamilies={families}" in lines, name


def test_a_failed_sign_in_watcher_is_started_again_by_the_service_it_triggers():
    # systemd has no Restart= for a path unit: one that failed stayed down, and a removed login kept its access.
    # Tried on 2026-12-28 with copies of both units: the watcher came back once what blocked it was gone.
    units = ROOT / "machine" / "boot" / "units"
    assert "OnFailure=pronis-web-emails.service" in (units / "pronis-web-emails.path").read_text().splitlines()
    service = (units / "pronis-web-emails.service").read_text().splitlines()
    rearm, = [line for line in service if line.startswith("ExecStartPost=")]
    assert "systemctl --user start pronis-web-emails.path && systemctl --user is-active --quiet pronis-web-emails.path" in rearm
    assert "Restart=on-failure" in service and "RestartSec=60" in service


def test_no_web_unit_sets_an_option_that_only_looks_like_it_worked():
    for unit in (ROOT / "machine" / "boot" / "units").glob("pronis-web*.service"):
        text = unit.read_text()
        for option in ("ProtectSystem", "ProtectHome", "PrivateTmp", "ProtectKernel", "ProtectControlGroups", "PrivateUsers"):
            assert f"\n{option}" not in text, (unit.name, option)


def test_the_www_name_redirects_to_the_site_with_the_real_caddy(tmp_path):
    # A friend types www.<domain>: it must reach the site, not a certificate error or a refused name.
    caddy = Path.home() / ".local/share/pronis/web/bin/caddy"
    if not caddy.exists():
        pytest.skip("no built Caddy on this box")
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "blocklist.caddy").write_text("@drop remote_ip 192.0.2.0/24\nabort @drop\n")
    (conf / "refuse-geo.caddy").write_text("")
    env = {**os.environ, "WEB_DOMAIN": "example.org", "WEB_SITE": str(tmp_path), "WEB_CONF": str(conf),
           "WEB_STATE": str(tmp_path), "WEB_RATE_BURST": "30", "WEB_RATE_PER_MINUTE": "120",
           "XDG_RUNTIME_DIR": str(tmp_path), "DOOR": "x"}
    caddyfile = Path(__file__).parent / "web" / "Caddyfile"
    done = subprocess.run([str(caddy), "adapt", "--config", str(caddyfile)], env=env, capture_output=True, text=True, timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    routes = [r for s in json.loads(done.stdout)["apps"]["http"]["servers"].values() for r in s.get("routes", [])]
    assert routes
    www = [r for r in routes if any("www.example.org" in m.get("host", []) for m in r.get("match", []))]
    assert www, "no site for www.example.org"
    flat = json.dumps(www, separators=(",", ":"))
    assert '"Location":["https://example.org{http.request.uri}"]' in flat
    assert '"status_code":301' in flat
    assert "reverse_proxy" not in flat
    assert "192.0.2.0/24" in flat, "the www site skips the blocklist"
    assert '"Server":null' in flat or '"delete":["Server"]' in flat


def test_the_app_listener_serves_a_site_kept_under_a_dot_folder_with_the_real_caddy(tmp_path):
    # Setup builds the site into ~/.local/share/...: a dot in a parent folder must not hide the pages.
    caddy = Path.home() / ".local/share/pronis/web/bin/caddy"
    if not caddy.exists():
        pytest.skip("no built Caddy on this box")
    site = tmp_path / ".local" / "site"
    site.mkdir(parents=True)
    (site / "index.html").write_text("<p>app</p>")
    (site / ".built-from").write_text("stamp")
    text = (Path(__file__).parent / "web" / "Caddyfile").read_text()
    block = text[text.index("http://:18740 {"):]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    config = tmp_path / "Caddyfile"
    config.write_text("{\n\tadmin off\n}\n" + block.replace("http://:18740", f"http://:{port}", 1))
    env = {**os.environ, "WEB_SITE": str(site), "XDG_DATA_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    server = subprocess.Popen([str(caddy), "run", "--adapter", "caddyfile", "--config", str(config)], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def get(path):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, b""
        deadline = time.monotonic() + 10
        while True:
            try:
                status = get("/")
                break
            except OSError:
                assert time.monotonic() < deadline, "caddy did not start"
                time.sleep(0.05)
        assert status == (200, b"<p>app</p>")
        assert get("/chat")[0] == 200  # an app route serves index.html
        assert get("/.built-from")[0] == 404
    finally:
        server.terminate()
        server.wait(timeout=10)


@contextlib.contextmanager
def _web_auth_proxy():
    """The installed oauth2-proxy binary, started with the unit's own ExecStart flags on a free port."""
    binary = Path.home() / ".local" / "share" / "pronis" / "web" / "bin" / "oauth2-proxy"
    if not binary.exists():
        pytest.skip("oauth2-proxy is not installed on this box")
    unit = (ROOT / "machine" / "boot" / "units" / "pronis-web-auth.service").read_text()
    lines = unit.split("ExecStart=", 1)[1].splitlines()
    command = lines[: next(i for i, line in enumerate(lines) if not line.endswith("\\")) + 1]
    flags = [f for f in " ".join(command).split() if f.startswith("--")]
    with tempfile.TemporaryDirectory() as home:
        web = Path(home, ".config", "pronis", "web")
        web.mkdir(parents=True)
        (web / "google-client-secret").write_text("secret")
        (web / "cookie-secret").write_text("0123456789abcdef0123456789abcdef")
        (web / "authenticated-emails").write_text("test-harness@hai.invalid\n")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        argv = [str(binary)] + [
            f"--http-address=127.0.0.1:{port}" if f.startswith("--http-address=") else
            f.replace("%h", home).replace("${WEB_GOOGLE_CLIENT_ID}", "id.apps.googleusercontent.com")
             .replace("${WEB_DOMAIN}", "example.org") for f in flags]
        proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 10
            while True:
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=1).close()
                    break
                except OSError:
                    assert proc.poll() is None and time.monotonic() < deadline, proc.stderr.read() if proc.poll() is not None else "oauth2-proxy did not start"
                    time.sleep(0.1)
            yield port
        finally:
            proc.terminate()
            proc.wait(5)


def _sign_in_start(port, path="/oauth2/start?rd=%2F", cookies=()):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", path, headers={"Cookie": "; ".join(cookies)} if cookies else {})
    resp = conn.getresponse()
    set_cookies = [c for c in resp.headers.get_all("Set-Cookie") or [] if "csrf" in c]
    conn.close()
    assert resp.status == 302, (path, resp.status)
    return set_cookies


def test_a_second_sign_in_start_does_not_void_the_first():
    """Each sign-in start (the welcome page's button, pressed in two tabs) sets a CSRF cookie; with one shared cookie
    the later start replaced the earlier one, and Google's return to the first failed as "CSRF token mismatch"
    (a friend's sign-in, 2026-12-22). Run against the installed oauth2-proxy binary."""
    with _web_auth_proxy() as port:
        names = [c.split("=", 1)[0] for _tab in range(2) for c in _sign_in_start(port)]
    assert len(names) == 2 and names[0] != names[1], names


def test_sign_in_starts_keep_a_bounded_number_of_csrf_cookies():
    """Each sign-in start adds a CSRF cookie; a browser left retrying piles them up until the request
    headers grow too large (431), so the proxy drops the oldest past a limit."""
    unit = (ROOT / "machine" / "boot" / "units" / "pronis-web-auth.service").read_text()
    limit = int(re.search(r"--cookie-csrf-per-request-limit=(\d+)", unit).group(1))
    jar = {}
    with _web_auth_proxy() as port:
        for _ in range(limit + 6):
            for c in _sign_in_start(port, cookies=[f"{k}={v}" for k, v in jar.items()]):
                name, value = c.split(";", 1)[0].split("=", 1)
                if value and "max-age=0" not in c.lower() and "1970" not in c:
                    jar[name] = value
                else:
                    jar.pop(name, None)
    assert len(jar) == limit + 1, sorted(jar)  # the limit prunes old ones, then the new start adds its own


def test_a_stranger_gets_the_welcome_page_and_a_refused_sign_in_a_plain_answer_with_the_real_oauth2_proxy(tmp_path):
    # The unit's own page flags, run on the real binary: a visitor who is not signed in sees what the site is and a
    # button, and a sign-in Google turns down gets the site's own words; neither names oauth2-proxy or its version,
    # loads anything from another host, or carries a script the site's CSP would refuse.
    proxy = Path.home() / ".local/share/pronis/web/bin/oauth2-proxy"
    if not proxy.exists():
        pytest.skip("no oauth2-proxy on this box")
    unit = (ROOT / "machine" / "boot" / "units" / "pronis-web-auth.service").read_text()
    page_flags = [
        line.strip().rstrip("\\").strip()
            .replace("%h/.local/share/pronis/root", str(ROOT)).replace("${WEB_DOMAIN}", "example.org")
        for line in unit.splitlines()
        if line.strip().startswith(("--custom-templates-dir=", "--skip-provider-button=", "--banner=", "--footer="))
    ]
    assert any(f.startswith("--custom-templates-dir=") for f in page_flags), page_flags
    (tmp_path / "emails").write_text("friend@example.org\n")
    (tmp_path / "secret").write_text("x" * 32)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = subprocess.Popen(
        [str(proxy), "--provider=google", "--client-id=test.apps.googleusercontent.com",
         f"--client-secret-file={tmp_path / 'secret'}", f"--cookie-secret-file={tmp_path / 'secret'}",
         f"--authenticated-emails-file={tmp_path / 'emails'}", f"--http-address=127.0.0.1:{port}",
         "--redirect-url=https://example.org/oauth2/callback", "--upstream=http://127.0.0.1:9/", *page_flags],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        def get(path):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2) as r:
                    return r.status, r.read().decode()
            except urllib.error.HTTPError as e:
                return e.code, e.read().decode()
        deadline = time.monotonic() + 10
        while True:
            try:
                status, welcome = get("/chat")
                break
            except (urllib.error.URLError, ConnectionError):
                assert time.monotonic() < deadline, "oauth2-proxy did not start"
                time.sleep(0.1)
        assert status == 403
        assert re.search(r"\bexample\.org\b", welcome) and "Sign in with Google" in welcome
        assert 'action="/oauth2/start"' in welcome and 'name="rd" value="/chat"' in welcome
        status, refused = get("/oauth2/callback?error=access_denied")
        assert status == 403
        assert "invite list" in refused and 'href="/oauth2/sign_out?rd=/"' in refused
        _, signin = get("/oauth2/sign_in?rd=https://evil.example")
        assert 'name="rd" value="/"' in signin
        class NoFollow(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *args):
                return None
        try:
            urllib.request.build_opener(NoFollow).open(urllib.request.Request(
                f"http://127.0.0.1:{port}/oauth2/sign_out?rd=/", headers={"Cookie": "_oauth2_proxy=stale"}), timeout=2)
            raise AssertionError("sign_out did not redirect")
        except urllib.error.HTTPError as e:
            assert e.code == 302 and e.headers["Location"] == "/"
            assert "Max-Age=0" in e.headers.get("Set-Cookie", "") or "Expires=" in e.headers.get("Set-Cookie", "")
        status, broken = get("/oauth2/callback?code=a&state=b")
        assert status == 500 and "Something went wrong" in broken and "Oops" not in broken
        for page in (welcome, refused, signin, broken):
            assert "OAuth2 Proxy" not in page and "oauth2-proxy" not in page.lower()
            assert "<script" not in page and "<link" not in page
            assert "http://" not in page and "https://" not in page
            assert '<meta name="viewport"' in page
    finally:
        server.terminate()
        server.wait(timeout=5)


def test_a_commit_without_the_frontend_fails_with_a_reason(tmp_path):
    """git_sync shows the last stdout line; git's own error goes to stderr and left it empty."""
    script, frontend, env = build_tree(tmp_path)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C", str(frontend.parent)]
    subprocess.run([*git, "rm", "-rq", "--cached", "frontend"], check=True)
    subprocess.run([*git, "commit", "-qm", "no frontend"], check=True)
    out = build(tmp_path, script, env)
    assert out.returncode != 0 and "has no frontend/" in out.stdout.strip().splitlines()[-1], out.stdout


def test_the_build_limits_fit_inside_git_syncs_cap():
    """git_sync kills the build at 900 s: the lock wait plus both bounded steps (each at most limit + 10 s kill) must end first."""
    text = (ROOT / "machine" / "boot" / "build-webui.sh").read_text()
    limit = int(re.search(r'PRONIS_WEB_BUILD_TIMEOUT:-(\d+)', text).group(1))
    wait = int(re.search(r'PRONIS_WEB_BUILD_LOCK_WAIT:-(\d+)', text).group(1))
    assert wait + 2 * (limit + 10) < 900


def test_the_site_lets_its_consent_form_send_the_browser_back_to_the_app():
    # Browsers apply form-action to the redirect after a form post: /app/link's Allow ends at the app (D.212).
    policy = re.search(r'Content-Security-Policy "([^"]*)"', caddyfile()).group(1)
    form = re.search(r"form-action ([^;]*);", policy).group(1).split()
    assert form == ["'self'", "https://accounts.google.com", "http://127.0.0.1:*", "pronis:"]


def test_oauth2_proxy_sends_the_link_page_to_context():
    unit = (ROOT / "machine" / "boot" / "units" / "pronis-web-auth.service").read_text()
    assert "--upstream=http://127.0.0.1:18717/app/link \\" in unit
    assert "--upstream=http://127.0.0.1:18717/app/ " not in unit and "/app/token" not in unit


class _Upstream:
    """A loopback HTTP server that records each request's method, path and headers and answers 200."""

    def __init__(self, name: str):
        import http.server
        import threading

        seen = self.seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def _any(self):
                length = int(self.headers.get("Content-Length") or 0)
                self.rfile.read(length)
                seen.append((self.command, self.path, {k.lower(): v for k, v in self.headers.items()}))
                body = name.encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = do_DELETE = do_OPTIONS = _any

            def log_message(self, *args):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_the_apps_token_goes_straight_to_context_and_nothing_else_does_with_the_real_caddy(tmp_path):
    # The real Caddyfile's site block on plain HTTP, its two upstreams replaced by recorders (never the live ones).
    caddy = Path.home() / ".local/share/pronis/web/bin/caddy"
    if not caddy.exists():
        pytest.skip("no built Caddy on this box")
    text = (Path(__file__).parent / "web" / "Caddyfile").read_text()
    snippet = text[text.index("(device_to_context) {"):text.index("\n{$WEB_DOMAIN}:18443 {")]
    site = text[text.index("\n{$WEB_DOMAIN}:18443 {"):text.index("\n# A friend who types www.")]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    context, proxy = _Upstream("context"), _Upstream("proxy")
    site = site.replace("{$WEB_DOMAIN}:18443 {", f"http://127.0.0.1:{port} {{", 1).replace("127.0.0.1:18718", f"127.0.0.1:{proxy.port}")
    snippet = snippet.replace("127.0.0.1:18717", f"127.0.0.1:{context.port}")
    assert "18717" not in site and "18718" not in site + snippet
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "blocklist.caddy").write_text("")
    (conf / "refuse-geo.caddy").write_text("")
    config = tmp_path / "Caddyfile"
    config.write_text("{\n\tadmin off\n\tauto_https off\n}\n" + snippet + site)
    env = {**os.environ, "WEB_DOMAIN": "example.org", "WEB_CONF": str(conf), "WEB_STATE": str(tmp_path),
           "WEB_RATE_BURST": "1000", "WEB_RATE_PER_MINUTE": "1000", "PRONIS_WEB_DOOR_SECRET": "door-secret-for-test",
           "XDG_DATA_HOME": str(tmp_path), "XDG_CONFIG_HOME": str(tmp_path)}
    server = subprocess.Popen([str(caddy), "run", "--adapter", "caddyfile", "--config", str(config)], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    token = "pdt_" + "A" * 43

    def call(method, path, headers=None, body=None):
        context.seen.clear()
        proxy.seen.clear()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            sent = body if body is not None else (b"{}" if method == "POST" else None)
            conn.request(method, path, body=sent, headers=headers or {})
            response = conn.getresponse()
            body = response.read().decode()
        finally:
            conn.close()
        return response.status, body

    try:
        deadline = time.monotonic() + 10
        while True:
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                assert server.poll() is None, server.stderr.read()
                assert time.monotonic() < deadline, "caddy did not start"
                time.sleep(0.05)

        # a token on a door route reaches context with the token and the secret, and no identity a visitor set
        status, body = call("POST", "/v1/chat/completions", {"Authorization": f"Bearer {token}", "X-Forwarded-Email": "x@example.org",
                                                             "X-Door-Secret": "forged", "Tailscale-User-Login": "x@example.org"})
        assert (status, body) == (200, "context") and not proxy.seen
        (_, path, seen), = context.seen
        assert path == "/v1/chat/completions" and seen["authorization"] == f"Bearer {token}"
        assert seen["x-door-secret"] == "door-secret-for-test"
        assert "x-forwarded-email" not in seen and "tailscale-user-login" not in seen
        # /owner too: the app asks it of every door, and context answers a device 404 (not the owner)
        for path in ("/agent/v1/chat", "/agent", "/v1/models", "/mcp", "/queue", "/reviews", "/reviews/owner", "/owner"):
            assert call("GET", path, {"Authorization": f"Bearer {token}"}) == (200, "context"), path

        # the exchange, a sign-out and the app's preflights reach context with no sign-in
        assert call("POST", "/app/token") == (200, "context")
        # the exchange needs no sign-in, so Caddy caps its body before context reads it
        assert call("POST", "/app/token", body=b"x" * 5000)[0] == 413
        assert not context.seen
        assert call("DELETE", "/app/token", {"Authorization": f"Bearer {token}"}) == (200, "context")
        for origin in ("http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"):
            assert call("OPTIONS", "/agent/v1/chat", {"Origin": origin}) == (200, "context"), origin
            assert call("OPTIONS", "/owner", {"Origin": origin}) == (200, "context"), origin
            assert call("OPTIONS", "/app/token", {"Origin": origin}) == (200, "context"), origin
            # the app with no key yet (or a cleared one) must read context's 401 to start a sign-in:
            # oauth2-proxy's sign-in page carries no CORS header, so the app's fetch would throw
            assert call("GET", "/agent/health", {"Origin": origin, "X-Forwarded-Email": "x@example.org"}) == (200, "context"), origin
            (_, _, seen), = context.seen
            assert "x-forwarded-email" not in seen and seen["x-door-secret"] == "door-secret-for-test"

        # everything else goes through the sign-in, with the visitor's Authorization removed
        for method, path, headers in (
            ("GET", "/v1/models", {"Authorization": "Bearer pdt_short"}),
            ("GET", "/v1/models", {"Authorization": f"Bearer {token}x"}),
            ("GET", "/v1/models", {"Authorization": f"Basic {token}"}),
            ("GET", "/updates/x.apk", {"Authorization": f"Bearer {token}"}),
            ("GET", "/as/key/v1/models", {"Authorization": f"Bearer {token}"}),
            ("GET", "/app/token", {}),
            ("GET", "/app/link?challenge=c", {}),
            ("OPTIONS", "/agent/v1/chat", {"Origin": "https://evil.example"}),
            ("GET", "/agent/health", {"Origin": "https://evil.example"}),
            ("GET", "/", {"Origin": "tauri://localhost"}),
            ("GET", "/app/link?challenge=c", {"Origin": "tauri://localhost"}),
            ("GET", "/", {}),
        ):
            assert call(method, path, headers) == (200, "proxy"), (method, path, headers)
            assert not context.seen
            (_, _, seen), = proxy.seen
            assert "authorization" not in seen, (method, path)

        # a scanner's path is still answered by Caddy itself, token or not
        assert call("GET", "/.env", {"Authorization": f"Bearer {token}"})[0] == 404
        assert not context.seen and not proxy.seen
    finally:
        server.terminate()
        server.wait(timeout=10)
        context.close()
        proxy.close()
