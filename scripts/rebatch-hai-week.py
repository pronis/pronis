#!/usr/bin/env python3
"""Regroup the `### HAI OS build week` block of Conductor.md into ordered batches.

conductor runs the note top to bottom, one line per task, and treats headings as
prose — so "do one thing whole, check it, then the next" is expressed purely by
order plus a closing gate task per batch. This script rewrites the block: every
existing task line is kept verbatim and moved under its batch heading, a gate
task is appended to each batch, and any task that cannot run from a conductor
child is set apart with a note. Idempotent: running it twice yields the same file.

Usage: python3 rebatch-hai-week.py [~/Documents/vault/Conductor.md]
"""
import re
import sys
from pathlib import Path

NOTE = Path(sys.argv[1] if len(sys.argv) > 1 else "~/Documents/vault/Conductor.md").expanduser()
START = "### HAI OS build week"
GATE_RE = re.compile(r"^- \[.\] (?:\w+ )?\S+ \| Batch \w+ gate")
BATCH_HEAD = re.compile(r"^#### Batch \d+ — |^#### Not for conductor")

R = "~/Documents/GitHub/"
GATE_COMMON = (
    "Read ~/Documents/GitHub/hai-os/RULES.md first. The batch above is finished when this passes, not before. "
    "(1) Run this repo's full gate (`./.conductor-check`) and quote its closing line verbatim. "
    "(2) Read PROGRESS.md; for every task of this batch marked done, re-run the observable its own line "
    "names (the test file, the benchmark, the command) and confirm it holds NOW, after every later commit — "
    "list each as holds / does not hold, with the output line. "
    "(3) Anything that does not hold: fix it in one commit if it is small and clearly this repo's; otherwise "
    "report it blocked with the exact failing output — never mark it fixed. "
    "(4) Integration across the batch's tasks: {integration} "
    "(5) Append a section to BATCH.md at the repo root: what landed (commit hashes), what stays unverified and "
    "why, what later batches may rely on, decisions only the owner can take. Commit. "
    "If everything holds and nothing changed besides BATCH.md, say so in the summary."
)

# (heading, repo for the gate, integration check, [task-key, ...]); a key is the title up to ':'.
BATCHES = [
    ("Batch 0 — Foundations: contract tests, spec close, hardware profile", R + "hai-os",
     "the contract tests import from the current evolve HEAD and pass; A1's Spec 1 paragraph is closed; "
     "machine/PROFILE.md exists and quotes real command output.",
     ["Contract tests", "Surface A1", "Machine D1"]),
    ("Batch 1 — Engine security P0 (EvolveJarvis, patches #2–#5, #10, #11)", R + ".wt/evolve",
     "every landed patch has a PATCHES.md row with its commit hash; run the gate once with the flags off "
     "(upstream behaviour) and once with them on (tests/security), quoting both counts; THREAT_MODEL.md names "
     "every gate that actually exists in the tree, no more.",
     ["Engine E1", "Engine E2", "Engine E3", "Engine E4", "Engine E5", "Engine E6", "Engine E12", "Engine E13"]),
    ("Batch 2 — Engine wiring (router, stdio MCP, ACP client + hand, dsh probe, streaming speech)", R + ".wt/evolve",
     "drive one session from the E9 ACP client through the E10 hand (real omp if reachable, else the fake "
     "agent) with one deny and one allow round-trip; confirm E7's escalation hook only consumes the verdict "
     "shape RULES.md names and invents none of its own.",
     ["Engine E15", "Engine E7", "Engine E8", "Engine E9", "Engine E10", "Engine E14", "Engine E11", "Voice V2"]),
    ("Batch 3 — Context manager (hai-context: proxy, scroll, budgets, benchmark, cloud lane, memory)", R + "hai-context",
     "one scripted long session through the proxy chain B1→B2→B3→B4 with the fake upstream, the token "
     "required on the port, the R10 benchmark re-run with its per-section numbers quoted, and one cloud-bound "
     "request through B7/B8 against the fake upstream showing the descriptor emitted and the fence applied; "
     "W1's fake anneal server registers and the pinned continuity block appears in one proxied request.",
     ["Context B1", "Context B2", "Context B3", "Context B4", "Context B5", "Context B6", "Context B7",
      "Context B8", "Context B9", "Memory W1"]),
    ("Batch 4 — Surface (hai-surface: AG-UI gateway, cockpit, face, native window, panels, log)", R + "hai-surface",
     "feed the A2 gateway from the fake event source and drive cockpit, face and one A8 panel headless in one "
     "call; screenshots are real renders (size well above the blank threshold RULES names); the approval "
     "card round-trips against a fake approvals endpoint.",
     ["Surface A2", "Surface A3", "Surface A4", "Surface A5", "Surface A10", "Surface A6", "Surface A7",
      "Surface A8", "Surface A9"]),
    ("Batch 5 — Senses (hai-senses: ingest, adapters, triage, gates, context files, Matrix)", R + "hai-senses",
     "one synthetic event from each adapter travels adapter → C1 daemon (token required) → C5 triage table "
     "and lands with a tier, a score and a one-sentence reason; the C6/C7 gates each block once and pass once; "
     "C8's context files respect their budgets.",
     ["Senses C1", "Senses C2", "Senses C3", "Senses C4", "Senses C5", "Senses C6", "Senses C7", "Senses C8",
      "Senses M1"]),
    ("Batch 6 — Research and know-how (hai-research: search, wiki, operator, dispatcher, vetter, seed, knowledge)", R + "hai-research",
     "one question runs R1 → R2 page → R3 panel end to end on fakes with every claim graded; R4 returns all "
     "three verdicts on the synthetic seed and the in-run trigger fires once; R5 rejects each violation class; "
     "R8's install dry-run lists exactly the seed set and every seed SKILL.md parses; KN1's fake-vault index "
     "excludes Data Mining/ and KN2's `hai-changes since` lists the fake passes.",
     ["Research R1", "Research R2", "Research R3", "Research R4", "Research R5", "Research R6", "Research R7",
      "Research R8", "Knowledge KN1", "Knowledge KN2"]),
    ("Batch 7 — Texting corpus (hai-texting: store, parsers, index, fence, distillation)", R + "hai-texting",
     "synthetic exports for every parsed source run K2 → K1 corpus → K3 index in one command; taint present "
     "on every non-owner row; the K4 retrieval fence test passes; RUNBOOK.md is followable cold — read it as "
     "the owner would and list any step it leaves implicit.",
     ["Texting K1", "Texting K2", "Texting K3", "Texting K4", "Texting K5", "Texting K6"]),
    ("Batch 8a — Hands (hai-hands: desktop-control MCP server)", R + "hai-hands",
     "under Xvfb, spawn a window, drive it, assert the result; the blocklist refuses a blocked class; every "
     "input tool is marked destructive.",
     ["Hands H1"]),
    ("Batch 8b — Voice (hai-voice: pipeline sidecar)", R + "hai-voice",
     "file-in file-out round-trip on a synthetic clip with the timings quoted.",
     ["Voice V1"]),
    ("Batch 9 — Composition root (hai-os: memory policy, background, policy, alignment, machine)", R + "hai-os",
     "one BG1 tick runs against all fakes with W2's policy, BG2's gates and P1's hooks in the loop; hai-doctor "
     "runs and its JSON parses; install.sh dry-run prints; the contract tests are still green against the "
     "evolve HEAD as it stands after batches 1–2.",
     ["Memory W2", "Background BG1", "Background BG2", "Policy P1", "Alignment AL1", "Alignment AL2", "Alignment AL3", "Machine D3", "Machine D2",
      "Machine D4", "Machine D5", "Machine D6", "Knowledge KN3", "Alignment AL4"]),
]
REPORT = ["Week report"]

# Model per task (conductor passes the word to `claude --model`; sonnet is the default and
# carries no word). fable: security patches inside the upstream tree and the policy layers
# whose shape everything else consumes. opus: substantial multi-file builds and every gate.
# The rest is sonnet.
FABLE = {"Engine E1", "Engine E3", "Engine E9", "Engine E12", "Research R4", "Research R2", "Context B3"}
OPUS = {"Contract tests", "Surface A1", "Surface A2", "Surface A4", "Surface A7", "Surface A10",
        "Context B1", "Context B2", "Context B7", "Context B8", "Senses C1", "Senses C5",
        "Engine E2", "Engine E4", "Engine E5", "Engine E7", "Engine E10", "Engine E14", "Voice V2",
        "Research R3", "Research R6", "Research R8", "Texting K2", "Hands H1", "Voice V1",
        "Background BG1", "Memory W2", "Machine D5", "Machine D6", "Week report", "HAI OS blueprint",
        "Engine E15", "Knowledge KN3", "Alignment AL4"}
GATE_MODEL = {"1": "fable"}  # security batch; every other gate is opus
MODEL_RE = re.compile(r"^(- \[.\] )(?:(\w+) )?(?=[~/])")


def with_model(line, model):
    """Set or clear the model word; everything after the repo path is untouched."""
    word = "" if model in (None, "sonnet") else model + " "
    return MODEL_RE.sub(lambda m: m.group(1) + word, line, count=1)


def model_for(k):
    return "fable" if k in FABLE else "opus" if k in OPUS else "sonnet"
INTERACTIVE = ["HAI OS blueprint"]  # writes the vault — read-only from a child (RULES.md, RUN-26)

PROSE_ADD = (
    "Batches run in order, one repo each; every batch ends with a gate task that re-verifies the whole batch "
    "before the next begins. conductor has no conditional: a failed gate is recorded `- [-]` and the next batch "
    "still runs, in its own repo, so batches are ordered by dependency and each task states its premise as a "
    "check. Per-task, every repo's `.conductor-check` runs after each commit and reverts on failure."
)


def key(line):
    return line.split("|", 2)[1].strip().split(":")[0].strip()


def main():
    text = NOTE.read_text()
    lines = text.splitlines(keepends=True)
    s = next(i for i, l in enumerate(lines) if l.startswith(START))
    e = next(i for i in range(s + 1, len(lines)) if lines[i].startswith("### "))
    block = lines[s:e]
    head = block[0]
    prose = [l for l in block[1:] if l.strip() and not l.startswith(("- [", "#### ", "    - ")) and not GATE_RE.match(l)]
    tasks = [l for l in block if l.startswith("- [") and not GATE_RE.match(l)]
    by_key = {}
    for l in tasks:
        k = key(l)
        assert k not in by_key, f"duplicate task key {k}"
        by_key[k] = l
    if PROSE_ADD not in "".join(prose):
        prose.append(PROSE_ADD + "\n")

    out = [head, "\n", *[p if p.endswith("\n") else p + "\n" for p in prose]]
    used = set()
    for n, (title, repo, integ, keys) in enumerate(BATCHES):
        out += ["\n", f"#### {title}\n"]
        for k in keys:
            out.append(with_model(by_key[k], model_for(k))); used.add(k)
        num = title.split(" — ")[0].replace("Batch ", "")
        out.append(f"- [/] {GATE_MODEL.get(num, 'opus')} {repo} | Batch {num} gate — {title.split(' — ')[1].split(' (')[0].split(':')[0]} | "
                   + GATE_COMMON.format(integration=integ) + "\n")
    out += ["\n", "#### Batch 10 — Week report (runs last)\n"]
    for k in REPORT:
        out.append(with_model(by_key[k], model_for(k))); used.add(k)
    out += ["\n", "#### Not for conductor — needs an interactive session\n"]
    for k in INTERACTIVE:
        out.append(with_model(by_key[k], model_for(k))); used.add(k)
        out.append("    - cannot run from a conductor child: it writes the vault, which is read-only in the child sandbox (RULES.md, RUN-26). Run it in an interactive session.\n")
    out.append("\n")
    missing = [k for k in by_key if k not in used]
    if missing:
        # Tasks that were sitting in the block but are not HAI OS work: kept
        # verbatim, set apart, never silently dropped.
        out += ["#### Not HAI OS — queued earlier, left here unchanged\n"]
        for k in missing:
            out.append(by_key[k])
        out.append("\n")
    NOTE.write_text("".join(lines[:s] + out + lines[e:]))
    print(f"placed {len(used)} tasks in {len(BATCHES)} batches + report + interactive; "
          f"{len(BATCHES)} gate tasks written; {len(missing)} non-HAI task(s) set apart")


if __name__ == "__main__":
    main()
