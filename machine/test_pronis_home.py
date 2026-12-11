"""`pronis_env.home()` picks the new folder once it exists and the old one before."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import pronis_env  # noqa: E402

KINDS = {"config": ".config", "state": ".local/state", "share": ".local/share", "cache": ".cache"}


@pytest.mark.parametrize("kind", KINDS)
def test_home_old_until_the_new_folder_exists(kind, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / KINDS[kind]
    assert pronis_env.home(kind) == base / "hai"
    (base / "hai").mkdir(parents=True)
    assert pronis_env.home(kind) == base / "hai"
    (base / "pronis").mkdir()
    assert pronis_env.home(kind) == base / "pronis"
