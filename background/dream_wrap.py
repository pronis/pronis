"""The anneal wrap as its own hourly job (`background/dreaming/jobs.toml` `dream-wrap`).

A wrap rewrites the composition's anneal memory file one calendar day at a time.
Episodes can arrive whether or not the owner is away, so the wrap runs
on the runner's `min_interval` rather than inside the dream tick's
presence-gated pass, and lands day after day until nothing is left or
`wrap_max_steps` days have landed (the rest wait for the next run).

Exit 0 when every step landed compressed, the cap was reached, or there was
nothing to wrap. Anything else exits 1 so the runner records a failure,
including a step that was closed without being compressed, which also ends the
run.
"""

from __future__ import annotations

import sys
from pathlib import Path

import dream_ports
from dream_tick import land_wrap
from trust import load_dream

DEFAULT_TIMEOUT_S = 120.0
DEFAULT_MAX_STEPS = 7


def main(argv: list[str] | None = None, anneal: object | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Land the pending anneal wrap steps through the engine")
    parser.add_argument("--dream-toml", type=Path, default=Path(__file__).with_name("dream.toml"))
    args = parser.parse_args(argv)
    gates = load_dream(args.dream_toml).get("operator", {}).get("gates", {})
    timeout = float(gates.get("wrap_timeout_s", DEFAULT_TIMEOUT_S))

    anneal = anneal or dream_ports.EngineAnneal()
    for _ in range(int(gates.get("wrap_max_steps", DEFAULT_MAX_STEPS))):
        wrap = land_wrap(anneal, timeout)
        print(f"dream-wrap: {wrap.detail}")
        if dream_ports.NOTHING_TO_WRAP in wrap.detail:
            return 0
        if not wrap.landed or wrap.degraded:
            print("dream-wrap: the wrap did not land compressed", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
