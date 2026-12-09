"""tabs_at_work: the panes at work on either cockpit socket, as pane_state.sh records them."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from machine.policy import tabs_at_work  # noqa: E402

NOW = 1_000_000.0


def _panes(by_socket: dict[str, str]):
    def run(argv, **kwargs):
        socket = argv[2]
        if socket in by_socket:
            return subprocess.CompletedProcess(argv, 0, by_socket[socket], "")
        return subprocess.CompletedProcess(argv, 1, "", "no server running on /tmp/tmux-1000/" + socket)
    return run


def test_every_tab_also_counts_an_agent_waiting_and_a_plain_tab_drawing(tmp_path):
    rows = "\n".join([
        f"%1\t0\t{NOW - 5}\tworking",    # an agent mid-turn
        f"%2\t0\t{NOW - 5}\twaiting",    # asked a question: its turn is not over
        f"%3\t0\t{NOW - 5}\t",           # a build in a shell tab, drawing
        f"%4\t0\t{NOW - 600}\t",         # a quiet shell
        f"%5\t0\t{NOW - 600}\tdone",     # an agent between turns
        f"%6\t1\t{NOW - 5}\tworking",    # a dead pane
    ])
    for socket in tabs_at_work.SOCKETS:  # the new socket, and the old one before setup's switch
        run = _panes({socket: rows})
        assert tabs_at_work.at_work(now=NOW, run=run, subagents=tmp_path) == ["%1"]
        assert tabs_at_work.at_work(now=NOW, run=run, subagents=tmp_path, every_tab=True) == ["%1", "%2", "%3"]


def test_no_server_is_no_tab_and_a_tmux_that_does_not_answer_is_none(tmp_path):
    assert tabs_at_work.at_work(now=NOW, run=_panes({}), subagents=tmp_path, every_tab=True) == []

    def hangs(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, 5)
    assert tabs_at_work.at_work(now=NOW, run=hangs, subagents=tmp_path, every_tab=True) is None
