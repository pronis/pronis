"""Unattended git never opens a password window on the owner's desktop.

GIT_TERMINAL_PROMPT=0 only stops the tty prompt: git still runs SSH_ASKPASS
(ksshaskpass on KDE) on a 401 unless GIT_ASKPASS is set first.
"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCES = ["machine", "background", "memory", "hai-context/src", "hai-surface/src"]


def _lines():
    for top in SOURCES:
        for path in (ROOT / top).rglob("*"):
            if path.suffix not in {".py", ".sh"} or ".venv" in path.parts or path.name == pathlib.Path(__file__).name:
                continue
            for n, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
                if re.search(r"GIT_TERMINAL_PROMPT\"?\s*[:=]\s*\"?0", line):
                    yield path, n, line


def test_every_unattended_git_call_also_silences_askpass():
    hits = list(_lines())
    assert hits, "no GIT_TERMINAL_PROMPT=0 call found: the scan is broken"
    bare = [f"{p.relative_to(ROOT)}:{n}" for p, n, line in hits if "GIT_ASKPASS" not in line]
    assert not bare, f"GIT_TERMINAL_PROMPT=0 without GIT_ASKPASS pops ksshaskpass: {bare}"
