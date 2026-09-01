#!/usr/bin/env python3
"""Generate machine/PROFILE.md from live hardware-detection command output.

Every command is run fresh at generation time and its output quoted verbatim,
failures included (PRD R15 spirit) — this is a record of what actually
happened on this box, not an assumption about what should happen.
"""
import json
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "machine" / "PROFILE.md"
TIMEOUT = 30


def run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, out.strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]}: timed out after {TIMEOUT}s"


def block(title, cmd_str, rc, out):
    status = "ok" if rc == 0 else f"exit {rc}"
    body = out if out else "(no output)"
    return f"### {title}\n\n`$ {cmd_str}` — {status}\n\n```\n{body}\n```\n"


def section_tool(name, cmd):
    if shutil.which(cmd[0]) is None:
        return f"### {name}\n\nnot installed — skipped.\n"
    rc, out = run(cmd)
    return block(name, " ".join(cmd), rc, out)


def llmfit_json(args):
    cmd_str = "llmfit --json " + " ".join(args)
    rc, out = run(["llmfit", "--json", *args])
    raw = block("llmfit " + " ".join(args), cmd_str, rc, out)
    if rc != 0:
        return None, raw
    try:
        return json.loads(out), raw
    except json.JSONDecodeError:
        return None, raw


def top_candidates(data, n=5):
    if not data or not data.get("models"):
        return "(no data)"
    lines = ["| model | score | fit | run_mode | tok/s est. |", "|---|---|---|---|---|"]
    for m in data["models"][:n]:
        lines.append(
            f"| {m.get('name')} | {m.get('score')} | {m.get('fit_level')} | "
            f"{m.get('run_mode')} | {m.get('estimated_tps')} |"
        )
    return "\n".join(lines)


def best_candidate(data):
    if not data or not data.get("models"):
        return "(none)"
    m = data["models"][0]
    return f"{m.get('name')} ({m.get('fit_level')}, ~{m.get('estimated_tps')} tok/s)"


def tiiny_cell(plan_data):
    if not plan_data:
        return "(plan unavailable)"
    cur = plan_data.get("current", {})
    tps = cur.get("estimated_tps")
    tps_str = f"{tps:.2f}" if isinstance(tps, (int, float)) else str(tps)
    return (
        f"Qwen/Qwen3.5-27B — {cur.get('fit_level')} fit, {cur.get('run_mode')}, "
        f"~{tps_str} tok/s (llmfit cpu_only heuristic; the device's ~190 TOPS NPU "
        "is not modeled, so this is a floor, not a ceiling)"
    )


def presets_table(gpu_data, cpu_data, plan_data):
    rows = [
        (
            "This box — CPU tier (no GPU offload)",
            best_candidate(cpu_data),
        ),
        (
            "This box — GPU tier (RTX 4050, 6 GB)",
            best_candidate(gpu_data),
        ),
        (
            "Tiiny AI Pocket Lab tier — 80GB unified LPDDR5X, 12-core ARM, ~190 TOPS NPU",
            tiiny_cell(plan_data),
        ),
    ]
    lines = ["| Tier | Top candidate |", "|---|---|"]
    for tier, cell in rows:
        lines.append(f"| {tier} | {cell} |")
    return "\n".join(lines)


def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts = [
        f"# Hardware profile\n\nGenerated {now} by `machine/scripts/profile_hardware.py`. "
        "Every value below is quoted from a command run at generation time, failures "
        "included.\n"
    ]

    parts.append("## Detection tools\n")
    parts.append(section_tool("fastfetch", ["fastfetch"]))
    parts.append(section_tool("inxi", ["inxi", "-Fz"]))

    parts.append("## GPU\n")
    # nvidia-smi cannot reach the driver from inside a conductor task's sandbox and
    # exits 9 there; on the real desktop it answers. Regenerate unsandboxed for a
    # profile that describes the machine rather than the sandbox.
    parts.append(
        "`nvidia-smi` exits 9 inside a sandboxed agent task even though the driver is "
        "healthy — regenerate this file unsandboxed if the section below shows that failure.\n"
    )
    parts.append(section_tool("nvidia-smi", ["nvidia-smi"]))

    parts.append("## Memory\n")
    parts.append(section_tool("free", ["free", "-h"]))

    parts.append("## Disk\n")
    parts.append(section_tool("df", ["df", "-h", "/"]))

    parts.append("## CPU\n")
    parts.append(section_tool("lscpu", ["lscpu"]))

    parts.append("## llmfit candidates — this box, as detected\n")
    data_default, raw_default = llmfit_json(["recommend", "-n", "5", "--use-case", "general"])
    parts.append(raw_default)
    parts.append("\n" + top_candidates(data_default) + "\n")

    parts.append("## llmfit candidates — this box, CPU-only (`--memory 0`)\n")
    data_cpu, raw_cpu = llmfit_json(["--memory", "0", "recommend", "-n", "5", "--use-case", "general"])
    parts.append(raw_cpu)
    parts.append("\n" + top_candidates(data_cpu) + "\n")

    parts.append(
        "## llmfit plan — Qwen/Qwen3.5-27B on Tiiny AI Pocket Lab "
        "(80G unified RAM, 12-core ARM, no discrete GPU)\n"
    )
    plan_cmd = [
        "llmfit", "--json", "--ram", "80G", "--cpu-cores", "12", "--memory", "0",
        "plan", "Qwen/Qwen3.5-27B", "--context", "8192",
    ]
    rc, out = run(plan_cmd)
    parts.append(block("llmfit plan", " ".join(plan_cmd), rc, out))
    plan_data = None
    if rc == 0:
        try:
            plan_data = json.loads(out)
        except json.JSONDecodeError:
            plan_data = None

    parts.append("## Presets\n")
    # llmfit's throughput figures are heuristics, not measurements, and the owner
    # assessed the tool as unreliable for exactly this before (2026-09-01). Nothing
    # should size a lane off this table until a real model has been timed on the box.
    parts.append(
        "**Estimates, not measurements.** Every tok/s below is llmfit's heuristic — "
        "the tool has been judged unreliable for this on this machine, and the CPU-tier "
        "row in particular reads implausibly fast. Treat the ranking as a shortlist to "
        "test, never as a number to design against; replace a row with a timed run "
        "(llama.cpp, real GGUF, real prompt) before anything depends on it.\n"
    )
    parts.append(presets_table(data_default, data_cpu, plan_data))

    OUT.write_text("\n".join(parts) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
