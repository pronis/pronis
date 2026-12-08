"""setup_run.py: the Activity panel hears an update's setup run start and end."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import setup_run


@pytest.mark.parametrize(("exit_code", "last"), [(0, "update done"), (3, "update did not finish")])
def test_the_run_says_it_started_then_how_it_ended(tmp_path: Path, monkeypatch, exit_code, last):
    said: list[tuple[str, str, str]] = []
    marked: list[str] = []
    monkeypatch.setattr(setup_run.notify, "send", lambda title, body, urgency="normal", **kw:
                        said.append((title, body, kw.get("ref", ""))))
    monkeypatch.setattr(setup_run.notify, "done", marked.append)
    install = tmp_path / "install.sh"
    stdin = tmp_path / "stdin"
    install.write_text(f"readlink /proc/self/fd/0 > {stdin}\nexit {exit_code}\n")

    # Hand the run a pipe for its input, as a tab's tty would be: install.sh must still read /dev/null.
    read, write = os.pipe()
    saved = os.dup(0)
    os.dup2(read, 0)
    try:
        assert setup_run.main(["a new step"], install) == exit_code
    finally:
        os.dup2(saved, 0)
        for fd in (read, write, saved):
            os.close(fd)
    assert stdin.read_text().strip() == "/dev/null"  # unattended: no question waits on a tty
    assert [t.split(" ", 1)[1] for t, _, _ in said] == ["update started", last]
    assert said[0][1].startswith("Updating: a new step. ")
    assert said[0][2] == setup_run.REF and marked == [setup_run.REF]
    assert (f"exit code {exit_code}" in said[1][1]) == bool(exit_code)


def test_a_notice_that_cannot_be_shown_never_stops_the_run(tmp_path: Path, monkeypatch):
    def down(*a, **kw):
        raise OSError("no surface, no notify-send")
    monkeypatch.setattr(setup_run.notify, "send", down)
    monkeypatch.setattr(setup_run.notify, "done", down)
    ran = tmp_path / "ran"
    install = tmp_path / "install.sh"
    install.write_text(f"touch {ran}\n")
    assert setup_run.main([], install) == 0 and ran.exists()


def test_the_started_notice_names_the_first_titles_and_counts_the_rest():
    titles = [f"change {n}" for n in range(1, 8)]
    assert setup_run.updating(titles) == "Updating: change 1; change 2; change 3; change 4; change 5; and 2 more. "
    assert setup_run.updating([]) == ""
