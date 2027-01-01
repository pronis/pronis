"""The affected-tests map: one real recording of a small repository, then every kind of change against it."""

from __future__ import annotations

import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import affected
import pytest
import run_tests

FILES = {
    "lib.py": '''"""A library."""
import json
from pathlib import Path

LIMIT = 3
HERE = Path(__file__).parent


def add(a, b=0):
    """Add."""
    return a + b


def unused():
    return add(1)


def total(items):
    def step(x):
        return x * 2
    return sum(step(i) for i in items)


def settings():
    return json.loads((HERE / "data.json").read_text())


def pages():
    return sorted(p.name for p in (HERE / "pages").glob("*.md"))


def override():
    p = HERE / "override.txt"
    return p.read_text() if p.exists() else "none"


class Box:
    size = 1

    def grow(self):
        return self.size + 1

    def shrink(self):
        return self.size - 1
# end
''',
    "lazy.py": "import lib\n\nVALUE = lib.add(1, 1)\n\n\ndef value():\n    return VALUE\n",
    "tool/child.py": "import helper\n\nprint(helper.word())\n",
    "tool/helper.py": "def word():\n    return 'hi'\n",
    "run.sh": "#!/bin/sh\n. ./part.sh\necho \"$WORD\"\n",
    "part.sh": "WORD=hello\n",
    "data.json": '{"a": 1}\n',
    "wide.json": '{"w": 1}\n',
    "pages/one.md": "one\n",
    "conftest.py": "import pytest\n\n\n@pytest.fixture\ndef base():\n    return 10\n",
    "test_lib.py": '''import subprocess
import sys

import pytest

import lib


def test_add(base):
    assert lib.add(base, 1) == 11


def test_total():
    assert lib.total([1, 2]) == 6


def test_settings():
    assert lib.settings() == {"a": 1}


def test_pages():
    assert "one.md" in lib.pages()


def test_override():
    assert lib.override() in ("none", "yes")


def test_grow():
    assert lib.Box().grow() == 2


def test_limit():
    assert lib.LIMIT == 3


def test_shell():
    assert subprocess.run(["sh", "run.sh"], capture_output=True, text=True, check=False).stdout == "hello\\n"


def test_child():
    assert subprocess.run([sys.executable, "tool/child.py"], capture_output=True, text=True, check=False).stdout == "hi\\n"


@pytest.mark.parametrize("text", ["a b", 'say "x"', "back\\\\slash", "é"])
def test_names(text):
    assert text
''',
    "test_wide.py": '''import json

import pytest


@pytest.fixture(scope="module")
def wide():
    with open("wide.json") as f:
        return json.load(f)


def test_first(wide):
    assert wide["w"] == 1


def test_second(wide):
    assert wide


def test_imports_late():
    import lazy
    assert lazy.value() == 2


def test_uses_what_is_loaded():
    import lazy
    assert lazy.VALUE == 2
''',
    "test_bad.py": "import pytest\n\n\ndef test_fails():\n    assert False\n\n\ndef test_skips():\n    pytest.skip('no')\n\n\ndef test_fine():\n    pass\n",
}
NAMES = {f"test_names[{t}]" for t in ("a b", 'say "x"', "back\\\\slash", "\\xe9")}
IN_LIB = {"test_add", "test_total", "test_settings", "test_pages", "test_override", "test_grow", "test_limit", "test_shell",
          "test_child", *NAMES}
IN_WIDE = {"test_first", "test_second", "test_imports_late", "test_uses_what_is_loaded"}
#: Never recorded, so they run whatever changed.
ALWAYS = {"test_fails", "test_skips"}

# A process already under a trace cannot trace another, so the recorder's own recording skips these, and reads here what they use.
USES_WHEN_NOT_TRACED = ("background/affected.py", "background/affected_plugin.py", "background/run_tests.py", "background/jobs.toml")
traced = pytest.mark.skipif(
    not shutil.which("strace") or sys.version_info < (3, 12)
    or subprocess.run(["strace", "-o", "/dev/null", "true"], capture_output=True, check=False).returncode != 0,
    reason="strace cannot run here")


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    root = tmp_path_factory.mktemp("repo") / "r"
    write(root, FILES)
    said = []
    count = affected.record(root, sys.executable, root.parent / "map.sqlite", say=said.append)
    assert not said, said
    assert count == {"recorded": len(IN_LIB) + len(IN_WIDE) + 1, "unrecorded": 2, "left": 0}
    return root


@pytest.fixture
def repo(recorded, tmp_path):
    """A copy of the recorded repository at another path, as a worktree is."""
    shutil.copytree(recorded, tmp_path / "copy", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(recorded.parent / "map.sqlite", tmp_path / "map.sqlite")
    return tmp_path / "copy"


def chosen(root: Path) -> affected.Selection:
    map_ = affected.Map(root.parent / "map.sqlite")
    return affected.select(map_, affected.Tree(root, sys.executable), affected.test_files(root))


def picked(root: Path) -> set[str]:
    return {name.split("::", 1)[1] for name in chosen(root).why} - ALWAYS


def edit(root: Path, name: str, old: str, new: str) -> None:
    text = (root / name).read_text()
    assert text.count(old) == 1, (name, old)
    (root / name).write_text(text.replace(old, new))


@traced
def test_nothing_changed_runs_only_what_has_no_record(repo):
    out = chosen(repo)
    assert {n.split("::")[1] for n in out.why} == ALWAYS
    assert list(out.files) == ["test_bad.py"]
    assert out.fresh == len(IN_LIB) + len(IN_WIDE) + 1


@traced
@pytest.mark.parametrize(("name", "old", "new", "expected"), [
    ("lib.py", "return a + b", "return b + a", IN_LIB | IN_WIDE),  # test_wide.py imports it through lazy.py
    ("lib.py", "# end", "# the end", IN_LIB | IN_WIDE),
    ("data.json", "1", "2", {"test_settings"}),
    ("wide.json", "1", "2", IN_WIDE),
    ("part.sh", "hello", "bye", {"test_shell"}),
    ("tool/helper.py", "'hi'", "'ho'", {"test_child"}),
    ("lazy.py", "return VALUE", "return VALUE + 0", IN_WIDE),
    ("conftest.py", "return 10", "return 11", IN_LIB | IN_WIDE | {"test_fine"}),
    ("test_lib.py", "assert lib.total([1, 2]) == 6", "assert lib.total([1, 3]) == 8", IN_LIB),
])
def test_an_edit_picks_the_tests_that_use_it(repo, name, old, new, expected):
    edit(repo, name, old, new)
    assert picked(repo) == expected


@traced
def test_a_new_file_picks_the_tests_that_list_its_folder_or_looked_for_it(repo):
    write(repo, {"pages/two.md": "two\n"})
    assert picked(repo) == {"test_pages"}
    write(repo, {"override.txt": "yes"})
    assert picked(repo) == {"test_pages", "test_override"}
    # A Python started by a test lists its script's folder to import from it.
    write(repo, {"tool/new.py": ""})
    assert picked(repo) == {"test_pages", "test_override", "test_child"}


@traced
def test_asking_for_a_package_version_lists_no_folder(tmp_path):
    # `importlib.metadata` lists every folder of `sys.path`: a module that asks for its own version would tie
    # every test that imports it to each new file there.
    root = tmp_path / "r"
    write(root, {"jobs/conftest.py": "from importlib.metadata import version\n\nPYTEST = version('pytest')\n",
                 "jobs/test_a.py": "import os\n\n\ndef test_asks():\n    pass\n\n\ndef test_lists():\n    assert os.listdir('jobs')\n"})
    affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    write(root, {"jobs/new.txt": ""})
    assert picked(root) == {"test_lists"}


@traced
def test_a_new_conftest_or_pytest_setting_picks_every_test(repo):
    write(repo, {"pytest.ini": "[pytest]\n"})
    assert picked(repo) >= IN_LIB | IN_WIDE


@traced
def test_a_deleted_file_picks_the_tests_that_read_it(repo):
    (repo / "data.json").unlink()
    assert picked(repo) == {"test_settings"}


@traced
def test_an_edited_test_file_runs_whole(repo):
    with (repo / "test_wide.py").open("a") as f:
        f.write("\n\ndef test_new():\n    assert True\n")
    out = chosen(repo)
    assert out.files["test_wide.py"] == set(), "nothing of it is left out, so pytest finds the new test itself"


@traced
def test_a_change_undone_needs_no_run_and_a_second_recording_covers_both(repo):
    edit(repo, "data.json", "1", "1 ")
    assert picked(repo) == {"test_settings"}
    count = affected.record(repo, sys.executable, repo.parent / "map.sqlite", say=pytest.fail)
    assert count == {"recorded": 1, "unrecorded": 0, "left": 0}, "only what changed is recorded, and no failure is retried today"
    assert picked(repo) == set()
    edit(repo, "data.json", "1 ", "1")
    assert picked(repo) == set()


@traced
def test_other_packages_pick_every_test(repo, monkeypatch):
    monkeypatch.setattr(affected, "environment", lambda python: "other")
    assert picked(repo) == IN_LIB | IN_WIDE | {"test_fine"}


@traced
def test_a_file_changed_while_its_test_ran_is_not_recorded(tmp_path):
    root = tmp_path / "r"
    write(root, {"a.txt": "1", "test_a.py": '''from pathlib import Path


def test_moves():
    text = Path("a.txt").read_text()
    Path("a.txt").write_text(text + "1")


def test_still():
    pass
'''})
    count = affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    assert count == {"recorded": 1, "unrecorded": 1, "left": 0}


@traced
def test_a_file_that_comes_or_goes_while_its_test_runs_is_not_recorded(tmp_path):
    root = tmp_path / "r"
    write(root, {"d/gone.txt": "1", "d/a.txt": "", "test_a.py": '''from pathlib import Path


def test_goes():
    assert Path("d/gone.txt").read_text()
    Path("d/gone.txt").unlink()


def test_comes():
    assert not Path("d/new.txt").exists()
    Path("d/new.txt").write_text("")


def test_links():
    import os
    assert not os.path.lexists("d/ln")
    os.symlink("a.txt", "d/ln")


def test_own_file():
    Path("d/own.txt").write_text("")
    Path("d/own.txt").unlink()
'''})
    count = affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    assert count == {"recorded": 1, "unrecorded": 3, "left": 0}


@traced
@pytest.mark.parametrize("now, told", [
    ("# moved\n", True), ("import pytest\npytest.skip('no', allow_module_level=True)\n", True),
    ("def tset_a():\n    assert False\n", True),
    ("import pytest\n\n\nclass TestA:\n    @pytest.mark.parametrize('n', 5)\n    def test_a(self, n):\n        pass\n", False)])
def test_a_file_that_lost_its_tests_says_so_and_ends_as_a_run_of_everything_does(tmp_path, now, told):
    root, where = tmp_path / "r", {"PRONIS_TEST_MAP": str(tmp_path / "map.sqlite")}
    write(root, {"test_a.py": "class TestA:\n    def test_a(self):\n        pass\n", "test_b.py": "def test_b():\n    pass\n",
                 "ruff.toml": "exclude = ['*']\n"})
    for _ in range(2):  # The same before and after the next recording.
        affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
        write(root, {"test_a.py": now})
        done, everything = command(root, **where), command(root, "--all", **where)
        assert (done.returncode == 0) == (everything.returncode == 0) == told, done.stdout + everything.stdout
        assert ("no test was found in test_a.py" in done.stdout) == told, done.stdout


@traced
@pytest.mark.parametrize("why", ["-x", "PRONIS_X", "GIT_DIR", "DISPLAY", "skipped"])
def test_tests_pytest_did_not_get_to_see_are_not_forgotten(tmp_path, monkeypatch, why):
    root = tmp_path / "r"
    write(root, {"lib.py": "X = 1\n", "test_a.py": "def test_a():\n    pass\n", "test_b.py": f"""import os

import lib
import pytest

if os.environ.get({why!r}) or lib.X == "skipped":
    pytest.skip("not here", allow_module_level=True)


def test_b():
    assert lib.X
"""})
    for name in ("PRONIS_X", "GIT_DIR", "DISPLAY"):
        monkeypatch.delenv(name, raising=False)

    def tests():
        return {t for (t,) in affected.Map(tmp_path / "map.sqlite").db.execute("select test from run") if "::" in t}

    def record(*files):
        affected.record(root, sys.executable, tmp_path / "map.sqlite", list(files) or None, say=lambda _: None)

    record()
    assert tests() == {"test_a.py::test_a", "test_b.py::test_b"}
    write(root, {"lib.py": f"X = {why!r}\n", "test_a.py": "def test_a(:\n"})
    if why == "-x":
        write(root, {"pytest.ini": "[pytest]\naddopts = -x\n"})
    elif why != "skipped":
        monkeypatch.setenv(why, str(tmp_path / "elsewhere"))
    record("test_a.py", "test_b.py::test_b")
    assert tests() == {"test_a.py::test_a", "test_b.py::test_b"}
    if why != "skipped":
        assert "test_b.py::test_b" not in chosen(root).why, "it was recorded again"


@traced
def test_a_mode_or_a_link_changed_while_its_test_ran_is_not_recorded(tmp_path):
    root = tmp_path / "r"
    write(root, {"run.sh": "", "d/one/a.txt": "1", "d/two/a.txt": "2", "d/x/a.txt": "3", "d/y/a.txt": "4", "test_a.py": '''import os


def point(link, to):
    os.unlink(link)
    os.symlink(to, link)


def test_mode():
    assert not os.access("run.sh", os.X_OK)
    os.chmod("run.sh", 0o755)


def test_link():
    assert open("d/ln.txt").read() == "1"
    point("d/ln.txt", "two/a.txt")


def test_folder_link():
    assert open("d/ln/a.txt").read() == "1"
    point("d/ln", "two")


def test_link_to_a_link():
    assert open("d/far.txt").read() == "1"
    point("d/near.txt", "two/a.txt")


def test_folder():
    assert open("d/x/a.txt").read() == "3"
    os.rename("d/x", "d/z")
    os.rename("d/y", "d/x")


def test_still():
    assert open("d/one/a.txt").read() == "1"
'''})
    for link, to in {"ln.txt": "one/a.txt", "ln": "one", "far.txt": "near.txt", "near.txt": "one/a.txt"}.items():
        (root / "d" / link).symlink_to(to)
    count = affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    assert count == {"recorded": 1, "unrecorded": 5, "left": 0}
    assert picked(root) == {"test_folder", "test_mode", "test_link", "test_folder_link", "test_link_to_a_link"}


@traced
@pytest.mark.skipif(not run_tests.find_spec("xdist"), reason="pytest-xdist is not installed")
def test_workers_that_died_are_no_pass(tmp_path):
    root = tmp_path / "r"
    write(root, {"test_a.py": "def test_a():\n    pass\n", "test_b.py": "def test_b():\n    pass\n", "ruff.toml": "exclude = ['*']\n"})
    (root / "circle").symlink_to("circle")
    affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    # SIGKILL never dumps core; SIGSEGV here filled the desktop with crash notifications.
    write(root, {"test_a.py": "import os\n\nos.kill(os.getpid(), 9)\n"})
    done = command(root, PYTEST_ADDOPTS="-n 2")
    assert done.returncode == 5 and "node down" in done.stdout, done.stdout


def test_no_test_kills_itself_with_a_signal_that_dumps_core():
    """Each such death is a core dump and a crash notification on the desktop of whoever runs the tests."""
    dumping = r"kill\(os\.getpid\(\), *((3|4|6|7|8|11|31)\)|signal\.SIG(QUIT|ILL|ABRT|BUS|FPE|SEGV|SYS))|os\.abort\(\)|kill -(SEGV|ABRT) \$\$"
    done = subprocess.run(["git", "grep", "-nE", dumping, "--", "*test_*.py"], cwd=Path(__file__).parents[1], capture_output=True, text=True, check=False)
    assert done.returncode == 1, done.stdout + done.stderr


@traced
def test_a_folder_moved_behind_a_link_while_its_test_ran_is_not_recorded(tmp_path):
    root, out = tmp_path / "r", tmp_path / "out"
    write(out, {"p/v1/f": "good", "new/v1/f": "bad"})
    write(root, {"test_a.py": f"""import os


def test_a():
    assert open("d/data/f").read() == "good"
    os.rename({str(out / "p")!r}, {str(out / "old")!r})
    os.rename({str(out / "new")!r}, {str(out / "p")!r})
""", "d/a.txt": ""})
    (root / "d/data").symlink_to(out / "p/v1")
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail) == {"recorded": 0, "unrecorded": 1, "left": 0}


@traced
def test_a_test_file_whose_name_is_not_utf8_stops_no_recording(tmp_path):
    root = tmp_path / "r"
    write(root, {"test_a.py": "def test_a():\n    pass\n", "d/a.txt": ""})  # Pytest looks at whatever is beside a test.
    with open(os.fsencode(root) + b"/d/test_\xff.py", "w") as f:
        f.write("def test_b():\n    pass\n")
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail) == {"recorded": 1, "unrecorded": 0, "left": 0}
    assert os.fsdecode(b"d/test_\xff.py") in chosen(root).files
    with open(os.fsencode(root) + b"/d/test_\xff.py", "w") as f:
        f.write("# none\n")
    done = command(root)
    assert done.returncode == 0 and "no test was found in d/test_\\udcff.py" in done.stdout, done.stdout + done.stderr


@traced
def test_names_that_are_not_plain_english(tmp_path):
    root = tmp_path / "é"
    write(root, {"a.txt": "a", "test_a.py": "import subprocess\n\n\ndef test_child():\n    assert subprocess.check_output(['cat', 'a.txt']) == b'a'\n\n\n"
                 "def test_open():\n    assert open('a.txt').read() == 'a'\n\n\ndef test_bytes():\n    assert open(b'd/\\xff.txt').read() == ''\n"})
    (root / "d").mkdir()
    open(os.fsencode(root) + b"/d/\xff.txt", "w").close()
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail) == {"recorded": 2, "unrecorded": 1, "left": 0}
    assert picked(root) == {"test_bytes"}
    write(root, {"a.txt": "b"})
    assert picked(root) == {"test_child", "test_open", "test_bytes"}


@traced
def test_a_repository_that_lost_all_its_tests_says_so(tmp_path):
    root = tmp_path / "r"
    write(root, {"sub/test_a.py": "def test_a():\n    pass\n"})
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)["recorded"] == 1
    write(root, {"sub/test_a.py": "def tset_a():\n    assert False\n"})
    assert command(root).returncode == 5
    done = command(root, "--limit", "30")
    assert done.returncode == 0 and "(no test was found in sub/test_a.py)" in done.stdout, done.stdout


@traced
def test_a_plugin_pytests_settings_name_is_an_input(tmp_path):
    root = tmp_path / "r"
    write(root, {"pytest.ini": "[pytest]\naddopts = -p myplug\n", "test_a.py": "def test_a(n):\n    assert n == 1\n",
                 "myplug.py": "import pytest\n\n\n@pytest.fixture\ndef n():\n    return 1\n"})
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)["recorded"] == 1
    assert picked(root) == set()
    edit(root, "myplug.py", "return 1", "return 2")
    assert picked(root) == {"test_a"}


@traced
@pytest.mark.parametrize(("named", "reason"), [('("a.txt")', "traced"), ('("folder",)', "traced"), ('("typo.txt",)', "traced"),
                                               ('("a.txt",)', "needs the tracer package")])
def test_a_mistake_in_what_a_test_names_leaves_it_running(tmp_path, named, reason):
    root = tmp_path / "r"
    write(root, {"a.txt": "a", "folder/b.txt": "", "test_a.py": "import pytest\n\nUSES_WHEN_NOT_TRACED = " + named
                 + f"\n\n\n@pytest.mark.skipif(True, reason={reason!r})\ndef test_untraced():\n    pass\n"})
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)["recorded"] == 0


@traced
def test_a_test_that_cannot_be_traced_runs_when_what_its_file_names_changes(tmp_path):
    root = tmp_path / "r"
    write(root, {"a.txt": "a", "b.txt": "b", "test_a.py": """import os

import pytest

USES_WHEN_NOT_TRACED = ("a.txt",)


@pytest.mark.skipif("AFFECTED_OUT" in os.environ or os.path.exists("traced"), reason="traced")
def test_untraced():
    pass
""", "traced": ""})
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)["recorded"] == 1
    assert picked(root) == set()
    write(root, {"b.txt": "c"})
    assert picked(root) == set()
    write(root, {"a.txt": "c"})
    assert picked(root) == {"test_untraced"}


@traced
def test_a_recording_stopped_by_its_budget_goes_on_later(tmp_path):
    root = tmp_path / "r"
    write(root, {f"test_{n}.py": "def test_a():\n    pass\n" for n in "xy"})
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", budget=1e-9)["left"] == 2
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite")["recorded"] == 2


@traced
def test_a_test_that_reads_git_runs_when_what_it_read_changes(tmp_path, monkeypatch):
    root = tmp_path / "r"
    ask = "import subprocess\n\n\ndef git(*args):\n    subprocess.run(['git', *args], check=True)\n"
    write(root, {"a.txt": "a\n", "test_a.py": ask + """

def test_tracked():
    git("ls-files")


def test_commit():
    git("cat-file", "-p", "HEAD")


def test_status():
    git("status", "--porcelain")


def test_origin():
    git("rev-parse", "--git-dir")
"""})

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", "-c", "commit.gpgsign=false", *args],
                       cwd=root, check=True, capture_output=True)

    git("init", "-q")
    git("add", "a.txt", "test_a.py")
    git("commit", "-qm", "one")
    # A git hook's own variables name another repository.
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    count = affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    assert count == {"recorded": 4, "unrecorded": 0, "left": 0}
    monkeypatch.delenv("GIT_DIR")
    assert picked(root) == set()
    edit(root, "a.txt", "a", "bb")
    assert picked(root) == {"test_status"}
    write(root, {"b.txt": "b\n"})
    git("add", "b.txt")
    assert picked(root) == {"test_status", "test_tracked"}
    git("commit", "-qam", "two")
    assert picked(root) == {"test_status", "test_tracked", "test_commit"}
    # The coding lane's sandbox has the files and no git: nothing there can be added or committed.
    (root / ".git").rename(tmp_path / "gone")
    assert picked(root) == {"test_status"}


@traced
def test_a_test_that_starts_a_sandbox_is_recorded(tmp_path):
    root = tmp_path / "r"
    write(root, {"a.txt": "a\n", "test_a.py": """import os
import subprocess


def test_inside():
    argv = ["bwrap", "--ro-bind", "/", "/", "--ro-bind", os.getcwd(), "/mnt", "--unshare-pid", "cat", "/mnt/a.txt"]
    assert subprocess.run(argv, capture_output=True, text=True, check=True).stdout
"""})
    if not shutil.which("bwrap") or subprocess.run(["bwrap", "--ro-bind", "/", "/", "true"], check=False).returncode:
        pytest.skip("no working bwrap here")
    count = affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    assert count == {"recorded": 1, "unrecorded": 0, "left": 0}
    edit(root, "a.txt", "a", "bb")
    assert picked(root) == {"test_inside"}


@traced
def test_a_forked_child_ties_the_test_to_the_whole_module(tmp_path):
    root = tmp_path / "r"
    write(root, {"lib.py": "def f():\n    return 1\n", "test_a.py": '''import os

import lib


def test_fork():
    pid = os.fork()
    if not pid:
        os._exit(lib.f() - 1)
    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0
'''})
    affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    assert picked(root) == set()
    edit(root, "lib.py", "return 1", "return 2")
    assert picked(root) == {"test_fork"}


def command(root: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    """The command as an agent types it, in `root`."""
    where = {"PRONIS_TEST_MAP": str(root.parent / "map.sqlite"), **env}
    return subprocess.run([sys.executable, run_tests.__file__, *args], cwd=root, capture_output=True, text=True, check=False,
                          env={**os.environ, **where})


@traced
def test_the_command_runs_what_the_edit_broke_and_says_what_it_left_out(repo):
    (repo / "test_bad.py").unlink()  # its failure and its skip have no record
    done = command(repo)
    assert (done.returncode, done.stdout.count("\n")) == (0, 1), done.stdout
    left = len(IN_LIB) + len(IN_WIDE)
    assert done.stdout.startswith(f"No recorded test uses what changed ({left} others")
    edit(repo, "lib.py", "return x * 2", "return x * 3")
    done = command(repo)
    assert done.returncode == 1
    assert "FAILED test_lib.py::test_total" in done.stdout and f"1 failed, {left - 1} passed" in done.stdout
    edit(repo, "data.json", "1", "22")
    edit(repo, "lib.py", "return x * 3", "return x * 2")
    done = command(repo)
    assert f"1 failed, {len(IN_LIB) - 1} deselected" in done.stdout, done.stdout
    assert f"({left - 1} others use nothing that changed; --all runs them too)" in done.stdout


@traced
def test_the_command_runs_a_test_written_since_the_recording(repo):
    (repo / "test_bad.py").unlink()
    with (repo / "test_wide.py").open("a") as f:
        f.write("\n\ndef test_new():\n    assert False\n")
    done = command(repo)
    assert "FAILED test_wide.py::test_new" in done.stdout and f"1 failed, {len(IN_WIDE)} passed" in done.stdout
    write(repo, {"sub/test_other.py": "def test_there():\n    assert False\n"})
    assert "FAILED sub/test_other.py::test_there" in command(repo).stdout


@traced
@pytest.mark.parametrize(("args", "env"), [(["--all"], {}), ([], {"PRONIS_AFFECTED_TESTS": "0"}), ([], {"PRONIS_TEST_MAP": "/none"})])
def test_everything_runs_when_asked_or_without_a_map(repo, args, env):
    done = command(repo, *args, **env)
    assert f"1 failed, {len(IN_LIB) + len(IN_WIDE) + 1} passed, 1 skipped" in done.stdout
    assert "use nothing that changed" not in done.stdout


@traced
def test_after_an_edit_a_limit_holds_whatever_else_changed_since_the_recording(tmp_path):
    root = tmp_path / "r"
    write(root, {"pyproject.toml": "[tool.pytest.ini_options]\n", "m.py": "def f():\n    return 1\n", "far.py": "",
                 "test_m.py": "import m\n\n\ndef test_m():\n    assert m.f()\n"})
    affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    write(root, {"pyproject.toml": "[tool.pytest.ini_options]\naddopts = ''\n", "test_new.py": "def test_new():\n    assert False\n"})

    def after(file, text):
        time.sleep(0.05)
        env = {**os.environ, "PRONIS_TEST_MAP": str(tmp_path / "map.sqlite"), "PRONIS_TESTS_SINCE": str(time.time())}
        write(root, {file: text})
        return subprocess.run([sys.executable, run_tests.__file__, "--limit", "10"], cwd=root, env=env, capture_output=True, text=True, check=False).stdout

    assert after("far.py", "X = 1\n") == "No recorded test uses what changed (2 have no record that still holds, so nothing says whether it affects them)\n"
    assert "1 failed" in after("m.py", "def f():\n    return 0\n")


@traced
def test_a_damaged_map_runs_everything_and_says_so(repo):
    (repo.parent / "map.sqlite").write_bytes(b"no database here" * 200)
    done = command(repo)
    assert f"{len(IN_LIB) + len(IN_WIDE) + 1} passed" in done.stdout and "the map cannot be read" in done.stdout


@traced
def test_a_named_file_runs_whole(repo):
    assert command(repo, "test_wide.py").stdout.strip().startswith("4 passed")
    assert "others use nothing" not in command(repo, "test_wide.py").stdout


@traced
def test_a_failure_from_before_the_change_is_told_apart(repo):
    done = command(repo)
    assert done.returncode == 1
    assert "Failed before too, when last recorded: test_bad.py::test_fails" in done.stdout


@traced
def test_a_map_on_a_read_only_mount_is_read(repo):
    folder = repo.parent / "map"
    folder.mkdir()
    (repo.parent / "map.sqlite").rename(folder / "map.sqlite")
    folder.chmod(0o555)
    try:
        done = command(repo, PRONIS_TEST_MAP=str(folder / "map.sqlite"))
    finally:
        folder.chmod(0o755)
    assert "others use nothing that changed" in done.stdout


@traced
def test_a_limit_runs_the_closest_tests_and_counts_the_rest(repo, monkeypatch):
    (repo / "test_bad.py").unlink()
    edit(repo, "lib.py", "return x * 2", "return x + x")
    others = len(IN_LIB) + len(IN_WIDE) - 1
    with sqlite3.connect(repo.parent / "map.sqlite") as db:
        db.execute("update run set seconds = 10")
    db.close()
    monkeypatch.chdir(repo)
    monkeypatch.setenv("PRONIS_TEST_MAP", str(repo.parent / "map.sqlite"))
    files, plan, said, _ = run_tests._choose(sys.executable, 10)
    assert files == ["test_lib.py"] and plan["first"][0].startswith("test_lib.py::"), "the changed file's own tests come before test_wide.py's"
    assert said.startswith(f"{others} more can be affected and were not reached within 10 s")
    assert run_tests._choose(sys.executable, 1)[0] is None
    said = command(repo, "--limit", "1").stdout
    assert said.startswith(f"No test was run ({others + 1} more can be affected and were not reached within 1 s"), said
    done = command(repo, "--limit", "10")
    assert done.returncode == 0 and done.stdout.startswith("1 passed"), done.stdout


@traced
@pytest.mark.parametrize("args", [(), ("--limit", "30")])
def test_a_file_that_cannot_be_imported_does_not_stop_the_others(repo, args):
    write(repo, {f"test_away_{i}.py": "import a_repository_not_here\n" + "#" * 60 + "\n" for i in range(9)})
    edit(repo, "lib.py", "return a + b", "return a - b")
    out = command(repo, *args).stdout
    assert "test_lib.py::test_add" in out and " passed" in out and "9 errors" in out, out
    assert "in test_add" in out.split("ERROR collecting")[0], "a failure is shown before the import errors"


@traced
def test_after_a_time_only_what_was_written_since_counts(repo):
    edit(repo, "data.json", "1", "22")
    edit(repo, "wide.json", "1", "22")
    write(repo, {".gitignore": "/engine/\n"})
    before = time.time() + 0.03
    time.sleep(0.05)
    path = repo.parent / "map.sqlite"

    def since() -> set[str]:
        map_ = affected.Map(path)
        found = affected.select(map_, affected.Tree(repo, sys.executable), affected.test_files(repo), before)
        map_.db.close()
        assert set(found.files) >= {t.split("::")[0] for t in found.why}
        return {t.split("::", 1)[1] for t in found.why} | {f for f in found.files if not any(t.startswith(f) for t in found.why)}

    assert since() == set(), "nothing was written since"
    edit(repo, "tool/helper.py", "'hi'", "'h' 'i'")
    # `data.json` changed before: the record of this test no longer says all it uses, and its file uses the edit.
    stale = {"test_settings"}
    assert since() == {"test_child", *stale}
    write(repo, {"override.txt": "yes", "pages/two.md": "2\n", "test_new.py": "def test_new():\n    pass\n"})
    assert since() == {"test_child", *stale, "test_override", "test_pages", "test_new.py"}
    (repo / "test_new.py").write_text("def test_new():\n    assert False, 'seen'\n")
    done = command(repo, "--limit", "10", PRONIS_TESTS_SINCE=str(before))
    tree = affected.Tree(repo, sys.executable)
    assert affected._touched_since(tree, "gone/a.txt", before), "a deleted folder is a change"
    assert affected._never_here(tree, "engine/a.py") and not affected._never_here(tree, "gone/a.txt")
    map_ = affected.Map(path)
    why = affected.select(map_, tree, affected.test_files(repo), before).why
    assert min(why, key=lambda t: why[t][:2]) == "test_lib.py::test_child", "what is known to use the edit comes first"
    assert "test_new" in done.stdout and "--all" not in done.stdout, done.stdout


@traced
def test_the_gate_names_a_failure_the_selection_would_have_left_out(repo):
    edit(repo, "data.json", "1", "22")
    failed = repo.parent / "failed"
    failed.write_text("test_lib.py::test_settings\ntest_lib.py::test_grow\ntest_bad.py::test_fails\n")
    done = subprocess.run([sys.executable, affected.__file__, "misses", str(failed)], cwd=repo, capture_output=True, text=True,
                          check=True, env={**os.environ, "PRONIS_TEST_MAP": str(repo.parent / "map.sqlite")})
    assert done.stdout.startswith("NOTE: test_lib.py::test_grow failed although") and done.stdout.count("\n") == 1
    assert "test_grow" in (repo.parent / "tests-missed.jsonl").read_text()


def test_the_failed_tests_are_written_once_under_several_workers(tmp_path):
    write(tmp_path, {"test_a.py": "def test_x():\n    assert False\n\n\ndef test_y():\n    pass\n", "p/affected_plugin.py":
                     Path(affected.__file__).with_name("affected_plugin.py").read_text()})
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-p", "affected_plugin", "-n", "2", "test_a.py"],
                   cwd=tmp_path, capture_output=True, check=False,
                   env={**os.environ, "PYTHONPATH": str(tmp_path / "p"), "AFFECTED_FAILED": str(tmp_path / "failed")})
    assert (tmp_path / "failed").read_text() == "test_a.py::test_x\n"


def job(clone: Path, *args: str, code: int = 0) -> str:
    done = subprocess.run([sys.executable, str(clone / "background/affected.py"), "job", *args], cwd="/", capture_output=True, text=True,
                          check=False, env={k: v for k, v in os.environ.items() if k != "PRONIS_TEST_MAP"})
    assert done.returncode == code, done.stderr
    return done.stdout


@traced
def test_a_developer_is_told_once_and_nothing_is_recorded_before_the_job_is_switched_on(tmp_path):
    here = Path(affected.__file__).parent
    clone = tmp_path / "clone"
    write(clone, {f"background/{n}.py": (here / f"{n}.py").read_text() for n in ("affected", "affected_plugin", "run_tests")})
    write(clone, {"test_a.py": "import os\n\n\ndef test_env():\n    assert not [k for k in os.environ if k.startswith('PRONIS_')]\n",
                  # The real notice, sent to a file.
                  "machine/__init__.py": "", "machine/notify.py": "def notice(key, title, body, *, escalate_s):\n    assert escalate_s == float('inf')\n"
                  f"    open({str(tmp_path / 'sent')!r}, 'a').write(key + body)\n"})
    subprocess.run(["git", "init", "-q"], cwd=clone, check=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PRONIS_")} | {"HOME": str(tmp_path)}

    def ran() -> str:
        return subprocess.run([sys.executable, "background/run_tests.py"], cwd=clone, capture_output=True, text=True, check=False, env=env).stdout

    assert "record" not in ran() and not (tmp_path / "sent").exists(), "another clone than the installed one: nothing could record it"
    (tmp_path / ".local/share/pronis").mkdir(parents=True)
    (tmp_path / ".local/share/pronis/root").symlink_to(clone)
    said = ran()
    assert said.startswith("1 passed") and "the test-map job" in said, said
    assert (tmp_path / "sent").read_text().startswith("test-map:offer")
    assert "the test-map job" in ran() and (tmp_path / "sent").read_text().count("test-map:offer") == 1
    assert not (clone / ".git/pronis-gate/tests.sqlite").exists(), "running the tests records nothing"
    assert "1 recorded" in job(clone)
    assert ran().startswith("No recorded test uses")


def test_the_job_ships_switched_off():
    jobs = tomllib.loads(Path(affected.__file__).with_name("jobs.toml").read_text())["jobs"]
    assert jobs["test-map"]["enabled"] is False


@traced
def test_a_recording_killed_halfway_leaves_a_map_that_goes_on(tmp_path):
    root = tmp_path / "r"
    write(root, {"test_a.py": "def test_a():\n    pass\n",
                 "test_z.py": f"import os\nimport time\n\n\ndef test_slow():\n    if not os.path.exists('{tmp_path}/go'):\n        open('{tmp_path}/pid', 'w').write(str(os.getpid()))\n        time.sleep(60)\n"})
    path = tmp_path / "map.sqlite"
    child = subprocess.Popen([sys.executable, affected.__file__, "record", "--workers", "1"], cwd=root, start_new_session=True,
                             env={**os.environ, "PRONIS_TEST_MAP": str(path)})
    deadline = time.monotonic() + 30
    pid = tmp_path / "pid"
    while time.monotonic() < deadline and not (path.exists() and recorded_count(path) and pid.exists() and pid.read_text()):
        time.sleep(0.1)
    os.killpg(child.pid, signal.SIGKILL)
    child.wait()
    while time.monotonic() < deadline and Path(f"/proc/{pid.read_text()}").exists():
        time.sleep(0.1)
    assert not Path(f"/proc/{pid.read_text()}").exists(), "the test it was recording still runs"
    assert recorded_count(path) == 1
    (tmp_path / "go").touch()
    assert affected.record(root, sys.executable, path, say=pytest.fail)["recorded"] == 1
    assert sorted(p.name for p in tmp_path.glob("map*")) == ["map.sqlite", "map.sqlite.lock"]


def recorded_count(path: Path) -> int:
    db = sqlite3.connect(path)
    try:
        return db.execute("select count(*) from run where test like '%::%'").fetchone()[0]
    except sqlite3.OperationalError:
        return 0
    finally:
        db.close()


def test_a_map_of_another_version_or_a_damaged_one_is_refused(tmp_path):
    path = tmp_path / "map.sqlite"
    affected.Map(path, write=True).db.close()
    with sqlite3.connect(path) as db:
        db.execute("update meta set value='0'")
    db.close()
    with pytest.raises(sqlite3.DatabaseError):
        affected.Map(path)
    path.write_bytes(b"not a database" * 100)
    with pytest.raises(sqlite3.DatabaseError):
        affected.Map(path)


def test_the_files_of_a_repository_inside_are_not_this_ones(tmp_path):
    write(tmp_path, {"test_a.py": "", "in/test_b.py": "", "other/.git/HEAD": "", "other/test_c.py": "", ".venv/test_d.py": "",
                     "sub/.git": "gitdir: x", "sub/test_e.py": "", "old-x/.git/HEAD": "", "old-x/test_f.py": "", ".gitignore": "/other/\n/old-*\n"})
    assert affected.test_files(tmp_path, nested := []) == ["test_a.py", "in/test_b.py", "sub/test_e.py"], "a submodule is part of it"
    assert nested == ["old-x", "other"]


def test_a_worktree_without_the_engine_uses_the_checkouts(tmp_path):
    write(tmp_path, {"main/engine/.venv/bin/python": "", "tree/.git": f"gitdir: {tmp_path}/main/.git/worktrees/tree\n"})
    assert affected.python_for(tmp_path / "tree") == f"{tmp_path}/main/engine/.venv/bin/python"


@traced
def test_a_test_file_that_holds_no_test_is_named(repo):
    (repo / "test_bad.py").unlink()
    write(repo, {"test_typo.py": "def tset_x():\n    assert False\n"})
    done = command(repo)
    assert "no tests ran" in done.stdout and "no test was found in test_typo.py" in done.stdout, done.stdout


def test_a_path_through_a_linked_repository_keeps_its_name(tmp_path):
    write(tmp_path, {"live/engine/src/a.py": "", "tree/b.py": ""})
    (tmp_path / "tree/engine").symlink_to(tmp_path / "live/engine")
    tree = affected.Tree(tmp_path / "tree", sys.executable)
    assert tree.relative(str(tmp_path / "live/engine/src/a.py")) == "engine/src/a.py"
    assert tree.relative(str(tmp_path / "live/other.py")) is None
    assert tree.relative(str(tmp_path / "tree/.git/HEAD")) is None


@traced
def test_a_folder_of_a_linked_repository_can_be_an_input(tmp_path):
    write(tmp_path, {"live/engine/src/a.txt": "", "r/test_a.py":
                     "import os\n\n\ndef test_list():\n    assert os.listdir('engine/src')\n"})
    (tmp_path / "r/engine").symlink_to(tmp_path / "live/engine")
    affected.record(tmp_path / "r", sys.executable, tmp_path / "map.sqlite", say=pytest.fail)
    assert picked(tmp_path / "r") == set()
    write(tmp_path, {"live/engine/src/b.txt": ""})
    assert picked(tmp_path / "r") == {"test_list"}


def test_a_trace_line_is_read_whatever_its_shape(tmp_path):
    root = str(tmp_path)
    (tmp_path / "a.txt").write_text("")
    lines = [
        f'10 openat(AT_FDCWD<{root}>, "/TESTMARK/t.py::test_x[\\"q\\" \\303\\251 \\\\\\\\]", O_RDONLY) = -1 ENOENT (No such file)',
        f'11 openat(AT_FDCWD<{root}>, "a.txt", O_RDONLY|O_CLOEXEC <unfinished ...>',
        '11 access("b.txt", R_OK) = -1 ENOENT (No such file or directory)',
        '11 vfork( <unfinished ...>',
        '12 chdir("sub") = 0',
        '12 stat("d.txt", 0x7ffd) = -1 ENOENT (No such file or directory)',
        f'11 openat(AT_FDCWD<{root}>, "out.txt", O_WRONLY|O_CREAT|O_TRUNC, 0666) = 3<{root}/out.txt>',
        f'11 openat(AT_FDCWD</>, "/oldroot{root}/c.sh", O_RDONLY) = 3</oldroot{root}/c.sh>',
        '11 openat(AT_FDCWD</repo>, "/opt/tool.py", O_RDONLY) = 3</opt/tool.py>',
        f'11 openat(AT_FDCWD<{root}>, "pkg/__pycache__/m.cpython-312.pyc", O_RDONLY) = 3<{root}/pkg/__pycache__/m.cpython-312.pyc>',
        f'11 openat(AT_FDCWD<{root}>, ".git/config", O_RDONLY) = 3<{root}/.git/config>',
        '11 openat(AT_FDCWD</>, "/clone/.git/refs/heads/x", O_RDONLY) = 3</clone/.git/refs/heads/x>',
        "11 +++ exited with 0 +++",
    ]
    name = 't.py::test_x["q" é \\\\]'
    seen = affected.read_trace(lines, affected.Tree(tmp_path, sys.executable), ("/clone/.git/",), {name: [[f"{root}/tool.py", "/opt/tool.py"]]})
    assert dict(seen) == {name: {("file", "a.txt"), ("exists", "b.txt"), ("exists", "sub/d.txt"), ("file", "c.sh"), ("file", "tool.py"), ("file", "pkg/m.py"),
                                 ("head", ".")}}


@pytest.mark.parametrize("asked, reads", [
    ('"-C", "/clone", "remote", "-v"', False), ('"-c", "a=\\"b\\"", "remote", "get-url", "origin"', False), ('"remote"', False),
    ('"remote", "show", "origin"', True), ('"remote", "-v", "update"', True), ('"-C", "remote", "log"', True), ('"rev-parse", "HEAD"', True)])
def test_asking_for_a_remote_reads_no_commit(tmp_path, asked, reads):
    """git opens the branch's commit for both; only the second command's answer depends on it."""
    def git(pid, args):
        return [f'{pid} execve("/usr/local/bin/git", ["git", {args}], 0x7ffd /* 9 vars */) = -1 ENOENT (No such file or directory)',
                f'{pid} execve("/usr/bin/git", ["git", {args}], 0x7ffd /* 9 vars */) = 0',
                f'{pid} openat(AT_FDCWD</>, "/clone/.git/refs/heads/x", O_RDONLY) = 3</clone/.git/refs/heads/x>']

    def seen(*lines):
        mark = f'10 openat(AT_FDCWD<{tmp_path}>, "/TESTMARK/t", O_RDONLY) = -1 ENOENT (No such file)'
        return affected.read_trace([mark, *lines], affected.Tree(tmp_path, sys.executable), ("/clone/.git/",), {})["t"]

    assert (("head", ".") in seen(*git(11, asked))) is reads
    # The same lines again, from a git that does read it: another process, or this one running something else.
    for pid in (11, 12):
        assert ("head", ".") in seen(*git(11, asked), *git(pid, '"log"'))
    # Only git's own data is left out: a file of the repository in a folder called `refs` stays an input.
    (tmp_path / "refs").mkdir()
    (tmp_path / "refs/gitconfig").touch()
    assert ("file", "refs/gitconfig") in seen(*git(11, asked), f'11 openat(AT_FDCWD</>, "{tmp_path}/refs/gitconfig", O_RDONLY) = 3<{tmp_path}/refs/gitconfig>')


@traced
def test_the_job_keeps_the_map_of_a_repository_inside_only_where_somebody_made_one(tmp_path):
    here = Path(affected.__file__).parent
    clone = tmp_path / "clone"
    write(clone, {f"background/{n}.py": (here / f"{n}.py").read_text() for n in ("affected", "affected_plugin")})
    write(clone, {".gitignore": "/mapped/\n/plain/\n/link\n", "test_root.py": "def test_root():\n    pass\n"})
    for inside in ("mapped", "plain"):
        write(clone / inside, {"lib.py": "N = 1\n", "test_in.py": "import lib\n\n\ndef test_in():\n    assert lib.N\n"})
    for folder in (clone, clone / "mapped", clone / "plain"):
        subprocess.run(["git", "init", "-q"], cwd=folder, check=True)
    (clone / "link").symlink_to(clone / "mapped")

    assert job(clone) == "clone: 1 recorded, 0 unrecorded, 0 left\n"
    made = affected.map_path(clone / "mapped")
    affected.record(clone / "mapped", sys.executable, made)
    write(clone, {"mapped/lib.py": "N = 2\n"})
    assert job(clone) == "clone: 0 recorded, 0 unrecorded, 0 left\nmapped: 1 recorded, 0 unrecorded, 0 left\n"
    assert not affected.map_path(clone / "plain").exists()

    # A map that cannot be read stops only its own repository; once the time is up, no other one starts.
    affected.record(clone / "plain", sys.executable, affected.map_path(clone / "plain"))
    write(clone, {"plain/lib.py": "N = 2\n", "test_root.py": "import time\n\n\ndef test_root():\n    time.sleep(2)\n"})
    assert "plain" not in job(clone, "--budget", "2")
    made.unlink()
    made.mkdir()
    said = job(clone, code=1).splitlines()
    assert said[1].startswith("mapped: not recorded: ") and said[2] == "plain: 1 recorded, 0 unrecorded, 0 left"


#: Folder: its files, what is edited (file, old, new; no old text writes the file), and the test that then breaks.
HOLES = {
    "early": ({"settings_early.py": "LIMIT = 3\n", "conftest.py": "import sys, pathlib\nsys.path.insert(0, str(pathlib.Path(__file__).parent))\nfrom settings_early import LIMIT\nimport pytest\n\n\n@pytest.fixture\ndef limit():\n    return LIMIT\n",
               "test_early.py": "def test_early(limit):\n    assert limit == 3\n"}, "settings_early.py", "3", "4"),
    "environ": ({"conftest.py": "import os\nos.environ['HOLE_MODE'] = 'a'\n",
                 "test_environ.py": "import os\n\n\ndef test_environ():\n    assert os.environ['HOLE_MODE'] == 'a'\n"}, "conftest.py", "'a'", "'b'"),
    "hook": ({"conftest.py": "import os\n", "test_hook.py": "def test_hook():\n    pass\n"},
             "conftest.py", "import os\n", "import os\n\n\ndef pytest_runtest_setup(item):\n    raise RuntimeError\n"),
    "optional": ({"mod_optional.py": "try:\n    import local_optional\nexcept ImportError:\n    local_optional = None\n",
                  "test_optional.py": "import mod_optional\n\n\ndef test_optional():\n    assert mod_optional.local_optional is None\n"}, "local_optional.py", None, "X = 1\n"),
    "findspec": ({"test_findspec.py": "from importlib.util import find_spec\n\n\ndef test_findspec():\n    assert find_spec('local_findspec') is None\n"},
                 "local_findspec.py", None, "X = 1\n"),
    "mode": ({"tool.sh": "true\n", "test_mode.py": "import os\nfrom pathlib import Path\n\n\ndef test_mode():\n    assert not os.access(Path(__file__).with_name('tool.sh'), os.X_OK)\n"},
             "tool.sh", None, "chmod"),
    "generated": ({"flag.txt": "", "conftest.py": "import os\nfrom pathlib import Path\n\n\ndef pytest_generate_tests(metafunc):\n    os.environ['HOLE_FLAG'] = str(Path(__file__).with_name('flag.txt').exists())\n",
                   "test_generated.py": "import os\n\n\ndef test_generated():\n    assert os.environ['HOLE_FLAG'] == 'True'\n"}, "flag.txt", None, "unlink"),
    "opened": ({"d/a.md": "", "test_opened.py": "import subprocess\nimport sys\nfrom pathlib import Path\n\n\ndef test_opened():\n    code = 'import os, sys; print(len(os.listdir(os.open(sys.argv[1], os.O_RDONLY))))'\n"
                "    assert subprocess.check_output([sys.executable, '-c', code, Path(__file__).with_name('d')]) == b'1\\n'\n"}, "d/b.md", None, ""),
    "folder": ({"d/x": "", "test_folder.py": "import os\nfrom pathlib import Path\n\n\ndef test_folder():\n    assert not next(os.walk(Path(__file__).with_name('d')))[1]\n"}, "d/x", None, "mkdir"),
    "link": ({"a.txt": "", "b.txt": "", "test_link.py": "import os\nfrom pathlib import Path\n\n\ndef test_link():\n    assert os.readlink(Path(__file__).with_name('ln')) == 'a.txt'\n"}, "ln", None, "link"),
    "loader": ({"mod_loader.py": "X = 1\n", "test_loader.py": "from importlib.util import find_spec\n\n\ndef test_loader():\n    assert find_spec('mod_loader').loader.get_source('mod_loader') == 'X = 1\\n'\n"},
               "mod_loader.py", "1", "2"),
    "badlink": ({"d/a.md": "", "test_badlink.py": "from pathlib import Path\n\n\ndef test_badlink():\n    assert len(list(Path(__file__).with_name('d').glob('*.md'))) == 1\n"}, "d/b.md", None, ""),
    "hooked": ({"flag.txt": "", "test_hooked.py": "import os\nfrom pathlib import Path\n\n\ndef pytest_generate_tests(metafunc):\n    os.environ['HOLE_HOOKED'] = str(Path(__file__).with_name('flag.txt').exists())\n\n\ndef test_hooked():\n    assert os.environ['HOLE_HOOKED'] == 'True'\n"},
               "flag.txt", None, "unlink"),
    "probed": ({"mod_probed.py": "", "test_probed.py": "import mod_probed\n\n\ndef test_probed():\n    assert not hasattr(mod_probed, 'fast')\n"},
               "mod_probed.py", None, "def fast():\n    pass\n"),
    "namespace": ({"ns_pkg/m.py": "", "test_namespace.py": "def test_namespace():\n    import ns_pkg.m  # noqa: F401\n"}, "ns_pkg.py", None, ""),
    "relative": ({"sub/lib/a.txt": "", "test_relative.py": "from pathlib import Path\n\nimport pytest\n\n\ndef test_relative(monkeypatch):\n    monkeypatch.chdir(Path(__file__).with_name('sub'))\n    monkeypatch.syspath_prepend('lib')\n    with pytest.raises(ImportError):\n        import opt_relative  # noqa: F401\n"},
                 "sub/lib/opt_relative.py", None, ""),
    "dangling": ({"test_dangling.py": "from pathlib import Path\n\n\ndef test_dangling():\n    assert Path(__file__).with_name('ln').is_symlink()\n"}, "ln", None, "unlink"),
    "package": ({"pk_package/__init__.py": "def (\n", "test_package.py": "import pytest\n\n\ndef test_package():\n    with pytest.raises(SyntaxError):\n        import pk_package  # noqa: F401\n"},
                "pk_package/__init__.py", "def (\n", "X = 1\n"),
    "broken": ({"mod_broken.py": "def (\n", "test_broken.py": "import pytest\n\n\ndef test_broken():\n    with pytest.raises(SyntaxError):\n        import mod_broken  # noqa: F401\n"},
               "mod_broken.py", "def (\n", "X = 1\n"),
}


@pytest.fixture(scope="module")
def holes(tmp_path_factory):
    root = tmp_path_factory.mktemp("holes") / "r"
    for folder, (files, *_) in HOLES.items():
        write(root, {f"{folder}/{name}": text for name, text in files.items()})
    (root / "link/ln").symlink_to("a.txt")
    (root / "dangling/ln").symlink_to("nowhere")
    (root / "badlink/d/loop").symlink_to("loop")
    count = affected.record(root, sys.executable, root.parent / "map.sqlite", workers=6, say=pytest.fail)
    assert count == {"recorded": len(HOLES), "unrecorded": 0, "left": 0}
    return root


@traced
@pytest.mark.parametrize("folder", HOLES)
def test_what_a_test_uses_without_running_it_counts_too(holes, tmp_path, folder):
    _, file, old, new = HOLES[folder]
    root = tmp_path / "r"
    shutil.copytree(holes, root, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(holes.parent / "map.sqlite", tmp_path)
    assert picked(root) == set()
    path = root / folder / file
    if new == "chmod":
        path.chmod(0o755)
    elif new in ("unlink", "mkdir", "link"):
        path.unlink()
        path.mkdir() if new == "mkdir" else path.symlink_to("b.txt") if new == "link" else None
    elif old is None:
        path.write_text(new)
    else:
        assert old in path.read_text()
        path.write_text(path.read_text().replace(old, new))
    done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", folder], cwd=root, capture_output=True, text=True, check=False)
    assert done.returncode, "the edit breaks its test, else this shows nothing"
    assert picked(root) == {f"test_{folder}"}


@traced
def test_after_a_time_a_test_without_a_record_runs_when_its_file_uses_or_names_what_was_written(tmp_path):
    root = tmp_path / "r"
    write(root, {"m.py": "def f():\n    return 1\n\n\ndef g():\n    return 1\n", "n.py": "def k():\n    return 1\n", "far.py": "",
                 "test_m.py": "import m\nimport pytest\n\n\ndef test_ok():\n    assert m.f()\n\n\ndef test_failed_before():\n    assert m.g() == 2\n",
                 "test_n.py": "import n\n\n\ndef test_k():\n    assert n.k() == 2\n"})
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)["recorded"] == 1
    map_ = affected.Map(tmp_path / "map.sqlite")

    def after(file, old, new):
        time.sleep(0.05)
        since = time.time()
        edit(root, file, old, new) if old else write(root, {file: new})
        chosen = affected.select(map_, affected.Tree(root, sys.executable), affected.test_files(root), since)
        return {t.split("::")[1] for t in chosen.why}, chosen.fresh, chosen.unknown

    assert after("far.py", "", "X = 1\n") == (set(), 1, 2), "counted, and never called unaffected"
    assert after("m.py", "def g():\n    return 1", "def g():\n    return 3") == ({"test_ok", "test_failed_before"}, 0, 1)
    assert after("n.py", "1", "3") == ({"test_k"}, 0, 2)
    write(root, {"p/__init__.py": "", "test_p.py": "import p\n\n\ndef test_p():\n    assert p.__name__\n"})
    assert "test_p.py" in affected.select(map_, affected.Tree(root, sys.executable), ["test_p.py"], time.time() - 5).files
    time.sleep(0.05)
    since = time.time()
    write(root, {"p/__init__.py": "X = 1\n"})
    assert "test_p.py" in affected.select(map_, affected.Tree(root, sys.executable), ["test_p.py"], since).files, "a package is named by its folder"


@traced
def test_a_damaged_map_is_started_again_by_the_next_recording(tmp_path):
    root = tmp_path / "r"
    write(root, {"test_a.py": "def test_a():\n    pass\n"})
    (tmp_path / "map.sqlite").write_text("not a database " * 100)
    assert affected.record(root, sys.executable, tmp_path / "map.sqlite", say=pytest.fail)["recorded"] == 1


@pytest.mark.parametrize(("args", "off"), [([], {}), (["--all"], {}), ([], {"PRONIS_AFFECTED_TESTS": "0"})])
def test_a_repository_without_a_map_runs_what_its_own_settings_say(tmp_path, args, off):
    root = tmp_path / "r"
    write(root, {"pyproject.toml": "[tool.pytest.ini_options]\ntestpaths = ['tests']\n", "tests/test_t.py": "def test_t():\n    pass\n",
                 ".gitignore": "/sub/\ndeep/\n",
                 "examples/test_e.py": "def test_e():\n    assert False\n", "sub/.git/HEAD": "", "sub/test_s.py": "def test_s():\n    assert False\n",
                 "tests/deep/.git": "gitdir: x", "tests/deep/test_d.py": "def test_d():\n    assert False\n"})
    env = {k: v for k, v in os.environ.items() if not k.startswith("PRONIS_")} | {"PRONIS_TEST_MAP": str(tmp_path / "none")} | off
    done = subprocess.run([sys.executable, run_tests.__file__, *args], cwd=root, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0 and done.stdout.startswith("1 passed") and "record" not in done.stdout, done.stdout
    if not args and not off:
        done = subprocess.run([sys.executable, run_tests.__file__, "--limit", "5"], cwd=root, env=env, capture_output=True, text=True, check=False)
        assert done.stdout == "No tests were run: there is no map to choose them from\n"
