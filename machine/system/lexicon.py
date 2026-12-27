"""The lexicon's reader, and the writer of its copy inside the handbook.

`docs/lexicon.md` is the one source of the words the system uses in its own sense. The cockpit's
library reads the same file for its hover text (surface's `lexicon.py` holds the matching
reader; the two repos share the file's format, not code). `docs/pronis.html` carries a lexicon
section that must say the same thing; this module renders it and `--write` puts it there:

    engine/.venv/bin/python machine/system/lexicon.py --write
    engine/.venv/bin/python machine/system/lexicon.py --check

`--check` exits 1 when the handbook's section differs from what the source renders, which is
also what `test_lexicon.py` asserts. Written because the handbook is a page a person reads
cold, and a definition kept in two places by hand goes stale in one of them.
"""

from __future__ import annotations

import html
import re
import sys
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from machine.name import NAME  # noqa: E402
SOURCE = REPO / "docs" / "lexicon.md"
HANDBOOK = REPO / "docs" / "pronis.html"
START, END = "<!-- lexicon:start -->", "<!-- lexicon:end -->"

# `- **term** (other forms; mark: no) — one sentence. [Page](page.md)`; the brackets and link are
# optional, and `mark: no` keeps the word from being underlined in other pages.
ENTRY = re.compile(
    r"^- \*\*(?P<term>[^*]+)\*\*(?: \((?P<forms>[^)]*)\))? — (?P<text>.+?)"
    r"(?: \[(?P<label>[^\]]+)\]\((?P<link>[^)\s]+)\))?$"
)


@dataclass(frozen=True)
class Entry:
    term: str
    forms: tuple[str, ...]
    text: str
    link: str
    section: str
    mark: bool = True
    label: str = ""


def brackets(text: str | None) -> tuple[tuple[str, ...], bool]:
    """The other forms and the `mark: no` flag from the bracketed part of an entry."""
    forms, mark = (), True
    for part in (text or "").split(";"):
        part = part.strip()
        if re.sub(r"\s", "", part).lower() == "mark:no":
            mark = False
        elif part:
            forms = tuple(f.strip() for f in part.split(",") if f.strip())
    return forms, mark


def entries(source: Path = SOURCE) -> list[Entry]:
    """Every entry in the source, in order, each under the `##` heading it sits below."""
    out, section = [], ""
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        match = ENTRY.match(line)
        if match:
            forms, mark = brackets(match["forms"])
            out.append(Entry(match["term"].strip(), forms, match["text"].strip(),
                             match["link"] or "", section, mark, match["label"] or ""))
    return out


def _intro() -> str:
    """The handbook states the lexicon in its own wording, not the page's."""
    return (f"{NAME} uses a few ordinary words in its own sense, and a few of its own. "
            "Rest the pointer on one of them anywhere in the library to read this definition.")


def render(found: list[Entry]) -> str:
    """The handbook's section, markers included, as the file holds it."""
    lines = [START, '<section id="lexicon" data-label="Lexicon">', "<h2>Lexicon</h2>",
             f"<p>{html.escape(_intro(), quote=False)}</p>"]
    section = None
    for entry in found:
        if entry.section != section:
            if section is not None:
                lines.append("</ul>")
            section = entry.section
            lines += [f"<h3>{html.escape(section, quote=False)}</h3>", "<ul>"]
        forms = f" ({html.escape(', '.join(entry.forms), quote=False)})" if entry.forms else ""
        more = f' <a data-doc="{html.escape(Path(entry.link).stem)}">{html.escape(entry.label, quote=False)}</a>' \
            if entry.link else ""
        lines.append(f'<li><strong>{html.escape(entry.term, quote=False)}</strong>'
                     f"{forms}: {html.escape(entry.text, quote=False)}{more}</li>")
    if section is not None:
        lines.append("</ul>")
    lines += ["</section>", END]
    return "\n".join(lines)


def in_handbook(text: str) -> str | None:
    """The lexicon block the handbook holds now, or None when it has no markers."""
    start, end = text.find(START), text.find(END)
    return text[start:end + len(END)] if 0 <= start < end else None


def main(argv: list[str]) -> int:
    want = render(entries())
    text = HANDBOOK.read_text(encoding="utf-8")
    have = in_handbook(text)
    if "--write" in argv:
        if have is None:
            text = text.replace("</article>", f"\n{want}\n</article>", 1)
        else:
            text = text.replace(have, want, 1)
        HANDBOOK.write_text(text, encoding="utf-8")
        print("pronis.html: lexicon section written")
        return 0
    if have == want:
        print("pronis.html: lexicon section matches docs/lexicon.md")
        return 0
    print("pronis.html: lexicon section differs from docs/lexicon.md; run with --write")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
