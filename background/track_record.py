"""Fold the coding lane's ledger into one track record per skill (docs/coding-lane.md §7).

Every box appends its own attempts to `.hai-shared/usage/<hostname>.jsonl`; this
reads all of them, so both boxes fold the same record. A record is kept per
skill and per *context* — the task class, the model and the runner, or whichever
of those `tiers.toml [skills] context` names — because a skill proven on one
model for one kind of work is not thereby proven on another.

A context's state is decided by observables only:

- **trial**: fewer passes than the skill's threshold, or its last run failed;
- **ready**: enough passes, the last one passed, and the skill still sits in
  `staged/` waiting for the owner;
- **trusted**: enough passes, the last one passed, and the skill is in the
  owner's library.

A pass is a check that passed and a judge that said keep. Control runs — the
same task run once without its skill — never count as runs; they are what a
skill's pass rate is compared against, and a skill that does not beat them is
reported as adding nothing.

What comes out:

- one memoryfield page per skill, `generated_by: track_record`, filed under
  `pages/coding-lane/skill-trials/` (the index catches up from disk the next
  time it opens, D.35). The page is the owner's view of the record: he reads
  it in the memoryfield's Obsidian vault, and it says how to approve a skill
  that is ready. The page id carries a hash of its content, like every page
  `memory_write` makes, so a changed record is re-embedded rather than served
  under its old vector. Everything on a page is derived from the ledger —
  `written_at` and `host` are the latest row's, never this process's — so two
  boxes folding the same rows write byte-identical files and Syncthing has
  nothing to reconcile;
- one summary JSON per box (`~/.local/state/hai/coder/skills.json`). Nothing
  reads it since the cockpit's Skills tab went to the vault (D.58).

stdlib only, like the rest of `background/`.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

GENERATED_BY = "track_record"
CATEGORY = "coding-lane/skill-trials"
SOURCES = {
    "published": "published, from a marketplace plugin",
    "curated": "curated, from the owner's own library",
    "drafted": "drafted by the coding lane itself",
}
STANDING = {
    "trial": "on trial: it has not yet passed the {need} run(s) its source needs, or its last run failed",
    "ready": "ready: it passed the {need} run(s) a drafted skill needs and waits for the owner's approval",
    "trusted": "trusted: it passed the {need} run(s) its source needs, and its last run passed",
}
STATES = ("trial", "ready", "trusted")


@dataclass
class ContextRecord:
    """One skill's record in one context: counts, the last run, and the verdict on it."""

    context: dict[str, str]
    runs: int = 0
    passes: int = 0
    controls: int = 0
    control_passes: int = 0
    last_ok: bool = False
    last_at: str = ""
    last_reason: str = ""
    state: str = "trial"
    #: Its passes do not beat its controls in this context.
    adds_nothing: bool = False

    def line(self, skill: str) -> str:
        where = ", ".join(f"{k} {v}" for k, v in self.context.items()) or "every context"
        text = f"{skill}, {where}: {self.runs} runs, {self.passes} kept, {self.state}"
        if self.controls:
            text += f"; {self.control_passes} of {self.controls} kept without the skill"
            if self.adds_nothing:
                text += " (the skill adds nothing measured)"
        if self.runs and not self.last_ok:
            text += f"; last run failed: {self.last_reason[:160]}"
        return text


@dataclass
class SkillRecord:
    skill: str
    source: str
    staged: bool
    contexts: list[ContextRecord] = field(default_factory=list)
    last_at: str = ""
    last_host: str = ""
    #: Passes its source needs before it is trusted (`tiers.toml [skills] passes`).
    need: int = 0

    @property
    def state(self) -> str:
        """The best state any context reached: what the page leads with."""
        return max((c.state for c in self.contexts), key=STATES.index, default="trial")


def load_rows(directory: Path) -> list[dict]:
    """Every box's ledger, oldest first. A torn line or a row without the fields the
    fold reads is skipped, never a reason to lose the rest."""
    rows = []
    for path in sorted(directory.glob("*.jsonl")) if directory.is_dir() else ():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and isinstance(row.get("at"), str) and row.get("check") and row.get("verdict"):
                rows.append(row)
    return sorted(rows, key=lambda r: r["at"])


def fold(rows: list[dict], rules, staged: set[str]) -> dict[str, SkillRecord]:
    """`rules` is `coder.SkillRules`: `passes` by source, `context` fields."""
    records: dict[str, SkillRecord] = {}
    contexts: dict[tuple, ContextRecord] = {}
    for row in rows:
        skill = row.get("skill")
        if not isinstance(skill, str) or not skill:
            continue
        record = records.setdefault(skill, SkillRecord(skill, "", skill in staged))
        if row.get("skill_source"):
            record.source = str(row["skill_source"])
        record.last_at, record.last_host = row["at"], str(row.get("host") or "")
        context = {f: str(row.get(f) or "") for f in rules.context}
        key = (skill, *context.values())
        entry = contexts.get(key)
        if entry is None:
            entry = contexts[key] = ContextRecord(context)
            record.contexts.append(entry)
        ok = row["check"] == "pass" and row["verdict"] == "keep"
        if row.get("control"):
            entry.controls += 1
            entry.control_passes += ok
            continue
        entry.runs += 1
        entry.passes += ok
        entry.last_ok, entry.last_at, entry.last_reason = ok, row["at"], str(row.get("reason") or "")

    for name in staged - set(records):
        records[name] = SkillRecord(name, "drafted", True)
    for record in records.values():
        # A source the table does not know is held to the strictest threshold there is.
        need = record.need = rules.passes.get(record.source, max(rules.passes.values()))
        for entry in record.contexts:
            if not entry.runs or entry.passes < need or not entry.last_ok:
                entry.state = "trial"
            else:
                entry.state = "ready" if record.staged else "trusted"
            entry.adds_nothing = bool(
                entry.controls and entry.runs and entry.passes / entry.runs <= entry.control_passes / entry.controls
            )
    return dict(sorted(records.items()))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "skill"


def _frontmatter(data: dict) -> str:
    # The memoryfield's own shape (`memoryfield._dump_frontmatter`): flat, JSON-quoted.
    return "".join(f"{key}: {json.dumps(str(value))}\n" for key, value in data.items())


def render_page(record: SkillRecord) -> tuple[str, str]:
    """(page id, file text) for one skill, written for the owner reading it cold."""
    skill = record.skill
    lines = [
        f"How the skill `{skill}` has done in the coding lane, counted from the usage "
        "ledger of every box. The lane tries a skill on real tasks; a run counts as kept "
        "when the task's check passed and the judge said keep.",
        "",
        f"- **Where it came from:** {SOURCES.get(record.source, record.source or 'unknown')}.",
        f"- **Standing:** {STANDING[record.state].format(need=record.need)}.",
    ]
    if record.state == "ready" and record.staged:
        lines.append(
            f"- **To approve it**, move `~/.agents/skills/staged/{skill}` to "
            f"`~/.agents/skills/{skill}`. The next fold then calls it trusted."
        )
    if record.contexts:
        keys = list(record.contexts[0].context)
        lines += [
            "",
            "## By context",
            "",
            "A record is kept per context, because a skill proven with one model on one kind "
            "of task is not thereby proven on another. A control is the same task run once "
            "without the skill; a skill whose runs do no better than its controls adds nothing "
            "measured.",
            "",
            "| " + " | ".join([*(k.capitalize() for k in keys), "Runs", "Kept",
                               "Kept without the skill", "Standing"]) + " |",
            "|" + "---|" * (len(keys) + 4),
        ]
        for entry in record.contexts:
            control = f"{entry.control_passes} of {entry.controls}" if entry.controls else "no control yet"
            if entry.adds_nothing:
                control += " (adds nothing measured)"
            cells = [*(entry.context[k] or "any" for k in keys), str(entry.runs), str(entry.passes),
                     control, entry.state]
            lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
        failed = [e for e in record.contexts if e.runs and not e.last_ok]
        if failed:
            lines += ["", "## Last failures", ""]
            lines += [f"- {', '.join(e.context.values())}: {e.last_reason[:300]}" for e in failed]
    else:
        lines += ["", "Not run yet."]
    body = "\n".join(lines)
    front = {
        "title": f"skill trial: {skill}",
        "provenance": "tool_observed",
        "written_at": record.last_at,
        "host": record.last_host,
        "source": GENERATED_BY,
        "skill_name": skill,
        "category": CATEGORY,
        "generated_by": GENERATED_BY,
    }
    text = f"---\n{_frontmatter(front)}---\n\n{body.strip()}\n"
    return f"skill-trial-{_slug(skill)}-{hashlib.sha256(text.encode()).hexdigest()[:8]}", text


def write_pages(records: dict[str, SkillRecord], pages: Path) -> list[Path]:
    """Replace this fold's pages whole: write what changed, delete what went stale.
    Returns the files written; an unchanged record writes nothing. Stale pages are
    looked for anywhere under `pages`, so one filed before the category moves."""
    wanted = dict(render_page(r) for r in records.values() if r.contexts)
    folder = pages / CATEGORY
    folder.mkdir(parents=True, exist_ok=True)
    stale = [*pages.rglob("track-record-*.md"), *pages.rglob("skill-trial-*.md")]
    for old in stale:
        if old.stem not in wanted and f'generated_by: "{GENERATED_BY}"' in old.read_text(encoding="utf-8"):
            old.unlink()
    written = []
    for page_id, text in wanted.items():
        path = folder / f"{page_id}.md"
        if not path.exists():
            path.write_text(text, encoding="utf-8")
            written.append(path)
    return written


def write_summary(records: dict[str, SkillRecord], path: Path) -> None:
    summary = [
        {**asdict(r), "state": r.state, "lines": [c.line(r.skill) for c in r.contexts]}
        for r in records.values()
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(summary, indent=1), encoding="utf-8")
    tmp.replace(path)


def staged_names(roots) -> set[str]:
    """The skills sitting in a `drafted` root (`coder.SKILL_ROOTS`), waiting for the owner."""
    return {p.parent.name for root, source in roots if source == "drafted" for p in root.glob("*/SKILL.md")}


def main() -> int:
    """Fold every box's ledger with the shipped rules; write the pages and the summary."""
    import coder

    records = fold(load_rows(coder.USAGE), coder.load_catalogue().skills, staged_names(coder.SKILL_ROOTS))
    written = write_pages(records, coder.PAGES)
    write_summary(records, coder.SKILLS_SUMMARY)
    print(json.dumps({"skills": len(records), "pages_written": [p.name for p in written]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
