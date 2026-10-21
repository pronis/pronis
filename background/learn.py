"""The learning chain (D.83): a need in, a skill and a vetted repository out, for review.

Two runs, each its own process with an empty context, that share only files:

1. **Skill run.** ``hai-research ask --critic`` researches the need from primary
   sources, then ``hai-research skill-draft --from-page`` drafts a skill from what
   that page quoted. The draft is staged, never installed: it waits as a *pending*
   proposal in ``.hai-shared/proposals/`` (its files held in the record), and the
   owner's Approve in the evening review writes it to the agents' library
   (``~/.agents/skills/<name>``, never the owner's Claude Code skills). A
   ``.hai-drafted`` file in its folder keeps its standing as a drafted skill, which
   needs more passing runs than a curated one before the coding lane trusts it.
2. **Repository run.** ``background/scout.py`` finds candidates on GitHub, has a
   reasoning model pick the ones that fit, clones each into a sandbox, installs it
   with the network and runs its own tests without. A passing one becomes a
   *pending* proposal: nothing about it reaches the memoryfield until approved.

When no repository passes, the chain ends with what the coding lane needs to build
it: a goal and the tier ``coder.choose_tier`` sets as the floor for new code.

``learn.py --need "<capability>"`` prints one JSON object and saves it as
``result.json`` under ``~/.local/state/hai/learn/<run>/``. ``HAI_TOKEN`` must hold
the gateway principal's token for the repository run's model calls.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "machine"))
import proposals  # noqa: E402

PYTHON = sys.executable
#: Marks a skill the chain drafted, so the coding lane still holds it to the drafted
#: threshold once it sits in the library beside the curated ones (D.51).
DRAFTED_MARK = ".hai-drafted"
#: How long each run may take. A research run reads a few pages; a repository run
#: installs and tests up to three projects.
SKILL_TIMEOUT_S = 1800
REPO_TIMEOUT_S = 3600


def state_root() -> Path:
    return Path(os.environ.get("HAI_LEARN_STATE") or Path.home() / ".local/state/hai/learn")


def research_cli() -> str:
    return os.environ.get("HAI_RESEARCH_CLI") or str(REPO / "hai-research" / ".venv" / "bin" / "hai-research")


def agent_skills() -> Path:
    return Path(os.environ.get("HAI_AGENT_SKILLS") or Path.home() / ".agents" / "skills")


def _json_run(argv: list[str], timeout: int) -> dict:
    """One child, one JSON object on its stdout. A child that dies or prints
    something else is reported, never guessed at."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return {"error": f"{Path(argv[0]).name} timed out after {timeout}s"}
    lines = [line for line in done.stdout.splitlines() if line.strip().startswith("{")]
    try:
        out = json.loads(lines[-1]) if lines else {}
    except json.JSONDecodeError:
        out = {}
    if not out:
        tail = (done.stderr or done.stdout).strip()[-600:]
        return {"error": f"{Path(argv[0]).name} exited {done.returncode} with no JSON: {tail}"}
    if done.returncode != 0 and "error" not in out:
        out["error"] = f"exited {done.returncode}"
    return out


def _tree(folder: Path) -> dict[str, str]:
    """Every text file under `folder`, by path relative to it."""
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            files[str(path.relative_to(folder))] = path.read_text(encoding="utf-8")
    return files


def install_skill(staged: Path, need: str, run_id: str, sources: list[str]) -> dict:
    """Hold a drafted skill as a *pending* proposal; nothing is written to the library.
    The draft is a model's text from web pages, past a regex vetter that cannot catch
    every download-then-run, so installing it is the owner's Approve in the evening
    review. A skill of the same name already there is kept as the proposal's ``before``."""
    target = agent_skills() / staged.name
    after = _tree(staged)
    after[DRAFTED_MARK] = f"drafted by the learning chain, run {run_id}\n"
    before = _tree(target) if target.is_dir() else {}
    files = [
        {"path": str(target / rel), "before": before.get(rel), "after": after.get(rel)}
        for rel in sorted(set(before) | set(after))
    ]
    record = proposals.add(
        "skill", staged.name, f"drafted for: {need}", f"learn-{run_id}",
        {"type": "files", "files": files}, evidence={"sources": sources, "staged": str(staged)},
        state=proposals.PENDING,
    )
    shutil.rmtree(staged)
    return {"proposal": record["id"], "path": str(target)}


def skill_run(need: str, run_id: str, max_sources: int, run_dir: Path) -> dict:
    cli = research_cli()
    asked = _json_run(
        [cli, "ask", f"{need}: primary documentation and how it is done well",
         "--critic", "--max-sources", str(max_sources)],
        SKILL_TIMEOUT_S,
    )
    if "error" in asked:
        return {"stage": "research", **asked}
    page = asked.get("slug") or asked.get("page") or asked.get("path")
    if not page:
        return {"stage": "research", "error": f"ask named no page: keys {sorted(asked)}", "ask": asked}
    # Drafted into the run's own root, never the lane's `staged/`: the install below
    # is what puts it in the library, and only as a proposal.
    drafted = _json_run(
        [cli, "skill-draft", "--root", str(run_dir / "draft"), "--task", need,
         "--from-page", str(page), "--escalate", "reason"],
        SKILL_TIMEOUT_S,
    )
    if "error" in drafted:
        return {"stage": "draft", "ask": asked, **drafted}
    staged = Path(drafted.get("path") or "")
    staged = staged.parent if staged.name == "SKILL.md" else staged
    if not (staged / "SKILL.md").is_file():
        return {"stage": "draft", "ask": asked, "error": f"no SKILL.md at {staged}", "draft": drafted}
    installed = install_skill(staged, need, run_id, list(drafted.get("sources") or []))
    return {"stage": "staged", "page": page, "sources": asked.get("sources"),
            "skill": drafted.get("name") or staged.name, **installed}


def repo_run(need: str, max_repos: int, run_dir: Path) -> dict:
    # scout names its model-call task after this directory, so it carries the run id.
    return _json_run(
        [PYTHON, str(REPO / "background" / "scout.py"), "--need", need,
         "--max", str(max_repos), "--run-dir", str(run_dir / f"scout-{run_dir.name}")],
        REPO_TIMEOUT_S,
    )


def next_step(need: str, repos: dict) -> dict:
    """What the coding lane is handed when no repository does the job."""
    if repos.get("verdict") == "adopt":
        return {"kind": "adopt", "repo": repos.get("adopted")}
    import coder  # deferred: coder.py is large, and only this branch needs it

    # The lane's `choose_tier` raises a planned task to its kind's floor; this names it
    # up front so the owner sees what building would cost. None: the planner picks.
    floor = coder.load_catalogue().selection.floor.get("build")
    return {"kind": "build", "goal": f"Build: {need}. No existing repository passed its own tests.",
            "tier_floor": floor}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The learning chain (D.83).")
    parser.add_argument("--need", required=True, help="the capability, in plain words")
    parser.add_argument("--max-sources", type=int, default=5)
    parser.add_argument("--max-repos", type=int, default=3)
    parser.add_argument("--skip-skill", action="store_true")
    parser.add_argument("--skip-repos", action="store_true")
    args = parser.parse_args(argv)
    need = " ".join(args.need.split())
    if not need or len(need) > 300:
        print(json.dumps({"error": "a need is 1 to 300 characters"}))
        return 2
    run_id = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:6]
    run_dir = state_root() / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    result: dict = {"run": run_id, "need": need}
    if not args.skip_skill:
        result["skill"] = skill_run(need, run_id, args.max_sources, run_dir)
    if not args.skip_repos:
        result["repos"] = repo_run(need, args.max_repos, run_dir)
        result["next"] = next_step(need, result["repos"])
    result["seconds"] = round(time.monotonic() - started, 1)
    (run_dir / "result.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
