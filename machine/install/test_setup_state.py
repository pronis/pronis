"""The setup check the cockpit's banner reads: what it calls done, and the pin.

Two jobs. The first is the check itself, run against a fake root and a fake
home so a box mid-build and a finished one are both reachable from a test. The
second is the pin: every constant here is a restatement of one in `install.sh`,
and a restatement that drifts turns the banner into a confident lie — so each
list is read back out of the script it came from.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import setup_state  # noqa: E402

INSTALL_SH = Path(__file__).resolve().parent / "install.sh"
UNITS = Path(__file__).resolve().parents[1] / "boot/units"


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A fake box with nothing installed: an empty root and an empty home."""
    root = tmp_path / "hai-os"
    (root / "machine/boot/units").mkdir(parents=True)
    for unit in UNITS.glob("hai*"):
        (root / "machine/boot/units" / unit.name).write_text(unit.read_text())
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)
    monkeypatch.setenv("HAI_TOKEN_DIR", str(home / ".config/hai/tokens"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("OPENJARVIS_HOME", str(home / ".openjarvis"))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    # HOME as well as `Path.home`: `expanduser()` reads the environment, so a
    # `~/.openjarvis` left unscrubbed lets this suite grade the owner's own
    # box — the same leak `test_install.py`'s fixtures were once fixed for.
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: home))
    return root


def install_everything(root: Path) -> None:
    """What a finished `install.sh` leaves behind, minus the model backend."""
    for repo in setup_state.REPOS:
        (root / repo / ".venv/bin").mkdir(parents=True)
        (root / repo / ".venv/bin/python").write_text("")
    tokens = Path(setup_state.os.environ["HAI_TOKEN_DIR"])
    tokens.mkdir(parents=True)
    for principal in setup_state.PRINCIPALS:
        (tokens / principal).write_text("deadbeef")
    units = Path(setup_state.os.environ["XDG_CONFIG_HOME"]) / "systemd/user"
    units.mkdir(parents=True)
    for unit in (root / "machine/boot/units").glob("hai*"):
        (units / unit.name).symlink_to(unit)
    config = Path(setup_state.os.environ["OPENJARVIS_HOME"]) / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("\n".join([
        '[engine.llamacpp]', 'host = "http://127.0.0.1:18701"',
        "[tools]", "[plugins]", "[channel]", "[channel.identity]", "[analytics]",
        "[security.approval_policy]", "taint_tracking = true",
        "sink_policy_asks = true", "trust_local_mcp = true", "require_auth = true",
        "policy_decide_endpoint = true", 'policy_write_principals = ["cockpit"]',
        'memory_wrap_principals = ["scheduler"]', 'sandboxed = "destructive"',
    ]))


def test_an_empty_box_is_not_done(box):
    state = setup_state.read(str(box))
    assert state["done"] is False
    by_id = {s["id"]: s for s in state["steps"]}
    assert [s for s in by_id if not by_id[s]["ok"]] == [
        "repositories", "dependencies", "tokens", "units", "engine", "model", "memoryfield"
    ]
    assert by_id["tokens"]["missing"] == list(setup_state.PRINCIPALS)
    assert by_id["engine"]["missing"] == ["the file itself"]


def test_an_installed_box_is_done_without_a_model(box):
    install_everything(box)
    state = setup_state.read(str(box))
    by_id = {s["id"]: s for s in state["steps"]}
    # The model is the seventh step and `install.sh` never spends its 2.9 GB:
    # it is reported, with the command that would, and holds nothing open.
    assert by_id["model"]["ok"] is False
    assert by_id["model"]["blocking"] is False
    assert by_id["model"]["fix"].endswith("machine/install/model-backend.sh")
    assert by_id["memoryfield"]["blocking"] is False
    assert state["done"] is True
    assert all(s["ok"] for s in state["steps"] if s["blocking"])


def test_a_config_missing_one_section_is_not_done(box):
    install_everything(box)
    config = Path(setup_state.os.environ["OPENJARVIS_HOME"]) / "config.toml"
    config.write_text(config.read_text().replace("require_auth = true", ""))
    state = setup_state.read(str(box))
    engine = next(s for s in state["steps"] if s["id"] == "engine")
    assert engine["missing"] == ["require_auth"]
    # The cost, not the pattern: the banner says what an absent line buys.
    assert "answer an approval" in engine["detail"]
    assert state["done"] is False


def test_the_script_runs_and_prints_one_json_object():
    proc = subprocess.run(
        [sys.executable, str(Path(setup_state.__file__))],
        capture_output=True, text=True, check=True,
    )
    assert setup_state.json.loads(proc.stdout)["steps"]


# -- the pin ----------------------------------------------------------------


def test_every_config_section_install_sh_checks_is_checked_here():
    """`install.sh`'s own greps over an existing engine config, one for one."""
    # Only the greps against the engine config: the script greps other files
    # too (the omp profile for its model id), and those are not config sections.
    pin = re.compile(r"""grep -q '([^']+)' "\$ENGINE_CONFIG\"""")
    patterns = pin.findall(INSTALL_SH.read_text())
    assert patterns, "install.sh's grep line shape changed — this pin reads nothing"
    assert [p for p, _ in setup_state.CONFIG_KEYS] == patterns


def test_the_principals_and_repos_are_install_sh_s_own():
    text = INSTALL_SH.read_text()
    principals = re.search(r'^PRINCIPALS="([^"]+)"', text, re.MULTILINE)
    assert principals and principals.group(1).split() == list(setup_state.PRINCIPALS)
    repos = re.search(r'^REPO_LIST="([^"]+)"', text, re.MULTILINE | re.DOTALL)
    assert repos
    named = [entry.split(":")[0] for entry in repos.group(1).split()]
    assert named == list(setup_state.REPOS)
