"""space.py over a fake home and fake tools: what is listed, and what may be cleaned."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
from datetime import date, timedelta

import pytest

from machine.system import space


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(space, "LEAST_BYTES", 100_000)
    monkeypatch.setattr(space, "OUTSIDE", {})
    monkeypatch.setattr(space, "held_open", lambda device: [])
    (tmp_path / "bin").mkdir()
    for real in ("nice", "du"):  # this computer's own uv, npm and docker stay out of reach
        (tmp_path / "bin" / real).symlink_to(shutil.which(real))
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    tool(tmp_path, "docker", "exit 1")
    return tmp_path


def tool(home, name, script):
    file = home / "bin" / name
    file.write_text(f"#!/bin/sh\n{script}\n")
    file.chmod(file.stat().st_mode | stat.S_IXUSR)


def fill(home, name, size=200_000):
    (home / name).mkdir(parents=True)
    (home / name / "data").write_bytes(b"x" * size)


def test_large_folders_are_listed_with_what_they_are_and_only_a_cache_can_be_cleaned(home):
    tool(home, "uv", "exit 0")
    fill(home, ".cache/uv", 300_000)
    fill(home, ".cache/worktrees", 400_000)
    fill(home, ".cache/someones-bench")
    fill(home, ".cache/tiny", 10)
    (home / ".cache/linked").symlink_to(home / ".cache/worktrees")

    scan = space.scan()
    shown = {row["name"]: row for row in scan["folders"]}
    assert scan["unmeasured"] == []

    assert list(shown) == ["~/.cache/worktrees", "~/.cache/uv", "~/.cache/someones-bench"]
    assert shown["~/.cache/uv"]["clean"]["command"] == "uv cache prune"
    assert shown["~/.cache/worktrees"]["clean"] is None
    assert shown["~/.cache/someones-bench"]["clean"] is None
    assert "look before you delete" in shown["~/.cache/someones-bench"]["what"]


def test_games_and_unknown_folders_are_listed_and_nothing_is_counted_twice(home):
    fill(home, ".local/share/Steam/steamapps/common/A Game", 900_000)
    (home / ".steam").mkdir()
    (home / ".steam/steam").symlink_to(home / ".local/share/Steam")
    fill(home, "Movies", 300_000)
    shown = {row["name"]: row for row in space.scan()["folders"]}
    assert set(shown) == {"~/.local/share/Steam/steamapps/common/A Game", "~/Movies"}
    assert "Steam" in shown["~/.local/share/Steam/steamapps/common/A Game"]["what"]


def git(folder, *argv):
    subprocess.run([shutil.which("git", path="/usr/bin:/bin:/usr/local/bin"), "-C", str(folder), "-c", "user.name=t",
                    "-c", "user.email=t@hai.invalid", *argv], check=True, capture_output=True)


def test_a_working_copy_says_whether_its_work_is_saved(home):
    (home / "bin/git").symlink_to(shutil.which("git", path="/usr/bin:/bin:/usr/local/bin"))
    said = {}
    (home / "remote").mkdir()
    git(home / "remote", "init", "--bare")
    for name in ("pushed", "unpushed", "dirty"):
        fill(home, f".cache/worktrees/{name}")
        copy = home / ".cache/worktrees" / name
        git(copy, "init", "-b", name)
        git(copy, "remote", "add", "origin", str(home / "remote"))
        git(copy, "add", "data")
        git(copy, "commit", "-m", "x")
        if name != "unpushed":
            git(copy, "push", "origin", name)
        if name == "dirty":
            (copy / "new").write_text("x")
    fill(home, ".cache/worktrees/no-git")
    for row in space.scan()["folders"]:
        said[row["name"].rsplit("/", 1)[-1]] = row["what"]
        assert row["clean"] is None
    assert "committed and pushed" in said["pushed"]
    assert "NOT saved" in said["unpushed"] and "NOT saved" in said["dirty"]
    assert "cannot say" in said["no-git"]


def test_a_second_scan_says_what_grew_since_the_oldest_one_of_the_week(home):
    fill(home, "Movies", 300_000)
    first = space.scan()
    assert first["since"] is None and first["folders"][0]["grew"] is None
    file = home / ".local/state/pronis/space.json"
    today = json.loads(file.read_text())[date.today().isoformat()]
    days = [(date.today() - timedelta(days=n)).isoformat() for n in (20, 6, 1)]
    file.write_text(json.dumps({days[0]: {"~/Movies": 1}, days[1]: today, days[2]: {"~/Movies": 2}}))
    (home / "Movies/more").write_bytes(b"x" * 400_000)
    again = space.scan()
    (movies,) = [row for row in again["folders"] if row["name"] == "~/Movies"]
    assert again["since"] == days[1] and 400_000 <= movies["grew"] < 500_000


@pytest.mark.parametrize("damaged", ["{", "[]"])
def test_a_damaged_history_still_lists_the_folders(home, capsys, damaged):
    fill(home, "Movies")
    (home / ".local/state/pronis").mkdir(parents=True)
    (home / ".local/state/pronis/space.json").write_text(damaged)
    assert [row["name"] for row in space.scan()["folders"]] == ["~/Movies"]
    assert "cannot be read" in capsys.readouterr().err
    assert (home / ".local/state/pronis/space.json").read_text() == damaged


def test_a_deleted_file_still_held_open_names_its_program(monkeypatch, tmp_path):
    monkeypatch.setattr(space, "LEAST_BYTES", 3_000_000)
    with tempfile.TemporaryFile(dir=tmp_path) as held:
        held.write(b"x" * 4_000_000)
        held.flush()
        rows = {row["id"]: row for row in space.held_open(tmp_path.stat().st_dev)}
        assert rows[f"held:{os.getpid()}"]["bytes"] >= 4_000_000
        assert rows[f"held:{os.getpid()}"]["clean"] is None


def test_a_cache_whose_tool_is_gone_is_listed_without_a_clean(home):
    fill(home, ".npm/_cacache")
    (only,) = space.scan()["folders"]
    assert (only["id"], only["clean"]) == ("npm", None)


def test_a_folder_too_slow_to_measure_is_named_with_those_after_it(home, monkeypatch):
    """The largest folder is the likeliest to be slow, and it was the one left out."""
    for name in ("aaa", "slow", "zzz"):
        fill(home, f".cache/{name}")
    (home / "bin/du").unlink()
    tool(home, "du", f"printf '200000\\t{home}/.cache/aaa\\n'; exec /bin/sleep 5")
    monkeypatch.setattr(space, "DU_TIMEOUT_S", 0.3)
    shown = space.scan()
    assert [row["name"] for row in shown["folders"]] == ["~/.cache/aaa"]
    assert shown["unmeasured"] == ["~", "~/.cache", "~/.cache/slow", "~/.cache/zzz", "~/bin"]


def test_docker_says_what_its_unused_images_would_free(home):
    images = {"Type": "Images", "Size": "29.3GB", "Reclaimable": "15.2GB (51%)"}
    tool(home, "docker", f"echo '{json.dumps(images)}'")
    (only,) = space.scan()["folders"]
    assert (only["id"], only["bytes"], only["frees"]) == ("docker", 29_300_000_000, 15_200_000_000)


def test_clean_runs_the_tools_own_command_and_nothing_else(home, capsys):
    tool(home, "uv", f'echo "$@" > {home}/ran')
    assert space.main(["--clean", "uv", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["cleaned"] == "uv"
    assert (home / "ran").read_text() == "cache prune\n"


@pytest.mark.parametrize("asked", ["~/.cache/worktrees", "../x", "uv cache"])
def test_anything_that_is_not_a_known_cache_is_refused(home, capsys, asked):
    assert space.main(["--clean", asked, "--json"]) == 1
    assert "not a cache this can clean" in capsys.readouterr().out


def test_a_tool_that_fails_says_why(home):
    tool(home, "uv", "echo 'cache is locked' >&2; exit 2")
    assert space.clean("uv") == {"error": "cache is locked"}
