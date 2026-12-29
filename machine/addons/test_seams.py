"""The core seams read `addons.current()`: zero addons leaves every core artifact as it was (guard 3),
and an enabled addon reaches jobs, engine lists, gateway PYTHONPATH, pronis.target and install.sh."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import addons

ROOT = Path(addons.__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "background"), str(ROOT / "machine/install")]
import engine_config  # noqa: E402
import trust  # noqa: E402

# Copied from HEAD before the seams existed, never recomputed; chunk 5 then took the
# research entries out of core, so these are HEAD minus what the research addon brings.
HEAD_PLUGIN_MODULES = '["senses.plugin", "context.memory.plugin", "background.plugin"]'
HEAD_ENABLED_TOOLS = (
    '["think", "calculator", "web_search", "notify", "code", "learn", "remember",'
    ' "knowledge_search", "docs", "system_status", "recent_commits", "git_sync",'
    ' "tab_messages", "past_talks", "chat_messages", "today", "mail", "imap_draft", "document_write", "image_generate", "video_generate", "bluetooth", "myst_status", "myst_restart", "setup_log", "panel_new",'
    ' "browser_navigate", "browser_extract", "browser_axtree", "browser_screenshot", "browser_click",'
    ' "browser_type",'
    # D.153 then added the Google tools to core.
    ' "gmail_search_emails", "gmail_get_thread", "gmail_list_unread", "gmail_draft", "gmail_move",'
    ' "calendar_get_events_today", "calendar_search_events", "calendar_next_meeting", "calendar_add_event",'
    ' "gdrive_search_files", "gdrive_get_document", "gdrive_list_recent", "gdrive_save", "gdrive_bin",'
    ' "gdocs_append", "gdocs_replace", "contacts_find", "contacts_get_info"]')
HEAD_GATEWAY_PYTHONPATH = ("%h/.local/share/pronis/root/senses/src:%h/.local/share/pronis/root/context/src:"
                           "%h/.local/share/pronis/root")
HEAD_TARGET_WANTS = (
    "Wants=pronis-llama-proxy.socket pronis-llama-embed-proxy.socket pronis-context.service pronis-gateway.service"
    " pronis-surface.service pronis-cockpit.service pronis-window.service pronis-senses.service"
    " pronis-senses-machine.service pronis-aw-sync.service pronis-scheduler.timer pronis-tiiny-login.timer"
    " pronis-night-light.service")
HEAD_REPO_LIST = ("EvolveJarvis:evolve context:main surface:main senses:main\n"
                  "voice:main texting:main")
HEAD_JOBS = {"a": {"repo": "pronis", "entrypoint": "x.py", "trigger": "idle", "gates": ["g"]},
             "b": {"repo": "pronis", "entrypoint": "y.py", "trigger": "event", "enabled": False}}


@pytest.fixture(autouse=True)
def box(tmp_path, monkeypatch):
    """Every path the seams touch lives under HOME or the two env overrides."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("PRONIS_ADDONS_CATALOGUE", str(tmp_path / "catalogue.toml"))
    monkeypatch.setenv("PRONIS_REPOS", str(tmp_path / "repos"))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    (tmp_path / "repos").mkdir()
    (tmp_path / "catalogue.toml").write_text("[addons]\n")
    return tmp_path


def add_addon(box, aid="demo", *, jobs=None, override_job=None, plugins=(), tools=(), unit=True):
    d = box / "repos" / aid
    (d / "src").mkdir(parents=True)
    m = f'id = "{aid}"\ncore_api = 1\nname = "{aid}"\nslots = ["background"]\ntier = "supported"\n'
    m += f"[engine]\nplugins = {list(plugins)!r}\ntools = {list(tools)!r}\npythonpath = [\"src\"]\n".replace("'", '"')
    if jobs is not None:
        (d / "jobs.toml").write_text(jobs)
        m += '[jobs]\nfile = "jobs.toml"\n'
    if unit:
        (d / "units").mkdir()
        (d / "units" / f"pronis-{aid}.service").write_text("[Service]\nExecStart=/bin/true\n")
        m += f'[units]\nfiles = ["units/pronis-{aid}.service"]\n'
    if override_job:
        m += f'[[overrides]]\nkind = "job"\nid = "{override_job}"\n'
    (d / "addon.toml").write_text(m)
    with open(box / "catalogue.toml", "a") as f:
        f.write(f'[addons.{aid}]\nrepo = "https://x/{aid}.git"\ncommit = "abc123"\ndir = "{aid}"\ndefault = false\n')
    return d


def enable(box, *ids):
    (box / "home/.config/pronis").mkdir(parents=True, exist_ok=True)
    (box / "home/.config/pronis/addons").write_text(" ".join(ids))


def jobs_toml(box):
    p = box / "jobs.toml"
    p.write_text("".join(f'[jobs.{k}]\n' + "".join(f"{a} = {v!r}\n".replace("'", '"').replace("True", "true").replace("False", "false")
                                                  for a, v in spec.items()) for k, spec in HEAD_JOBS.items()))
    return p


# --- guard 3: zero addons, every artifact as at HEAD ------------------------------------------

def test_zero_addons_engine_lists_are_the_head_strings():
    assert engine_config.plugin_modules() == HEAD_PLUGIN_MODULES
    assert engine_config.enabled_tools() == HEAD_ENABLED_TOOLS
    assert engine_config.PLUGIN_MODULES == HEAD_PLUGIN_MODULES and engine_config.ENABLED_TOOLS == HEAD_ENABLED_TOOLS


def test_zero_addons_write_no_generated_file(box):
    addons.sync_files(addons.current())
    assert not (box / "home/.config/pronis/addons.env").exists()
    assert not (box / "home/.config/pronis/senses-addons.env").exists()
    assert not (box / "home/.config/systemd/user/pronis.target.d").exists()


def test_zero_addons_gateway_path_and_target_are_head(box):
    unit = (ROOT / "machine/boot/units/pronis-gateway.service").read_text()
    assert f"Environment=PYTHONPATH={HEAD_GATEWAY_PYTHONPATH}\n" in unit
    assert "EnvironmentFile=-%h/.config/pronis/addons.env\n" in unit
    assert HEAD_TARGET_WANTS in (ROOT / "machine/boot/units/pronis.target").read_text()


def test_zero_addons_jobs_table_is_the_tracked_file(box):
    assert trust.load_jobs_table(jobs_toml(box)) == HEAD_JOBS


def test_zero_addons_clone_is_empty_and_repo_list_is_head(capsys):
    assert addons.main(["clone"]) == 0
    assert capsys.readouterr().out == '{"cloned": []}\n'
    text = (ROOT / "machine/install/install.sh").read_text()
    assert f'REPO_LIST="{HEAD_REPO_LIST}"' in text


def test_install_sh_has_no_second_copy_of_the_engine_lists():
    text = (ROOT / "machine/install/install.sh").read_text()
    assert "engine_config.py\" plugins" in text and "engine_config.py\" tools" in text
    assert "senses.plugin" not in text and '"browser_type"' not in text


# --- jobs ----------------------------------------------------------------------------------

def test_addon_jobs_sit_between_tracked_and_local(box):
    add_addon(box, jobs='[jobs.c]\nrepo = "demo"\nentrypoint = "z.py"\ntrigger = "idle"\n')
    enable(box, "demo")
    base = jobs_toml(box)
    base.with_name("jobs.local.toml").write_text("[jobs.c]\nenabled = false\n")
    table = trust.load_jobs_table(base)
    assert list(table) == ["a", "b", "c"]
    assert table["c"] == {"repo": "demo", "entrypoint": "z.py", "trigger": "idle", "enabled": False}


def test_addon_job_id_collision_is_an_error_without_override(box):
    add_addon(box, jobs='[jobs.a]\nrepo = "demo"\nentrypoint = "z.py"\ntrigger = "idle"\n')
    enable(box, "demo")
    with pytest.raises(trust.JobManifestError, match="job 'a' is already defined"):
        trust.load_jobs_table(jobs_toml(box))


def test_override_replaces_the_core_job_and_disable_restores_it(box):
    add_addon(box, jobs='[jobs.a]\nrepo = "demo"\nentrypoint = "z.py"\ntrigger = "idle"\n', override_job="a")
    enable(box, "demo")
    base = jobs_toml(box)
    assert trust.load_jobs_table(base)["a"]["entrypoint"] == "z.py"
    enable(box)
    assert trust.load_jobs_table(base) == HEAD_JOBS


# --- engine lists, PYTHONPATH, drop-in, apply --------------------------------------------------

def test_engine_lists_are_core_first_then_addons_without_duplicates(box):
    add_addon(box, plugins=["demo.plugin", "senses.plugin"], tools=["demo_tool", "think"])
    enable(box, "demo")
    assert engine_config.plugin_modules() == HEAD_PLUGIN_MODULES[:-1] + ', "demo.plugin"]'
    assert engine_config.enabled_tools() == HEAD_ENABLED_TOOLS[:-1] + ', "demo_tool"]'


def test_env_file_is_core_then_addon_path_and_removed_with_the_addon(box):
    d = add_addon(box)
    enable(box, "demo")
    addons.sync_files(addons.current())
    core = HEAD_GATEWAY_PYTHONPATH.replace("%h", str(box / "home"))
    assert (box / "home/.config/pronis/addons.env").read_text() == f'PYTHONPATH="{core}:{d.resolve() / "src"}"\n'
    enable(box)
    addons.sync_files(addons.current())
    assert not (box / "home/.config/pronis/addons.env").exists()


def test_the_checks_env_file_names_modules_and_paths_and_goes_with_the_addon(box):
    """The unit reads it from this path, and the runner reads these two names."""
    d = add_addon(box)
    with open(d / "addon.toml", "a") as f:
        f.write('[senses]\nchecks = ["demo.checks", "demo.more"]\npythonpath = ["src", "."]\n')
    enable(box, "demo")
    addons.sync_files(addons.current())
    written = box / "home/.config/pronis/senses-addons.env"
    top = d.resolve()
    assert written.read_text() == f'PYTHONPATH="{top / "src"}:{top}"\nPRONIS_SENSES_CHECKS="demo.checks demo.more"\n'
    unit = (ROOT / "machine/boot/units/pronis-senses-machine.service").read_text()
    assert "EnvironmentFile=-%h/.config/pronis/senses-addons.env\n" in unit
    enable(box)
    assert addons.sync_files(addons.current()) is True
    assert not written.exists()


def test_the_running_checks_take_up_an_addon_the_moment_it_is_switched(box):
    """Every route to a switch: the panel's and `pronis addons`' enable and disable, and the sync's apply."""
    d = add_addon(box)
    with open(d / "addon.toml", "a") as f:
        f.write('[senses]\nchecks = ["demo.checks"]\npythonpath = ["src"]\n')
    fake = box / "bin"
    fake.mkdir()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n')
    (fake / "systemctl").chmod(0o755)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}

    def restarts(*argv):
        (box / "calls").write_text("")
        done = subprocess.run([sys.executable, addons.__file__, *argv], env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        return (box / "calls").read_text().splitlines().count("--user try-restart pronis-senses-machine.service")

    enable(box)
    assert [restarts("enable", "demo"), restarts("apply"), restarts("disable", "demo"), restarts("apply")] == [1, 0, 1, 0]
    enable(box, "demo")  # a hand edit, taken up by the next apply
    assert [restarts("apply"), restarts("apply")] == [1, 0]


def test_a_slow_restart_of_the_checks_does_not_undo_the_switch(box, monkeypatch, capsys):
    d = add_addon(box)
    with open(d / "addon.toml", "a") as f:
        f.write('[senses]\nchecks = ["demo.checks"]\npythonpath = ["src"]\n')
    enable(box, "demo")

    def slow(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs["timeout"])

    monkeypatch.setattr(addons.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(addons.subprocess, "run", slow)
    assert addons.take_up(addons.current()) is True
    assert "slow to restart" in capsys.readouterr().err


def test_sync_files_reports_a_change_only_once(box):
    """git_sync runs `addons.py sync` every pass; it applies only when a file actually changed."""
    add_addon(box)
    enable(box, "demo")
    assert addons.sync_files(addons.current()) is True
    assert addons.sync_files(addons.current()) is False
    enable(box)
    assert addons.sync_files(addons.current()) is True


def test_dropin_wants_the_addon_units_and_goes_with_them(box):
    add_addon(box)
    enable(box, "demo")
    addons.sync_files(addons.current())
    assert (box / "home/.config/systemd/user/pronis.target.d/addons.conf").read_text() == "[Unit]\nWants=pronis-demo.service\n"
    assert addons.main(["disable", "demo"]) == 0
    assert not (box / "home/.config/systemd/user/pronis.target.d/addons.conf").exists()


def test_apply_links_units_and_unlinks_the_disabled_ones(box):
    d = add_addon(box)
    fake = box / "bin"
    fake.mkdir()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n')
    (fake / "systemctl").chmod(0o755)
    units = box / "home/.config/systemd/user"
    units.mkdir(parents=True)
    (units / "pronis-demo.service").symlink_to(d / "units/pronis-demo.service")  # what `link` leaves
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    run = lambda: subprocess.run([sys.executable, addons.__file__, "apply"], env=env, capture_output=True, text=True)
    enable(box)  # demo off: its link is stale
    assert run().returncode == 0
    assert (box / "calls").read_text().splitlines() == ["--user disable --now pronis-demo.service", "--user daemon-reload"]
    (box / "calls").unlink()
    enable(box, "demo")
    assert run().returncode == 0
    assert (box / "calls").read_text().splitlines() == [
        "--user list-units --plain --no-legend --state=active,activating hai-*",  # nothing runs under an old name
        f"--user link {d.resolve() / 'units/pronis-demo.service'}", "--user daemon-reload",
        "--user is-active --quiet pronis.target", "--user start --no-block pronis-demo.service"]
    (box / "calls").unlink()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n[ "$2" != is-active ]\n')  # target down
    assert run().returncode == 0
    assert (box / "calls").read_text().splitlines()[-1:] == ["--user is-active --quiet pronis.target"]


def test_apply_never_unlinks_a_core_unit_of_a_repo_that_hosts_a_subfolder_addon(box):
    """morning and senses-sources live in a folder of a core repo: only that folder is the addon's."""
    core = box / "repos" / "core"
    (core / "units").mkdir(parents=True)
    (core / "units" / "pronis-core.service").write_text("[Service]\nExecStart=/bin/true\n")
    sub = core / "addons" / "part"
    sub.mkdir(parents=True)
    (sub / "addon.toml").write_text('id = "part"\ncore_api = 1\nname = "part"\nslots = ["background"]\n'
                                        'tier = "supported"\n')
    with open(box / "catalogue.toml", "a") as f:
        f.write('[addons.part]\nrepo = "core"\ncommit = ""\ndir = "core"\npath = "addons/part"\n'
                'default = false\n')
    fake = box / "bin"
    fake.mkdir()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n')
    (fake / "systemctl").chmod(0o755)
    units = box / "home/.config/systemd/user"
    units.mkdir(parents=True)
    (units / "pronis-core.service").symlink_to(core / "units/pronis-core.service")
    enable(box)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    assert subprocess.run([sys.executable, addons.__file__, "apply"], env=env).returncode == 0
    assert (box / "calls").read_text().splitlines() == ["--user daemon-reload"]


@pytest.mark.parametrize("on", [True, False])
def test_apply_keeps_the_instances_of_an_enabled_addons_template_unit(box, on):
    """messages ships pronis-bridge@.service; `enable pronis-bridge@whatsapp` links the instance name to the
    template, and an apply took that link for a stale unit and stopped the bridges (2026-11-24 10:16)."""
    d = add_addon(box)
    (d / "units" / "pronis-demo@.service").write_text("[Service]\nExecStart=/bin/true\n")
    m = d / "addon.toml"
    m.write_text(m.read_text().replace('files = ["units/pronis-demo.service"]',
                                       'files = ["units/pronis-demo.service", "units/pronis-demo@.service"]'))
    fake = box / "bin"
    fake.mkdir()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n')
    (fake / "systemctl").chmod(0o755)
    units = box / "home/.config/systemd/user"
    units.mkdir(parents=True)
    for name in ("pronis-demo@.service", "pronis-demo@one.service", "pronis-demo@two.service"):
        (units / name).symlink_to(d / "units/pronis-demo@.service")
    enable(box, *(["demo"] if on else []))
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    out = subprocess.run([sys.executable, addons.__file__, "apply"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    disabled = [c for c in (box / "calls").read_text().splitlines() if c.startswith("--user disable")]
    if on:
        assert disabled == []
    else:  # an addon switched off still takes its instances down with it
        assert disabled == [f"--user disable --now {n}"
                            for n in ("pronis-demo@.service", "pronis-demo@one.service", "pronis-demo@two.service")]


def test_apply_never_stops_a_unit_of_an_addon_that_is_still_on(box):
    """Any link into an enabled addon's folder is that addon's, even one its manifest never names
    (a unit its own sync enables, a link its owner made): only switching the addon off sweeps it."""
    d = add_addon(box)
    (d / "units" / "pronis-demo-extra.service").write_text("[Service]\nExecStart=/bin/true\n")
    fake = box / "bin"
    fake.mkdir()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n')
    (fake / "systemctl").chmod(0o755)
    units = box / "home/.config/systemd/user"
    units.mkdir(parents=True)
    (units / "pronis-demo-extra.service").symlink_to(d / "units/pronis-demo-extra.service")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    disabled = lambda: [c for c in (box / "calls").read_text().splitlines() if c.startswith("--user disable")]
    enable(box, "demo")
    assert subprocess.run([sys.executable, addons.__file__, "apply"], env=env).returncode == 0
    assert disabled() == []
    enable(box)
    assert subprocess.run([sys.executable, addons.__file__, "apply"], env=env).returncode == 0
    assert disabled() == ["--user disable --now pronis-demo-extra.service"]


def test_apply_replaces_the_dangling_link_of_a_unit_that_left_core(box):
    """pronis-wake was linked to machine/boot/units/, which the pull that made it an addon deleted."""
    d = add_addon(box)
    fake = box / "bin"
    fake.mkdir()
    # Like the real one: `link` refuses a name that already exists, even a dangling link.
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n'
                                    f'[ "$2" != link ] || [ ! -L {box}/home/.config/systemd/user/pronis-demo.service ]\n')
    (fake / "systemctl").chmod(0o755)
    units = box / "home/.config/systemd/user"
    units.mkdir(parents=True)
    (units / "pronis-demo.service").symlink_to(box / "core/machine/boot/units/pronis-demo.service")  # gone
    live = units / "pronis-other.service"
    live.symlink_to(d / "units/pronis-demo.service")
    enable(box, "demo")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    out = subprocess.run([sys.executable, addons.__file__, "apply"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert f"--user link {d.resolve() / 'units/pronis-demo.service'}" in (box / "calls").read_text().splitlines()
    assert live.is_symlink()  # a live link of another name is never touched


def test_apply_moves_a_live_link_from_an_older_copy_of_the_unit_in_the_root(box):
    """Desktop senses' units moved from senses/addons/sources to senses-sources: a box with the addon on
    is linked to the old file, which exists until senses pulls the removal, and `link` refuses the name."""
    d = add_addon(box)
    old = box / "repos/core/addons/sources/units"
    old.mkdir(parents=True)
    (old / "pronis-demo.service").write_text("[Service]\nExecStart=/bin/true\n")
    fake = box / "bin"
    fake.mkdir()
    units = box / "home/.config/systemd/user"
    units.mkdir(parents=True)
    # Like the real one: `link` refuses a name that already exists, then makes the link.
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n'
                                    f'[ "$2" != link ] || {{ [ ! -L {units}/pronis-demo.service ] && ln -s "$3" {units}/; }}\n')
    (fake / "systemctl").chmod(0o755)
    (units / "pronis-demo.service").symlink_to(old / "pronis-demo.service")
    enable(box, "demo")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    out = subprocess.run([sys.executable, addons.__file__, "apply"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert (units / "pronis-demo.service").resolve() == (d / "units/pronis-demo.service").resolve()


def test_apply_never_clears_a_live_link_to_a_file_outside_the_root(box):
    d = add_addon(box)
    outside = box / "elsewhere/pronis-demo.service"
    outside.parent.mkdir()
    outside.write_text("[Service]\nExecStart=/bin/true\n")
    fake = box / "bin"
    fake.mkdir()
    units = box / "home/.config/systemd/user"
    units.mkdir(parents=True)
    (fake / "systemctl").write_text('#!/bin/sh\n')
    (fake / "systemctl").chmod(0o755)
    (units / "pronis-demo.service").symlink_to(outside)
    enable(box, "demo")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    assert subprocess.run([sys.executable, addons.__file__, "apply"], env=env).returncode == 0
    assert (units / "pronis-demo.service").resolve() == outside.resolve() and d.is_dir()


def test_apply_repoints_the_instance_and_wants_links_of_a_template_that_left_core(box):
    """the four bridge instances (signal, slack, telegram, whatsapp) were enabled against the core template; the pull deleted the template, so the
    instance and its pronis.target.wants entry dangle, and `systemctl link` only recreates the template."""
    d = add_addon(box, unit=False)
    (d / "units").mkdir()
    (d / "units/pronis-bridge@.service").write_text("[Service]\nExecStart=/bin/true\n")
    (d / "addon.toml").write_text((d / "addon.toml").read_text() + '[units]\nfiles = ["units/pronis-bridge@.service"]\n')
    fake = box / "bin"
    fake.mkdir()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n')
    (fake / "systemctl").chmod(0o755)
    units = box / "home/.config/systemd/user"
    (units / "pronis.target.wants").mkdir(parents=True)
    gone = box / "core/machine/boot/units/pronis-bridge@.service"  # deleted by the pull
    links = [units / d_ / f"pronis-bridge@{net}.service" for net in ("signal", "slack", "telegram", "whatsapp")
             for d_ in (".", "pronis.target.wants")]
    for link in links:
        link.symlink_to(gone)
    unrelated = units / "pronis.target.wants/pronis-other.service"
    unrelated.symlink_to(box / "core/machine/boot/units/pronis-other.service")  # dangling, not the addon's
    enable(box, "demo")
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}"}
    out = subprocess.run([sys.executable, addons.__file__, "apply"], env=env, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    want = d.resolve() / "units/pronis-bridge@.service"
    assert len(links) == 8
    for link in links:
        assert link.exists() and link.resolve() == want, link
    assert os.readlink(unrelated) == str(box / "core/machine/boot/units/pronis-other.service")
    # The bare template is linked and nothing else: `start` and the target's Wants= cannot name it.
    calls = (box / "calls").read_text().splitlines()
    assert not any(c.startswith("--user start") for c in calls), calls
    assert addons.startable({"units": [str(want)]}) == []


def test_install_sh_runs_addons_clone_before_apply(box):
    add_addon(box)
    enable(box, "demo")
    cargo = box / "bin/cargo"
    cargo.parent.mkdir()
    cargo.write_text("#!/bin/sh\necho cargo 1.94.1\n")
    cargo.chmod(0o755)
    env = {**os.environ, "PATH": f"{cargo.parent}:{os.environ['PATH']}"}
    for k in ("XDG_DATA_HOME", "OPENJARVIS_HOME", "XDG_CONFIG_HOME"):
        env.pop(k, None)
    out = subprocess.run(["sh", str(ROOT / "machine/install/install.sh"), "--dry-run"], env=env,
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert f"would: python3 {ROOT}/machine/addons/addons.py clone" in out.stdout
    assert "would: python3" in out.stdout and "addons.py apply" in out.stdout


@pytest.mark.parametrize("answer, restarted", [("y\n", True), ("\n", False), ("", False)])
def test_apply_sh_restarts_the_gateway_only_on_y(box, answer, restarted):
    add_addon(box, unit=False)
    enable(box, "demo")
    fake = box / "bin"
    fake.mkdir()
    (fake / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {box}/calls\n')
    (fake / "systemctl").chmod(0o755)
    env = {**os.environ, "PATH": f"{fake}:{os.environ['PATH']}", "PRONIS_ADDONS_CATALOGUE": str(box / "catalogue.toml")}
    out = subprocess.run(["sh", str(ROOT / "machine/addons/apply.sh")], input=answer, env=env,
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert '"cloned": []' in out.stdout and '"applied": true' in out.stdout
    assert "Restart pronis-gateway now so the engine loads the change? [y/N]" in out.stdout
    calls = (box / "calls").read_text().splitlines()
    assert ("--user restart pronis-gateway.service" in calls) is restarted


def test_the_drop_in_goes_to_the_targets_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(addons.Path, "home", lambda: tmp_path)
    user = tmp_path / ".config/systemd/user"
    assert addons.dropin_path() == user / "pronis.target.d/addons.conf"
