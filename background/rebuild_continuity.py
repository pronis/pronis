"""Rebuild the composition's anneal continuity by rule from its episodes, through the engine.

For a continuity file that cannot be trusted: the first local-model wrap
(2026-09-15) passed anneal's section check and invented its patterns and
decisions. This writes the four sections from the episodes themselves —
nothing graduates, and no line says more than an episode did.

anneal saves continuity only inside an open wrap, and a wrap opens only over
episodes it has not wrapped yet, so the rebuild first records the decision to
rebuild as an episode. Every call goes to the engine's own anneal server as
the scheduler: a second process on that store unlinks its WAL (DECISIONS.md
D.10). The wrap itself is `land_wrap` with this module as the compressor, so a
refused save is cancelled exactly as the hourly wrap's would be.

    EvolveJarvis/.venv/bin/python background/rebuild_continuity.py "<why>"
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import dream_ports
from dream_tick import land_wrap

TIMEOUT_S = 60.0

#: ponytail: one search is the whole episode list only while the store is small;
#: the composite interleaves tiers into `top_k`, so past ~60 episodes page through
#: anneal's own recall instead.
SEARCH_TOP_K = 200

Call = Callable[[str, dict, float], Any]


def episodes(call: Call) -> list[dict]:
    """Every anneal episode the engine's memory search returns, oldest first."""
    found = call("/v1/memory/search", {"query": "", "top_k": SEARCH_TOP_K}, TIMEOUT_S)
    rows = [row for row in found["results"] if row["metadata"].get("tier") == "anneal"]
    return sorted(rows, key=lambda row: row["metadata"].get("at", ""))


def _line(row: dict) -> str:
    meta = row["metadata"]
    return (
        f"- {meta.get('at', '')} episode {meta.get('episode_id', '')} "
        f"({meta.get('episode_type', '')}): {row['content']}"
    )


def build(rows: list[dict], today: str, reason: str) -> str:
    """The four sections anneal requires, each holding only what the episodes say."""
    decisions = [row for row in rows if row["metadata"].get("episode_type") == "decision"]
    others = [row for row in rows if row not in decisions]
    return "\n".join(
        [
            "## State",
            f"Rebuilt by rule on {today}, not compressed: {reason}",
            f"The store holds {len(rows)} episodes; nothing here says more than they do.",
            "",
            "## Patterns",
            "None graduated: no episode has recurred across sessions yet.",
            "",
            "## Decisions",
            *([_line(row) for row in decisions] or ["None recorded."]),
            "",
            "## Context",
            *([_line(row) for row in others] or ["No observations recorded."]),
            "",
        ]
    )


def main(argv: list[str] | None = None, call: Call | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or not argv[0].strip():
        print('usage: rebuild_continuity.py "<why the continuity cannot be trusted>"',
              file=sys.stderr)
        return 2
    reason = argv[0].strip()
    call = call or (
        lambda path, body, timeout: dream_ports.context_call(
            path, body, timeout=timeout, base=dream_ports.ENGINE
        )
    )
    today = datetime.now(UTC).date().isoformat()

    call(
        "/v1/memory/store",
        {
            "content": f"Continuity rebuilt by rule on {today}: {reason}",
            "metadata": {"tier": "anneal", "episode_type": "decision"},
        },
        TIMEOUT_S,
    )
    text = build(episodes(call), today, reason)
    wrap = land_wrap(dream_ports.EngineAnneal(call=call, ask=lambda *_, **__: text), TIMEOUT_S)
    print(f"rebuild-continuity: {wrap.detail}")
    print(text)
    return 0 if wrap.landed and not wrap.degraded else 1


if __name__ == "__main__":
    raise SystemExit(main())
