"""Copy the 2026-11 local coding bench's plans, task sets, graded rows and reports into this folder.

The bench writes them under the runner's state directory, with absolute repo paths and the
host's name in them; this copies what the write-up cites and strips both, so the folder can be
published. Rerun it after a plan gains rows:

    EvolveJarvis/.venv/bin/python docs/research/data/2026-11-local-coding-bench/export.py \
        ~/.local/state/hai/tiiny-bench/agentic/claude1

Per-cell traces (`cells.tsv`) come from `machine/bench/cells.py`; pass its output with --cells.
"""

from __future__ import annotations

import argparse
import getpass
import json
import re
import socket
import sys
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent

#: The plan files the write-up cites, in its order. runA4 and runH reuse runA's and runD's plan
#: names (more variants on the same rows), and runJ, runK and runM reuse runG's.
PLANS = ("runA4", "runD", "runH", "runC", "runE", "runG", "runI", "runJ", "runK", "runL", "runL60",
         "runM", "runN", "runN2", "runNd", "runO", "runP", "runQ", "runR", "runS", "runT", "runU", "runV", "runW")

CELLS_HEADER = (
    "plan\tvariant\ttask\tresult\twall_s\tcalls\tedits\ttest_runs\tlint_runs\tlast_test\t"
    "test_files_edited\ttool_errors\tgate_failing\tmax_prompt_tokens\tprefill_s\tgenerate_s\t"
    "cloud_calls\tlength_stops\tcache_hit_calls\tother_calls"
)


def scrub(text: str) -> str:
    """Replace every absolute path to a sidecar repo by its name, then the home, user and host."""
    text = re.sub(r"/[^\s\"']*/hai-os/(hai-[a-z]+)", r"\1", text)
    for secret, stand_in in ((str(Path.home()), "~"), (getpass.getuser(), "user"),
                             (socket.gethostname(), "host")):  # fmt: skip
        text = text.replace(secret, stand_in)
    return text


def leaks(text: str) -> list[str]:
    return [s for s in (str(Path.home()), getpass.getuser(), socket.gethostname()) if s in text]


def export(state: Path, out: Path, cells: Path | None) -> list[Path]:
    written: list[Path] = []

    def put(rel: str, text: str) -> None:
        text = scrub(text)
        if found := leaks(text):
            raise SystemExit(f"{rel}: still names {found} after scrubbing")
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        written.append(target)

    names: set[str] = set()
    sources: dict[str, set[str]] = {}
    for stem in PLANS:
        toml = state / f"{stem}.toml"
        plan = tomllib.loads(toml.read_text())["plan"]
        names.add(plan["name"])
        sources.setdefault(plan["results"], set()).add(plan["name"])
        put(f"plans/{stem}.toml", toml.read_text())
        # A lane variant replays the plans its planning pass wrote once; publish them beside it.
        for variant in tomllib.loads(toml.read_text()).get("variants", {}).values():
            if replayed := variant.get("lane", {}).get("plans"):
                put(f"plans/{Path(replayed).name}", Path(replayed).read_text())
        put(f"tasks/{plan['taskset']}", (state / plan["taskset"]).read_text())
        report = state / plan["report"]
        if report.is_file():
            put(f"reports/{plan['report']}", report.read_text())

    rows = []
    for results in sorted(sources):
        for line in (state / results).read_text().splitlines():
            if line.strip() and json.loads(line).get("plan") in names:
                rows.append(line)
    put("results.jsonl", "\n".join(rows) + "\n")

    if cells is not None:
        body = [ln for ln in cells.read_text().splitlines() if ln.split("\t", 1)[0] in names]
        put("cells.tsv", "\n".join([CELLS_HEADER, *body]) + "\n")
    return written


def _selfcheck() -> None:
    home = str(Path.home())
    sample = f'{{"repo": "{home}/Documents/GitHub/hai-os/hai-context", "x": "{home}/.venv"}}'
    assert scrub(sample) == '{"repo": "hai-context", "x": "~/.venv"}', scrub(sample)
    assert not leaks(scrub(sample))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("state", type=Path, help="the bench's state directory holding the plan files")
    ap.add_argument("--cells", type=Path, help="cells.py output to publish as cells.tsv")
    ap.add_argument("--out", type=Path, default=HERE)
    args = ap.parse_args(argv)
    _selfcheck()
    for path in export(args.state.expanduser(), args.out, args.cells):
        print(path.relative_to(args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
