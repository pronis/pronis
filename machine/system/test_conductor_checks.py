"""The gates cannot pass by collecting nothing, and the floor only goes up.

Threat model T17. Installation and checking are this system's own trusted
computing base: every security property in `machine/THREAT_MODEL.md` is asserted
by a check, so a check that can pass vacuously is a silent removal of a control.
Until 2026-09-06 eight component checks read pytest's "no tests collected"
(exit 5) as a pass, which by then could only mean a broken import had hidden
every test. All eight were fixed one at a time; this is the meta check that
keeps them fixed and covers the ninth repo the same way.

Two properties, both read statically — running nine suites here would cost
minutes and prove only that today's tree is green, not that the gate would
notice tomorrow's empty one:

1. Every `.conductor-check` fails when pytest reports zero collected tests, and
   the repo it guards really has test files, so no "nothing to gate yet" branch
   is reachable.
2. EvolveJarvis's `FLOOR=` is at least the highest value it has ever held. The
   rulebook says a task may raise FLOOR and never lower it; that is a rule a
   gate should enforce rather than a rule a task should remember.
"""

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EVOLVE = REPO / "EvolveJarvis"

def _real(name: str) -> str:
    """A repo's folder as it is on this box: `hai-voice` on a fresh clone, `voice` once renamed (a link keeps the old name)."""
    if name == "hai-os":
        return REPO.name
    path = REPO / name
    # A box renamed without the old-name link has only the plain folder.
    if not path.exists() and (REPO / name.removeprefix("hai-")).exists():
        path = REPO / name.removeprefix("hai-")
    return path.resolve().name


# Every repo in the composition carries one, per RULES.md "Checks".
EXPECTED = {_real(n) for n in (
    "hai-os",
    "EvolveJarvis",
    "hai-context",
    "hai-hands",
    "hai-research",
    "hai-senses",
    "hai-surface",
    "hai-texting",
    "hai-voice",
)}

# The dirs each gate hands to pytest — where its test files must actually be.
TEST_DIRS = {_real("hai-os"): ("machine", "background", "memory"), _real("hai-prospects"): (".",), _real("hai-money"): ("test",)}
# hai-money is a node project: `node --test` collects *.test.mjs.
TEST_GLOBS = {_real("hai-money"): "*.test.mjs"}

# Shape 1, the sidecars and the composition root: pytest's status is captured
# and a branch on 5 (pytest's "collected nothing") exits nonzero.
RC_IS_5 = re.compile(r'\[\s*"\$rc"\s*(?:=|-eq)\s*5\s*\]')
RC_IS_0 = re.compile(r'\[\s*"\$rc"\s*(?:=|-eq)\s*0\s*\]')
# Shape 2, EvolveJarvis: the count is parsed out of pytest's summary, and both
# an absent count and a count under the floor fail.
COUNT_ABSENT = re.compile(r'\[\s*-n\s*"\$passed"\s*\]')
COUNT_BELOW_FLOOR = re.compile(r'"\$passed"\s*-ge\s*"\$FLOOR"')

FLOOR_LINE = re.compile(r"^FLOOR=(\d+)", re.M)
FLOOR_ADDED = re.compile(r"^\+FLOOR=(\d+)", re.M)


def _checks():
    found = sorted([REPO / ".conductor-check", *REPO.glob("*/.conductor-check")])
    return [p for p in found if p.is_file()]


def _has_tests(repo: Path) -> bool:
    name = repo.resolve().name  # the gate of a repo's old-name link is the same repo's
    for d in TEST_DIRS.get(name, ("tests",)):
        if next((repo / d).rglob(TEST_GLOBS.get(name, "test_*.py")), None) is not None:
            return True
    return False


def test_no_conductor_check_can_pass_on_zero_collected_tests():
    checks = _checks()
    names = {p.parent.name for p in checks}
    # Assert the population before asserting over its contents: a glob that
    # stopped matching would otherwise report a pass it never made.
    assert len(checks) >= 9, f"only {len(checks)} .conductor-check files found: {sorted(names)}"
    assert EXPECTED <= names, f"missing a gate for {sorted(EXPECTED - names)}"

    ungated, testless = [], []
    for check in checks:
        text = check.read_text()
        rc5 = RC_IS_5.search(text)
        if rc5:
            rc0 = RC_IS_0.search(text, rc5.end())
            branch = text[rc5.end() : rc0.start() if rc0 else len(text)]
            if "exit 1" not in branch:
                ungated.append(f"{check.parent.name}: rc=5 branch does not exit nonzero")
        elif not (COUNT_ABSENT.search(text) and COUNT_BELOW_FLOOR.search(text)):
            ungated.append(f"{check.parent.name}: no zero-collection guard at all")
        if not _has_tests(check.parent):
            testless.append(check.parent.name)
    assert not ungated, "gates that accept an empty suite: " + "; ".join(ungated)
    # Several gates still call rc=5 an honest OK when the repo has no test files
    # yet. That escape hatch is only safe while it is unreachable.
    assert not testless, "repos whose gate would pass with no tests at all: " + ", ".join(testless)


def test_the_evolve_pass_floor_never_drops_below_a_value_it_already_held():
    # Git history is the high-water mark: it needs no second file to keep in
    # sync, and it is the only record that survives a task editing the gate and
    # committing in one step — comparing against HEAD alone would be vacuous
    # exactly when conductor runs the gate, which is after the commit.
    current = FLOOR_LINE.search((EVOLVE / ".conductor-check").read_text())
    assert current, "no FLOOR= line in EvolveJarvis/.conductor-check"
    log = subprocess.run(
        ["git", "-C", str(EVOLVE), "log", "-p", "--", ".conductor-check"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    history = [int(m) for m in FLOOR_ADDED.findall(log)]
    assert history, "no FLOOR= value found in the gate's git history — history rewritten?"
    peak = max(history)
    assert int(current.group(1)) >= peak, (
        f"FLOOR is {current.group(1)} but has been {peak}; a task may raise it, never lower it"
    )
