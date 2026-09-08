"""Every relative link in the doorway docs resolves to something on disk.

The defect this exists for: `SYSTEM.md` step 1 sent every reader to
`<repo>/docs/ARCHITECTURE.md` for a week while that file existed in no repo at
all. Nothing failed — a dead link in Markdown is silent. This is the check that
would have caught it, scoped to the pages a cold reader actually enters
through: the root README, the map, and everything under `docs/`.

Log files (`BATCH.md`, `PROGRESS.md`, `REPORT.md`) are deliberately out of
scope: they are dated records of what was true when written, and a path that
has since moved is history, not a defect.
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# `[text](target)` — the target only, and only up to a space (a Markdown title)
# or a `#` fragment. Angle-bracket autolinks and bare URLs are not links to check.
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)")


def _pages():
    return [REPO / "README.md", REPO / "SYSTEM.md", *sorted((REPO / "docs").rglob("*.md"))]


def test_every_relative_link_in_the_doorway_docs_resolves():
    pages = _pages()
    # Assert the population before asserting over its contents: a glob that
    # stops matching would otherwise report a pass it never made.
    assert len(pages) > 5, f"only {len(pages)} doorway pages found — layout changed?"
    checked, dead = 0, []
    for page in pages:
        for target in LINK.findall(page.read_text()):
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            checked += 1
            path = (page.parent / target.split("#", 1)[0]).resolve()
            if not path.exists():
                dead.append(f"{page.relative_to(REPO)} -> {target}")
    assert checked > 25, f"only {checked} relative links parsed — regex or layout changed?"
    assert not dead, "dead links: " + "; ".join(dead)
