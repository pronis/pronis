"""``doctor`` — the verbatim state of every part of the composition.

Every other status surface summarises: ``pronis status`` (D4) answers "is the
unit up", the installer answers "did it install". This one answers "what did
the part actually say when asked", and prints that answer unedited — an HTTP
status line and the first bytes of the body, or the exact OSError text, or the
stat of a file. A summary hides the one detail that would have named the fault.

Three statuses, and the difference between the last two matters:

``up``        the part answered as its own supervision config expects
``impaired``  the part is there and answered wrongly (wedged, empty, mispermissioned)
``absent``    nothing is there at all — not started, not built, not minted

The JSON twin (``last.json``) carries the same rows plus ``wired``: OpenHuman's
honest capability flag, false for every part the composition does not call yet.
An unwired part that is absent is the expected state, not a fault, and never
fails the exit code.

The doctor's own token (principal ``doctor``) is read in-process and sent as a
bearer to 127.0.0.1 only. It is never printed, never written to the JSON twin,
and never passed on a command line (Spec 2 rule 5).

stdlib only (RULES.md: python in the composition is stdlib + openjarvis + pytest).
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
from openjarvis.core.pronis import env as pronis_env, home as pronis_home
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import textwrap
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "background"))
import vault_paths  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from machine import box_paths  # noqa: E402
from machine.addons.addons import switched_on  # noqa: E402

# The vault row's target: its path is the box's config (`background/vault_paths.py`), never a literal.
VAULT = "@vault"
# An addon row's target: `@addon:<dir>/<path>`, found where the addons step put that checkout.
ADDON = "@addon:"
DEFAULT_URLOPEN: Callable = urllib.request.urlopen
REPO_ROOT = Path(__file__).resolve().parents[2]
UNITS_DIR = REPO_ROOT / "machine" / "boot" / "units"
DEFAULT_JSON = Path(__file__).resolve().parent / "last.json"
DEFAULT_TOKEN_FILE = pronis_home("config") / "token"
# One file per principal, minted by machine/install/install.sh. The single file above is
# the pre-migration shape and stays readable, so an already-installed box still works.
DEFAULT_TOKEN_DIR = pronis_home("config") / "tokens"
# The engine; the pre-migration shared secret authenticates as this one, and it is the
# only principal context lets drive the cloud escalation lane.
GATEWAY = "gateway"
DOCTOR = "doctor"
BODY_CHARS = 160
# The bound T12 argues for. 1000 unacked is ~4 h of this box's measured arrival
# rate (138 events in 36 min) with nothing draining at all, while a live drain
# clears it in ~31 s (32 rows per 1 s poll, senses channel.py:35-36). An
# hour-old head is three orders of magnitude past that poll. Neither number is
# the control on its own: depth alone reds a burst, an old head alone reds one
# poison row retrying while the rest of the queue drains fine.
QUEUE_TARGET = "~/.local/state/pronis/senses/queue.db"
QUEUE_DEPTH_LIMIT = 1000
QUEUE_STALL_S = 3600.0

UP, IMPAIRED, ABSENT = "up", "impaired", "absent"
#: An optional program never installed (Claude Code, omp): a note, never a red line.
MISSING = "missing"
#: The engine's own doctor (`jarvis doctor --json`), each of its rows shown as one of ours.
ENGINE_DOCTOR = "engine doctor"
ENGINE_ROW = "engine: "
GATEWAY_UNIT = "pronis-gateway.service"


@dataclass(frozen=True)
class Part:
    """One thing to ask. ``unit`` names D4's unit so its port table wins over the
    local fallback below; ``wired`` is false while nothing in the composition
    calls this part."""

    name: str
    kind: str  # http | token | path | command | import | queue | unit | engine
    target: str
    wired: bool = True
    unit: str | None = None
    strict: bool = True  # http: a non-2xx answer is impaired rather than up
    auth: bool = False
    note: str = ""
    require: str = ""  # path: a name that must exist directly under target
    args: tuple[str, ...] = ("--version",)  # command: invoked, exit status read
    timeout: float = 5.0  # command, http: seconds before it counts as hung
    missing_exit: int | None = None  # command: the exit status that means missing, not impaired
    expect: str = ""  # command: text the output must carry (the pinned version), else impaired
    module: str = ""  # import: dotted module imported with target on sys.path
    call: Callable[[object], str] | None = None  # import: run against the module
    off_switch: str = ""  # a file whose presence means the owner turned this part off on this box
    addon: str = ""  # the addon (off by default) this part serves: not switched on, it reads as off


def _check_voice(mod) -> str:
    """``frames`` is stdlib-only PCM chunking — real code, no hardware, no model."""
    chunks = list(mod.frames([0, 1, 2, 3, 4, 5, 6, 7], 4))
    if [list(c) for c in chunks] != [[0, 1, 2, 3], [4, 5, 6, 7]]:
        raise AssertionError(f"frames(8 samples, size 4) -> {chunks!r}, want two 4-sample frames")
    return f"voice.frames(8 samples, size 4) -> {len(chunks)} frames"


def _check_texting(mod) -> str:
    """``resolve`` is the pure handle->display-name lookup identity.py exists for."""
    name = mod.resolve("alice", {"alice": "Alice A."})
    if name != "Alice A.":
        raise AssertionError(f"resolve('alice', {{'alice': 'Alice A.'}}) -> {name!r}, want 'Alice A.'")
    return f"texting.resolve('alice', {{'alice': 'Alice A.'}}) -> {name!r}"


def _check_research(mod) -> str:
    """``grade`` is wiki.py's mechanical evidence grade — pure, no fetch, no LLM."""
    grade = mod.grade("http://x", "abc", "xxx abc yyy")
    if grade != "quoted":
        raise AssertionError(f"grade(url, quote, text-with-quote) -> {grade!r}, want 'quoted'")
    return f"research.wiki.grade(url, quote, text-with-quote) -> {grade!r}"


# The fallback port table, used verbatim when machine/boot/units/ is absent.
# Every http row that D4 supervises carries its unit name, and the URL and
# strictness are re-read from that unit when it exists — one port table, D4's.
PARTS: tuple[Part, ...] = (
    Part("openjarvis server", "http", "http://127.0.0.1:8000/health", unit="pronis-gateway.service"),
    # No unit: the server's own health URL is its internal port, and this row is
    # the public :18703 through pronis-llama-proxy.socket — which starts the model,
    # so a doctor run loads it (the price of asking it for a real answer).
    # Its documented off switch (docs/models.md) makes it expected-absent, and unprobed.
    # The wait outlasts that load (up to 40 s cold, D.63), or a healthy model reads absent.
    Part("model endpoint", "http", "http://127.0.0.1:18703/health", timeout=60.0,
         off_switch="~/.config/systemd/user/pronis-llama-server.service.d/off.conf"),
    # No unit either, since the embedder became socket-activated (D.67): its unit's
    # health URL is the backend port, closed whenever the embedder idles off.
    Part("embed endpoint", "http", "http://127.0.0.1:18706/health"),
    Part("surface :18700", "http", "http://127.0.0.1:18700/", unit="pronis-surface.service",
         strict=False, auth=True,
         note="WebSocket-only, no health path: any HTTP answer proves the process is alive"),
    Part("context :18701", "http", "http://127.0.0.1:18701/healthz",
         unit="pronis-context.service", auth=True),
    Part("senses :18702", "http", "http://127.0.0.1:18702/healthz",
         unit="pronis-senses.service", strict=False, auth=True),
    Part("senses queue", "queue", QUEUE_TARGET,
         note="the reported condition is growth without a reader, never raw size: "
              "depth AND a head that has sat unread ($PRONIS_SENSES_QUEUE overrides)"),
    # No port: a WebKit window. It crash-looped unseen on a box where every row here read up (2026-12-08).
    Part("avatar window", "unit", "pronis-window.service",
         note="masked on a box with no desktop session (install.sh), which reads as off"),
    Part("cockpit :18704", "http", "http://127.0.0.1:18704/", unit="pronis-cockpit.service",
         note="stdlib static root for cockpit/ and avatar/ — no token of its own, the "
              "page carries one to the socket on :18700"),
    Part("voice", "import", "~/.local/share/pronis/root/voice/src", wired=False,
         module="voice", call=_check_voice,
         note="per-call CLI and an idle-triggered batch job — no port, no daemon, no call site yet"),
    Part("texting", "import", f"{ADDON}texting/src", wired=False,
         module="texting", call=_check_texting,
         note="parsers only, no listener; first real-corpus run is the owner's, from the runbook"),
    Part("research", "import", f"{ADDON}research/src", wired=False,
         module="research.wiki", call=_check_research,
         note="library reaching the model through the context proxy (:18701) — no port of its own"),
    Part("hands", "path", f"{ADDON}hands/src", wired=False,
         note="MCP server over stdio-per-client, no daemon"),
    Part("background", "path", str(REPO_ROOT / "background"), wired=False,
         note="pronis-scheduler.service is a oneshot the .timer fires, not a daemon"),
    Part("memory", "path", str(REPO_ROOT / "memory"), wired=False,
         note="in-process library consumed by background/dream_tick.py, no daemon"),
    Part("local tokens", "token", str(DEFAULT_TOKEN_FILE)),
    # `expect` is companions.py's anneal pin (test_doctor.py checks they agree).
    Part("anneal mcp", "command", "~/.local/bin/anneal-memory", wired=False, expect="4.0.5", addon="dreaming",
         note="version only — RULES.md forbids touching the store the gateway serves"),
    # The cockpit's agent tabs (Claude Code, omp and their variants), which Talk's `code`
    # tool also opens: each program found on the PATH a tab gets and answering
    # `--version`. surface runs the check, since its table and PATH are the tabs' own.
    Part("agent launchers", "command", "~/.local/share/pronis/root/surface/.venv/bin/python",
         args=("-m", "surface.terminals.records", "--check"), timeout=15.0,
         # Exit 3: only programs never installed, optional companions; one installed and failing is impaired.
         missing_exit=3,
         note="up only means each program starts; a tab that still fails has a cause this "
              "check cannot see (an omp profile, a login), still unknown until a `code` run finds it"),
    # A check about the engine belongs upstream in `jarvis doctor`; this row only shows its answer.
    # The timeout is the whole run: 2.7 s measured for `jarvis doctor` alone (our whole doctor about 3.5 s),
    # and never `--deep` (it loads the speech model and imports plugins).
    Part("engine doctor", "engine", "~/.local/share/pronis/root/engine/.venv/bin/jarvis",
         args=("doctor", "--json"), timeout=15.0,
         note="the engine's own checks (`jarvis doctor`), run with the gateway unit's environment"),
    Part("vault", "path", VAULT, require="AGENTS.md"),
)


@dataclass(frozen=True)
class Result:
    status: str
    output: str
    off: bool = False  # turned off on this box on purpose (a masked unit): shown, never a red line


def load_port_table(units_dir: Path = UNITS_DIR) -> dict[str, tuple[str, str]]:
    """D4's supervision config is the port table: each unit's ``ExecStartPost``
    names the URL its own health gate blocks on, and the mode (``strict``/``any``)
    it accepts. ``${VAR}`` resolves from that unit's own ``Environment=`` lines.
    Missing directory → empty mapping, and the local table above stands."""
    table: dict[str, tuple[str, str]] = {}
    if not units_dir.is_dir():
        return table
    for unit in sorted(units_dir.glob("*.service")):
        text = unit.read_text(encoding="utf-8")
        env = dict(re.findall(r"^Environment=([A-Z_]+)=(.*)$", text, re.MULTILINE))
        match = re.search(r"^ExecStartPost=.*wait-healthy\.sh\s+(\S+)\s+\d+\s+(\w+)", text, re.MULTILINE)
        if not match:
            continue
        url = re.sub(r"\$\{(\w+)\}", lambda m: env.get(m.group(1), m.group(0)), match.group(1))
        table[unit.name] = (url, match.group(2))
    return table


def gateway_env(units_dir: Path = UNITS_DIR, addons_env: Path | None = None) -> dict[str, str]:
    """The environment the gateway unit gives the engine, so `jarvis doctor` sees what the served engine sees:
    the unit's own `Environment=` lines (`%h` expanded), then `addons.env`, which systemd also lets override
    them. Read from the unit file, never copied here, so the two cannot drift."""
    home = str(Path.home())
    env: dict[str, str] = {}
    unit = units_dir / GATEWAY_UNIT
    if unit.is_file():
        for key, value in re.findall(r'^Environment="?([A-Za-z_]\w*)=(.*?)"?$',
                                     unit.read_text(encoding="utf-8"), re.MULTILINE):
            env[key] = value.replace("%h", home)
    addons_env = addons_env or pronis_home("config") / "addons.env"
    if addons_env.is_file():
        for key, value in re.findall(r"^([A-Za-z_]\w*)=(.*)$", addons_env.read_text(encoding="utf-8"), re.MULTILINE):
            env[key] = value.strip().strip("\"'").replace("%h", home)
    return env


def read_token(path: Path) -> str | None:
    """In-process only: the value never leaves this function except as a bearer
    header aimed at 127.0.0.1."""
    try:
        token = path.expanduser().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return token or None


def read_tokens(
    token_dir: Path = DEFAULT_TOKEN_DIR, legacy_file: Path = DEFAULT_TOKEN_FILE
) -> dict[str, str]:
    """The token store: principal name -> that principal's own secret, empty when
    there is none. A box that has not re-run ``install.sh`` has only the
    pre-migration shared file; that secret is loaded as ``gateway``, which is the
    authority every holder of that file already has today."""
    token_dir = token_dir.expanduser()
    tokens: dict[str, str] = {}
    if token_dir.is_dir():
        for path in sorted(token_dir.iterdir()):
            secret = read_token(path) if path.is_file() else None
            if secret:
                tokens[path.name] = secret
    if tokens:
        return tokens
    legacy = read_token(legacy_file)
    return {GATEWAY: legacy} if legacy else {}


def token_for(tokens: Mapping[str, str], principal: str) -> str | None:
    """The secret this caller presents, or None when the store cannot name one.
    Before migration the store holds only the one shared secret and every caller
    presents it — exactly today's behaviour."""
    if principal in tokens:
        return tokens[principal]
    if set(tokens) == {GATEWAY}:
        return tokens[GATEWAY]
    return None


def probe_http(
    url: str, *, strict: bool = True, token: str | None = None,
    urlopen: Callable | None = None, timeout: float = 2.0,
) -> Result:
    # Resolved per call, never bound at import: a test injects its own.
    urlopen = urlopen or DEFAULT_URLOPEN
    request = urllib.request.Request(url, method="GET")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urlopen(request, timeout=timeout) as response:
            body = _body(response)
            return Result(UP, f"GET {url} -> {response.status} {body}".rstrip())
    except urllib.error.HTTPError as exc:
        # An answer, whatever its code: the process is alive and speaking HTTP.
        detail = f"GET {url} -> {exc.code} {_body(exc)}".rstrip()
        return Result(UP if not strict else IMPAIRED, detail)
    except Exception as exc:  # URLError, socket.timeout, anything the stack raises
        return Result(ABSENT, f"GET {url} -> {type(exc).__name__}: {exc}")


def _body(response) -> str:
    try:
        raw = response.read(BODY_CHARS + 1)
    except Exception as exc:
        return f"<body unreadable: {exc}>"
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    text = " ".join(raw.split())
    return text[:BODY_CHARS] + "…" if len(text) > BODY_CHARS else text


def probe_token(target: str) -> Result:
    """The store as a whole: the per-principal directory if it exists, the single
    pre-migration file otherwise. Names, never secrets."""
    token_dir = Path(pronis_env("PRONIS_TOKEN_DIR") or DEFAULT_TOKEN_DIR).expanduser()
    if token_dir.is_dir():
        tokens = read_tokens(token_dir, Path("/nonexistent"))
        loose = sorted(
            f.name for f in token_dir.iterdir()
            if f.is_file() and stat.S_IMODE(f.stat().st_mode) & 0o077
        )
        detail = f"{token_dir}: {len(tokens)} principals ({', '.join(sorted(tokens))})"
        if not tokens:
            return Result(ABSENT, f"{detail} — no usable token in the store")
        if loose:
            return Result(IMPAIRED, f"{detail} — readable by other users: {', '.join(loose)}")
        return Result(UP, detail)
    path = Path(pronis_env("PRONIS_TOKEN_FILE") or target).expanduser()
    try:
        info = path.stat()
    except OSError as exc:
        return Result(ABSENT, f"{path}: {type(exc).__name__}: {exc.strerror}")
    mode = stat.S_IMODE(info.st_mode)
    detail = f"{path}: {info.st_size} bytes, mode {mode:04o}"
    if read_token(path) is None:
        return Result(IMPAIRED, f"{detail} — empty or unreadable")
    if mode & 0o077:
        return Result(IMPAIRED, f"{detail} — readable by other users, want 0600")
    return Result(UP, detail)


def probe_path(target: str, *, require: str = "") -> Result:
    path = vault_paths.private() if target == VAULT else Path(target).expanduser()
    if not path.exists():
        return Result(ABSENT, f"{path}: no such path")
    if not os.access(path, os.R_OK):
        return Result(IMPAIRED, f"{path}: exists, not readable")
    if path.is_dir():
        try:
            entries = len(os.listdir(path))
        except OSError as exc:
            return Result(IMPAIRED, f"{path}: {type(exc).__name__}: {exc.strerror}")
        detail = f"{path}: readable directory, {entries} entries"
        # A readable, populated directory proves nothing about *this* directory —
        # an empty mktemp -d passes it too. `require` names something the real
        # target must structurally contain, lost if the path pointed elsewhere.
        if require and not (path / require).exists():
            return Result(IMPAIRED, f"{detail}, missing required {require!r}")
        return Result(UP, detail)
    return Result(UP, f"{path}: readable file, {path.stat().st_size} bytes")


def probe_queue(
    target: str, *, depth_limit: int = QUEUE_DEPTH_LIMIT,
    stall_s: float = QUEUE_STALL_S, now: float | None = None,
) -> Result:
    """The perception queue: how deep it is, and how long its head has waited.

    Depth is ``acked=0`` — an event the door committed that no consumer has
    retired (``senses/src/senses/queue.py:118``). Read-only, over its
    own connection: this must never block or disturb the door writing to it.

    Depth alone is not the fault. Depth plus a head nothing has read is: that is
    the queue growing with no consumer, which is what the composition ran into
    for a day before anyone noticed (T12).
    """
    now = time.time() if now is None else now
    path = Path(pronis_env("PRONIS_SENSES_QUEUE") or target).expanduser()
    if target == QUEUE_TARGET and not pronis_env("PRONIS_SENSES_QUEUE"):  # the table's own path: pick per file, old name before the move
        path = box_paths.service("state", "senses", "hai-senses", "queue.db")
    if not path.exists():
        return Result(ABSENT, f"{path}: no such path")
    # The -wal is where growth shows first: 4.1 MB of this box's 4.4 MB is WAL.
    sidecars = (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm"))
    size = sum(f.stat().st_size for f in sidecars if f.exists())
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2.0)
        try:
            depth, oldest = db.execute(
                "SELECT COUNT(*), MIN(received_at) FROM events WHERE acked=0"
            ).fetchone()
        finally:
            db.close()
    except sqlite3.Error as exc:
        return Result(IMPAIRED, f"{path}: {type(exc).__name__}: {exc}")
    age = 0.0 if oldest is None else now - oldest
    detail = f"{path}: {depth} unacked, {size} bytes on disk, head {age:.0f}s old"
    if depth >= depth_limit and age > stall_s:
        return Result(
            IMPAIRED,
            f"{detail} — growing with no reader: {depth} unacked at or over {depth_limit}"
            f" and nothing has read the head in {stall_s:.0f}s",
        )
    return Result(UP, detail)


def probe_command(target: str, *, args: tuple[str, ...] = ("--version",), timeout: float = 5.0,
                  missing_exit: int | None = None, expect: str = "") -> Result:
    path = Path(target).expanduser()
    if not path.exists():
        return Result(ABSENT, f"{path}: not installed")
    if not os.access(path, os.X_OK):
        return Result(IMPAIRED, f"{path}: present, not executable")
    cmd = f"{path} {' '.join(args)}"
    try:
        proc = subprocess.run(
            [str(path), *args], capture_output=True, text=True, timeout=timeout
        )
    except Exception as exc:
        return Result(IMPAIRED, f"{cmd} -> {type(exc).__name__}: {exc}")
    first_line = next((line for line in (proc.stdout + proc.stderr).splitlines() if line.strip()), "")
    if missing_exit is not None and proc.returncode == missing_exit:
        return Result(MISSING, f"{cmd} -> {first_line}".rstrip())
    if proc.returncode != 0:
        return Result(IMPAIRED, f"{cmd} -> exit {proc.returncode} {first_line}".rstrip())
    if expect and expect not in proc.stdout + proc.stderr:
        return Result(IMPAIRED, f"{cmd} -> {first_line}: not the pinned {expect}".rstrip())
    return Result(UP, f"{cmd} -> exit 0 {first_line}".rstrip())


def probe_unit(unit: str, *, systemctl: str = "systemctl", timeout: float = 5.0) -> Result:
    """A user unit with no port to ask: its own state, a mask read as off rather than broken."""
    try:
        proc = subprocess.run([systemctl, "--user", "show", "-p", "ActiveState", "-p", "SubState",
                               "-p", "UnitFileState", unit], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Result(IMPAIRED, f"{unit}: systemctl failed — {type(exc).__name__}: {exc}")
    state = dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)
    detail = f"{unit}: {state.get('ActiveState', '?')} ({state.get('SubState', '?')}), {state.get('UnitFileState') or 'not installed'}"
    if state.get("UnitFileState", "").startswith("masked"):
        return Result(ABSENT, f"{detail}: turned off on this box", off=True)
    if not state.get("UnitFileState"):
        return Result(ABSENT, detail)
    if state.get("ActiveState") == "active" and state.get("SubState") == "running":
        return Result(UP, detail)
    return Result(IMPAIRED, detail)


def probe_import(src_dir: str, module: str, call: Callable[[object], str]) -> Result:
    """Import ``module`` with ``src_dir`` on ``sys.path`` and run ``call`` against
    it — real code executing, not a directory listing. Any already-imported copy
    of the package is dropped first so a changed ``src_dir`` (a test pointing at a
    broken fixture, or a reinstalled sidecar) is never masked by a stale import."""
    path = Path(src_dir).expanduser()
    if not path.is_dir():
        return Result(ABSENT, f"{path}: no such directory")
    root = str(path)
    prefix = module.split(".")[0]
    for name in [n for n in sys.modules if n == prefix or n.startswith(prefix + ".")]:
        del sys.modules[name]
    inserted = root not in sys.path
    if inserted:
        sys.path.insert(0, root)
    try:
        mod = importlib.import_module(module)
    except Exception as exc:
        return Result(IMPAIRED, f"import {module} from {root} failed — {type(exc).__name__}: {exc}")
    finally:
        if inserted:
            sys.path.remove(root)
    try:
        return Result(UP, call(mod))
    except Exception as exc:
        return Result(IMPAIRED, f"{module} imported, check failed — {type(exc).__name__}: {exc}")


#: `jarvis doctor` statuses. `warn` is their advice (a recommended setting, an engine in the config that does
#: not answer), our amber MISSING, which no reader turns red; error, fail and anything new are faults.
#: `info` rows (an engine not configured, a package not installed) stay in `jarvis doctor`: here each would be
#: one more amber chip on every box, for a choice nobody has to make.
ENGINE_STATUS = {"ok": UP, "warn": MISSING}
ENGINE_NOTE = "info"
KNOWN_ENGINE_STATUS = (*ENGINE_STATUS, ENGINE_NOTE, "error", "fail")


#: Text only an engine whose quick doctor finds plugins without importing them carries. An older one imports
#: every plugin on each run, which starts the memory store's server beside the gateway's.
#: shortcut: a marker in the engine's source; a version the engine reports would replace it once it has one.
ENGINE_DOCTOR_MARKER = "--deep imports them"


def engine_doctor_source(binary: Path) -> Path | None:
    """The engine checkout's doctor module, beside the venv the binary lives in (`engine/.venv/bin/jarvis`);
    None for a binary with no checkout above it."""
    parents = binary.parents
    return parents[2] / "src/openjarvis/cli/doctor_cmd.py" if len(parents) > 2 else None


def engine_rows(part: Part, *, token: str | None = None) -> list[dict]:
    """Run the engine's doctor and return its rows as ours, `engine: <their name>`. A run that gives no
    rows (binary absent, timeout, a crash, output that is not a list of rows) is one `engine doctor` row
    saying exactly what happened. The token travels only in the child's environment, as the gateway unit
    gives it to the served engine; it is on no command line and in no row."""
    # The install tests name a stand-in: the engine's own takes seconds, and they run setup some ninety times.
    target = pronis_env("PRONIS_DOCTOR_ENGINE") or part.target
    binary = Path(target).expanduser()

    def one(status: str, output: str) -> list[dict]:
        return [{"name": part.name, "status": status, "wired": True, "off": False,
                 "probe": target, "output": output, "note": part.note}]

    if not binary.exists():
        return one(ABSENT, f"{binary}: not installed")
    source = engine_doctor_source(binary)
    try:
        current = source is None or ENGINE_DOCTOR_MARKER in source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        # No checkout beside the venv to judge (an installed wheel): run it; the anneal command is kept out anyway.
        current = True
    if not current:
        return one(MISSING, "the engine is older than this doctor, so its checks are not run; "
                            f"updating the engine brings them ({source})")
    env = {**os.environ, **gateway_env()}
    # Never the anneal store: a plugin import would start a second server on it beside the gateway's.
    env.pop("PRONIS_ANNEAL_MCP_COMMAND", None)
    # Only this doctor's own token, never one the caller happened to have.
    env.pop("LLAMACPP_API_KEY", None)
    if token:
        env["LLAMACPP_API_KEY"] = token
    cmd = [str(binary), *part.args]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=part.timeout, env=env)
    except Exception as exc:
        return one(IMPAIRED, f"{binary} {' '.join(part.args)} -> {type(exc).__name__}: {exc}")
    # `jarvis doctor` exits non-zero when a row failed but still prints every row, so the rows win.
    try:
        theirs = json.loads(proc.stdout)
    except ValueError:
        theirs = None
    if not isinstance(theirs, list) or not theirs or not all(isinstance(r, dict) for r in theirs):
        said = " ".join((proc.stdout + proc.stderr).split())[:400]
        return one(IMPAIRED, f"{binary} {' '.join(part.args)} -> exit {proc.returncode}, no rows: {said}")
    rows = []
    for row in theirs:
        # A status of the wrong type (a list) is a status this doctor does not know, never a crash.
        row = {**row, "status": str(row.get("status"))}
        if row["status"] == ENGINE_NOTE:
            continue
        output = str(row.get("message", ""))
        if row.get("details"):
            output += f" ({row['details']})"
        rows.append({
            # Their engine rows already read "Engine: llamacpp"; ours prefix "engine: ", so drop the double.
            "name": f"{ENGINE_ROW}{str(row.get('name', '?')).removeprefix('Engine: ')}",
            "status": ENGINE_STATUS.get(row.get("status"), IMPAIRED),
            "wired": True, "off": False, "probe": target,
            "output": output if row.get("status") in KNOWN_ENGINE_STATUS
            else f"{output} [engine status {row.get('status')!r}]",
            "note": part.note,
        })
    # Every check a note: nothing to show, but the part still says it ran.
    return rows or one(UP, f"{len(theirs)} checks, all notes (`jarvis doctor` lists them)")


def is_engine_row(name: str) -> bool:
    return name == ENGINE_DOCTOR or name.startswith(ENGINE_ROW)


def check(part: Part, *, token: str | None = None, urlopen: Callable | None = None) -> dict:
    switch = Path(part.off_switch).expanduser() if part.off_switch else None
    if switch is not None and switch.exists():
        # Probing would start what the owner turned off (a socket-activated model).
        return {"name": part.name, "status": ABSENT, "wired": False, "off": True, "probe": part.target,
                "output": f"turned off on this box: {switch} exists", "note": part.note}
    if part.addon and not switched_on(part.addon):
        return {"name": part.name, "status": ABSENT, "wired": False, "off": True, "probe": part.target,
                "output": "turned off on this box: its addon is off in the Marketplace", "note": part.note}
    part = replace(part, target=_target(part.target))
    if part.kind == "http":
        result = probe_http(
            part.target, strict=part.strict, token=token if part.auth else None, urlopen=urlopen,
            timeout=part.timeout,
        )
    elif part.kind == "token":
        result = probe_token(part.target)
    elif part.kind == "queue":
        result = probe_queue(part.target)
    elif part.kind == "command":
        result = probe_command(part.target, args=part.args, timeout=part.timeout,
                               missing_exit=part.missing_exit, expect=part.expect)
    elif part.kind == "import":
        result = probe_import(part.target, part.module, part.call)
    elif part.kind == "unit":
        result = probe_unit(part.target, timeout=part.timeout)
    else:
        result = probe_path(part.target, require=part.require)
    return {
        "name": part.name,
        "status": result.status,
        "wired": part.wired and not result.off,
        "off": result.off,
        "probe": part.target,
        "output": result.output,
        "note": part.note,
    }


def resolve(parts: tuple[Part, ...] = PARTS, table: dict[str, tuple[str, str]] | None = None) -> list[Part]:
    """Apply D4's port table over the local fallback."""
    table = load_port_table() if table is None else table
    resolved = []
    for part in parts:
        entry = table.get(part.unit or "")
        if entry and part.kind == "http":
            url, mode = entry
            part = replace(part, target=url, strict=mode == "strict")
        resolved.append(part)
    return resolved


def _addons(root: Path = REPO_ROOT):
    """machine/addons/addons.py, loaded by path, or None where it is absent."""
    spec = importlib.util.spec_from_file_location("pronis_addons", root / "machine/addons/addons.py")
    if not spec or not (root / "machine/addons/addons.py").is_file():
        return None
    addons = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(addons)
    return addons


def _target(target: str) -> str:
    """An `@addon:` target as the path of that addon's checkout: the folder under the addons root."""
    if not target.startswith(ADDON):
        return target
    folder, _, rest = target.removeprefix(ADDON).partition("/")
    addons = _addons()
    if addons is None:
        return str(REPO_ROOT / folder / rest)
    return str(addons.checkout({"dir": folder}, addons.repos_root()) / rest)


def addon_parts(root: Path = REPO_ROOT) -> list[Part]:
    """The rows the enabled addons add (`[[doctor]]` in addon.toml). A row with a `when_file` is expected
    only while that file under ~/.config/pronis reads one of its words: the owner's choice decides whether the
    thing runs, so a box that chose otherwise has no row, never a red one. A seam that cannot be read adds
    none; the addons step of the setup card says why."""
    addons = _addons(root)
    if addons is None:
        return []
    try:
        rows = addons.contributions(addons.load_catalogue(), addons.repos_root(), addons.state_path())["doctor"]
    except (addons.ManifestError, addons.StateError):
        return []
    config = pronis_home("config")
    parts = []
    for row in rows:
        if row["when_file"]:
            try:
                word = (config / row["when_file"]).read_text(encoding="utf-8").strip()
            except OSError:
                word = ""
            if word not in row["when_words"]:
                continue
        parts.append(Part(row["name"], "http", row["url"], note=row["note"]))
    return parts


def collect(
    parts: list[Part] | None = None, *, token: str | None = None, urlopen: Callable | None = None
) -> list[dict]:
    rows: list[dict] = []
    for part in parts or [*resolve(), *addon_parts()]:
        if part.kind == "engine":
            rows += engine_rows(part, token=token)
        else:
            rows.append(check(part, token=token, urlopen=urlopen))
    return rows


#: Glyph and ANSI colour per status; a row that cannot fail the run (off, or unwired and not up) is dimmed.
STYLE = {UP: ("●", "32"), IMPAIRED: ("◐", "33"), ABSENT: ("○", "31"), MISSING: ("◌", "33")}


def render(rows: list[dict], *, color: bool = False, width: int = 100) -> str:
    """The board: a count line, then one row per part with its probe output
    wrapped under its own column, so a long body never spills under the names.
    The output stays verbatim apart from the home directory shown as ``~``."""
    def paint(code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if color else text

    counts = {status: sum(row["status"] == status for row in rows) for status in STYLE}
    summary = ", ".join(f"{n} {status}" for status, n in counts.items() if n)
    lines = [paint("1", f"doctor  {len(rows)} parts: {summary}" if rows else "doctor  no parts"), ""]
    home = str(Path.home())
    name_w = max((len(row["name"]) for row in rows), default=0)
    lead = name_w + 16  # "  ● " + name + "  " + status:8 + "  "
    for row in rows:
        glyph, code = STYLE.get(row["status"], ("?", "35"))
        if row.get("off") or (row["status"] != UP and not row["wired"]):
            code = "2"
        status = "off" if row.get("off") else row["status"]
        body = textwrap.wrap(row["output"].replace(home, "~"), max(width - lead, 30),
                             break_on_hyphens=False) or [""]
        lines.append(f"  {paint(code, glyph)} {row['name']:<{name_w}}  {paint(code, f'{status:<8}')}  {body[0]}")
        lines += [" " * lead + paint("2", more) for more in body[1:]]
    return "\n".join(lines)


def twin(rows: list[dict]) -> dict:
    return {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "parts": rows}


def write_twin(path: Path, report: dict) -> None:
    """Whole or not at all: the cockpit, the board job and `--recheck` read it while a run writes."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def recheck(path: Path, *, token: str | None = None) -> None:
    """Ask again only the parts the report at ``path`` has not up, so a part that came back stops
    reading as down. The up rows keep their answer and ``generated_at`` its time; a row asked again says
    when in ``checked_at``. Never a full run: its embedder and model probes wake the graphics card, and
    this runs every minute a cockpit page is open on a red report."""
    try:
        before = path.read_text(encoding="utf-8")
        report = json.loads(before)
    except (OSError, ValueError):
        return
    parts = {part.name: part for part in [*resolve(), *addon_parts()]}
    rows = []
    # A note is never red, so only a fault among the engine's rows asks its doctor again, once for all of them.
    engine = parts.get(ENGINE_DOCTOR)
    engine_red = any(is_engine_row(r["name"]) and r["status"] not in (UP, MISSING) and not r.get("off")
                     for r in report["parts"])
    engine_asked = False
    for row in report["parts"]:
        if is_engine_row(row["name"]) and engine is not None:
            if not engine_red:
                rows.append(row)
            elif not engine_asked:
                engine_asked = True
                stamp = time.strftime("%Y-%m-%dT%H:%M:%S%z")
                rows += [{**fresh, "checked_at": stamp} for fresh in engine_rows(engine, token=token)]
        elif row["status"] == UP or row.get("off"):
            rows.append(row)
        elif row["name"] in parts:  # else its addon was turned off since: nothing left to ask
            rows.append({**check(parts[row["name"]], token=token),
                         "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    if path.read_text(encoding="utf-8") == before:  # a full run that finished meanwhile is newer
        write_twin(path, {**report, "parts": rows})


def failures(rows: list[dict], require: list[str] | None = None) -> list[dict]:
    """Red lines, in table order. With no ``--require``, every wired part must be
    up, or missing (an optional program never installed) — an unwired part is never a failure, nothing calls it yet, so absent is
    its correct state. With ``--require``, exactly the named parts are judged
    (substring match), which is how smoke asserts its own scope green without
    demanding parts it never started."""
    names = [name.strip() for name in (require or []) if name.strip()]
    if names:
        return [
            row for row in rows
            if row["status"] != UP and any(name in row["name"] for name in names)
        ]
    return [row for row in rows if row["status"] not in (UP, MISSING) and row["wired"]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="doctor — verbatim state of the composition")
    default_json = Path(pronis_env("PRONIS_DOCTOR_JSON") or DEFAULT_JSON)
    parser.add_argument("--json", dest="json_path", default=str(default_json),
                        help=f"JSON twin path (default: {DEFAULT_JSON}; $PRONIS_DOCTOR_JSON overrides)")
    parser.add_argument("--no-json", action="store_true", help="print the table only")
    parser.add_argument("--require", default="",
                        help="comma-separated part names that must be up (substring match)")
    parser.add_argument("--recheck", action="store_true",
                        help="ask again only the parts the JSON twin has not up, and update it; prints nothing")
    args = parser.parse_args(argv)

    token_file = Path(pronis_env("PRONIS_TOKEN_FILE") or DEFAULT_TOKEN_FILE)
    token_dir = Path(pronis_env("PRONIS_TOKEN_DIR") or DEFAULT_TOKEN_DIR)
    token = token_for(read_tokens(token_dir, token_file), DOCTOR)
    if args.recheck:
        recheck(Path(args.json_path), token=token)
        return 0
    rows = collect(token=token)
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    print(render(rows, color=color, width=shutil.get_terminal_size((100, 24)).columns))
    if not args.no_json:
        path = Path(args.json_path)
        write_twin(path, twin(rows))
        print(f"\njson twin: {path}")
    red = failures(rows, args.require.split(","))
    if red:
        first = red[0]
        print(f"\nfirst red line: {first['name']}  {first['status']} — {first['output']}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
