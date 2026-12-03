"""The one reader of where the owner's vault is: env, then vaults.toml, then a neutral default."""

import json
from pathlib import Path

import pytest

import vault_paths


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.delenv("HAI_VAULT", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HAI_VAULTS_FILE", str(tmp_path / "vaults.toml"))
    return tmp_path


def test_default_is_the_neutral_one_when_nothing_is_set(box):
    assert vault_paths.private() == box / "Documents" / "vault"


def test_the_file_names_it_and_the_env_wins(box, monkeypatch):
    (box / "vaults.toml").write_text('private = "~/notes"\n')
    assert vault_paths.private() == box / "notes"
    monkeypatch.setenv("HAI_VAULT", str(box / "other"))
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
    monkeypatch.setenv("HAI_OBSIDIAN_JSON", str(reg))
    assert tmp_path / "Notes" in vault_paths.denied()


def test_a_broken_obsidian_registry_denies_nothing_extra(tmp_path, monkeypatch):
    reg = tmp_path / "obsidian.json"
    reg.write_text("{not json")
    monkeypatch.setenv("HAI_OBSIDIAN_JSON", str(reg))
    assert vault_paths.denied() == [vault_paths.private()]


def test_a_flatpak_obsidian_vault_is_denied_too(box, monkeypatch):
    monkeypatch.delenv("HAI_OBSIDIAN_JSON", raising=False)
    reg = box / ".var/app/md.obsidian.Obsidian/config/obsidian/obsidian.json"
    reg.parent.mkdir(parents=True)
    reg.write_text(json.dumps({"vaults": {"a1": {"path": str(box / "private"), "ts": 1}}}))
    assert box / "private" in vault_paths.denied()
