"""machine/install/web_ddns.py: the browser site's dynamic-DNS job, against a fake registrar on loopback.

The fake keeps a zone and records every call; the two "what is my IP" services are two more paths on
the same server. Record shapes follow Ingram Domains' OpenAPI (domains.ingram.tech/api/v1/openapi.json,
read 2026-12-22): the apex is subdomain "", DELETE takes subdomain, type and value as query parameters.
That spec types a listed record only as "an object", so the fake lists `{subdomain, type, value, ttl}`
and a second test lists the other spelling a registrar might use (`name`, `content`)."""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import web_ddns as dd  # noqa: E402

DOMAIN = "ai.example.org"
TOKEN = "ingram_live_SECRETSECRETSECRET"
OLD, NEW = "93.184.216.34", "1.1.1.1"  # public addresses: the job refuses documentation and private ranges


class Registrar:
    """One server, three jobs: the zone API, and /ip1, /ip2 for the public-IP lookups."""

    def __init__(self) -> None:
        self.zone: list[dict] = []
        self.calls: list[tuple[str, str, dict, dict]] = []  # method, path, query/body, headers
        self.ips = {"/ip1": NEW + "\n", "/ip2": NEW + "\n"}
        self.fail_post = False
        self.list_style = "subdomain"
        self.pending = False  # a POST is accepted ("Pending") but the zone does not list it yet
        self.redirect: str | None = None
        self.ip_auth: list[str | None] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep pytest output clean
                pass

            def reply(self, code: int, body) -> None:
                data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                url = urllib.parse.urlparse(self.path)
                if url.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", f"{outer.url}/ip1")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                if url.path == "/garbage":
                    self.wfile.write(b"NOT HTTP\r\n\r\n")
                    return
                if url.path in outer.ips:
                    outer.ip_auth.append(self.headers.get("Authorization"))
                    return self.reply(200, outer.ips[url.path]) if outer.ips[url.path] is not None else self.reply(503, "no")
                outer.calls.append(("GET", url.path, {}, dict(self.headers)))
                if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    return self.reply(401, {"error": "Unauthorized"})
                if outer.redirect:
                    self.send_response(302)
                    self.send_header("Location", outer.redirect)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if outer.list_style == "name":
                    records = [{"name": (r["subdomain"] + "." if r["subdomain"] else "") + DOMAIN + ".", "type": r["type"], "content": r["value"]} for r in outer.zone]
                else:
                    records = [dict(r) for r in outer.zone]
                self.reply(200, {"domain": DOMAIN, "records": records})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.calls.append(("POST", urllib.parse.urlparse(self.path).path, body, dict(self.headers)))
                if outer.fail_post:
                    return self.reply(500, {"error": "boom"})
                if not outer.pending:
                    outer.zone.append({"subdomain": body["subdomain"], "type": body["type"], "value": body["value"], "ttl": body.get("ttl", 300)})
                self.reply(201, {"domain": DOMAIN, "record": body, "result": {"STATUS": "Pending"}})

            def do_DELETE(self):
                url = urllib.parse.urlparse(self.path)
                query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query, keep_blank_values=True).items()}
                outer.calls.append(("DELETE", url.path, query, dict(self.headers)))
                gone = [r for r in outer.zone if (r["subdomain"], r["type"], r["value"]) == (query.get("subdomain", ""), query["type"], query["value"])]
                if not gone:
                    return self.reply(404, {"error": "Not Found"})
                outer.zone.remove(gone[0])
                self.reply(200, {"domain": DOMAIN, "deleted": gone[0], "result": {"STATUS": "Done"}})

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def put(self, sub: str, value: str, type_: str = "A") -> None:
        self.zone.append({"subdomain": sub, "type": type_, "value": value, "ttl": 300})

    def writes(self) -> list[tuple[str, str, str]]:
        return [(m, b.get("subdomain"), b.get("value")) for m, _, b, _ in self.calls if m in ("POST", "DELETE")]

    def a(self, sub: str) -> list[str]:
        return sorted(r["value"] for r in self.zone if r["type"] == "A" and r["subdomain"] == sub)


@pytest.fixture(scope="module")
def _registrar():
    r = Registrar()
    yield r
    r.server.shutdown()


@pytest.fixture
def reg(_registrar):
    _registrar.zone.clear()
    _registrar.calls.clear()
    _registrar.ips = {"/ip1": NEW + "\n", "/ip2": NEW + "\n"}
    _registrar.fail_post = False
    _registrar.list_style = "subdomain"
    _registrar.pending = False
    _registrar.redirect = None
    _registrar.ip_auth.clear()
    return _registrar


class Box:
    def __init__(self, tmp: Path, reg: Registrar) -> None:
        self.cfg, self.state = tmp / "cfg", tmp / "state"
        (self.cfg / "web").mkdir(parents=True)
        self.state.mkdir()
        self.reg = reg
        self.env = {
            "WEB_DDNS_API": reg.url,
            "WEB_DDNS_IP_URLS": f"{reg.url}/ip1 {reg.url}/ip2",
            "WEB_DDNS_RETRY_WAIT": "0",
            "WEB_STATE": str(self.state),
        }

    def web(self, **extra) -> None:
        (self.cfg / "web.json").write_text(json.dumps({"on": True, "domain": DOMAIN, **extra}))

    def on(self) -> None:
        self.web(ddns={"provider": "ingram-domains"})
        self.token()

    def token(self, mode: int = 0o600) -> None:
        f = self.cfg / "web" / "ddns-token"
        f.write_text(TOKEN + "\n")
        f.chmod(mode)

    def status(self) -> dict:
        return json.loads((self.state / "ddns.json").read_text())

    def run(self, monkeypatch, capsys) -> tuple[int, str]:
        for k, v in self.env.items():
            monkeypatch.setenv(k, v)
        code = dd.main(["update", "--config", str(self.cfg)])
        out = capsys.readouterr()
        return code, out.out + out.err


@pytest.fixture
def box(tmp_path, reg):
    return Box(tmp_path, reg)


def test_unchanged_ip_reads_the_zone_and_writes_nothing(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", NEW)
    reg.put("www", NEW)
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0
    assert [c[0] for c in reg.calls] == ["GET"] and reg.zone, "one read, no write, zone untouched"
    assert box.status()["state"] == "ok" and box.status()["ip"] == NEW


def test_changed_ip_posts_the_new_record_then_deletes_the_old_for_apex_and_www(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.put("www", OLD)
    reg.put("", "v=spf1 -all", "TXT")  # not ours: must survive
    reg.put("mail", OLD)  # another name on the same address: must survive
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0
    assert reg.writes() == [("POST", "", NEW), ("POST", "www", NEW), ("DELETE", "", OLD), ("DELETE", "www", OLD)]
    assert reg.a("") == [NEW] and reg.a("www") == [NEW] and reg.a("mail") == [OLD]
    assert [r for r in reg.zone if r["type"] == "TXT"], "a record of another type is never touched"
    post = next(c for c in reg.calls if c[0] == "POST")
    assert post[2]["type"] == "A" and post[1] == f"/api/v1/domains/{DOMAIN}/zone"
    assert post[3]["Idempotency-Key"] and post[3]["Authorization"] == f"Bearer {TOKEN}"
    assert box.status()["state"] == "ok" and box.status()["changed"] is True


def test_a_zone_with_no_record_yet_gets_both(box, reg, monkeypatch, capsys):
    box.on()
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0 and reg.a("") == [NEW] and reg.a("www") == [NEW]
    assert all(m == "POST" for m, *_ in reg.writes())


def test_only_the_stale_name_is_rewritten(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", NEW)
    reg.put("www", OLD)
    box.run(monkeypatch, capsys)
    assert reg.writes() == [("POST", "www", NEW), ("DELETE", "www", OLD)]


def test_a_failed_post_leaves_the_old_record_and_reports_failure(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.put("www", OLD)
    reg.fail_post = True
    code, out = box.run(monkeypatch, capsys)
    assert code == 1
    assert not [c for c in reg.calls if c[0] == "DELETE"] and reg.a("") == [OLD] and reg.a("www") == [OLD]
    assert box.status()["state"] == "failed" and "500" in box.status()["message"]
    assert TOKEN not in out


def test_a_passing_5xx_is_retried(box, reg, monkeypatch, capsys):
    box.on()
    flaky = {"n": 0}
    real = dd.api_call

    def once_then_real(*a, **k):
        flaky["n"] += 1
        if flaky["n"] == 1:
            raise dd.Transient("registrar answered 503")
        return real(*a, **k)

    monkeypatch.setattr(dd, "api_call", once_then_real)
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0 and reg.a("") == [NEW]


def test_ip_services_that_disagree_do_nothing_and_say_why(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.ips["/ip2"] = "1.0.0.1\n"
    code, out = box.run(monkeypatch, capsys)
    assert code == 0 and not reg.calls and reg.a("") == [OLD]
    assert "disagree" in out and box.status()["state"] == "skipped" and "disagree" in box.status()["message"]


@pytest.mark.parametrize("answer", ["10.0.0.5\n", "192.168.1.20\n", "127.0.0.1\n", "100.64.1.1\n", "2001:db8::1\n", "<html>no</html>", ""])
def test_an_answer_that_is_not_a_public_ipv4_does_nothing(box, reg, monkeypatch, capsys, answer):
    box.on()
    reg.ips = {"/ip1": answer, "/ip2": answer}
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0 and not reg.calls
    assert box.status()["state"] == "skipped"


def test_one_ip_service_down_does_nothing_rather_than_trusting_the_other(box, reg, monkeypatch, capsys):
    box.on()
    reg.ips["/ip2"] = None
    code, _ = box.run(monkeypatch, capsys)
    assert not reg.calls and box.status()["state"] in ("skipped", "failed")


def test_ddns_not_set_does_nothing(box, reg, monkeypatch, capsys):
    box.web()
    box.token()
    code, out = box.run(monkeypatch, capsys)
    assert code == 0 and not reg.calls and "off" in out
    assert not (box.state / "ddns.json").exists()


def test_a_missing_token_does_nothing(box, reg, monkeypatch, capsys):
    box.web(ddns={"provider": "ingram-domains"})
    code, out = box.run(monkeypatch, capsys)
    assert code == 0 and not reg.calls and "token" in out


def test_a_token_readable_by_others_is_refused(box, reg, monkeypatch, capsys):
    box.web(ddns={"provider": "ingram-domains"})
    box.token(0o644)
    code, out = box.run(monkeypatch, capsys)
    assert not reg.calls and "chmod 600" in out and TOKEN not in out


@pytest.mark.parametrize("ddns", [{"provider": "nope"}, "ingram-domains", {}, None, {"provider": "ingram-domains", "ttl": 5}])
def test_a_wrong_setting_does_nothing_and_says_so(box, reg, monkeypatch, capsys, ddns):
    box.web(ddns=ddns)
    box.token()
    code, out = box.run(monkeypatch, capsys)
    assert not reg.calls
    if ddns is not None:
        assert "ddns" in out


def test_the_other_spelling_of_a_listed_record_is_read_too(box, reg, monkeypatch, capsys):
    box.on()
    reg.list_style = "name"
    reg.put("", OLD)
    reg.put("www", OLD)
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0 and reg.writes() == [("POST", "", NEW), ("POST", "www", NEW), ("DELETE", "", OLD), ("DELETE", "www", OLD)]


def test_a_zone_shape_it_cannot_read_changes_nothing(box, reg, monkeypatch, capsys):
    box.on()
    reg.zone.append({"weird": 1})
    code, _ = box.run(monkeypatch, capsys)
    assert code == 1 and not [c for c in reg.calls if c[0] != "GET"]


def test_a_wrong_token_fails_without_retrying_forever_or_printing_it(box, reg, monkeypatch, capsys):
    box.on()
    (box.cfg / "web" / "ddns-token").write_text("ingram_live_WRONG\n")
    (box.cfg / "web" / "ddns-token").chmod(0o600)
    code, out = box.run(monkeypatch, capsys)
    assert code == 1 and len([c for c in reg.calls if c[0] == "GET"]) == 1
    assert "401" in box.status()["message"] and "ingram_live_WRONG" not in out + json.dumps(box.status())


def test_the_token_is_in_no_output_status_or_argument_vector(box, reg, tmp_path):
    box.on()
    reg.put("", OLD)
    script = Path(__file__).parent / "web_ddns.py"
    env = {**os.environ, **box.env}
    done = subprocess.run([sys.executable, str(script), "update", "--config", str(box.cfg)], env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0 and reg.a("") == [NEW]
    assert TOKEN not in done.stdout + done.stderr + (box.state / "ddns.json").read_text()
    assert TOKEN not in " ".join(done.args)


def test_a_token_over_several_lines_is_refused_before_any_request(box, reg, monkeypatch, capsys):
    box.on()
    (box.cfg / "web" / "ddns-token").write_text(TOKEN + "\nextra\n")
    (box.cfg / "web" / "ddns-token").chmod(0o600)
    code, out = box.run(monkeypatch, capsys)
    assert code == 0 and reg.calls == [] and TOKEN not in out and box.status()["state"] == "skipped"


def test_an_a_record_whose_address_cannot_be_read_fails_and_writes_nothing(box, reg, monkeypatch, capsys):
    box.on()
    reg.zone.append({"subdomain": "", "type": "A", "address": OLD})  # a spelling this job does not know
    code, _ = box.run(monkeypatch, capsys)
    assert code == 1 and reg.writes() == [] and box.status()["state"] == "failed"


def test_a_cname_at_www_fails_and_writes_nothing(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.put("www", "example.org.", "CNAME")
    code, out = box.run(monkeypatch, capsys)
    assert code == 1 and reg.writes() == [] and "CNAME" in out


def test_an_unexpected_error_still_writes_a_failed_status_and_never_the_token(box, reg, monkeypatch, capsys):
    box.on()

    def boom(*a, **k):
        raise ValueError(f"Invalid header value b'Bearer {TOKEN}'")

    monkeypatch.setattr(dd, "public_ip", boom)
    code, out = box.run(monkeypatch, capsys)
    assert code == 1 and TOKEN not in out and TOKEN not in (box.state / "ddns.json").read_text()
    assert box.status()["state"] == "failed"


def test_switching_ddns_off_removes_the_old_status_file(box, reg, monkeypatch, capsys):
    box.on()
    (box.state / "ddns.json").write_text("{}")
    box.web()  # no ddns key
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0 and not (box.state / "ddns.json").exists()


def test_the_default_address_services_are_ipv4_only_hosts():
    assert dd.IP_URLS == ("https://api.ipify.org", "https://ipv4.icanhazip.com")


def test_the_state_folder_follows_xdg_state_home(box, reg, monkeypatch, capsys, tmp_path):
    box.on()
    reg.put("", NEW)
    reg.put("www", NEW)
    monkeypatch.delenv("WEB_STATE", raising=False)
    box.env = {k: v for k, v in box.env.items() if k != "WEB_STATE"}
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0 and (tmp_path / "xdg" / "pronis" / "web" / "ddns.json").exists()


def test_a_post_the_registrar_has_not_listed_yet_deletes_nothing(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.put("www", OLD)
    reg.pending = True
    code, out = box.run(monkeypatch, capsys)
    assert code == 0
    assert reg.writes() == [("POST", "", NEW), ("POST", "www", NEW)], "no DELETE while the new record is not listed"
    assert reg.a("") == [OLD] and reg.a("www") == [OLD]
    assert box.status()["state"] == "ok" and "not listed" in box.status()["message"]


def test_a_pending_record_is_not_posted_twice_and_the_old_goes_once_it_is_listed(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.put("www", OLD)
    reg.pending = True
    box.run(monkeypatch, capsys)
    box.run(monkeypatch, capsys)
    keys = [c[3]["Idempotency-Key"] for c in reg.calls if c[0] == "POST"]
    assert len(keys) == 4 and keys[0] == keys[2] and keys[1] == keys[3] and keys[0] != keys[1], "a re-post of the same record replays the same key"
    reg.pending = False
    reg.put("", NEW)
    reg.put("www", NEW)
    reg.calls.clear()
    code, _ = box.run(monkeypatch, capsys)
    assert code == 0 and reg.writes() == [("DELETE", "", OLD), ("DELETE", "www", OLD)]
    assert reg.a("") == [NEW] and reg.a("www") == [NEW]


def test_a_redirect_from_the_registrar_is_not_followed_and_the_token_goes_nowhere_else(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.redirect = f"{reg.url}/ip1"
    code, out = box.run(monkeypatch, capsys)
    assert code == 1 and reg.writes() == [] and TOKEN not in out
    assert not any(h for h in reg.ip_auth if h and TOKEN in h), "the redirect target never saw the token"
    assert box.status()["state"] == "failed"


def test_a_redirect_from_an_address_service_is_not_followed(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    reg.put("www", OLD)
    # /ip1 answers 302 to the other service: a followed redirect would read it as that service's answer.
    box.env["WEB_DDNS_IP_URLS"] = f"{reg.url}/redir {reg.url}/ip2"
    code, out = box.run(monkeypatch, capsys)
    assert code == 0 and reg.writes() == [], "a followed redirect would have read /ip1's answer and written"


def test_a_malformed_answer_from_an_address_service_is_a_failure_not_a_traceback(box, reg, monkeypatch, capsys):
    box.on()
    reg.put("", OLD)
    box.env["WEB_DDNS_IP_URLS"] = f"{reg.url}/garbage {reg.url}/ip2"
    code, out = box.run(monkeypatch, capsys)
    assert code == 0 and "Traceback" not in out and reg.writes() == []
    assert box.status()["state"] == "skipped"


def test_a_site_that_is_off_is_not_kept_pointed_by_a_leftover_timer(box, reg, monkeypatch, capsys):
    box.on()
    box.web(on=False, ddns={"provider": "ingram-domains"})
    reg.put("", OLD)
    code, out = box.run(monkeypatch, capsys)
    assert code == 0 and reg.calls == [] and "site is off" in out
    assert box.status()["state"] == "skipped"


def test_an_unwritable_state_folder_does_not_turn_a_skip_into_a_traceback(box, reg, monkeypatch, capsys):
    box.on()
    reg.ips = {"/ip1": NEW + "\n", "/ip2": "1.0.0.1\n"}
    box.state.chmod(0o500)
    try:
        code, out = box.run(monkeypatch, capsys)
    finally:
        box.state.chmod(0o700)
    assert code == 0 and "disagree" in out
