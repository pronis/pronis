"""The one reader of where the owner's vault is: env, then vaults.toml, then a neutral default."""

import json
from pathlib import Path

import pytest

import vault_paths


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.delenv("PRONIS_VAULT", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("PRONIS_VAULTS_FILE", str(tmp_path / "vaults.toml"))
    return tmp_path


def test_default_is_the_neutral_one_when_nothing_is_set(box):
    assert vault_paths.private() == box / "Documents" / "vault"


def test_the_file_names_it_and_the_env_wins(box, monkeypatch):
    (box / "vaults.toml").write_text('private = "~/notes"\n')
    assert vault_paths.private() == box / "notes"
    monkeypatch.setenv("PRONIS_VAULT", str(box / "other"))
    assert vault_paths.private() == box / "other"


def test_denied_lists_private_the_listed_vaults_and_the_denied_list(box):
    (box / "vaults.toml").write_text('private = "~/notes"\ndenied = ["~/corp"]\n[vaults]\nteam = "~/team"\n')
    assert vault_paths.denied() == [box / "notes", box / "team", box / "corp"]


def test_a_broken_file_raises_rather_than_reading_as_empty(box):
    (box / "vaults.toml").write_text("private = \n")
    with pytest.raises(Exception, match="TOML|value"):
        vault_paths.private()


def test_every_vault_obsidian_registered_is_denied(tmp_path, monkeypatch):
    # A box whose vaults.toml names nothing still denies the vaults Obsidian knows about.
    reg = tmp_path / "obsidian.json"
    reg.write_text(json.dumps({"vaults": {"a1": {"path": str(tmp_path / "Notes"), "ts": 1}, "b2": {"ts": 2}}}))
    monkeypatch.setenv("PRONIS_OBSIDIAN_JSON", str(reg))
    assert tmp_path / "Notes" in vault_paths.denied()


def test_a_broken_obsidian_registry_denies_nothing_extra(tmp_path, monkeypatch):
    reg = tmp_path / "obsidian.json"
    reg.write_text("{not json")
    monkeypatch.setenv("PRONIS_OBSIDIAN_JSON", str(reg))
    assert vault_paths.denied() == [vault_paths.private()]


def test_a_flatpak_obsidian_vault_is_denied_too(box, monkeypatch):
    monkeypatch.delenv("PRONIS_OBSIDIAN_JSON", raising=False)
    reg = box / ".var/app/md.obsidian.Obsidian/config/obsidian/obsidian.json"
    reg.parent.mkdir(parents=True)
    reg.write_text(json.dumps({"vaults": {"a1": {"path": str(box / "private"), "ts": 1}}}))
    assert box / "private" in vault_paths.denied()


def _registered(box, monkeypatch, *names, agents=()):
    """Obsidian on this box knows the vaults `names`; those in `agents` hold an AGENTS.md."""
    reg = box / "obsidian.json"
    reg.write_text(json.dumps({"vaults": {f"id{i}": {"path": str(box / n), "ts": i} for i, n in enumerate(names)}}))
    monkeypatch.setenv("PRONIS_OBSIDIAN_JSON", str(reg))
    for n in names:
        (box / n).mkdir()
        if n in agents:
            (box / n / "AGENTS.md").write_text("rules\n")


def test_detect_names_the_one_registered_vault_holding_agents_md(box, monkeypatch):
    _registered(box, monkeypatch, "Notes", "Work", agents=("Notes",))
    said = vault_paths.detect()
    assert vault_paths.private() == box / "Notes"
    assert str(box / "Notes") in said and "vaults.toml" in said
    assert vault_paths.detect() == ""  # a rerun finds it named and says nothing


def test_detect_keeps_the_rest_of_an_existing_file(box, monkeypatch):
    (box / "vaults.toml").write_text('denied = ["~/corp"]\n[vaults]\nteam = "~/team"\n')
    _registered(box, monkeypatch, "Notes", agents=("Notes",))
    vault_paths.detect()
    assert vault_paths.private() == box / "Notes"
    assert vault_paths.denied()[1:3] == [box / "team", box / "corp"]


def test_detect_never_overrides_a_vault_already_named(box, monkeypatch):
    (box / "vaults.toml").write_text('private = "~/mine"\n')
    _registered(box, monkeypatch, "Notes", agents=("Notes",))
    assert vault_paths.detect() == ""
    assert vault_paths.private() == box / "mine"
    monkeypatch.setenv("PRONIS_VAULT", str(box / "env"))
    (box / "vaults.toml").unlink()
    assert vault_paths.detect() == "" and not (box / "vaults.toml").exists()


@pytest.mark.parametrize("agents", [(), ("Notes", "Work")])
def test_detect_never_guesses_between_none_or_several(box, monkeypatch, agents):
    _registered(box, monkeypatch, "Notes", "Work", agents=agents)
    said = vault_paths.detect()
    assert not (box / "vaults.toml").exists()
    assert "private = " in said and "vaults.toml" in said  # it says how to name it by hand
    for n in agents:
        assert str(box / n) in said


def test_detect_is_silent_when_the_default_vault_is_ready(box, monkeypatch):
    (box / "Documents" / "vault").mkdir(parents=True)
    (box / "Documents" / "vault" / "AGENTS.md").write_text("rules\n")
    _registered(box, monkeypatch, "Notes")
    assert vault_paths.detect() == "" and not (box / "vaults.toml").exists()
