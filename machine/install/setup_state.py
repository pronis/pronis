#!/usr/bin/env python3
"""Is this box installed, or only running? — one JSON object on stdout.

The cockpit's impaired strip answers "what is up right now". This answers the
other question, the one a box mid-build fails at silently: has `install.sh`
actually finished here. It lives beside that script rather than in a sidecar
because it restates the script's own six steps, and `test_setup_state.py` is
what holds the two lists together.

Every check is a file on disk — no process is probed, nothing is started — so
the answer is the same with the whole composition down, which is exactly the
box that needs telling. Stdlib only, so any python3 can run it:

    machine/install/setup_state.py        # {"done": false, "steps": [...]}

What is checked is what the installer leaves behind, in its own order: the
checkouts, their venvs, the per-principal tokens, the twelve units, the engine
config's sections, and the model backend the installer deliberately does not
install (`model-backend.sh`, its seventh step).

A re-run fixes a missing token, a missing unit and a missing venv. It does
**not** edit an engine config that already exists: install.sh prints the lines
to add and changes nothing. So a config row here names the section it wants,
and the terminal that re-runs the installer is where the rest is printed.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

#: The composition root: this file's own checkout, the way `install.sh` takes
#: `$ROOT` from its own location rather than from a path written down anywhere.
DEFAULT_ROOT = str(Path(__file__).resolve().parents[2])

#: install.sh's REPO_LIST, engine first. Restated rather than parsed out of the
#: shell; `test_setup_state.py` is what holds the two together.
REPOS = (
    "EvolveJarvis", "hai-context", "hai-surface", "hai-senses",
    "hai-voice", "hai-texting", "hai-research", "hai-hands",
)

#: install.sh's PRINCIPALS: one token file per caller under ~/.config/hai/tokens.
PRINCIPALS = (
    "gateway", "surface", "senses", "scheduler", "doctor",
    "evals", "cockpit", "research", "claude-code",
)

#: Every section and key install.sh greps an existing engine config for, in its
#: order, as (pattern, what it buys when it is missing). A `^` here is the same
#: anchor its `grep -q '^\\[tools\\]'` uses.
CONFIG_KEYS: tuple[tuple[str, str], ...] = (
    (r"18701", "the engine still talks to its own default, not hai-context"),
    (r"^\[tools\]", "the agent is offered the engine's default three tools only"),
    (r"^\[plugins\]", "no sidecar registers with the engine"),
    (r"^\[channel\]", "the senses queue never drains"),
    (r"^\[analytics\]", "upstream's usage analytics stay on"),
    (r"^\[security\.approval_policy\]", "no approval bars: the dial decides nothing"),
    (r"^taint_tracking", "external content is not stamped"),
    (r"^sink_policy_asks", "a sink-policy hit is refused rather than put to you"),
    (r"^trust_local_mcp", "every MCP result counts as external"),
    (r"^require_auth", "any local process can answer an approval"),
    (r"^policy_decide_endpoint", "the omp-hai launcher blocks every tool call"),
    (r"^policy_write_principals", "the gate panel can read the bar but not change it"),
    (r"^memory_wrap_principals", "the dream tick cannot land its anneal wrap"),
    (r"^sandboxed", "the coder lane's sandboxed runs ask you about every call"),
    (r"^\[channel\.identity\]", "a stranger and the owner are the same principal"),
)

#: What the button starts: the key of `terminals.toml`'s installer entry.
LAUNCHER = "install"


def read(root: str | None = None) -> dict:
    """Every step's verdict, and whether the box is done.

    `done` is false when any step but the model backend is incomplete. The
    model is a decision and 2.9 GB, and `install.sh` never spends it — so it is
    reported with the command that would, and never holds the banner open.
    """
    here = Path(root or DEFAULT_ROOT).expanduser()
    steps = [
        _repositories(here),
        _dependencies(here),
        _tokens(),
        _units(here),
        _engine_config(),
        _model(here),
        _shared_memoryfield(here),
    ]
    return {
        "checked": datetime.now(UTC).isoformat(timespec="seconds"),
        "root": str(here),
        "launcher": LAUNCHER,
        "done": all(s["ok"] for s in steps if s["blocking"]),
        "steps": steps,
    }


def _step(step_id: str, label: str, missing: list[str], detail: str,
          *, blocking: bool = True, fix: str | None = None) -> dict:
    """One row. `missing` empty is the whole definition of ok."""
    return {
        "id": step_id,
        "label": label,
        "ok": not missing,
        "missing": missing,
        "detail": detail,
        "blocking": blocking,
        "fix": fix,
    }


def _repositories(root: Path) -> dict:
    missing = [name for name in REPOS if not (root / name).is_dir()]
    return _step("repositories", "checkouts", missing,
                 f"{len(REPOS) - len(missing)}/{len(REPOS)} in {root}")


def _shared_memoryfield(root: Path) -> dict:
    """The `hai-memoryfield` checkout (D.52). Not blocking: without it, learned
    pages stay on this box, which is how a box off the owner's Forgejo runs."""
    missing = [] if (root / "hai-memoryfield" / ".git").is_dir() else ["hai-memoryfield"]
    return _step("memoryfield", "shared memoryfield", missing,
                 "learned pages shared through Forgejo" if not missing
                 else "learned pages stay on this box", blocking=False,
                 fix=f"git clone --origin forgejo <forgejo>/hai/hai-memoryfield.git "
                     f"{root / 'hai-memoryfield'}")


def _dependencies(root: Path) -> dict:
    """`uv sync` leaves a venv interpreter; nothing else here proves the sync ran."""
    present = [name for name in REPOS if (root / name / ".venv/bin/python").exists()]
    missing = [name for name in REPOS if name not in present]
    return _step("dependencies", "dependencies", missing,
                 f"{len(present)}/{len(REPOS)} repos have a .venv")


def _tokens() -> dict:
    directory = Path(os.environ.get("HAI_TOKEN_DIR", "~/.config/hai/tokens")).expanduser()
    missing = [p for p in PRINCIPALS
               if not (directory / p).is_file() or (directory / p).stat().st_size == 0]
    return _step("tokens", "tokens", missing,
                 f"{len(PRINCIPALS) - len(missing)}/{len(PRINCIPALS)} principals in {directory}")


def _units(root: Path) -> dict:
    """The units are symlinked, never copied, so a broken link is as missing as none."""
    shipped = sorted(p.name for p in (root / "machine/boot/units").glob("hai*"))
    installed = Path(
        os.environ.get("XDG_CONFIG_HOME", "~/.config")
    ).expanduser() / "systemd/user"
    missing = [name for name in shipped if not (installed / name).exists()]
    return _step("units", "systemd units", missing,
                 f"{len(shipped) - len(missing)}/{len(shipped)} installed in {installed}"
                 if shipped else "no units found in the checkout")


def engine_config_path() -> Path:
    """Where OpenJarvis reads its config — resolved the way it resolves it.

    `get_config_dir()` takes `$OPENJARVIS_HOME`, then `$XDG_DATA_HOME/openjarvis`,
    then `~/.openjarvis`, and which branch a box takes depends on the environment
    of whoever is asking: a login shell here exports no `XDG_DATA_HOME` and the
    systemd --user manager does. Asking the engine's own venv would be exact and
    costs a subprocess on every read, so the precedence is mirrored — but a
    candidate that *exists* wins over one that merely comes first, which is what
    keeps this sidecar's answer the same as the owner's shell's.
    """
    candidates = []
    if os.environ.get("OPENJARVIS_HOME"):
        candidates.append(Path(os.environ["OPENJARVIS_HOME"]) / "config.toml")
    if os.environ.get("XDG_DATA_HOME"):
        candidates.append(Path(os.environ["XDG_DATA_HOME"]) / "openjarvis/config.toml")
    candidates.append(Path("~/.openjarvis/config.toml").expanduser())
    for path in candidates:
        if path.is_file():
            return path
    return candidates[0]


def _engine_config() -> dict:
    path = engine_config_path()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return _step("engine", "engine config", ["the file itself"],
                     f"{path} does not exist — a run writes it whole")
    absent = [(pattern, why) for pattern, why in CONFIG_KEYS
              if not re.search(pattern, text, re.MULTILINE)]
    missing = [pattern.lstrip("^").replace("\\", "") for pattern, _ in absent]
    detail = f"{len(CONFIG_KEYS) - len(missing)}/{len(CONFIG_KEYS)} sections in {path}"
    if absent:
        # A re-run refuses to edit a config that exists: it prints what to add.
        detail += f" — {absent[0][1]}"
    return _step("engine", "engine config", missing, detail)


def _model(root: Path) -> dict:
    """The seventh step, read out of the unit that serves it (`observe.model`)."""
    unit = root / "machine/boot/units/hai-llama-server.service"
    try:
        text = unit.read_text(encoding="utf-8")
    except OSError:
        return _step("model", "model backend", ["the unit"],
                     f"{unit} is not in this checkout", blocking=False)
    field = _unit_field(text)
    gguf, server = Path(field("Environment=LLAMA_MODEL")), Path(field("ConditionPathExists"))
    missing = ([] if server.is_file() else ["llama-server"]) + \
              ([] if gguf.is_file() else [gguf.name or "model"])
    return _step(
        "model", "model backend", missing,
        f"{gguf.name} behind {server}" if not missing
        else "no model behind the proxy — hai-llama-server skips silently",
        blocking=False,
        fix=str(root / "machine/install/model-backend.sh") if missing else None,
    )


def _unit_field(text: str):
    """`Environment=LLAMA_MODEL=/path` has two `=`; strip the prefix, never split."""
    home = str(Path.home())

    def field(prefix: str) -> str:
        for line in text.splitlines():
            if line.startswith(prefix):
                return line[len(prefix):].lstrip("=").strip().replace("%h", home)
        return ""

    return field


def main() -> int:
    print(json.dumps(read(os.environ.get("HAI_REPOS")), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
