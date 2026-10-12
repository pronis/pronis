"""The audience seam: two header names, three readers and five kinds of work,
spelled the same in four repos that cannot import each other (D.84).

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
KIND_HEADER = re.compile(r'^KIND_HEADER = "([^"]+)"$', re.MULTILINE)
AUDIENCES = re.compile(r"^AUDIENCES = \(([^)]*)\)", re.MULTILINE)
KINDS = re.compile(r"^KINDS = \(([^)]*)\)", re.MULTILINE)
NAMED = re.compile(r'^(?:JUDGE|SYNTH)_AUDIENCE = "([^"]+)"$', re.MULTILINE)
NAMED_KIND = re.compile(r'^(?:JUDGE|SYNTH)_KIND = "([^"]+)"$', re.MULTILINE)


def _one(pattern: re.Pattern[str], path: Path) -> str:
    found = pattern.findall(path.read_text(encoding="utf-8"))
    assert len(found) == 1, f"{path.name}: expected one {pattern.pattern!r}, found {found}"
    return found[0]


def _names(pattern: re.Pattern[str], path: Path) -> tuple[str, ...]:
    names = tuple(re.findall(r'"([^"]+)"', _one(pattern, path)))
    assert names, f"{path.name}: {pattern.pattern!r} parsed empty — the pattern stopped matching"
    return names


@pytest.mark.parametrize("lane", [JUDGE, SYNTH], ids=["judge", "synth"])
def test_each_lane_spells_both_headers_the_way_the_proxy_reads_them(lane):
    assert _one(HEADER, lane) == _one(HEADER, IDENTITY)
    assert _one(KIND_HEADER, lane) == _one(KIND_HEADER, IDENTITY)


@pytest.mark.parametrize("lane", [JUDGE, SYNTH], ids=["judge", "synth"])
def test_each_lane_names_a_reader_and_a_kind_the_composer_actually_writes(lane):
    assert _one(NAMED, lane) in _names(AUDIENCES, COMPOSE)
    assert _one(NAMED_KIND, lane) in _names(KINDS, COMPOSE)


def test_the_proxy_and_the_composer_agree_on_the_whole_vocabulary():
    """The composer writes a directory per reader and kind and the proxy reads
    one; a name in either that the other does not know is a persona nobody loads."""
    assert _names(AUDIENCES, IDENTITY) == _names(AUDIENCES, COMPOSE)
    assert _names(KINDS, IDENTITY) == _names(KINDS, COMPOSE)


def test_readers_are_the_trust_tiers_and_nothing_else():
    assert set(_names(AUDIENCES, COMPOSE)) == {"owner", "trusted", "unknown"}  # security.trust.TrustTier
