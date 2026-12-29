"""The coding lane's look step: a goal in an empty repository looks for a project to
build on before the planner runs (docs/coding-lane.md, "Looking first"; D.211).

Nothing here reaches the network: every GitHub answer comes from a fake `http`."""

from __future__ import annotations

import dataclasses
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import coder  # noqa: E402

REAL_HTTP_GET = coder._http_get  # the fixture below replaces it for every test


@pytest.fixture(autouse=True)
def no_network(monkeypatch) -> None:
    """A test that forgot its fake fails here instead of asking GitHub."""
    def refuse(url: str) -> tuple[int, bytes]:
        raise AssertionError(f"a test reached the network: {url}")

    monkeypatch.setattr(coder, "_http_get", refuse)
    # and git, for the fetch of a chosen project, reaches only a local stand-in.
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")


def git_repo(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str]:
    root = tmp_path / "repo"
    root.mkdir()
    coder.git(root, "init", "-q")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    if files:
        return root, coder.commit(root, "start")
    return root, coder.git(root, "commit-tree", coder.EMPTY_TREE, "-m", "empty").strip()


# --- the trigger -------------------------------------------------------------------


def test_an_empty_start_looks_first(tmp_path: Path) -> None:
    root, base = git_repo(tmp_path, {})
    assert coder.is_empty_start(root, base)


def test_a_readme_licence_and_git_dotfiles_still_count_as_empty(tmp_path: Path) -> None:
    root, base = git_repo(tmp_path, {"README.md": "# wiki\n", "LICENSE": "MIT\n", ".gitignore": "build/\n"})
    assert coder.is_empty_start(root, base)


def test_a_repository_with_code_never_looks(tmp_path: Path) -> None:
    root, base = git_repo(tmp_path, {"README.md": "# wiki\n", "src/main.cpp": "int main() {}\n"})
    assert not coder.is_empty_start(root, base)


# --- the answer --------------------------------------------------------------------


GOOD = "https://github.com/acme/starter"


def answer(verdict: str = "FORK", chosen: str = GOOD, candidates: list[dict] | None = None) -> str:
    """A reply shaped like a local model's: prose, then the JSON object last."""
    if candidates is None:
        candidates = [
            {"url": GOOD, "licence": "MIT", "covers": "the editor, the storage", "lacks": "search"},
            {"url": "https://github.com/other/project", "licence": "Apache-2.0", "covers": "a wiki", "lacks": "markdown"},
            {"url": "https://example.org/a-tutorial", "licence": "CC0", "covers": "a tutorial", "lacks": "code"},
        ]
    return "I searched GitHub.\n" + json.dumps({"candidates": candidates, "verdict": verdict, "chosen": chosen})


def test_a_good_answer_parses() -> None:
    parsed = coder.parse_look(answer())
    assert parsed["verdict"] == "FORK" and parsed["chosen"] == GOOD
    assert len(parsed["candidates"]) == 3
    assert parsed["candidates"][0] == {"url": GOOD, "licence": "MIT", "covers": "the editor, the storage",
                                       "lacks": "search"}


@pytest.mark.parametrize(("text", "reason"), [
    ("no JSON at all", "no JSON object"),
    (answer(candidates=[{"url": GOOD, "licence": "MIT", "covers": "a", "lacks": "b"}]), "three candidates"),
    (answer(verdict="ADOPT"), "verdict"),
    (answer(chosen="https://github.com/elsewhere/thing"), "one of the three"),
])
def test_a_malformed_answer_is_refused_with_its_reason(text: str, reason: str) -> None:
    with pytest.raises(coder.CoderError, match=reason):
        coder.parse_look(text)


def test_build_needs_no_chosen_url() -> None:
    assert coder.parse_look(answer(verdict="BUILD", chosen=""))["verdict"] == "BUILD"


# --- the checks against GitHub -----------------------------------------------------


def github(repos: dict[str, dict], pages: tuple[str, ...] = ("https://example.org/a-tutorial",),
           down: dict[str, int] | None = None):
    """GitHub's API for `repos` (`owner/name` -> its fields) and any other page in `pages`;
    a URL in `down` gives no answer (status 0) that many times first."""
    asked: list[str] = []
    down = dict(down or {})

    def http(url: str) -> tuple[int, bytes]:
        asked.append(url)
        if down.get(url, 0) > 0:
            down[url] -= 1
            return 0, b""
        prefix = "https://api.github.com/repos/"
        if url.startswith(prefix):
            name = url.removeprefix(prefix)
            if name in repos:
                return 200, json.dumps({"full_name": name, "default_branch": "main", "pushed_at": "2026-11-26T08:00:00Z",
                                        "clone_url": f"https://github.com/{name}.git", **repos[name]}).encode()
            return 404, b'{"message": "Not Found"}'
        return (200, b"<html>") if url in pages else (404, b"")

    http.asked = asked  # type: ignore[attr-defined]
    return http


MIT = {"license": {"spdx_id": "MIT"}, "size": 2_000}
RULES = coder.LookRules()


def test_a_good_fork_is_checked_against_github_and_keeps_githubs_licence() -> None:
    http = github({"acme/starter": MIT, "other/project": {"license": {"spdx_id": "Apache-2.0"}, "size": 9}})
    checked = coder.check_look(coder.parse_look(answer()), RULES, http=http)
    assert checked["repo"] == {"full_name": "acme/starter", "licence": "MIT", "size_kb": 2_000,
                               "default_branch": "main", "clone_url": "https://github.com/acme/starter.git"}
    # Every candidate was looked up, and none twice.
    asked = http.asked  # type: ignore[attr-defined]
    assert len(asked) == len(set(asked)) == 3


def test_a_candidate_url_that_does_not_resolve_is_refused() -> None:
    http = github({"acme/starter": MIT})  # other/project answers 404
    with pytest.raises(coder.CoderError, match="other/project.*does not resolve"):
        coder.check_look(coder.parse_look(answer()), RULES, http=http)


def test_a_gpl_repository_is_refused_whatever_the_model_said_its_licence_was() -> None:
    http = github({"acme/starter": {"license": {"spdx_id": "GPL-3.0"}, "size": 10}, "other/project": MIT})
    with pytest.raises(coder.CoderError, match="GPL-3.0.*not one of"):
        coder.check_look(coder.parse_look(answer()), RULES, http=http)


def test_a_repository_with_no_licence_is_refused() -> None:
    http = github({"acme/starter": {"license": None, "size": 10}, "other/project": MIT})
    with pytest.raises(coder.CoderError, match="no licence"):
        coder.check_look(coder.parse_look(answer()), RULES, http=http)


def test_a_repository_over_the_size_limit_is_refused() -> None:
    http = github({"acme/starter": {**MIT, "size": 900_000}, "other/project": MIT})
    with pytest.raises(coder.CoderError, match="900000 KB.*limit"):
        coder.check_look(coder.parse_look(answer()), coder.LookRules(max_size_mb=100), http=http)


def test_a_chosen_project_off_github_is_refused() -> None:
    off = "https://example.org/a-tutorial"
    http = github({"acme/starter": MIT, "other/project": MIT})
    with pytest.raises(coder.CoderError, match="not a GitHub repository"):
        coder.check_look(coder.parse_look(answer(chosen=off)), RULES, http=http)


def test_build_still_checks_its_candidates_resolve_and_names_no_repo() -> None:
    http = github({"acme/starter": MIT, "other/project": MIT})
    checked = coder.check_look(coder.parse_look(answer(verdict="BUILD", chosen="")), RULES, http=http)
    assert checked["verdict"] == "BUILD" and "repo" not in checked


def test_the_permissive_set_and_size_limit_are_catalogue_settings(tmp_path: Path) -> None:
    text = coder.TIERS.read_text(encoding="utf-8")
    edited = text
    for key, value in (("licences", '["MIT"]'), ("max_size_mb", "5"), ("tries", "1"), ("fetch_timeout_s", "30"),
                       ("check_tries", "4"), ("check_wait_s", "0")):
        # Only `[look]`'s keys: `[lane]` has a check_tries of its own.
        head, _, look = edited.partition("\n[look]\n")
        body, sep, tail = look.partition("\n[")
        body, n = re.subn(rf"(?m)^{key} = .*$", f"{key} = {value}", body)
        assert n == 1, key
        edited = f"{head}\n[look]\n{body}{sep}{tail}"
    path = tmp_path / "tiers.toml"
    path.write_text(edited, encoding="utf-8")
    look = coder.load_catalogue(path).look
    assert look == coder.LookRules(licences=("MIT",), max_size_mb=5, tries=1, fetch_timeout_s=30,
                                 check_tries=4, check_wait_s=0)
    # The tracked catalogue keeps the defaults.
    assert coder.load_catalogue(coder.TIERS).look == coder.LookRules()
    assert {"MIT", "Apache-2.0", "BSD-3-Clause"} <= set(coder.LookRules().licences)
    assert "GPL-3.0" not in coder.LookRules().licences


# --- the look step in the lane -----------------------------------------------------


from test_coder import catalogue, fake_claude, host_side  # noqa: E402

LOOK_MARK = "You are the first step of an automated coding run"
PLAN = {"check": "test -f draw.txt", "tasks": [{"title": "draw", "tier": "haiku", "instruction": "write draw.txt"}]}


def omp_session(final: str) -> str:
    """An omp read-only run that read one URL and then said `final`, in omp's own row shapes."""
    rows = [
        {"type": "session", "version": 3, "id": "p1"},
        {"type": "message", "message": {"role": "assistant", "content": [
            {"type": "toolCall", "id": "c1", "name": "read", "arguments": {"path": "README.md"}}]}},
        {"type": "message", "message": {"role": "toolResult", "toolCallId": "c1", "toolName": "read",
                                        "content": [{"type": "text", "text": "# wiki"}], "isError": False}},
        {"type": "message", "message": {"role": "assistant", "content": [{"type": "text", "text": final}]}},
    ]
    return "\n".join(json.dumps(r) for r in rows) + "\n"


STOPPED = object()


def look_lane(tmp_path: Path, monkeypatch, *, looks: list, files: dict[str, str] | None = None,
              web: bool = True, repos: dict[str, dict] | None = None, planner: str = "omp-x", coder_tier: str = "",
              rules: coder.LookRules | None = None, down: dict[str, int] | None = None,
              written: list[str] | None = None, asked: list | None = None):
    """A lane whose planner is an omp tier: each look run answers the next of `looks` (a reply,
    or None for a run that crashed, or STOPPED for one that read and was stopped before answering),
    the planner then plans `PLAN`; claude does the rest. The tool-less writer answers `written`."""
    claude = fake_claude(PLAN, act=lambda model, prompt, cwd: (cwd / "draw.txt").write_text("x") and "drew")
    omp_calls: list[tuple[str, list[str]]] = []

    def runner(argv, **kwargs):
        if "--session-dir" not in argv:
            return claude(argv, **kwargs)
        role = "look" if LOOK_MARK in argv[-1] else "plan"
        omp_calls.append((role, list(argv)))
        session_dir = host_side(argv, argv[argv.index("--session-dir") + 1])
        session_dir.mkdir(parents=True, exist_ok=True)
        said = json.dumps(PLAN) if role == "plan" else looks[sum(r == "look" for r, _ in omp_calls) - 1]
        if said is None:
            return subprocess.CompletedProcess(argv, 1, "502 no model answers", "")
        if said is STOPPED:
            (session_dir / f"run-{len(omp_calls)}.jsonl").write_text(omp_session(""), encoding="utf-8")
            return subprocess.CompletedProcess(argv, 1, "stopped by the run monitor: step_budget, 31 > 30", "")
        (session_dir / f"run-{len(omp_calls)}.jsonl").write_text(omp_session(said), encoding="utf-8")
        return subprocess.CompletedProcess(argv, 0, said, "")

    monkeypatch.setattr(coder, "pasta_problem", lambda: None)

    def write(prompt, *, model, timeout, **_):
        (asked if asked is not None else []).append((model, prompt))
        return (written or []).pop(0)

    monkeypatch.setattr(coder, "ask_model", write)
    if repos is None:
        (tmp_path / "gh").mkdir()
        url, _ = upstream(tmp_path / "gh")
        repos = {"acme/starter": {**MIT, "clone_url": url}, "other/project": {**MIT, "clone_url": url}}
    monkeypatch.setattr(coder, "_http_get", github(repos, down=down))
    root, _ = git_repo(tmp_path, files if files is not None else {"README.md": "# wiki\n"})
    tiers = {**catalogue().tiers, "omp-x": coder.Tier("omp-x", "omp", "hai/any-local", "x")}
    lane = dataclasses.replace(catalogue(), tiers=tiers, planner=planner or catalogue().planner)
    lane = lane.pin(coder=coder_tier) if coder_tier else lane
    lane = dataclasses.replace(lane, look=rules) if rules else lane
    result = coder.orchestrate("a self-hosted wiki", cwd=root, session_dir=tmp_path / "s", catalogue=lane,
                               runner=runner, web=web)
    return result, omp_calls, root


def test_a_cloud_planner_with_a_local_coder_looks_on_the_coder(tmp_path: Path, monkeypatch) -> None:
    # The lane's usual greenfield setup: a cloud planner, the Tiiny pinned to code. The search
    # is the local model's (the owner, 2026-12-04), so it runs on the pinned omp coder.
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[answer()], planner="", coder_tier="omp-x")
    assert calls and calls[0][0] == "look"
    assert result.look["verdict"] == "FORK" and "start" in result.look
    assert "--model=hai/any-local" in calls[0][1] or "hai/any-local" in " ".join(calls[0][1])


def test_no_omp_tier_at_all_skips_the_look_and_says_why(tmp_path: Path, monkeypatch) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[], planner="")
    assert not calls
    assert result.look["verdict"] == "BUILD" and "omp" in result.look["skipped"]


def tools_of(argv: list[str]) -> str:
    return next(a for a in argv if a.startswith("--tools=")).removeprefix("--tools=")


def test_a_goal_in_an_empty_repository_looks_first_and_the_planner_hears_what_was_found(
    tmp_path: Path, monkeypatch
) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[answer()])
    assert [role for role, _ in calls] == ["look", "plan"]
    look_argv, plan_argv = calls[0][1], calls[1][1]
    # The look searches; the planner keeps its own read-only tools.
    assert tools_of(look_argv) == "read,glob,grep,web_search"
    assert tools_of(plan_argv) == coder.OMP_READER_TOOLS
    prompt = look_argv[-1]
    assert "Follow this skill, look-first" in prompt and "a self-hosted wiki" in prompt
    # It is told what code will check, so it does not learn the limits by failing them.
    assert "Apache-2.0" in prompt and "1000 MB" in prompt and "api.github.com/search/repositories" in prompt
    # GitHub's default search never reads a README, where a collection of samples names its parts.
    assert "in:name,description,topics,readme" in prompt
    assert result.look["verdict"] == "FORK" and result.look["repo"]["full_name"] == "acme/starter"
    assert [p.get("role") for p in result.planning][:1] == ["look"]
    planned = plan_argv[-1]
    assert "acme/starter" in planned and "the editor, the storage" in planned and "search" in planned


def test_a_refused_answer_is_sent_back_once_with_its_reason(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "gh").mkdir()
    url, _ = upstream(tmp_path / "gh")
    gpl = {"acme/starter": {"license": {"spdx_id": "GPL-3.0"}, "size": 10}, "other/project": {**MIT, "clone_url": url}}
    good = answer(chosen="https://github.com/other/project")
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[answer(), good], repos=gpl)
    looks = [argv for role, argv in calls if role == "look"]
    assert len(looks) == 2
    assert "Your previous answer was refused: acme/starter is licensed GPL-3.0" in looks[1][-1]
    assert result.look["verdict"] == "FORK" and result.look["repo"]["full_name"] == "other/project"


STARTER_API = "https://api.github.com/repos/acme/starter"
QUICK = coder.LookRules(check_wait_s=0)


def test_a_url_that_gives_no_answer_is_asked_again() -> None:
    http = github({"acme/starter": MIT, "other/project": MIT}, down={STARTER_API: 2})
    checked = coder.check_look(coder.parse_look(answer()), QUICK, http=http)
    assert checked["repo"]["full_name"] == "acme/starter"
    assert http.asked.count(STARTER_API) == 3


def test_a_url_that_never_answers_is_the_network_not_the_model() -> None:
    http = github({"acme/starter": MIT, "other/project": MIT}, down={STARTER_API: 9})
    with pytest.raises(coder.LookUnreachable, match="could not be checked .nothing answered, 3 tries"):
        coder.check_look(coder.parse_look(answer()), QUICK, http=http)


def test_a_network_failure_plans_as_build_without_asking_the_model_again(tmp_path: Path, monkeypatch) -> None:
    # Lane run 8: the box's network dropped, the model was told its real repository "does not
    # resolve", and its second answer named repositories that do not exist.
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[answer(), answer()], rules=QUICK,
                                 down={STARTER_API: 9})
    assert [role for role, _ in calls] == ["look", "plan"]
    assert result.look["verdict"] == "BUILD" and "could not be checked" in result.look["reason"]
    assert "Your previous answer was refused" not in calls[-1][1][-1]


def test_the_number_of_tries_is_the_setting(tmp_path: Path, monkeypatch) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=["nothing found", "unused"],
                                 rules=coder.LookRules(tries=1))
    assert [role for role, _ in calls] == ["look", "plan"]
    assert result.look["verdict"] == "BUILD" and result.look["reason"].startswith("refused on every try (1)")


def test_two_refusals_plan_as_build_with_the_reason_recorded(tmp_path: Path, monkeypatch) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=["nothing found", "still nothing"])
    assert [role for role, _ in calls] == ["look", "look", "plan"]
    assert result.look["verdict"] == "BUILD"
    assert "no JSON object" in result.look["reason"]
    assert "the search for an existing project to build on failed" in calls[-1][1][-1]
    assert result.ok, result.as_dict()


def test_a_crashed_look_run_plans_as_build_without_asking_again(tmp_path: Path, monkeypatch) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[None])
    assert [role for role, _ in calls] == ["look", "plan"]
    assert result.look["verdict"] == "BUILD" and "the look run failed" in result.look["reason"]
    assert result.tasks


def test_a_build_verdict_hands_the_candidates_to_the_planner_as_references(tmp_path: Path, monkeypatch) -> None:
    build = answer(verdict="BUILD", chosen="")
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[build, build])
    assert result.look["verdict"] == "BUILD" and "reason" not in result.look
    assert result.look["review"] == "BUILD stood on GitHub's facts"
    planned = calls[-1][1][-1]
    assert "as references" in planned and "https://github.com/other/project" in planned


def test_a_build_is_judged_again_on_githubs_facts_and_may_become_a_fork(tmp_path: Path, monkeypatch) -> None:
    # Lane run 8's first answer was BUILD on facts it misread: an MIT repository, pushed that week,
    # it called "BSD-3-Clause, dated 2018".
    result, calls, root = look_lane(tmp_path, monkeypatch, looks=[answer(verdict="BUILD", chosen=""), answer()])
    assert [role for role, _ in calls] == ["look", "look", "plan"]
    review = calls[1][1][-1]
    assert "Code read these facts about your candidates from GitHub's API" in review
    assert "https://github.com/acme/starter: licence MIT (allowed)" in review and "last pushed 2026-11-26" in review
    assert "Only these may be USE or FORK:\n- https://github.com/acme/starter\n- https://github.com/other/project" in review
    assert result.look["verdict"] == "FORK" and "start" in result.look
    assert result.look["review"] == "BUILD became FORK on GitHub's facts"
    assert result.look["candidates"][0]["github"]["licence"] == "MIT"


def test_a_review_answers_only_its_verdict_and_keeps_the_checked_candidates(tmp_path: Path, monkeypatch) -> None:
    # Lane run 16's review turned BUILD into a right FORK, but rewrote the candidates into two
    # half objects, and that refusal threw the FORK away.
    halves = json.dumps({"candidates": [{"url": GOOD, "covers": "most of it"}, {"lacks": "one part"}],
                         "verdict": "FORK", "chosen": GOOD})
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[answer(verdict="BUILD", chosen=""), halves])
    assert "holding only `verdict` and `chosen`" in calls[1][1][-1]
    assert result.look["verdict"] == "FORK" and result.look["chosen"] == GOOD
    assert result.look["review"] == "BUILD became FORK on GitHub's facts"
    assert len(result.look["candidates"]) == 3 and result.look["candidates"][0]["github"]["licence"] == "MIT"


def test_a_review_may_fork_only_what_was_eligible(tmp_path: Path, monkeypatch) -> None:
    gpl = {"acme/starter": {"license": {"spdx_id": "MIT"}, "size": 10},
           "other/project": {"license": {"spdx_id": "GPL-3.0"}, "size": 10}}
    elsewhere = json.dumps({"verdict": "FORK", "chosen": "https://github.com/other/project"})
    result, _, _ = look_lane(tmp_path, monkeypatch, looks=[answer(verdict="BUILD", chosen=""), elsewhere], repos=gpl)
    assert result.look["verdict"] == "BUILD" and result.look["review"].startswith("refused, the first answer stands")


def test_a_build_with_nothing_it_may_fork_is_not_judged_again(tmp_path: Path, monkeypatch) -> None:
    gpl = {"acme/starter": {"license": {"spdx_id": "GPL-3.0"}, "size": 10},
           "other/project": {"license": {"spdx_id": "GPL-3.0"}, "size": 10}}
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[answer(verdict="BUILD", chosen="")], repos=gpl)
    assert [role for role, _ in calls] == ["look", "plan"]
    assert result.look["verdict"] == "BUILD" and "review" not in result.look


def test_a_refused_review_keeps_the_first_build(tmp_path: Path, monkeypatch) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[answer(verdict="BUILD", chosen=""), "no json"])
    assert result.look["verdict"] == "BUILD" and result.look["review"].startswith("refused, the first answer stands")


def test_a_run_without_the_internet_skips_the_look_and_says_so(tmp_path: Path, monkeypatch) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[], web=False)
    assert [role for role, _ in calls] == ["plan"]
    assert result.look["verdict"] == "BUILD" and "no internet" in result.look["skipped"]
    assert "no existing project was looked for" in calls[0][1][-1]


def test_a_goal_in_a_repository_with_code_never_looks(tmp_path: Path, monkeypatch) -> None:
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[], files={"main.cpp": "int main() {}\n"})
    assert [role for role, _ in calls] == ["plan"]
    assert result.look == {}
    assert "looked for" not in calls[0][1][-1]


# --- starting from the chosen code -------------------------------------------------


def upstream(tmp_path: Path) -> tuple[str, str]:
    """A bare repository standing in for the chosen project on GitHub: its file:// URL and head."""
    src = tmp_path / "upstream"
    src.mkdir()
    coder.git(src, "init", "-q", "-b", "main")
    (src / "LICENSE").write_text("MIT License, Acme\n")
    (src / "README.md").write_text("# starter\n")
    (src / "src").mkdir()
    (src / "src" / "main.cpp").write_text("int main() { return 0; }\n")
    coder.commit(src, "one")
    (src / "src" / "core.cpp").write_text("// core\n")
    head = coder.commit(src, "two")
    bare = tmp_path / "upstream.git"
    coder.git(tmp_path, "clone", "-q", "--bare", str(src), str(bare))
    return f"file://{bare}", head


def test_a_fork_starts_the_run_from_the_chosen_code_at_a_pinned_commit(tmp_path: Path, monkeypatch) -> None:
    url, head = upstream(tmp_path)
    repos = {"acme/starter": {**MIT, "clone_url": url}, "other/project": MIT}
    result, calls, root = look_lane(tmp_path, monkeypatch, looks=[answer()], repos=repos)
    log = coder.git(root, "log", "--format=%s", "--reverse").splitlines()
    start = f"start from {GOOD} at {head}"
    # The owner's start, then one commit of the chosen code, then the run's own work.
    assert log[:2] == ["start", start] and log[2].startswith("task 1")
    assert (root / "LICENSE").read_text() == "MIT License, Acme\n"
    assert (root / "src" / "core.cpp").exists()
    # A shallow fetch: the chosen project's history never reaches the run's repository.
    first = coder.git(tmp_path / "upstream", "rev-list", "--max-parents=0", "HEAD").strip()
    with pytest.raises(coder.CoderError):
        coder.git(root, "cat-file", "-e", f"{first}^{{commit}}")
    start_commit = coder.git(root, "rev-list", "-1", "--grep", "^start from", "HEAD").strip()
    assert result.base == start_commit
    assert result.look["commit"] == head and result.look["start"] == start_commit
    recorded = json.loads((tmp_path / "s" / "look.json").read_text())
    assert recorded["chosen"] == GOOD and recorded["commit"] == head and recorded["repo"]["licence"] == "MIT"
    planned = calls[-1][1][-1]
    assert f"starts from {GOOD} at commit {head}" in planned and "keep its LICENSE" in planned
    assert "search" in planned


def test_a_fetch_that_fails_plans_as_build_with_the_reason(tmp_path: Path, monkeypatch) -> None:
    repos = {"acme/starter": {**MIT, "clone_url": f"file://{tmp_path}/nowhere.git"}, "other/project": MIT}
    result, calls, root = look_lane(tmp_path, monkeypatch, looks=[answer()], repos=repos)
    assert result.look["verdict"] == "BUILD" and "could not be fetched" in result.look["reason"]
    assert coder.git(root, "log", "--format=%s").splitlines()[-1] == "start"
    assert not coder.git(root, "log", "--format=%s", "--grep", "^start from").strip()
    assert "failed" in calls[-1][1][-1]


def test_a_start_that_fails_after_the_fetch_leaves_nothing_of_it(tmp_path: Path, monkeypatch) -> None:
    url, _ = upstream(tmp_path)
    root, base = git_repo(tmp_path, {"README.md": "# wiki\n"})
    real = coder.commit

    def refuse(repo, message):
        if message.startswith("start from"):
            raise coder.CoderError("git commit failed: disk full")
        return real(repo, message)

    monkeypatch.setattr(coder, "commit", refuse)
    checked = coder.check_look(coder.parse_look(answer()), RULES, http=github(
        {"acme/starter": {**MIT, "clone_url": url}, "other/project": MIT}))
    look = coder.start_from(root, checked, base, timeout_s=60)
    assert look["verdict"] == "BUILD" and "disk full" in look["reason"]
    assert not (root / "src").exists() and not coder.git(root, "status", "--porcelain").strip()


def upstream_with_a_submodule(tmp_path: Path) -> tuple[str, str]:
    """An upstream whose `external/lib` is a submodule pinned below its library's tip, as
    real projects pin theirs: the upstream's file:// URL and the pinned commit."""
    lib = tmp_path / "lib"
    lib.mkdir()
    coder.git(lib, "init", "-q", "-b", "main")
    (lib / "lib.h").write_text("// pinned\n")
    pinned = coder.commit(lib, "pinned")
    (lib / "lib.h").write_text("// newer, which the project does not build with\n")
    coder.commit(lib, "newer")
    bare_lib = tmp_path / "lib.git"
    coder.git(tmp_path, "clone", "-q", "--bare", str(lib), str(bare_lib))
    # GitHub serves a pinned commit by its id; a local bare repository only when told to.
    coder.git(bare_lib, "config", "uploadpack.allowReachableSHA1InWant", "true")
    src = tmp_path / "upstream"
    src.mkdir()
    coder.git(src, "init", "-q", "-b", "main")
    (src / "LICENSE").write_text("MIT License, Acme\n")
    coder.git(src, "-c", "protocol.file.allow=always", "submodule", "add", "-q", f"file://{bare_lib}", "external/lib")
    coder.git(src / "external" / "lib", "checkout", "-q", pinned)
    coder.commit(src, "one")
    bare = tmp_path / "upstream.git"
    coder.git(tmp_path, "clone", "-q", "--bare", str(src), str(bare))
    return f"file://{bare}", pinned


def test_a_forks_submodules_arrive_at_the_commits_it_pins(tmp_path: Path, monkeypatch) -> None:
    # Lane run 12 forked a project whose submodules landed as empty folders. Its agents cannot run
    # git (their sandbox holds no git directory), so the first one spent 80 calls guessing versions.
    (tmp_path / "gh").mkdir()
    url, pinned = upstream_with_a_submodule(tmp_path / "gh")
    monkeypatch.setattr(coder, "SUBMODULE_PROTOCOLS", ("https", "file"))
    result, calls, root = look_lane(tmp_path, monkeypatch, looks=[answer()],
                                    repos={"acme/starter": {**MIT, "clone_url": url}, "other/project": MIT})
    assert result.look["verdict"] == "FORK" and result.look["submodules"] == "fetched"
    assert (root / "external" / "lib" / "lib.h").read_text() == "// pinned\n"
    assert coder.git(root / "external" / "lib", "rev-parse", "HEAD").strip() == pinned
    assert "submodules are checked out" in calls[-1][1][-1]


def test_a_submodule_off_https_is_never_fetched(tmp_path: Path, monkeypatch) -> None:
    # A fetched project writes its own .gitmodules: a file:// URL there would copy a repository of
    # this box into the run's folder, where the agents read it.
    (tmp_path / "gh").mkdir()
    url, pinned = upstream_with_a_submodule(tmp_path / "gh")
    result, calls, root = look_lane(tmp_path, monkeypatch, looks=[answer()],
                                    repos={"acme/starter": {**MIT, "clone_url": url}, "other/project": MIT})
    assert result.look["verdict"] == "FORK" and result.look["submodules"].startswith("could not be fetched")
    assert not any((root / "external" / "lib").iterdir())
    planned = calls[-1][1][-1]
    assert f"external/lib at {pinned}" in planned and "empty" in planned


def test_a_fetched_projects_submodules_never_see_the_owners_git_config(tmp_path: Path, monkeypatch) -> None:
    # The owner's global config holds a credential helper and may rewrite URLs: a fetched project's own
    # .gitmodules must not be cloned through either. Here a global `insteadOf` stands for that config:
    # if it reached the clone, the project's https URL would resolve to the local repository.
    (tmp_path / "gh").mkdir()
    url, _ = upstream_with_a_submodule(tmp_path / "gh")
    bare_lib = tmp_path / "gh" / "lib.git"
    upstream_repo = tmp_path / "gh" / "upstream"
    modules = upstream_repo / ".gitmodules"
    modules.write_text(modules.read_text().replace(f"file://{bare_lib}", "https://example.invalid/lib.git"))
    coder.commit(upstream_repo, "https url")
    coder.git(tmp_path, "clone", "-q", "--bare", str(upstream_repo), str(tmp_path / "gh" / "again.git"))
    owner = tmp_path / "owner.gitconfig"
    owner.write_text(f'[url "file://{bare_lib}"]\n\tinsteadOf = https://example.invalid/lib.git\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(owner))
    monkeypatch.setattr(coder, "SUBMODULE_PROTOCOLS", ("https", "file"))
    result, _, root = look_lane(tmp_path, monkeypatch, looks=[answer()], repos={
        "acme/starter": {**MIT, "clone_url": f"file://{tmp_path}/gh/again.git"}, "other/project": MIT})
    assert result.look["submodules"].startswith("could not be fetched")
    assert not any((root / "external" / "lib").iterdir())


def test_a_submodule_cleanup_that_fails_still_plans_with_empty_folders(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "gh").mkdir()
    url, pinned = upstream_with_a_submodule(tmp_path / "gh")
    real = coder.git

    def git(repo, *args, **kw):
        if args[:2] == ("submodule", "deinit"):
            raise coder.CoderError("git submodule deinit failed: locked")
        return real(repo, *args, **kw)

    monkeypatch.setattr(coder, "git", git)  # the fetch fails here: file:// is not an allowed transport
    result, calls, root = look_lane(tmp_path, monkeypatch, looks=[answer()],
                                    repos={"acme/starter": {**MIT, "clone_url": url}, "other/project": MIT})
    assert result.look["submodules"].startswith("could not be fetched")
    assert f"external/lib at {pinned}" in calls[-1][1][-1]


def test_a_start_never_runs_the_owners_lfs_filter(tmp_path: Path, monkeypatch) -> None:
    # git-lfs, configured globally with `required`, downloads every pointer at checkout: past the size
    # limit and with no timeout. GIT_LFS_SKIP_SMUDGE is its switch; the stand-in below honours it too.
    smudge, fetched = tmp_path / "smudge.sh", tmp_path / "downloaded"
    smudge.write_text(f'[ -n "$GIT_LFS_SKIP_SMUDGE" ] || touch {fetched}\ncat\n')
    owner = tmp_path / "owner.gitconfig"
    owner.write_text(f'[filter "lfs"]\n\tsmudge = /bin/sh {smudge} %f\n\tclean = cat\n\trequired = true\n')
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(owner))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")  # a box's own git-lfs install would answer instead of the stand-in
    src = tmp_path / "gh"
    src.mkdir()
    coder.git(src, "init", "-q", "-b", "main")
    (src / ".gitattributes").write_text("*.bin filter=lfs\n")
    (src / "data.bin").write_text("pointer\n")
    (src / "LICENSE").write_text("MIT\n")
    coder.commit(src, "one")
    bare = tmp_path / "gh.git"
    coder.git(tmp_path, "clone", "-q", "--bare", str(src), str(bare))
    root, base = git_repo(tmp_path, {"README.md": "# wiki\n"})
    checked = coder.check_look(coder.parse_look(answer()), RULES, http=github(
        {"acme/starter": {**MIT, "clone_url": f"file://{bare}"}, "other/project": MIT}))
    look = coder.start_from(root, checked, base, timeout_s=60)
    assert "start" in look, look.get("reason")
    assert (root / "data.bin").read_text() == "pointer\n"
    assert not fetched.exists()


def test_a_fetched_start_is_never_synced_on_the_host(tmp_path: Path, monkeypatch) -> None:
    # `uv sync` runs the project's build backend, unsandboxed: the fetched project's code must not
    # get to run on the host. The one sync is the empty repository's, before anything is fetched.
    synced: list[Path] = []
    monkeypatch.setattr(coder, "prepare_repo", lambda cwd: synced.append(Path(cwd)) or "NOTE")
    url, _ = upstream(tmp_path)
    result, _, root = look_lane(tmp_path, monkeypatch, looks=[answer()],
                                repos={"acme/starter": {**MIT, "clone_url": url}, "other/project": MIT})
    assert "start" in result.look and (root / "src" / "core.cpp").exists()
    assert len(synced) == 1


@pytest.mark.parametrize("url, address", [
    ("http://example.org/x", "93.184.216.34"),       # not https
    ("https://localhost/x", "127.0.0.1"),
    ("https://nas.lan/x", "192.168.1.10"),
    ("https://metadata.example/x", "169.254.169.254"),
    ("https://both.example/x", "::1"),
])
def test_a_look_never_asks_from_the_host_what_is_not_the_public_web(url: str, address: str, monkeypatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(coder.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (address, 0))])
    monkeypatch.setattr(coder.urllib.request, "urlopen", lambda *a, **k: opened.append(a[0].full_url))
    assert REAL_HTTP_GET(url) == (0, b"") and opened == []


def test_a_look_asks_a_public_https_address(monkeypatch) -> None:
    class Reply:
        status = 200
        read = lambda self, n: b"ok"  # noqa: E731
        __enter__ = lambda self: self  # noqa: E731
        __exit__ = lambda self, *a: None  # noqa: E731

    monkeypatch.setattr(coder.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", ("93.184.216.34", 0))])
    monkeypatch.setattr(coder.urllib.request, "urlopen", lambda *a, **k: Reply())
    assert REAL_HTTP_GET("https://example.org/x") == (200, b"ok")


def test_a_look_that_mentions_a_rate_limit_is_not_slept_on(tmp_path: Path, monkeypatch) -> None:
    # The wait is for a claude subscription's limit. A read-only omp run (the look) failing with GitHub's
    # "rate limit" in its words would otherwise be asked again after hours.
    slept: list[float] = []
    monkeypatch.setattr(coder.time, "sleep", lambda seconds: slept.append(seconds) if seconds >= 1 else None)
    real = coder.run_tier
    asked: list[str] = []

    def run_tier(tier, prompt, **kw):
        if tier.runner != "omp":
            return real(tier, prompt, **kw)
        asked.append(tier.name)
        return coder.StepResult(prompt, False, "", None, "API rate limit exceeded for this IP", 1, tier=tier.name)

    monkeypatch.setattr(coder, "run_tier", run_tier)
    result, _, _ = look_lane(tmp_path, monkeypatch, looks=[answer()])
    assert result.look["verdict"] == "BUILD" and asked and slept == []


def test_a_look_may_read_one_url_twice(tmp_path: Path, monkeypatch) -> None:
    # Lane run 10's look re-read a 404 once and the monitor's repeated-call stop ended it as BUILD,
    # losing the project it had found. A look only reads; its step budget bounds a stuck one.
    seen: list = []
    real = coder.RunMonitor
    monkeypatch.setattr(coder, "RunMonitor", lambda limits, **kw: seen.append(limits) or real(limits, **kw))
    look_lane(tmp_path, monkeypatch, looks=[answer()])
    look, plan = seen[:2]  # the look, then the omp planner; the task's agents after them
    assert plan.step_budget == coder.MonitorLimits().planner_step_budget
    assert look.repeated_calls == 0 and look.step_budget == plan.step_budget
    assert plan.repeated_calls == coder.MonitorLimits().repeated_calls > 0


def test_a_look_stopped_at_its_budget_answers_from_what_it_read(tmp_path: Path, monkeypatch) -> None:
    # Lane run 11's look made its 30 calls and was stopped before answering, and ended as BUILD.
    # Like the planner's, its reading is handed to the same model with no tools, to answer from.
    asked: list = []
    result, calls, _ = look_lane(tmp_path, monkeypatch, looks=[STOPPED], written=[answer()], asked=asked)
    assert [role for role, _ in calls] == ["look", "plan"]
    model, prompt = asked[0]
    assert model == "any-local"
    assert 'read {"path": "README.md"}:\n# wiki' in prompt and "You can read nothing more" in prompt
    assert result.look["verdict"] == "FORK" and result.look["repo"]["full_name"] == "acme/starter"
    assert [p.get("role") for p in result.planning][:2] == ["look", "look-from-notes"]


def test_a_look_that_read_nothing_still_ends_as_build(tmp_path: Path, monkeypatch) -> None:
    asked: list = []
    result, _, _ = look_lane(tmp_path, monkeypatch, looks=[None], asked=asked)
    assert asked == [] and result.look["verdict"] == "BUILD"
    assert result.look["reason"].startswith("the look run failed: ")


def test_a_run_on_a_repository_with_submodules_has_them_checked_out(tmp_path: Path, monkeypatch) -> None:
    # Lane runs 44 and 45 continued a project whose run worktree held its submodules as empty folders;
    # agents cannot run git, so they spent hours on a missing header instead of the task.
    url, pinned = upstream_with_a_submodule(tmp_path)
    monkeypatch.setattr(coder, "SUBMODULE_PROTOCOLS", ("https", "file"))
    root = tmp_path / "project"
    coder.git(tmp_path, "clone", "-q", url, str(root))
    assert not any((root / "external" / "lib").iterdir())
    seen = []
    claude = fake_claude(PLAN, act=lambda model, prompt, cwd: seen.append(
        (cwd / "external" / "lib" / "lib.h").is_file()) or (cwd / "draw.txt").write_text("x") or "drew")
    coder.orchestrate("draw", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=claude)
    assert seen and all(seen)
    assert (root / "external" / "lib" / "lib.h").read_text() == "// pinned\n"


def test_a_run_whose_submodules_cannot_be_fetched_goes_on_and_says_so(tmp_path: Path, capsys) -> None:
    url, _ = upstream_with_a_submodule(tmp_path)
    root = tmp_path / "project"
    coder.git(tmp_path, "clone", "-q", url, str(root))  # file:// is not an allowed protocol: the fetch fails
    claude = fake_claude(PLAN, act=lambda model, prompt, cwd: (cwd / "draw.txt").write_text("x") or "drew")
    result = coder.orchestrate("draw", cwd=root, session_dir=tmp_path / "s", catalogue=catalogue(), runner=claude)
    assert result.tasks and result.tasks[0].status == "done"
    assert "external/lib" in capsys.readouterr().err
