"""The pytest side of `affected.py`: keep only the chosen tests, and record what each one uses.

Loaded with `-p affected_plugin`, told what to do by its environment:

- `AFFECTED_PLAN`: a JSON file. `only` names the tests to keep, `skip` those to leave out, `first`
  the order to run them in. A test the plan does not know runs.
- `AFFECTED_OUT`: record. Every module loaded and every search for one is seen through `sys.monitoring`
  (Python 3.12), and an open of `/TESTMARK/<test>`, a path that never exists, tells the trace which test is running.
- `AFFECTED_NAMES`: write the names of all collected tests there, and the files read to their end.
- `AFFECTED_FAILED`: write the names of the tests that failed there, one a line.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
from pathlib import Path

import pytest

PLAN = json.loads(Path(os.environ["AFFECTED_PLAN"]).read_text()) if os.environ.get("AFFECTED_PLAN") else {}
OUT = os.environ.get("AFFECTED_OUT")
NAMES = os.environ.get("AFFECTED_NAMES")
FAILED = os.environ.get("AFFECTED_FAILED")
#: Pytest runs started by a test are not this one.
for _key in ("AFFECTED_PLAN", "AFFECTED_OUT", "AFFECTED_NAMES"):
    os.environ.pop(_key, None) if OUT or NAMES else None

#: Standard library files that read a file or folder for their caller.
STDLIB_READERS = re.compile(r"/(os|glob|fnmatch)\.py$|/pathlib(\.py|/\w+\.py)$|^<frozen os>$")

_names: list[str] = []
_read: list[str] = []
_all_seen = False
_failed: dict[str, None] = {}


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config, items):
    global _all_seen
    _all_seen = True
    _names.extend(item.nodeid for item in items)
    if not PLAN:
        return
    only, skip = PLAN.get("only"), set(PLAN.get("skip", ()))
    keep = [i for i in items if (i.nodeid in only if only is not None else i.nodeid not in skip)]
    order = {name: at for at, name in enumerate(PLAN.get("first", ()))}
    keep.sort(key=lambda item: order.get(item.nodeid, -1))
    config.hook.pytest_deselected(items=[i for i in items if i not in set(keep)])
    items[:] = keep


def pytest_collectreport(report):
    if report.passed:
        _read.append(report.nodeid)


def pytest_runtest_logreport(report):
    if report.failed:
        _failed[report.nodeid] = None


def pytest_sessionfinish(session):
    # Under pytest-xdist only the controller sees every failure.
    if FAILED and not hasattr(session.config, "workerinput"):
        Path(FAILED).write_text("".join(f"{name}\n" for name in _failed))
    if NAMES:
        with open(NAMES, "w") as f:
            json.dump({"names": _names, "read": _read if _all_seen else []}, f)


class Recorder:
    """What each test imported, listed and read inside this process.

    `""` is what belongs to no single test, `*` pytest itself looking for the tests.
    """

    TOOL = 4

    def __init__(self) -> None:
        self.test = "*"
        self.hooked = False
        self.paths: dict[str, set] = {}
        self.binds: dict[str, list] = {}
        self.tests: dict[str, dict] = {}
        self.uses: dict[str, list[str]] = {}
        self.importing: list[str] = []
        self.wanted: dict[str, dict[str, set[str]]] = {}
        self.ours: dict[str, bool] = {}
        self.pid = os.getpid()
        events = sys.monitoring.events
        sys.monitoring.use_tool_id(self.TOOL, "affected")
        sys.monitoring.register_callback(self.TOOL, events.PY_START, self.started)
        sys.monitoring.register_callback(self.TOOL, events.PY_RETURN, self.returned)
        sys.monitoring.set_events(self.TOOL, events.PY_START)
        sys.addaudithook(self.audit)
        # A plugin of the repository that pytest's own settings name is loaded before this one.
        loaded = [f for m in list(sys.modules.values()) if isinstance(f := getattr(m, "__file__", None), str) and self.is_ours(f)]
        self.paths[""] = {("file", os.path.realpath(f)) for f in loaded}
        self.hooked = bool(loaded)
        self.enter("*")

    def enter(self, test: str) -> None:
        """From here on, what happens belongs to `test`."""
        self.test = test
        with contextlib.suppress(OSError, ValueError):
            os.close(os.open("/TESTMARK/" + test, os.O_RDONLY))

    def is_ours(self, filename: str) -> bool:
        """Whether a source file can belong to the repository; `affected.py` decides the rest."""
        if filename not in self.ours:
            self.ours[filename] = not (filename.startswith(("<", sys.base_prefix + "/")) or "/site-packages/" in filename
                                       or filename == __file__)
        return self.ours[filename]

    def started(self, code, _offset):
        if code.co_name == "_find_spec" and code.co_filename.startswith("<frozen importlib"):
            # A module looked for: one that is missing now, or found further down the path, could be there later.
            asked = sys._getframe(1).f_locals
            places = self.wanted.setdefault(self.test, {}).setdefault(asked["name"], set())
            path = [p for p in asked["path"] or sys.path if isinstance(p, str)]
            places.update(p for p in path if os.path.isabs(p))
            with contextlib.suppress(OSError):  # The current folder may be gone.
                places.update(os.path.abspath(p) for p in path if not os.path.isabs(p))
            return None
        if self.is_ours(code.co_filename):
            if code.co_name == "<module>":
                # An import stays for every later test of this process, so it belongs to all of them.
                self.importing.append(self.test)
                self.enter("")
                sys.monitoring.set_local_events(self.TOOL, code, sys.monitoring.events.PY_RETURN)
                self.paths.setdefault("", set()).add(("file", os.path.realpath(code.co_filename)))
                return None
            # A hook of the repository ran while pytest looked for the tests.
            self.hooked |= self.test == "*" and (code.co_name.startswith("pytest_") or code.co_filename.endswith("/conftest.py"))
        return sys.monitoring.DISABLE

    def returned(self, code, _offset, _value):
        if code.co_name == "<module>" and self.importing:
            self.enter(self.importing.pop())

    def audit(self, event, args):
        if event == "subprocess.Popen" and isinstance(args[1], (list, tuple)):
            argv = [os.fsdecode(a) if isinstance(a, (str, bytes, os.PathLike)) else "" for a in args[1]]
            for flag, source, target in zip(argv, argv[1:], argv[2:]):
                if flag in ("--bind", "--ro-bind", "--bind-try", "--ro-bind-try", "--dev-bind") and source != target:
                    self.binds.setdefault(self.test, []).append([source, target])
        elif event in ("open", "os.listdir", "os.scandir"):
            path = args[0]
            if isinstance(path, bytes):
                path = os.fsdecode(path)
            if event == "open":
                if not isinstance(path, str) or not path.endswith(".py") or args[2] & (os.O_WRONLY | os.O_TRUNC):
                    return
            elif isinstance(path, int):
                path = os.readlink(f"/proc/self/fd/{path}")
            if self.asked_by_the_test():
                self.paths.setdefault(self.test, set()).add(
                    ("file" if event == "open" else "list", os.path.abspath(path or ".")))

    @staticmethod
    def asked_by_the_test() -> bool:
        """False for the import system and pytest itself, which read every module and folder they pass."""
        frame = sys._getframe(2)
        while frame:
            name = frame.f_code.co_filename
            if name.startswith("<frozen importlib"):
                # A loader also reads a file for whoever asks (`pkgutil.get_data`, `get_source`).
                if frame.f_code.co_name in ("get_code", "_fill_cache", "_find_spec"):
                    return False
            elif not STDLIB_READERS.search(name):
                return "/_pytest/" not in name
            frame = frame.f_back
        return True

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_protocol(self, item):
        self.importing.clear()
        named = getattr(getattr(item, "module", None), "USES_WHEN_NOT_TRACED", ())
        self.uses[item.nodeid] = list(named) if isinstance(named, (list, tuple)) else []
        self.enter(item.nodeid)
        yield

    @pytest.hookimpl(hookwrapper=True)
    def pytest_fixture_setup(self, fixturedef):
        if fixturedef.scope == "function":
            yield
            return
        # Set up once, during the first test that asks, and used by the others.
        test = self.test
        self.enter("")
        yield
        self.enter(test)

    def pytest_runtest_logreport(self, report):
        entry = self.tests.setdefault(report.nodeid, {"passed": True, "failed": False, "traced": False, "seconds": 0.0})
        entry["seconds"] += report.duration
        entry["passed"] &= report.passed
        entry["failed"] |= report.failed
        # `USES_WHEN_NOT_TRACED` counts only for a test skipped because of the trace, and whose reason says so.
        entry["traced"] |= report.skipped and isinstance(report.longrepr, tuple) and bool(re.search(r"\bs?traced?\b", report.longrepr[2]))

    def looked_for(self) -> None:
        """Every place a module of the repository, or one that is nowhere, was looked for."""
        for test, names in self.wanted.items():
            for name, folders in names.items():
                module = sys.modules.get(name)
                # A folder without `__init__.py` is a package too, and a module of its name beside it would win.
                file = getattr(module, "__file__", None) or next(iter(getattr(module, "__path__", ())), None)
                if module is not None and not (isinstance(file, str) and self.is_ours(file)):
                    continue
                places = [os.path.join(f, name.rpartition(".")[2]) for f in folders]
                # One that is there and still did not load (a syntax error) counts by its content.
                source = "exists" if module else "file"
                self.paths.setdefault("" if module else test, set()).update(x for p in places
                    for x in (("exists", p), (source, p + ".py"), (source, p + "/__init__.py")))

    def pytest_unconfigure(self):
        self.looked_for()
        sys.monitoring.set_events(self.TOOL, 0)
        sys.monitoring.free_tool_id(self.TOOL)
        if os.getpid() == self.pid:
            with open(OUT, "w") as f:
                json.dump({"tests": self.tests, "names": _names, "binds": self.binds, "uses": self.uses,
                           "hooked": self.hooked,
                           "paths": {k: sorted(v) for k, v in self.paths.items()}}, f)


#: Started as pytest loads this file, before any conftest.py: what those import counts too.
RECORDER = Recorder() if OUT else None


def pytest_configure(config):
    if RECORDER:
        config.pluginmanager.register(RECORDER, "affected-recorder")
