"""machine/install/web.sh: the browser site's setup step (D.209), run under dash with stubbed
systemctl, curl and site build, so it never touches the box's units or the network."""

from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import tarfile
from pathlib import Path

WEB_SH = Path(__file__).parent / "web.sh"
DOMAIN = "ai.example.org"
CLIENT = "123-abc.apps.googleusercontent.com"


def tarball(member: str) -> bytes:
    data = b"#!/bin/sh\necho fake\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        info = tarfile.TarInfo(member)
        info.size, info.mode = len(data), 0o755
        tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class Box:
    """A home with a config folder, stub commands that log their calls, and a fake root."""

    def __init__(self, tmp: Path) -> None:
        self.tmp, self.cfg, self.share = tmp, tmp / "cfg", tmp / "share"
        self.log = tmp / "calls"
        self.cfg.mkdir()
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        self.caddy = tarball("caddy")
        self.proxy = tarball("oauth2-proxy-v7.15.6.linux-amd64/oauth2-proxy")
        (tmp / "caddy.tgz").write_bytes(self.caddy)
        (tmp / "proxy.tgz").write_bytes(self.proxy)
        stubs = {
            "systemctl": f'echo "systemctl $*" >> {self.log}',
            # The last argument is the URL; -o names the file.
            "curl": f'''out=""; url=""; while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2;; *) url="$1"; shift;; esac; done
echo "curl $url" >> {self.log}
case "$url" in *caddy*) cp {tmp}/caddy.tgz "$out";; *) cp {tmp}/proxy.tgz "$out";; esac''',
        }
        for name, body in stubs.items():
            (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
            (bin_dir / name).chmod(0o755)
        self.root = tmp / "root"
        (self.root / "machine" / "boot").mkdir(parents=True)
        build = self.root / "machine" / "boot" / "build-webui.sh"
        build.write_text(f'echo "build $*" >> {self.log}\nmkdir -p "$1" && touch "$1/index.html"\n')
        self.path = f"{bin_dir}:/usr/bin:/bin"

    def config(self, **web) -> None:
        (self.cfg / "web.json").write_text(json.dumps(web))

    def secret(self, value: str = "s") -> None:
        (self.cfg / "web").mkdir(exist_ok=True)
        (self.cfg / "web" / "google-client-secret").write_text(value)

    def client_file(self, body) -> None:
        (self.cfg / "web").mkdir(exist_ok=True)
        f = self.cfg / "web" / "google-client.json"
        f.write_text(body if isinstance(body, str) else json.dumps(body))
        f.chmod(0o600)

    def run(self, pins: bool = True) -> tuple[str, list[str]]:
        sums = (
            f'CADDY_SHA256={hashlib.sha256(self.caddy).hexdigest()}\n'
            f'OAUTH2_PROXY_SHA256={hashlib.sha256(self.proxy).hexdigest()}\n'
        ) if pins else ""
        script = f"""set -eu
DRY=0; INCOMPLETE=""; ROOT={self.root}; CFG={self.cfg}; SHARE={self.share}
note() {{ echo "   $*"; }}
fail() {{ echo "FAIL $*"; exit 1; }}
run() {{ sh -c "$1" || fail "command failed: $1"; }}
. {WEB_SH}
{sums}web_resolve
web_install
echo "INCOMPLETE=[$INCOMPLETE]"
"""
        self.log.unlink(missing_ok=True)
        out = subprocess.run(["dash", "-c", script], env={**os.environ, "PATH": self.path},
                             capture_output=True, text=True, timeout=30)  # fmt: skip
        assert out.returncode == 0, out.stdout + out.stderr
        calls = self.log.read_text().splitlines() if self.log.exists() else []
        return out.stdout, calls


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


def test_on_installs_pinned_binaries_builds_the_site_and_starts_both_units(tmp_path):
    box = Box(tmp_path)
    box.secret()
    box.config(on=True, domain=DOMAIN, google_client_id=CLIENT)
    out, calls = box.run()
    assert "INCOMPLETE=[]" in out, out
    assert (box.share / "web" / "bin" / "caddy").stat().st_mode & 0o111
    assert (box.share / "web" / "bin" / "oauth2-proxy").stat().st_mode & 0o111
    secret = box.cfg / "web" / "cookie-secret"
    assert len(secret.read_text()) == 32 and secret.stat().st_mode & 0o077 == 0
    env = (box.cfg / "web.env").read_text().splitlines()
    assert env == [
        "PRONIS_WEB_PORT=18717",
        f"PRONIS_WEB_ORIGIN=https://{DOMAIN}",
        f"WEB_DOMAIN={DOMAIN}",
        f"WEB_SITE={box.share}/web/site",
        f"WEB_GOOGLE_CLIENT_ID={CLIENT}",
    ]
    assert f"build {box.share}/web/site VITE_REMOTE_AGENT=1 VITE_API_URL=https://{DOMAIN}/agent" in calls
    assert "systemctl --user try-restart pronis-context.service" in calls
    assert any(c.startswith("systemctl --user enable pronis-web-auth.service pronis-web.service") for c in calls)

    # A second run with nothing changed downloads nothing and leaves context running.
    kept = secret.read_text()
    _, again = box.run()
    assert not [c for c in again if c.startswith("curl")]
    assert "systemctl --user try-restart pronis-context.service" not in again
    assert "systemctl --user enable --now pronis-web-auth.service pronis-web.service" in again
    assert secret.read_text() == kept
    assert "systemctl --user restart pronis-web-auth.service" not in again

    # A new Google client secret (saved in the Sharing panel) restarts only oauth2-proxy.
    box.secret("another-secret")
    _, changed = box.run()
    assert "systemctl --user restart pronis-web-auth.service" in changed
    assert "systemctl --user try-restart pronis-context.service" not in changed
    _, settled = box.run()
    assert "systemctl --user restart pronis-web-auth.service" not in settled


def test_a_download_whose_checksum_differs_installs_nothing(tmp_path):
    box = Box(tmp_path)
    box.secret()
    box.config(on=True, domain=DOMAIN, google_client_id=CLIENT)
    out, calls = box.run(pins=False)  # the real pins, against the stub's fake tarballs
    assert "nothing installed" in out and "Caddy did not install" in out
    assert not (box.share / "web" / "bin" / "caddy").exists()
    assert not (box.cfg / "web.env").exists()
    assert not [c for c in calls if c.startswith("systemctl")]


def test_turning_it_off_stops_the_units_and_closes_contexts_port(tmp_path):
    box = Box(tmp_path)
    box.secret()
    box.config(on=True, domain=DOMAIN, google_client_id=CLIENT)
    box.run()
    box.config(on=False, domain=DOMAIN, google_client_id=CLIENT)
    _, calls = box.run()
    assert calls == [
        "systemctl --user disable --now pronis-web.service pronis-web-auth.service",
        "systemctl --user try-restart pronis-context.service",
    ]
    assert not (box.cfg / "web.env").exists()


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
