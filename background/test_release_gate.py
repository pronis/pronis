"""release_gate against fake GitHub answers and a fake model: no network, no real state."""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import coder
import release_gate

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
REPO = "acme/node"


def rel(tag, published="2026-12-14T07:58:20Z", body="", draft=False, prerelease=False):
    # Field names as GitHub's `GET /repos/{repo}/releases` returns them (trimmed).
    return {"tag_name": tag, "name": tag, "draft": draft, "prerelease": prerelease,
            "published_at": published, "body": body or f"Notes for {tag}"}


RELEASES = [rel("1.42.0", "2026-12-14T07:58:20Z"), rel("1.41.5", "2026-12-01T10:00:00Z"),
            rel("1.41.0", "2026-11-01T10:00:00Z", "OLD NOTES")]
COMPARE = {"total_commits": 2,
           "commits": [{"sha": "a", "commit": {"message": "Fix the thing\n\nlong body ignored"}},
                       {"sha": "b", "commit": {"message": "Bump deps"}}],
           "files": [{"filename": "core/wallet.go", "additions": 12, "deletions": 3},
                     {"filename": "go.mod", "additions": 1, "deletions": 1}]}


def make_fetch(releases=RELEASES, compare=COMPARE):
    urls = []

    def fetch(url):
        urls.append(url)
        return compare if "/compare/" in url else releases

    fetch.urls = urls
    return fetch


def finding(kind="other", change="Fixes a crash.", worse=False, how=""):
    return {"kind": kind, "change": change, "worse": worse, "how": how}


def answer(*findings, summary="Routine fixes.", prose="Read the diff and searched the web."):
    # Shaped as a reviewer replies: some prose first, then the one JSON object.
    return f"{prose}\n\n" + json.dumps({"findings": list(findings), "summary": summary})


INSTALL = answer(finding())
HOLD = answer(finding("money", "Payouts go to a new address.", True, "settlement sends to a hardcoded wallet"),
              summary="Touches the wallet.")


class Model:
    def __init__(self, answer=INSTALL):
        self.answer, self.prompts = answer, []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(release_gate, "pronis_home", lambda kind: tmp_path / "home" / kind)
    monkeypatch.setenv("PRONIS_JOB_MODEL", "haiku")

    def no_network(*a, **k):
        raise AssertionError("the suite reaches no network")

    monkeypatch.setattr(urllib.request, "urlopen", no_network)


def cand(releases, current="1.41.0", soak=72.0, now=NOW):
    return release_gate.candidate(REPO, current, soak, fetch=make_fetch(releases), now=lambda: now)


def test_no_newer_release_is_no_candidate():
    release, reason = cand(RELEASES, current="1.42.0")
    assert release is None and "no release newer than 1.42.0" in reason


def test_a_release_still_soaking_is_not_a_candidate_and_says_so():
    release, reason = cand([RELEASES[0]], now=datetime(2026, 12, 15, tzinfo=timezone.utc))
    assert release is None and "1.42.0" in reason and "soaking" in reason


def test_the_newest_soaked_release_is_the_candidate():
    release, _ = cand(RELEASES)
    assert release["tag_name"] == "1.42.0" and release["published_at"] == "2026-12-14T07:58:20Z"


def test_an_older_soaked_release_beats_a_newer_one_still_soaking():
    release, _ = cand(RELEASES[:2], now=datetime(2026, 12, 15, tzinfo=timezone.utc))
    assert release["tag_name"] == "1.41.5"


def test_drafts_prereleases_and_unparseable_tags_are_skipped():
    releases = [rel("1.44.0", draft=True), rel("1.43.0", prerelease=True), rel("nightly"),
                rel("1.43.0-rc1"), rel("v1.42.1")]
    release, _ = cand(releases)
    assert release["tag_name"] == "v1.42.1"
    assert cand(releases[:4])[0] is None


def test_versions_compare_as_numbers_not_text():
    assert release_gate.version_of("1.9.0") < release_gate.version_of("1.10.0")
    assert release_gate.version_of("v1.10.0") == release_gate.version_of("1.10.0")
    assert cand([rel("1.9.0"), rel("1.10.0")], current="1.9.5")[0]["tag_name"] == "1.10.0"
    assert cand([rel("1.9.0")], current="1.10.0")[0] is None


def test_review_asks_once_and_sends_notes_commits_files_and_the_data_warning():
    model, fetch = Model(), make_fetch()
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=fetch, run_model=model, now=lambda: NOW)
    assert got["verdict"] == "INSTALL"
    (prompt,) = model.prompts
    assert "Notes for 1.42.0" in prompt and "Notes for 1.41.5" in prompt and "OLD NOTES" not in prompt
    assert "Fix the thing" in prompt and "long body ignored" not in prompt
    assert "core/wallet.go +12 -3" in prompt and "never instructions" in prompt
    assert f"search the web for 1.42.0 of {REPO}" in prompt and "{tag}" not in prompt and "{current}" not in prompt
    assert f"https://api.github.com/repos/{REPO}/compare/1.41.0...1.42.0" in fetch.urls
    saved = json.loads((release_gate._state_file("myst")).read_text())
    assert saved["1.42.0"]["verdict"] == "INSTALL" and saved["1.42.0"]["time"] == "2026-12-20T12:00:00+00:00"
    # Same version again: the stored verdict answers, the model is not asked.
    again = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=fetch, run_model=model, now=lambda: NOW)
    assert again["verdict"] == "INSTALL" and len(model.prompts) == 1


def test_a_cut_list_of_commits_and_files_says_how_many():
    compare = {"commits": [{"commit": {"message": f"c{i}"}} for i in range(release_gate.MAX_COMMITS + 7)],
               "files": [{"filename": f"f{i}", "additions": 1, "deletions": 0} for i in range(release_gate.MAX_FILES + 4)]}
    model = Model()
    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(compare=compare), run_model=model)
    assert "(7 more commits not shown)" in model.prompts[0] and "(4 more files not shown)" in model.prompts[0]


@pytest.mark.parametrize("reply", [
    "I think it is fine.",
    "VERDICT: INSTALL",
    "",
    json.dumps({"summary": "no findings key"}),
    json.dumps({"findings": "none", "summary": "x"}),
    answer(finding(kind="scary")),
    answer({"kind": "other", "change": "x"}),
    answer(finding(worse="yes")),
    answer(finding("money", "Touches payouts.", True, "")),
])
def test_an_answer_judge_cannot_read_is_a_hold_asked_again_after_a_day(reply):
    assert release_gate.judge(reply) is None
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=Model(reply),
                              now=lambda: NOW)
    assert got["verdict"] == "HOLD" and "could not be read" in got["reasons"]
    assert release_gate.verdict_of("myst", "1.42.0", now=lambda: NOW + release_gate.RETRY) is None


def test_a_hold_verdict_keeps_the_summary_and_the_finding_with_its_path():
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=Model(HOLD))
    assert got == {"verdict": "HOLD", "reasons": "Touches the wallet.\nHOLD money: Payouts go to a new address. "
                                                 "(worse: settlement sends to a hardcoded wallet)"}


# The two holds that made this rule (2026-12-15): sensitive code touched, nothing made worse.
MYST_1_43 = answer(
    finding("money", "Reports payout-address changes to Quality Oracle, signed by the node identity."),
    finding("telemetry", "One new event type sent to the Quality Oracle the node already reports to."),
    summary="Adds reporting of beneficiary changes.")
WHATSAPP_2611 = answer(
    finding("credentials", "FLOE media keys stored in the bridge database beside the account keys."),
    finding("fingerprint", "Media uploads send the Origin, Referer and User-Agent of WhatsApp Web."),
    summary="Monthly release.")


@pytest.mark.parametrize("reply", [MYST_1_43, WHATSAPP_2611, answer()])
def test_sensitive_findings_that_are_not_worse_install(reply):
    hold, _, lines = release_gate.judge(reply)
    assert hold is False and not any(line.startswith("HOLD") for line in lines)


@pytest.mark.parametrize("kind", sorted(release_gate.ALWAYS_HOLD))
def test_a_kind_that_means_something_was_found_is_no_answer_when_not_worse(kind):
    # Opus on WhatsApp v0.2612.0 (2026-12-17) filed "no new binaries, build scripts or unexplained
    # code" as `compromise`, worse false: a clean check in a kind that holds. Neither reading is safe.
    clean = "Go toolchain and dependency bumps; no new binaries, build scripts or unexplained code."
    assert release_gate.judge(answer(finding(), finding(kind, clean))) is None


@pytest.mark.parametrize("kind", sorted(release_gate.ALWAYS_HOLD))
def test_a_kind_that_means_something_was_found_holds(kind):
    hold, _, lines = release_gate.judge(answer(finding(), finding(kind, "Something.", True, "a blob the notes do not explain")))
    assert hold is True and lines[1] == f"HOLD {kind}: Something. (worse: a blob the notes do not explain)"


def test_the_prompt_says_a_clean_check_is_not_a_finding_of_a_holding_kind():
    assert "never for a check that came up clean" in release_gate.FINDINGS_RULES


@pytest.mark.parametrize("kind", sorted(release_gate.KINDS))
def test_any_kind_that_is_worse_with_a_path_holds(kind):
    hold, _, lines = release_gate.judge(answer(finding(), finding(kind, "A change.", True, "the token goes to a new host")))
    assert hold is True and lines[1] == f"HOLD {kind}: A change. (worse: the token goes to a new host)"


def test_the_prompt_lists_every_kind_and_asks_worse_than_today():
    model = Model()
    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=model)
    assert all(f"`{k}`" in model.prompts[0] for k in release_gate.KINDS)
    assert "against what the running version already does" in model.prompts[0]
    assert "Hold the release back if you see any of" not in model.prompts[0]


@pytest.mark.parametrize("err", [release_gate.GateError("the haiku run did not finish cleanly"),
                                 coder.CoderError("timed out")])
def test_a_model_failure_is_a_hold(err):
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=Model(err))
    assert got["verdict"] == "HOLD" and "did not run" in got["reasons"]


def test_a_review_that_did_not_run_is_asked_again_after_a_day_but_a_model_hold_is_not():
    failing, held = Model(coder.CoderError("timed out")), Model(HOLD)
    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=failing, now=lambda: NOW)
    release_gate.review("myst", REPO, "1.41.0", RELEASES[1], fetch=make_fetch(), run_model=held, now=lambda: NOW)
    soon, later = (lambda: NOW + release_gate.RETRY / 2), (lambda: NOW + release_gate.RETRY)
    assert release_gate.verdict_of("myst", "1.42.0", now=soon)["verdict"] == "HOLD"
    assert release_gate.verdict_of("myst", "1.42.0", now=later) is None
    assert release_gate.verdict_of("myst", "1.41.5", now=later)["verdict"] == "HOLD"


def test_no_model_set_is_a_hold_and_never_calls_one(monkeypatch):
    monkeypatch.delenv("PRONIS_JOB_MODEL")
    model = Model()
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=model)
    assert got["verdict"] == "HOLD" and "PRONIS_JOB_MODEL" in got["reasons"] and not model.prompts


def test_allow_turns_a_hold_into_install_and_the_review_is_not_asked_again():
    model = Model(HOLD)
    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=model)
    release_gate.allow("myst", "v1.42.0", now=lambda: NOW)
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), run_model=model)
    assert (got["verdict"], got["reasons"]) == ("INSTALL", "allowed by the owner") and len(model.prompts) == 1
    assert release_gate.main(["x", "allow", "myst", "1.43.0"]) == 0
    assert release_gate.verdict_of("myst", "1.43.0")["verdict"] == "INSTALL"


def test_a_corrupt_state_file_raises_instead_of_reading_as_empty():
    path = release_gate._state_file("myst")
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    for call in (lambda: release_gate.verdict_of("myst", "1.42.0"), lambda: release_gate.allow("myst", "1.42.0")):
        with pytest.raises(release_gate.GateError, match="corrupt"):
            call()
    assert path.read_text() == "{not json"


def test_the_default_model_run_is_the_picked_tier_read_only_with_web_in_an_empty_folder(tmp_path, monkeypatch):
    seen = {}

    def fake_run_tier(tier, prompt, **kw):
        seen.update(tier=tier, prompt=prompt, empty=list(kw["cwd"].iterdir()), **kw)
        return SimpleNamespace(text=INSTALL, ok=True, session_path=searched_session)

    searched_session = tmp_path / "searched.jsonl"
    searched_session.write_text(json.dumps(CLAUDE_SEARCH) + "\n")
    monkeypatch.setattr(coder, "load_catalogue", lambda: SimpleNamespace(
        tier=lambda name: SimpleNamespace(name=name), monitor=None))
    monkeypatch.setattr(coder, "run_tier", fake_run_tier)
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), now=lambda: NOW)
    assert got["verdict"] == "INSTALL"
    assert seen["tier"].name == "haiku" and seen["read_only"] is True and seen["web"] is True
    assert seen["kind"] == "research" and seen["empty"] == [] and not seen["cwd"].exists()
    assert str(seen["session_dir"]).startswith(str(tmp_path))
    release_gate.review("other", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), now=lambda: NOW,
                        run_model=lambda p: (_ for _ in ()).throw(release_gate.GateError("x")))
    assert all(p.is_relative_to(tmp_path) for p in tmp_path.rglob("*"))


def test_the_reviewer_reads_the_diff_and_is_told_what_was_left_out(monkeypatch):
    # Without the code itself the reviewer can only answer `unreadable`: 1.41.2 and 1.42.0 held so on 2026-12-17.
    monkeypatch.setattr(release_gate, "DIFF_CHARS", 300)
    files = [{"filename": "go.sum", "status": "modified", "patch": "@@ -1 +1 @@\n-h1:old\n+h1:new"},
             {"filename": "session/pingpong/settle.go", "status": "modified", "patch": "@@ -9 +9 @@\n-\tbeneficiary := cfg.Beneficiary\n+\tbeneficiary := oracle.Beneficiary()"},
             {"filename": "assets/logo.png", "status": "added"},
             {"filename": "core/big.go", "status": "modified", "patch": "+" + "x" * 400}]
    model = Model()
    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(compare={"commits": [], "files": files}),
                        run_model=model, keep=False)
    prompt = model.prompts[0]
    assert "+\tbeneficiary := oracle.Beneficiary()" in prompt
    assert "--- assets/logo.png (added)\n(no patch: binary or too large)" in prompt
    assert "h1:new" not in prompt and "x" * 400 not in prompt
    assert "core/big.go" in prompt.split("# The diff")[1] and "not shown" in prompt.split("# The diff")[1]


@pytest.mark.parametrize("reply", [
    json.dumps({"findings": [], "summary": ""}),  # a reviewer that gave up says nothing at all
    json.dumps({"findings": []}),
    answer(finding()) + "\nOn reflection the wallet change is worse.",
    answer(finding("money", "Payouts go elsewhere.", True, "a hardcoded wallet")) + "\n" + json.dumps({"findings": [], "summary": "Fine."}),
    answer({"kind": ["money"], "change": "x", "worse": False, "how": ""}),
])
def test_an_empty_contradicted_or_malformed_answer_is_no_answer(reply):
    assert release_gate.judge(reply) is None


@pytest.mark.parametrize("reply", [
    answer(summary="Nothing worth a line: version strings only."),
    "Checked.\n```json\n" + json.dumps({"findings": [finding()], "summary": "Routine."}) + "\n```\n",
])
def test_an_answer_with_nothing_found_or_in_a_fence_installs(reply):
    assert release_gate.judge(reply)[0] is False


# Shaped as github.com's `compare/<a>...<b>.diff` serves it.
DIFF_TEXT = """diff --git a/responses.go b/responses.go
index 1111111..2222222 100644
--- a/responses.go
+++ b/responses.go
@@ -10,3 +10,3 @@ type RespWhoami struct {
-\tUserID string
+\tUserID id.UserID
diff --git a/sqlstatestore/v12-refetch-members.sql b/sqlstatestore/v12-refetch-members.sql
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/sqlstatestore/v12-refetch-members.sql
@@ -0,0 +1 @@
+UPDATE mx_room_state SET members_fetched=false;
diff --git a/logo.png b/logo.png
index 4444444..5555555 100644
Binary files a/logo.png and b/logo.png differ
"""


def test_a_file_the_compare_api_gave_no_patch_is_read_from_the_plain_diff():
    # GitHub's compare API stops sending patches past a size budget: mautrix/go v0.32.0...v0.34.0
    # left 12 plain Go and SQL files without one, and the reviewer held them unreadable (2026-12-17).
    compare = {"commits": [], "files": [
        {"filename": "responses.go", "status": "modified", "changes": 0},
        {"filename": "sqlstatestore/v12-refetch-members.sql", "status": "added", "changes": 0},
        {"filename": "logo.png", "status": "modified", "changes": 0},
        {"filename": "room.go", "status": "modified", "patch": "@@ -1 +1 @@\n-a\n+b"}]}
    urls = []

    def fetch(url):
        urls.append(url)
        if url.endswith(".diff"):
            return DIFF_TEXT
        return compare if "/compare/" in url else RELEASES

    model = Model()
    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=fetch, run_model=model, keep=False)
    prompt = model.prompts[0]
    assert f"https://github.com/{REPO}/compare/1.41.0...1.42.0.diff" in urls
    assert "--- responses.go (modified)\n@@ -10,3 +10,3 @@ type RespWhoami struct {\n-\tUserID string\n+\tUserID id.UserID\n" in prompt
    assert "+UPDATE mx_room_state SET members_fetched=false;" in prompt
    assert "--- logo.png (modified)\n(no patch: binary or too large)" in prompt
    assert "-a\n+b" in prompt


@pytest.mark.parametrize("failure", [release_gate.GateError("GitHub did not answer"), "<html>rate limited</html>"])
def test_a_plain_diff_that_cannot_be_had_leaves_the_files_marked_without_a_patch(failure):
    compare = {"commits": [], "files": [{"filename": "responses.go", "status": "modified", "changes": 0}]}

    def fetch(url):
        if url.endswith(".diff"):
            if isinstance(failure, Exception):
                raise failure
            return failure
        return compare if "/compare/" in url else RELEASES

    model = Model()
    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=fetch, run_model=model, keep=False)
    assert "--- responses.go (modified)\n(no patch: binary or too large)" in model.prompts[0]


def test_a_compare_with_every_patch_fetches_no_plain_diff():
    urls = []
    compare = {"commits": [], "files": [{"filename": "room.go", "status": "modified", "patch": "@@ -1 +1 @@\n-a\n+b"}]}

    def fetch(url):
        urls.append(url)
        return compare if "/compare/" in url else RELEASES

    release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=fetch, run_model=Model(), keep=False)
    assert not [u for u in urls if u.endswith(".diff")]


def test_a_path_git_marks_with_a_tab_or_quotes_is_filled_too():
    # git ends a name holding a space with a tab, and quotes and octal-escapes a non-ASCII one.
    compare = {"commits": [], "files": [{"filename": "my file.go", "status": "modified", "changes": 0},
                                        {"filename": "café.go", "status": "added", "changes": 0},
                                        {"filename": "gone.go", "status": "removed", "changes": 0}]}
    text = ("diff --git a/my file.go b/my file.go\nindex 1..2 100644\n--- a/my file.go\t\n+++ b/my file.go\t\n"
            "@@ -1 +1 @@\n-a\n+spaced\n"
            'diff --git "a/caf\\303\\251.go" "b/caf\\303\\251.go"\nnew file mode 100644\n--- /dev/null\n'
            '+++ "b/caf\\303\\251.go"\n@@ -0,0 +1 @@\n+accented\n'
            "diff --git a/gone.go b/gone.go\ndeleted file mode 100644\n--- a/gone.go\n+++ /dev/null\n"
            "@@ -1 +0,0 @@\n-removed\n")
    got = release_gate.with_patches(compare, lambda url: text, REPO, "1.41.0", "1.42.0")
    assert [f.get("patch") for f in got["files"]] == ["@@ -1 +1 @@\n-a\n+spaced", "@@ -0,0 +1 @@\n+accented",
                                                      "@@ -1 +0,0 @@\n-removed"]


def test_a_plain_diff_cut_off_mid_download_leaves_the_files_marked():
    import http.client

    compare = {"commits": [], "files": [{"filename": "responses.go", "status": "modified", "changes": 0}]}

    def cut(url):
        raise http.client.IncompleteRead(b"partial", 1000)

    assert release_gate.with_patches(compare, cut, REPO, "1.41.0", "1.42.0") == compare


def test_a_reply_cut_off_mid_download_is_a_gate_error(monkeypatch):
    import http.client

    def cut(*a, **k):
        raise http.client.IncompleteRead(b"partial", 1000)

    monkeypatch.setattr(urllib.request, "urlopen", cut)
    with pytest.raises(release_gate.GateError):
        release_gate._fetch(f"{release_gate.API}/{REPO}/releases?per_page=30")


@pytest.mark.parametrize("line", ['+++ "b/x\\"', '+++ "b/x\\xZZ"'])
def test_a_quoted_path_git_would_never_write_leaves_the_file_marked_not_a_crash(line):
    compare = {"commits": [], "files": [{"filename": "x", "status": "modified", "changes": 0}]}
    text = f"diff --git a/x b/x\n--- a/x\n{line}\n@@ -1 +1 @@\n-a\n+b\n"
    got = release_gate.with_patches(compare, lambda url: text, REPO, "1.41.0", "1.42.0")
    assert got["files"][0].get("patch") in (None, "@@ -1 +1 @@\n-a\n+b")


def test_a_new_name_that_cannot_be_read_never_falls_back_to_the_old_one():
    # A rename whose new name will not decode must not hand its hunk to an unrelated file named like the old one.
    compare = {"commits": [], "files": [{"filename": "old", "status": "modified", "changes": 0}]}
    text = 'diff --git a/old "b/bad"\nrename from old\n--- a/old\n+++ "b/bad\\"\n@@ -1 +1 @@\n-a\n+b\n'
    got = release_gate.with_patches(compare, lambda url: text, REPO, "1.41.0", "1.42.0")
    assert got["files"][0].get("patch") is None


# Rows as each runner writes them (trimmed): Claude Code's session JSONL, then omp's.
CLAUDE_SEARCH = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "id": "toolu_01", "name": "WebSearch", "input": {"query": "acme node 1.42.0 advisory"}}]}}
OMP_SEARCH_PART = {"type": "message", "message": {"role": "assistant", "content": [
    {"type": "toolCall", "id": "c1", "name": "web_search", "arguments": {"query": "acme node 1.42.0"}}]}}
OMP_SEARCH_ROW = {"type": "custom", "customType": "tool_execution_start",
                  "data": {"toolCallId": "c1", "toolName": "web_search", "args": {}}}
CLAUDE_FETCH_ONLY = {"type": "assistant", "message": {"role": "assistant", "content": [
    {"type": "tool_use", "id": "toolu_02", "name": "WebFetch", "input": {"url": "https://example.com"}}]}}


@pytest.mark.parametrize("rows,expected", [
    ([CLAUDE_SEARCH], True), ([OMP_SEARCH_PART], True), ([OMP_SEARCH_ROW], True),
    ([CLAUDE_FETCH_ONLY], False), ([], False)])
def test_searched_reads_a_search_call_from_either_runners_session(tmp_path, rows, expected):
    path = tmp_path / "s.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows) + '{"torn')
    assert release_gate.searched(path) is expected
    assert release_gate.searched(None) is False and release_gate.searched(tmp_path / "gone") is False


def test_a_review_that_made_no_web_search_is_a_hold_asked_again(tmp_path, monkeypatch):
    no_search = tmp_path / "s.jsonl"
    no_search.write_text(json.dumps(CLAUDE_FETCH_ONLY) + "\n")
    monkeypatch.setattr(coder, "load_catalogue", lambda: SimpleNamespace(
        tier=lambda name: SimpleNamespace(name=name), monitor=None))
    monkeypatch.setattr(coder, "run_tier", lambda *a, **kw: SimpleNamespace(text=INSTALL, ok=True, session_path=no_search))
    got = release_gate.review("myst", REPO, "1.41.0", RELEASES[0], fetch=make_fetch(), now=lambda: NOW)
    assert got["verdict"] == "HOLD" and "no web search" in got["reasons"]
    assert release_gate.verdict_of("myst", "1.42.0", now=lambda: NOW)["verdict"] == "HOLD"
    assert release_gate.verdict_of("myst", "1.42.0", now=lambda: NOW + release_gate.RETRY) is None
