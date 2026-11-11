"""The proposals store the evening review reads (D.83)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import proposals  # noqa: E402


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("HAI_PROPOSALS_DIR", str(tmp_path / "proposals"))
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
        "import json, sys\n"
        f"log = open({str(log)!r}, 'a')\n"
        "stdin = sys.stdin.read() if sys.argv[1:2] == ['write'] else ''\n"
        "log.write(json.dumps({'argv': sys.argv[1:], 'stdin': stdin}) + '\\n')\n"
        "print(json.dumps({'page_id': 'page-123'} if sys.argv[1] == 'write' else {'deleted': sys.argv[2]}))\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("HAI_MEMORY_CLI", str(script))
    return log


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
