"""worktree.py on a throwaway composition: add links the sidecars and owner files and leaves the tree clean;
remove takes away only what add made, never the live sidecar or its files."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("pronis_worktree", Path(__file__).with_name("worktree.py"))
wt_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wt_mod)


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def live(tmp_path, monkeypatch):
    """A root repo ignoring two sidecar repos, an alias to one, and an owner file, like the real composition."""
    root = tmp_path / "pronis"
    (root / "machine/alignment/proposals").mkdir(parents=True)
    (root / ".gitignore").write_text("/side/\n/side\n/other/\n/other\n/old-side\n.hai-shared\n.pronis-shared/\n/machine/alignment/proposals/SOUL.md\n")
    (root / "machine/alignment/proposals/SOUL.template.md").write_text("t\n")
    git(tmp_path, "init", "-q", "-b", "main", str(root))
    git(root, "add", ".")
    git(root, "commit", "-qm", "init")
    for name in ("side", "other"):
        git(tmp_path, "init", "-q", "-b", "main", str(root / name))
        (root / name / "keep.txt").write_text("live\n")
        git(root / name, "add", ".")
        git(root / name, "commit", "-qm", "init")
    (root / "old-side").symlink_to("side")
    (root / "machine/alignment/proposals/SOUL.md").write_text("owner\n")
    (root / "scratch").mkdir()  # ignored-or-not, not a repo: never linked
    monkeypatch.setenv("PRONIS_ROOT", str(root))
    monkeypatch.setenv("PRONIS_WORKTREES", str(tmp_path / "wts"))
    return root


def test_add_links_sidecars_and_owner_files_and_leaves_a_clean_tree(live):
    assert wt_mod.sidecars(live) == ["old-side", "other", "side"]
    wt = wt_mod.add("topic", "main", real=["other"])
    assert git(wt, "branch", "--show-current").strip() == "topic"
    assert (wt / "side").resolve() == (live / "side").resolve()
    assert Path.readlink(wt / "old-side") == Path("side"), "an alias stays relative, onto the worktree's copy"
    assert (wt / "machine/alignment/proposals/SOUL.md").read_text() == "owner\n"
    assert not (wt / "other").is_symlink() and (wt / "other/keep.txt").exists(), "--real makes a worktree"
    assert str(wt / "other") in git(live / "other", "worktree", "list")
    assert not (wt / "scratch").exists()
    assert git(wt, "status", "--porcelain") == "", "a dirty tree fails the gate"


def test_a_new_worktree_has_the_shared_folder_setup_makes_and_none_of_the_live_ones_files(live):
    (live / ".pronis-shared").mkdir()
    (live / ".pronis-shared/box.json").write_text("{}")
    wt = wt_mod.add("topic", "main", real=[])
    assert (wt / ".hai-shared").readlink() == Path(".pronis-shared") and list((wt / ".hai-shared").iterdir()) == []
    assert git(wt, "status", "--porcelain") == ""
    wt_mod.remove("topic")
    assert not wt.exists() and (live / ".pronis-shared/box.json").is_file()


def test_remove_takes_away_only_what_add_made(live):
    wt = wt_mod.add("topic", "main", real=["other"])
    wt_mod.remove("topic")
    assert not wt.exists()
    assert (live / "side/keep.txt").read_text() == "live\n" and (live / "other/keep.txt").exists()
    assert (live / "machine/alignment/proposals/SOUL.md").read_text() == "owner\n"
    assert str(wt / "other") not in git(live / "other", "worktree", "list")
    assert "topic" in git(live, "branch", "--list", "topic"), "the branch is kept"
    assert git(live / "side", "branch", "--show-current").strip() == "main"


def test_remove_refuses_uncommitted_work_and_a_worktree_it_did_not_make(live):
    wt = wt_mod.add("topic", "main", real=[])
    (wt / "new.py").write_text("x\n")
    with pytest.raises(SystemExit, match="uncommitted work"):
        wt_mod.remove("topic")
    assert (wt / "side").is_symlink(), "a refused remove changes nothing"
    assert (live / "side/keep.txt").exists()
    git(live, "worktree", "add", "-q", str(Path(wt).parent / "hand"), "-b", "hand", "main")
    with pytest.raises(SystemExit, match="not made by worktree.py add"):
        wt_mod.remove("hand")


def test_real_must_name_a_sidecar(live):
    with pytest.raises(SystemExit, match="names no sidecar"):
        wt_mod.add("topic", "main", real=["nope"])


def test_remove_refuses_commits_a_real_sidecar_holds_on_no_branch(live):
    wt = wt_mod.add("topic", "main", real=["other"])
    (wt / "other/new.txt").write_text("work\n")
    git(wt / "other", "add", ".")
    git(wt / "other", "commit", "-qm", "work")
    sha = git(wt / "other", "rev-parse", "HEAD").strip()
    with pytest.raises(SystemExit, match="on no branch"):
        wt_mod.remove("topic")
    assert (wt / "side").is_symlink(), "a refused remove changes nothing"
    git(wt / "other", "branch", "kept")
    wt_mod.remove("topic")
    assert git(live / "other", "rev-parse", "kept").strip() == sha


@pytest.mark.parametrize("gone", ["sidecar folder", "whole worktree"])
def test_remove_after_a_folder_was_deleted_unregisters_only_its_own(live, gone):
    import shutil

    wts = {}
    for topic in ("topic", "bystander"):  # another topic deleted by hand: its registrations must outlive ours
        wts[topic] = wt_mod.add(topic, "main", real=["other"])
        for link in ("side", "old-side", "machine/alignment/proposals/SOUL.md"):
            (wts[topic] / link).unlink()
        shutil.rmtree(wts[topic] / "other" if gone == "sidecar folder" else wts[topic])
    wt_mod.remove("topic")
    for repo in (live, live / "other"):
        listed = git(repo, "worktree", "list")
        assert str(wts["topic"]) not in listed and str(wts["bystander"]) in listed, repo
    assert (live / "side/keep.txt").exists()


def test_real_refuses_an_alias_and_a_bad_topic(live):
    with pytest.raises(SystemExit, match="old-name alias"):
        wt_mod.add("topic", "main", real=["old-side"])
    with pytest.raises(SystemExit, match="one folder"):
        wt_mod.add("a/b", "main", real=[])
    with pytest.raises(SystemExit, match="one folder"):
        wt_mod.remove("../x")


def test_an_absolute_alias_is_an_alias_too(live):
    (live / "abs-side").symlink_to(live / "side")
    (live / ".gitignore").write_text((live / ".gitignore").read_text() + "/abs-side\n")
    git(live, "commit", "-qam", "ignore abs-side")
    with pytest.raises(SystemExit, match="old-name alias"):
        wt_mod.add("topic", "main", real=["abs-side"])
    wt = wt_mod.add("topic", "main", real=["side"])
    assert Path.readlink(wt / "abs-side") == Path("side"), "it lands on the worktree's own side, not the live one"
    upstream = subprocess.run(["git", "rev-parse", "--abbrev-ref", "topic@{upstream}"], cwd=wt, capture_output=True,
                              check=False)
    assert upstream.returncode != 0, "the new branch tracks nothing, so its first push names its own branch"


def test_a_real_sidecar_starts_at_its_freshly_fetched_origin_main(live, tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "clone", "-q", "--bare", str(live / "other"), str(remote))
    git(live / "other", "remote", "add", "origin", str(remote))
    git(live / "other", "fetch", "-q", "origin")
    pusher = tmp_path / "pusher"
    git(tmp_path, "clone", "-q", str(remote), str(pusher))
    (pusher / "new.txt").write_text("ahead\n")
    git(pusher, "add", ".")
    git(pusher, "commit", "-qm", "ahead")
    git(pusher, "push", "-q", "origin", "HEAD:main")
    wt = wt_mod.add("topic", "main", real=["other"])
    assert (wt / "other/new.txt").exists(), "the sidecar's origin was fetched before its worktree was made"


def test_remove_of_an_unknown_topic_touches_nothing(live):
    with pytest.raises(SystemExit, match="no worktree"):
        wt_mod.remove("typo")


@pytest.mark.parametrize("gone", ["sidecar folder", "whole worktree"])
def test_commits_of_a_real_sidecar_deleted_by_hand_are_still_guarded(live, gone):
    import shutil

    wt = wt_mod.add("topic", "main", real=["other"])
    (wt / "other/new.txt").write_text("work\n")
    git(wt / "other", "add", ".")
    git(wt / "other", "commit", "-qm", "work")
    sha = git(wt / "other", "rev-parse", "HEAD").strip()
    for link in ("side", "old-side", "machine/alignment/proposals/SOUL.md"):
        (wt / link).unlink()
    shutil.rmtree(wt / "other" if gone == "sidecar folder" else wt)
    with pytest.raises(SystemExit, match=f"on no branch.*{sha}"):
        wt_mod.remove("topic")
    git(live / "other", "branch", "kept", sha)
    wt_mod.remove("topic")
    assert not wt.exists() and str(wt) not in git(live / "other", "worktree", "list")
    assert git(live / "other", "rev-parse", "kept").strip() == sha


@pytest.mark.parametrize("held", ["real sidecar", "root", "root, folder gone"])
def test_remove_refuses_a_locked_worktree_before_changing_anything(live, held):
    import shutil

    wt = wt_mod.add("topic", "main", real=["other"])
    repo, path = (live / "other", wt / "other") if held == "real sidecar" else (live, wt)
    git(repo, "worktree", "lock", "--reason", "in use", str(path))
    if held == "root, folder gone":
        for link in ("side", "old-side", "machine/alignment/proposals/SOUL.md"):
            (wt / link).unlink()
        git(live / "other", "worktree", "remove", str(wt / "other"))
        shutil.rmtree(wt)
    with pytest.raises(SystemExit, match="locked"):
        wt_mod.remove("topic")
    assert str(wt) in git(live, "worktree", "list")
    assert held == "root, folder gone" or (wt / "side").is_symlink(), "a refused remove changes nothing"
    git(repo, "worktree", "unlock", str(path))
    wt_mod.remove("topic")
    assert not wt.exists() and str(wt) not in git(live, "worktree", "list")
