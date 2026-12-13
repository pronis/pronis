"""`box_paths`: a reader finds the per-service folder and the shared folder whether or not setup has moved them."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from machine import box_paths  # noqa: E402

TEMPLATE = Path(__file__).parent / "sync" / "pronis.stignore"
KINDS = {"state": ".local/state", "share": ".local/share", "cache": ".cache"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    return tmp_path


@pytest.mark.parametrize("kind", KINDS)
def test_a_service_file_is_found_under_whichever_name_holds_it(kind, home):
    base = home / KINDS[kind]
    new, old = base / "pronis/svc/f.db", base / "hai-svc/f.db"
    assert box_paths.service(kind, "svc", "hai-svc", "f.db") == new  # neither: the new name, where it will be made
    old.parent.mkdir(parents=True)
    old.write_text("old")
    assert box_paths.service(kind, "svc", "hai-svc", "f.db") == old  # only old
    new.parent.mkdir(parents=True)
    new.write_text("new")
    assert box_paths.service(kind, "svc", "hai-svc", "f.db") == new  # both: new
    old.unlink()
    assert box_paths.service(kind, "svc", "hai-svc", "f.db") == new  # only new


def test_the_pick_is_per_file_so_a_half_moved_folder_reads_each_file_where_it_is(home):
    (home / ".local/state/pronis/surface").mkdir(parents=True)
    (home / ".local/state/pronis/surface/model.json").write_text("{}")
    (home / ".local/state/hai-surface").mkdir()
    (home / ".local/state/hai-surface/sessions.db").write_text("x")
    assert box_paths.service("state", "surface", "hai-surface", "model.json").parent.name == "surface"
    assert box_paths.service("state", "surface", "hai-surface", "sessions.db").parent.name == "hai-surface"


def test_a_dangling_link_counts_as_existing(home):
    new = home / "new"
    new.symlink_to(home / "nowhere")
    assert box_paths.pick(new, home / "old") == new


def test_the_shared_folder_is_the_old_name_only_on_a_box_that_has_not_moved(tmp_path):
    assert box_paths.shared_name(tmp_path) == ".pronis-shared"  # a fresh box
    (tmp_path / ".hai-shared").mkdir()
    assert box_paths.shared_name(tmp_path) == ".hai-shared"  # pulled, setup not run
    assert box_paths.shared(tmp_path, "terminals") == tmp_path / ".hai-shared/terminals"
    (tmp_path / ".hai-shared").rmdir()
    (tmp_path / ".pronis-shared").mkdir()
    (tmp_path / ".hai-shared").symlink_to(".pronis-shared")
    assert box_paths.shared_name(tmp_path) == ".pronis-shared"  # setup ran: the old name is a link


def test_the_ignore_file_follows_the_box_in_both_states(tmp_path):
    (tmp_path / "machine/sync").mkdir(parents=True)
    (tmp_path / "machine/sync/pronis.stignore").write_text(TEMPLATE.read_text())
    assert TEMPLATE.read_text().count("!/.pronis-shared/**") == 1
    (tmp_path / ".hai-shared").mkdir()
    old = box_paths.stignore(tmp_path)
    assert "!/.hai-shared/**" in old and "!/.pronis-shared/**" not in old
    (tmp_path / ".hai-shared").rmdir()
    (tmp_path / ".pronis-shared").mkdir()
    assert box_paths.stignore(tmp_path) == TEMPLATE.read_text()
