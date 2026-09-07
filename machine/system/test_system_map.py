"""SYSTEM.md is only a map if every cell still points at something real."""

from __future__ import annotations

import os
import re

import pytest
from openjarvis.connectors.store import KnowledgeStore

import system_map as sm

COMPONENTS = sm.components()
UNITS = sm.REPO / "machine" / "boot" / "units"


def test_the_page_fits_its_stated_budget():
    page = sm.SYSTEM_MD.read_text()
    assert sm.size_violation(page, budget=sm.PAGE_TOKEN_BUDGET, label="SYSTEM.md") is None
    assert f"{sm.PAGE_TOKEN_BUDGET} tokens" in page, "the page must state the budget it is held to"


def test_the_budget_lint_names_the_overage():
    over = sm.size_violation("x" * 4 * (sm.PAGE_TOKEN_BUDGET + 10), budget=sm.PAGE_TOKEN_BUDGET, label="p")
    assert over is not None and "over by 10" in over


@pytest.mark.parametrize("c", COMPONENTS, ids=lambda c: c.repo)
def test_every_repo_path_named_exists(c):
    assert c.path.is_dir(), f"{c.repo} names {c.path}, which does not exist"


@pytest.mark.parametrize("c", COMPONENTS, ids=lambda c: c.repo)
def test_every_gate_command_exists_and_is_executable(c):
    assert c.gate.is_file(), f"{c.repo}: no gate at {c.gate}"
    assert os.access(c.gate, os.X_OK), f"{c.repo}: gate {c.gate} is not executable"


@pytest.mark.parametrize("c", [c for c in COMPONENTS if c.port], ids=lambda c: c.repo)
def test_every_port_matches_rules_or_a_boot_unit(c):
    assert c.port not in sm.PROTOTYPE_PORTS, f"{c.repo} claims the v0.3 prototype's port {c.port}"
    lanes = sm.rules_ports()
    lane = c.repo.removeprefix("hai-")
    if lane in lanes:
        assert c.port == lanes[lane], f"{c.repo}: SYSTEM.md says {c.port}, RULES.md says {lanes[lane]}"
        return
    # Not a port RULES.md fixes (the engine's own) — then a boot unit must serve it.
    health = " ".join(p.read_text() for p in UNITS.glob("*.service"))
    assert re.search(rf"127\.0\.0\.1:{c.port}\b", health), f"{c.repo}: port {c.port} in no boot unit"


def test_rules_ports_are_all_claimed_by_a_component():
    claimed = {c.port for c in COMPONENTS}
    assert set(sm.rules_ports().values()) <= claimed, "RULES.md fixes a port SYSTEM.md never lists"


_FILE_ATTRIBUTION = re.compile(r"\(`([\w./-]+\.\w+)`\)")
_BRACKET_KEY = re.compile(r"`(\[[^`]+?\])")


@pytest.mark.parametrize("c", COMPONENTS, ids=lambda c: c.repo)
def test_a_file_the_map_says_writes_a_key_actually_writes_it(c):
    """A row's entry cell can name a file in parens as the one that does the
    wiring — if it also names a bracketed config key, that file must contain it."""
    file_match = _FILE_ATTRIBUTION.search(c.entry)
    if not file_match:
        pytest.skip(f"{c.repo}: entry names no file")
    keys = _BRACKET_KEY.findall(c.entry)
    assert keys, f"{c.repo}: entry attributes {file_match.group(1)} but names no config key"
    target = c.path / file_match.group(1)
    assert target.is_file(), f"{c.repo}: entry names {target}, which does not exist"
    text = target.read_text()
    for key in keys:
        assert key in text, f"{c.repo}: {target.relative_to(sm.GITHUB)} never writes {key}"


def test_the_architecture_template_is_where_the_page_says():
    template = sm.REPO / sm.ARCHITECTURE_REL
    assert template.is_file()
    assert "hai-os/docs/ARCHITECTURE.md" in sm.SYSTEM_MD.read_text()
    assert "## How it enters OpenJarvis" in template.read_text()


def test_index_writes_every_page_under_its_own_provenance(tmp_path):
    store = KnowledgeStore(str(tmp_path / "knowledge.db"))
    try:
        ids = sm.index(store)
        assert ids
        sources = set(store.distinct_sources())
        assert sm.provenance("hai-os") in sources
        for root in sm.architecture_docs():
            assert sm.provenance(root) in sources
        assert all(s.startswith("system:") for s in sources)

        hits = store.retrieve("how it enters OpenJarvis", top_k=5, source=sm.provenance("hai-os"))
        assert hits, "the map must answer a 'how do I change X' query about itself"

        # Re-indexing replaces: a section dropped from disk leaves the index too.
        template = sm.REPO / sm.ARCHITECTURE_REL
        sm.index(store, docs=[("hai-os", template)])
        assert store.count() == len(sm._sections(template.read_text()))
    finally:
        store.close()


def test_index_of_a_single_doc_carries_the_repo_that_owns_it(tmp_path):
    store = KnowledgeStore(str(tmp_path / "knowledge.db"))
    try:
        sm.index(store, docs=[("hai-os", sm.REPO / sm.ARCHITECTURE_REL)])
        assert set(store.distinct_sources()) == {sm.provenance("hai-os")}
        assert store.count() > 1, "a multi-section page indexes section by section"
    finally:
        store.close()
