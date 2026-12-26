"""The `clean-caches` job: what it empties, what it must leave, and a run as the runner runs it."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

from background import clean_caches

SCRIPT = Path(__file__).with_name("clean_caches.py")
DAY = 86400


def touch(path: Path, age_days: float, size: int = 1000, *, read_days: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    now = time.time()
    read = age_days if read_days is None else read_days
    os.utime(path, (now - read * DAY, now - age_days * DAY))
    return path


def test_old_temporary_files_go_and_anything_recent_or_alive_stays(tmp_path):
    old = touch(tmp_path / "claude-1000" / "s" / "old-session" / "big.bin", 10, 5000)
    new = touch(tmp_path / "pytest-of-me" / "fresh.txt", 1)
    read = touch(tmp_path / "kept-open.log", 30, read_days=0)
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(str(tmp_path / "live.sock"))
    os.utime(tmp_path / "live.sock", (time.time() - 30 * DAY,) * 2)
    for folder in (old.parent, old.parent.parent):
        os.utime(folder, (time.time() - 10 * DAY,) * 2)
    assert {p.name for p in tmp_path.rglob("*")} >= {"big.bin", "fresh.txt", "kept-open.log"}

    freed = clean_caches.clean_tmp(tmp_path, 7)

    sock.close()
    assert freed == 5000
    assert not old.exists() and not old.parent.exists(), "an emptied old folder stays behind"
    assert new.exists() and read.exists() and (tmp_path / "live.sock").exists()


def test_links_locks_mounts_and_other_peoples_folders_are_safe(tmp_path, monkeypatch):
    precious = touch(tmp_path / "home" / "notes.md", 30)
    temp = tmp_path / "tmp"
    temp.mkdir()
    (temp / "to-home").symlink_to(tmp_path / "home")
    os.utime(temp / "to-home", (time.time() - 30 * DAY,) * 2, follow_symlinks=False)
    lock = touch(temp / ".X0-lock", 30)
    pid = touch(temp / "server.pid", 30)
    mounted = touch(temp / "sshfs" / "remote.txt", 30)
    real_lstat = os.lstat

    def lstat(path, *args, **kwargs):  # "sshfs" sits on another device, as a mount does
        st = real_lstat(path, *args, **kwargs)
        if str(path).endswith("sshfs"):
            return os.stat_result((*st[:2], st.st_dev + 1, *st[3:]))
        return st

    monkeypatch.setattr(clean_caches.os, "lstat", lstat)
    clean_caches.clean_tmp(temp, 7)
    assert precious.exists() and lock.exists() and pid.exists() and mounted.exists()
    assert not (temp / "to-home").is_symlink(), "an old link should go, without being followed"


def test_a_root_that_is_or_holds_the_home_folder_is_refused(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    for root in (home, tmp_path, Path("/")):
        assert clean_caches.unsafe_root(root, home), root
    assert not clean_caches.unsafe_root(tmp_path / "tmp", home)


def test_a_failing_tool_is_named_in_the_report(tmp_path):
    fake = tmp_path / "no-bin" / "docker"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\necho 'Cannot connect to the Docker daemon' >&2\nexit 1\n")
    fake.chmod(0o755)
    done = run_job(tmp_path)
    assert done.stdout.strip() == "Nothing to clean. Failed: Docker images, Docker build cache."
    assert (tmp_path / "report.txt").read_text() == done.stdout.strip()


def test_lock_folders_bind_mounts_and_fresh_links_stay(tmp_path):
    temp = tmp_path / "tmp"
    lock_dir = temp / "build.lock"
    lock_dir.mkdir(parents=True)
    os.utime(lock_dir, (time.time() - 30 * DAY,) * 2)
    singleton = touch(temp / "profile" / "SingletonLock", 30)
    bound = touch(temp / "bound" / "data.txt", 30)
    (temp / "fresh").symlink_to(tmp_path / "anywhere")
    clean_caches.clean_tmp(temp, 7, mounted={str(temp / "bound")})
    assert lock_dir.is_dir() and singleton.exists() and bound.exists()
    assert (temp / "fresh").is_symlink()


def test_mount_points_are_read_with_their_spaces(tmp_path):
    info = tmp_path / "mountinfo"
    info.write_text("35 35 98:0 /x /tmp/back\\134slash rw - ext3 /dev/root rw\n"
                    "36 35 98:0 /mnt1 /tmp/my\\040drive rw - ext3 /dev/root rw\n"
                    "37 35 98:0 / / rw - ext4 /dev/sda1 rw\n")
    assert clean_caches.mounts(info) == {"/tmp/my drive", "/tmp/back\\slash", "/"}
    assert clean_caches.mounts(tmp_path / "missing") == set()


def test_a_folder_inside_home_is_refused_too(tmp_path):
    home = tmp_path / "home"
    assert clean_caches.unsafe_root(home / "Documents", home)


def test_a_symlinked_stremio_cache_is_not_followed(tmp_path):
    home = tmp_path / "home"
    target = touch(tmp_path / "other-drive" / "film.part", 0)
    link = home / clean_caches.STREMIO_STREAMS[0]
    link.parent.mkdir(parents=True)
    link.symlink_to(target.parent)
    proc = tmp_path / "proc"
    proc.mkdir()
    assert clean_caches.clean_stremio(home, proc) == 0
    assert target.exists()


@pytest.mark.parametrize("days", ["nan", "inf", "1.5", "-3"])
def test_a_day_count_that_is_not_a_whole_number_from_1_is_refused(tmp_path, days):
    done = run_job(tmp_path, PRONIS_CLEAN_TMP_DAYS=days)
    assert done.returncode == 2 and "not a whole number of days" in done.stderr


def test_files_of_another_user_are_left_alone(tmp_path):
    other = touch(tmp_path / "theirs.bin", 30)
    assert clean_caches.clean_tmp(tmp_path, 7, uid=os.getuid() + 1) == 0
    assert other.exists()


def stremio_home(tmp_path) -> tuple[Path, Path, Path]:
    app = tmp_path / ".var/app/com.stremio.Stremio"
    stream = touch(app / ".stremio-server/stremio-cache/abc/0", 0, 4000)
    web = touch(app / "cache/Smart Code ltd/stremio/QtWebEngine/x", 0, 1000)
    login = touch(app / "data/Smart Code ltd/stremio/Local Storage/leveldb/1", 0)
    return stream, web, login


def fake_proc(tmp_path, cmdline: bytes) -> Path:
    proc = tmp_path / "proc"
    (proc / "4242").mkdir(parents=True)
    (proc / "4242" / "cmdline").write_bytes(cmdline)
    (proc / "self").mkdir()
    return proc


def test_stremio_caches_go_and_its_login_stays(tmp_path):
    stream, web, login = stremio_home(tmp_path)
    proc = fake_proc(tmp_path, b"/usr/bin/bash\0")
    assert clean_caches.clean_stremio(tmp_path, proc) == 5000
    assert not stream.exists() and not web.exists() and login.exists()


def test_a_playing_stream_keeps_every_cache(tmp_path):
    stream, web, _ = stremio_home(tmp_path)
    proc = fake_proc(tmp_path, b"node\0/app/libexec/stremio/server.js\0")
    assert clean_caches.clean_stremio(tmp_path, proc) == 0
    assert stream.exists() and web.exists()


def test_the_idle_app_service_keeps_only_the_web_cache(tmp_path):
    """The Flatpak's background service, running all day on the owner's box (2026-12-25)."""
    stream, web, _ = stremio_home(tmp_path)
    proc = fake_proc(tmp_path, b"/app/libexec/stremio/stremio\0--gapplication-service\0")
    assert clean_caches.clean_stremio(tmp_path, proc) == 4000
    assert not stream.exists() and web.exists()


def run_job(tmp_path, **env) -> subprocess.CompletedProcess[str]:
    home, temp = tmp_path / "home", tmp_path / "tmp"
    home.mkdir(exist_ok=True)
    temp.mkdir(exist_ok=True)
    # No uv or docker on PATH: the test must never prune the real caches of the box it runs on.
    return subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=60, check=False,
        env={"HOME": str(home), "PRONIS_CLEAN_TMP_ROOT": str(temp), "PATH": str(tmp_path / "no-bin"),
             "PRONIS_JOB_REPORT": str(tmp_path / "report.txt"), **env})


def test_a_run_as_the_runner_runs_it_cleans_and_reports(tmp_path):
    big = touch(tmp_path / "tmp" / "old.bin", 30, 0)
    os.truncate(big, 2_000_000_000)  # sparse: the size a real leftover has, none of its disk
    os.utime(big, (time.time() - 30 * DAY,) * 2)

    done = run_job(tmp_path)

    assert done.returncode == 0, done.stderr
    # Stremio's part reads the real /proc here; the unit tests above cover it.
    assert done.stdout.startswith("Cleaned: ") and "temporary files 2.0 GB" in done.stdout, done.stdout
    # No surface and no notify-send here, so the line falls back to the runner's quiet row.
    assert (tmp_path / "report.txt").read_text() == done.stdout.strip()
    assert "could not send the notice" in done.stderr
    assert not (tmp_path / "tmp" / "old.bin").exists()


def test_room_freed_is_a_notice_saying_how_much(tmp_path):
    big = touch(tmp_path / "tmp" / "old.bin", 30, 0)
    os.truncate(big, 2_000_000_000)
    os.utime(big, (time.time() - 30 * DAY,) * 2)
    sent = tmp_path / "sent.txt"
    fake = tmp_path / "no-bin" / "notify-send"  # the surface's socket is unreachable without a token
    fake.parent.mkdir()
    fake.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {sent}\n')
    fake.chmod(0o755)

    done = run_job(tmp_path)

    assert done.returncode == 0, done.stderr
    args = sent.read_text().splitlines()
    assert args[0].startswith("--app-name=") and args[0] != "--app-name=", args
    assert args[1] == "--urgency=low"
    assert args[2] == "Freed 2.0 GB" and "temporary files 2.0 GB" in args[3], args
    assert not (tmp_path / "report.txt").exists(), "the notice replaces the quiet row"


def test_a_tool_that_reports_on_stderr_counts_as_run(tmp_path):
    """uv prints its prune report on stderr and nothing on stdout (uv 0.12.7, 2026-12-25)."""
    fake = tmp_path / "no-bin" / "uv"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\necho 'Pruning cache at: x' >&2\n")
    fake.chmod(0o755)
    done = run_job(tmp_path)
    assert done.stdout.strip() == "Cleaned: uv cache pruned.", done.stdout


def test_nothing_to_clean_writes_no_report(tmp_path):
    done = run_job(tmp_path)
    assert (done.returncode, done.stdout.strip()) == (0, "Nothing to clean.")
    assert not (tmp_path / "report.txt").exists()


def test_a_bad_number_of_days_stops_before_deleting_anything(tmp_path):
    old = touch(tmp_path / "tmp" / "old.bin", 30)
    done = run_job(tmp_path, PRONIS_CLEAN_TMP_DAYS="0")
    assert done.returncode == 2 and "not a whole number of days" in done.stderr
    assert old.exists()
