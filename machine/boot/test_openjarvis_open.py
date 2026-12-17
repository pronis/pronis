"""openjarvis-open.sh hands the engine page its token without putting it on a command line.

A process's argv is readable by every local process and is copied into crash
reports: a Brave crash report carried the cockpit token on 2026-11-13. The test
runs the script's opening step (everything after its build) with a recording
`xdg-open`, so it never reaches the desktop.
"""

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parent / "openjarvis-open.sh"
TOKEN = "ab" * 32
URL = "http://127.0.0.1:8000"


def opening_step() -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    marker = "# Foreground:"
    assert marker in text, "the opening step's marker comment moved"
    return "set -eu\n" + text[text.index(marker) :]


def run(tmp_path: Path, browser_exec: str, pick: str | None = None) -> tuple[str, Path]:
    """What xdg-open was handed, and the runtime dir the script may write into; `pick` is the
    cockpit's saved model, never the real one under ~/.local/state."""
    bin_dir, runtime, data = tmp_path / "bin", tmp_path / "run", tmp_path / "share"
    for d in (bin_dir, runtime, data / "applications"):
        d.mkdir(parents=True)
    runtime.chmod(0o700)
    argv_log = tmp_path / "argv"
    (bin_dir / "xdg-open").write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > {argv_log}\n')
    (bin_dir / "xdg-mime").write_text("#!/bin/sh\necho browser.desktop\n")
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    (data / "applications" / "browser.desktop").write_text(f"[Desktop Entry]\nExec={browser_exec} %U\n")
    state = tmp_path / "state"
    if pick is not None:
        (state / "pronis" / "surface").mkdir(parents=True)
        (state / "pronis" / "surface" / "model.json").write_text(f'{{"mode": "agent", "model": "{pick}"}}')
    token_file = tmp_path / "cockpit"
    token_file.write_text(TOKEN)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "URL": URL,
        "PRONIS_OPENJARVIS_TOKEN_FILE": str(token_file),
        "XDG_RUNTIME_DIR": str(runtime),
        "XDG_STATE_HOME": str(state),
        "XDG_DATA_HOME": str(tmp_path / "nohome"),
        "XDG_DATA_DIRS": str(data),
    }
    subprocess.run(["/bin/sh", "-c", opening_step()], env=env, check=True, timeout=10, capture_output=True)
    return argv_log.read_text(), runtime


def test_token_reaches_the_page_not_the_command_line(tmp_path: Path) -> None:
    argv, runtime = run(tmp_path, "/opt/brave.com/brave/brave")
    assert TOKEN not in argv
    page = Path(argv.strip())
    assert page.parent == runtime / "pronis"
    assert f'location.replace("{URL}/?token={TOKEN}")' in page.read_text()
    assert page.stat().st_mode & 0o777 == 0o600


def test_a_snap_browser_that_cannot_read_the_runtime_dir_keeps_the_url(tmp_path: Path) -> None:
    argv, runtime = run(tmp_path, "env BAMF_DESKTOP_FILE_HINT=x /snap/bin/firefox")
    assert argv.strip() == f"{URL}/?token={TOKEN}"
    assert not (runtime / "pronis").exists()


# The page opens on the model the cockpit picked, which the engine's own default
# (`any-local`) is not: on a box with no model of its own that left the page with none.
def test_the_cockpit_pick_goes_to_the_page(tmp_path: Path) -> None:
    argv, _ = run(tmp_path, "/opt/brave.com/brave/brave", pick="shared/hai/local")
    assert f'location.replace("{URL}/?token={TOKEN}&model=shared/hai/local")' in Path(argv.strip()).read_text()


def test_a_pick_the_engine_cannot_route_is_not_handed(tmp_path: Path) -> None:
    # a subscription tier answers through coder.py, a cloud: route through context, never the engine
    for pick in ("tier:claude-sonnet", "cloud:chat", ""):
        argv, _ = run(tmp_path / pick.replace(":", "_"), "env BAMF_DESKTOP_FILE_HINT=x /snap/bin/firefox", pick=pick)
        assert argv.strip() == f"{URL}/?token={TOKEN}"


# A box with its local model off answers /health with 503 all day (the engine
# serves with --allow-engine-down), and the button read that as "engine down":
# it started a running unit, waited 60 s and never opened the page (2026-12-11).
def wait_step() -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    start, end = text.index('URL="'), text.index("STATIC=")
    return "set -eu\n" + text[start:end]


def wait(tmp_path: Path, code: str) -> tuple[subprocess.CompletedProcess, str]:
    """The script's wait for the engine against a curl answering `code`; a start makes it answer 200."""
    bin_dir, state, calls = tmp_path / "bin", tmp_path / "code", tmp_path / "systemctl"
    bin_dir.mkdir()
    state.write_text(code)
    # as curl: no answer prints 000 and exits 7, and -f fails on a 4xx or 5xx
    (bin_dir / "curl").write_text(
        f'#!/bin/sh\nc=$(cat {state})\ncase "$1" in -f*) ;; *) printf %s "$c" ;; esac\n'
        '[ "$c" != 000 ] || exit 7\ncase "$1" in -f*) [ "$c" -lt 400 ] || exit 22 ;; esac\n'
    )
    (bin_dir / "systemctl").write_text(f'#!/bin/sh\necho "$@" >> {calls}\necho 200 > {state}\n')
    for f in bin_dir.iterdir():
        f.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:/usr/bin:/bin"}
    got = subprocess.run(["/bin/sh", "-c", wait_step()], env=env, timeout=10, capture_output=True, text=True)
    return got, calls.read_text() if calls.exists() else ""


def test_an_engine_with_no_model_answering_is_up(tmp_path: Path) -> None:
    got, calls = wait(tmp_path, "503")
    assert got.returncode == 0, got.stdout + got.stderr
    assert calls == ""
    assert "engine up, but its own model (any-local) does not answer" in got.stdout


def test_an_engine_that_does_not_answer_is_started(tmp_path: Path) -> None:
    got, calls = wait(tmp_path, "000")
    assert got.returncode == 0, got.stdout + got.stderr
    assert calls == "--user start pronis-gateway.service\n"
    assert got.stdout.endswith("engine up\n")


# The web UI build needs the frontend's engines.node; an apt box's nodejs
# (Ubuntu 24.04: 18) is older, and the unit never loads nvm, so the build failed
# with npm EBADENGINE on 2026-11-22 while an nvm node sat unused.
FINDER = Path(__file__).parent / "modern-node.sh"
REAL_NODE = "/usr/bin/node"


def fake_node(bin_dir: Path, version: str) -> None:
    """A node that reports `version`: the real binary with process.versions.node overridden."""
    bin_dir.mkdir(parents=True)
    pre = bin_dir / "pre.js"
    pre.write_text(f'Object.defineProperty(process.versions, "node", {{value: "{version}"}});\n')
    node = bin_dir / "node"
    node.write_text(f'#!/bin/sh\nexec {REAL_NODE} -r {pre} "$@"\n')
    node.chmod(0o755)


def find(tmp_path: Path, want: str, path_node: str) -> subprocess.CompletedProcess:
    root = tmp_path / "root"
    (root / "machine" / "boot").mkdir(parents=True)
    (root / "engine" / "frontend").mkdir(parents=True)
    (root / "engine" / "frontend" / "package.json").write_text(f'{{"engines": {{"node": ">={want}"}}}}')
    finder = root / "machine" / "boot" / "modern-node.sh"
    finder.write_text(FINDER.read_text(encoding="utf-8"))
    fake_node(tmp_path / "pathbin", path_node)
    env = {"PATH": f"{tmp_path / 'pathbin'}:/usr/bin:/bin", "HOME": str(tmp_path / "home")}
    return subprocess.run(["/bin/sh", str(finder)], env=env, capture_output=True, text=True, timeout=30)


def test_an_nvm_node_is_used_when_the_path_node_is_too_old(tmp_path: Path) -> None:
    assert Path(REAL_NODE).exists(), "the test needs a node at /usr/bin/node"
    nvm = tmp_path / "home" / ".nvm" / "versions" / "node"
    fake_node(nvm / "v20.1.0" / "bin", "20.1.0")
    fake_node(nvm / "v24.17.0" / "bin", "24.17.0")
    got = find(tmp_path, "22.22", "18.19.1")
    assert got.returncode == 0, got.stderr
    assert got.stdout.strip() == str(nvm / "v24.17.0" / "bin")


def test_the_path_node_wins_when_it_is_new_enough(tmp_path: Path) -> None:
    fake_node(tmp_path / "home" / ".nvm" / "versions" / "node" / "v24.17.0" / "bin", "24.17.0")
    got = find(tmp_path, "22.22", "22.22.0")
    assert got.stdout.strip() == str(tmp_path / "pathbin")


def test_no_node_new_enough_fails(tmp_path: Path) -> None:
    assert find(tmp_path, "22.22", "18.19.1").returncode == 1
