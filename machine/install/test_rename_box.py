"""rename_box: the box's own files take the pronis names; every other byte, mode and value stays, and nothing is printed."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rename_box
import rename_runtime

SECRET = "sk-not-a-real-secret-value"
ENV = f"""\
# my box
HAI_LLAMA_KEY={SECRET}
export HAI_RPC_PORT=9000   # keep this
OTHER=1
HAI_ONLY_OLD=a
PRONIS_ONLY_OLD=b
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".config" / "pronis").mkdir(parents=True)
    (tmp_path / ".config" / "systemd" / "user").mkdir(parents=True)
    return tmp_path


def _units(home: Path) -> Path:
    return home / ".config" / "systemd" / "user"


def test_env_keys_are_renamed_and_the_rest_kept(home, capsys):
    f = home / ".config/pronis/surface.env"
    f.write_text(ENV)
    f.chmod(0o600)
    lines = rename_box.run(home, reload=lambda: None)
    text = f.read_text()
    assert "PRONIS_LLAMA_KEY=" + SECRET in text and "HAI_" not in text.replace("PRONIS_", "")
    assert "# my box" in text and "OTHER=1" in text and "# keep this" in text
    assert text.count("PRONIS_ONLY_OLD") == 1 and "=a" not in text  # the new name's value wins
    assert f.stat().st_mode & 0o777 == 0o600
    assert SECRET not in "\n".join(lines) + capsys.readouterr().out
    assert any("surface.env" in l for l in lines)


def test_a_second_run_changes_nothing(home):
    f = home / ".config/pronis/wake.env"
    f.write_text(ENV)
    rename_box.run(home, reload=lambda: None)
    before = f.read_bytes()
    assert rename_box.pending(home) == []
    assert rename_box.run(home, reload=lambda: None) == []
    assert f.read_bytes() == before


def test_the_composition_root_s_local_env_is_renamed_too(home):
    """`local.env` beside the code (surface's shutdown minutes) is a box file too: F7b reads only
    `PRONIS_SHUTDOWN_IDLE_MINUTES` there."""
    root = home / "checkout"
    root.mkdir()
    (home / ".local/share/pronis").mkdir(parents=True)
    (home / ".local/share/pronis/root").symlink_to(root)
    (root / "local.env").write_text("OPENROUTER_KEY=\nHAI_SHUTDOWN_IDLE_MINUTES=5\n")
    assert any("HAI_SHUTDOWN_IDLE_MINUTES" in line for line in rename_box.pending(home))
    rename_box.run(home, reload=lambda: None)
    assert (root / "local.env").read_text() == "OPENROUTER_KEY=\nPRONIS_SHUTDOWN_IDLE_MINUTES=5\n"
    assert rename_box.pending(home) == []


def test_an_unmigrated_box_is_read_under_its_old_folder(tmp_path):
    (tmp_path / ".config/hai").mkdir(parents=True)
    f = tmp_path / ".config/hai/push.env"
    f.write_text("HAI_X=1\n")
    rename_box.run(tmp_path, reload=lambda: None)
    assert f.read_text() == "PRONIS_X=1\n"


def test_environment_d_and_dropin_environment_lines(home):
    d = home / ".config/environment.d"
    d.mkdir()
    (d / "10-hai.conf").write_text("HAI_A=1\nOTHER=2\n")
    drop = _units(home) / "pronis-gateway.service.d"
    drop.mkdir()
    (drop / "x.conf").write_text('[Service]\nEnvironment=HAI_A=1 "HAI_B=two words" KEEP=3\nEnvironment=PRONIS_A=9\n'
                                 "Environment=HAI_A=old\nExecStart=/bin/true HAI_NOT=1\n")
    called = []
    rename_box.run(home, reload=lambda: called.append(1))
    assert (d / "10-hai.conf").read_text() == "PRONIS_A=1\nOTHER=2\n"
    assert (drop / "x.conf").read_text() == ('[Service]\nEnvironment="PRONIS_B=two words" KEEP=3\nEnvironment=PRONIS_A=9\n'
                                             "ExecStart=/bin/true HAI_NOT=1\n")
    assert called == [1]


def test_dropin_folders_move_once_the_new_unit_link_exists(home):
    u = _units(home)
    old = u / "hai-llama-server.service.d"
    old.mkdir()
    (old / "off.conf").write_text("[Service]\n")
    rename_box.run(home, reload=lambda: None)
    assert old.is_dir() and not (u / "pronis-llama-server.service.d").exists()  # waits
    assert any("waits for pronis-llama-server.service" in l for l in rename_box.run(home, reload=lambda: None))
    (u / "pronis-llama-server.service").symlink_to("/x/unit")
    called = []
    rename_box.run(home, reload=lambda: called.append(1))
    assert (u / "pronis-llama-server.service.d/off.conf").read_text() == "[Service]\n"
    assert not os.path.lexists(old) and called == [1]
    assert rename_box.run(home, reload=lambda: called.append(2)) == [] and called == [1]


def test_target_wants_move_and_links_take_the_new_name(home):
    u = _units(home)
    (u / "pronis.target").symlink_to("/x/t")
    (u / "pronis-gateway.service").symlink_to("/x/g")
    w = u / "hai.target.wants"
    w.mkdir()
    (w / "hai-gateway.service").symlink_to("../pronis-gateway.service")
    rename_box.run(home, reload=lambda: None)
    assert (u / "pronis.target.wants/pronis-gateway.service").is_symlink()
    assert not os.path.lexists(u / "hai.target.wants")


def test_a_wants_link_keeps_its_name_until_its_pronis_unit_or_template_is_linked(home):
    """A link renamed before its unit exists starts nothing at the next boot: systemd reads the unit from the link's name."""
    u = _units(home)
    (u / "pronis.target").symlink_to("/x/t")
    w = u / "hai.target.wants"
    w.mkdir()
    for name in ("hai-bridge@whatsapp.service", "hai-tuwunel.service"):
        (w / name).symlink_to("/x/" + name)
    (u / "hai-bridge@whatsapp.service.d").mkdir()
    rename_box.run(home, reload=lambda: None)
    kept = u / "pronis.target.wants"
    assert sorted(p.name for p in kept.iterdir()) == ["hai-bridge@whatsapp.service", "hai-tuwunel.service"]
    assert (u / "hai-bridge@whatsapp.service.d").is_dir() and not (u / "hai-bridge@whatsapp.service.d").is_symlink()
    assert len(rename_box.wants_waiting(home)) == 2 and any("units started at login" in l for l in rename_box.pending(home))
    (u / "pronis-bridge@.service").symlink_to("/x/template")  # the addon has updated: only the template exists
    rename_box.run(home, reload=lambda: None)
    assert sorted(p.name for p in kept.iterdir()) == ["hai-tuwunel.service", "pronis-bridge@whatsapp.service"]
    assert (u / "pronis-bridge@whatsapp.service.d").is_dir()  # the instance's drop-in folder moved with its template
    assert not os.path.lexists(u / "hai-bridge@whatsapp.service.d")


def test_both_folders_merge_and_a_differing_file_is_kept_and_said(home):
    u = _units(home)
    (u / "pronis-a.service").symlink_to("/x")
    o, n = u / "hai-a.service.d", u / "pronis-a.service.d"
    o.mkdir(), n.mkdir()
    (o / "same.conf").write_text("S"), (n / "same.conf").write_text("S")
    (o / "diff.conf").write_text("OLD"), (n / "diff.conf").write_text("NEW")
    (o / "only.conf").write_text("O")
    say = rename_box.run(home, reload=lambda: None)
    assert (n / "diff.conf").read_text() == "NEW" and (o / "diff.conf").read_text() == "OLD"
    assert (n / "only.conf").read_text() == "O" and not (o / "same.conf").exists()
    assert o.is_dir() and not o.is_symlink()
    assert any("both kept" in l for l in say)


def test_a_run_killed_between_two_moves_is_finished_by_the_next(home):
    u = _units(home)
    for x in ("a", "b"):
        (u / f"pronis-{x}.service").symlink_to("/x")
        (u / f"hai-{x}.service.d").mkdir()
        (u / f"hai-{x}.service.d/o.conf").write_text("[Service]\n")
    os.rename(u / "hai-a.service.d", u / "pronis-a.service.d")  # the first move landed, the link did not
    rename_box.run(home, reload=lambda: None)
    for x in ("a", "b"):
        assert (u / f"pronis-{x}.service.d/o.conf").exists()


def test_sharing_pages_take_the_plain_names_and_keep_the_bytes(home):
    f = home / ".config/pronis/sharing.json"
    f.write_text('{\n  "pages": ["skills/hai-dev", "skills/write", "skills/hai-learned"],\n  "note": "skills/hai-dev stays"\n}\n')
    f.chmod(0o640)
    rename_box.run(home, reload=lambda: None)
    assert f.read_text() == '{\n  "pages": ["skills/dev", "skills/write", "skills/learned"],\n  "note": "skills/hai-dev stays"\n}\n' \
        or json.loads(f.read_text())["pages"] == ["skills/dev", "skills/write", "skills/learned"]
    assert f.stat().st_mode & 0o777 == 0o640
    assert rename_box.pending(home) == []


def test_a_malformed_sharing_file_is_left_alone(home):
    f = home / ".config/pronis/sharing.json"
    f.write_text("{not json")
    assert rename_box.run(home, reload=lambda: None) == [] and f.read_text() == "{not json"


def test_the_card_names_the_step_while_something_waits_and_never_a_value(home):
    (home / ".config/pronis/surface.env").write_text(f"HAI_K={SECRET}\n")
    (_units(home) / "hai-x.service.d").mkdir()
    card = "\n".join(rename_box.pending(home))
    assert "surface.env" not in card and SECRET not in card and "HAI_" in card and "drop-in" in card


def test_paths_row_takes_the_new_name_only_when_that_path_exists(tmp_path):
    (tmp_path / "pronis" / "engine").mkdir(parents=True)
    text = (f'# keep\nroot = "{tmp_path}/hai-os/EvolveJarvis/x"\nother = "{tmp_path}/hai-os/hai-surface/y"  # c\n'
            f'plain = "hai-os"\n')
    new, changed = rename_box.paths_row(text)
    assert f'root = "{tmp_path}/pronis/engine/x"' in new and "# keep" in new and "# c" in new
    assert f'other = "{tmp_path}/hai-os/hai-surface/y"' in new  # no pronis/surface here: unchanged
    assert 'plain = "hai-os"' in new and changed


def test_paths_row_is_a_row_of_the_existing_table():
    assert "paths" in [n for n, *_ in rename_runtime.ROWS]


def test_box_flag_runs_the_step(home, monkeypatch, capsys):
    (home / ".config/pronis/a.env").write_text("HAI_Z=1\n")
    monkeypatch.setattr(rename_box, "_daemon_reload", lambda: None)
    assert rename_runtime.main(["--box"]) == 0
    assert (home / ".config/pronis/a.env").read_text() == "PRONIS_Z=1\n"


def test_the_temp_file_is_never_readable_by_others_before_the_replace(tmp_path, monkeypatch):
    target = tmp_path / "keys.env"
    target.write_text("HAI_KEY=x\n")
    target.chmod(0o640)
    seen = []
    real_replace = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (seen.append(os.stat(a).st_mode & 0o777), real_replace(a, b))[1])
    old_umask = os.umask(0o022)
    try:
        rename_box.write(target, "PRONIS_KEY=x\n")
    finally:
        os.umask(old_umask)
    assert seen == [0o640]  # the real mode, applied before the replace; 0600 from creation (checked below)
    assert target.stat().st_mode & 0o777 == 0o640
    monkeypatch.setattr(os, "replace", real_replace)
    modes = []
    real_copymode = rename_box.shutil.copymode
    monkeypatch.setattr(rename_box.shutil, "copymode", lambda a, b: (modes.append(os.stat(b).st_mode & 0o777), real_copymode(a, b))[1])
    rename_box.write(target, "PRONIS_KEY=y\n")
    assert modes == [0o600]


def test_the_links_that_start_the_target_and_the_timer_at_login_take_the_new_names(home):
    """A box left with only `default.target.wants/hai.target` would start nothing once the alias goes."""
    u = _units(home)
    for name in ("target", "-git-sync.timer"):
        (home / f"pronis{name}").write_text("[Unit]\n")
    (u / "pronis.target").symlink_to(home / "pronistarget")
    (u / "hai.target").symlink_to("pronis.target")
    (u / "pronis-git-sync.timer").symlink_to(home / "pronis-git-sync.timer")
    (u / "hai-git-sync.timer").symlink_to("pronis-git-sync.timer")
    login, timers = u / "default.target.wants", u / "timers.target.wants"
    login.mkdir(), timers.mkdir()
    (login / "hai.target").symlink_to("/old/checkout/hai.target")
    (login / "other.service").symlink_to("/x/other.service")
    (timers / "hai-git-sync.timer").symlink_to("/old/checkout/hai-git-sync.timer")
    (timers / "pronis-git-sync.timer").symlink_to("../pronis-git-sync.timer")  # both: the old one is the same unit
    assert any("hai.target" in l for l in rename_box.pending(home))
    rename_box.run(home, reload=lambda: None)
    assert sorted(p.name for p in login.iterdir()) == ["other.service", "pronis.target"]
    assert [p.name for p in timers.iterdir()] == ["pronis-git-sync.timer"]
    assert not rename_box.wants_waiting(home)


def test_the_old_unit_links_go_and_a_person_s_files_stay(home, capsys):
    """F7b: setup removes the links it made under the old names, says so, and never touches what is not its own."""
    u = _units(home)
    (u / "pronis-context.service").symlink_to("/checkout/machine/boot/units/pronis-context.service")
    (u / "pronis.target").symlink_to("/checkout/machine/boot/units/pronis.target")
    (u / "hai-context.service").symlink_to("pronis-context.service")               # the relative alias F7a made
    (u / "hai-gateway.service").symlink_to("/checkout/machine/boot/units/hai-gateway.service")  # the pre-F7a link: dangling now
    (u / "hai.target").symlink_to("pronis.target")
    (u / "hai-mine.service").write_text("[Unit]\n")                                  # a person's real file
    (u / "hai-other.service").symlink_to("/home/me/my-other.service")                # a person's link to something else
    (u / "hai-addon.service").symlink_to(home / "addon-unit.service")                # an addon not renamed yet, still there
    (home / "addon-unit.service").write_text("x")
    (u / "hai-addon.service").unlink()
    (home / "hai-addon.service").write_text("[Unit]\n")
    (u / "hai-addon.service").symlink_to(home / "hai-addon.service")                 # same-named and present: someone else's unit
    wants = u / "hai.target.wants"
    wants.mkdir()
    (wants / "hai-context.service").symlink_to("../pronis-context.service")
    pw = u / "pronis.target.wants"
    pw.mkdir()
    (pw / "pronis-context.service").symlink_to("../pronis-context.service")
    assert any("old-name unit links" in line for line in rename_box.pending(home))
    out = rename_box.run(home, dry_run=True)
    assert any("would remove" in line for line in out) and os.path.lexists(u / "hai.target")
    said = rename_box.run(home, reload=lambda: None)
    for gone in ("hai-context.service", "hai-gateway.service", "hai.target", "hai.target.wants"):
        assert not os.path.lexists(u / gone), gone
    assert (u / "hai-mine.service").read_text() == "[Unit]\n"
    assert os.readlink(u / "hai-other.service") == "/home/me/my-other.service"
    assert (u / "hai-addon.service").exists()
    assert (u / "pronis-context.service").is_symlink() and (pw / "pronis-context.service").is_symlink()
    assert any("hai-gateway.service" in line for line in said) and any("hai.target" in line for line in said)
    assert rename_box.run(home, reload=lambda: None) == []  # a second run changes nothing
    assert rename_box.old_links(home) == []


def test_an_old_link_an_addon_s_unit_at_its_old_pin_still_names_stays(home, tmp_path):
    """An addon held at its old pin links a unit that says `Requires=hai-senses.service`; setup runs this step
    before it moves the pins, so the alias stays until a run finds no unit naming it, and the output says so."""
    u = _units(home)
    (u / "pronis-senses.service").symlink_to("/checkout/units/pronis-senses.service")
    (u / "hai-senses.service").symlink_to("pronis-senses.service")
    (u / "hai-context.service").symlink_to("pronis-context.service")
    addon = tmp_path / "senses-sources" / "units"
    addon.mkdir(parents=True)
    (addon / "pronis-senses-watchdog.service").write_text(
        "[Unit]\n# Requires=hai-context.service in a comment counts for nothing\nRequires=hai-senses.service\n")
    (u / "pronis-senses-watchdog.service").symlink_to(addon / "pronis-senses-watchdog.service")
    said = rename_box.run(home, reload=lambda: None)
    assert os.readlink(u / "hai-senses.service") == "pronis-senses.service"
    assert not os.path.lexists(u / "hai-context.service")
    assert any("hai-senses.service" in l and "pronis-senses-watchdog.service" in l for l in said), said
    (addon / "pronis-senses-watchdog.service").write_text("[Unit]\nRequires=pronis-senses.service\n")
    rename_box.run(home, reload=lambda: None)
    assert not os.path.lexists(u / "hai-senses.service")


def test_an_old_link_a_person_s_unit_still_names_stays_and_is_said(home):
    """A person's own unit or drop-in ordered against an old name (`After=hai-surface.service` in a
    plasmashell drop-in, `After=hai-tuwunel.service` in a unit of their own) loses that ordering the
    moment the alias goes: the link stays, the output names the file to change, and nothing of theirs
    is edited."""
    u = _units(home)
    for name in ("pronis-surface.service", "pronis-tuwunel.service", "pronis-context.service"):
        (u / name).symlink_to(f"/checkout/units/{name}")
    for name in ("surface", "tuwunel", "context"):
        (u / f"hai-{name}.service").symlink_to(f"pronis-{name}.service")
    dropin = u / "plasma-plasmashell.service.d"
    dropin.mkdir()
    (dropin / "hai-notifications.conf").write_text("[Unit]\nAfter=hai-surface.service\n")
    (u / "poweroff-note.service").write_text("[Unit]\nAfter=hai-tuwunel.service network.target\n")
    said = rename_box.run(home, reload=lambda: None)
    assert not os.path.lexists(u / "hai-context.service")
    assert os.readlink(u / "hai-surface.service") == "pronis-surface.service"
    assert os.readlink(u / "hai-tuwunel.service") == "pronis-tuwunel.service"
    assert any("hai-surface.service" in l and "hai-notifications.conf" in l and "pronis-surface.service" in l
               for l in said), said
    assert any("hai-tuwunel.service" in l and "poweroff-note.service" in l for l in said), said
    assert (dropin / "hai-notifications.conf").read_text() == "[Unit]\nAfter=hai-surface.service\n"
    assert all(p.name != "hai-surface.service" for p in rename_box.old_links(home))


def test_cleanup_only_removes_relative_schedule_aliases_made_by_boot_install(home):
    units = rename_box.user_units(home)
    private = {"hai-scheduler.service": "../mine/pronis-scheduler.service",
               "hai-observe.timer": str(home / "private/hai-observe.timer")}
    for name, target in private.items():
        (units / name).symlink_to(target)
    (units / "hai-scheduler.timer").symlink_to("pronis-scheduler.timer")
    rename_box.remove_old_links(home)
    assert not (units / "hai-scheduler.timer").is_symlink()
    for name, target in private.items():
        assert os.readlink(units / name) == target
