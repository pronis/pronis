"""For a `conftest.py`: patch a module before every test without loading it.

A test's record holds every module its process loaded (`background/affected.py`). A shared setup that
imports a large module only to point it away from the owner's files makes every test beside it depend
on that module, and an edit there runs them all.
"""

from __future__ import annotations

import contextlib
import sys
from collections.abc import Callable, Iterator, Mapping
from importlib.machinery import PathFinder
from types import ModuleType


@contextlib.contextmanager
def patch_on_load(patches: Mapping[str, Callable[[ModuleType], None]]) -> Iterator[None]:
    """Call `patches[name]` on each module already loaded, and on one imported before this ends, as it loads.

    A module loaded without an import (`spec_from_file_location`, `runpy`) is not seen.
    """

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
    # The same list, not a new one: a finder a package adds during the test has to outlive it.
    finders = sys.meta_path
    finders.insert(0, Finder)
    try:
        yield
    finally:
        finders.remove(Finder)
