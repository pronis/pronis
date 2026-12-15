"""Count what an omp session did around its context rollovers, never reading message text.

The omp Talk tab keeps a notebook (`context_notes`) and rolls the context window over when it fills
(`compaction.experimentalContextManagement`, docs/plans/2026-11-22-omp-tabs.md chunk 4). This reads
one session file (`.hai-shared/terminals/omp/<tab>/<stamp>_<id>.jsonl`) and prints, in order, the
events that answer whether the model kept the notebook and carried on: the notebook reminder, each
`context_notes` call with the notebook's size, each rollover with its token counts, each read of
`history://current/full`. Only counts, ids, sizes, token numbers and tool names leave the file.

    python machine/scripts/omp_session_counts.py <session.jsonl>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REMINDER = "experimental-context-notes-reminder"
NOTES = "experimental_context_notes"
HISTORY = "history://current/full"


def events(path: Path) -> dict:
    out: list[dict] = []
    last_input = 0  # context tokens the model last saw (the assistant turn's usage.input)
    turns = 0
    notes_calls: dict[str, int] = {}  # toolCall id -> index in out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        e = json.loads(line)
        kind = e.get("type")
        m = e.get("message") or {}
        if REMINDER in (e.get("customType"), m.get("customType")):
            out.append({"event": "reminder", "turn": turns, "context": last_input})
        elif kind == "custom" and e.get("customType") == NOTES:
            data = e.get("data") or {}
            text = data.get("text") if isinstance(data, dict) else None
            out.append({"event": "notebook", "id": e.get("id"), "bytes": len(text.encode()) if isinstance(text, str) else None})
        elif kind == "compaction":
            details = e.get("details") or {}
            out.append(
                {
                    "event": "rollover",
                    "id": e.get("id"),
                    "turn": turns,
                    "kind": details.get("kind") if isinstance(details, dict) else None,
                    "tokens_before": e.get("tokensBefore"),
                    "tokens_after": e.get("tokensAfter"),
                    "first_kept": e.get("firstKeptEntryId"),
                }
            )
        elif kind == "message" and m.get("role") == "assistant":
            turns += 1
            last_input = (m.get("usage") or {}).get("input") or last_input
            for b in m.get("content") or []:
                if not isinstance(b, dict) or b.get("type") != "toolCall":
                    continue
                name, args = b.get("name"), b.get("arguments") or {}
                if name == "context_notes":
                    notes_calls[str(b.get("id"))] = len(out)
                    out.append({"event": "context_notes", "turn": turns, "context": last_input, "bytes": None})
                elif name == "new_context":
                    out.append({"event": "new_context", "turn": turns, "context": last_input})
                elif name == "read" and str(args.get("path", "")).startswith("history://"):
                    out.append({"event": "history_read", "turn": turns, "full": args.get("path") == HISTORY})
                else:
                    out.append({"event": "tool", "turn": turns, "name": name})
        elif kind == "message" and m.get("role") == "toolResult" and str(m.get("toolCallId")) in notes_calls:
            details = m.get("details") or {}
            call = out[notes_calls[str(m.get("toolCallId"))]]
            call["bytes"] = details.get("bytes")
            call["error"] = bool(m.get("isError"))
    rollovers = [i for i, x in enumerate(out) if x["event"] == "rollover"]
    after = out[rollovers[0] + 1 :] if rollovers else []
    return {
        "assistant_turns": turns,
        "reminders": sum(x["event"] == "reminder" for x in out),
        "context_notes_calls": sum(x["event"] == "context_notes" for x in out),
        "notebook_bytes_last": next((x["bytes"] for x in reversed(out) if x["event"] in ("context_notes", "notebook") and x["bytes"]), 0),
        "rollovers": len(rollovers),
        "history_reads": sum(x["event"] == "history_read" for x in out),
        "tool_calls_after_first_rollover": sum(x["event"] != "rollover" and "turn" in x and x["event"] != "reminder" for x in after),
        "events": [x for x in out if x["event"] != "tool"],
    }


def demo() -> None:
    import tempfile

    rows = [
        {"type": "message", "message": {"role": "assistant", "usage": {"input": 9000}, "content": [{"type": "toolCall", "id": "a", "name": "read", "arguments": {"path": "x"}}]}},
        {"type": "message", "message": {"role": "custom", "customType": REMINDER, "content": "secret words"}},
        {"type": "message", "message": {"role": "assistant", "usage": {"input": 12000}, "content": [{"type": "toolCall", "id": "n", "name": "context_notes", "arguments": {"text": "secret words"}}]}},
        {"type": "message", "message": {"role": "toolResult", "toolCallId": "n", "details": {"bytes": 812}, "isError": False}},
        {"type": "custom", "customType": NOTES, "id": "c1", "data": {"text": "secret words"}},
        {"type": "compaction", "id": "r1", "tokensBefore": 16500, "tokensAfter": 7000, "firstKeptEntryId": "k", "details": {"kind": "experimental-context-rollover"}},
        {"type": "message", "message": {"role": "assistant", "usage": {"input": 7500}, "content": [{"type": "toolCall", "id": "h", "name": "read", "arguments": {"path": HISTORY}}]}},
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        f.write("\n".join(json.dumps(r) for r in rows))
    got = events(Path(f.name))
    Path(f.name).unlink()
    assert got["assistant_turns"] == 3 and got["reminders"] == 1, got
    assert got["context_notes_calls"] == 1 and got["notebook_bytes_last"] == 12, got
    assert got["events"][1] == {"event": "context_notes", "turn": 2, "context": 12000, "bytes": 812, "error": False}, got
    assert got["rollovers"] == 1 and got["history_reads"] == 1 and got["tool_calls_after_first_rollover"] == 1, got
    assert "secret" not in json.dumps(got), "message text leaked"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        demo()
        print("demo ok")
    else:
        print(json.dumps(events(Path(sys.argv[1])), indent=1))
