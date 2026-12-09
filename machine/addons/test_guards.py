"""Guard 1: core never imports an addon's engine plugin package.

Guard 3 (core boots with zero addons, every artifact unchanged) is `test_seams.py`'s
`test_zero_addons_*` tests, which run the generators against an empty catalogue."""

import ast
import functools
from pathlib import Path

import pytest

import addons

ROOT = Path(addons.__file__).resolve().parents[2]
CORE = ["EvolveJarvis/src", "hai-context/src", "hai-surface/src", "background", "machine"]
SKIP = {".venv", "node_modules", "__pycache__"}


def imported_tops(core_dirs: list[Path], exclude: Path | None = None) -> dict[str, list[Path]]:
    """Top-level package of every import in the .py files under `core_dirs`, with where it is imported."""
    found: dict[str, list[Path]] = {}
    for base in core_dirs:
        for f in base.rglob("*.py"):
            if SKIP & set(f.parts) or (exclude and f.is_relative_to(exclude)):
                continue
            try:
                tree = ast.parse(f.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
                for n in names:
                    found.setdefault(n.split(".")[0], []).append(f)
    return found


@functools.cache
def core_tops() -> dict[str, list[Path]]:
    """The real core's imports, parsed once: every addon's case reads the same walk."""
    return imported_tops([ROOT / d for d in CORE if (ROOT / d).is_dir()], ROOT / "machine/addons")


NO_ADDONS = pytest.param(None, marks=pytest.mark.skip(reason="the catalogue lists no addon yet"))


def test_the_scanner_catches_an_import(tmp_path):
    (tmp_path / "core.py").write_text("import hai_demo.plugin\nfrom os import path\n")
    (tmp_path / "rel.py").write_text("from . import hai_other\n")
    found = imported_tops([tmp_path])
    assert found == {"hai_demo": [tmp_path / "core.py"], "os": [tmp_path / "core.py"]}


def test_the_scanner_sees_the_real_core():
    found = core_tops()
    assert "json" in found and any(f.parts[-2] == "background" for f in found["json"]), "scanner read nothing"


@pytest.mark.parametrize("aid", list(addons.load_catalogue()) or [NO_ADDONS])
def test_core_imports_no_package_of_addon(aid):
    cat = addons.load_catalogue()
    m = addons.load_manifest(aid, addons.addon_dir(cat[aid], addons.repos_root()))
    if m is None:
        pytest.skip(f"{aid} is not checked out here")
    found = core_tops()
    for pkg in {p.split(".")[0] for p in m["engine"]["plugins"]}:
        assert pkg not in found, f"core imports {pkg} (addon {aid}): {found[pkg][0]}"
