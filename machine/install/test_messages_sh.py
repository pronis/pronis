"""install.sh's *Messages* choice (D.76): parsed, stored, kept by a re-run, and
what each value installs. messages.sh is driven on a fake HOME with stand-ins
for run/step/note and fake systemctl and tailscale-free python on the path."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTALL = HERE / "install.sh"
MESSAGES = HERE / "messages.sh"

DRIVER = """
set -eu
DRY={dry}; REPOS="$HOME/repos"; MESSAGES_FLAG="{flag}"
step() {{ echo "== $*"; }}; note() {{ echo "   $*"; }}; fail() {{ echo "FAIL $*"; exit 1; }}
run() {{ echo "+ $1"; if [ "$DRY" = 0 ]; then sh -c "$1"; fi; }}
. "{messages}"
messages_resolve
echo "resolved=$MESSAGES"
messages_install
"""


def _box(tmp_path: Path, federation_exit: int = 0) -> dict:
    home = tmp_path / "home"
    (home / "repos/hai-texting/.venv/bin").mkdir(parents=True)
    log = tmp_path / "calls.log"
    # A python that records what it was asked and exits like `federation` would.
    py = home / "repos/hai-texting/.venv/bin/python"
    py.write_text(
        f'#!/bin/sh\necho "matrix $*" >> {log}\n'
        f'case "$*" in *federation*) exit {federation_exit};; esac\n'
    )
    py.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    sysctl = bin_dir / "systemctl"
    sysctl.write_text(f'#!/bin/sh\necho "systemctl $*" >> {log}\n')
    sysctl.chmod(0o755)
    return {"home": home, "log": log, "bin": bin_dir}


def _drive(tmp_path: Path, box: dict, flag: str = "", dry: int = 0):
    env = dict(os.environ, HOME=str(box["home"]), PATH=f"{box['bin']}:{os.environ['PATH']}")
    return subprocess.run(
        ["sh", "-c", DRIVER.format(dry=dry, flag=flag, messages=MESSAGES)],
        env=env, capture_output=True, text=True, timeout=60,
    )


def _calls(box: dict) -> list[str]:
    return box["log"].read_text().splitlines() if box["log"].exists() else []


def _stored(box: dict) -> str | None:
    f = box["home"] / ".config/hai/messages"
    return f.read_text().strip() if f.exists() else None


def test_default_is_off_and_installs_nothing(tmp_path):
    box = _box(tmp_path)
    r = _drive(tmp_path, box)
    assert "resolved=off" in r.stdout and r.returncode == 0, r.stdout + r.stderr
    assert _calls(box) == []
    assert _stored(box) == "off"


def test_own_runs_the_steps_in_order_and_is_remembered(tmp_path):
    box = _box(tmp_path)
    r = _drive(tmp_path, box, flag="own")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _calls(box) == [
        "matrix -m hai_texting.cli matrix install-binary",
        "matrix -m hai_texting.cli matrix install-cinny",
        "systemctl --user enable --now hai-cinny.service",
        "systemctl --user enable --now hai-cinny-other.service",
        "matrix -m hai_texting.cli matrix init",
        "systemctl --user enable --now hai-tuwunel.service",
        "matrix -m hai_texting.cli matrix owner",
        "matrix -m hai_texting.cli matrix federation",
    ]
    assert _stored(box) == "own"
    # a re-run with no flag keeps the answer, and runs the (idempotent) steps again
    r2 = _drive(tmp_path, box)
    assert "resolved=own" in r2.stdout


def test_operator_missing_is_a_note_not_a_failure(tmp_path):
    box = _box(tmp_path, federation_exit=3)
    r = _drive(tmp_path, box, flag="own")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "one root step" in r.stdout


def test_friend_is_recorded_and_installs_nothing(tmp_path):
    box = _box(tmp_path)
    r = _drive(tmp_path, box, flag="friend")
    assert r.returncode == 0 and "not built yet" in r.stdout
    assert _calls(box) == [] and _stored(box) == "friend"


def test_a_flag_replaces_the_stored_answer_and_garbage_reads_as_off(tmp_path):
    box = _box(tmp_path)
    _drive(tmp_path, box, flag="friend")
    assert "resolved=off" in _drive(tmp_path, box, flag="off").stdout
    assert _stored(box) == "off"
    (box["home"] / ".config/hai/messages").write_text("banana\n")
    assert "resolved=off" in _drive(tmp_path, box).stdout


def test_dry_run_writes_and_executes_nothing(tmp_path):
    box = _box(tmp_path)
    r = _drive(tmp_path, box, flag="own", dry=1)
    assert "+ " in r.stdout and "federation" in r.stdout
    assert _calls(box) == [] and _stored(box) is None


def test_install_sh_accepts_the_flag_and_rejects_other_values(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("XDG_DATA_HOME", "OPENJARVIS_HOME")}
    env["HOME"] = str(home)
    bad = subprocess.run(["sh", str(INSTALL), "--messages", "maybe"], env=env,
                         capture_output=True, text=True, timeout=60)
    assert bad.returncode == 2 and "--messages needs off, own, or friend" in bad.stderr
    ok = subprocess.run(["sh", str(INSTALL), "--dry-run", "--messages", "own"], env=env,
                        capture_output=True, text=True, timeout=60)
    # the dry run may stop at step 1 on a bare box; what matters is the banner
    assert "messages: own" in ok.stdout, ok.stdout + ok.stderr
    assert not (home / ".config/hai/messages").exists()


# ---- bridges by setup (B5) ------------------------------------------------

def _bridge_calls(box):
    return [c.split("cli matrix ", 1)[1] for c in _calls(box) if "bridges" in c]


def _drive_bridges(tmp_path, box, flag="own", bridges="", set_flag=True, dry=0):
    driver = DRIVER.replace('MESSAGES_FLAG="{flag}"', 'MESSAGES_FLAG="{flag}"; BRIDGES_FLAG="{b}"; BRIDGES_SET={s}')
    env = dict(os.environ, HOME=str(box["home"]), PATH=f"{box['bin']}:{os.environ['PATH']}")
    return subprocess.run(
        ["sh", "-c", driver.format(dry=dry, flag=flag, messages=MESSAGES, b=bridges, s=int(set_flag))],
        env=env, capture_output=True, text=True, timeout=60)


def test_own_enables_each_listed_bridge_after_the_server_and_remembers_them(tmp_path):
    box = _box(tmp_path)
    r = _drive_bridges(tmp_path, box, bridges="signal telegram")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _bridge_calls(box) == ["bridges enable signal", "bridges enable telegram"]
    assert _calls(box).index("matrix -m hai_texting.cli matrix federation") \
        < _calls(box).index("matrix -m hai_texting.cli matrix bridges enable signal")
    assert (box["home"] / ".config/hai/bridges").read_text().strip() == "signal telegram"
    # a re-run with no flag enables the stored list again
    box["log"].unlink()
    _drive_bridges(tmp_path, box, bridges="", set_flag=False)
    assert _bridge_calls(box) == ["bridges enable signal", "bridges enable telegram"]


def test_no_listed_bridge_installs_none(tmp_path):
    box = _box(tmp_path)
    assert _drive_bridges(tmp_path, box, set_flag=False).returncode == 0
    assert _bridge_calls(box) == []


def test_off_and_friend_enable_no_bridge_even_when_listed(tmp_path):
    for flag in ("off", "friend"):
        box = _box(tmp_path / flag)
        _drive_bridges(tmp_path, box, flag=flag, bridges="signal")
        assert _bridge_calls(box) == []


def test_a_failing_bridge_is_told_and_the_rest_still_run(tmp_path):
    box = _box(tmp_path)
    py = box["home"] / "repos/hai-texting/.venv/bin/python"
    py.write_text(py.read_text() + 'case "$*" in *"enable signal"*) exit 1;; esac\n')
    r = _drive_bridges(tmp_path, box, bridges="signal telegram")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _bridge_calls(box) == ["bridges enable signal", "bridges enable telegram"]
    assert "bridge not enabled: signal" in r.stdout


def test_dry_run_enables_no_bridge(tmp_path):
    box = _box(tmp_path)
    r = _drive_bridges(tmp_path, box, bridges="signal", dry=1)
    assert "would: " in r.stdout and "bridges enable signal" in r.stdout
    assert _calls(box) == [] and not (box["home"] / ".config/hai/bridges").exists()


def test_install_sh_refuses_an_unknown_or_unavailable_bridge(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("XDG_DATA_HOME", "OPENJARVIS_HOME")}
    env["HOME"] = str(home)
    bad = subprocess.run(["sh", str(INSTALL), "--dry-run", "--bridges", "myspace"], env=env,
                         capture_output=True, text=True, timeout=60)
    assert bad.returncode == 2 and "unknown network 'myspace'" in bad.stderr


def test_the_jarvis_watch_token_is_minted_only_where_jarvis_is_enabled(tmp_path):
    box = _box(tmp_path)
    conf = box["home"] / ".config/hai/jarvis.toml"
    conf.parent.mkdir(parents=True)
    for text, minted in (("enabled = false\n", False), ("enabled = \"yes\"\n", False),
                         ("not toml [", False), ("enabled = true\n", True)):
        conf.write_text(text)
        box["log"].unlink(missing_ok=True)
        r = _drive(tmp_path, box, flag="own")
        assert r.returncode == 0, r.stdout + r.stderr
        calls = _calls(box)
        assert ("matrix -m hai_texting.cli matrix watch-token" in calls) is minted, text
        if minted:
            i = calls.index("matrix -m hai_texting.cli matrix owner")
            assert calls[i + 1] == "matrix -m hai_texting.cli matrix watch-token"
