"""For a `conftest.py`: patch a module before every test without loading it.

A test's record holds every module its process loaded (`background/affected.py`). A shared setup that
imports a large module only to point it away from the owner's files makes every test beside it depend
on that module, and an edit there runs them all.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from importlib.machinery import PathFinder
from types import ModuleType

import pytest


def patch_on_load(monkeypatch: pytest.MonkeyPatch, patches: Mapping[str, Callable[[ModuleType], None]]) -> None:
    """Call `patches[name]` on each module already loaded, and on one this test loads later, as it loads."""

    class Finder:
        @staticmethod
        def find_spec(name, path=None, target=None):
            spec = PathFinder.find_spec(name, path) if name in patches else None
            if spec and spec.loader:
                load = spec.loader.exec_module

                def exec_module(module):
                    load(module)
                    patches[name](module)

                spec.loader.exec_module = exec_module
            return spec

    for name, patch in patches.items():
        if module := sys.modules.get(name):
            patch(module)
    monkeypatch.setattr(sys, "meta_path", [Finder, *sys.meta_path])
