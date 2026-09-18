"""Tests drive fakes in-process (RULES.md: a sandboxed child can't reach a
server started outside it) — no real systemctl, no real socket.
"""

from __future__ import annotations

import urllib.error

import haictl


def _fake_run(returncode_stdout: dict[str, str]):
    class _Result:
        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    def run(cmd, **kwargs):
        unit = cmd[-1]
        return _Result(returncode_stdout.get(unit, "inactive"))

    return run


def _fake_urlopen(outcome):
    """*outcome* is "ok", "http_error", or "unreachable"."""

    def urlopen(url, timeout=None):
        if outcome == "ok":
            class _Ctx:
                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

            return _Ctx()
        if outcome == "http_error":
            raise urllib.error.HTTPError(url, 401, "unauthorized", {}, None)
        raise ConnectionRefusedError("no one home")

    return urlopen


def test_systemctl_state_reads_stdout():
    run = _fake_run({"hai-gateway.service": "active"})
    assert haictl.systemctl_state("hai-gateway.service", run=run) == "active"


def test_systemctl_state_never_loaded_unit_reports_inactive():
    run = _fake_run({})
    assert haictl.systemctl_state("hai-gateway.service", run=run) == "inactive"


def test_systemctl_state_empty_stdout_falls_back_to_unknown():
    run = lambda cmd, **kwargs: type("R", (), {"stdout": ""})()  # noqa: E731
    assert haictl.systemctl_state("hai-gateway.service", run=run) == "unknown"


def test_probe_health_ok():
    assert haictl.probe_health("http://x/health", urlopen=_fake_urlopen("ok")) == "ok"


def test_probe_health_http_error_still_counts_as_ok():
    # a 401 proves the process answered — that's all a status probe needs.
    assert haictl.probe_health("http://x/healthz", urlopen=_fake_urlopen("http_error")) == "ok"


def test_probe_health_unreachable():
    assert (
        haictl.probe_health("http://x/health", urlopen=_fake_urlopen("unreachable"))
        == "unreachable"
    )


def test_check_service_healthy():
    svc = haictl.ServiceCheck("gateway", "hai-gateway.service", "http://127.0.0.1:8000/health")
    run = _fake_run({"hai-gateway.service": "active"})
    row = haictl.check_service(svc, run=run, urlopen=_fake_urlopen("ok"))
    assert row == {"name": "gateway", "state": "active", "detail": "ok", "ok": True}


def test_check_service_process_up_but_wedged():
    # active per systemd, but the health probe can't reach it — still degraded.
    svc = haictl.ServiceCheck("gateway", "hai-gateway.service", "http://127.0.0.1:8000/health")
    run = _fake_run({"hai-gateway.service": "active"})
    row = haictl.check_service(svc, run=run, urlopen=_fake_urlopen("unreachable"))
    assert row["ok"] is False
    assert row["detail"] == "unreachable"


def test_check_service_failed_unit():
    svc = haictl.ServiceCheck("gateway", "hai-gateway.service", "http://127.0.0.1:8000/health")
    run = _fake_run({"hai-gateway.service": "failed"})
    row = haictl.check_service(svc, run=run, urlopen=_fake_urlopen("ok"))
    assert row["ok"] is False
    assert row["state"] == "failed"


def test_check_service_without_health_url_only_checks_state():
    svc = haictl.ServiceCheck("senses: watchdog", "hai-senses-watchdog.service")
    run = _fake_run({"hai-senses-watchdog.service": "active"})
    row = haictl.check_service(svc, run=run, urlopen=_fake_urlopen("unreachable"))
    assert row == {"name": "senses: watchdog", "state": "active", "detail": "-", "ok": True}


def test_check_service_no_unit_is_visible_not_silent():
    svc = haictl.ServiceCheck("voice", None, gap="no daemon exists")
    row = haictl.check_service(svc)
    assert row["state"] == "n/a"
    assert row["detail"] == "no daemon exists"
    assert row["ok"] is False


def test_render_flags_ok_and_degraded_rows():
    rows = [
        {"name": "gateway", "state": "active", "detail": "ok", "ok": True},
        {"name": "context proxy", "state": "failed", "detail": "unreachable", "ok": False},
        {"name": "voice", "state": "n/a", "detail": "no daemon exists", "ok": False},
    ]
    out = haictl.render(rows)
    lines = out.splitlines()
    assert lines[0].startswith("OK ")
    assert lines[1].startswith("!! ")
    # a gap is shown with its own flag, distinct from a real failure.
    assert lines[2].startswith("-- ")


def test_main_exits_zero_when_all_services_healthy(monkeypatch):
    def fake_collect(**kwargs):
        return [
            {"name": "gateway", "state": "active", "detail": "ok", "ok": True},
            {"name": "voice", "state": "n/a", "detail": "no daemon exists", "ok": False},
        ]

    monkeypatch.setattr(haictl, "collect", fake_collect)
    monkeypatch.setattr(haictl, "scientist_suggestion", lambda: None)
    assert haictl.main([]) == 0


def test_main_exits_nonzero_when_a_real_service_is_down(monkeypatch):
    def fake_collect(**kwargs):
        return [
            {"name": "gateway", "state": "failed", "detail": "unreachable", "ok": False},
        ]

    monkeypatch.setattr(haictl, "collect", fake_collect)
    monkeypatch.setattr(haictl, "scientist_suggestion", lambda: None)
    assert haictl.main([]) == 1


def test_scientist_suggestion_shown_once_then_writes_marker(tmp_path):
    marker = tmp_path / "hai" / "scientist-suggested"
    assert not marker.exists()

    first = haictl.scientist_suggestion(marker=marker)
    assert first is not None
    assert "hai-scientist" in first
    assert marker.exists()


def test_scientist_suggestion_silent_once_marker_exists(tmp_path):
    marker = tmp_path / "hai" / "scientist-suggested"
    marker.parent.mkdir(parents=True)
    marker.write_text("suggested\n")

    assert haictl.scientist_suggestion(marker=marker) is None


def test_main_prints_suggestion_when_scientist_suggestion_has_one(monkeypatch, capsys):
    monkeypatch.setattr(
        haictl,
        "collect",
        lambda **kwargs: [{"name": "gateway", "state": "active", "detail": "ok", "ok": True}],
    )
    monkeypatch.setattr(haictl, "scientist_suggestion", lambda: "hai-os: run `hai-scientist`")
    haictl.main([])
    assert "hai-scientist" in capsys.readouterr().out


def test_main_stays_quiet_when_scientist_suggestion_returns_none(monkeypatch, capsys):
    monkeypatch.setattr(
        haictl,
        "collect",
        lambda **kwargs: [{"name": "gateway", "state": "active", "detail": "ok", "ok": True}],
    )
    monkeypatch.setattr(haictl, "scientist_suggestion", lambda: None)
    haictl.main([])
    assert "hai-scientist" not in capsys.readouterr().out


def test_every_registered_unit_check_covers_all_real_services():
    # Every service the task named appears somewhere — real unit or documented gap.
    names = {svc.name for svc in haictl.SERVICES}
    assert names == {
        "llama-server",
        "llama-embed",
        "context proxy",
        "gateway",
        "surface gateway",
        "senses daemon",
        "cockpit page",
        "senses: activitywatch",
        "senses: watchdog",
        "senses: dbus notify",
        "scheduler",
        "voice",
        "mcp servers",
    }
