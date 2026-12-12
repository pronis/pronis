"""rename_runtime: the engine config's old plugin names take their plain ones, nothing else on the file moves."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import tomllib
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rename_runtime

#: The shape of a live engine config (a commented `[plugins]` table, the list over several lines), invented values.
CONFIG = """\
# Hand-edited: keep my comments.
[engine.llamacpp]
host = "http://127.0.0.1:18701"
api_key = "not-a-real-key"

[tools]
enabled = ["think", "calculator"]  # "hai_senses.plugin" is only a word here

[plugins]
# hai_context.memory.plugin added 2026-09-08: the memory tiers.
# A bracket ] and a "quote in a comment must not end the list.
modules = [
    "hai_senses.plugin",
    "hai_context.memory.plugin",  # memory
    "hai_research.plugin",
    "background.plugin",
]

[channel]
enabled = true
"""
NEW = ["senses.plugin", "context.memory.plugin", "research.plugin", "background.plugin"]


@pytest.fixture(autouse=True)
def packages(tmp_path_factory, monkeypatch):
    """A repos root holding every plain package, as a box past R2 has; a test removes one to stand for a stale checkout."""
    root = tmp_path_factory.mktemp("root")
    for package in rename_runtime.PLUGIN_PACKAGES.values():
        (root / package / "src" / package).mkdir(parents=True)
    (root / "context/src/context/memory").mkdir(parents=True)
    (root / "context/src/context/memory/composite.py").write_text('KEYS = ("composite", "hai")\n')
    monkeypatch.setattr(rename_runtime, "ROOT", root)
    return root


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(CONFIG)
    return path


def modules(path: Path) -> list[str]:
    return tomllib.loads(path.read_text())["plugins"]["modules"]


def test_the_old_names_become_plain_and_every_other_byte_stays(config):
    lines = rename_runtime.run(config)
    assert modules(config) == NEW and len(lines) == 1 and lines[0].startswith("changed ")
    expect = (CONFIG.replace('"hai_senses.plugin",\n', '"senses.plugin",\n', 1)
              .replace('"hai_context.memory.plugin",  #', '"context.memory.plugin",  #')
              .replace('"hai_research.plugin"', '"research.plugin"'))
    assert config.read_text() == expect


def test_a_second_run_changes_nothing_and_pending_is_empty(config):
    rename_runtime.run(config)
    done = config.read_text()
    assert rename_runtime.run(config) == [] and rename_runtime.pending(config) == []
    assert config.read_text() == done


def test_pending_names_the_plugins_before_anything_is_written(config):
    card = rename_runtime.pending(config)
    assert len(card) == 1
    assert "hai_senses.plugin, hai_context.memory.plugin, hai_research.plugin take their plain names" in card[0]
    assert config.read_text() == CONFIG


def test_a_name_listed_both_ways_keeps_one_entry(config):
    config.write_text(CONFIG.replace('    "background.plugin",\n', '    "background.plugin",\n    "senses.plugin",\n    "hai_context.memory.plugin",\n'))
    rename_runtime.run(config)
    assert modules(config) == NEW
    listed = config.read_text().split("modules = [")[1].split("]\n")[0]
    assert "hai_" not in listed and listed.count("senses.plugin") == 1 and listed.count("context.memory.plugin") == 1


def test_both_spellings_on_one_line_collapse(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text('[plugins]\nmodules = ["senses.plugin", "hai_senses.plugin", "background.plugin"]\n')
    rename_runtime.run(path)
    assert modules(path) == ["senses.plugin", "background.plugin"]


def test_an_unknown_hai_module_is_left_alone(tmp_path):
    path = tmp_path / "c.toml"
    text = '[plugins]\nmodules = ["hai_foo.plugin", "hai_senses.plugin"]\n'
    path.write_text(text)
    rename_runtime.run(path)
    assert modules(path) == ["hai_foo.plugin", "senses.plugin"]


def test_a_config_with_no_plugins_list_is_untouched(tmp_path):
    for text in ('[tools]\nenabled = ["hai_senses.plugin"]\n', "[plugins]\nother = 1\n", ""):
        path = tmp_path / "c.toml"
        path.write_text(text)
        assert rename_runtime.run(path) == [] and rename_runtime.pending(path) == []
        assert path.read_text() == text


def test_a_missing_file_is_reported_not_created(tmp_path):
    path = tmp_path / "none" / "config.toml"
    assert "not found" in rename_runtime.run(path)[0]
    assert rename_runtime.pending(path) == [] and not path.parent.exists()


def test_dry_run_writes_nothing(config):
    lines = rename_runtime.run(config, dry_run=True)
    assert lines and lines[0].startswith("would change ") and config.read_text() == CONFIG
    assert list(config.parent.iterdir()) == [config]


def test_the_mode_survives_and_no_temp_file_is_left(config):
    config.chmod(0o600)
    rename_runtime.run(config)
    assert config.stat().st_mode & 0o777 == 0o600 and list(config.parent.iterdir()) == [config]


def test_main_takes_the_config_flag_and_dry_run(config, capsys):
    assert rename_runtime.main(["--config", str(config), "--dry-run"]) == 0
    assert "would change" in capsys.readouterr().out and config.read_text() == CONFIG
    assert rename_runtime.main(["--config", str(config)]) == 0 and modules(config) == NEW


def test_the_path_follows_the_engines_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "oj"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert rename_runtime.config_path() == tmp_path / "oj/config.toml"  # none exists: the first candidate
    (tmp_path / "xdg/openjarvis").mkdir(parents=True)
    (tmp_path / "xdg/openjarvis/config.toml").write_text("")
    assert rename_runtime.config_path() == tmp_path / "xdg/openjarvis/config.toml"  # one that exists wins


def test_the_core_list_the_box_writes_is_already_plain():
    import engine_config

    assert all(rename_runtime._ENTRY.match(m) is None for m in tomllib.loads(f"m = {engine_config.PLUGIN_MODULES}")["m"])


def test_a_package_whose_checkout_has_no_plain_name_yet_keeps_its_old_entry(config, packages):
    shutil.rmtree(packages / "context" / "src" / "context")  # context's pull was skipped: only hai_context is there
    (packages / "hai-research" / "src" / "research").mkdir(parents=True)  # the old link name still counts
    (packages / "research" / "src" / "research").rmdir()
    lines = rename_runtime.run(config)
    assert modules(config) == ["senses.plugin", "hai_context.memory.plugin", "research.plugin", "background.plugin"]
    assert "hai_context" not in lines[0] and rename_runtime.pending(config) == []


def test_a_fresh_config_lists_an_old_named_addon_plugin_by_its_plain_name(packages, monkeypatch):
    import engine_config

    monkeypatch.setattr(engine_config, "_addon_engine", lambda: {"plugins": ["hai_research.plugin", "money.plugin"]})
    listed = tomllib.loads(f"m = {engine_config.plugin_modules()}")["m"]
    assert "research.plugin" in listed and "money.plugin" in listed and "hai_research.plugin" not in listed
    (packages / "research" / "src" / "research").rmdir()  # a checkout without the plain package keeps the old name
    assert "hai_research.plugin" in tomllib.loads(f"m = {engine_config.plugin_modules()}")["m"]


def test_the_card_names_the_claude_marketplace_only_while_hai_kit_is_registered(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "elsewhere"))  # install.sh unsets it; so does the card
    assert rename_runtime.marketplace_pending() == [], "no file, nothing to name"
    known = tmp_path / ".claude" / "plugins" / "known_marketplaces.json"
    known.parent.mkdir(parents=True)
    known.write_text('{"hai-kit": {"source": {"source": "directory", "path": "/x"}}}')
    (line,) = rename_runtime.marketplace_pending()
    assert "hai-kit" in line and "kit: dev, research, think, write" in line
    known.write_text('{"kit": {}}')
    assert rename_runtime.marketplace_pending() == []


#: A live engine config's `[memory]` table: the key is hand-set, with the comment above it, and another table holds one too.
MEMORY = """\
[memory]
enabled = true
# The composite backend context registers.
default_backend = "hai"
extract = false

[tools.storage]
default_backend = "hai"
"""


def backend(path: Path) -> str:
    return tomllib.loads(path.read_text())["memory"]["default_backend"]


def test_the_memory_backend_takes_its_plain_key_and_nothing_else_moves(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text(MEMORY)
    lines = rename_runtime.run(path)
    assert backend(path) == "composite" and len(lines) == 1
    assert path.read_text() == MEMORY.replace('default_backend = "hai"', 'default_backend = "composite"', 1)
    assert rename_runtime.run(path) == [] and rename_runtime.pending(path) == []


def test_a_box_already_on_the_plain_key_or_another_backend_is_untouched(tmp_path):
    for text in ('[memory]\ndefault_backend = "composite"\n', '[memory]\ndefault_backend = "sqlite"\n', '[memory]\nenabled = true\n'):
        path = tmp_path / "c.toml"
        path.write_text(text)
        assert rename_runtime.run(path) == [] and path.read_text() == text


def test_the_backend_waits_for_a_context_checkout_that_registers_the_plain_key(tmp_path, packages):
    (packages / "context/src/context/memory/composite.py").write_text('register_value("hai", build)\n')
    path = tmp_path / "c.toml"
    path.write_text(MEMORY)
    assert rename_runtime.run(path) == [] and rename_runtime.pending(path) == [] and backend(path) == "hai"


def test_the_card_names_the_backend_before_anything_is_written(tmp_path):
    path = tmp_path / "c.toml"
    path.write_text(MEMORY)
    card = rename_runtime.pending(path)
    assert len(card) == 1 and 'default_backend = "hai"' in card[0] and '"composite"' in card[0]
    assert path.read_text() == MEMORY


def profiles_home(tmp_path, monkeypatch, old=True, new=False):
    monkeypatch.setenv("HOME", str(tmp_path))
    profiles = tmp_path / ".omp" / "profiles"
    for name, make in (("hai", old), ("door", new)):
        if make:
            (profiles / name / "agent").mkdir(parents=True)
            (profiles / name / "agent" / "models.yml").write_text(f"# {name}\n")
    profiles.mkdir(parents=True, exist_ok=True)
    return profiles


def test_the_card_names_the_profile_folder_and_the_run_moves_it_leaving_a_relative_link(tmp_path, monkeypatch):
    profiles = profiles_home(tmp_path, monkeypatch)
    (line,) = rename_runtime.profile_pending()
    assert "~/.omp/profiles/hai" in line and "door" in line
    (done,) = rename_runtime.profile_run()
    assert done.startswith("moved")
    assert (profiles / "door" / "agent" / "models.yml").read_text() == "# hai\n"
    assert (profiles / "hai").is_symlink() and os.readlink(profiles / "hai") == "door"
    assert (profiles / "hai" / "agent" / "models.yml").read_text() == "# hai\n"


def test_a_second_run_changes_nothing_and_nothing_is_pending(tmp_path, monkeypatch):
    profiles = profiles_home(tmp_path, monkeypatch)
    rename_runtime.profile_run()
    assert rename_runtime.profile_run() == [] and rename_runtime.profile_pending() == []
    assert os.readlink(profiles / "hai") == "door" and not (profiles / "door" / "hai").exists()


def test_a_fresh_box_has_nothing_to_move(tmp_path, monkeypatch):
    profiles = profiles_home(tmp_path, monkeypatch, old=False)
    assert rename_runtime.profile_pending() == [] and rename_runtime.profile_run() == []
    assert sorted(p.name for p in profiles.iterdir()) == []


def test_two_real_folders_are_reported_and_left_untouched(tmp_path, monkeypatch):
    profiles = profiles_home(tmp_path, monkeypatch, new=True)
    (line,) = rename_runtime.profile_run()
    assert "both" in line and "needs a look" in line
    assert not (profiles / "hai").is_symlink() and (profiles / "hai" / "agent" / "models.yml").read_text() == "# hai\n"
    assert (profiles / "door" / "agent" / "models.yml").read_text() == "# door\n"
    assert rename_runtime.profile_pending() == []


def test_the_profile_dry_run_moves_nothing_and_main_takes_the_flag(tmp_path, monkeypatch, capsys):
    profiles = profiles_home(tmp_path, monkeypatch)
    assert rename_runtime.main(["--profiles", "--dry-run"]) == 0
    assert "would move" in capsys.readouterr().out and not (profiles / "door").exists()
    assert rename_runtime.main(["--profiles"]) == 0
    assert (profiles / "door").is_dir() and (profiles / "hai").is_symlink()


def test_the_card_names_the_old_kde_shortcut_files_only_while_they_are_there(tmp_path):
    apps = tmp_path / "applications"
    assert rename_runtime.toggle_pending(apps) == [], "no folder, nothing to name"
    apps.mkdir()
    (apps / "voice-toggle.desktop").write_text("[Desktop Entry]\n")  # the new name alone: a fresh box
    assert rename_runtime.toggle_pending(apps) == []
    (apps / "hai-voice-toggle.desktop").write_text("[Desktop Entry]\n")
    (line,) = rename_runtime.toggle_pending(apps)
    assert "hai-voice-toggle.desktop" in line and "hai-window-toggle.desktop" not in line and "same keys" in line
    (apps / "hai-voice-toggle.desktop").unlink()
    assert rename_runtime.toggle_pending(apps) == []


def containers_home(tmp_path, monkeypatch, searxng=False, ntfy=False, stamp=False, docker=True):
    """A home with the files a box that ran each container's step holds, and a docker program or not."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(rename_runtime.shutil, "which", lambda name: "/usr/bin/docker" if docker else None)
    config = tmp_path / ".config" / "hai"
    config.mkdir(parents=True)
    for held, trace in ((searxng, "searxng/env"), (ntfy, "ntfy/owner.env"), (stamp, "containers-renamed")):
        if held:
            (config / trace).parent.mkdir(exist_ok=True)
            (config / trace).write_text("x\n")
    return config


def test_the_card_names_each_container_a_box_could_still_hold_under_its_old_name(tmp_path, monkeypatch):
    containers_home(tmp_path, monkeypatch, searxng=True, ntfy=True)
    (line,) = rename_runtime.containers_pending()
    assert "hai-searxng takes the name searxng" in line and "hai-ntfy takes the name ntfy" in line
    assert "removed only after the new one answers" in line


def test_a_box_with_only_one_of_them_names_only_that_one(tmp_path, monkeypatch):
    containers_home(tmp_path, monkeypatch, searxng=True)
    (line,) = rename_runtime.containers_pending()
    assert "hai-searxng" in line and "ntfy" not in line


def test_the_card_goes_quiet_once_install_wrote_its_stamp_and_on_a_box_that_never_ran_them(tmp_path, monkeypatch):
    containers_home(tmp_path, monkeypatch, searxng=True, ntfy=True, stamp=True)
    assert rename_runtime.containers_pending() == []
    containers_home(tmp_path / "fresh", monkeypatch)
    assert rename_runtime.containers_pending() == []


def test_a_box_without_docker_has_nothing_to_rename(tmp_path, monkeypatch):
    containers_home(tmp_path, monkeypatch, searxng=True, docker=False)
    assert rename_runtime.containers_pending() == []


# -- the cockpit's tmux server (F5) -------------------------------------------------------------------------------


@pytest.fixture
def terminals(tmp_path):
    """A repos root whose surface reads the new socket, its record of open tabs, and a private tmux socket folder,
    short enough for a unix socket path. Every tmux call goes there, never to this box's `hai` server."""
    root = tmp_path / "repos"
    (root / "surface/src/surface/terminals").mkdir(parents=True)
    (root / "surface/src/surface/terminals/tmux.py").write_text('OLD_SOCKETS = {"cockpit": "hai"}\n')
    tmp = Path(tempfile.mkdtemp(prefix="rr-", dir="/tmp"))
    env = {**os.environ, "TMUX_TMPDIR": str(tmp)}
    calls: list[list[str]] = []

    def run(argv, **kwargs):
        calls.append(argv)
        if argv[0] == "tmux":
            return subprocess.run(argv, env=env, **kwargs)
        assert argv[:2] == ["systemctl", "--user"], argv
        return subprocess.CompletedProcess(argv, 0 if argv[2] != "is-active" or argv[-1] == "pronis-surface.service" else 3)

    state = root / ".hai-shared/terminals"
    state.mkdir(parents=True)
    records = state / f"sessions-{rename_runtime.re.sub(r'[^A-Za-z0-9._-]', '_', socket.gethostname()) or 'host'}.json"
    clock = types.SimpleNamespace(now=0.0, sleeps=[])

    def sleep(seconds):
        clock.sleeps.append(seconds)
        clock.now += seconds

    held: list[list[str]] = []  # what `cut_off` answers, one list per call; idle once they run out
    notes: list[str] = []

    def switch(**kwargs):
        return rename_runtime.terminals_run(
            root, tmp / f"tmux-{os.getuid()}", run=run, note=notes.append, clock=lambda: clock.now, sleep=sleep,
            cut_off=lambda: held.pop(0) if held else [], **kwargs)

    yield types.SimpleNamespace(root=root, dir=tmp / f"tmux-{os.getuid()}", env=env, run=run, calls=calls,
                                records=records, state=state, switch=switch, held=held, notes=notes, clock=clock)
    subprocess.run(["tmux", "-L", "hai", "kill-server"], env=env, capture_output=True)
    shutil.rmtree(tmp, ignore_errors=True)


def _old_server(t, *names: str) -> None:
    for name in names:
        subprocess.run(["tmux", "-L", "hai", "-f", "/dev/null", "new-session", "-d", "-s", name, "sleep 600"],
                       env=t.env, check=True, timeout=5)


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
def test_the_switch_saves_the_tabs_then_ends_the_old_server_with_the_surface_stopped(terminals):
    t = terminals
    _old_server(t, "hai-claude-1", "hai-install-1")
    tabs = {"hai-claude-1": {"key": "claude", "cwd": "/tmp", "session_id": "abc"},
            "hai-install-2": {"key": "install", "cwd": "/tmp"}}
    t.records.write_text(json.dumps(tabs))
    assert rename_runtime.terminals_pending(t.root, t.dir)
    assert t.switch(dry_run=True)[0].startswith("would")
    assert t.calls == [] and (t.dir / "hai").exists(), "a dry run asks nothing and ends nothing"

    lines = t.switch()
    assert "ended the tmux server hai after saving its 2 terminals" in lines[0], lines
    saved = json.loads((t.state / f"{t.records.stem}.before-cockpit.json").read_text())
    assert saved == {"live": ["hai-claude-1", "hai-install-1"], "records": tabs}
    # Setup's own tab is never restored: it would run setup a second time.
    assert json.loads(t.records.read_text()) == {"hai-claude-1": tabs["hai-claude-1"]}
    assert not (t.dir / "hai").exists() and not rename_runtime.terminals_pending(t.root, t.dir)
    steps = [c[2] if c[0] == "systemctl" else c[3] for c in t.calls if c[-1] != "hai-surface.service"]
    assert steps == ["is-active", "stop", "list-sessions", "kill-server", "start"], t.calls
    assert ["systemctl", "--user", "stop", "hai-surface.service"] not in t.calls, "only the active unit is stopped"

    assert t.switch() == [], "a second run changes nothing"


def test_a_socket_file_with_no_server_is_removed_and_nothing_stopped(terminals):
    t = terminals
    t.dir.mkdir(mode=0o700)
    with socket.socket(socket.AF_UNIX) as left:
        left.bind(str(t.dir / "hai"))  # bound, never listening: what tmux leaves when it exits
    assert t.switch() == [f"removed {t.dir / 'hai'}, left by a tmux server that has ended"]
    assert not (t.dir / "hai").exists() and t.calls == []


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
def test_nothing_ends_while_the_surface_checkout_cannot_list_the_new_names(terminals):
    t = terminals
    _old_server(t, "hai-claude-1")
    (t.root / "surface/src/surface/terminals/tmux.py").write_text('TMUX_SOCKET = "hai"\n')
    assert not rename_runtime.terminals_pending(t.root, t.dir)
    assert "stays on socket hai" in t.switch()[0]
    assert t.calls == [] and (t.dir / "hai").exists()


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
def test_an_unreadable_record_ends_nothing(terminals):
    t = terminals
    _old_server(t, "hai-claude-1")
    t.records.write_text("[1, 2]")
    with pytest.raises(ValueError, match="not a JSON object"):
        t.switch()
    assert not any(c[0] == "systemctl" or "kill-server" in c for c in t.calls)


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
def test_a_busy_terminal_stops_nothing_and_the_switch_waits_for_the_first_idle_moment(terminals):
    """The owner's rule: the switch happens only while nothing would be cut off (a turn, a lane run, Talk)."""
    t = terminals
    _old_server(t, "hai-claude-1")
    t.held += [["1 terminal at work"], ["a Talk turn is running"]]
    lines = t.switch()
    assert "ended the tmux server hai" in lines[0], lines
    assert t.clock.sleeps == [rename_runtime.IDLE_POLL_S] * 2
    stops = [i for i, c in enumerate(t.calls) if c[:3] == ["systemctl", "--user", "stop"]]
    assert len(stops) == 1 and not (t.dir / "hai").exists()


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
def test_work_that_starts_while_the_surface_stops_starts_it_again_and_waits(terminals):
    t = terminals
    _old_server(t, "hai-claude-1")
    t.held += [[], ["1 terminal at work"]]  # idle, then busy on the look after the stop
    t.switch()
    steps = [c[2] for c in t.calls if c[0] == "systemctl" and c[-1] == "pronis-surface.service"]
    assert steps == ["is-active", "stop", "start", "is-active", "stop", "start"], t.calls
    assert t.clock.sleeps == [rename_runtime.IDLE_POLL_S] and not (t.dir / "hai").exists()


@pytest.mark.skipif(shutil.which("tmux") is None, reason="tmux is not installed")
def test_past_the_deadline_it_gives_up_with_a_note_and_ends_nothing(terminals):
    t = terminals
    _old_server(t, "hai-claude-1")
    t.held += [["1 terminal at work"]] * 1000
    lines = t.switch(deadline_s=3 * rename_runtime.IDLE_POLL_S)
    assert lines == t.notes and "not idle for" in lines[0] and "1 terminal at work" in lines[0], lines
    assert "the next setup run tries again" in lines[0]
    assert len(t.clock.sleeps) == 3 and (t.dir / "hai").exists()
    assert not any(c[0] == "systemctl" or "kill-server" in c for c in t.calls)
    assert rename_runtime.terminals_pending(t.root, t.dir), "the card still names it, for the next setup run"


def test_a_tab_state_tmux_cannot_read_counts_as_at_work(monkeypatch):
    """`_cut_off` with every other holder free: a tmux that times out is not idle."""
    code = Path(rename_runtime.__file__).resolve().parents[2]
    for path in (code, code / "machine" / "sync"):
        sys.path.insert(0, str(path))
    import git_sync
    from machine.policy import tabs_at_work
    real_holders = git_sync.holders
    monkeypatch.setattr(git_sync, "holders", lambda unit: [])
    monkeypatch.setattr(git_sync, "setup_running", lambda: False)
    monkeypatch.setattr(tabs_at_work, "at_work", lambda **kw: None)
    assert rename_runtime._cut_off() == ["tmux did not say which terminals are at work"]
    monkeypatch.setattr(tabs_at_work, "at_work", lambda **kw: ["%1", "%4"])
    assert rename_runtime._cut_off() == ["2 terminals at work"]
    monkeypatch.setattr(tabs_at_work, "at_work", lambda **kw: [])
    assert rename_runtime._cut_off() == []
    # The real `holders`, so the unit name `_cut_off` asks about must be one it knows.
    monkeypatch.setattr(git_sync, "holders", real_holders)
    for probe in ("unit_busy", "unit_sounding", "ledger_running", "jarvis_turn_running",
                  "brief_writing"):
        monkeypatch.setattr(git_sync, probe, lambda *a: False)
    monkeypatch.setattr(git_sync, "talk_turn_running", lambda: True)
    monkeypatch.setattr(git_sync, "setup_running", lambda: True)
    assert rename_runtime._cut_off() == ["a Talk turn is running", "setup is still running"]
