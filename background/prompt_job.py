"""Run one prompt job: a prompt someone added in the Background panel, on the tier it names.

`runner.py` starts this for a job whose `jobs.local.toml` entry has a `prompt`
instead of an entrypoint, with the prompt in `PRONIS_JOB_PROMPT`, the folder it
works in in `PRONIS_JOB_WORKDIR`, the tier in `PRONIS_JOB_MODEL` and `PRONIS_JOB_EDITS=1`
when it may change files there. The run goes through `coder.run_tier`, so the
caps, the ledger and `runs.jsonl` see it like any lane run. A `ctx` tier (one
completion, no tools) can read only the files the prompt names in that folder,
which are put in the prompt whole; an agent tier (claude, omp) looks around itself.

The whole answer is kept in `~/.local/state/hai/jobs/answers/<job>.md`, newest
run only; its opening goes to the runner's report file, which the runner posts
as a quiet Activity notice.
"""

from __future__ import annotations

import os
from openjarvis.core.pronis import env as pronis_env
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import coder  # noqa: E402
from machine.name import NAME  # noqa: E402

ANSWERS = Path.home() / ".local" / "state" / "hai" / "jobs" / "answers"
SESSIONS = Path.home() / ".local" / "state" / "hai" / "jobs" / "sessions"
#: How much of the answer the Activity notice carries; the file has the rest.
NOTICE_CHARS = 400

#: Said ahead of the owner's prompt, so the model knows where it runs and what it can do.
FRAME = (
    "You are running unattended as a scheduled {name} background job named {job!r}, "
    "in the folder {workdir}. Nobody is watching: do not ask questions, do the task and "
    "answer with what you found or did. {access} Your answer is shown to the owner as a "
    "notice and kept in {answer}.\n\nThe task:\n\n"
)


def main() -> int:
    job = pronis_env("PRONIS_RUNNER_JOB", "prompt-job")
    prompt = pronis_env("PRONIS_JOB_PROMPT", "").strip()
    tier_name = pronis_env("PRONIS_JOB_MODEL", "")
    workdir = Path(pronis_env("PRONIS_JOB_WORKDIR") or Path.home())
    edits = pronis_env("PRONIS_JOB_EDITS") == "1"
    if not prompt or not tier_name:
        print(f"{job}: no prompt or no model in the environment", file=sys.stderr)
        return 2
    if not workdir.is_dir():
        print(f"{job}: no folder at {workdir}", file=sys.stderr)
        return 2
    answer_path = ANSWERS / f"{job}.md"
    access = ("You may read and change files in that folder." if edits
              else "You may read files in that folder but not change them.")
    framed = FRAME.format(name=NAME, job=job, workdir=workdir, access=access, answer=answer_path) + prompt
    try:
        catalogue = coder.load_catalogue()
        tier = catalogue.tier(tier_name)
        if tier.runner == "ctx" and not edits:
            # One completion with no tools, and a read-only ctx run shows no file of its own:
            # the files the prompt names are all it can read, so they go in whole.
            framed += "\n\nThe files the task names, from that folder:\n\n" + coder.ctx_context(
                coder.ctx_paths(prompt, workdir), workdir, scale=coder.ctx_scale(tier.model))
        step = coder.run_tier(tier, framed, cwd=workdir,
                              session_dir=SESSIONS / job, read_only=not edits,
                              monitor=catalogue.monitor)
    except coder.CoderError as err:
        print(f"{job}: {err}", file=sys.stderr)
        return 1
    text = (step.text or "").strip()
    ANSWERS.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ANSWERS, prefix=f".{job}.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    os.replace(tmp, answer_path)
    report = pronis_env("PRONIS_JOB_REPORT")
    if report and text:
        short = text if len(text) <= NOTICE_CHARS else text[:NOTICE_CHARS].rstrip() + "…"
        Path(report).write_text(f"{short}\n\nWhole answer: {answer_path}", encoding="utf-8")
    if not step.ok:
        print(f"{job}: the {tier_name} run did not finish cleanly", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
