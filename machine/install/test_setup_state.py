"""The setup check the cockpit's banner reads: what it calls done, and the pin.

Two jobs. The first is the check itself, run against a fake root and a fake
home so a box mid-build and a finished one are both reachable from a test. The
second is the pin: every list here is a restatement of one in `install.sh`,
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
    # Every key the setup card could add, added the way it adds them.
    text = ""
    for key in setup_state.engine_config.keys(setup_state.engine_config.Dial.ASSISTANT):
        text = setup_state.engine_config.add(text, key, "test")
    config.write_text(text)


def test_an_empty_box_is_not_done(box):
    state = setup_state.read(str(box))
    assert state["done"] is False
    by_id = {s["id"]: s for s in state["steps"]}
    assert [s for s in by_id if not by_id[s]["ok"]] == [
        "repositories", "dependencies", "tokens", "units", "engine", "model", "memoryfield",
        "messages", "companions", "addons",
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
    # The same key, as the option the setup card ticks.
    assert [o["id"] for o in engine["options"]] == ["require_auth"]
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


def test_the_principals_and_repos_are_install_sh_s_own():
    text = INSTALL_SH.read_text()
    principals = re.search(r'^PRINCIPALS="([^"]+)"', text, re.MULTILINE)
    assert principals and principals.group(1).split() == list(setup_state.PRINCIPALS)
    repos = re.search(r'^REPO_LIST="([^"]+)"', text, re.MULTILINE | re.DOTALL)
    assert repos
    named = [entry.split(":")[0] for entry in repos.group(1).split()]
    assert named == list(setup_state.REPOS)


def test_messages_is_asked_until_answered_and_never_blocks(box):
    install_everything(box)
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "messages")
    assert step["ok"] is False and step["blocking"] is False and step["chosen"] is None
    assert [o["id"] for o in step["options"]] == list(setup_state.messages_choice.CHOICES)
    assert setup_state.read(str(box))["done"] is True

    setup_state.messages_choice.choose("off")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "messages")
    assert step["ok"] is True and step["chosen"] == "off"


def test_own_without_its_server_stays_short_with_the_command(box):
    setup_state.messages_choice.choose("own")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "messages")
    assert step["missing"] == ["the server"]
    assert step["fix"] == f"{box / 'machine/install/install.sh'} --messages own"
    config = Path.home() / ".config/hai/tuwunel/tuwunel.toml"
    config.parent.mkdir(parents=True)
    config.write_text("")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "messages")
    assert step["ok"] is False and step["missing"] == ["an answer"] and step["other"] is None
    setup_state.messages_choice.choose_other("yes")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "messages")
    assert step["ok"] is True and step["other"] is True
    setup_state.messages_choice.choose_other("no")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "messages")
    assert step["ok"] is True and step["other"] is False
    with pytest.raises(ValueError, match="yes or no"):
        setup_state.messages_choice.choose_other("maybe")


def test_the_choice_script_refuses_an_unknown_answer_and_writes_the_file(box):
    script = Path(__file__).resolve().parent / "messages_choice.py"
    env = {**setup_state.os.environ}
    bad = subprocess.run([sys.executable, str(script), "choose", "everyone"],
                         capture_output=True, text=True, env=env, check=False)
    assert bad.returncode == 2 and not setup_state.messages_choice.path().exists()
    ok = subprocess.run([sys.executable, str(script), "choose", "friend"],
                        capture_output=True, text=True, env=env, check=False)
    assert ok.returncode == 0 and '"friend"' in ok.stdout
    assert setup_state.messages_choice.path().read_text() == "friend\n"


def test_the_bridge_setting_is_validated_against_the_catalogue_and_shown_on_the_card(box):
    assert setup_state.messages_choice.choose_bridges("signal, telegram,signal") == ["signal", "telegram"]
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "messages")
    assert step["bridges"] == ["signal", "telegram"]
    for bad, why in (("myspace", "unknown network"),):
        with pytest.raises(ValueError, match=why):
            setup_state.messages_choice.choose_bridges(bad)
    unavailable = [k for k, ok in setup_state.messages_choice.catalogue().items() if not ok]
    assert unavailable, "the catalogue should still carry a network with no release"
    with pytest.raises(ValueError, match="cannot be enabled"):
        setup_state.messages_choice.choose_bridges(unavailable[0])
    assert setup_state.messages_choice.bridges_read() == ["signal", "telegram"]
    setup_state.messages_choice.choose_bridges("")
    assert setup_state.messages_choice.bridges_read() == []


def test_the_other_account_answer_is_stored_by_the_script_and_a_bad_one_refused(box):
    script = Path(__file__).resolve().parent / "messages_choice.py"
    bad = subprocess.run([sys.executable, str(script), "choose-other", "maybe"],
                         capture_output=True, text=True, check=False)
    assert bad.returncode == 2 and not setup_state.messages_choice.other_path().exists()
    ok = subprocess.run([sys.executable, str(script), "choose-other", "yes"],
                        capture_output=True, text=True, check=False)
    assert ok.returncode == 0 and '"other": true' in ok.stdout
    assert setup_state.messages_choice.other_path().read_text() == "yes\n"


def test_companions_never_block_and_name_what_is_ticked_but_missing(box):
    install_everything(box)
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "companions")
    assert step["options"] and step["blocking"] is False
    # Asked once, so the card offers the apps; never a fix before anything is ticked.
    assert step["missing"] == ["a choice"] and step["fix"] is None

    setup_state.companions.choose("")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "companions")
    assert step["ok"] is True and step["chosen"] == [] and step["fix"] is None

    setup_state.companions.choose("activitywatch")
    state = setup_state.read(str(box))
    step = next(s for s in state["steps"] if s["id"] == "companions")
    assert step["missing"] == ["ActivityWatch"] and step["chosen"] == ["activitywatch"]
    assert step["fix"].endswith("machine/install/companions.sh")
    assert state["done"] is True


def test_companions_ask_nothing_when_every_app_is_already_there(box, monkeypatch):
    rows = setup_state.companions.read()
    assert rows
    monkeypatch.setattr(setup_state.companions, "read",
                        lambda: [{**r, "installed": True} for r in rows])
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "companions")
    assert step["ok"] is True and step["missing"] == []


def test_new_addons_list_only_the_unaddressed_and_never_block(box):
    install_everything(box)
    addons = setup_state._addons_module()
    cat = addons.load_catalogue()
    assert cat
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "addons")
    assert step["blocking"] is False and step["ok"] is False
    assert [o["id"] for o in step["options"]] == sorted(cat)
    assert {"id", "name", "description", "enabled", "installed"} == set(step["options"][0])
    first, rest = sorted(cat)[0], sorted(cat)[1:]
    addons.dismiss([first], cat, addons.state_path())
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "addons")
    assert [o["id"] for o in step["options"]] == rest
    addons.dismiss(rest, cat, addons.state_path())
    state = setup_state.read(str(box))
    step = next(s for s in state["steps"] if s["id"] == "addons")
    assert step["ok"] is True and step["options"] == [] and state["done"] is True


def test_a_corrupt_addressed_file_leaves_the_addons_step_short_with_the_reason(box):
    addons = setup_state._addons_module()
    path = addons.addressed_path(addons.state_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("BAD")
    step = next(s for s in setup_state.read(str(box))["steps"] if s["id"] == "addons")
    assert step["ok"] is False and step["missing"] == ["the addons check"] and "BAD" in step["detail"]
