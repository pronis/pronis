"""Contract: the laptop-pooling kit ships off on every box (D.149).

`ggml-rpc-server` has no authentication: whoever reaches its port runs compute
on the box and reads the tensors sent to it. So the tracked worker unit binds to
loopback, which reaches nobody, and the head box's `llama-server` names no peer;
a box that pools sets both in its own drop-ins (docs/how-to/pool-laptops.md).
"""

from __future__ import annotations

import re
from pathlib import Path

UNITS = Path(__file__).resolve().parents[2] / "machine" / "boot" / "units"


def _env(text: str) -> dict[str, str]:
    pairs = re.findall(r"^Environment=([A-Z_]+)=(.*)$", text, re.M)
    assert pairs, "no Environment= lines parsed"
    return dict(pairs)


def test_the_worker_binds_to_loopback_by_default():
    text = (UNITS / "pronis-rpc-worker.service").read_text(encoding="utf-8")
    assert _env(text)["PRONIS_RPC_HOST"] == "127.0.0.1"
    assert '-H "$${PRONIS_RPC_HOST:-$$HAI_RPC_HOST}"' in text, "the bind address must come from HAI_RPC_HOST"


def test_the_model_server_names_no_peer_by_default():
    text = (UNITS / "pronis-llama-server.service").read_text(encoding="utf-8")
    assert _env(text)["LLAMA_RPC_ARGS"] == ""
    exec_start = next(line for line in text.splitlines() if line.startswith("ExecStart="))
    assert "$LLAMA_RPC_ARGS" in exec_start


def test_no_tracked_file_enables_the_worker():
    root = UNITS.parents[2]
    hits = [
        path for path in (root / "machine").rglob("*")
        if path.is_file() and path.suffix in {".sh", ".py", ".service", ".target"}
        and path.name != Path(__file__).name
        and re.search(r"enable[^\n]*hai-rpc-worker", path.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert hits == []
