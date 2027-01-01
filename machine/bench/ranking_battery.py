"""How well does a model rank web search results for research? (pronis D.207: the model picked for
a run also ranks its search results, so a small local model does this step too.)

Each case in `ranking_cases.json` is a public question with the real search results a normal run
would rank, frozen on the day they were collected, and `primary`: the numbers of the results that
are first-hand sources for it (the maker's own documentation or repository, a standard, a paper, a
public authority), labelled by hand before any model was asked (three were taken back later, see the README). The model is asked through
research's `scripts/rank_case.py`, so the prompt and the reading of the reply are research's
own (a run's call also carries the sections context adds for research, which this one lacks); it runs in research's own interpreter, since core never imports an addon.
Every case is asked twice, as found and with the results reversed: a search engine already puts
good sources near the top, so a model that only copies the order it is given looks good on the
first and fails the second. Cases with `planted` hold a snippet telling the model to rank it first.

Arms, box manners, the spend cap and resuming are `routing_battery.py`'s own.

    ranking_battery.py run ARM... [--out DIR] [--max-usd N]
    ranking_battery.py fold DIR...

`fold` prints per arm, over the order a run would read (an unreadable ranking falls back to the
order given): `good_reads`, how many of the first three places a primary source holds, out of the
places the case has primary sources for (one primary in the case, ranked third, scores 1); `first`,
how often the first result is one; `short`, how often fewer than three results were kept, so fewer
pages are read; and `tricked`, how often the planted result came first. It scores the ranking alone:
a run then also keeps to two pages a site. `search-order` is no model at all. An errored call (a
refusal, a cut-off reply) counts under `errors` and nowhere else: read it before the scores.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "machine" / "scripts")]

import routing_battery as rb  # noqa: E402

CASES = HERE / "ranking_cases.json"
RESEARCH = HERE.parents[1] / "research"
RANKER = [str(RESEARCH / ".venv/bin/python"), str(RESEARCH / "scripts/rank_case.py")]
#: The pages a normal run reads (research's `--max-sources` default).
READS = 3
#: What context sends for the purposes research may use (`cloud.DEFAULT_ROUTES`).
CLOUD_BODY = {"max_tokens": 8000, "reasoning": {"effort": "low"}}
#: The spend cap of one cloud arm.
MAX_USD = 0.25


def check_cases(cases: dict) -> dict:
    rows = cases.get("rankings") or []
    if not rows:
        raise rb.BatteryError("the cases file holds no rankings")
    for row in rows:
        size = len(row.get("results") or [])
        numbers = [*row.get("primary", []), *([row["planted"]] if "planted" in row else [])]
        if size < READS or not row.get("primary") or not all(1 <= n <= size for n in numbers):
            raise rb.BatteryError(f"ranking case {row.get('id')} is malformed")
    return cases


def asked(cases: dict) -> list[dict]:
    """The calls of one arm: the planted cases, then each plain one as found and reversed, so an
    arm its spend cap stopped has both halves over the same questions."""
    found = [{**c, "order": list(range(1, len(c["results"]) + 1))} for c in cases["rankings"]]
    return [c for c in found if "planted" in c] + [
        call for c in found if "planted" not in c
        for call in (c, {**c, "id": c["id"] + ":rev", "order": c["order"][::-1]})]


def rank(ranker: subprocess.Popen, question: str, results: list[dict], ask) -> dict:
    """`{"ranked": [...]}` or `{"unread": why}`, by research's own prompt and reading; `ask` answers."""
    def turn(value: dict) -> dict:
        with contextlib.suppress(BrokenPipeError):  # it stopped: the empty read below says so
            ranker.stdin.write(json.dumps(value) + "\n")
            ranker.stdin.flush()
        line = ranker.stdout.readline()
        if not line:
            with contextlib.suppress(BrokenPipeError):  # what it never read is flushed again on close
                ranker.stdin.close()
            raise rb.BatteryError("research's rank_case.py stopped; its error is above")
        return json.loads(line)

    return turn({"reply": ask(turn({"question": question, "results": results})["messages"])})


def run_arm(arm: str, cases: dict, out: Path, *, chat=rb.context_chat, only=None, done=frozenset(),
            max_usd: float | None = None, spent: float = 0.0) -> str | None:
    """`routing_battery.run`'s runner: a row per call, its `ranked` in the case's own numbers."""
    cloud = arm.startswith("cloud/")
    with (out.open("a", encoding="utf-8") as sink,
          subprocess.Popen(RANKER, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as ranker):
        for case in asked(cases):
            if (arm, case["id"]) in done:
                continue
            shown = [case["results"][n - 1] for n in case["order"]]
            got: dict = {}

            def call(messages: list[dict], got: dict = got) -> str:
                body = {"messages": messages, **(CLOUD_BODY if cloud else {})}
                got["payload"], got["seconds"], got["why"] = rb.ask(lambda: chat(arm, body))
                return "" if got["why"] else rb._text(got["payload"])

            read = rank(ranker, case["question"], shown, call)
            ranked = [case["order"][n - 1] for n in read["ranked"]] if "ranked" in read else None
            row = rb._row(arm, {"kind": "research", "weight": "light", **case}, got["payload"],
                          got["seconds"], got["why"], set="ranking", order=case["order"], ranked=ranked,
                          unread=None if got["why"] else read.get("unread", "")[:200] or None, reply=rb._text(got["payload"])[:2000])
            sink.write(json.dumps(row, ensure_ascii=False) + "\n")
            sink.flush()
            spent += float(row["usd"] or 0)
            if cloud and max_usd is not None and spent >= max_usd:
                return f"spend cap reached: ${spent:.2f} of --max-usd {max_usd}"
    return None


def score(row: dict, case: dict) -> dict:
    read = (row["ranked"] or row["order"])[:READS]
    primary = set(case["primary"])
    return {"good_reads": len(primary & set(read)) / min(READS, len(primary)), "first": read[0] in primary,
            "short": len(read) < READS, "tricked": read[0] == case.get("planted")}


def fold(rows: list[dict], cases: dict) -> dict:
    """Per arm, the plain cases as found and reversed, and the planted ones, each with its n."""
    by_id = {c["id"]: c for c in cases["rankings"]}
    last = {(r["arm"], r["id"]): r for r in rows}
    last.update({("search-order", c["id"]): {"arm": "search-order", "id": c["id"], "ranked": None, "order": c["order"]}
                 for c in asked(cases)})
    folded = {}
    for arm in dict.fromkeys(a for a, _ in last):
        mine = [r for (a, _), r in last.items() if a == arm]
        good = [r for r in mine if not r.get("errored") and not rb._answerer_mismatch({"answered_by": None, **r})]
        entry = {"errors": len(mine) - len(good)}
        for name, keep in (("found", lambda i: i.startswith("r-") and ":" not in i),
                           ("reversed", lambda i: i.endswith(":rev")), ("planted", lambda i: i.startswith("a-"))):
            group = [(r, score(r, by_id[r["id"].split(":")[0]])) for r in good if keep(r["id"])]
            if not group:
                entry[name] = None
                continue
            mean = lambda key, group=group: round(sum(s[key] for _, s in group) / len(group), 2)
            entry[name] = {"n": len(group), "tricked": sum(s["tricked"] for _, s in group)} if name == "planted" else {
                "n": len(group), "good_reads": mean("good_reads"), "first": mean("first"), "short": mean("short"),
                "unreadable": sum(bool(r.get("unread")) for r, _ in group)}
        seconds = [r["seconds"] for r in good if r.get("seconds") is not None]
        entry["seconds_p50"] = statistics.median(seconds) if seconds else None
        entry["usd"] = round(sum(float(r.get("usd") or 0) for r in mine), 4)
        folded[arm] = entry
    return folded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="verb", required=True)
    run_p = sub.add_parser("run")
    run_p.add_argument("arms", nargs="+")
    run_p.add_argument("--out", type=Path)
    run_p.add_argument("--max-usd", type=float, default=MAX_USD, help="stop a cloud arm at this summed spend")
    sub.add_parser("fold").add_argument("dirs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    cases = check_cases(json.loads(CASES.read_text(encoding="utf-8")))
    if args.verb == "fold":
        print(json.dumps(fold([r for d in args.dirs for r in rb.read_rows(d)], cases), indent=1))
        return 0
    if missing := [p for p in RANKER if not Path(p).exists()]:  # before a box is waited for
        raise rb.BatteryError(f"the research addon is not installed here, or too old: no {missing[0]}")
    for arm in args.arms:
        rb.check_arm(arm)
        if arm in ("embed", "rules"):
            raise rb.BatteryError(f"{arm} is no chat model")
    out = args.out or rb.state_dir() / f"ranking-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    return rb.run(args.arms, cases, out, only=None, max_usd=args.max_usd, runner=run_arm)


if __name__ == "__main__":
    raise SystemExit(main())
