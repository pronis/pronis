"""The suite's own guard (`conftest.py`): no test writes the owner's records, however late it loads the module."""

from __future__ import annotations

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

import background

HERE = Path(__file__).resolve().parent


@pytest.mark.parametrize("package, name, attribute", [
    ("", "coder", "RUNS"), ("background.", "coder", "RUNS"), ("", "coder", "USAGE"),
    ("", "runner", "JOB_RUNS"), ("background.", "runner", "JOB_RUNS"), ("background.", "talk_lookup", "ANSWERS")])
def test_a_module_loaded_during_a_test_is_redirected(package, name, attribute, tmp_path, monkeypatch):
    monkeypatch.delitem(sys.modules, package + name, raising=False)
    monkeypatch.setattr(background, name, None, raising=False)  # The import sets it; this puts it back.
    module = importlib.import_module(package + name)
    assert tmp_path in getattr(module, attribute).parents


def test_the_shared_setup_loads_none_of_them():
    code = ("import sys, pytest; assert pytest.main(['-q', '-p', 'no:cacheprovider', 'test_vault_paths.py']) == 0;"
            "from conftest import REDIRECTED; assert REDIRECTED;"
            "print([m for m in (*REDIRECTED, 'run_monitor', 'machine.doctor.doctor') if m in sys.modules])")
    done = subprocess.run([sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True, check=True)
    assert done.stdout.splitlines()[-1] == "[]"
