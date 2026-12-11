"""The stdlib copy in `machine/pronis_env.py` is the engine's `env()` and `home()`, line for line.

The old `HAI_X` readers are gone; `test_no_old_hai_names.py` fails on any file that still says `hai`.
"""

from __future__ import annotations

import inspect

import pytest


def test_the_copy_is_the_engines_function():
    from machine.pronis_env import env as copy
    from machine.pronis_env import home as copy_home

    pronis = pytest.importorskip("openjarvis.core.pronis")
    assert inspect.getsource(copy) == inspect.getsource(pronis.env)
    assert inspect.getsource(copy_home) == inspect.getsource(pronis.home)
