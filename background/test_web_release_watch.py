"""web-release-watch: tells, with a fake GitHub, when Caddy or oauth2-proxy is newer than web.sh's pins."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import web_release_watch as wrw

NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def release(tag: str, age_h: float) -> dict:
    return {"tag_name": tag, "published_at": (NOW - timedelta(hours=age_h)).isoformat(), "draft": False, "prerelease": False}


def fetcher(caddy: list[dict], proxy: list[dict]):
    def fetch(url: str):
        if "caddyserver/caddy/" in url:
            return caddy
        if "oauth2-proxy/oauth2-proxy/" in url:
            return proxy
        raise AssertionError(url)
    return fetch


class Said(list):
    def __call__(self, key, title, body, **kw):
        self.append((key, title, body, kw))
        return True


def setup(tmp_path, on=True):
    web = tmp_path / "web.sh"
    web.write_text('CADDY_VERSION="2.11.9"\nOAUTH2_PROXY_VERSION="7.15.6"\n')
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    if on is not None:
        (cfg / "web.json").write_text(json.dumps({"on": on}))
    return web, cfg


def run(tmp_path, caddy, proxy, said, on=True):
    web, cfg = setup(tmp_path, on)
    return wrw.run(web, cfg, said, fetch=fetcher(caddy, proxy), now=lambda: NOW)


def test_the_pins_are_read_from_the_real_web_sh():
    found = wrw.pins(ROOT / "machine/install/web.sh")
    assert set(found) == {"caddyserver/caddy", "oauth2-proxy/oauth2-proxy"}
    assert all(v[0].isdigit() for v in found.values())


def test_nothing_newer_says_nothing(tmp_path):
    said = Said()
    code, text = run(tmp_path, [release("v2.11.9", 900)], [release("v7.15.6", 900)], said)
    assert code == 0 and said == [] and "no release newer" in text


def test_a_newer_release_is_told_once_per_version_and_never_installed(tmp_path):
    said = Said()
    code, text = run(tmp_path, [release("v2.12.0", 100), release("v2.11.9", 900)], [release("v7.15.6", 900)], said)
    assert code == 0 and len(said) == 1
    key, title, body, kw = said[0]
    assert key == "web-release-watch:caddyserver/caddy:v2.12.0"
    assert "Caddy" in title and "2.12.0" in title and "2.11.9" in body
    assert "web.sh" in body and "nothing was installed" in body.lower()
    assert kw["escalate_s"] >= 86400 * 30


def test_both_programs_each_get_a_notice(tmp_path):
    said = Said()
    run(tmp_path, [release("v2.12.0", 100)], [release("v7.16.0", 100)], said)
    assert sorted(k for k, *_ in said) == ["web-release-watch:caddyserver/caddy:v2.12.0",
                                           "web-release-watch:oauth2-proxy/oauth2-proxy:v7.16.0"]


def test_a_release_still_soaking_is_not_told_yet(tmp_path):
    said = Said()
    run(tmp_path, [release("v2.12.0", 2)], [release("v7.15.6", 900)], said)
    assert said == []


def test_a_prerelease_is_ignored(tmp_path):
    said = Said()
    pre = release("v2.12.0", 100) | {"prerelease": True}
    run(tmp_path, [pre], [release("v7.15.6", 900)], said)
    assert said == []


def test_the_site_off_or_unconfigured_skips_without_asking_github(tmp_path):
    for on in (False, None):
        said = Said()
        web, cfg = setup(tmp_path / f"x{on}", on) if (tmp_path / f"x{on}").mkdir() is None else (None, None)
        code, text = wrw.run(web, cfg, said, fetch=lambda url: (_ for _ in ()).throw(AssertionError(url)), now=lambda: NOW)
        assert code == 0 and said == [] and "off" in text.lower()


def test_a_github_failure_is_exit_1_and_names_it(tmp_path):
    said = Said()
    web, cfg = setup(tmp_path)

    def broken(url):
        raise wrw.release_gate.GateError("GitHub did not answer")
    code, text = wrw.run(web, cfg, said, fetch=broken, now=lambda: NOW)
    assert code == 1 and "GitHub did not answer" in text and said == []


def test_a_missing_pin_is_a_failure_not_silence(tmp_path):
    web, cfg = setup(tmp_path)
    web.write_text('CADDY_VERSION="2.11.9"\n')
    code, text = wrw.run(web, cfg, Said(), fetch=fetcher([], []), now=lambda: NOW)
    assert code == 1 and "OAUTH2_PROXY_VERSION" in text


def test_the_job_is_registered_off_by_default():
    import tomllib
    job = tomllib.loads((ROOT / "background/jobs.toml").read_text())["jobs"]["web-release-watch"]
    assert job["enabled"] is False and job["entrypoint"] == "background/web_release_watch.py"
