"""space.py over a fake home and fake tools: what is listed, and what may be cleaned."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
from datetime import date, timedelta

import pytest

from machine.system import space


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(space, "LEAST_BYTES", 100_000)
    monkeypatch.setattr(space, "OUTSIDE", {})
    monkeypatch.setattr(space, "held_open", lambda devices: [])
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


@pytest.mark.parametrize("odd", [b"old \xff name", b"two\nlines"])
def test_a_folder_name_du_cannot_take_or_print_counts_in_the_folder_around_it(home, odd):
    fill(home, "Movies", 300_000)
    (home / os.fsdecode(odd)).mkdir()
    (home / os.fsdecode(odd) / "data").write_bytes(b"x" * 200_000)
    scan = space.scan()
    json.dumps(scan).encode()
    assert [row["name"] for row in scan["folders"]] == ["~/Movies", "~"]
    assert scan["unmeasured"] == []


@pytest.mark.parametrize("odd", ["a\rb", "a\x85b", "a\u2028b"])
def test_a_name_with_a_rarer_line_break_keeps_its_size(home, odd):
    fill(home, odd)
    scan = space.scan()
    assert [row["name"] for row in scan["folders"]] == [f"~/{odd}"]
    assert scan["unmeasured"] == []


def test_games_and_unknown_folders_are_listed_and_nothing_is_counted_twice(home):
    fill(home, ".local/share/Steam/steamapps/common/A Game", 900_000)
    (home / ".steam").mkdir()
    (home / ".steam/steam").symlink_to(home / ".local/share/Steam")
    fill(home, "Movies", 300_000)
    shown = {row["name"]: row for row in space.scan()["folders"]}
    assert set(shown) == {"~/.local/share/Steam/steamapps/common/A Game", "~/Movies"}
    assert "Steam" in shown["~/.local/share/Steam/steamapps/common/A Game"]["what"]


def test_many_folders_too_small_for_a_row_count_in_the_one_they_are_in(home):
    """Forty folders of 0.9 GB each were 36 GB that no row showed."""
    for n in range(4):
        fill(home, f".cache/small-{n}", 60_000)
    (only,) = space.scan()["folders"]
    assert only["name"] == "~/.cache" and 240_000 <= only["bytes"] < 350_000
    assert "smaller folders" in only["what"]
    file = home / ".local/state/pronis/space.json"
    today = json.loads(file.read_text())[date.today().isoformat()]
    file.write_text(json.dumps({(date.today() - timedelta(days=1)).isoformat(): today}))
    (home / ".cache/small-0/more").write_bytes(b"x" * 30_000)
    shutil.rmtree(home / ".cache/small-1")
    fill(home, ".cache/new", 90_000)
    (only,) = space.scan()["folders"]
    assert 55_000 <= only["grew"] < 75_000  # 30 more, 60 gone, 90 new


def test_a_small_folder_whose_parent_was_not_measured_counts_further_up():
    home, game = space.Path("~"), space.Path("~/Steam/common/Game")
    assert space.fold({home: 5, game: 7}) == {home: 12}


@pytest.mark.parametrize("before, now, grew", [
    # small yesterday, a row today: what was folded into it yesterday still counts on that side
    ({"~": 4, "~/c": 4, "~/c/a": 65}, {"~": 4, "~/c": 74, "~/c/a": 65}, {"~/c": 70, "~": 0}),
    # a row yesterday, small today: the folder around it shrank by what went
    ({"~": 4, "~/c": 400}, {"~": 4, "~/c": 10}, {"~": -390}),
    # gone today; and new today, which has no earlier size of its own
    ({"~": 4, "~/c": 400}, {"~": 4, "~/d": 300}, {"~": -400}),
    # a scan cut short before "~/c": what was inside it is not taken from the folder around it
    ({"~": 150, "~/c/z": 99}, {"~": 150, "~/c": 120, "~/c/z": 99}, {"~": 0}),
])
def test_growth_compares_the_same_folders_on_both_days(home, monkeypatch, before, now, grew):
    monkeypatch.setattr(space, "LEAST_BYTES", 100)
    space.growth(before, "2026-12-14")
    assert space.growth(now, "2026-12-15") == (grew, "2026-12-14")


def test_a_linked_home_and_a_linked_cache_are_followed(home, tmp_path_factory, monkeypatch):
    tool(home, "uv", "exit 0")
    fill(home, "elsewhere/uv")
    (home / ".cache").mkdir()
    (home / ".cache/uv").symlink_to(home / "elsewhere/uv")
    fill(home, ".cache/worktrees/copy")
    link = tmp_path_factory.mktemp("link") / "home"
    link.symlink_to(home)
    monkeypatch.setenv("HOME", str(link))
    shown = {row["id"]: row for row in space.scan()["folders"]}
    assert set(shown) == {"uv", "~/.cache/worktrees/copy"}
    assert shown["uv"]["clean"] and "working copy" in shown["~/.cache/worktrees/copy"]["what"]


def test_a_folder_that_cannot_be_read_or_went_away_does_not_stop_the_scan(home, monkeypatch):
    fill(home, "Movies")
    fill(home, ".config/locked", 10)
    listed = space.children
    monkeypatch.setattr(space, "children", lambda folder: [*listed(folder), folder / "gone"])
    (home / ".config").chmod(0)
    try:
        assert [row["name"] for row in space.scan()["folders"]] == ["~/Movies"]
    finally:
        (home / ".config").chmod(0o755)


def test_a_folder_on_another_disk_is_named_and_not_counted(home, monkeypatch):
    fill(home, "Movies")
    fill(home, "usb")
    fill(home, "part")
    real_devices, real_size = space.devices, space.disk_size
    monkeypatch.setattr(space, "devices", lambda paths: {
        path: {"usb": -1, "part": -2}.get(path.name, device) for path, device in real_devices(paths).items()})
    monkeypatch.setattr(space, "disk_size", lambda path: 5 if path.name == "usb" else real_size(path))
    shown = space.scan()
    assert shown["other_disks"] == ["~/usb"]
    names = {row["name"] for row in shown["folders"]}
    assert {"~/Movies", "~/part"} <= names and "~/usb" not in names  # "part" is of the same disk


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
            git(copy, "config", "status.showUntrackedFiles", "no")
    fill(home, ".cache/worktrees/no-git")
    for row in space.scan()["folders"]:
        said[row["name"].rsplit("/", 1)[-1]] = row["what"]
        assert row["clean"] is None
    copy = home / ".cache/worktrees/pushed"
    soon = time.monotonic() + 60
    git(copy, "worktree", "add", "-b", "side", str(home / "side"))
    (home / "side/data").write_text("more")
    git(home / "side", "commit", "-am", "y")
    assert space.is_saved(copy, soon) is False  # a clone's other branch goes with it
    git(home / "side", "push", "origin", "side")
    (copy / "data").write_text("more")
    git(copy, "stash")
    assert space.is_saved(copy, soon) is False  # and so does its stash
    assert space.is_saved(home / "side", soon) is True  # a worktree's stay in the repository
    assert "committed and pushed" in said["pushed"]
    assert "git ignores" in said["pushed"]  # an ignored key is lost with the copy, and git never says so
    assert "NOT saved" in said["unpushed"] and "NOT saved" in said["dirty"]
    assert "cannot say" in said["no-git"]
    assert space.is_saved(home / ".cache/worktrees/pushed", time.monotonic()) is None  # out of time


@pytest.mark.parametrize("setting", ["core.fsmonitor", "gpg.program"])
def test_asking_git_runs_no_program_the_copy_names(home, setting):
    (home / "bin/git").symlink_to(shutil.which("git", path="/usr/bin:/bin:/usr/local/bin"))
    tool(home, "planted", f"/bin/touch {home}/ran; exit 1")
    fill(home, "copy")
    git(home / "copy", "init", "-b", "main")
    git(home / "copy", "add", "data")
    git(home / "copy", "commit", "-m", "x")
    commit = subprocess.run([home / "bin/git", "-C", home / "copy", "cat-file", "commit", "HEAD"],
                            check=True, capture_output=True, text=True).stdout
    head, _, message = commit.partition("\n\n")
    signed = f"{head}\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n x\n -----END PGP SIGNATURE-----\n\n{message}"
    made = subprocess.run([home / "bin/git", "-C", home / "copy", "hash-object", "-t", "commit", "-w", "--stdin"],
                          check=True, capture_output=True, text=True, input=signed).stdout.strip()
    git(home / "copy", "update-ref", "HEAD", made)
    git(home / "copy", "config", "log.showSignature", "true")
    git(home / "copy", "config", setting, str(home / "bin/planted"))
    assert space.is_saved(home / "copy", time.monotonic() + 60) is False
    assert not (home / "ran").exists()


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


def test_a_scan_cut_short_keeps_what_an_earlier_one_measured_that_day(home):
    space.growth({"~/a": 1, "~/b": 2}, "2026-12-15")
    space.growth({"~/a": 3}, "2026-12-15")
    assert space.growth({"~/a": 4, "~/b": 4}, "2026-12-16") == ({"~/a": 1, "~/b": 2}, "2026-12-15")


def test_a_history_that_cannot_be_written_leaves_no_half_file(home, monkeypatch, capsys):
    def full(self, target):
        raise OSError("No space left on device")
    monkeypatch.setattr(space.Path, "replace", full)
    space.growth({"~/a": 1}, "2026-12-15")
    assert "not written" in capsys.readouterr().err
    assert list((home / ".local/state/pronis").iterdir()) == []


def test_a_history_folder_that_cannot_be_made_still_lists_the_folders(home, capsys):
    fill(home, "Movies")
    (home / ".local/state").mkdir(parents=True)
    (home / ".local/state").chmod(0o500)
    try:
        assert [row["name"] for row in space.scan()["folders"]] == ["~/Movies"]
    finally:
        (home / ".local/state").chmod(0o700)
    assert "not written" in capsys.readouterr().err


@pytest.mark.parametrize("damaged", ["{", "[]", '{"2026-12-15": 1}'])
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
        rows = {row["id"]: row for row in space.held_open({tmp_path.stat().st_dev})}
        assert rows[f"held:{os.getpid()}"]["bytes"] >= 4_000_000
        assert rows[f"held:{os.getpid()}"]["clean"] is None
        child = subprocess.Popen(["sleep", "30"], pass_fds=[held.fileno()])
        try:
            both = [row["id"] for row in space.held_open({tmp_path.stat().st_dev})]
        finally:
            child.kill()
            child.wait()
        assert both.count(f"held:{os.getpid()}") + both.count(f"held:{child.pid}") == 1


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


def test_a_place_outside_home_is_measured_while_a_slow_home_runs_out_of_time(
        home, tmp_path_factory, monkeypatch):
    """/tmp came after every home folder in one `du`, so a home too large to walk in two minutes
    left it out on the very disk it was filling."""
    outside = tmp_path_factory.mktemp("outside")
    fill(outside, "scratch")
    monkeypatch.setattr(space, "OUTSIDE", {str(outside): "Temporary files"})
    fill(home, ".cache/big")
    real_du = (home / "bin/du").resolve()
    (home / "bin/du").unlink()
    tool(home, "du", f'case "$*" in *"{home}"*) exec /bin/sleep 5;; esac\nexec {real_du} "$@"')
    monkeypatch.setattr(space, "DU_TIMEOUT_S", 1)
    shown = space.scan()
    assert [row["name"] for row in shown["folders"]] == [str(outside)]
    assert shown["folders"][0]["what"] == "Temporary files"
    assert "~/.cache/big" in shown["unmeasured"]


def test_dockers_build_cache_has_a_row_and_a_clean_of_its_own(home):
    rows = [{"Type": "Images", "Size": "50kB", "Reclaimable": "0B (0%)"},
            {"Type": "Build Cache", "Size": "18.96GB", "Reclaimable": "7.31GB"}]
    tool(home, "docker", "\n".join(f"echo '{json.dumps(r)}'" for r in rows))
    (only,) = space.scan()["folders"]
    assert (only["id"], only["bytes"], only["frees"]) == ("docker-build", 18_960_000_000, 7_310_000_000)
    assert only["clean"]["command"] == "docker builder prune --force"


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
