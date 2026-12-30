"""SYSTEM.md as data: the component table, its size lint, and the KnowledgeStore index.

`SYSTEM.md` is the one map — this module parses that page rather than keeping a
second table beside it, so a component can never be listed in one and missing
from the other. The size lint is the shape research's `vetter.size_violation`
already fixed (chars/4 against a named budget); it is copied, not imported,
because RULES.md limits this repo's python to stdlib + openjarvis + pytest.
"""

from __future__ import annotations

import argparse
import html.parser
import math
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

REPO = Path(__file__).resolve().parents[2]
# Everything the map names lives under `GITHUB` — which since 2026-09-08 is pronis
# itself, not its parent: the sidecar repos were moved inside it so the whole
# composition is one directory and one Syncthing folder, each keeping its own
# `.git`. pronis is the one component that is the root rather than a child of it,
# which is what `repo_path` exists to say.
GITHUB = REPO
SYSTEM_MD = REPO / "SYSTEM.md"
RULES_MD = REPO / "RULES.md"
ARCHITECTURE_REL = Path("docs/ARCHITECTURE.md")
# The blank shape every component fills in. It sits beside the filled pages under a
# name `ARCHITECTURE_REL` cannot match, because `architecture_docs()` harvests that
# path verbatim: while the template held it, `index` wrote the placeholder text into
# the KnowledgeStore as pronis's own answer to "how do I change this".
ARCHITECTURE_TEMPLATE_REL = Path("docs/ARCHITECTURE.template.md")
# The engine fork is a public repo: nothing describing this system itself may live in
# it (RULES.md, "Progress trail"), so it is the one component with no page here.
PUBLIC_REPOS = frozenset({"EvolveJarvis"})
PAGE_TOKEN_BUDGET = 1500
# The v0.3 prototype's ports (RULES.md) — a live component naming one is a bug.
PROTOTYPE_PORTS = {18789, 3001, 3002}


def repo_path(name: str) -> Path:
    """Where a repo named in SYSTEM.md actually sits on disk.

    Every sidecar is a directory inside pronis; pronis is that directory. Joining
    blindly would give `pronis/pronis` for the composition root itself.
    """
    head, _, rest = name.partition("/")
    base = GITHUB if head in (GITHUB.name, "pronis") else GITHUB / head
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
    repo: str  # the table's repo cell, e.g. "senses" or "pronis/background"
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


def architecture_docs() -> dict[str, Path]:
    """Every filled-in ARCHITECTURE.md, by the repo that owns it."""
    found: dict[str, Path] = {}
    for root in dict.fromkeys(c.root for c in components()):
        doc = repo_path(root) / ARCHITECTURE_REL
        if doc.is_file():
            found[root] = doc
    return found


#: Every markdown file is indexed under this one source. Git already carries
#: the files to every box, so each box derives the rows itself and `stores.py`
#: never ships them: crossing re-derivable rows duplicates them, since every
#: ingest mints fresh chunk ids.
DOCS_SOURCE = "hai-os-docs"
#: Not the system's own words: the public engine fork's upstream docs, the
#: memoryfield's pages (their own tier), and installed or generated trees.
DOCS_SKIP = frozenset({"EvolveJarvis", "engine", "memoryfield", "node_modules", ".venv", "__pycache__"})


def _sidecar_link(p: Path) -> bool:
    """A link to a directory, not hidden and not an old-name alias: an alias (`old-name -> voice`) names
    another entry of the root itself, which is walked under its own name instead."""
    if not p.is_symlink() or not p.is_dir() or p.name.startswith("."):
        return False
    return "/" in os.readlink(p).rstrip("/")  # a bare name is a sibling of the link: an alias


def doc_paths(root: Path = GITHUB) -> list[Path]:
    """Every `.md` under pronis and its sidecars, plus the `.html` inside a `docs` directory.

    The HTML pages (the handbook, the blueprint) are documentation; an `.html` anywhere
    else is an app shell, whose markup would only pollute search.
    """
    found: list[Path] = []
    # In a worktree each sidecar is a symlink to its live checkout, which os.walk does not
    # enter; follow the links directly under the root that lead outside it, once per target,
    # and no deeper, so a link inside a sidecar cannot loop or double-count.
    tops, seen = [root], set()
    for p in sorted(Path(root).iterdir()):
        target = p.resolve()
        if (_sidecar_link(p) and target.name not in DOCS_SKIP
                and not target.is_relative_to(Path(root).resolve()) and target not in seen):
            seen.add(target)
            tops.append(p)
    for top in tops:
        for here, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d not in DOCS_SKIP and not d.startswith(".")]
            in_docs = "docs" in Path(here).relative_to(root).parts
            found += [Path(here) / f for f in files if f.endswith(".md") or (in_docs and f.endswith(".html"))]
    return sorted(found)


class _HtmlText(html.parser.HTMLParser):
    """An HTML page as Markdown-ish text, so the store's chunker splits it on headings like a `.md`."""

    _DROP = frozenset({"script", "style", "svg"})
    _BREAK = frozenset({"p", "li", "tr", "div", "section", "br", "pre"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._drop = 0  # depth inside a dropped element
        self._head = False
        self._title = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self._DROP:
            self._drop += 1
        elif tag == "head":
            self._head = True
        elif tag == "title":
            self._title = True
            self.out.append("\n# ")
        elif tag in self._BREAK:
            self.out.append("\n")
        elif len(tag) == 2 and tag[0] == "h" and tag[1] in "123456":
            self.out.append(f"\n\n{'#' * int(tag[1])} ")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._DROP:
            self._drop = max(0, self._drop - 1)
        elif tag == "head":
            self._head = False
        elif tag == "title":
            self._title = False
            self.out.append("\n")
        elif tag in self._BREAK or (len(tag) == 2 and tag[0] == "h" and tag[1] in "123456"):
            self.out.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._drop and (not self._head or self._title):
            # Edge spaces survive so text split by an inline tag (`the<em> system</em>`) stays spaced.
            words = data.split()
            lead, trail = data[:1].isspace(), data[-1:].isspace()
            self.out.append((" " if lead else "") + " ".join(words) + (" " if trail and words else ""))

    def text(self) -> str:
        lines = [ln.strip() for ln in "".join(self.out).split("\n")]
        return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def doc_text(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix != ".html":
        return raw
    parser = _HtmlText()
    parser.feed(raw)
    parser.close()
    return parser.text()


def index(store: Any, *, paths: Iterable[Path] | None = None) -> int:
    """Ingest every doc (`.md` as is, `.html` as its text) into the KnowledgeStore through the engine's own pipeline.

    The pipeline skips an unchanged file and rewrites a changed one, so a re-run
    costs only what changed. A file that is gone loses its rows, and so do the
    `system:<repo>` sections the earlier per-section index wrote: the page on disk
    is the truth, so a stale row is a wrong answer, not extra recall.
    """
    from openjarvis.connectors._stubs import Document
    from openjarvis.connectors.pipeline import IngestionPipeline

    docs = []
    for path in doc_paths() if paths is None else paths:
        rel = path.relative_to(GITHUB.parent)
        top = path.relative_to(GITHUB).parts[0]
        docs.append(Document(
            doc_id=f"{DOCS_SOURCE}:{rel}",
            source=DOCS_SOURCE,
            doc_type="document",
            content=doc_text(path),
            title=str(rel),
            timestamp=datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc),
            url=f"file://{path}",
            metadata={"repo": top if (GITHUB / top / ".git").exists() else "pronis"},
        ))
    written = IngestionPipeline(store).ingest(docs)
    seen = {d.doc_id for d in docs}
    # shortcut: the store has no "doc ids of a source" call, so this reads its connection.
    stored = {r[0] for r in store._conn.execute(
        "SELECT DISTINCT doc_id FROM knowledge_chunks WHERE source = ?", (DOCS_SOURCE,))}
    for gone in stored - seen:
        store.delete(gone)
    store.delete_by_sources([s for s in store.distinct_sources() if s.startswith("system:")])
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # No command is `index`: the scheduler runs an entrypoint without arguments (jobs.toml `docs-index`).
    parser.add_argument("command", nargs="?", default="index", choices=("check", "index"))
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
        written = index(store)
    finally:
        store.close()
    print(f"indexed {len(doc_paths())} docs under {DOCS_SOURCE}: {written} chunks rewritten")
    return 0


if __name__ == "__main__":
    sys.exit(main())
