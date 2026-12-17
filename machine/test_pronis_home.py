"""`pronis_env.home()` is `<base>/pronis` and `env()` reads exactly the name it is given."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import pronis_env  # noqa: E402

KINDS = {"config": ".config", "state": ".local/state", "share": ".local/share", "cache": ".cache"}


@pytest.mark.parametrize("kind", KINDS)
def test_home_is_the_pronis_folder_whether_or_not_it_exists(kind, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    base = tmp_path / KINDS[kind]
    assert pronis_env.home(kind) == base / "pronis"
    (base / "pronis").mkdir(parents=True)
    assert pronis_env.home(kind) == base / "pronis"


def test_home_refuses_an_unknown_kind():
    with pytest.raises(ValueError):
        pronis_env.home("nowhere")


def test_env_reads_the_given_name_only(monkeypatch):
    monkeypatch.delenv("PRONIS_Z", raising=False)
    monkeypatch.setenv("HAI_Z", "old")
    assert pronis_env.env("PRONIS_Z") is None
    assert pronis_env.env("PRONIS_Z", "d") == "d"
    monkeypatch.setenv("PRONIS_Z", "")
    assert pronis_env.env("PRONIS_Z", "d") == ""
