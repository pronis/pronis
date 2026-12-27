"""machine/install/web_lists.py: the blocklist, the country filter and the sign-in list of the browser site.

The Caddy-backed test at the bottom runs only when PRONIS_TEST_CADDY names a Caddy built the way
web.sh builds it (and PRONIS_TEST_DBIP a DB-IP country file for the country part): it holds the
refused-request log's contract against the real binary. web.sh's own tests are in test_web_sh.py."""

from __future__ import annotations

import contextlib
import gzip
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import web_lists as wl  # noqa: E402

CADDYFILE = Path(__file__).parent / "web" / "Caddyfile"
# The head and a few lines of a real drop.txt, 2026-12-19; the rest is the same shape.
DROP_HEAD = """; Spamhaus DROP List 2026/12/19 - (c) 2026 The Spamhaus Project SLU
; https://www.spamhaus.org/drop/ - 2026-12-19 06:03 UTC
1.10.16.0/20 ; SBL256894
2.56.192.0/22 ; SBL459831
5.134.128.0/19 ; SBL615890
"""
DROP_V6 = "; Spamhaus IPv6 DROP List 2026/12/19\n2001:678:254::/48 ; SBL697648\n2a0b:7280::/29 ; SBL580324\n"
MMDB = b"\0" * 50 + wl.MMDB_MARKER + b"\0" * 50


def say(*_):
    pass


def feeds(tmp: Path, extra: int = 250) -> None:
    body = DROP_HEAD + "".join(f"{20 + i // 250}.{i % 250}.0.0/16 ; SBL{300000 + i}\n" for i in range(extra))
    (tmp / "drop.txt").write_text(body)
    (tmp / "dropv6.txt").write_text(DROP_V6)
    for month in ("2026-11", "2026-12"):
        (tmp / f"db-{month}.mmdb.gz").write_bytes(gzip.compress(MMDB))


@pytest.fixture
def served(tmp_path, monkeypatch):
    src = tmp_path / "feeds"
    src.mkdir()
    feeds(src)
    monkeypatch.setattr(wl, "DROP_URLS", (f"file://{src}/drop.txt", f"file://{src}/dropv6.txt"))
    monkeypatch.setattr(wl, "DBIP_URL", f"file://{src}/db-{{ym}}.mmdb.gz")
    conf = tmp_path / "conf"
    return src, conf


def test_parse_drop_reads_the_real_file_shape_and_skips_what_it_cannot():
    got = wl.parse_drop(DROP_HEAD + DROP_V6 + "1.2.3.4/20 ; host bits set\nnot a network ; SBL1\n\n")
    assert got == ["1.10.16.0/20", "2.56.192.0/22", "5.134.128.0/19", "2001:678:254::/48", "2a0b:7280::/29"]


def test_the_blocklist_is_one_matcher_and_an_empty_one_is_a_comment():
    snippet = wl.blocklist_snippet(["5.134.128.0/19", "1.10.16.0/20", "1.10.16.0/20"])
    assert snippet == (
        "@blocklisted client_ip \\\n\t1.10.16.0/20 \\\n\t5.134.128.0/19\n"
        "log_append @blocklisted <reason blocklist\nabort @blocklisted\n"
    )
    assert wl.blocklist_snippet([]).startswith("#") and "client_ip" not in wl.blocklist_snippet([])


def test_countries_are_absent_a_list_of_codes_or_an_error(tmp_path):
    def read(raw):
        if raw is not None:
            (tmp_path / "web.json").write_text(json.dumps(raw))
        return wl.read_countries(tmp_path)

    assert read(None) == []  # no file
    assert read({"on": True}) == []
    assert read({"countries": ["NL", "BE", "BE"]}) == ["BE", "NL"]
    for wrong in ([], "BE", ["be"], ["BEL"], [1], None):
        with pytest.raises(SystemExit, match="two-letter"):
            read({"countries": wrong})


def test_refresh_writes_both_snippets_and_the_database_when_countries_are_set(served, tmp_path):
    src, conf = served
    config = tmp_path / "config"
    config.mkdir()
    (config / "web.json").write_text('{"countries": ["BE"]}')
    assert wl.refresh(conf, config, date(2026, 12, 19), say) is True
    assert "allow_countries BE" in (conf / "refuse-geo.caddy").read_text()
    assert (conf / "blocklist.caddy").read_text().count("/") == 250 + 3 + 2
    assert (conf / "dbip-country.month").read_text() == "2026-12\n"
    assert wl.refresh(conf, config, date(2026, 12, 19), say) is False  # nothing new, nothing rewritten


def test_a_blocklist_that_fails_or_comes_back_short_keeps_the_list_in_place(served, tmp_path):
    src, conf = served
    wl.refresh(conf, tmp_path, date(2026, 12, 19), say)
    kept = (conf / "blocklist.caddy").read_text()
    (src / "dropv6.txt").unlink()  # one of two files missing: the half list is never written
    assert wl.refresh_blocklist(conf, say) is False
    (src / "dropv6.txt").write_text(DROP_V6)
    (src / "drop.txt").write_text(DROP_HEAD)  # a 200-answer holding a handful of lines
    assert wl.refresh_blocklist(conf, say) is False
    assert (conf / "blocklist.caddy").read_text() == kept


def test_the_database_falls_back_a_month_and_keeps_what_it_has(served, tmp_path):
    src, conf = served
    (src / "db-2026-12.mmdb.gz").unlink()  # DB-IP publishes the new month a day or two late
    assert wl.refresh_database(conf, date(2026, 12, 1), say) is True
    assert (conf / "dbip-country.month").read_text() == "2026-11\n"
    (src / "db-2026-12.mmdb.gz").write_bytes(gzip.compress(MMDB + b"new"))
    assert wl.refresh_database(conf, date(2026, 12, 2), say) is True  # the new month replaces it
    assert (conf / "dbip-country.month").read_text() == "2026-12\n"
    (src / "db-2027-01.mmdb.gz").write_bytes(b"not gzip")
    messages = []
    assert wl.refresh_database(conf, date(2027, 1, 3), messages.append) is False
    assert (conf / "dbip-country.mmdb").read_bytes().endswith(b"new") and messages


def test_a_database_that_is_not_an_mmdb_file_is_never_installed(served):
    src, conf = served
    (src / "db-2026-12.mmdb.gz").write_bytes(gzip.compress(b"<html>rate limited</html>"))
    (src / "db-2026-11.mmdb.gz").write_bytes(gzip.compress(b"<html>rate limited</html>"))
    assert wl.refresh_database(conf, date(2026, 12, 19), say) is False
    assert not (conf / "dbip-country.mmdb").exists()


def test_countries_without_a_database_stop_setup_instead_of_opening_the_door(served, tmp_path):
    src, conf = served
    (src / "db-2026-12.mmdb.gz").unlink()
    (src / "db-2026-11.mmdb.gz").unlink()
    config = tmp_path / "config"
    config.mkdir()
    (config / "web.json").write_text('{"countries": ["BE"]}')
    with pytest.raises(SystemExit, match="country filter cannot start"):
        wl.refresh(conf, config, date(2026, 12, 19), say)


def test_the_sign_in_list_is_the_guests_lowercased_and_a_broken_file_is_empty(tmp_path):
    f = tmp_path / "sharing.json"
    assert wl.guest_emails(f) == []
    f.write_text(json.dumps({"guests": {"B@Example.org": {"daily_tokens": 5000}, "a@example.org": {"daily_tokens": None}, "x": {}}}))
    assert wl.guest_emails(f) == ["a@example.org", "b@example.org"]
    f.write_text('{"guests": ')
    assert wl.guest_emails(f) == []


def test_logins_that_are_not_google_addresses_are_counted_never_named(tmp_path):
    f = tmp_path / "sharing.json"
    f.write_text(json.dumps({"guests": {"a@example.org": {}, "friend@github": {}, "Other@Github": {}, "x": {}}}))
    said = []
    assert wl.guest_emails(f, said.append) == ["a@example.org"]
    assert said == ["sign-in list: 3 logins on the Sharing list cannot sign in on the web: only Google addresses can"]
    said.clear()
    f.write_text(json.dumps({"guests": {"a@example.org": {}, "friend@github": {}}}))
    wl.guest_emails(f, said.append)
    assert said == ["sign-in list: 1 login on the Sharing list cannot sign in on the web: only Google addresses can"]
    said.clear()
    f.write_text(json.dumps({"guests": {"a@example.org": {}}}))
    wl.guest_emails(f, said.append)
    assert said == []


def test_main_prints_whether_anything_changed(served, tmp_path, capsys):
    _, conf = served
    config = tmp_path / "config"
    config.mkdir()
    (config / "sharing.json").write_text('{"guests": {"a@example.org": {}}}')
    args = ["emails", "--config", str(config)]
    assert wl.main(args) == 0 and capsys.readouterr().out == "changed\n"
    assert wl.main(args) == 0 and capsys.readouterr().out == "unchanged\n"
    assert wl.main(["refresh", "--config", str(config), "--conf", str(conf), "--no-reload"]) == 0
    assert capsys.readouterr().out == "changed\n"


# -- the real Caddy ---------------------------------------------------------------------------

CADDY = os.environ.get("PRONIS_TEST_CADDY")
DBIP = os.environ.get("PRONIS_TEST_DBIP")
needs_caddy = pytest.mark.skipif(not CADDY, reason="PRONIS_TEST_CADDY names the Caddy web.sh builds")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def settings(tmp: Path) -> dict[str, str]:
    for name in ("conf", "state", "run"):
        (tmp / name).mkdir(exist_ok=True)
    return {
        **os.environ, "WEB_DOMAIN": DOMAIN, "WEB_SITE": str(tmp), "WEB_CONF": str(tmp / "conf"), "WEB_STATE": str(tmp / "state"),
        "WEB_RATE_BURST": "30", "WEB_RATE_PER_MINUTE": "300", "XDG_RUNTIME_DIR": str(tmp / "run"),
    }  # fmt: skip


DOMAIN = "ai.example.org"


@needs_caddy
def test_the_real_caddyfile_validates_with_and_without_a_country_filter(tmp_path):
    env = settings(tmp_path)
    (tmp_path / "conf" / "blocklist.caddy").write_text(wl.blocklist_snippet(wl.parse_drop(DROP_HEAD + DROP_V6)))
    for countries in ([], ["BE"]):
        (tmp_path / "conf" / "refuse-geo.caddy").write_text(wl.geo_snippet(countries))
        if countries:
            if not DBIP:
                pytest.skip("PRONIS_TEST_DBIP names a DB-IP country file")
            (tmp_path / "conf" / "dbip-country.mmdb").symlink_to(DBIP)
        done = subprocess.run([CADDY, "validate", "--adapter", "caddyfile", "--config", str(CADDYFILE)], env=env, capture_output=True, text=True)
        assert done.returncode == 0 and "Valid configuration" in done.stdout, done.stderr[-600:]


@contextlib.contextmanager
def running_site(tmp_path: Path, countries: list[str] = []):  # noqa: B006 (read only)
    """The real site block of the Caddyfile on a plain port, the sign-in proxy swapped for a stub that
    answers 200 to everything, the local proxy trusted so a test can name the client by header.
    Yields (port, get) where get(path, client) returns the status or "closed"."""
    env = settings(tmp_path)
    conf = tmp_path / "conf"
    conf.mkdir(exist_ok=True)
    (conf / "blocklist.caddy").write_text(wl.blocklist_snippet(["1.10.16.0/20"]))
    (conf / "refuse-geo.caddy").write_text(wl.geo_snippet(countries))
    if countries:
        if not DBIP:
            pytest.skip("PRONIS_TEST_DBIP names a DB-IP country file")
        (conf / "dbip-country.mmdb").symlink_to(DBIP)
    port, upstream = free_port(), free_port()
    text = CADDYFILE.read_text()
    snippet = text[text.index("(device_to_context) {") : text.index(f"{{$WEB_DOMAIN}}:18443 {{")]
    site = snippet + text[text.index(f"{{$WEB_DOMAIN}}:18443 {{") : text.index("# A friend who types www.")]
    site = site.replace("{$WEB_DOMAIN}:18443 {", f"http://127.0.0.1:{port} {{").replace("127.0.0.1:18718", f"127.0.0.1:{upstream}")
    cfg = tmp_path / "Caddyfile"
    cfg.write_text("{\n\tauto_https off\n\tadmin off\n\tservers {\n\t\ttrusted_proxies static 127.0.0.1/32\n\t}\n}\n" + site)

    class Stub(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", upstream), Stub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    caddy = subprocess.Popen([CADDY, "run", "--adapter", "caddyfile", "--config", str(cfg)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def get(path: str, client: str = "81.82.1.1") -> int | str:
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"X-Forwarded-For": client, "Cookie": "session=SECRET"})
        try:
            return urllib.request.urlopen(request, timeout=5).status
        except urllib.error.HTTPError as err:
            return err.code
        except (urllib.error.URLError, ConnectionError):
            return "closed"

    try:
        deadline = time.time() + 15
        while get("/agent/x", "81.82.1.250") != 200:
            assert time.time() < deadline, "caddy did not answer"
            time.sleep(0.2)
        yield get
    finally:
        caddy.terminate()
        caddy.wait(timeout=10)
        server.shutdown()


@needs_caddy
def test_the_country_filter_lets_the_home_network_in(tmp_path):
    """A box behind the same router reaches the site through its hairpin, from the router's LAN address,
    which no country database places: it must pass, while a public address from elsewhere is still closed."""
    with running_site(tmp_path, ["BE"]) as get:
        assert get("/agent/x", "81.82.1.1") == 200  # Belgium
        assert get("/agent/x", "8.8.8.8") == "closed"  # elsewhere
        for home in ("192.168.128.1", "10.0.0.5", "172.16.3.4", "127.0.0.1", "fd00::1"):
            assert get("/agent/x", home) == 200, home


@needs_caddy
def test_the_static_site_answers_whatever_host_the_sign_in_proxy_passes(tmp_path):
    """oauth2-proxy passes the public domain as Host; the file server on loopback must serve it, not an empty 200."""
    env = settings(tmp_path)
    (tmp_path / "index.html").write_text("<p>the app</p>")
    port = free_port()
    text = CADDYFILE.read_text()
    site = text[text.index("# The app's files") :].replace("http://:18740", f"http://:{port}")
    assert "http://:" in site, "the static site block was not found"
    cfg = tmp_path / "Caddyfile"
    cfg.write_text("{\n\tauto_https off\n\tadmin off\n}\n" + site)
    caddy = subprocess.Popen([CADDY, "run", "--adapter", "caddyfile", "--config", str(cfg)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def get(path: str, host: str) -> tuple[int, str]:
        request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Host": host})
        with urllib.request.urlopen(request, timeout=5) as answer:
            return answer.status, answer.read().decode()

    try:
        deadline = time.time() + 15
        while True:
            try:
                get("/", DOMAIN)
                break
            except (urllib.error.URLError, ConnectionError):
                assert time.time() < deadline, "caddy did not answer"
                time.sleep(0.2)
        for host in (DOMAIN, f"127.0.0.1:{port}", "other.example.net"):
            assert get("/", host) == (200, "<p>the app</p>"), host
            assert get("/chat", host) == (200, "<p>the app</p>"), host  # an app route falls back to index.html
    finally:
        caddy.terminate()
        caddy.wait(timeout=10)


@needs_caddy
def test_only_refused_requests_are_logged_each_with_one_reason(tmp_path):
    with running_site(tmp_path) as get:
        assert get("/agent/x", "1.10.17.5") == "closed"  # blocklisted: no answer at all
        answers = [get("/agent/x", "81.82.1.2") for _ in range(40)]  # burst of 30 in 10 s
        assert answers[:25] == [200] * 25 and 429 in answers
        assert get("/agent/x", "81.82.1.3") == 200  # another address is not slowed by it
    lines = [json.loads(line) for line in (tmp_path / "state" / "refused.log").read_text().splitlines()]
    assert lines, "no refused request was logged"
    assert {line["reason"] for line in lines} == {"blocklist", "rate"}
    assert [line["request"]["client_ip"] for line in lines if line["reason"] == "blocklist"] == ["1.10.17.5"]
    assert len(lines) == 1 + answers.count(429)  # passed requests: 82.1.2 x25+, 82.1.3 are nowhere
    raw = (tmp_path / "state" / "refused.log").read_text()
    assert "SECRET" not in raw and "81.82.1.3" not in raw and '"headers"' not in raw
    assert all(re.fullmatch(r"country|blocklist|rate", line["reason"]) for line in lines)


@needs_caddy
def test_what_the_sign_in_proxy_answers_to_anyone_is_not_reachable_but_the_sign_in_flow_is(tmp_path):
    hidden = ["/ping", "/ready", "/metrics", "/robots.txt", "/oauth2/static/css/bulma.css", "/oauth2/userinfo", "/oauth2/auth", "/oauth2/", "/oauth2"]
    with running_site(tmp_path) as get:
        assert [get(path) for path in hidden] == ["closed"] * len(hidden)
        for flow in ("/oauth2/start", "/oauth2/callback", "/oauth2/sign_in", "/chat", "/agent/x"):
            assert get(flow) == 200, flow
        assert get("/oauth2/sign_out") == 403  # a sign-out from another site is refused by the site block, not hidden
    assert (tmp_path / "state" / "refused.log").read_text() == ""  # a probe of these paths leaves no line


@needs_caddy
def test_scanner_probes_get_404_and_a_probe_line_and_the_real_site_is_untouched(tmp_path):
    probes = ["/.env", "/.env.production", "/.git/config", "/.aws/credentials", "/.ssh/id_rsa", "/wp-login.php", "/blog/wp-admin/x", "/index.php", "/x/Shell.PHP",
              "/cgi-bin/test", "/phpmyadmin/", "/admin", "/admin/login", "/.ENV"]  # fmt: skip
    site = ["/", "/chat", "/talk", "/agent/x", "/v1/chat/completions", "/oauth2/start", "/oauth2/callback", "/oauth2/sign_in", "/.well-known/x", "/environment", "/gitlab", "/wp"]
    with running_site(tmp_path) as get:
        assert [get(p, "81.82.1.5") for p in probes] == [404] * len(probes)
        assert [get(p, "81.82.1.6") for p in site] == [200] * len(site)
        flood = [get("/.env", "81.82.1.7") for _ in range(40)]  # a flooding scanner still meets the rate limit
        assert 429 in flood
    lines = [json.loads(line) for line in (tmp_path / "state" / "refused.log").read_text().splitlines()]
    probed = [line for line in lines if line["reason"] == "probe"]
    assert [(line["status"], line["request"]["uri"], line["request"]["client_ip"]) for line in probed[: len(probes)]] == [(404, p, "81.82.1.5") for p in probes]
    assert {line["reason"] for line in lines} == {"probe", "rate"}
    assert len(lines) == len(probes) + len([a for a in flood if a != "closed"]) and all(line["request"]["client_ip"] != "81.82.1.6" for line in lines)
    assert sum(1 for line in lines if line["reason"] == "rate") == flood.count(429) and all(line["status"] == 429 for line in lines if line["reason"] == "rate")
