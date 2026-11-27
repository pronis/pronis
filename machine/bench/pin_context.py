"""Pin `context = false` on archived plans' omp agent variants that relied on the old default.

`context` defaulted to false until 2026-11-27 and now defaults to true; a plan written before then
names a bare agent by leaving the key out. This writes the key in, so a rerun still runs what ran.
Usage: pin_context.py <plan.toml>...
"""
import re, sys, tomllib
from pathlib import Path


def pin(path: Path) -> list[str]:
    text = path.read_text()
    pinned = []
    for name, v in tomllib.loads(text).get("variants", {}).items():
        if "agent" in v and "context" not in v and not v.get("harness"):
            head = re.search(rf"^\[variants\.{re.escape(name)}\]\n", text, re.M)
            agent = re.compile(r"^agent\s*=.*\n", re.M).search(text, head.end())
            text = text[:agent.end()] + "context = false\n" + text[agent.end():]
            pinned.append(name)
    if pinned:
        path.write_text(text)
    assert all("context" in v for v in tomllib.loads(text).get("variants", {}).values() if "agent" in v and not v.get("harness"))
    return pinned


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(arg, pin(Path(arg)))
