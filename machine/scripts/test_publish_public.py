"""--check-push: outgoing commits are checked against the publish rules, in temp repos with temp rules."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import publish_public as pp  # noqa: E402

SECRET = "zq-private-value-91"
ZEROS = "0" * 40


def git(repo, *args, env=None):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env={"GIT_AUTHOR_NAME": "Ann", "GIT_AUTHOR_EMAIL": "ann@example.org",
                               "GIT_COMMITTER_NAME": "Ann", "GIT_COMMITTER_EMAIL": "ann@example.org",
                               "HOME": str(repo), "PATH": "/usr/bin:/bin", **(env or {})}).stdout.strip()


@pytest.fixture
def box(tmp_path):
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "base-rules.txt").write_text(f"literal:{SECRET}\nregex:bin-[0-9]+==>x\n")
    (conf / "name-rules.txt").write_text("literal:Bobby\n")
    (conf / "mailmap").write_text("")
    repo = tmp_path / "myrepo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("clean\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "base")
    return repo, conf


def commit(repo, path="b.txt", body="fine\n", msg="more", **env):
    p = repo / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body if isinstance(body, bytes) else body.encode())
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", msg, env=env)
    return git(repo, "rev-parse", "HEAD")


def push_lines(repo, remote=None):
    return [f"refs/heads/main {git(repo, 'rev-parse', 'HEAD')} refs/heads/main {remote or ZEROS}"]


def check(box, remote):
    repo, conf = box
    return pp.check_push(push_lines(repo, remote), repo, conf)


def test_clean_commit_passes(box):
    base = git(box[0], "rev-parse", "HEAD")
    commit(box[0])
    assert check(box, base) == []


def test_added_file_with_rule_value_refused(box):
    base = git(box[0], "rev-parse", "HEAD")
    commit(box[0], body=f"key={SECRET}\n")
    out = check(box, base)
    assert len(out) == 1 and "b.txt" in out[0] and "rule 1" in out[0]
    assert SECRET not in "".join(out)


def test_commit_message_refused(box):
    base = git(box[0], "rev-parse", "HEAD")
    commit(box[0], msg=f"note {SECRET}")
    out = check(box, base)
    assert any("message or author matches rule 1" in l for l in out) and SECRET not in "".join(out)


def test_author_email_refused(box):
    base = git(box[0], "rev-parse", "HEAD")
    commit(box[0], GIT_AUTHOR_NAME="Bobby")
    out = check(box, base)
    assert any("rule 3" in l for l in out) and "Bobby" not in "".join(out)


def test_dropped_path_refused(box):
    repo, conf = box
    (conf / "drop-myrepo.txt").write_text("private/\nsecret.txt\n")
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "private/x.txt")
    out = check(box, base)
    assert any("private/x.txt" in l and "drop list" in l for l in out)


def test_path_matching_rule_hides_the_path(box):
    base = git(box[0], "rev-parse", "HEAD")
    commit(box[0], f"{SECRET}.txt", f"{SECRET}\n")
    assert SECRET not in "".join(check(box, base))
    assert check(box, base)


def test_binary_blob_skips_regex_rules_but_not_literals(box):
    base = git(box[0], "rev-parse", "HEAD")
    commit(box[0], "x.bin", b"\0\0 bin-123 \0")
    assert check(box, base) == []
    commit(box[0], "y.bin", b"\0\0" + SECRET.encode())
    assert any("y.bin" in l and "rule 1" in l for l in check(box, base))


def test_new_branch_checks_only_commits_missing_from_remotes(box):
    repo, conf = box
    leaked = commit(repo, body=f"{SECRET}\n")  # already on the remote: not ours to refuse now
    git(repo, "update-ref", "refs/remotes/origin/main", leaked)
    commit(repo, "c.txt")
    assert pp.check_push(push_lines(repo), repo, conf) == []
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert pp.check_push(push_lines(repo), repo, conf) != []


def test_no_config_dir_checks_nothing(box, tmp_path):
    repo, _ = box
    commit(repo, body=f"{SECRET}\n")
    assert pp.check_push(push_lines(repo), repo, tmp_path / "absent") == []


def test_output_never_holds_the_value(box):
    repo, conf = box
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, body=f"{SECRET}\n")
    out = pp.check_push(push_lines(repo, base), repo, conf)
    assert out and SECRET not in "".join(out)


def test_the_hook_checks_a_push_to_github_and_lets_one_to_forgejo_through(box, tmp_path):
    """Until the move to GitHub, Forgejo takes the private history the publish rewrites; only a push
    onto GitHub, where nothing is rewritten any more, must pass the rules."""
    repo, conf = box
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, body=f"{SECRET}\n")
    home = tmp_path / "home"
    (home / ".config/hai").mkdir(parents=True)
    (home / ".config/hai/publish").symlink_to(conf)
    hook = Path(__file__).with_name("pre-push-check.sh")

    def push(name, url):
        return subprocess.run(["sh", str(hook), name, url], cwd=repo, input="\n".join(push_lines(repo, base)) + "\n",
                              capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})

    assert push("forgejo", "https://forge.invalid/hai/myrepo.git").returncode == 0
    refused = push("origin", "https://github.com/pronis/myrepo.git")
    assert refused.returncode == 1 and SECRET not in refused.stdout + refused.stderr
