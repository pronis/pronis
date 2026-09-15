"""The anneal wrap as its own hourly job (`jobs.toml` `dream-wrap`).

A wrap closes a session on the composition's anneal store. The engine records
episodes whether or not the owner is away, so the wrap runs on the runner's
`min_interval` rather than inside the dream tick's presence-gated pass.

Exit 0 when a compressed wrap landed or there was nothing to wrap. Anything
else exits 1 so the runner records a failure, including a wrap that was closed
without being compressed.
"""

from __future__ import annotations

import sys
import tomllib
from pathlib import Path

import dream_ports
from dream_tick import land_wrap

DEFAULT_TIMEOUT_S = 120.0


def main(argv: list[str] | None = None, anneal: object | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Land one anneal wrap through the engine")
    parser.add_argument("--dream-toml", type=Path, default=Path(__file__).with_name("dream.toml"))
    args = parser.parse_args(argv)
    gates = tomllib.loads(args.dream_toml.read_text()).get("operator", {}).get("gates", {})
    timeout = float(gates.get("wrap_timeout_s", DEFAULT_TIMEOUT_S))

    wrap = land_wrap(anneal or dream_ports.EngineAnneal(), timeout)
    print(f"dream-wrap: {wrap.detail}")
    if wrap.landed and not wrap.degraded:
        return 0
    if dream_ports.NOTHING_TO_WRAP in wrap.detail:
        return 0
    print("dream-wrap: the wrap did not land compressed", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
