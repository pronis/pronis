#!/usr/bin/env python3
"""The HAI OS pages a person reads, searched and read for the chat model.

The pages are the `?` pages, guides and handbook under `docs/` (the ones the
cockpit's library opens), minus the plans and the coding-agent notes kept
there. They are read from disk and searched by section (BM25 in an in-memory
FTS5 table, rebuilt when a page changes), so an answer is never older than the
page and needs no index job to have run.

Two callers share `search()`, so the model reads the same passages either way:

- the `docs` memory tier (`register_tier`), which the `hai` composite backend
  asks on every chat turn, so a matching passage is in front of the model
  before it answers, whether or not it thinks to look;
- the `docs` tool (`background/plugin.py`), for a closer search or one whole
  page when the passage handed in is not enough.

    EvolveJarvis/.venv/bin/python machine/system/docs.py "how does omp work"
    EvolveJarvis/.venv/bin/python machine/system/docs.py --page terminal
"""

from __future__ import annotations

import re
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from machine.name import NAME  # noqa: E402
from machine.system.system_map import doc_text

DOCS = ROOT / "docs"
#: Kept under `docs/` but written for whoever builds HAI OS, not for the person using it.
NOT_PAGES = ("plans", "superpowers")
#: Words any question carries, English and French. The search ORs the question's words,
#: so "how", "work" or "ici" let a long page about anything outrank the page about "omp".
#: Counting them from the pages instead dropped "model", which is in most of them.
_FILLER_WORDS = (
    "a an and are as at be but by can could do does did for from has have how i if in into is it"
    " its me my no not of on or our should so that the their them then there these they this to"
    " us was we were what when where which who why will with would you your work works use using"
    " here le la les un une des du de et ou en dans sur pour par avec il elle je tu on mon ma mes"
    " ton ta tes son sa ses ce cette est que qui quoi comment fonctionne marche ici"
)
FILLER = frozenset(_FILLER_WORDS.split())
#: A heading's words count double: "## The launchers" under "# The terminal" says what follows.
HEADING_WEIGHT = 2.0
#: What the memory tier hands in before each turn: about 500 words.
TIER_PAGES = 3
TIER_PASSAGE_CHARS = 1_000
#: One section, or one page, handed to a 4B model: about 1,000 and 3,000 tokens.
SECTION_LIMIT = 4_000
PAGE_LIMIT = 12_000

#: (the pages' paths and mtimes, the in-memory index over their sections).
_index: tuple[tuple, sqlite3.Connection] | None = None
_index_lock = threading.RLock()


def is_page(rel: str) -> bool:
    """`rel` is a path under `docs/`, such as `terminal.md` or `how-to/back-up-and-restore.md`."""
    parts = Path(rel).parts
    return bool(parts) and parts[0] not in NOT_PAGES and rel.endswith((".md", ".html")) \
        and not rel.endswith(".template.md")


def sections(text: str) -> list[tuple[str, str]]:
    """A page as `(heading path, section text)`, split at its `#` to `###` headings.

    A `#` line inside a fenced code block is a shell comment, not a heading.
    """
    parts: list[list[str]] = [[]]
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and re.match(r"#{1,3} ", line) and any(x.strip() for x in parts[-1]):
            parts.append([])
        parts[-1].append(line)
    out, title = [], ""
    for lines in parts:
        part = "\n".join(lines).strip()
        if not part:
            continue
        heading = part.splitlines()[0].lstrip("#").strip() if part.startswith("#") else ""
        if part.startswith("# "):
            title = heading
        out.append((f"{title} / {heading}" if heading and heading != title else title, part))
    return out


def _sections_index() -> sqlite3.Connection:
    """Every section of every page in an in-memory FTS5 table, rebuilt when a page changes.

    Read from the pages on disk, never from the KnowledgeStore: its 1,200-character
    chunks cut across sections, and by chunk the omp launcher list never ranked.
    About 80 ms for 460 sections, paid once per change.
    """
    global _index
    files = [DOCS / rel.removeprefix("docs/") for rel in pages()]
    signature = tuple((str(f), f.stat().st_mtime_ns) for f in files)
    with _index_lock:
        if _index is None or _index[0] != signature:
            db = sqlite3.connect(":memory:", check_same_thread=False)
            db.execute("CREATE VIRTUAL TABLE s USING fts5(page UNINDEXED, heading, body,"
                       " tokenize='porter unicode61')")
            for path in files:
                rel = f"docs/{path.relative_to(DOCS).as_posix()}"
                db.executemany("INSERT INTO s VALUES (?, ?, ?)",
                               [(rel, h, b) for h, b in sections(doc_text(path))])
            if _index is not None:
                _index[1].close()
            _index = (signature, db)
        return _index[1]


def terms_of(query: str) -> list[str]:
    """The words of a question that say what it is about."""
    words = re.findall(r"\w+", query)
    return [w for w in words if w.lower() not in FILLER] or words


def excerpt(text: str, terms: list[str], limit: int) -> str:
    """The heading and the section's lines richest in `terms`, kept in page order, within `limit`.

    A section's opening is often about something else: "The launchers" opens on button
    rows and reaches the omp launchers a thousand characters in.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    if len(text) <= limit or not lines:
        return text[:limit]
    lowered = [t.lower() for t in terms]
    score = [sum(line.lower().count(t) for t in lowered) for line in lines]
    # A bullet's head line also counts its indented sub-bullets, so splitting one long
    # bullet into nested ones does not drop the item they belong to from the excerpt.
    for i in range(len(lines) - 1, 0, -1):
        if lines[i][:1].isspace() and not lines[i - 1][:1].isspace():
            j = i
            while j < len(lines) and lines[j][:1].isspace():
                score[i - 1] += score[j]
                j += 1
    keep, used = {0}, len(lines[0])
    for i in sorted(range(1, len(lines)), key=lambda i: -score[i]):
        if score[i] == 0 or used + len(lines[i]) > limit:
            continue
        keep.add(i)
        used += len(lines[i])
    return "\n".join(lines[i] if i == 0 or i - 1 in keep else "…\n" + lines[i]
                     for i in sorted(keep))


def search(query: str, *, top_k: int = 5, page: str = "") -> list[dict[str, Any]]:
    """The best-matching sections, one a page, best first: `{"page", "heading", "text", "score"}`.

    `page` keeps the search to one page, and then several of its sections may come back.
    """
    terms = terms_of(query)
    if not terms:
        return []
    match = "{heading body}: (" + " OR ".join(f'"{t}"' for t in terms) + ")"
    sql = f"SELECT page, heading, body, -bm25(s, 0, {HEADING_WEIGHT}, 1) FROM s WHERE s MATCH ?"
    args: list[Any] = [match]
    if page:
        sql, args = sql + " AND page = ?", [*args, f"docs/{page.removeprefix('docs/')}"]
    # Held across both: a rebuild between them would close the connection under the query.
    with _index_lock:
        rows = _sections_index().execute(sql + " ORDER BY 4 DESC LIMIT ?", [*args, top_k * 20]).fetchall()
    hits, seen = [], set()
    for rel, heading, body, score in rows:
        # One section a page unless one page was asked for: a long page's sections crowded out the rest.
        if page or rel not in seen:
            seen.add(rel)
            hits.append({"page": rel, "heading": heading, "text": body, "score": score})
    return hits[:top_k]


def pages() -> list[str]:
    """Every page, as `docs/<path>`, the way a search result names it."""
    return sorted(f"docs/{p.relative_to(DOCS).as_posix()}" for p in DOCS.rglob("*")
                  if p.is_file() and is_page(p.relative_to(DOCS).as_posix()))


def resolve(name: str) -> Path | None:
    """The page a name means: `docs/terminal.md`, `terminal.md` or `terminal`. None for anything else."""
    name = name.strip().removeprefix("docs/")
    for candidate in (name, f"{name}.md", f"{name}.html"):
        path = (DOCS / candidate).resolve()
        # A name is model-written: nothing outside the pages can be read through it.
        if path.is_file() and path.is_relative_to(DOCS.resolve()) \
                and is_page(path.relative_to(DOCS.resolve()).as_posix()):
            return path
    return None


def page_text(name: str) -> str:
    """One page whole, as text, cut at `PAGE_LIMIT`; an unknown name gets the list of pages."""
    path = resolve(name)
    if path is None:
        return f"No page is called {name!r}. The pages: " + ", ".join(pages())
    text = doc_text(path)
    rel = f"docs/{path.relative_to(DOCS.resolve()).as_posix()}"
    if len(text) > PAGE_LIMIT:
        text = text[:PAGE_LIMIT] + f"\n\n[{rel} goes on; search it with `page` set to {rel} for the rest]"
    return f"{rel}\n\n{text}"


def build_tier_class() -> type:
    """The `docs` memory tier: `search()` behind OpenJarvis's `MemoryBackend`, read only."""
    from openjarvis.tools.storage._stubs import MemoryBackend, RetrievalResult

    class DocsMemoryBackend(MemoryBackend):
        backend_id = "docs"

        def __init__(self, **_: Any) -> None:
            pass

        def retrieve(self, query: str, *, top_k: int = 5, **_: Any) -> list:
            # One item: the composite gives each tier one slot in five, and three pages
            # named beat one passage that may be the wrong page's.
            hits = search(query, top_k=TIER_PAGES)
            if not hits:
                return []
            terms = terms_of(query)
            text = "\n\n".join(f"[{h['page']}, {h['heading']}]\n"
                                 + excerpt(h["text"], terms, TIER_PASSAGE_CHARS) for h in hits)
            return [RetrievalResult(content=text, score=hits[0]["score"],
                                    source=f"{NAME} documentation; read a page whole with the docs tool")]

        def store(self, content: str, *, source: str = "", metadata: dict | None = None) -> str:
            raise NotImplementedError("the docs tier is the pages on disk; edit the page")

        def delete(self, doc_id: str) -> bool:
            raise NotImplementedError("the docs tier is the pages on disk; edit the page")

        def clear(self) -> None:
            raise NotImplementedError("the docs tier is the pages on disk; edit the page")

    return DocsMemoryBackend


def register_tier() -> None:
    """Register `docs` in MemoryRegistry once; the `hai` composite picks it up when built."""
    from openjarvis.core.registry import MemoryRegistry

    if not MemoryRegistry.contains("docs"):
        MemoryRegistry.register_value("docs", build_tier_class())


def main(argv: list[str]) -> int:
    if argv[:1] == ["--page"]:
        print(page_text(" ".join(argv[1:])))
        return 0
    for hit in search(" ".join(argv)):
        print(f"--- {hit['page']}, {hit['heading']} ({hit['score']:.1f})\n{hit['text']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
