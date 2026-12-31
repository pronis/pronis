#!/usr/bin/env python3
"""One short plain-text answer to "is my box up to date, and is anything broken?".

The local chat model's `system_status` tool prints `summary()`. It reads what
the existing readers already keep on disk (git_sync's fetched refs and its dry
run, the notice state, setup_state, the other boxes' snapshots) and runs the
doctor, whose probes only read, to refresh its report. It never fetches or
restarts, and asking twice changes nothing but the doctor report's time. Nothing is parsed a second time here: each reader is called and
its answer turned into sentences.

The reader is a 4B model, so the answer is capped at `LIMIT` characters even when
everything fails: problems come first, parts that are fine collapse to one line,
long lists end in "and N more". A reader that fails becomes one sentence, so the
tool always answers.

    engine/.venv/bin/python machine/system/status.py
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# None of these directories is a package; the readers are imported the way
# their other callers do (engine_config.py puts background/ on the path, git_sync.py the root).
for _dir in (ROOT, ROOT / "machine/sync", ROOT / "machine/install", ROOT / "machine/doctor",
             ROOT / "background", ROOT / "senses/src"):
    if str(_dir) not in sys.path:
        sys.path.insert(0, str(_dir))

import doctor  # noqa: E402
import git_sync  # noqa: E402
import observe  # noqa: E402
import setup_state  # noqa: E402
from senses import context_files  # noqa: E402
from machine import notify  # noqa: E402
from machine.name import NAME  # noqa: E402

#: What the small model can take in one tool answer.
LIMIT = 1500
#: The doctor's launcher (it re-execs under the engine venv) and how long a run may take.
DOCTOR = ROOT / "machine/doctor/doctor"
DOCTOR_TIMEOUT_S = 30
#: surface's interpreter: the tab row and the card are read with the cockpit's own code.
SURFACE_PY = ROOT / "surface/.venv/bin/python"
SURFACE_TIMEOUT_S = 10
#: Lines per list before "and N more".
MAX_ITEMS = 4
#: Words in a `part` guess that name no program ("the omp tab" looks for omp).
_FILLER = {"the", "tab", "tabs", "panel", "part", "not", "and", "open", "broken", "will", "won"}
#: git_sync's dry-run line for anything stale (units, bridges), as stack.py's refresh reads it.
WOULD = re.compile(r"^([\w@.-]+): would ")
#: Slug in a `git_sync:<repo>:<slug>` notice key (git_sync.NOTICE_MARKERS) as a phrase.
NOTICE_PHRASES = {
    "conflict": "has a conflict that needs a person",
    "busy": "is stuck behind an operation or local changes",
    "fetch-failed": "could not fetch",
    "push-failed": "could not push",
    "detached": "is on a detached HEAD",
    "restart-failed": "could not restart a unit",
    "deps-failed": "could not sync its dependencies",
    "asleep": "is not answering (the server is probably asleep)",
}


def _span(seconds: float) -> str:
    seconds = max(0, int(seconds))
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'s' if n != 1 else ''}"
    return "under a minute"


def _ago(seconds: float) -> str:
    span = _span(seconds)
    return "just now" if span == "under a minute" else f"{span} ago"


def _more(items: list[str], limit: int = MAX_ITEMS) -> list[str]:
    return items if len(items) <= limit else [*items[:limit], f"and {len(items) - limit} more."]


def _count(repo: Path, rng: str) -> int:
    return int(git_sync.git(repo, "rev-list", "--count", rng))


def _repo_state(repo: Path) -> tuple[bool, str]:
    """(is a problem, sentence) from the refs git_sync fetched; never fetches itself."""
    name = repo.name
    try:
        branch = git_sync.git(repo, "rev-parse", "--abbrev-ref", "HEAD")
        if branch == "HEAD":
            return True, f"{name} is on a detached HEAD, so it is not synced."
        # git_sync compares against `<remote>/<branch>`, not @{u}: no branch here sets an upstream.
        remote = git_sync.remote_of(repo)
        if remote is None:
            return True, f"{name} has no server to sync with, so it is not synced."
        theirs = f"{remote}/{branch}"
        waiting, unpushed = _count(repo, f"HEAD..{theirs}"), _count(repo, f"{theirs}..HEAD")
    except git_sync.GitError:
        return True, f"{name} has no copy of its branch on the server to compare with, so it is not synced."
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return True, f"{name} could not be read ({type(exc).__name__})."
    parts = []
    if waiting:
        parts.append(f"{waiting} new commit{'s' if waiting != 1 else ''} waiting to arrive")
    if unpushed:
        parts.append(f"{unpushed} commit{'s' if unpushed != 1 else ''} not pushed yet")
    return (True, f"{name} has {' and '.join(parts)}.") if parts else (False, "")


def _last_sync() -> str:
    try:
        done = git_sync.systemctl("show", "pronis-git-sync.service", "-p", "ExecMainExitTimestamp",
                                  "--value")
    except (OSError, subprocess.SubprocessError):
        return "The last git sync run could not be read (systemctl is not available)."
    stamp = done.stdout.strip()
    return f"The last git sync run ended {stamp}." if stamp else "The git sync has never run."


def _stale_lines() -> list[str]:
    """git_sync's own dry run, the check the cockpit's restart item uses. With
    dry_run=True restart_stale only runs `systemctl show`, `git diff` and file
    reads: every restart, uv sync, build and write sits behind `not dry_run`."""
    return git_sync.restart_stale(ROOT, dry_run=True)


def _updates() -> tuple[list[str], list[str]]:
    problems: list[str] = []
    try:
        repos = git_sync.repos(ROOT)
    except OSError as exc:
        return [f"The repositories could not be listed ({type(exc).__name__})."], []
    states = [_repo_state(r) for r in repos]
    bad = [line for is_bad, line in states if is_bad]
    problems += _more(bad)
    fine = [] if bad or not states else [f"All {len(states)} repositories are level with the server."]
    if bad and (level := len(states) - len(bad)):
        fine.append(f"The other {level} repositories are level with the server.")
    sync = _last_sync()
    (fine if sync.startswith("The last git sync run ended") else problems).append(sync)

    try:
        units = [m.group(1) for line in _stale_lines() if (m := WOULD.match(line))]
    except (OSError, subprocess.SubprocessError, ValueError, git_sync.GitError) as exc:
        problems.append(f"Which units run old code could not be checked ({type(exc).__name__}).")
        return problems, fine
    if units:
        problems.append(f"{len(units)} running unit{'s' if len(units) != 1 else ''} still use old code "
                        f"({', '.join(units[:MAX_ITEMS])}{', ...' if len(units) > MAX_ITEMS else ''}); "
                        "use the circular-arrow button in the cockpit header, 'Restart what changed and reload'.")
    else:
        fine.append("Every running unit runs the current code.")
    return problems, fine


def _notices() -> list[str]:
    try:
        state = json.loads(Path(notify.STATE_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        return ["The list of recorded sync problems could not be read."]
    if not isinstance(state, dict):
        return ["The list of recorded sync problems could not be read."]
    lines = []
    for key in sorted(k for k in state if k.startswith("git_sync:")):
        _, repo, slug = (key.split(":", 2) + ["", ""])[:3]
        what = NOTICE_PHRASES.get(slug, f"reported '{slug}'")
        lines.append(f"The server {what}." if repo == "_server" else f"{repo} {what}.")
    return _more(lines)


def _run_doctor(path: Path) -> None:
    """A fresh doctor report: nothing else runs the doctor after install, so the one
    on disk can be days old. Its probes only read (a few seconds, most of it the engine's own doctor); a run that
    fails or hangs leaves the last report, whose age the answer states."""
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        subprocess.run([str(DOCTOR), "--json", str(path)], capture_output=True, timeout=DOCTOR_TIMEOUT_S,
                       check=False)


def _health() -> tuple[list[str], list[str]]:
    path = Path(doctor.DEFAULT_JSON)
    _run_doctor(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        rows = data["parts"]
    except FileNotFoundError:
        return ["The doctor has not run, so part health is unknown."], []
    except (OSError, ValueError, KeyError, TypeError):
        return ["The doctor's report could not be read."], []
    try:
        written = datetime.strptime(data["generated_at"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except (KeyError, ValueError, TypeError):
        written = path.stat().st_mtime
    age = _ago(time.time() - written)
    # A part the owner switched off reads as a fault otherwise, and the model then
    # tells him to turn it back on (2026-11-13).
    off = [f"{r.get('name', '?')} is turned off on this box on purpose: the owner's choice, "
           "not a fault. Do not suggest turning it on unless he asks." for r in rows if r.get("off")]
    # An optional program never installed (Claude Code, omp) is a note beside the health, never a fault.
    # The engine's own doctor rows use `missing` for its warnings: advice, not an uninstalled program.
    off += [f"{r.get('name', '?')} is advice from the engine's own doctor, not a fault."
            if doctor.is_engine_row(str(r.get("name", ""))) else
            f"{r.get('name', '?')} is missing: optional programs never installed on this box, not a fault."
            for r in rows if r.get("status") == doctor.MISSING]
    bad = [r for r in rows if r.get("status") in (doctor.IMPAIRED, doctor.ABSENT) and not r.get("off")]
    lines = [f"{r.get('name', '?')} is {r['status']}." for r in bad]
    if off and not lines:
        return [], [f"The doctor checked {age}."] + off
    if lines:
        lines += off
        # Only the names here: the detail is one more call away, so it is never
        # in the model's prompt unless asked for.
        return _more(lines), [(f"The doctor checked {age}. For why a part is down, call "
                               "system_status again with `part` set to its name.")]
    return [], [f"The doctor found all {len(rows)} parts up, {age}."]


def _setup() -> tuple[list[str], list[str]]:
    try:
        steps = setup_state.read()["steps"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"Setup progress could not be read ({type(exc).__name__})."], []
    todo = [s for s in steps if not s.get("ok")]
    lines = []
    for s in todo:
        fix = f" To fix: {str(s['fix'])[:100]}." if s.get("fix") else ""
        lines.append(f"Setup step '{s.get('label')}' is not done.{fix}")
    return (_more(lines), []) if lines else ([], ["Setup is complete."])


def _other_boxes() -> list[str]:
    # observe.boxes() sums sensors of every kind; an unexpected shape in any
    # snapshot there must cost only this section.
    try:
        hosts = observe.boxes()["hosts"]
    except Exception:  # noqa: BLE001 - one section's guard, the tool must always answer
        return ["The other boxes' reports could not be read."]
    me = os.uname().nodename
    lines = []
    for h in hosts:
        if h["host"] == me:
            continue
        try:
            when = _ago(time.time() - datetime.fromisoformat(h["generated"]).timestamp())
            lines.append(f"The box {h['host']} last reported {when}.")
        except (KeyError, ValueError, TypeError):
            lines.append(f"The box {h['host']} has a report with no readable time.")
    return _more(lines)


def _surface(module: str, flag: str) -> object | None:
    """A JSON answer from one of surface's readers, or None when it cannot be had."""
    try:
        run = subprocess.run([str(SURFACE_PY), "-m", module, flag], capture_output=True, text=True,
                             timeout=SURFACE_TIMEOUT_S, check=False)
        return json.loads(run.stdout) if run.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _machine() -> list[str]:
    """The senses adapter's last poll (`senses/adapters/machine.py`), then the card."""
    vitals = dict(context_files.read_context()).get("machine")
    if not vitals or not {"cpu_temp_c", "cpu_pct"} <= vitals.keys():
        line = "The machine's readings (temperature, load) are not available."
    else:
        line = f"The CPU is at {vitals['cpu_temp_c']} °C and {vitals['cpu_pct']}% busy"
        line += f", memory {vitals['ram_pct']}% used." if "ram_pct" in vitals else "."
        age = time.time() - float(vitals.get("written_at") or 0)
        if age > 60:
            line += f" (Read {_ago(age)}.)"
    gpu = _surface("surface.gpu", "--now")
    if not isinstance(gpu, dict) or "card" not in gpu:
        return [line, "The GPU could not be read."]
    if gpu["card"] != "active":
        return [line, "The GPU is asleep." if gpu["card"] == "suspended" else f"The GPU is {gpu['card']}."]
    held = [f"{h['name']} for {_span(h['for_s'])}" if h.get("for_s") is not None else h["name"]
            for h in gpu.get("holders", [])[:MAX_ITEMS]]
    text = "The GPU is on" + (f", held by {' and '.join(held)}" if held else "")
    text += "; the local model is generating now." if gpu.get("busy") else "."
    return [line, text]


def _task(tab: dict) -> str:
    # Claude Code leads its pane title with a status glyph (✳, a braille spinner).
    return re.sub(r"^[^\w(\"']+", "", str(tab.get("task") or "")).strip()


def _program(tab: dict) -> str:
    return str(tab.get("title") or tab.get("key") or "a tab").split(" — ")[0]


def _tabs_now() -> tuple[list[str], list[dict]]:
    tabs = _surface("surface.terminals.records", "--tabs")
    if not isinstance(tabs, list):
        return ["The agent tabs could not be read."], []
    if not tabs:
        return ["No agent tab is open."], []
    count = {s: sum(1 for t in tabs if t.get("state") == s) for s in ("waiting", "working", "done")}
    waiting = [f"{_program(t)}: {_task(t)}" if _task(t) else _program(t)
               for t in tabs if t.get("state") == "waiting"][:MAX_ITEMS]
    parts = []
    if count["waiting"]:
        parts.append(f"{count['waiting']} waiting for the owner ({'; '.join(waiting)})")
    else:
        parts.append("none waiting for the owner")
    parts += [f"{count[s]} {s}" for s in ("working", "done") if count[s]]
    other = len(tabs) - sum(count.values())
    if other:
        parts.append(f"{other} with no state")
    head = f"{len(tabs)} agent tab{'s are' if len(tabs) != 1 else ' is'} open: {', '.join(parts)}."
    return [head, "For each tab's title and how long, call system_status with `part` set to `tabs`."], tabs


def _shutdown(tabs: list[dict]) -> list[str]:
    """Whether a shutdown is armed and what holds it (`surface.shutdown --now`);
    unarmed with a daily time, which tabs would hold it if it came now, since a small
    model told only "none armed" answers "nothing holds it" while tabs are working."""
    state = _surface("surface.shutdown", "--now")
    if not isinstance(state, dict) or "armed" not in state:
        return ["Whether a shutdown is armed could not be read."]
    if not state["armed"]:
        if not state.get("at"):
            return ["No shutdown is armed now and no daily shutdown time is set."]
        # A shell's quiet command shows as working on its tab but holds no shutdown.
        busy = [t for t in tabs if t.get("state") in ("working", "waiting") and t.get("key") != "shell"]
        if busy:
            would = (f"agent tabs working or waiting now would hold it: "
                     f"{' and '.join(_holder(t) for t in busy[:MAX_ITEMS])}")
        else:
            would = "no agent tab is working or waiting now, so none would hold it"
        return [f"No shutdown is armed now; the daily shutdown time is {state['at']}. If it came now,"
                f" {would}; someone using the desktop or work left running would hold it too."]
    minutes = f"{float(state.get('minutes') or 0):g}"
    held = state.get("held") or []
    if not held:
        return [f"A shutdown is armed and nothing holds it: the box powers off after {minutes} quiet minutes."]
    by_name = {str(t.get("name")): t for t in tabs}
    names = []
    for name in held[:MAX_ITEMS]:
        tab = by_name.get(name)
        if name == "desktop":
            names.append("someone using the desktop")
        elif tab is None:
            names.append(name)
        else:
            names.append(_holder(tab))
    since = state.get("held_for_s")
    span = f" for {_span(float(since))}" if since is not None else ""
    return [(f"A shutdown is armed but held{span} by {' and '.join(names)}; the box powers off"
             f" once they have been quiet for {minutes} minutes.")]


def _holder(tab: dict) -> str:
    doing = {"waiting": "waiting for the owner", "working": "working"}.get(
        str(tab.get("state")), "running background work")
    return f"{_program(tab)} ({tab.get('name')}, {doing})"


def _tab_lines(tabs: list[dict]) -> str:
    lines = []
    for t in tabs:
        state = {"waiting": "waiting for the owner"}.get(t.get("state"), t.get("state") or "no state")
        try:
            state += f" for {_span(time.time() - int(t['since']) / 1e9)}"
        except (KeyError, TypeError, ValueError):
            pass
        line = f"{_program(t)} ({t.get('name')}), {state}"
        lines.append(f"{line}: {_task(t)}." if _task(t) else f"{line}.")
    return "\n".join(lines)


def summary() -> str:
    """The whole answer, at most `LIMIT` characters."""
    problems: list[str] = []
    fine: list[str] = []
    for section in (_updates, _health, _setup):
        p, f = section()
        problems += p
        fine += f
    problems += _notices()
    others = _other_boxes()
    # What the machine is doing, not a problem: after the rest, so a cut drops it first.
    tab_lines, tabs = _tabs_now()
    now = _machine() + tab_lines + _shutdown(tabs)
    head = f"{len(problems)} thing{'s' if len(problems) != 1 else ''} to look at." if problems \
        else "Nothing is wrong."
    text = "\n".join([head, *problems, *fine, *others, *now])
    if len(text) > LIMIT:
        text = text[: LIMIT - 20].rsplit("\n", 1)[0] + "\n(more not shown)"
    return text


def part_detail(name: str) -> str:
    """The doctor's own line for one part, after a fresh run. A name that matches
    no part (a small model's guess) gets the summary and the names to pick from.
    `tabs` is not a doctor part: it lists every agent tab with its title."""
    wanted = name.strip().lower()
    if wanted in ("tabs", "agent tabs", "sessions"):
        lines, tabs = _tabs_now()
        # The counts lead: a list of tabs with no waiting one read as "all waiting" live.
        return (f"{lines[0]}\n{_tab_lines(tabs)}" if tabs else lines[0])[:LIMIT]
    path = Path(doctor.DEFAULT_JSON)
    _run_doctor(path)
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))["parts"]
    except (OSError, ValueError, KeyError, TypeError):
        return "The doctor's report could not be read."
    hits = [r for r in rows if wanted and wanted in str(r.get("name", "")).lower()]
    if not hits:
        # A program or tab ("omp") is named inside a part's line, not as the part.
        words = set(re.findall(r"[a-z0-9][a-z0-9-]{2,}", wanted)) - _FILLER
        hits = [r for r in rows if words & set(re.findall(r"[a-z0-9][a-z0-9-]*",
                                                          f"{r.get('name', '')} {r.get('output', '')}".lower()))]
    if not hits:
        names = ", ".join(str(r.get("name")) for r in rows)
        return (f"{summary()}\nThe doctor has no part named '{name}'; that does not mean it is missing from "
                f"{NAME}, so look it up with `docs`. The parts are: {names}.")[:LIMIT]
    text = "\n".join(f"{r.get('name')}: {r.get('status')}. {r.get('output', '')}"
                     + (f" Note: {r['note']}" if r.get("note") else "") for r in hits[:MAX_ITEMS])
    return text[:LIMIT]


if __name__ == "__main__":
    print(part_detail(sys.argv[1]) if len(sys.argv) > 1 else summary())
