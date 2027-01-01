"""The suite's own guard (`conftest.py`): no test writes the owner's records, however late it loads the module."""

from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

import background
from machine.patch_on_load import patch_on_load

HERE = Path(__file__).resolve().parent


#: Every path `redirect` moves; what it replaces by a function or a plain value is asserted below.
PATHS = {
    "coder": ("RUNS", "GOALS", "GOAL_RUNS", "USAGE", "INSTALLED_PLUGINS", "PRONIS_MEMORY", "PRONIS_RESEARCH", "PAGES"),
    "runner": ("JOB_RUNS",),
    "trust": (),
    "talk_lookup": ("ANSWERS",),
}


@pytest.mark.parametrize("package, name", [(p, n) for n in PATHS for p in ("", "background.") if p or n != "talk_lookup"])
def test_a_module_loaded_during_a_test_is_redirected(package, name, tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, package + name, None)  # Puts back what is there now, nothing included.
    del sys.modules[package + name]
    if package:
        monkeypatch.setattr(background, name, None, raising=False)  # The import sets it.
    module = importlib.import_module(package + name)
    for path in PATHS[name]:
        assert tmp_path in getattr(module, path).parents, path
    match name:
        case "coder":
            assert module.SKILL_ROOTS == ()
            # Not called: with the redirect lost, that would start the owner's `claude` or reach the live context.
            assert all(f.__code__.co_filename.endswith("conftest.py") for f in (module.builtin_plugins, module.context_call))
        case "runner":
            # Not called: with the redirect lost, that would notify the owner.
            assert all(f.__code__.co_filename.endswith("conftest.py") for f in (module.NOTIFY, module.UNIT_RESULT))
        case "trust":
            assert module._with_addon_jobs is dict


def test_a_finder_added_during_a_test_outlives_it():
    class Added:
        find_spec = staticmethod(lambda *args: None)

    before = list(sys.meta_path)
    try:
        with patch_on_load({"no_such_module": lambda module: None}):
            sys.meta_path.append(Added)
        assert sys.meta_path == [*before, Added]
    finally:
        sys.meta_path.remove(Added)


def test_the_shared_setup_loads_none_of_them():
    code = ("import sys, pytest; assert pytest.main(['-q', '-p', 'no:cacheprovider', 'test_vault_paths.py']) == 0;"
            "from conftest import REDIRECTED; assert REDIRECTED;"
            "print([m for m in (*REDIRECTED, 'run_monitor', 'machine.doctor.doctor') if m in sys.modules])")
    done = subprocess.run([sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True, check=True)
    assert done.stdout.splitlines()[-1] == "[]"
