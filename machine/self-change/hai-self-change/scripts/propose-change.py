#!/usr/bin/env python3
"""Turn one change proposal into one parked conductor line, or reject it by name.

The mechanics of self-change are unattended; the merge is not. This script is the
seam between the two: it builds the line, validates it by importing the queue's own
``conductor.parse`` (never a second reading of that format), and appends it parked
so the owner is the one who starts it.

Stdlib only, and no import from this repo — the skill is copied into a skill
library, where nothing beside it is on the path.
"""
# self-check: python3 propose-change.py --self-check

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import sys
import tomllib
from pathlib import Path


def pronis_home(kind: str) -> Path:
    """A copy of `home()` in the engine's openjarvis/core/pronis.py: `<base>/pronis` if it exists, else `<base>/hai`."""
    base = Path.home() / {"config": ".config", "state": ".local/state", "share": ".local/share", "cache": ".cache"}[kind]
    return base / "pronis" if (base / "pronis").exists() else base / "hai"


# A copy of `env()` from the engine's openjarvis/core/pronis.py: this script ships in a plugin and runs on the system python.
def env(name: str, default: str | None = None) -> str | None:
    """`PRONIS_X` if set, else `HAI_X`, else `default`; "" counts as set."""
    prefix = "PRONIS_" if name.startswith("PRONIS_") else "HAI_"
    suffix = name.removeprefix(prefix)
    for key in (f"PRONIS_{suffix}", f"HAI_{suffix}"):
        if key in os.environ:
            return os.environ[key]
    return default


CONDUCTOR_PY = Path("~/Documents/GitHub/conductor/conductor.py").expanduser()


def vault() -> Path:
    """The owner's vault, read per call: `PRONIS_VAULT`, else `private = "..."` in
    ~/.config/pronis/vaults.toml, else ~/Documents/vault. A copy of background/vault_paths.py's
    `private()`, because this skill is copied where nothing of the repo is on the path."""
    try:
        cfg = tomllib.loads(Path(env("PRONIS_VAULTS_FILE") or str(pronis_home("config") / "vaults.toml"))
                            .expanduser().read_text(encoding="utf-8"))
    except FileNotFoundError:
        cfg = {}
    return Path(env("PRONIS_VAULT") or cfg.get("private") or "~/Documents/vault").expanduser()


GATE = "./.conductor-check"
NEEDS_OWNER = "needs-owner"
HEADING = "### Dream proposals"
# A change at one of these boundaries is the owner's to start, whatever the
# proposal says about it (skill: "Constraints").
TRUST_WORDS = re.compile(
    r"(?i)\b(approval|approves?|taint|tainted|egress|credential|credentials|secret|secrets"
    r"|password|api[ _-]?key)\b"
)
WEAKENS = re.compile(
    r"(?i)(skip|skipping|disable|weaken|relax|loosen|bypass|drop|remove)\b[^.]{0,60}"
    r"\b(gate|check|conductor-check|test|tests|floor)\b|--no-verify|-p\s+no:randomly"
)
OBSERVABLE_TAG = "Observable:"
GATE_TAG = "Gate:"


class ProposalRejected(Exception):
    """A proposal that must not become a queue line. ``reason`` names the class."""

    def __init__(self, reason: str, detail: str) -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(f"{reason}: {detail}")


def load_parse(conductor_py: Path = CONDUCTOR_PY):
    """The queue's own line parser, imported from the queue."""
    if not conductor_py.exists():
        raise ProposalRejected("conductor-missing", f"no {conductor_py}")
    spec = importlib.util.spec_from_file_location("conductor", conductor_py)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.parse


def prompt_text(
    *,
    repo: str,
    files: list[str],
    change: str,
    observable: str,
    gate: str = GATE,
    patch_row: str | None = None,
) -> str:
    """The cold prompt: what to change, where, how it is gated, what proves it."""
    parts = [
        f"In {repo}, {change.strip().rstrip('.')}.",
        f"Files: {', '.join(files)}.",
    ]
    if patch_row:
        parts.append(f"PATCHES.md row: {patch_row.strip().rstrip('.')}.")
    parts += [
        f"{GATE_TAG} run `{gate}` from the repo root and quote its closing line.",
        f"{OBSERVABLE_TAG} {observable.strip().rstrip('.')}.",
    ]
    return " ".join(parts)


def validate(repo: str, title: str, prompt: str, *, parse=None) -> str:
    """Return the parked line, or raise ``ProposalRejected`` with the reason."""
    for name, value in (("repo", repo), ("title", title), ("prompt", prompt)):
        if not value.strip():
            raise ProposalRejected("missing-field", f"{name} is empty")
        if "\n" in value:
            raise ProposalRejected(
                "multiline", f"{name} contains a newline — a task line is one line"
            )
    if "|" in repo or "|" in title:
        raise ProposalRejected("pipe-in-field", "`|` separates the cells; it cannot appear in one")
    if repo[:1] not in "~/":
        raise ProposalRejected("bad-repo", f"{repo!r} is not an absolute or ~ path")
    here = vault()
    if Path(repo).expanduser() == here or here in Path(repo).expanduser().parents:
        raise ProposalRejected("writes-vault", f"{repo} is inside the vault")
    if str(here) in prompt or str(here).replace(str(Path.home()), "~", 1) in prompt:
        raise ProposalRejected("writes-vault", "the prompt sends the task into the vault")
    if GATE not in prompt:
        raise ProposalRejected("no-gate", f"the prompt never names `{GATE}`")
    weakened = WEAKENS.search(prompt)
    if weakened:
        raise ProposalRejected("weakens-gate", f"the prompt says {weakened.group(0)!r}")
    if OBSERVABLE_TAG not in prompt:
        raise ProposalRejected("no-observable", f"the prompt carries no `{OBSERVABLE_TAG}` clause")
    if Path(repo).name == "EvolveJarvis" and "PATCHES.md" not in prompt:
        raise ProposalRejected("no-patches-row", "an engine change needs a PATCHES.md row")
    boundary = TRUST_WORDS.search(f"{title} {prompt}")
    if boundary and NEEDS_OWNER not in title:
        raise ProposalRejected(
            "needs-owner", f"touches {boundary.group(0)!r}; put {NEEDS_OWNER!r} in the title"
        )

    line = f"- [/] {repo} | {title} | {prompt}"
    parse = parse or load_parse()
    # Parked lines are invisible to the parser by design, so round-trip the
    # unparked form: what the owner will actually run is what gets validated.
    tasks = list(parse(line.replace("- [/] ", "- [ ] ", 1)))
    if len(tasks) != 1:
        raise ProposalRejected("unparseable", "conductor.parse yields no task for this line")
    _, _, got_repo, got_title, got_prompt = tasks[0]
    expected = (Path(repo).expanduser(), title.strip(), prompt.strip())
    if (got_repo, got_title, got_prompt) != expected:
        raise ProposalRejected(
            "unparseable", f"round-trip changed the cells: {got_title!r} | {got_prompt!r}"
        )
    return line


def append_parked_line(note: Path, line: str) -> str:
    """Append under the note's top `###` heading. Same shape as the dream tick's own."""
    text = note.read_text() if note.exists() else f"{HEADING}\n"
    lines = text.splitlines()
    for index, existing in enumerate(lines):
        if existing.startswith("### "):
            lines.insert(index + 1, line)
            break
    else:
        lines += [HEADING, line]
    note.write_text("\n".join(lines) + "\n")
    return line


def propose(
    *,
    repo: str,
    title: str,
    files: list[str],
    change: str,
    observable: str,
    gate: str = GATE,
    patch_row: str | None = None,
    parse=None,
) -> str:
    return validate(
        repo.strip(),
        title.strip(),
        prompt_text(
            repo=repo.strip(),
            files=files,
            change=change,
            observable=observable,
            gate=gate,
            patch_row=patch_row,
        ),
        parse=parse,
    )


SELF_CHECK_CASE = dict(
    repo="~/.local/share/pronis/root/context",
    title="Cache the embedding call",
    files=["src/context/memory/plugin.py", "tests/test_plugin.py"],
    change="memoise the embedding call so a repeated query does not re-embed",
    observable="pytest tests/test_plugin.py prints one more passing test than it does now",
)


def self_check() -> int:
    """Round-trip one proposal, and prove one rejection. Prints why on failure."""
    line = propose(**SELF_CHECK_CASE)
    if not line.startswith("- [/] "):
        print(f"FAIL: not parked — {line}", file=sys.stderr)
        return 1
    try:
        propose(**{**SELF_CHECK_CASE, "change": "widen the egress allowlist"})
    except ProposalRejected as rejected:
        if rejected.reason != "needs-owner":
            print(f"FAIL: expected needs-owner, got {rejected.reason}", file=sys.stderr)
            return 1
    else:
        print("FAIL: a trust-boundary change was accepted unparked", file=sys.stderr)
        return 1
    print(f"OK: {line}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", help="absolute or ~ path of the repo the task runs in")
    ap.add_argument("--title", help=f"short title; carries {NEEDS_OWNER!r} at a trust boundary")
    ap.add_argument("--file", dest="files", action="append", default=[], help="repeatable")
    ap.add_argument("--change", help="one sentence: what the task must do")
    ap.add_argument("--observable", help="what proves it, re-runnable by a cold reader")
    ap.add_argument("--gate", default=GATE)
    ap.add_argument("--patch-row", help="required when the repo is the engine fork")
    ap.add_argument("--note", type=Path, default=vault() / "Conductor.md", help="the conductor note")
    ap.add_argument("--dry-run", action="store_true", help="print the line, write nothing")
    ap.add_argument("--self-check", action="store_true")
    args = ap.parse_args(argv)
    if args.self_check:
        return self_check()
    missing = [n for n in ("repo", "title", "change", "observable") if not getattr(args, n)]
    if missing or not args.files:
        ap.error(f"missing: {', '.join(missing + ([] if args.files else ['file']))}")
    try:
        line = propose(
            repo=args.repo,
            title=args.title,
            files=args.files,
            change=args.change,
            observable=args.observable,
            gate=args.gate,
            patch_row=args.patch_row,
        )
    except ProposalRejected as rejected:
        print(f"rejected — {rejected}", file=sys.stderr)
        return 2
    if args.dry_run:
        print(line)
        return 0
    append_parked_line(args.note, line)
    print(f"parked in {args.note}: {line}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
