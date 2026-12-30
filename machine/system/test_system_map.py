"""SYSTEM.md is only a map if every cell still points at something real."""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePath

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
    lane = c.repo
    if lane in lanes:
        assert c.port == lanes[lane], f"{c.repo}: SYSTEM.md says {c.port}, RULES.md says {lanes[lane]}"
        return
    # Not a port RULES.md fixes (the engine's own) — then a boot unit must serve it.
    # A unit that moved into a catalogue addon (Messages' tuwunel) still serves its port.
    import sys
    sys.path.insert(0, str(sm.REPO / "machine" / "addons"))
    import addons
    homes = [UNITS] + [addons.addon_dir(r, sm.REPO) / "units" for r in addons.load_catalogue().values()]
    health = " ".join(p.read_text() for h in homes for p in h.glob("*.service"))
    assert re.search(rf"127\.0\.0\.1:{c.port}\b", health), f"{c.repo}: port {c.port} in no boot unit"


def test_rules_ports_are_all_claimed_by_a_component():
    claimed = {c.port for c in COMPONENTS}
    assert set(sm.rules_ports().values()) <= claimed, "RULES.md fixes a port SYSTEM.md never lists"


def test_every_port_in_the_rules_bullet_is_parsed_out_of_it():
    """The check above is only worth as much as the parse feeding it.

    Read one physical line at a time, the bullet gave two of its four ports and
    named the first lane `orts` off the tail of "Ports" — so three ports were
    compared against nothing and every test involving them passed by not running.
    A prose bullet rewraps whenever someone edits it, which makes that silent and
    repeatable, so the parse is asserted to be complete rather than merely non-empty.
    """
    bullet = sm.ports_bullet()
    written = {int(port) for port in re.findall(r"`:(\d+)`", bullet)}
    assert written, "the ports bullet names no `:NNNN` port at all"
    assert set(sm.rules_ports().values()) == written, (
        f"the bullet writes {sorted(written)} but the parse yields "
        f"{sorted(sm.rules_ports().values())}"
    )
    assert all(lane.isalpha() for lane in sm.rules_ports()), (
        f"a lane name is not a word: {sorted(sm.rules_ports())}"
    )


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
    template = sm.REPO / sm.ARCHITECTURE_TEMPLATE_REL
    assert template.is_file()
    assert "docs/ARCHITECTURE.template.md" in sm.SYSTEM_MD.read_text()
    assert "## How it enters OpenJarvis" in template.read_text()


def test_the_template_is_not_itself_harvested_as_a_page():
    """The blank shape must not sit at the path `index` reads as a real answer."""
    harvested = set(sm.architecture_docs().values())
    # `not in` is true of an empty set: assert the population before subsetting it,
    # or a run that harvests nothing reports a pass it never made.
    assert harvested, "architecture_docs() found no page at all"
    assert sm.ARCHITECTURE_TEMPLATE_REL != sm.ARCHITECTURE_REL
    assert (sm.REPO / sm.ARCHITECTURE_TEMPLATE_REL) not in harvested


def test_every_component_has_a_filled_in_architecture_page():
    """SYSTEM.md step 1 sends the reader to this file in every repo; it must be there.

    Nothing else fails when one is missing — `architecture_docs()` skips silently —
    so the gate is the only thing standing between the map and a dead link.
    """
    docs = sm.architecture_docs()
    roots = [r for r in dict.fromkeys(c.root for c in sm.components()) if r not in sm.PUBLIC_REPOS]
    # Same reason: `missing` is empty when `roots` is, and the loop below never runs.
    assert roots, "SYSTEM.md parsed to no component root outside the public fork"
    missing = [r for r in roots if r not in docs]
    assert not missing, f"no docs/ARCHITECTURE.md in: {', '.join(missing)}"
    for root, doc in docs.items():
        text = doc.read_text()
        # The template's placeholders are prose in angle brackets; short tokens
        # like `<repo>` or `<ref|date>` are legitimate in a command or a path.
        left = re.findall(r"<[^>\n]*\s[^>\n]*>", text)
        assert not left, f"{root}: unfilled template placeholder {left[0]}"
        for heading in ("## What it owns", "## Contract", "## How it enters OpenJarvis"):
            assert heading in text, f"{root}: {doc.name} has no '{heading}'"


def _module_paths(root: str, doc):
    """Every repo path the page's Modules table names, as (row text, absolute path).

    A row may list siblings after its first path — `src/pkg/a.py`, `b.py`, `c.py` —
    so a bare name resolves against the directory of the last full path in that row.
    A row whose only token is a bare name is naming a file at the repo root.
    """
    base_dir = sm.repo_path(root)
    out, in_modules = [], False
    for line in doc.read_text().splitlines():
        if line.startswith("## "):
            in_modules = line.strip() == "## Modules"
            continue
        if not in_modules or not line.startswith("| `"):
            continue
        cell = line.strip().strip("|").split("|")[0]
        # Per row, as the docstring says: a row that names only a bare file is
        # naming one at the repo root, not a sibling of whatever the row above
        # happened to end on.
        parent = None
        for token in re.findall(r"`([^`]+)`", cell):
            token = token.strip()
            if "/" in token:
                parent = PurePath(token).parent
                out.append((token, base_dir / token))
            else:
                out.append((token, base_dir / (parent / token if parent else token)))
    return out


def test_every_module_an_architecture_page_names_exists():
    """Reference that lags the code is worse than none — a Modules row is a claim.

    The population guard is the point: if the table shape changes and the row regex
    stops matching, this must fail rather than pass over nothing.
    """
    named = [(root, token, path)
             for root, doc in sorted(sm.architecture_docs().items())
             for token, path in _module_paths(root, doc)]
    assert len(named) > 100, f"only {len(named)} module rows parsed across the pages — table shape changed?"
    gone = [f"{root}: {token}" for root, token, path in named if not path.exists()]
    assert not gone, "Modules rows naming what is no longer there: " + ", ".join(gone[:5])


def test_doc_paths_cover_the_sidecars_and_skip_what_is_not_pronis():
    paths = sm.doc_paths()
    assert len(paths) > 100, f"only {len(paths)} docs found — walk broken?"
    rels = {p.relative_to(sm.GITHUB) for p in paths}
    assert Path("SYSTEM.md") in rels and Path("DECISIONS.md") in rels
    voice = Path("voice")
    assert voice / "docs/ARCHITECTURE.md" in rels
    tops = {r.parts[0] for r in rels}
    assert not tops & {"EvolveJarvis", "engine", "memoryfield"}, "upstream or memoryfield pages indexed"
    assert not any(part.startswith(".") for r in rels for part in r.parts), "a hidden tree was walked"


def test_index_answers_from_the_docs_and_carries_the_repo(tmp_path):
    store = KnowledgeStore(str(tmp_path / "knowledge.db"))
    page = sm.REPO / "voice" / sm.ARCHITECTURE_REL
    try:
        assert sm.index(store, paths=[sm.SYSTEM_MD, page]) > 1
        assert store.distinct_sources() == [sm.DOCS_SOURCE]
        hits = store.retrieve("how it enters OpenJarvis", top_k=5, source=sm.DOCS_SOURCE)
        assert hits, "the docs must answer a 'how do I change X' query about the system"
        repos = {r[0] for r in store._conn.execute(
            "select json_extract(metadata, '$.repo') from knowledge_chunks")}
        assert repos == {"pronis", "voice"}
    finally:
        store.close()


def test_reindexing_rewrites_only_what_changed_and_drops_what_is_gone(tmp_path):
    """The page on disk is the truth, so a stale row is a wrong answer, not extra recall."""
    docs = tmp_path / "docs"
    docs.mkdir()
    a, b = docs / "a.md", docs / "b.md"
    a.write_text("# A\n\nalpha text")
    b.write_text("# B\n\nbeta text")
    store = KnowledgeStore(str(tmp_path / "knowledge.db"))
    old = sm.GITHUB
    sm.GITHUB = tmp_path
    try:
        # A row from the per-section index this replaced, and an upload that is not ours.
        store.store("old section", source="system:hai-os")
        store.store("a transcript", source="upload")
        assert sm.index(store, paths=[a, b]) > 0
        assert sm.index(store, paths=[a, b]) == 0, "an unchanged doc was rewritten"
        a.write_text("# A\n\nalpha changed")
        assert sm.index(store, paths=[a]) > 0
        assert sorted(store.distinct_sources()) == [sm.DOCS_SOURCE, "upload"]
        rows = store._conn.execute(
            "select distinct title from knowledge_chunks where source = ?", (sm.DOCS_SOURCE,)).fetchall()
        assert [tuple(r) for r in rows] == [(f"{tmp_path.name}/docs/a.md",)], "b.md is gone from disk but kept its rows"
        assert store.retrieve("changed", source=sm.DOCS_SOURCE), "the edit did not land"
    finally:
        sm.GITHUB = old
        store.close()


def test_html_docs_are_indexed_as_text_not_markup(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    page = docs / "page.html"
    page.write_text(
        "<html><head><title>Handbook</title><meta name=x content=HEADMETA><style>.a{color:STYLEMARK}</style></head>"
        "<body><script>var x='SCRIPTMARK';</script><svg><text>SVGMARK</text></svg>"
        "<h2>Wiring section</h2><p>The zebra gateway listens quietly.</p></body></html>")
    store = KnowledgeStore(str(tmp_path / "knowledge.db"))
    old = sm.GITHUB
    sm.GITHUB = tmp_path
    try:
        assert sm.index(store, paths=[page]) > 0
        # The chunker lifts a `## ` heading out of the body into the row's `section` metadata.
        rows = store._conn.execute(
            "select content, json_extract(metadata, '$.section') from knowledge_chunks").fetchall()
        text = "\n".join(r[0] for r in rows)
        assert "The zebra gateway listens quietly." in text
        assert "Wiring section" in {r[1] for r in rows}
        for marker in ("SCRIPTMARK", "STYLEMARK", "SVGMARK", "HEADMETA", "<p>"):
            assert marker not in text, marker
    finally:
        sm.GITHUB = old
        store.close()


def test_html_outside_a_docs_dir_is_not_a_doc(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ok.html").write_text("<p>ok</p>")
    (tmp_path / "cockpit").mkdir()
    (tmp_path / "cockpit" / "index.html").write_text("<p>shell</p>")
    assert [p.name for p in sm.doc_paths(tmp_path)] == ["ok.html"]


def test_a_worktree_root_walks_each_linked_sidecar_once_under_its_own_name(tmp_path):
    # A worktree links each sidecar to its live checkout, and copies an old-name alias as a relative link.
    live, wt = tmp_path / "live", tmp_path / "wt"
    (live / "voice" / "docs").mkdir(parents=True)
    (live / "voice" / "docs" / "ARCH.md").write_text("# a")
    wt.mkdir()
    (wt / "README.md").write_text("# r")
    (wt / "voice").symlink_to(live / "voice")
    (wt / "old-voice").symlink_to("voice")
    assert sorted(p.relative_to(wt).as_posix() for p in sm.doc_paths(wt)) == ["README.md", "voice/docs/ARCH.md"]


def test_real_html_docs_include_the_handbook_and_no_app_shell():
    rels = {p.relative_to(sm.GITHUB).as_posix() for p in sm.doc_paths() if p.suffix == ".html"}
    assert rels, "no html doc found"
    assert "docs/pronis.html" in rels
    shells = {"surface/cockpit/index.html", "surface/avatar/index.html",
              "surface/avatar/rive/index.html", "texting/src/texting/cinny_start.html"}
    assert not rels & shells and not any(r.startswith("memoryfield") for r in rels)
