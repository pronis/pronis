"""The proposals store the evening review reads (D.83)."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import proposals  # noqa: E402


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("PRONIS_PROPOSALS_DIR", str(tmp_path / "proposals"))
    monkeypatch.setenv("PRONIS_MEMORYFIELD_REPO", str(tmp_path / "no-memoryfield"))
    # An approved skill is reseeded through hai-memory: never the real one on the live field.
    monkeypatch.setenv("PRONIS_MEMORY_CLI", str(tmp_path / "no-hai-memory"))
    monkeypatch.setenv("PRONIS_AGENT_SKILLS", str(tmp_path / "agent-skills"))
    monkeypatch.setenv("PRONIS_MEMORYFIELD_TRUSTED", str(tmp_path / "memoryfield-trusted.txt"))
    return tmp_path / "proposals"


def skill_change(path: Path, before, after) -> dict:
    return {"type": "files", "files": [{"path": str(path), "before": before, "after": after}]}


def test_a_skill_is_live_at_once_and_cancel_puts_back_what_was_there(tmp_path):
    skill = tmp_path / "skills" / "html-to-md" / "SKILL.md"
    record = proposals.add("skill", "html-to-md", "a need", "learn-1", skill_change(skill, None, "new\n"))

    assert record["state"] == proposals.APPLIED
    assert skill.read_text() == "new\n"
    assert "+new" in record["diff"]

    proposals.cancel(record["id"])

    assert not skill.exists()
    assert not skill.parent.exists(), "an emptied skill folder goes with its last file"
    assert proposals.listing() == []
    (closed,) = proposals.listing(every=True)
    assert closed["state"] == proposals.CANCELLED


def test_a_modified_skill_is_restored_to_its_old_text(tmp_path):
    skill = tmp_path / "SKILL.md"
    skill.write_text("old\n")
    record = proposals.add("skill", "s", "w", "src", skill_change(skill, "old\n", "better\n"))
    assert skill.read_text() == "better\n"

    proposals.cancel(record["id"])

    assert skill.read_text() == "old\n"


def test_a_repo_waits_and_only_approval_brings_it_in(tmp_path):
    target = tmp_path / "page.md"
    record = proposals.add("repo", "r", "w", "src", skill_change(target, None, "x\n"))

    assert record["state"] == proposals.PENDING
    assert not target.exists()
    with pytest.raises(ValueError):
        proposals.cancel(record["id"])

    proposals.approve(record["id"])

    assert target.read_text() == "x\n"
    with pytest.raises(ValueError):
        proposals.approve(record["id"])


def test_rejecting_a_pending_change_writes_nothing(tmp_path):
    target = tmp_path / "f"
    record = proposals.add("code", "c", "w", "src", skill_change(target, None, "x"))

    assert proposals.reject(record["id"])["state"] == proposals.REJECTED
    assert not target.exists()


def test_a_file_change_from_another_box_is_refused_here(tmp_path, store):
    record = proposals.add("repo", "r", "w", "src", skill_change(tmp_path / "f", None, "x"))
    record["host"] = "some-other-box"
    (store / f"{record['id']}.json").write_text(json.dumps(record))

    with pytest.raises(PermissionError):
        proposals.approve(record["id"])


def fake_memory(tmp_path, monkeypatch) -> Path:
    log = tmp_path / "memory-calls.jsonl"
    script = tmp_path / "hai-memory"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        f"log = open({str(log)!r}, 'a')\n"
        "stdin = sys.stdin.read() if sys.argv[1:2] == ['write'] else ''\n"
        "root = os.environ.get('PRONIS_MEMORYFIELD_ROOT')\n"
        "log.write(json.dumps({'argv': sys.argv[1:], 'stdin': stdin, 'root': root}) + '\\n')\n"
        "print(json.dumps({'page_id': 'page-123'} if sys.argv[1] == 'write' else {'done': sys.argv[1:]}))\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PRONIS_MEMORY_CLI", str(script))
    return log


def test_the_page_commands_open_the_shared_field_when_the_caller_names_none(tmp_path, monkeypatch):
    """The cockpit runs this file with no PRONIS_MEMORYFIELD_ROOT, and hai-memory refuses to
    open a field it was not named: every Approve and Cancel of a page failed there."""
    log = fake_memory(tmp_path, monkeypatch)
    monkeypatch.delenv("PRONIS_MEMORYFIELD_ROOT", raising=False)
    proposals.add("page", "fact", "w", "s", {"type": "page", "page": {"title": "f", "body": "b", "category": "learned"}})
    monkeypatch.setenv("PRONIS_MEMORYFIELD_ROOT", str(tmp_path / "field"))
    proposals.add("page", "fact 2", "w", "s", {"type": "page", "page": {"title": "g", "body": "b", "category": "learned"}})

    roots = [json.loads(line)["root"] for line in log.read_text().splitlines()]
    assert roots == [str(proposals.ROOT / ".hai-shared" / "memoryfield"), str(tmp_path / "field")]


def test_an_approved_skill_is_seeded_into_the_memoryfield(tmp_path, monkeypatch):
    """So the learning chain's first look finds it, and never drafts it again."""
    log = fake_memory(tmp_path, monkeypatch)
    skill = tmp_path / "skills" / "html-to-md" / "SKILL.md"
    record = proposals.add("skill", "html-to-md", "w", "learn-1", skill_change(skill, None, "x\n"),
                           state=proposals.PENDING)

    proposals.approve(record["id"])

    for _ in range(100):  # the seed runs detached, so the review's click never waits on it
        if log.exists() and log.read_text():
            break
        time.sleep(0.05)
    assert [json.loads(line)["argv"] for line in log.read_text().splitlines()] == [["seed"]]


def test_a_code_page_waits_and_any_other_page_is_written_then_cancellable(tmp_path, monkeypatch):
    log = fake_memory(tmp_path, monkeypatch)
    code = proposals.add("page", "repo x", "w", "s",
                         {"type": "page", "page": {"title": "x", "body": "b", "category": "code/github-repo"}})
    learned = proposals.add("page", "fact", "w", "s",
                            {"type": "page", "page": {"title": "f", "body": "b", "category": "learned"}})

    assert code["state"] == proposals.PENDING
    assert learned["state"] == proposals.APPLIED
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert [c["argv"] for c in calls] == [["write", "-"]], "only the learned page was written"
    assert json.loads(calls[0]["stdin"])["title"] == "f"

    proposals.cancel(learned["id"])
    proposals.approve(code["id"])

    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert [c["argv"] for c in calls] == [["write", "-"], ["delete", "page-123"], ["write", "-"]]


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def test_approving_a_branch_fast_forwards_its_base(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    git(repo, "checkout", "-q", "-b", "hai-coder/run1")
    (repo / "new.txt").write_text("from the lane\n")
    git(repo, "add", "new.txt")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "lane")
    git(repo, "checkout", "-q", "main")

    record = proposals.add("code", "run1", "w", "coder",
                           {"type": "branch", "repo": str(repo), "branch": "hai-coder/run1", "base": "main"})

    assert record["state"] == proposals.PENDING
    assert "+from the lane" in record["diff"]
    assert not (repo / "new.txt").exists()

    proposals.approve(record["id"])

    assert (repo / "new.txt").read_text() == "from the lane\n"


def test_a_branch_is_not_merged_into_another_checked_out_branch(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    git(repo, "checkout", "-q", "-b", "hai-coder/run1")
    (repo / "new.txt").write_text("from the lane\n")
    git(repo, "add", "new.txt")
    git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "lane")
    git(repo, "checkout", "-q", "-b", "other", "main")

    record = proposals.add("code", "run1", "w", "coder",
                           {"type": "branch", "repo": str(repo), "branch": "hai-coder/run1", "base": "main"})

    with pytest.raises(RuntimeError, match="checked out is 'other', not 'main'"):
        proposals.approve(record["id"])

    assert not (repo / "new.txt").exists()
    assert proposals.load(record["id"])["state"] == proposals.PENDING


def test_the_command_prints_one_json_object(tmp_path, capsys):
    proposals.add("skill", "s", "w", "src", skill_change(tmp_path / "f", None, "x"))

    assert proposals.main(["list"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["proposals"]) == 1
    assert proposals.main(["approve", "../etc"]) == 1
    assert "error" in json.loads(capsys.readouterr().out)


def test_keep_closes_an_applied_change_and_leaves_it_live(tmp_path):
    skill = tmp_path / "SKILL.md"
    one = proposals.add("skill", "a", "w", "src", skill_change(skill, None, "new\n"))
    two = proposals.add("skill", "b", "w", "src", skill_change(tmp_path / "B.md", None, "b\n"))
    waiting = proposals.add("repo", "r", "w", "src", skill_change(tmp_path / "r.md", None, "r\n"))

    proposals.keep(one["id"])

    assert skill.read_text() == "new\n", "keeping writes nothing"
    assert proposals.load(one["id"])["state"] == proposals.KEPT
    with pytest.raises(ValueError):
        proposals.keep(waiting["id"])  # a pending change is approved or rejected, never kept
    assert [r["id"] for r in proposals.keep_applied()] == [two["id"]]
    assert [r["id"] for r in proposals.listing()] == [waiting["id"]]


def test_keep_works_from_another_box(tmp_path, monkeypatch):
    record = proposals.add("skill", "s", "w", "src", skill_change(tmp_path / "f", None, "x"))
    monkeypatch.setattr(proposals.socket, "gethostname", lambda: "elsewhere")
    assert proposals.keep(record["id"])["state"] == proposals.KEPT


# --- approve and share -------------------------------------------------------


@pytest.fixture
def market(tmp_path, monkeypatch) -> Path:
    """A hai-memoryfield checkout with one local package and one upstream plugin listed."""
    repo = tmp_path / "memoryfield"
    (repo / ".claude-plugin").mkdir(parents=True)
    listing = {"name": "kit", "owner": {"name": "hai"}, "description": "d", "plugins": [
        {"name": "dev", "description": "code", "source": "./plugins/dev"},
        {"name": "batman", "source": {"source": "url", "url": "https://example.invalid/batman.git"}},
    ]}
    (repo / ".claude-plugin" / "marketplace.json").write_text(json.dumps(listing, indent=2) + "\n")
    git(repo.parent, "init", "-q", str(repo))
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "start")
    monkeypatch.setenv("PRONIS_MEMORYFIELD_REPO", str(repo))
    return repo


def drafted(tmp_path: Path, name: str = "html-to-md", text: str = "---\nname: html-to-md\n---\nsteps\n") -> dict:
    folder = tmp_path / "skills" / name
    change = {"type": "files", "files": [
        {"path": str(folder / "SKILL.md"), "before": None, "after": text},
        {"path": str(folder / ".hai-drafted"), "before": None, "after": "drafted by the learning chain, run r1\n"},
        {"path": str(folder / "scripts" / "run.sh"), "before": None, "after": "echo hi\n"},
    ]}
    return proposals.add("skill", name, "drafted for: a need", "learn-r1", change, state=proposals.PENDING)


def test_approve_and_share_installs_here_and_publishes_to_hai_kit(tmp_path, market):
    record = drafted(tmp_path)

    done = proposals.approve_share(record["id"])

    assert done["state"] == proposals.APPROVED and done["shared"] == "plugins/learned/skills/html-to-md"
    assert (tmp_path / "skills" / "html-to-md" / "SKILL.md").read_text().endswith("steps\n")
    package = market / "plugins" / "learned"
    assert (package / "skills" / "html-to-md" / "scripts" / "run.sh").read_text() == "echo hi\n"
    assert (package / "skills" / "html-to-md" / ".hai-drafted").is_file(), "the drafted mark travels"
    assert json.loads((package / ".claude-plugin" / "plugin.json").read_text())["name"] == "learned"
    listed = json.loads((market / ".claude-plugin" / "marketplace.json").read_text())["plugins"]
    assert [p["name"] for p in listed] == ["dev", "learned", "batman"]
    assert listed[1]["source"] == "./plugins/learned"
    assert git(market, "log", "-1", "--format=%s") == "share(learned): html-to-md\n"
    committed = git(market, "show", "--name-only", "--format=", "HEAD").split()
    assert sorted(committed) == sorted([
        ".claude-plugin/marketplace.json", "plugins/learned/.claude-plugin/plugin.json",
        "plugins/learned/skills/html-to-md/.hai-drafted", "plugins/learned/skills/html-to-md/SKILL.md",
        "plugins/learned/skills/html-to-md/scripts/run.sh",
    ])
    assert git(market, "status", "--porcelain") == ""


def test_a_second_share_lists_the_package_once(tmp_path, market):
    proposals.approve_share(drafted(tmp_path)["id"])
    proposals.approve_share(drafted(tmp_path, "pdf-tables", "---\nname: pdf-tables\n---\nx\n")["id"])

    listed = json.loads((market / ".claude-plugin" / "marketplace.json").read_text())["plugins"]
    assert [p["name"] for p in listed].count("learned") == 1
    assert (market / "plugins" / "learned" / "skills" / "pdf-tables" / "SKILL.md").is_file()


@pytest.mark.parametrize("leak", ["home", "host", "user", "listed"])
def test_a_skill_naming_this_box_or_its_owner_is_never_shared(tmp_path, market, leak, monkeypatch):
    import getpass

    # The owner's list (`~/.config/pronis/private-words.txt`), the one hai-context's page check reads.
    words = tmp_path / "private-words.txt"
    words.write_text("# other boxes\nGalaxy Book\n")
    monkeypatch.setenv("PRONIS_PRIVATE_WORDS", str(words))
    # A distro's default hostname is not checked, so the test names a box of its own.
    monkeypatch.setattr(proposals.socket, "gethostname", lambda: "box-7f3a")
    word = {"home": str(Path.home()), "host": "box-7f3a", "user": getpass.getuser(),
            "listed": "galaxy book"}[leak]
    record = drafted(tmp_path, text=f"---\nname: html-to-md\n---\nsee {word}/notes\n")

    with pytest.raises(ValueError, match="personal"):
        proposals.approve_share(record["id"])

    assert proposals.load(record["id"])["state"] == proposals.PENDING
    assert not (tmp_path / "skills" / "html-to-md").exists(), "nothing installed either"
    assert not (market / "plugins" / "learned").exists()


def test_a_box_that_may_not_publish_refuses_to_share(tmp_path, market):
    git(market, "config", "hai.push", "false")
    record = drafted(tmp_path)

    with pytest.raises(RuntimeError, match="hai.push"):
        proposals.approve_share(record["id"])

    assert proposals.load(record["id"])["state"] == proposals.PENDING


def test_only_a_pending_skill_is_shared(tmp_path, market):
    page = proposals.add("repo", "x", "w", "s", {"type": "files", "files": []})

    with pytest.raises(ValueError, match="only a pending skill"):
        proposals.approve_share(page["id"])


def test_a_share_whose_commit_fails_leaves_the_marketplace_as_it_was(tmp_path, market):
    hook = market / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho refused >&2\nexit 1\n")
    hook.chmod(0o755)
    before = (market / ".claude-plugin" / "marketplace.json").read_text()
    record = drafted(tmp_path)

    with pytest.raises(RuntimeError, match="refused"):
        proposals.approve_share(record["id"])

    assert git(market, "status", "--porcelain") == "", "a dirty checkout would stop git_sync"
    assert (market / ".claude-plugin" / "marketplace.json").read_text() == before
    assert proposals.load(record["id"])["state"] == proposals.PENDING
    assert not (tmp_path / "skills" / "html-to-md").exists()


# --- offered on other boxes --------------------------------------------------


def published(market: Path, name: str, body: str = "steps\n", package: str = "learned") -> Path:
    folder = market / "plugins" / package / "skills" / name
    (folder / "scripts").mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n{body}")
    (folder / ".hai-drafted").write_text("drafted by the learning chain, run r1\n")
    (folder / "scripts" / "run.sh").write_text("echo hi\n")
    return folder


def test_a_skill_in_the_old_package_is_still_offered_once(tmp_path, market):
    published(market, "old-only", package="hai-learned")
    published(market, "both", package="hai-learned")
    published(market, "both", "new body\n")

    offers = {o["title"]: o for o in proposals.offer_shared()}

    assert sorted(offers) == ["both", "old-only"]
    assert offers["old-only"]["offered"] == "plugins/hai-learned/skills/old-only"
    assert offers["both"]["offered"] == "plugins/learned/skills/both", "the new folder wins"
    assert proposals.offer_shared() == []


def test_each_shared_skill_this_box_lacks_is_offered_once(tmp_path, market):
    published(market, "html-to-md")
    published(market, "pdf-tables")
    published(market, "already-here")
    (tmp_path / "agent-skills" / "already-here").mkdir(parents=True)

    offers = proposals.offer_shared()

    assert [o["title"] for o in offers] == ["html-to-md", "pdf-tables"]
    offer = offers[0]
    assert (offer["state"], offer["kind"], offer["source"], offer["why"]) == (
        proposals.PENDING, "skill", "kit", "shared through kit")
    assert offer["offered"] == "plugins/learned/skills/html-to-md"
    installed = tmp_path / "agent-skills" / "html-to-md"
    assert {f["path"]: f["after"] for f in offer["change"]["files"]} == {
        str(installed / ".hai-drafted"): "drafted by the learning chain, run r1\n",
        str(installed / "SKILL.md"): "---\nname: html-to-md\n---\nsteps\n",
        str(installed / "scripts" / "run.sh"): "echo hi\n",
    }
    assert not installed.exists(), "an offer installs nothing"
    assert proposals.offer_shared() == [], "a second pass offers nothing new"

    proposals.reject(offer["id"])
    assert proposals.offer_shared() == [], "a rejected offer never comes back"

    proposals.approve(offers[1]["id"])
    assert (tmp_path / "agent-skills" / "pdf-tables" / "scripts" / "run.sh").read_text() == "echo hi\n"

    published(market, "csv-clean")
    (fresh,) = proposals.offer_shared()
    with pytest.raises(ValueError, match="shared already"):
        proposals.approve_share(fresh["id"])


def test_another_hosts_offer_does_not_count_here(tmp_path, market, monkeypatch):
    published(market, "html-to-md")
    with monkeypatch.context() as elsewhere:
        elsewhere.setattr(proposals.socket, "gethostname", lambda: "other-box")
        assert len(proposals.offer_shared()) == 1

    assert [o["title"] for o in proposals.offer_shared()] == ["html-to-md"]


def test_the_box_that_shared_a_skill_is_not_offered_it_back(tmp_path, market):
    proposals.approve_share(drafted(tmp_path)["id"])

    assert proposals.offer_shared() == []


def test_the_offer_job_runs_the_verb_and_is_on():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "background"))
    from runner import load_jobs

    jobs = {j.id: j for j in load_jobs(Path(__file__).resolve().parents[1] / "background" / "jobs.toml")}
    job = jobs["offer-shared-skills"]
    assert job.enabled and job.gates == ()
    assert job.script == Path(proposals.__file__).resolve() and job.args == ("offer-shared",)


def _field(tmp_path, monkeypatch) -> Path:
    repo = tmp_path / "memoryfield"
    (repo / "pages" / "seams").mkdir(parents=True)
    monkeypatch.setenv("PRONIS_MEMORYFIELD_REPO", str(repo))
    return repo


def test_a_page_from_another_box_is_offered_once_and_approving_trusts_it(tmp_path, monkeypatch):
    repo = _field(tmp_path, monkeypatch)
    page = repo / "pages" / "seams" / "theirs.md"
    page.write_text('---\ntitle: "A seam they found"\n---\n\nBody.\n')
    assert proposals.offer_pages() == [], "nothing is offered before context began the list"

    proposals.trusted_path().write_text("")
    (offer,) = proposals.offer_pages()
    assert (offer["kind"], offer["state"], offer["title"]) == ("page", "pending", "A seam they found")
    assert "+Body." in offer["diff"]
    assert proposals.offer_pages() == [], "offered once"

    proposals.approve(offer["id"])
    assert offer["change"]["sha"] in proposals.trusted_path().read_text().split()


def test_a_rejected_page_stays_untrusted_and_is_not_offered_again(tmp_path, monkeypatch):
    repo = _field(tmp_path, monkeypatch)
    (repo / "pages" / "theirs.md").write_text("---\ntitle: x\n---\n\nBody.\n")
    proposals.trusted_path().write_text("")
    (offer,) = proposals.offer_pages()
    proposals.reject(offer["id"])
    assert proposals.trusted_path().read_text() == ""
    assert proposals.offer_pages() == []


def test_a_page_changed_after_its_offer_is_not_trusted_on_approve(tmp_path, monkeypatch):
    repo = _field(tmp_path, monkeypatch)
    page = repo / "pages" / "theirs.md"
    page.write_text("---\ntitle: x\n---\n\nBody.\n")
    proposals.trusted_path().write_text("")
    (offer,) = proposals.offer_pages()
    page.write_text("---\ntitle: x\n---\n\nSwapped after the offer.\n")
    with pytest.raises(RuntimeError, match="changed or went away"):
        proposals.approve(offer["id"])
    assert proposals.trusted_path().read_text() == ""


def test_a_page_that_changes_while_its_card_waits_gets_a_new_card_and_the_old_one_closes(tmp_path, monkeypatch):
    repo = _field(tmp_path, monkeypatch)
    page = repo / "pages" / "theirs.md"
    page.write_text("---\ntitle: x\n---\n\nFirst.\n")
    proposals.trusted_path().write_text("")
    (first,) = proposals.offer_pages()
    page.write_text("---\ntitle: x\n---\n\nSecond.\n")
    (second,) = proposals.offer_pages()
    assert proposals.load(first["id"])["state"] == "cancelled"
    assert [r["id"] for r in proposals.listing()] == [second["id"]]


def test_the_card_names_the_committing_account_and_says_reject_is_final(tmp_path, monkeypatch):
    repo = _field(tmp_path, monkeypatch)
    (repo / "pages" / "theirs.md").write_text("---\ntitle: x\n---\n\nBody.\n")
    git = ["git", "-C", str(repo), "-c", "user.name=someone", "-c", "user.email=s@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-qm", "add"], check=True)
    proposals.trusted_path().write_text("")
    (offer,) = proposals.offer_pages()
    assert "committed as someone" in offer["why"]
    assert "Reject is final for this version" in offer["why"]
    assert offer["change"]["committer"] == "someone"
