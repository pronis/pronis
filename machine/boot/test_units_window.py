"""The window context reports for this computer's own model must equal the context
llama-server is started with (omp-tabs plan, chunk 1)."""

import re
from pathlib import Path

UNITS = Path(__file__).parent / "units"


def env_value(unit: str, key: str) -> int:
    found = re.findall(rf"^Environment={key}=(\d+)\s*$", (UNITS / unit).read_text(), re.M)
    assert len(found) == 1, f"{unit} must set {key} exactly once"
    return int(found[0])


def test_context_window_matches_llama_ctx_size():
    window = env_value("pronis-context.service", "PRONIS_CONTEXT_WINDOW")
    assert window == env_value("pronis-llama-server.service", "LLAMA_CTX_SIZE")
