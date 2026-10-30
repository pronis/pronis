"""bridges-update (B12): which release, the audit gate, the review, the landing and its rollback,
and the notices. GitHub, the audit, the model and the bridge are fakes; git is real, in a
throwaway repository, and every path is the test's own."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import bridges_update as bu
import coder
import pytest

NOW = datetime(2026, 10, 20, 12, 0, tzinfo=UTC)
TOML = '''# pins
[whatsapp]
name = "WhatsApp"
repo = "mautrix/whatsapp"
tag = "v0.2609.0"  # kept
asset = "mautrix-whatsapp"
[whatsapp.sha256]
amd64 = "aa"
arm64 = "bb"

[discord]
repo = "mautrix/discord"
reason = "old architecture"
'''
SUMS = {"amd64": "11" * 32, "arm64": "22" * 32}


def rel(tag: str, days: float, body: str = "notes") -> dict:
    when = NOW - timedelta(days=days)
    return {"tag_name": tag, "published_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "draft": False, "prerelease": False, "body": body}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def cfg(tmp_path) -> bu.Cfg:
    repo = tmp_path / "texting"
    (repo / "src/hai_texting").mkdir(parents=True)
    (repo / bu.TOML).write_text(TOML)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    return bu.Cfg(repo=repo, python=Path("python-not-used"), state=tmp_path / "state/state.json",
                  work=tmp_path / "work", data_dir=tmp_path / "data", notice_state=tmp_path / "notices.json")


def commits(cfg: bu.Cfg) -> int:
    return int(git(cfg.repo, "rev-list", "--count", "HEAD"))


GOMOD = ("-\tgo.mau.fi/whatsmeow v0.0.0-20260916100317-2375e1751bbd\n"
         "+\tgo.mau.fi/whatsmeow v0.0.0-20261001000000-abcdefabcdef\n"
         "-\tmaunium.net/go/mautrix v0.31.0\n+\tmaunium.net/go/mautrix v0.32.0")


class World:
    """Fake GitHub, audit, model and bridge, recording what was asked of them."""

    def __init__(self, releases, answers=(), audit_ok=True, apply_results=((True, "up"),)):
        self.releases, self.answers = releases, list(answers)
        self.audit_ok, self.apply_results = audit_ok, list(apply_results)
        self.asked, self.notices, self.audits, self.applied, self.urls = [], [], 0, 0, []

    def get(self, url):
        self.urls.append(url)
        if url.endswith("/mautrix/whatsapp/releases?per_page=30"):
            return self.releases
        if url.endswith("/mautrix/discord/releases?per_page=30"):
            return self.discord_releases if hasattr(self, "discord_releases") else [rel("v0.7.7", 90)]
        if "/compare/v0.2609.0...v0.2610.0" in url:
            return {"total_commits": 3, "files": [
                {"filename": "go.sum", "status": "modified", "patch": "HASHES"},
                {"filename": "a.go", "status": "modified", "patch": "+x := 1"},
                {"filename": "a_test.go", "status": "modified", "patch": "TESTONLY"},
                {"filename": "go.mod", "status": "modified", "patch": GOMOD}]}
        if "tulir/whatsmeow/compare/2375e1751bbd...abcdefabcdef" in url or \
                "mautrix/go/compare/v0.31.0...v0.32.0" in url:
            return {"total_commits": 1, "files": [{"filename": "dep.go", "status": "modified", "patch": "+dep"}]}
        raise OSError(f"unexpected {url}")

    def ask(self, cfg, tier, prompt):
        self.asked.append((tier, prompt))
        ok, text = self.answers.pop(0)
        return coder.StepResult(prompt, ok, "", None, text, 0 if ok else 1, tier=tier)

    def deps(self) -> bu.Deps:
        def audit(cfg, net, text):
            self.audits += 1
            return self.audit_ok, "audit passed" if self.audit_ok else "FAIL whatsapp: stranger got a QR"

        def apply(cfg, net):
            self.applied += 1
            return self.apply_results.pop(0) if self.apply_results else (True, "up")

        def notice(key, title, body, urgency="normal"):
            self.notices.append((key, title, urgency))
            return True

        return bu.Deps(get=self.get, pin=lambda c, p, t: SUMS, audit=audit, ask=self.ask,
                       apply=apply, notice=notice)


def verdict(v="ok", flags=(), summary="fixes only"):
    return True, f'thinking...\n{json.dumps({"verdict": v, "flags": list(flags), "reasons": ["r"], "summary": summary})}'


OLD_ENOUGH = [rel("v0.2610.0", 8), rel("v0.2609.0", 40)]


def test_a_six_day_release_is_ignored_and_a_seven_day_one_taken():
    assert bu.pick([rel("v0.2610.0", 6.9)], "v0.2609.0", NOW, 7) is None
    assert bu.pick([rel("v0.2610.0", 7.0), rel("v0.2609.0", 40)], "v0.2609.0", NOW, 7)["tag_name"] == "v0.2610.0"


def test_pick_takes_the_newest_old_enough_and_skips_drafts_older_than_the_pin_and_rejected():
    rels = [rel("v0.2612.0", 1), rel("v0.2611.0", 9), rel("v0.2610.0", 20), rel("v0.2609.0", 40), rel("v0.2608.0", 70)]
    assert bu.pick(rels, "v0.2609.0", NOW, 7)["tag_name"] == "v0.2611.0"
    assert bu.pick(rels, "v0.2609.0", NOW, 7, ("v0.2611.0",))["tag_name"] == "v0.2610.0"
    assert bu.pick([{**rel("v0.2611.0", 9), "draft": True}], "v0.2609.0", NOW, 7) is None


def test_the_age_is_a_setting():
    rels = [rel("v0.2610.0", 3)]
    assert bu.pick(rels, "v0.2609.0", NOW, 2) is not None and bu.pick(rels, "v0.2609.0", NOW, 7) is None
    assert bu.load_cfg({"HAI_BRIDGES_UPDATE_MIN_AGE_DAYS": "3"}).min_age_days == 3.0
    assert bu.load_cfg({}).min_age_days == 7.0


def test_repin_changes_only_the_one_pin_and_keeps_comments():
    out = bu.repin(TOML, "whatsapp", "v0.2610.0", SUMS)
    assert 'tag = "v0.2610.0"  # kept' in out and f'amd64 = "{SUMS["amd64"]}"' in out
    assert out.replace("v0.2610.0", "v0.2609.0").replace(SUMS["amd64"], "aa").replace(SUMS["arm64"], "bb") == TOML
    with pytest.raises(bu.UpdateError):
        bu.repin(TOML, "discord", "v1.0.0", SUMS)  # no pin to rewrite: never a silent no-op


def test_pins_lists_only_the_pinned_networks(cfg):
    assert list(bu.pins(cfg.repo)) == ["whatsapp"]


def test_an_audit_failure_stops_before_the_review_and_commits_nothing(cfg):
    w = World(OLD_ENOUGH, audit_ok=False)
    before = commits(cfg)
    out = bu.run(cfg, w.deps(), NOW)
    assert w.audits == 1 and w.asked == [] and commits(cfg) == before
    assert (cfg.repo / bu.TOML).read_text() == TOML
    assert "audit_failed" in out[0] and w.notices[0][0] == "bridges-update:whatsapp:v0.2610.0:audit_failed"


def test_a_bridge_the_audit_does_not_exercise_is_never_touched_or_held(cfg):
    w = World(OLD_ENOUGH)
    out = bu.run(bu.Cfg(**{**cfg.__dict__, "audited": ("signal",)}), w.deps(), NOW)
    assert "skipped" in out[0] and w.audits == 0 and w.asked == [] and commits(cfg) == 1
    assert w.urls == [] or all("discord" in u for u in w.urls)  # not even a release lookup
    assert "whatsapp" not in json.loads(cfg.state.read_text())


def test_a_hold_from_both_models_commits_nothing_and_is_not_asked_again(cfg):
    w = World(OLD_ENOUGH, answers=[verdict("hold"), verdict("hold")])
    out = bu.run(cfg, w.deps(), NOW)
    assert [t for t, _ in w.asked] == ["sonnet", "opus"] and commits(cfg) == 1
    assert "held" in out[0] and w.notices[0][0].endswith(":held")
    again = bu.run(cfg, w.deps(), NOW)  # the same tag is not reviewed twice
    assert len(w.asked) == 2 and again == []


def test_a_session_limit_holds_the_bump_for_the_next_run_and_never_skips_the_review(cfg):
    w = World(OLD_ENOUGH, answers=[(False, "Claude usage limit reached. Your limit resets at 5pm")])
    out = bu.run(cfg, w.deps(), NOW)
    assert commits(cfg) == 1 and "retry" in out[0] and "usage limit" in out[0] and w.notices == []
    assert [t for t, _ in w.asked] == ["sonnet"]  # no second opinion to fall back on, no skip
    w.answers = [verdict("ok")]
    bu.run(cfg, w.deps(), NOW + timedelta(days=7))  # next run reviews it and lands it
    assert commits(cfg) == 2


def test_one_malformed_answer_is_asked_again_before_the_review_fails(cfg):
    w = World(OLD_ENOUGH, answers=[(True, '{"verdict": "ok", "flags": ["x"]]}'), verdict("ok")])
    bu.run(cfg, w.deps(), NOW)
    assert [t for t, _ in w.asked] == ["sonnet", "sonnet"] and commits(cfg) == 2


def test_an_answer_with_no_verdict_is_a_failed_review_not_an_ok(cfg):
    w = World(OLD_ENOUGH, answers=[(True, "looks fine to me"), (True, "still fine")])
    out = bu.run(cfg, w.deps(), NOW)
    assert "retry" in out[0] and commits(cfg) == 1


def test_opus_overrules_sonnet_in_both_directions(cfg):
    w = World(OLD_ENOUGH, answers=[verdict("hold", ["new telemetry host"]), verdict("ok", summary="host is the vendor's")])
    bu.run(cfg, w.deps(), NOW)
    assert [t for t, _ in w.asked] == ["sonnet", "opus"] and commits(cfg) == 2
    assert "host is the vendor's" in git(cfg.repo, "log", "-1", "--format=%B")

    (cfg.repo / bu.TOML).write_text(TOML)  # a second repo state: back on the old pin
    git(cfg.repo, "commit", "-q", "-m", "reset", "--", bu.TOML)
    w2 = World(OLD_ENOUGH, answers=[verdict("ok", ["odd flag"]), verdict("hold")])
    bu.run(bu.Cfg(**{**cfg.__dict__, "state": cfg.state.with_name("s2.json")}), w2.deps(), NOW)
    assert [t for t, _ in w2.asked] == ["sonnet", "opus"] and (cfg.repo / bu.TOML).read_text() == TOML


def test_a_clean_sonnet_ok_lands_without_opus_and_the_commit_says_what_bumped(cfg):
    w = World(OLD_ENOUGH, answers=[verdict("ok", summary="protocol fixes")])
    out = bu.run(cfg, w.deps(), NOW)
    assert [t for t, _ in w.asked] == ["sonnet"] and "landed" in out[0] and w.applied == 1
    assert 'tag = "v0.2610.0"' in (cfg.repo / bu.TOML).read_text()
    msg = git(cfg.repo, "log", "-1", "--format=%B")
    assert "whatsapp v0.2609.0 -> v0.2610.0" in msg and "protocol fixes" in msg
    assert git(cfg.repo, "show", "--stat", "--format=", "HEAD").split()[0] == bu.TOML
    assert json.loads(cfg.state.read_text())["whatsapp"] == {}


def test_the_reviewer_reads_the_notes_the_diff_and_both_dependency_diffs(cfg):
    w = World(OLD_ENOUGH, answers=[verdict("ok")])
    bu.run(cfg, w.deps(), NOW)
    prompt = w.asked[0][1]
    assert "RELEASE NOTES (mautrix/whatsapp v0.2610.0)" in prompt
    assert "SOURCE DIFF v0.2609.0...v0.2610.0" in prompt and "+x := 1" in prompt and "HASHES" not in prompt and "TESTONLY" not in prompt
    assert prompt.index("--- go.mod") < prompt.index("--- a.go")
    assert "DEPENDENCY DIFF go.mau.fi/whatsmeow 2375e1751bbd...abcdefabcdef" in prompt
    assert "DEPENDENCY DIFF maunium.net/go/mautrix v0.31.0...v0.32.0" in prompt and "+dep" in prompt


def test_the_notes_and_a_single_file_past_the_cap_are_cut_with_a_note(cfg):
    w = World(OLD_ENOUGH, answers=[verdict("ok")] * 10)
    w.releases = [rel("v0.2610.0", 8, body="N" * 500), rel("v0.2609.0", 40)]
    bu.run(bu.Cfg(**{**cfg.__dict__, "diff_cap": 100}), w.deps(), NOW)
    seen = "".join(p for _, p in w.asked)
    assert "N" * 100 in seen and "N" * 101 not in seen and "[truncated: 400 more characters" in seen
    assert "--- go.mod" in seen and seen.count("[truncated:") > len(w.asked)  # go.mod's patch is past 100 too


def test_a_diff_past_the_cap_is_reviewed_whole_in_parts_and_any_part_holds_it(cfg):
    # v0.2610.0 (2026-10-29) was held because its Signal and mautrix-go diffs ran past the cap
    # and the cut part could not be judged; every file must reach a reviewer whole.
    small = bu.Cfg(**{**cfg.__dict__, "diff_cap": 250})
    w = World(OLD_ENOUGH)
    n = len(bu.parts(small, w.get, {"repo": "mautrix/whatsapp", "tag": "v0.2609.0"}, OLD_ENOUGH[0]))
    assert n >= 2
    w.answers = [verdict("ok")] * n
    bu.run(small, w.deps(), NOW)
    prompts = [p for _, p in w.asked]
    assert len(prompts) == n and commits(cfg) == 2
    assert all("RELEASE NOTES (mautrix/whatsapp" in p and f"of {n}" in p for p in prompts)
    seen = "".join(prompts)
    assert "[truncated" not in seen and "+x := 1" in seen and seen.count("+dep") == 2

    held = bu.Cfg(**{**small.__dict__, "state": cfg.state.with_name("s2.json")})
    (cfg.repo / bu.TOML).write_text(TOML)
    git(cfg.repo, "commit", "-q", "-m", "reset", "--", bu.TOML)
    w2 = World(OLD_ENOUGH, answers=[verdict("ok")] * (n - 1) + [verdict("hold"), verdict("hold")])
    out = bu.run(held, w2.deps(), NOW)
    assert [t for t, _ in w2.asked] == ["sonnet"] * n + ["opus"] and "held" in out[0]
    assert (cfg.repo / bu.TOML).read_text() == TOML


def test_a_dependency_diff_that_cannot_be_fetched_holds_the_bump(cfg):
    w = World(OLD_ENOUGH, answers=[verdict("ok")])
    real = w.get

    def get(url):
        if "tulir/whatsmeow" in url:
            raise OSError("boom")
        return real(url)

    d = w.deps()
    d.get = get
    out = bu.run(cfg, d, NOW)
    assert "retry" in out[0] and w.asked == [] and commits(cfg) == 1


def test_the_model_runs_through_run_tier_with_no_tool_and_read_only(cfg, monkeypatch):
    seen = {}

    def fake(tier, prompt, **kw):
        seen.update(tier=tier.name, **kw)
        return coder.StepResult(prompt, True, "", None, "x", 0)

    monkeypatch.setattr(coder, "run_tier", fake)
    bu.ask_model(cfg, "sonnet", "p")
    assert seen["tier"] == "sonnet" and seen["tools"] == "" and seen["read_only"] is True
    assert seen["cwd"] == cfg.work and cfg.work.is_dir()


def test_a_held_bump_speaks_after_fourteen_days_once(cfg):
    w = World(OLD_ENOUGH, answers=[(False, "usage limit")] * 5)
    bu.run(cfg, w.deps(), NOW)
    for days in (7, 13.9):
        bu.run(cfg, w.deps(), NOW + timedelta(days=days))
    assert [n for n in w.notices if "long-hold" in n[0]] == []
    bu.run(cfg, w.deps(), NOW + timedelta(days=14))
    bu.run(cfg, w.deps(), NOW + timedelta(days=21))
    assert len([n for n in w.notices if n[0] == "bridges-update:whatsapp:long-hold"]) == 1


def test_a_bump_that_lands_clears_the_hold(cfg):
    w = World(OLD_ENOUGH, answers=[(False, "usage limit"), verdict("ok")])
    bu.run(cfg, w.deps(), NOW)
    assert "held_since" in json.loads(cfg.state.read_text())["whatsapp"]
    bu.run(cfg, w.deps(), NOW + timedelta(days=7))
    assert json.loads(cfg.state.read_text())["whatsapp"] == {}


def test_an_unhealthy_bridge_is_rolled_back_with_a_second_commit(cfg):
    w = World(OLD_ENOUGH, answers=[verdict("ok")], apply_results=[(False, "whatsapp: inactive, registered"), (True, "up")])
    out = bu.run(cfg, w.deps(), NOW)
    assert commits(cfg) == 3 and w.applied == 2 and "rolled_back" in out[0]
    assert (cfg.repo / bu.TOML).read_text() == TOML
    assert git(cfg.repo, "log", "-1", "--format=%s") == "revert(bridges): whatsapp back to v0.2609.0\n"
    assert ("bridges-update:whatsapp:v0.2610.0:rolled_back", "whatsapp bridge update v0.2610.0: rolled back", "critical") in w.notices
    bu.run(cfg, w.deps(), NOW + timedelta(days=7))  # the rolled-back tag is not tried again
    assert commits(cfg) == 3 and len(w.asked) == 1


def test_uncommitted_changes_to_the_pin_file_are_left_alone(cfg):
    (cfg.repo / bu.TOML).write_text(TOML + "# a peer's edit\n")
    w = World(OLD_ENOUGH, answers=[verdict("ok")])
    out = bu.run(cfg, w.deps(), NOW)
    assert "dirty" in out[0] and commits(cfg) == 1 and (cfg.repo / bu.TOML).read_text().endswith("# a peer's edit\n")


def test_a_pin_that_does_not_match_its_checksums_is_a_problem_not_a_bump(cfg):
    w = World(OLD_ENOUGH)
    d = w.deps()

    def bad(c, p, t):
        raise bu.UpdateError("MISMATCH")

    d.pin = bad
    out = bu.run(cfg, d, NOW)
    assert "pin_failed" in out[0] and w.audits == 0 and w.notices[0][0].endswith(":pin_failed")


def test_discord_is_announced_once_when_its_first_bridgev2_release_appears(cfg):
    w = World([rel("v0.2609.0", 40)])
    bu.run(cfg, w.deps(), NOW)
    assert w.notices == []  # v0.7.7 is the old architecture
    w.discord_releases = [rel("v0.2610.0", 1), rel("v0.7.7", 90)]
    out = bu.run(cfg, w.deps(), NOW + timedelta(days=1))
    bu.run(cfg, w.deps(), NOW + timedelta(days=8))
    assert [n[0] for n in w.notices] == ["bridges-update:discord:bridgev2"] and "v0.2610.0" in out[-1]


def test_the_health_check_reads_a_real_bridge_db_and_the_status_line(tmp_path):
    import sqlite3

    d = tmp_path / "whatsapp"
    d.mkdir()
    assert bu.logins(d) is None  # no db: unknown, not zero
    con = sqlite3.connect(d / "bridge.db")
    con.execute("CREATE TABLE user_login (id TEXT)")
    con.execute("INSERT INTO user_login VALUES ('a')")
    con.commit()
    con.close()
    assert bu.logins(d) == 1


def test_a_bridge_not_enabled_here_has_nothing_to_check(cfg):
    ok, detail = bu.apply_and_check(cfg, "whatsapp")
    assert ok and "not enabled on this box" in detail


def test_corrupt_state_fails_loudly_and_is_written_atomically(cfg):
    cfg.state.parent.mkdir(parents=True)
    cfg.state.write_text("{nope")
    with pytest.raises(bu.UpdateError):
        bu.load_state(cfg.state)
    bu.save_state(cfg.state, {"a": 1})
    assert bu.load_state(cfg.state) == {"a": 1} and not list(cfg.state.parent.glob("*.tmp"))


def test_the_job_is_registered_like_its_siblings():
    import tomllib

    jobs = tomllib.loads((Path(bu.__file__).with_name("jobs.toml")).read_text())["jobs"]
    job = jobs["bridges-update"]
    assert job["entrypoint"] == "background/bridges_update.py" and job["min_interval"] == "7d"
    assert "soft-budget" in job["gates"] and job["model"] == "sonnet"
    assert (Path(bu.__file__).parent.parent / job["entrypoint"]).is_file()
