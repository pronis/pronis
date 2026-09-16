"""The audience seam: one header name and five audience names, spelled the same
in four repos that cannot import each other.

`hai-context` composes the constitution for the audience a request names, and
two lanes name one — the coding judge (`background/plugin.py`) and the research
synthesiser (`hai-research/synth.py`). Neither can import hai-context: the judge
runs under the engine's venv and the synthesiser under its own, so both restate
the constant, which is the house pattern (`CLAUDE.md`: constants a plugin needs
from a heavy sibling are restated and pinned by a test in the repo whose venv
can reach both).

What this pins is the failure that pattern makes possible. A lane whose header
name drifts does not error: the proxy sees no audience, injects nothing, and the
lane goes back to calling a model with no constitution at all — silently, which
is the exact bug the seam exists to fix.

Read as text, not imported: this repo's interpreter carries none of the three.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
IDENTITY = ROOT / "hai-context" / "src" / "hai_context" / "identity.py"
JUDGE = ROOT / "background" / "plugin.py"
SYNTH = ROOT / "hai-research" / "src" / "hai_research" / "synth.py"
COMPOSE = ROOT / "machine" / "alignment" / "compose.py"

HEADER = re.compile(r'^AUDIENCE_HEADER = "([^"]+)"$', re.MULTILINE)
AUDIENCES = re.compile(r"^AUDIENCES = \(([^)]*)\)", re.MULTILINE)
NAMED = re.compile(r'^(?:JUDGE|SYNTH)_AUDIENCE = "([^"]+)"$', re.MULTILINE)


def _one(pattern: re.Pattern[str], path: Path) -> str:
    found = pattern.findall(path.read_text(encoding="utf-8"))
    assert len(found) == 1, f"{path.name}: expected one {pattern.pattern!r}, found {found}"
    return found[0]


def _audiences(path: Path) -> tuple[str, ...]:
    names = tuple(re.findall(r'"([^"]+)"', _one(AUDIENCES, path)))
    assert names, f"{path.name}: AUDIENCES parsed empty — the pattern stopped matching"
    return names


@pytest.mark.parametrize("lane", [JUDGE, SYNTH], ids=["judge", "synth"])
def test_each_lane_spells_the_header_the_way_the_proxy_reads_it(lane):
    assert _one(HEADER, lane) == _one(HEADER, IDENTITY)


@pytest.mark.parametrize("lane", [JUDGE, SYNTH], ids=["judge", "synth"])
def test_each_lane_names_an_audience_the_composer_actually_writes(lane):
    assert _one(NAMED, lane) in _audiences(COMPOSE)


def test_the_proxy_and_the_composer_agree_on_the_whole_vocabulary():
    """The composer writes a directory per audience and the proxy reads one; a
    name in either that the other does not know is a persona nobody loads."""
    assert _audiences(IDENTITY) == _audiences(COMPOSE)


def test_every_audience_is_named_by_something():
    """Guard against the list growing a name no lane and no tier ever sends —
    dead vocabulary that reads as coverage."""
    tiers = {"owner", "trusted", "unknown"}  # security.trust.TrustTier
    lanes = {_one(NAMED, JUDGE), _one(NAMED, SYNTH)}
    assert set(_audiences(COMPOSE)) == tiers | lanes
