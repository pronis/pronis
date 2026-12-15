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


def test_a_refusal_names_the_line_and_the_rule_line_but_not_the_value(box):
    repo, conf = box
    (conf / "name-rules.txt").write_text("# people\n\nliteral:Bobby\n")
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, path="docs/plan.md", body="one\ntwo\nask Bobby first\n")
    out = check(box, base)
    assert len(out) == 1 and out[0].endswith(": docs/plan.md line 3 matches name-rules.txt line 3 (rule 3)"), out
    assert "Bobby" not in "".join(out)


def test_commit_message_refused(box):
    base = git(box[0], "rev-parse", "HEAD")
    commit(box[0], msg=f"note {SECRET}")
    out = check(box, base)
    assert any("message or author matches base-rules.txt line 1 (rule 1)" in l for l in out) and SECRET not in "".join(out)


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


def test_the_hook_checks_a_push_to_github_and_lets_one_to_another_server_through(box, tmp_path):
    """Only a push onto GitHub, where the history is public, must pass the rules."""
    repo, conf = box
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, body=f"{SECRET}\n")
    home = tmp_path / "home"
    (home / ".config/pronis").mkdir(parents=True)
    (home / ".config/pronis/publish").symlink_to(conf)
    hook = Path(__file__).with_name("pre-push-check.sh")

    def push(name, url):
        return subprocess.run(["sh", str(hook), name, url], cwd=repo, input="\n".join(push_lines(repo, base)) + "\n",
                              capture_output=True, text=True, env={"HOME": str(home), "PATH": "/usr/bin:/bin"})

    assert push("mirror", "https://git.invalid/pronis/myrepo.git").returncode == 0
    refused = push("origin", "https://github.com/pronis/myrepo.git")
    assert refused.returncode == 1 and SECRET not in refused.stdout + refused.stderr


# --check-main: pronis's main takes only bug fixes; everything else comes by pull request (CONTRIBUTING.md).

def test_main_takes_only_fix_commits(box):
    repo, _ = box
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "c.txt", msg="fix(sync): a push no longer stalls")
    commit(repo, "d.txt", msg="fix: one more")
    assert pp.check_main(push_lines(repo, base), repo) == []
    feat = commit(repo, "e.txt", msg="feat(lane): look before building")
    commit(repo, "f.txt", msg="fixes the docs")  # not the fix type
    refused = pp.check_main(push_lines(repo, base), repo)
    assert [line.split(" ", 1)[1] for line in refused] == ["fixes the docs", "feat(lane): look before building"]
    assert refused[1].startswith(feat[:7])


def test_a_branch_push_and_a_merge_from_the_remote_are_not_held(box):
    repo, _ = box
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "c.txt", msg="feat: on a branch")
    head = git(repo, "rev-parse", "HEAD")
    assert pp.check_main([f"refs/heads/topic {head} refs/heads/topic {ZEROS}"], repo) == []
    # Commits already on the remote's main are not this push's: only what it adds is checked.
    assert pp.check_main(push_lines(repo, head), repo) == []
    git(repo, "checkout", "-qb", "side", base)
    commit(repo, "d.txt", msg="fix: on the side")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-edit", "side")
    assert pp.check_main(push_lines(repo, head), repo) == []


def test_the_hook_holds_main_in_pronis_only(tmp_path):
    """The hook is pronis's: in its own checkout (or a worktree of it) a push onto main carrying a
    feature is refused; the same hook linked into a sidecar lets it through."""
    scripts = Path(__file__).parent
    root = tmp_path / "pronis"
    (root / "machine/scripts").mkdir(parents=True)
    for name in ("pre-push-check.sh", "publish_public.py"):
        (root / "machine/scripts" / name).write_bytes((scripts / name).read_bytes())
    (root / "engine").symlink_to(scripts.parents[1] / "engine")
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    base = git(root, "rev-parse", "HEAD")
    side = tmp_path / "surface"
    side.mkdir()
    git(side, "init", "-q", "-b", "main")
    for repo in (root, side):
        commit(repo, "x.txt", msg="feat: a feature")
    wt = tmp_path / "wt"
    git(root, "worktree", "add", "-q", "--detach", str(wt), "HEAD")
    hook = root / "machine/scripts/pre-push-check.sh"

    def push(repo, remote):
        lines = f"refs/heads/main {git(repo, 'rev-parse', 'HEAD')} refs/heads/main {remote}\n"
        return subprocess.run(["sh", str(hook), "origin", "https://github.com/pronis/x.git"], cwd=repo, input=lines,
                              capture_output=True, text=True, env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})

    for repo in (root, wt):
        refused = push(repo, base)
        assert refused.returncode == 1, refused.stderr
        assert "feat: a feature" in refused.stderr and "CONTRIBUTING.md" in refused.stderr
    assert push(side, ZEROS).returncode == 0


def test_a_push_with_no_new_commits_passes(box):
    """A new branch at a commit the remote already has sends no objects; the scan has nothing to read."""
    repo, conf = box
    git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "rev-parse", "HEAD"))
    assert pp.check_push(push_lines(repo), repo, conf, remote="origin") == []

def test_a_rebased_branch_is_not_held_for_commits_already_on_the_destination(box):
    """A branch rebased onto main carries main's newer commits, which `^<old branch tip>` does not
    exclude. Those are already public on the destination remote; only this push's own commits are
    checked. A commit known only from another remote is still checked."""
    repo, conf = box
    git(repo, "checkout", "-qb", "topic")
    old_tip = commit(repo, "t.txt", msg="feat: on a branch")
    git(repo, "checkout", "-q", "main")
    public = commit(repo, "c.txt", msg="ci: someone else's", GIT_AUTHOR_NAME="Bobby")
    git(repo, "update-ref", "refs/remotes/origin/main", public)
    git(repo, "checkout", "-q", "topic")
    git(repo, "rebase", "-q", "main")
    lines = [f"refs/heads/topic {git(repo, 'rev-parse', 'HEAD')} refs/heads/topic {old_tip}"]
    assert pp.check_push(lines, repo, conf), "the bare range still sees the public commit"
    assert pp.check_push(lines, repo, conf, remote="origin") == []
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    git(repo, "update-ref", "refs/remotes/private/main", public)
    assert pp.check_push(lines, repo, conf, remote="origin") == [f"commit {public[:10]}: message or author matches name-rules.txt line 1 (rule 3)"]


def test_rules_written_under_the_old_repository_name_still_apply(box):
    # The owner's rules name each repository as it was called before the rename; a refusing check keeps reading them.
    repo, conf = box
    name = repo.name
    (conf / f"drop-hai-{name}.txt").write_text("private/\n")
    (conf / "repos.toml").write_text(f'["hai-{name}"]\nnames = false\n')
    base = git(repo, "rev-parse", "HEAD")
    commit(repo, "private/x.txt", body="Bobby\n")
    out = check(box, base)
    assert any("private/x.txt" in l and "drop list" in l for l in out), out
    assert not any("name-rules.txt" in l for l in out), out


def test_each_repository_is_also_read_under_its_old_name():
    assert pp.spellings("pronis") == ["pronis", "hai-os"]
    assert pp.spellings("engine") == ["engine", "EvolveJarvis"]
    assert pp.spellings("surface") == ["surface", "hai-surface"]
