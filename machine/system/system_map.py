"""SYSTEM.md as data: the component table, its size lint, and the KnowledgeStore index.

`SYSTEM.md` is the one map — this module parses that page rather than keeping a
second table beside it, so a component can never be listed in one and missing
from the other. The size lint is the shape hai-research's `vetter.size_violation`
already fixed (chars/4 against a named budget); it is copied, not imported,
because RULES.md limits this repo's python to stdlib + openjarvis + pytest.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

REPO = Path(__file__).resolve().parents[2]
# Everything the map names lives under `GITHUB` — which since 2026-09-08 is hai-os
# itself, not its parent: the sidecar repos were moved inside it so the whole
# composition is one directory and one Syncthing folder, each keeping its own
# `.git`. hai-os is the one component that is the root rather than a child of it,
# which is what `repo_path` exists to say.
GITHUB = REPO
SYSTEM_MD = REPO / "SYSTEM.md"
RULES_MD = REPO / "RULES.md"
ARCHITECTURE_REL = Path("docs/ARCHITECTURE.md")
# The blank shape every component fills in. It sits beside the filled pages under a
# name `ARCHITECTURE_REL` cannot match, because `architecture_docs()` harvests that
# path verbatim: while the template held it, `index` wrote the placeholder text into
# the KnowledgeStore as hai-os's own answer to "how do I change this".
ARCHITECTURE_TEMPLATE_REL = Path("docs/ARCHITECTURE.template.md")
# The engine fork is a public repo: nothing describing HAI OS itself may live in
# it (RULES.md, "Progress trail"), so it is the one component with no page here.
PUBLIC_REPOS = frozenset({"EvolveJarvis"})
PAGE_TOKEN_BUDGET = 1500
# The v0.3 prototype's ports (RULES.md) — a live component naming one is a bug.
PROTOTYPE_PORTS = {18789, 3001, 3002}


def repo_path(name: str) -> Path:
    """Where a repo named in SYSTEM.md actually sits on disk.

    Every sidecar is a directory inside hai-os; hai-os is that directory. Joining
    blindly would give `hai-os/hai-os` for the composition root itself.
    """
    head, _, rest = name.partition("/")
    base = GITHUB if head == GITHUB.name else GITHUB / head
    return base / rest if rest else base


_CELL_CODE = re.compile(r"`([^`]+)`")
# One comma-separated item of the ports bullet: the lane is its first lowercase
# word, the port the first `:NNNN` after it. Anchoring on the item rather than on
# the whole line is what keeps "Ports for new services:" from being read as a lane.
_RULES_PORTS = re.compile(r"([a-z]+)[^`]*`:(\d+)`")


def approx_tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


def size_violation(raw: str, *, budget: int, label: str) -> str | None:
    """``None`` within budget, else the exact overage — never a bare bool."""
    used = approx_tokens(raw)
    if used <= budget:
        return None
    return f"{label} is ~{used} tokens, budget {budget} (over by {used - budget})"


@dataclass(frozen=True)
class Component:
    repo: str  # the table's repo cell, e.g. "hai-senses" or "hai-os/background"
    port: int | None
    contract: str
    entry: str
    decisions: str

    @property
    def root(self) -> str:
        """The git repo the component lives in — its provenance and its gate."""
        return self.repo.split("/", 1)[0]

    @property
    def path(self) -> Path:
        return repo_path(self.repo)

    @property
    def gate(self) -> Path:
        return repo_path(self.root) / ".conductor-check"


def components(page: Path = SYSTEM_MD) -> list[Component]:
    """Every row of SYSTEM.md's one table, in page order."""
    out: list[Component] = []
    for line in page.read_text().splitlines():
        if not line.startswith("| `"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 5:
            raise ValueError(f"SYSTEM.md row has {len(cells)} cells, expected 5: {line}")
        repo = _CELL_CODE.findall(cells[0])[0]
        port = int(cells[1]) if cells[1].isdigit() else None
        out.append(Component(repo, port, cells[2], cells[3], cells[4]))
    if not out:
        raise ValueError(f"no component rows found in {page}")
    return out


def ports_bullet(rules: Path = RULES_MD) -> str:
    """The whole 'Ports for new services' bullet, wrapped lines joined.

    It has to be joined before it is read. Taken one physical line at a time this
    found two of the four ports and named the first lane `orts`, off the tail of
    "Ports" — and because the lane names are what every check looks up, three of
    the four ports were then compared against nothing at all and their tests passed
    by not running. A prose bullet rewraps whenever someone edits it, so reading a
    line of one is never safe.
    """
    lines = rules.read_text().splitlines()
    for index, line in enumerate(lines):
        if not line.lstrip("- ").startswith("Ports for new services"):
            continue
        bullet = [line]
        for following in lines[index + 1 :]:
            # A continuation is indented and starts no new bullet; a blank line or a
            # new item ends this one.
            if not following.strip() or following.lstrip().startswith(("-", "*")):
                break
            bullet.append(following.strip())
        return " ".join(bullet)
    raise ValueError("RULES.md names no 'Ports for new services' line")


def rules_ports(rules: Path = RULES_MD) -> dict[str, int]:
    """The port RULES.md assigns each lane — the only authority on the numbers."""
    _, _, listed = ports_bullet(rules).partition(":")
    found = {}
    for item in listed.split(","):
        match = _RULES_PORTS.search(item)
        if match:
            found[match.group(1)] = int(match.group(2))
    if not found:
        raise ValueError("RULES.md's ports bullet names no lane")
    return found


def provenance(repo_root: str) -> str:
    return f"system:{repo_root}"


def architecture_docs() -> dict[str, Path]:
    """Every filled-in ARCHITECTURE.md, by the repo that owns it."""
    found: dict[str, Path] = {}
    for root in dict.fromkeys(c.root for c in components()):
        doc = repo_path(root) / ARCHITECTURE_REL
        if doc.is_file():
            found[root] = doc
    return found


def _sections(text: str) -> list[tuple[str, str]]:
    """(title, body) per `##` section, with everything above the first one first."""
    parts: list[tuple[str, str]] = []
    title, buf = "", []
    for line in text.splitlines():
        if line.startswith("## "):
            if buf:
                parts.append((title, "\n".join(buf).strip()))
            title, buf = line[3:].strip(), [line]
        else:
            buf.append(line)
    if buf:
        parts.append((title, "\n".join(buf).strip()))
    return [(t, b) for t, b in parts if b]


def index(store: Any, *, docs: Iterable[tuple[str, Path]] | None = None) -> list[str]:
    """Put SYSTEM.md and every ARCHITECTURE.md into the KnowledgeStore, one row per section.

    Re-indexing replaces a source rather than appending to it: the page on disk
    is the truth, so a stale row is a wrong answer, not extra recall.
    """
    pairs = list(docs) if docs is not None else [("hai-os", SYSTEM_MD), *architecture_docs().items()]
    for source in dict.fromkeys(provenance(root) for root, _ in pairs):
        store.delete_by_source(source)
    ids: list[str] = []
    for root, path in pairs:
        text = path.read_text()
        rel = path.relative_to(GITHUB.parent)
        for i, (title, body) in enumerate(_sections(text)):
            ids.append(
                store.store(
                    body,
                    source=provenance(root),
                    source_id=hashlib.sha1(f"{rel}\n{title}".encode()).hexdigest()[:16],
                    doc_type="system",
                    title=f"{rel}{' — ' + title if title else ''}",
                    url=f"file://{path}",
                    chunk_index=i,
                    metadata={"repo": root, "doc": str(rel)},
                )
            )
    return ids


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("check", "index"))
    parser.add_argument("--db", default="", help="KnowledgeStore path (default: OpenJarvis's own)")
    args = parser.parse_args(argv)

    over = size_violation(SYSTEM_MD.read_text(), budget=PAGE_TOKEN_BUDGET, label="SYSTEM.md")
    if over:
        print(f"FAIL: {over}")
        return 1
    if args.command == "check":
        for c in components():
            print(f"{c.repo:22} {c.port or '--':>6}  {c.gate.relative_to(GITHUB.parent)}")
        return 0

    from openjarvis.connectors.store import KnowledgeStore

    store = KnowledgeStore(args.db)
    try:
        ids = index(store)
    finally:
        store.close()
    print(f"indexed {len(ids)} sections under system:<repo>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
