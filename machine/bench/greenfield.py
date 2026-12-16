"""One project built from an empty repository, by several harnesses on the same model, one after another.

  systemd-run --user --unit=<name> -p WorkingDirectory=$PWD /bin/sh -c \\
    'PRONIS_TOKEN="$(cat ~/.config/pronis/tokens/evals)" exec engine/.venv/bin/python \\
     machine/bench/greenfield.py --task <task.md> --out <dir> [--arms omp,qwen-code,pi,little-coder]'

The bench's plans grade a fix to an existing repository with hidden tests; a project made from
nothing has no golden tests, so this only runs the arms and keeps what each one built for a person
(or a later grader) to judge. Each arm gets `<out>/<arm>/repo`, a fresh git repository, and the
same prompt: the task, then `ENVIRONMENT` and the tier's time budget. Every arm runs in the bench's
bwrap sandbox with the internet open (`web`) and hai-context bridged, on one tier
(`tiiny-greenfield` by default), so the model, window, reply cap and clock are held fixed and the
harness is what differs. `omp` is bare omp through the lane (`AgentCandidate`: run monitor and
tool-call gate included); `claude` is Claude Code through the lane in its own sandbox, for a claude tier
(`--arms claude --tier opus-greenfield`: a cloud model doing it all, for its price); the others are `cli_agent.CliAgentCandidate`. `<out>/<arm>/result.json`
holds the seconds, the cost, the harness's last words and the files it left; `<out>/status.json` says which
arm is running. An arm the owner's own use of the model box cut short is void: its cell moves to
`<arm>.void-<time>` and the run stops there (exit 75), since every arm after it would meet the
same; the same command, rerun once the box is free, starts again at that arm.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from candidate import AgentCandidate, _coder  # noqa: E402
from cli_agent import BINARIES, CliAgentCandidate  # noqa: E402

ARMS = ("omp", "claude", *BINARIES)
#: hai-context's answer when the owner's own request cuts a background one on the model box
#: (`boxes.py`, `owner_first`): what the arm met was the owner, not the model.
OWNER_CUT = "the owner needs the box now"
#: The run stopped at a void arm; rerunning the same `--out` retries it.
EXIT_VOID = 75

#: What every arm is told about where it runs, after the task. Facts about this sandbox, checked
#: on the box; the lane's own `agent_context` is not used because it says there is no network.
ENVIRONMENT = """\
Where you work: a sandbox whose only lasting folder is your current directory, an empty git repository;
everything else, your home folder included, is thrown away when you stop. The internet is open (git,
curl, wget, pip). There is no sudo and the system's package manager is not usable, but conda-forge
packages install without them through the `micromamba` command, already on your PATH (it downloads
itself on first use): `micromamba create -y -p <folder> -c conda-forge <packages>`, and their programs
are then in `<folder>/bin` (`shaderc` gives `glslc`, `glslang` gives `glslangValidator`, `glm glfw`
the libraries, and `vulkan-validation-layers` the Vulkan validation layer, which names the wrong call
where a Vulkan program only segfaults: run it with
`VK_LAYER_PATH=<folder>/share/vulkan/explicit_layer.d LD_LIBRARY_PATH=<folder>/lib VK_INSTANCE_LAYERS=VK_LAYER_KHRONOS_validation`); put that folder inside the repository, git-ignored, so the project builds again
later. A 404 or a password prompt from GitHub means the address is wrong (an owner, repository or tag
you misremember), not that GitHub refuses you: look the real one up with
`curl -s https://api.github.com/repos/<owner>/<repo>/tags`. Installed: g++ 15, clang, cmake 4, ninja, git, python3, the Vulkan headers and loader
(pkg-config `vulkan`), and the X11 development headers. Not installed: GLFW, GLM, and any GLSL compiler
(glslc, glslangValidator). The sandbox has no display and no GPU device: a window cannot open, and
Vulkan finds only lavapipe, the CPU implementation. The program must still open a window when run
on a desktop; to check your own work here, give it a mode that renders without a window and writes
an image file, and check that image (not blank, shading varies across the objects). Leave a README
that says how to build and run it."""

#: The sentence of ENVIRONMENT that is not true in Claude Code's sandbox, and what is.
MICROMAMBA_ON_PATH = """through the `micromamba` command, already on your PATH (it downloads
itself on first use):"""
MICROMAMBA_TO_FETCH = """through `micromamba`, one program to download first
(https://github.com/mamba-org/micromamba-releases/releases/latest/download/micromamba-linux-64; set
MAMBA_ROOT_PREFIX to a folder inside the repository):"""


def make_repo(path: Path) -> None:
    path.mkdir(parents=True)
    git = ["git", "-c", "user.name=bench", "-c", "user.email=bench@hai.invalid"]
    subprocess.run([*git, "init", "-q"], cwd=path, check=True)
    (path / ".gitignore").write_text("build/\n", encoding="utf-8")
    subprocess.run([*git, "add", ".gitignore"], cwd=path, check=True)
    subprocess.run([*git, "commit", "-qm", "start"], cwd=path, check=True)


def candidate(arm: str, tier: str):
    if arm in ("omp", "claude"):
        return AgentCandidate(tier=tier, label="greenfield", web=True)
    return CliAgentCandidate(harness=arm, tier=tier, label="greenfield", web=True)


def prompt(task: str, tier: str) -> str:
    coder = _coder()
    catalogue = coder.load_catalogue()
    budget = coder.agent_budget(catalogue.tier(tier), None, coder.DEFAULT_MAX_TIME_S)
    where = ENVIRONMENT
    if catalogue.tier(tier).runner == "claude":
        where = where.replace(MICROMAMBA_ON_PATH, MICROMAMBA_TO_FETCH)
    return f"{task.strip()}\n\n{where}\n\n{budget}"


def files_left(repo: Path) -> list[str]:
    out = subprocess.run(["git", "ls-files", "--others", "--cached", "--exclude-standard"], cwd=repo,
                         capture_output=True, text=True, check=True).stdout
    return sorted(line for line in out.splitlines() if line)


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--arms", default="omp,qwen-code,pi,little-coder")
    parser.add_argument("--tier", default="tiiny-greenfield")
    args = parser.parse_args(argv)
    arms = [arm.strip() for arm in args.arms.split(",") if arm.strip()]
    if unknown := sorted(set(arms) - set(ARMS)):
        parser.error(f"no arm named {unknown}; there are {list(ARMS)}")
    claude = _coder().load_catalogue().tier(args.tier).runner == "claude"
    if claude != (arms == ["claude"]):
        parser.error("a claude tier runs the claude arm alone, and that arm runs on nothing else")
    text = prompt(args.task.read_text(encoding="utf-8"), args.tier)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "prompt.md").write_text(text, encoding="utf-8")
    for arm in arms:
        cell = args.out / arm
        if (cell / "result.json").exists():
            continue  # a rerun of the same --out picks up where it stopped
        repo = cell / "repo"
        if repo.exists():
            raise SystemExit(f"{repo} is left from a run that never finished; move it away first")
        make_repo(repo)
        write_json(args.out / "status.json", {"running": arm, "since": time.time()})
        started = time.monotonic()
        try:
            result = candidate(arm, args.tier).run(repo, text)
            last, error, cost = result.stdout[-3000:], "", result.cost_usd
        except Exception as err:  # noqa: BLE001 - one arm's crash must not lose the arms after it
            last, error, cost = "", f"{type(err).__name__}: {err}", None
        row = {"arm": arm, "tier": args.tier, "seconds": round(time.monotonic() - started), "cost_usd": cost,
               "error": error, "last": last, "files": files_left(repo)}
        if OWNER_CUT in last:
            write_json(cell / "result.json", {**row, "void": "the owner took the box"})
            cell.rename(cell.with_name(f"{arm}.void-{int(time.time())}"))
            write_json(args.out / "status.json", {"running": None, "void": arm, "at": time.time()})
            return EXIT_VOID
        write_json(cell / "result.json", row)
    write_json(args.out / "status.json", {"running": None, "done": time.time()})
    return 0


if __name__ == "__main__":
    sys.exit(main())
