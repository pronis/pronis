"""Drop staged page candidates that are already written down, the way the harvest now does.

The harvest filters each new finding through `dream_ports.Known` (D.132). Candidates
staged before that, or before a rule or memory note that now covers them was written,
are pruned by running this by hand:

    EvolveJarvis/.venv/bin/python background/prune_staged.py [--review-dir DIR] [--dry-run]

Each staged file is rewritten with only its uncovered findings, or removed when none is
left, one commit in the review directory's git, so `git revert` there undoes it. A
finding kept from an earlier file covers its repeat in a later one, and gains a line naming
every session it was found in.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import dream_ports
from dream_tick import DEFAULT_REVIEW_DIR, GitReviewDir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Drop staged page candidates already written down.")
    parser.add_argument("--review-dir", type=Path, default=DEFAULT_REVIEW_DIR)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    pages = args.review_dir / "pages"
    # The staged files themselves are what is being judged, so only what is written elsewhere counts.
    known = dream_ports.Known(dream_ports.known_files, args.review_dir.with_name("dream-known.sqlite3"))
    review = GitReviewDir(args.review_dir)
    before = after = 0
    for path in sorted(pages.glob("*.md"), key=lambda p: p.stat().st_mtime):
        text = path.read_text(encoding="utf-8")
        header, *findings = re.split(r"(?m)^(?=## )", text)
        source = re.search(r"<!-- source: (.*?) -->", header)
        kept = [f for f in findings if not known.covers(f.strip(), source.group(1) if source else "")]
        before, after = before + len(findings), after + len(kept)
        print(f"{path.name}: {len(findings)} -> {len(kept)}", file=sys.stderr)
        if args.dry_run or len(kept) == len(findings):
            continue
        if kept:
            review.write("pages", path.name, header + "".join(kept).rstrip() + "\n",
                         note=f"drop {len(findings) - len(kept)} candidates already written down")
        else:
            review._git("rm", "-q", "--", f"pages/{path.name}")
            review._git("commit", "-q", "-m", f"pages: drop {path.name}, every candidate already written down")
    seen = known.seen_again()
    for path in sorted(pages.glob("*.md")) if not args.dry_run else ():
        text = path.read_text(encoding="utf-8")
        marked = text
        for heading, sessions in seen.items():
            marked = dream_ports.mark_seen(marked, heading, sessions)
        if marked != text:
            review.write("pages", path.name, marked, note="mark candidates seen in several sessions")
    print(f"{before} candidates, {after} kept, {len(seen)} seen in more than one session", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
