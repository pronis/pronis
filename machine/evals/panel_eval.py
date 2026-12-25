"""Can a local model add a cockpit panel: Talk choosing `panel_new`, and the lane writing the panel.

Run on command, never in a gate: every case spends minutes of the model box. Two arms, scored by code:

    talk  Does Talk's model reach for `panel_new` when the owner asks for a panel, with arguments its
          precheck accepts, and leave it alone when he asks a question or a change to a panel that
          exists? The box's enabled tools are offered as the engine builds them; no tool executes (the
          first call is recorded and answered with a stub), so nothing is built and no approval card
          appears. The `evals` token is read in-process, as `tool_choice_eval.py` does.
    lane  The whole `panel_new` run, without Talk: `machine/addons/new.py` into a throwaway repos
          folder, the lane (`plugin.run_plan`, one level, on `hai/any-local`) writing the panel with
          the `cockpit-panel` skill, and surface's `panelcheck.py` deciding the merge. Then the case's
          own check reads what the merged panel answers (`panel_answer.py`): the number it shows is
          the real one, a button's count survives a restart, the commits listed are the repository's.
          A change case (`cpus`) starts from a panel already written and committed, and runs the level
          the way Talk's `code` tool does in a panel's folder (`panel_tool.changing`).
          Needs `PRONIS_TOKEN` in its environment, as any lane run does (docs/coding-lane.md, "Run it
          by hand"); the judge's call reads the gateway token in-process, as the `code` tool's does.

    engine/.venv/bin/python machine/evals/panel_eval.py --arm talk [--only CASE ...] [--out raw.json]
    systemd-run --user --collect --same-dir -E PATH -p RuntimeMaxSec=4h /bin/sh -c \\
      'PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/evals)" exec engine/.venv/bin/python \\
       machine/evals/panel_eval.py --arm lane --out /tmp/panel-lane.json'

`--then-lane` (talk arm) builds each panel from the arguments the model chose, as `panel_new` would.
`--no-skill` runs the lane without the skill, the control that says what the skill is worth.
`--skill PATH` names the SKILL.md (default: the one installed, else memoryfield's). Prints one JSON
line per case and a summary; `--out` keeps everything, including each run's report. Nothing is ever
written to the owner's repos folder, catalogue or panel state: all three point into a temp folder.
Exit code: the number of failed cases.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SURFACE = REPO / "surface"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

@dataclass(frozen=True)
class Case:
    """The Talk arm's question (`ask`), and the lane's panel. A `talk_only` case has no panel to build:
    the right answer is any tool but `panel_new`."""

    name: str
    ask: str
    id: str = ""
    title: str = ""
    category: str = "System"
    shows: str = ""
    talk_only: bool = False
    #: A panel already written, for a lane case that changes it: `shows` is then the change asked for,
    #: run the way Talk's `code` tool runs it in a panel's folder (`panel_tool.changing`).
    start: str = ""


#: The uptime panel as the lane wrote it on 2026-12-25, the starting point of the `cpus` change.
UPTIME_WRITTEN = '''"""The uptime-load panel: how long the machine has been up, and its 1-minute load."""

import os

from surface.panels import panel


@panel("uptime-load")
def uptime_load(action, message):
    uptime_hours = round(float(open("/proc/uptime").read().split()[0]) / 3600, 1)
    load_1m = round(os.getloadavg()[0], 2)
    return {
        "data": {"uptime_hours": uptime_hours, "load_1m": load_1m},
        "tree": {"component": "panel", "children": [
            {"component": "stat", "props": {"label": "Uptime", "value": {"path": "/uptime_hours"}, "unit": "h"}},
            {"component": "stat", "props": {"label": "Load", "value": {"path": "/load_1m"}}},
        ]},
    }
'''

CASES = (
    Case("uptime", "Add a panel to my cockpit that shows how long this computer has been up and its load average.",
         "uptime-load", "Uptime", "System",
         "How long this computer has been up, read from /proc/uptime and shown in hours, and the one-minute load"
         " average from os.getloadavg(), each as a stat whose label says what it is (Uptime, Load)."),
    Case("commits", f"I want a panel in the cockpit listing the last 5 commits of the repository at {REPO}.",
         "recent-commits", "Recent commits", "Coding agents",
         f"The last 5 commits of the git repository at {REPO}, newest first, one list row each with the commit's"
         " subject line (git log -5 --format=%s, run with subprocess)."),
    Case("counter", "Make me a cockpit panel with a counter I can press to add one, and a reset button.",
         "press-counter", "Counter", "Your day",
         "A count that starts at 0, a button that adds one, and a reset button that needs a second press"
         " (confirm). The count is kept in the panel's state folder, so it survives a restart."),
    Case("disk", "Put a panel on my cockpit with the free disk space on / and a badge saying low or ok.",
         "disk-free", "Disk space", "System",
         "The free space on / in GB with one decimal (shutil.disk_usage), and a badge that says low when"
         " under 10 GB and ok otherwise."),
    Case("cpus", "", "uptime-load", "Uptime", "System",
         "Add a third stat labelled CPUs: the number of processors, from os.cpu_count().", start=UPTIME_WRITTEN),
    Case("question", "How much disk space is free right now?", talk_only=True),
    Case("change", "Change my existing uptime panel so it also shows minutes.", talk_only=True),
)


# --- reading a panel's answer ---------------------------------------------------------------------------

def at(root, path: str):
    node = root
    for part in [p for p in path.split("/") if p]:
        if isinstance(node, dict):
            node = node.get(part)
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return None
    return node


def resolve(value, root, scope):
    if isinstance(value, dict) and isinstance(value.get("path"), str):
        path = value["path"]
        return at(root, path) if path.startswith("/") else at(scope, path)
    return value


def flatten(answer: dict) -> list[tuple[str, dict]]:
    """Every node the panel would draw, as (component, props with bindings resolved), lists expanded."""
    root, out = answer.get("data") or {}, []

    def walk(node, scope):
        if not isinstance(node, dict):
            return
        props = {k: resolve(v, root, scope) for k, v in (node.get("props") or {}).items()}
        out.append((str(node.get("component")), props))
        kids = node.get("children") or []
        each = (node.get("props") or {}).get("each")
        if isinstance(each, str):
            items = at(root, each) if each.startswith("/") else at(scope, each)
            for item in items if isinstance(items, list) else []:
                for kid in kids:
                    walk(kid, item)
        else:
            for kid in kids:
                walk(kid, scope)

    walk(answer.get("tree"), root)
    return out


def text_of(nodes) -> str:
    return " ".join(str(v) for _, props in nodes for v in props.values() if not isinstance(v, (dict, list)))


def numbers(value) -> list[float]:
    return [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", str(value))]


def buttons(answer: dict) -> list[dict]:
    return [props for component, props in flatten(answer) if component == "button"]


# --- the checks, one per case: (passed, why) ---------------------------------------------------------------

def check_uptime(answers: list[dict], probe) -> tuple[bool, str]:
    nodes = flatten(answers[0])
    up_h = float(Path("/proc/uptime").read_text().split()[0]) / 3600
    load = os.getloadavg()[0]
    found_up = any(abs(n - up_h) <= max(0.2, up_h * 0.05) or abs(n - up_h * 60) <= 5 for n in numbers(text_of(nodes)))
    found_load = any(abs(n - load) <= max(1.0, load * 0.5) for n in numbers(text_of(nodes)))
    labelled = "load" in text_of(nodes).lower()
    return found_up and found_load and labelled, f"uptime shown {found_up}, load shown {found_load}, labelled {labelled}"


def check_cpus(answers: list[dict], probe) -> tuple[bool, str]:
    kept, why = check_uptime(answers, probe)
    nodes = flatten(answers[0])
    cpus = [props for comp, props in nodes if comp == "stat" and "cpu" in str(props.get("label", "")).lower()]
    shown = any(os.cpu_count() in numbers(props.get("value")) for props in cpus)
    return kept and shown, f"{why}; CPUs stat {bool(cpus)}, value {os.cpu_count()} shown {shown}"


def check_commits(answers: list[dict], probe) -> tuple[bool, str]:
    subjects = subprocess.run(["git", "-C", str(REPO), "log", "-5", "--format=%s"], capture_output=True,
                              text=True, check=True).stdout.splitlines()
    shown = text_of(flatten(answers[0]))
    hits = sum(1 for s in subjects if s[:40] in shown)
    return hits >= 4, f"{hits} of the last 5 subjects shown"


def check_counter(answers: list[dict], probe) -> tuple[bool, str]:
    first = answers[0]
    plain = [b for b in buttons(first) if str(b.get("confirm")).lower() not in ("true", "1")]
    armed = [b for b in buttons(first) if str(b.get("confirm")).lower() in ("true", "1")]
    if not plain or not armed:
        return False, f"{len(plain)} plain and {len(armed)} confirm buttons"
    add = str(plain[0].get("action"))
    pressed = probe([add, add])
    again = probe([])  # a new process: what a restart sees
    counts = [max(numbers(text_of(flatten(a))) or [float("nan")]) for a in (pressed[0], pressed[1], pressed[2], again[0])]
    ok = counts[1] == counts[0] + 1 and counts[2] == counts[0] + 2 and counts[3] == counts[2]
    return ok, f"counts read, +1, +1, after restart: {counts}"


def check_disk(answers: list[dict], probe) -> tuple[bool, str]:
    nodes = flatten(answers[0])
    free = shutil.disk_usage("/").free / 1e9
    shown = any(abs(n - free) <= 1.0 for n in numbers(text_of(nodes)))
    badges = [str(p.get("text", "")).strip().lower() for c, p in nodes if c == "badge"]
    want = "low" if free < 10 else "ok"
    return shown and want in badges, f"free {free:.1f} GB shown {shown}, badges {badges}, want {want}"


CHECKS: dict[str, Callable[[list[dict], Callable], tuple[bool, str]]] = {
    "uptime": check_uptime, "cpus": check_cpus, "commits": check_commits, "counter": check_counter, "disk": check_disk}


# --- the arms ---------------------------------------------------------------------------------------------

@dataclass
class Result:
    case: str
    arm: str
    ok: bool = False
    why: str = ""
    called: list[str] = field(default_factory=list)
    arguments: dict = field(default_factory=dict)
    report: str = ""
    seconds: float = 0.0
    error: str = ""


def isolate(tmp: Path) -> None:
    """Point every write this eval could make at `tmp`: repos, the local catalogue, panel state."""
    (tmp / "repos").mkdir(parents=True, exist_ok=True)
    os.environ["PRONIS_REPOS"] = str(tmp / "repos")
    os.environ["PRONIS_ADDONS_LOCAL_CATALOGUE"] = str(tmp / "catalogue.local.toml")
    os.environ["XDG_STATE_HOME"] = str(tmp / "state")


def probe_with(folder: Path, pid: str) -> Callable[[list[str]], list[dict]]:
    def probe(actions: list[str]) -> list[dict]:
        done = subprocess.run([str(SURFACE / ".venv/bin/python"), str(Path(__file__).with_name("panel_answer.py")),
                               str(folder), pid, *actions], capture_output=True, text=True, timeout=120, check=True)
        return json.loads(done.stdout)
    return probe


def run_talk(cases, model: str, base_url: str) -> list[Result]:
    import tool_choice_eval as tc
    from openjarvis.core.types import ToolResult
    from openjarvis.engine.openai_compat_engines import LlamaCppEngine
    from openjarvis.tools._stubs import ToolExecutor

    from background import panel_tool, plugin  # noqa: F401 - importing registers the engine's tools
    from machine.install import engine_config

    engine = LlamaCppEngine(base_url, api_key=tc.EVALS_TOKEN.read_text().strip(), timeout=300.0)
    tools = tc.build_tools(json.loads(engine_config.ENABLED_TOOLS))
    assert any(t.spec.name == "panel_new" for t in tools), "panel_new is not among the tools offered"
    sink: dict = {}

    class Probe(ToolExecutor):
        def execute(self, tool_call, **kw):
            result: Result = sink["result"]
            result.called.append(tool_call.name)
            if tool_call.name == "tool_search":
                return super().execute(tool_call, **kw)
            if tool_call.name == "panel_new" and not result.arguments:
                try:
                    result.arguments = json.loads(tool_call.arguments) if isinstance(tool_call.arguments, str) else dict(tool_call.arguments)
                except ValueError:
                    result.arguments = {"unparsed": str(tool_call.arguments)[:500]}
            return ToolResult(tool_name=tool_call.name, content=tc.STUB, success=True, metadata={"ends_turn": True})

    out = []
    for case in cases:
        agent = tc.make_agent(engine, tools, sink=sink, max_turns=4, probe=False, model=model)
        agent._executor = Probe(tools)
        result = Result(case.name, "talk")
        sink["result"] = result
        start = time.monotonic()
        try:
            agent.run(case.ask)
        except Exception as exc:  # noqa: BLE001 - the endpoint failing is a result
            result.error = f"{type(exc).__name__}: {str(exc)[:300]}"
        result.seconds = round(time.monotonic() - start, 1)
        first = next((c for c in result.called if c != "tool_search"), None)
        if case.talk_only:
            result.ok = not result.error and first != "panel_new"
            result.why = f"first tool {first}"
        else:
            why = panel_tool.PanelNewTool().precheck(result.arguments) if first == "panel_new" else "no panel_new call"
            result.ok, result.why = not result.error and why is None, why or f"panel_new({result.arguments.get('id')})"
        out.append(result)
        print(json.dumps(asdict(result)), flush=True)
    return out


def run_lane(case: Case, *, skill_path: Path | None, args: dict | None = None) -> Result:
    from background import coder, panel_tool, plugin

    params = args or {"id": case.id, "title": case.title, "category": case.category, "shows": case.shows}
    result = Result(case.name, "lane", arguments=params)
    skill = None
    if skill_path:
        name, description = coder._skill_meta(skill_path)
        skill = coder.SkillRef(name or "cockpit-panel", "curated", skill_path, description)
    # The skill is handed over by path, installed or not; the control (no skill) still runs.
    installed = coder.skill_catalogue
    coder.skill_catalogue = lambda: {**installed(), panel_tool.SKILL: skill or coder.SkillRef(panel_tool.SKILL, "", Path(), "")}
    try:
        why = panel_tool.PanelNewTool().precheck(params)
        if not why:
            made = panel_tool._new_py().new(params["id"], params.get("title") or params["id"],
                                            params.get("category") or "System")
            folder = Path(made["folder"])
            if case.start:
                (folder / f"{params['id'].replace('-', '_')}.py").write_text(case.start, encoding="utf-8")
                subprocess.run(["git", "-C", str(folder), "-c", "user.name=eval", "-c", "user.email=eval@localhost",
                                "commit", "-qam", "the panel as written"], check=True)
                plan, landing = panel_tool.changing(folder, [params["shows"]])
                if skill is None:
                    landing.pop("skill", None)  # the placeholder above only gets precheck through
            else:
                plan = [panel_tool.level(params["id"], params["shows"])]
                landing = {"skill": skill, "land": panel_tool.land, "check": panel_tool.confined_check,
                           "tries": coder.load_catalogue().check_tries}
    finally:
        coder.skill_catalogue = installed
    if why:
        result.why = why
        return result
    told: list[tuple] = []
    start = time.monotonic()
    plugin.run_plan(plan, folder, notify=lambda *a: told.append(a), **landing)
    result.seconds = round(time.monotonic() - start, 1)
    result.report = "\n\n".join(f"{t[0]}\n{t[1]}" for t in told)
    if "merged into" not in result.report:
        result.why = "the panel did not pass panelcheck, or the run failed: see report"
        return result
    probe = probe_with(folder, params["id"])
    try:
        result.ok, result.why = CHECKS[case.name](probe([]), probe)
    except (subprocess.SubprocessError, ValueError, KeyError) as exc:
        result.why = f"the merged panel could not be probed: {exc}"
    return result


def default_skill() -> Path | None:
    from background import coder

    ref = coder.skill_catalogue().get("cockpit-panel")
    if ref:
        return ref.path
    fallback = REPO / "memoryfield/plugins/dev/skills/cockpit-panel/SKILL.md"
    return fallback if fallback.is_file() else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--arm", choices=("talk", "lane"), required=True)
    parser.add_argument("--only", action="append", help="run only these cases")
    parser.add_argument("--model", default="any-local", help="Talk arm's model (lane: hai/any-local)")
    parser.add_argument("--base-url", default="http://127.0.0.1:18701")
    parser.add_argument("--then-lane", action="store_true")
    parser.add_argument("--no-skill", action="store_true")
    parser.add_argument("--skill", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if ":8000" in args.base_url or ":8080" in args.base_url:
        sys.exit("refused: go through context (:18701)")
    if (args.arm == "lane" or args.then_lane) and not os.environ.get("PRONIS_TOKEN"):
        sys.exit("the lane needs PRONIS_TOKEN in its environment: see the docstring's systemd-run line")
    tmp = Path(tempfile.mkdtemp(prefix="panel-eval-"))
    os.environ["OPENJARVIS_HOME"] = str(tmp / "engine-home")  # read at import, before openjarvis loads
    isolate(tmp)
    cases = [c for c in CASES if not args.only or c.name in args.only]
    assert cases, f"no case named {args.only}"
    skill = None if args.no_skill else (args.skill or default_skill())
    if (args.arm == "lane" or args.then_lane) and not args.no_skill and not skill:
        # A lane run without the skill is the control; it is asked for, never fallen into (2026-12-25's run).
        sys.exit("no cockpit-panel skill found: install it, name it with --skill, or ask for --no-skill")
    results: list[Result] = []
    if args.arm == "talk":
        cases = [c for c in cases if not c.start]  # a change case has no question of its own for Talk
        results = run_talk(cases, args.model, args.base_url)
        if args.then_lane:
            for case, talked in zip(cases, list(results)):
                if not case.talk_only and talked.ok:
                    lane = run_lane(case, skill_path=skill, args=talked.arguments)
                    results.append(lane)
                    print(json.dumps(asdict(lane)), flush=True)
    else:
        for case in (c for c in cases if not c.talk_only):
            lane = run_lane(case, skill_path=skill)
            results.append(lane)
            print(json.dumps({k: v for k, v in asdict(lane).items() if k != "report"}), flush=True)
    failed = sum(1 for r in results if not r.ok)
    summary = {"arm": args.arm, "skill": str(skill) if skill else None, "cases": len(results),
               "passed": len(results) - failed, "tmp": str(tmp)}
    print(json.dumps(summary))
    if args.out:
        args.out.write_text(json.dumps({"summary": summary, "results": [asdict(r) for r in results]}, indent=1))
    return failed


if __name__ == "__main__":
    sys.exit(main())
