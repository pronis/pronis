"""``install.sh`` on a box that is not this one.

The real run is driven against a fake ``$HOME`` and fake checkouts, with ``uv``
and ``systemctl`` stubbed on ``PATH`` — the two commands that would otherwise
reach the network or the owner's live session bus. Everything else is the real
script: the real token mint, the real ``machine/boot/install.sh``, the real
engine config, the real ``doctor``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import stat
import pty
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

import pytest

from machine.addons.addons import manifest_file
from machine.name import NAME

ROOT = Path(__file__).resolve().parents[2]
INSTALL = ROOT / "machine" / "install" / "install.sh"


@pytest.fixture(autouse=True)
def this_checkout_keeps_its_remotes():
    """install.sh acts on its own checkout whatever the box says, so no test may let it rename this
    checkout's remotes or folders. Beside the checkout only its own two names are compared: the
    parent (~/.cache/worktrees for a worktree) gains and loses other sessions' folders mid-run. Inside
    it only checkouts and links are compared, what a rename moves and leaves: a sandboxed session
    adds and drops stub files and folders there (`.bash_profile`, `memory`) mid-run (2026-12-11)."""
    remotes = lambda: subprocess.run(["git", "-C", str(ROOT), "remote", "-v"], capture_output=True, text=True).stdout
    own = {ROOT.name, "hai-os", "pronis"}
    folders = lambda: sorted((p.name, p.is_symlink()) for p in
                             [*(p for p in ROOT.iterdir() if p.is_symlink() or (p / ".git").exists()),
                              *(q for q in ROOT.parent.iterdir() if q.name in own)])
    before, names = remotes(), folders()
    yield
    assert remotes() == before, "a test changed this checkout's own git remotes"
    after = folders()
    # The one link setup makes on a fresh checkout, by design: the units still name the old shared folder.
    link = ROOT / ".hai-shared"
    if (".hai-shared", True) in after and (".hai-shared", True) not in names and os.readlink(link) == ".pronis-shared":
        after.remove((".hai-shared", True))
    assert after == names, "a test renamed this checkout's own folders (rename_folders.py)"
UNITS = ROOT / "machine" / "boot" / "units"
# The principal list install.sh mints, read out of the script rather than copied:
# adding a caller there must show up here, not silently pass.
PRINCIPALS = tuple(
    re.search(r'^PRINCIPALS="([^"]+)"', INSTALL.read_text(encoding="utf-8"), re.M).group(1).split()
)
REPO_NAMES = (
    "EvolveJarvis", "context", "surface", "senses",
    "voice", "texting",
)
# The catalogue's default-on addons: the checkouts a box with no ~/.config/pronis/addons has.
ADDON_NAMES = ("research", "hands")  # money is off by default


def stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def box(tmp_path: Path) -> dict:
    """A fresh account: an empty home, a stub PATH, and no checkouts yet."""
    home = tmp_path / "home"
    home.mkdir()
    dream_toml = tmp_path / "dream.toml"
    dream_toml.write_text('[operator.gates]\ndial = "partner"\n', encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"
    stub(bin_dir, "uv", f'echo "uv $*" >> {calls}\n'
                        '[ "${1:-}" = "--version" ] && echo "uv 0.0.0-stub"\nexit 0')
    # install.sh ends in the real doctor, whose model probe reaches the live box's port: refused and
    # logged where the model is off (917 in a day, 2026-12-30), loading it where it is on. So the fake
    # box turns its model off, once its units are in: any earlier and setup no longer sees a fresh box.
    model_off = home / ".config/systemd/user/pronis-llama-server.service.d/off.conf"
    stub(bin_dir, "systemctl", f'echo "systemctl $*" >> {calls}\n'
                               f'case "$*" in *daemon-reload*) mkdir -p {model_off.parent} && : > {model_off} ;;\n'
                               '*is-active*) exit "${FAKE_UNIT_ACTIVE:-0}" ;; esac\nexit 0')
    # The terminal switch (plan F5) is scheduled as a transient unit: never one on the real user manager.
    stub(bin_dir, "systemd-run", f'echo "systemd-run $*" >> {calls}\nexit 0')
    # install.sh refuses a box without cargo (step 3 builds the engine's Rust
    # extension); the fake box must not depend on the real one's toolchain, which
    # rustup leaves off PATH under ~/.cargo/bin, where the fake HOME cannot see it.
    stub(bin_dir, "cargo", 'echo "cargo 1.94.1-stub"\nexit 0')
    # The guest door is published with `tailscale serve`, a live tailnet change on
    # the real box; the stub answers `serve status` from serve.json when a test writes one.
    stub(bin_dir, "tailscale", f'echo "tailscale $*" >> {calls}\n'
                               f'[ "$1 $2" = "serve status" ] && cat {tmp_path}/serve.json 2>/dev/null\nexit 0')
    # SearXNG and ntfy run in Docker (D.100, D.128). This stub is a daemon that is up and keeps
    # one file per container in docker/ (its label inside, `.stopped` beside it while stopped),
    # so a test never starts a real container and reads the order of the calls from calls.log.
    # `run` refuses a taken name as docker does. A container answers `exec ... user list` unless
    # FAKE_NTFY_SILENT names it; `user add` makes the owner account a later `user list` shows.
    state = tmp_path / "docker"
    state.mkdir()
    stub(bin_dir, "docker", f"""echo "docker $*" >> {calls}
S={state}
last=; for a in "$@"; do last=$a; done
case "$1" in
  info) exit "${{FAKE_DOCKER_INFO:-0}}" ;;
  inspect) [ -f "$S/c.$last" ] || exit 1
           case "$*" in *Labels*) cat "$S/c.$last" ;; esac ;;
  run) name=; label=; prev=
       for a in "$@"; do
         [ "$prev" = --name ] && name=$a
         [ "$prev" = --label ] && label=${{a#*=}}
         prev=$a
       done
       [ -f "$S/c.$name" ] && exit 125
       echo "$label" > "$S/c.$name" ;;
  stop) [ -f "$S/c.$2" ] && touch "$S/c.$2.stopped" ;;
  start) [ -f "$S/c.$2" ] || exit 1; rm -f "$S/c.$2.stopped" ;;
  rm) rm -f "$S/c.$last" "$S/c.$last.stopped" ;;
  exec) n=$2; [ "$n" = --env-file ] && n=$4
        [ -f "$S/c.$n" ] && [ ! -f "$S/c.$n.stopped" ] && [ "${{FAKE_NTFY_SILENT:-}}" != "$n" ] || exit 1
        case "$*" in
          *"user list"*) [ -f "$S/owner" ] && echo "user owner admin" ;;
          *"user add"*) touch "$S/owner" ;;
          *"token add"*) echo "token tk_abc123xyz created" ;;
        esac ;;
esac
exit 0""")
    # Whether the new container answers on its port: install.sh asks with curl.
    # Any other curl (the companions' release lookups) reaches the real one, as before the stub.
    real_curl = shutil.which("curl") or "/usr/bin/curl"
    stub(bin_dir, "curl", f'case "$*" in\n*/healthz*) echo "curl $*" >> {calls}; exit "${{FAKE_CURL_EXIT:-0}}";; esac\nexec {real_curl} "$@"')
    # install.sh stamps the checkout's commit, which would tie every test here to it: each commit would run them all
    # again (background/affected.py). test_a_finished_run_stamps_... takes this stub away.
    stub(bin_dir, "git", f'[ "$*" = "-C {ROOT} rev-parse HEAD" ] && echo {"0" * 40} && exit 0\nexec {shutil.which("git")} "$@"')
    # The doctor's own engine check, answered from a recorded run; test_real_run_... asks the real engine.
    stub(bin_dir, "jarvis-doctor", f'echo "jarvis-doctor $*" >> {calls}\ncat {ROOT}/machine/doctor/jarvis_doctor_sample.json')
    env = dict(os.environ)
    env.update(
        HOME=str(home), PATH=f"{bin_dir}:{env['PATH']}", PRONIS_REPOS=str(tmp_path / "repos"),
        PRONIS_DOCTOR_JSON=str(tmp_path / "doctor-last.json"),
        PRONIS_DOCTOR_ENGINE=str(bin_dir / "jarvis-doctor"),
        # The dial write is the one step that targets the checkout rather than
        # the home; without this it lands on the developer's own dream.toml.
        PRONIS_DREAM_TOML=str(dream_toml),
        # The jobs manifest's neighbours (jobs_status.json, jobs.local.toml) are the live box's own
        # when the checkout is its root; a fresh box must not see them as signs it was installed.
        PRONIS_JOBS_TOML=str(shutil.copy(ROOT / "background/jobs.toml", tmp_path / "jobs.toml")),
        # The server is otherwise read off this checkout's own remote, which a moved box has on GitHub.
        PRONIS_GIT_BASE="http://git.invalid/pronis",
        # One try, no second between tries: a container that does not answer is a test case, not a wait.
        PRONIS_ANSWER_TRIES="1",
    )
    env.pop("PRONIS_TOKEN_FILE", None)
    # A fake box has to be fake in every variable that decides where a file
    # lands. OpenJarvis resolves its config dir as $OPENJARVIS_HOME >
    # $XDG_DATA_HOME/openjarvis > ~/.openjarvis, so leaving either inherited
    # sends install.sh's engine config into the real home even though HOME is
    # redirected — on Arch/Omarchy, where XDG_DATA_HOME is exported, that is
    # every run.
    env.pop("XDG_DATA_HOME", None)
    env.pop("OPENJARVIS_HOME", None)
    # Same hole one variable over: machine/boot/install.sh installs units into
    # "${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user", so an inherited
    # XDG_CONFIG_HOME symlinks this test's units into the owner's live systemd
    # instead of the fake box.
    env.pop("XDG_CONFIG_HOME", None)
    env.pop("XDG_STATE_HOME", None)
    # The gate's shared cache can already contain pronis/gate. The observer
    # preflight must classify this fake home, not the box running the tests.
    env.pop("XDG_CACHE_HOME", None)
    env["XDG_RUNTIME_DIR"] = str(tmp_path / "runtime")
    # Nor this box's cockpit tmux socket, which the terminal switch looks for (plan F5).
    env["TMUX_TMPDIR"] = str(tmp_path / "tmux")
    for name in ("PRONIS_VAULT", "PRONIS_VAULTS_FILE", "PRONIS_OBSIDIAN_JSON"):  # the vault step writes under HOME only
        env.pop(name, None)
    return {"home": home, "env": env, "repos": tmp_path / "repos", "calls": calls,
            "dream_toml": dream_toml}


def install(box: dict, *args: str) -> subprocess.CompletedProcess:
    # stdin explicitly not a terminal: the cloud-key step prompts only on a TTY,
    # and under `pytest -s` fd 0 would be the developer's own terminal.
    return subprocess.run(
        ["sh", str(INSTALL), *args], env=box["env"], stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=180,
    )


def install_on_a_tty(box: dict, keystrokes: str) -> str:
    """The same script with a real terminal on stdin — the only way the prompt runs."""
    parent, child = pty.openpty()
    proc = subprocess.Popen(
        ["sh", str(INSTALL)], env=box["env"], stdin=child,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    os.close(child)
    os.write(parent, keystrokes.encode())
    out = proc.stdout.read()
    assert proc.wait(timeout=180) == 0, out
    os.close(parent)
    return out


def add_addon_checkout(box: dict, name: str) -> None:
    """A checkout of an addon repo: the real manifest and install hook, nothing else the seams need."""
    import tomllib
    repo = box["repos"] / name
    repo.mkdir(parents=True)
    file = manifest_file(ROOT / name)
    if file is None:  # an addon left off this box (money is off by default) is not cloned beside it
        pytest.skip(f"{name} is not checked out beside this repo")
    manifest = tomllib.loads(file.read_text(encoding="utf-8"))
    for rel in manifest.get("engine", {}).get("pythonpath", []):
        (repo / rel).mkdir(parents=True)
    hook = manifest["install"]["script"]
    (repo / hook).parent.mkdir(parents=True, exist_ok=True)
    pages = [page["file"] for page in manifest.get("pages", [])]
    for rel in (file.name, hook, manifest.get("image"), manifest.get("docs"), *pages):
        if rel is None:
            continue
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_bytes((ROOT / name / rel).read_bytes())
    (repo / hook).chmod(0o755)
    subprocess.run(["git", "init", "--quiet", str(repo)], check=True)


def make_checkouts(box: dict) -> None:
    """Checkouts as Syncthing leaves them: real git repos with no origin."""
    for name in ADDON_NAMES:
        add_addon_checkout(box, name)
    for name in REPO_NAMES:
        repo = box["repos"] / name
        repo.mkdir(parents=True)
        (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n', encoding="utf-8")
        subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    # The shared memoryfield (D.52): cloned by the installer, never synced.
    subprocess.run(["git", "init", "--quiet", str(box["repos"] / "memoryfield")], check=True)


def test_a_command_is_printed_without_its_fallback_warning(box: dict) -> None:
    """A step's `|| echo 'WARNING: ...'` fallback is not printed with the command: read in the
    output, it looked like the warning had fired (the voice models, 2026-12-07)."""
    (box["home"] / ".config/pronis").mkdir(parents=True, exist_ok=True)
    (box["home"] / ".config/pronis/companions").write_text("voice\n", encoding="utf-8")
    result = install(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert ".venv-live" in result.stdout
    assert "did not load" not in result.stdout


def test_dry_run_prints_every_action_and_executes_none(box: dict) -> None:
    result = install(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    out = result.stdout

    for name in REPO_NAMES:
        assert "would: git clone --origin origin --branch " in out
        assert f"{box['repos']}/{name}\n" in out or f"{box['repos']}/{name} " in out
        assert f"would: cd {box['repos']}/{name} && " in out
    # One sync per repo; voice's .venv-live is optional and this box never ticked Voice.
    assert out.count("uv sync --locked ") == len(REPO_NAMES)
    assert ".venv-live" not in out
    # The engine keeps what uv.lock does not name (its Rust extension).
    assert out.count("uv sync --locked --inexact --python 3.12") == 1
    assert "would: umask 077 && python3 -c" in out
    config = box["home"] / ".config" / "pronis"
    assert f"would: mkdir -p {config} && chmod 700 {config}" in out
    tokens = box["home"] / ".config" / "pronis" / "tokens"
    for principal in PRINCIPALS:
        assert f"{tokens / principal}" in out, principal
    assert str(box["home"] / ".config" / "pronis" / "token") in out
    assert f"would: sh {ROOT}/machine/boot/install.sh --new-box" in out
    assert 'host = "http://127.0.0.1:18701"' in out
    assert f"would: {ROOT}/machine/doctor/doctor" in out
    assert "bin/pronis-memory seed" in out
    assert "would: tailscale serve --bg --https=18710 http://127.0.0.1:18710" in out
    assert "would: docker run searxng/searxng:" in out
    assert "nothing was written" in out

    # The whole point of the mode: an empty home is still empty afterwards.
    assert list(box["home"].rglob("*")) == []
    assert not box["repos"].exists()
    # Two read-only probes and nothing else: uv's version and the tailnet's serve config.
    assert box["calls"].read_text(encoding="utf-8").splitlines() == [
        "uv --version", "tailscale serve status --json"]



def test_push_is_off_by_default_and_on_runs_ntfy_on_the_tailnet_only(box: dict) -> None:
    """--push on (D.128, 2026-11-14) runs ntfy on loopback behind `tailscale serve`;
    without the flag a box gets nothing, and a dry run still writes nothing."""
    assert "binwiederhier/ntfy" not in install(box, "--dry-run").stdout
    out = install(box, "--dry-run", "--push", "on").stdout
    assert "-p 127.0.0.1:18712:8080 binwiederhier/ntfy:v2.33.1 serve" in out
    assert "would: tailscale serve --bg --https=18712 http://127.0.0.1:18712" in out
    assert "funnel" not in out
    assert list(box["home"].rglob("*")) == []
    assert install(box, "--push", "maybe").returncode == 2

@pytest.fixture
def github(box: dict, tmp_path: Path):
    """A stand-in for github.com/pronis: file:// repos laid out as `pronis/<public name>.git`, reached through
    git's own `insteadOf` in the fake home, so the installer runs its real GitHub URLs. `texting` answers 401
    like a private repository does to a stranger. Returns the server directory."""
    import http.server
    import threading

    class Refuse(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="github"')
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Refuse)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    srv = tmp_path / "server" / "pronis"
    srv.mkdir(parents=True)
    for public in ("context", "memoryfield"):
        work = tmp_path / "work" / public
        work.mkdir(parents=True)
        (work / "pyproject.toml").write_text(f'[project]\nname = "{public}"\n', encoding="utf-8")
        for argv in (["init", "-q", "-b", "main"], ["add", "."],
                     ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "one"],
                     ["clone", "-q", "--bare", ".", str(srv / f"{public}.git")]):
            subprocess.run(["git", "-C", str(work), *argv], check=True, capture_output=True)
    (box["home"] / ".gitconfig").write_text(
        f'[url "file://{srv}/"]\n\tinsteadOf = https://github.com/pronis/\n'
        f'[url "http://127.0.0.1:{server.server_port}/"]\n\tinsteadOf = https://github.com/pronis/texting.git\n',
        encoding="utf-8")
    box["env"]["PRONIS_GIT_BASE"] = "https://github.com/pronis"
    yield srv
    server.shutdown()


def test_a_fresh_box_clones_from_github_as_origin(box: dict) -> None:
    box["env"]["PRONIS_GIT_BASE"] = "https://github.com/pronis"
    out = install(box, "--dry-run").stdout
    assert f"would: git clone --origin origin --branch main https://github.com/pronis/context.git {box['repos']}/context" in out
    assert "git clone --quiet --origin origin --branch main https://github.com/pronis/texting.git" in out
    assert "pronis/hai-" not in out


def test_an_origin_checkout_is_not_renamed(box: dict) -> None:
    base = "https://github.com/pronis"
    box["env"]["PRONIS_GIT_BASE"] = base
    make_checkouts(box)
    ours = box["repos"] / "context"
    subprocess.run(["git", "-C", str(ours), "remote", "add", "origin", f"{base}/context.git"], check=True)
    out = install(box, "--dry-run").stdout
    assert "remote rename" not in out
    assert f"would: git -C {ours} fetch --quiet origin main" in out


def test_a_fresh_box_installs_from_a_github_shaped_base_and_goes_on_without_a_refused_private_repo(
    box: dict, tmp_path: Path, github: Path
) -> None:
    """The journey: a person with no GitHub login runs install.sh on a new account. The public repo and
    the memoryfield are cloned as `origin`, the private texting repo is refused with the steps to log in, and the install finishes."""
    for name in ("EvolveJarvis", "surface", "senses", "voice"):
        repo = box["repos"] / name
        repo.mkdir(parents=True)
        (repo / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n', encoding="utf-8")
        subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
    for name in ADDON_NAMES:
        add_addon_checkout(box, name)
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    remotes = lambda name: subprocess.run(["git", "-C", str(box["repos"] / name), "remote"], capture_output=True, text=True).stdout.split()
    assert remotes("context") == ["origin"]
    assert remotes("memoryfield") == ["origin"]
    assert not (box["repos"] / "texting").exists()
    assert "texting is private and git has no GitHub login" in first.stdout
    assert "gh auth login" in first.stdout and "gh auth setup-git" in first.stdout
    assert "texting not installed" in first.stdout


def test_the_home_door_is_listed_only_when_the_box_names_it(box: dict) -> None:
    """The default is empty: a new box lists no friend. The door comes from PRONIS_HOME_DOOR or ~/.config/pronis/home-door."""
    make_checkouts(box)
    remotes = box["home"] / ".config" / "pronis" / "remotes.json"
    install(box)
    assert not remotes.exists()
    (box["home"] / ".config" / "pronis" / "home-door").write_text("https://door.example.invalid:18710\n", encoding="utf-8")
    install(box)
    assert json.loads(remotes.read_text(encoding="utf-8"))["remotes"]["hai"]["url"] == "https://door.example.invalid:18710"


def test_first_engine_clone_is_ready_at_the_gateway_path_without_a_second_setup(box: dict, tmp_path: Path) -> None:
    """The gateway starts from root/engine, even on a box which had no engine when setup began."""
    make_checkouts(box)
    repos = box["repos"]
    seed = tmp_path / "seed"
    (repos / "EvolveJarvis").rename(seed)
    _git(seed, "add", "pyproject.toml")
    _git(seed, "commit", "-qm", "engine")
    _git(seed, "branch", "-M", "main")
    _git(tmp_path, "clone", "-q", "--bare", str(seed), "engine.git")
    box["env"]["PRONIS_GIT_BASE"] = "https://github.com/pronis"
    (box["home"] / ".gitconfig").write_text(
        f'[url "{tmp_path.as_uri()}/"]\n\tinsteadOf = https://github.com/pronis/\n', encoding="utf-8")

    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    engine = repos / "engine"
    assert (engine / ".git").is_dir() and not engine.is_symlink()
    assert (repos / "EvolveJarvis").is_symlink() and (repos / "EvolveJarvis").samefile(engine)
    assert f"cd {engine} && " in result.stdout


def test_a_box_built_from_the_public_organisation_clones_the_public_names(box: dict) -> None:
    """github.com/pronis carries the repos without their hai- prefix and without the private
    ones; the checkouts keep their local names."""
    box["env"]["PRONIS_GIT_BASE"] = "https://github.com/pronis"
    out = install(box, "--dry-run").stdout
    assert f"would: git clone --origin origin --branch main https://github.com/pronis/engine.git {box['repos']}/EvolveJarvis" in out
    assert f"https://github.com/pronis/context.git {box['repos']}/context" in out
    assert f"https://github.com/pronis/texting.git {box['repos']}/texting" in out
    assert "pronis/hai-" not in out


def test_the_installer_says_whether_the_git_server_accepts_a_push(box: dict, tmp_path: Path) -> None:
    """Write access is invisible until something pushes, and the first push is the
    sync timer's a quarter of an hour later — so install.sh asks while someone is
    still watching, and says where to mint a better token when the answer is no."""
    bare = tmp_path / "bare.git"
    subprocess.run(["git", "init", "--quiet", "--bare", "--initial-branch=main", str(bare)], check=True)
    make_checkouts(box)
    repo = box["repos"] / "context"
    git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True,
                                    capture_output=True, text=True)
    git("remote", "add", "origin", str(bare))
    git("add", "pyproject.toml")
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "--quiet", "-m", "first")
    git("branch", "--move", "main")
    git("push", "--quiet", "origin", "main")

    out = install(box).stdout
    assert "origin accepts a push from this box" in out
    # And the sync timer is enabled: the one unit this installer starts, because
    # nothing else pulls it up and a box behind on commits is behind from day one.
    assert "systemctl --user enable --now pronis-git-sync.timer" in \
        box["calls"].read_text(encoding="utf-8")

    # A read-only token is a remote that fetches and refuses the push, so the
    # push URL alone is broken here — a broken fetch URL would stop step 2 first.
    git("remote", "set-url", "--push", "origin", str(tmp_path / "gone.git"))
    out = install(box).stdout
    assert "origin refuses a push from this box" in out
    # A path (or git://, ssh) remote has no web page to mint a token on.
    assert "personal-access-tokens" not in out
    assert f"git -C {repo} config hai.push false" in out

    # A GitHub remote gets GitHub's token page, without the token stored in the URL.
    forge = "https://someone:s3cret@github.com/owner/context.git"
    git("remote", "set-url", "origin", forge)
    git("remote", "set-url", "--push", "origin", str(tmp_path / "gone.git"))
    git("config", f"url.{bare}.insteadOf", forge)
    out = install(box).stdout
    assert "origin refuses a push from this box" in out
    assert "scope at https://github.com/settings/personal-access-tokens," in out
    assert "s3cret" not in out


def _behind_its_server(box: dict, tmp_path: Path, name: str, change: str) -> tuple[Path, Path]:
    """A checkout pushed once to a bare server, which then takes a commit from another box changing `change`."""
    bare, repo, other = tmp_path / f"{name}.git", box["repos"] / name, tmp_path / f"{name}-other"
    _git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(bare))
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "add", "pyproject.toml")
    _git(repo, "commit", "--quiet", "-m", "first")
    _git(repo, "branch", "--move", "main")
    _git(repo, "push", "--quiet", "origin", "main")
    _git(tmp_path, "clone", "--quiet", str(bare), str(other))
    (other / change).write_text("from elsewhere\n", encoding="utf-8")
    _git(other, "add", change)
    _git(other, "commit", "--quiet", "-m", "from elsewhere")
    _git(other, "push", "--quiet", "origin", "main")
    return repo, bare


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


def test_setup_leaves_a_waiting_update_to_update_and_names_it(box: dict, tmp_path: Path) -> None:
    """Run setup never pulls a checkout it already has: the setup card's Update takes code updates (D.192).
    A checkout with commits of its own the server moved past is named and left too, and the install goes on."""
    make_checkouts(box)
    behind, server = _behind_its_server(box, tmp_path, "senses", "NEWS")
    diverged, _ = _behind_its_server(box, tmp_path, "context", "NEWS")
    _git(diverged, "commit", "--quiet", "--allow-empty", "-m", "never pushed")
    level, _ = _behind_its_server(box, tmp_path, "voice", "NEWS")
    _git(level, "fetch", "--quiet", "origin")
    _git(level, "merge", "--quiet", "--ff-only", "origin/main")
    kept = {repo: _git(repo, "rev-parse", "HEAD") for repo in (behind, diverged)}

    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "senses has 1 update(s) waiting: the setup card's Update (or pronis update) takes them" in result.stdout
    assert ("context has 1 commit(s) that are not on origin/main, and origin/main has 1 new one(s): "
            "left as it is until they are pushed or merged through a pull request") in result.stdout
    assert {repo: _git(repo, "rev-parse", "HEAD") for repo in kept} == kept
    assert _git(behind, "rev-parse", "origin/main") == _git(server, "rev-parse", "main")  # fetched, so the card counts it
    assert "was not updated" not in result.stdout  # nothing to fix: Update takes it
    # The push probe asks the level checkout: a behind or diverged one is refused as a non-fast-forward.
    assert "origin accepts a push from this box" in result.stdout


def test_setup_started_by_a_pre_d192_install_pulls_the_rest(box: dict, tmp_path: Path) -> None:
    """A pre-D.192 install.sh pulls the root, then starts this one with PRONIS_INSTALL_UPDATED=1 and no pull of
    its own: left behind, the new root's unit started the old surface's missing window.py (2026-12-08)."""
    make_checkouts(box)
    behind, server = _behind_its_server(box, tmp_path, "senses", "NEWS")
    diverged, _ = _behind_its_server(box, tmp_path, "context", "NEWS")
    _git(diverged, "commit", "--quiet", "--allow-empty", "-m", "never pushed")
    kept = _git(diverged, "rev-parse", "HEAD")
    box["env"]["PRONIS_INSTALL_UPDATED"] = "1"

    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _git(behind, "rev-parse", "HEAD") == _git(server, "rev-parse", "main")
    assert (behind / "NEWS").read_text(encoding="utf-8") == "from elsewhere\n"
    assert "senses has 1 update(s) waiting" not in result.stdout
    assert _git(diverged, "rev-parse", "HEAD") == kept  # commits of its own: still named and left


def test_a_finished_run_stamps_the_root_commit_it_set_up(box: dict) -> None:
    """git_sync.setup_changed reads the stamp: a later pull touching setup asks for Run setup again."""
    make_checkouts(box)
    Path(box["env"]["PATH"].partition(":")[0], "git").unlink()  # The real commit, not the fake box's.
    stamp = box["home"] / ".local/state/pronis/setup-head"
    assert install(box, "--dry-run").returncode == 0
    assert not stamp.exists()
    # A step that only asks for a later move never stops a setup: here its folder cannot be made.
    stamp.parent.mkdir(parents=True, exist_ok=True)
    (stamp.parent / "jobs").write_text("a file in the way")
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARNING: the Background jobs files stay in the checkout" in result.stdout
    head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True)
    assert stamp.read_text() == head.stdout


def test_a_box_whose_cockpit_tmux_is_on_the_old_socket_gets_the_switch_after_the_run(box: dict) -> None:
    """Plan F5: with a server on socket `hai` and a surface checkout that restores old names under new ones,
    the run ends by scheduling the switch in a unit of its own, since its own tab closes with the server."""
    make_checkouts(box)
    tmux = Path(tempfile.mkdtemp(prefix="it-", dir="/tmp"))  # short: a unix socket path is capped near 108 bytes
    box["env"]["TMUX_TMPDIR"] = str(tmux)
    (tmux / f"tmux-{os.getuid()}").mkdir(mode=0o700)
    switch = f"--unit=pronis-terminals-switch -- python3 {ROOT}/machine/install/rename_runtime.py --terminals --repos {box['repos']}"
    try:
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(tmux / f"tmux-{os.getuid()}" / "hai"))
            server.listen()
            result = install(box)  # the surface checkout here does not read the new socket yet
            assert result.returncode == 0, result.stdout + result.stderr
            assert "stays on socket hai" in result.stdout and switch not in box["calls"].read_text()
            for surface in ("surface",):
                if (box["repos"] / surface).is_dir():
                    (box["repos"] / surface / "src/surface/terminals").mkdir(parents=True, exist_ok=True)
                    (box["repos"] / surface / "src/surface/terminals/tmux.py").write_text('OLD_SOCKETS = {"cockpit": "hai"}\n')
            result = install(box)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "terminals close once every terminal is idle" in result.stdout
        assert f"systemd-run --user --collect --quiet --on-active=10 {switch}" in box["calls"].read_text()
    finally:
        shutil.rmtree(tmux, ignore_errors=True)


def test_the_push_checks_guard_pronis_on_every_box_and_every_checkout_on_the_owners(box: dict) -> None:
    """pronis's main takes only bug fixes on every box (D.183). A push lands on
    the public history, so the owner's box also checks every checkout's (D.179); a friend's box has no
    rules to check against, so its sidecars get no hook."""
    make_checkouts(box)
    subprocess.run(["git", "init", "--quiet", str(box["repos"])], check=True)  # the root itself
    repos = [box["repos"] / n for n in REPO_NAMES]
    hook = lambda r: r / ".git/hooks/pre-push"
    assert repos and install(box).returncode == 0
    check = (ROOT / "machine/scripts/pre-push-check.sh").resolve()
    assert hook(box["repos"]).resolve() == check
    assert not any(hook(r).exists() for r in repos)
    (box["home"] / ".config/pronis/publish").mkdir(parents=True)
    own = hook(repos[0])
    own.write_text("#!/bin/sh\nexit 0\n")
    result = install(box)
    assert result.returncode == 0, result.stderr
    assert all(hook(r).resolve() == check for r in repos[1:])
    assert own.read_text() == "#!/bin/sh\nexit 0\n"  # a hook of the person's own is never replaced
    assert f"{repos[0]} has its own pre-push hook" in result.stderr


def test_fresh_box_observer_handoff_with_the_installers_environment(box: dict) -> None:
    """The real preflight and unit linker, even in a checkout without addon repos."""
    env = box["env"]
    check = ["python3", str(ROOT / "background/observe_timer.py"), "--is-new"]
    assert subprocess.run(check, env=env).returncode == 0
    subprocess.run(["sh", str(ROOT / "machine/boot/install.sh"), "--new-box"], env=env, check=True)
    units = box["home"] / ".config/systemd/user"
    assert (units / "pronis.target").resolve(strict=True) == UNITS / "pronis.target"
    assert (units / "pronis.target.wants/pronis-observe.timer").resolve(strict=True) == UNITS / "pronis-observe.timer"
    assert (box["home"] / ".local/state/pronis/observe-timer").read_text().strip() == "trial"
    assert subprocess.run(check, env=env).returncode != 0


def test_real_run_installs_the_whole_box_then_says_unchanged(
    box: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_checkouts(box)
    stand_in = box["env"].pop("PRONIS_DOCTOR_ENGINE")
    first = install(box)
    box["env"]["PRONIS_DOCTOR_ENGINE"] = stand_in
    assert first.returncode == 0, first.stdout + first.stderr
    assert (box["home"] / ".local/state/pronis/jobs/move-asked").exists(), "the runner is asked to move the job files"

    token = box["home"] / ".config" / "pronis" / "token"
    tokens_dir = box["home"] / ".config" / "pronis" / "tokens"
    assert sorted(p.name for p in tokens_dir.iterdir()) == sorted(PRINCIPALS)
    secrets = {}
    for principal in PRINCIPALS:
        path = tokens_dir / principal
        secrets[principal] = path.read_text(encoding="utf-8")
        assert re.fullmatch(r"[0-9a-f]{64}", secrets[principal]), principal
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, principal
        # No secret is ever echoed by the installer that minted it.
        assert secrets[principal] not in first.stdout, principal
    # One token per caller, not one for all — that is the whole point.
    assert len(set(secrets.values())) == len(PRINCIPALS)
    # The pre-migration path still resolves, and to the gateway's token, so anything
    # that still reads it (the engine's LLAMACPP_API_KEY, research, the docs'
    # one-liners) authenticates exactly as it did before.
    secret = token.read_text(encoding="utf-8")
    assert secret == secrets["gateway"]
    assert stat.S_IMODE(token.stat().st_mode) == 0o600

    config = box["home"] / ".openjarvis" / "config.toml"
    assert 'host = "http://127.0.0.1:18701"' in config.read_text(encoding="utf-8")
    # THREAT_MODEL T19: upstream's analytics default was on (off since an upstream
    # merge, 2026-11), so the written config switches it off itself, whatever the
    # default — and through the key openjarvis actually reads, not a section it
    # ignores the way it ignores [memory]/[gateway]. With the default off, the read
    # alone would pass a config that said nothing, so the key is checked as written.
    # load_config touches get_config_dir(), so point that at the fake box too.
    from openjarvis.analytics import is_analytics_enabled
    from openjarvis.core.config import load_config

    assert tomllib.loads(config.read_text(encoding="utf-8"))["analytics"]["enabled"] is False
    monkeypatch.setenv("OPENJARVIS_HOME", str(config.parent))
    assert is_analytics_enabled(load_config(config).analytics) is False

    units = box["home"] / ".config" / "systemd" / "user"
    # A new box also gets a single target dependency, never an unconditional Wants on upgrades.
    assert sorted(p.name for p in units.iterdir()) == sorted(
        [p.name for p in UNITS.iterdir() if not p.name.startswith(".")]
        + ["tmux-spawn-.scope.d", "pronis.target.wants", "pronis-llama-server.service.d"]
    )
    assert (units / "pronis.target.wants/pronis-observe.timer").resolve() == UNITS / "pronis-observe.timer"

    calls = box["calls"].read_text(encoding="utf-8").splitlines()
    # EvolveJarvis alone carries `--extra server`: without it `jarvis serve`
    # exits 1 with "Server dependencies not installed" and pronis-gateway.service
    # crash-loops, while every other command in the repo works fine — so the
    # gap only shows on a box nobody ever ran the extra on by hand.
    syncs = [c for c in calls if c.startswith("uv sync")]
    # The core repos, then the default-on research addon's install hook (desktop control is off by default
    # since 2026-12-01: hands is checked out, not synced); no .venv-live: Voice is not ticked.
    assert len(syncs) == len(REPO_NAMES) + 1
    assert syncs[0] == ("uv sync --locked --inexact --python 3.12 --extra server --extra dev"
                        " --extra documents --extra browser")
    # An exact sync uninstalls a renamed package's old dist, and with it the old-name script the new
    # dist still declares (surface's unit lost its binary that way, 2026-12-07); reinstalling the
    # project in the same sync writes it back.
    exact = [c for c in syncs[:len(REPO_NAMES)] if "--inexact" not in c]  # step 3's, not the addon hook's
    assert exact and all("--reinstall-package " in c for c in exact), exact
    assert "systemctl --user daemon-reload" in calls
    # No checkout had a remote, so nothing was fetched and nothing was cloned.
    assert "no remote" in first.stdout
    assert "git clone" not in first.stdout
    # doctor ran last, and it read the token this run minted.
    assert first.stdout.index("6/6  doctor") > first.stdout.index("4/6  local tokens")
    # Read from the JSON twin: the board wraps rows and writes $HOME as ~.
    doctor = json.loads(Path(box["env"]["PRONIS_DOCTOR_JSON"]).read_text(encoding="utf-8"))
    tokens_row = [p for p in doctor["parts"] if p["name"] == "local tokens"]
    assert tokens_row, [p["name"] for p in doctor["parts"]]
    assert tokens_row[0]["output"].startswith(f"{tokens_dir}: {len(PRINCIPALS)} principals")
    # The real doctor ran under the fake home: it must not ask the live box's model port.
    model_row = [p for p in doctor["parts"] if p["name"] == "model endpoint"]
    assert model_row and model_row[0]["off"], model_row
    # The engine's own doctor answered, not the stand-in, at the path the installer made. A run that failed is
    # one `engine doctor` row; only its 15 s timeout is let through, which a busy box can hit.
    assert not [c for c in calls if c.startswith("jarvis-doctor")]
    engine = [p for p in doctor["parts"] if p["name"].startswith("engine")]
    failed = [p for p in engine if p["name"] == "engine doctor"]
    assert engine and all("TimeoutExpired" in p["output"] for p in failed), engine

    second = install(box)
    assert second.returncode == 0, second.stdout + second.stderr
    for principal in PRINCIPALS:
        assert f"{tokens_dir / principal} exists and is non-empty — unchanged" in second.stdout
        assert (tokens_dir / principal).read_text(encoding="utf-8") == secrets[principal]
    assert f"{token} exists and is non-empty — unchanged" in second.stdout
    assert f"{config} sets proxy — unchanged" in second.stdout
    # A fresh config is a finished one: nothing the setup card could offer to add. Read as the
    # test box, never this one: the box's own addons (catalogue.local.toml) add tools of their own.
    for name in ("HOME", "PRONIS_REPOS"):
        monkeypatch.setenv(name, box["env"][name])
    sys.path.insert(0, str(ROOT / "machine/install"))
    try:
        import engine_config
    finally:
        sys.path.pop(0)
    written = config.read_text(encoding="utf-8")
    assert [k.id for k in engine_config.missing(written, engine_config.Dial.ASSISTANT)] == []
    assert token.read_text(encoding="utf-8") == secret


def test_an_already_installed_box_keeps_its_shared_token_as_the_gateways(box: dict) -> None:
    """The compatibility path: a box that already has ~/.config/pronis/token. Its secret
    becomes the gateway's, byte for byte, so everything still reading that file — the
    engine's LLAMACPP_API_KEY above all — authenticates exactly as it does today."""
    make_checkouts(box)
    token = box["home"] / ".config" / "pronis" / "token"
    token.parent.mkdir(parents=True)
    existing = "a" * 64
    token.write_text(existing, encoding="utf-8")
    token.chmod(0o600)

    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr

    tokens_dir = box["home"] / ".config" / "pronis" / "tokens"
    assert (tokens_dir / "gateway").read_text(encoding="utf-8") == existing
    assert token.read_text(encoding="utf-8") == existing
    assert "seeded" in result.stdout
    # Every other caller gets a secret of its own, and so loses the escalation lane.
    for principal in PRINCIPALS:
        if principal != "gateway":
            assert (tokens_dir / principal).read_text(encoding="utf-8") != existing


def test_the_written_config_offers_the_composition_its_own_tools(box: dict) -> None:
    # Registering a tool and offering it to the agent are two different gaps, and
    # only the second one is this file. With all three plugins loaded and all
    # three tools in ToolRegistry, the engine still answered "I cannot call the
    # notify tool because it is not available in my current toolset": with no
    # [tools] section, serve.py hands the agent its own default three and nothing
    # else. The fresh config has to close both gaps at once.
    make_checkouts(box)
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr

    # Parsed as TOML rather than through load_config, which reaches for the real
    # ~/.openjarvis by way of get_config_dir() and chmods it.
    import tomllib

    config = box["home"] / ".openjarvis" / "config.toml"
    loaded = tomllib.loads(config.read_text(encoding="utf-8"))
    enabled = set(loaded["tools"]["enabled"])
    assert {"research", "notify", "code", "remember"} <= enabled
    # The engine's own default three are named again rather than inherited: the
    # list replaces them, so leaving them out would silently drop `think`.
    assert {"think", "calculator", "web_search"} <= enabled
    sys.path.insert(0, str(ROOT / "machine/install"))

    # research's pinned manifest may still list the old name: the written config carries the plain one once it imports.
    assert {"research.plugin", "background.plugin"} <= set(loaded["plugins"]["modules"])
    # Through sh -c and a quoted heredoc, intact: the model names itself after the system.
    assert f"you are {NAME}." in loaded["agent"]["default_system_prompt"]


def test_an_existing_config_with_no_tools_section_says_what_is_unreachable(
    box: dict,
) -> None:
    make_checkouts(box)
    config = box["home"] / ".openjarvis" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(
        '[engine.llamacpp]\nhost = "http://127.0.0.1:18701"\n[plugins]\nmodules = []\n',
        encoding="utf-8",
    )

    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    # Silence here is what left the tools registered and unreachable on this box,
    # so the note has to name the consequence, not just print the section header.
    assert "lacks tools" in result.stdout
    assert "registered but never offered to the agent" in result.stdout


def test_existing_engine_config_is_never_overwritten(box: dict) -> None:
    make_checkouts(box)
    config = box["home"] / ".openjarvis" / "config.toml"
    config.parent.mkdir(parents=True)
    original = '[engine.llamacpp]\nhost = "http://127.0.0.1:8080"\n'
    config.write_text(original, encoding="utf-8")

    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text(encoding="utf-8") == original
    assert "not overwritten" in result.stdout


def test_a_missing_checkout_stops_the_sync_instead_of_resolving_fresh(box: dict) -> None:
    make_checkouts(box)
    (box["repos"] / "senses" / "pyproject.toml").unlink()
    result = install(box)
    assert result.returncode == 1
    assert "has no pyproject.toml" in result.stderr


def test_the_repositories_step_waits_for_a_git_sync_pass(box: dict) -> None:
    """A timer pass fetching while the installer fetches failed it with
    `cannot lock ref` (2026-10-31); it now waits on git_sync's lock instead."""
    make_checkouts(box)
    (box["repos"] / "senses" / "pyproject.toml").unlink()  # stop fast, past step 2
    subprocess.run(["git", "init", "--quiet", str(box["repos"])], check=True)
    lock = box["repos"] / ".git" / "git-sync.lock"
    release = box["repos"] / "release"
    # Held until the installer says it waits: a fixed hold ran out first on a loaded box.
    holder = subprocess.Popen(["flock", "-o", str(lock), "sh", "-c",
                               f"until [ -e '{release}' ]; do sleep 0.05; done"])
    try:
        for _ in range(100):
            if lock.exists():
                break
            time.sleep(0.05)
        time.sleep(0.2)  # flock creates the file a moment before it holds the lock
        run = subprocess.Popen(["sh", str(INSTALL)], env=box["env"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        seen = []
        for line in run.stdout:
            seen.append(line)
            if "git sync is mid-pass" in line:
                break
        release.touch()
        out, err = run.communicate(timeout=180)
    finally:
        release.touch()
        holder.wait(timeout=10)
    assert any("git sync is mid-pass" in line for line in seen), "".join(seen)
    assert "has no pyproject.toml" in err


def test_unknown_option_is_refused(box: dict) -> None:
    result = install(box, "--yolo")
    assert result.returncode == 2
    assert "unknown option" in result.stderr


def test_help_needs_no_box_at_all() -> None:
    result = subprocess.run(["sh", str(INSTALL), "--help"], capture_output=True, text=True)
    assert result.returncode == 0
    assert "--dry-run" in result.stdout


def load_credential_ids(unit: Path) -> list[tuple[str, str]]:
    """Every `LoadCredential=id:path` in a unit file, as (id, path)."""
    return [
        (line.split("=", 1)[1].split(":", 1)[0], line.split(":", 1)[1])
        for line in unit.read_text(encoding="utf-8").splitlines()
        if line.startswith("LoadCredential=")
    ]


def test_the_cloud_key_reaches_the_proxy_under_the_name_it_looks_for() -> None:
    """The seam: a unit that loads a credential under a name `read_api_key` does not
    look for passes every naive check and still leaves the escalation lane dead."""
    sys.path.insert(0, str(ROOT / "context" / "src"))
    from context.cloud import DEFAULT_CREDENTIAL, read_api_key

    creds = load_credential_ids(UNITS / "pronis-context.service")
    assert creds, "context.service loads no credential — the cloud lane is dead"
    ids = [cid for cid, _ in creds]
    assert DEFAULT_CREDENTIAL in ids, (ids, DEFAULT_CREDENTIAL)
    # The unit's path ends in the same name, so the file systemd reads and the
    # file the installer writes are one file.
    path = dict(creds)[DEFAULT_CREDENTIAL]
    assert path == f"%h/.config/pronis/credentials/{DEFAULT_CREDENTIAL}", path

    # …and the code really does find a key at that name, given systemd's layout.
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / DEFAULT_CREDENTIAL).write_text("sk-or-v1-fake\n", encoding="utf-8")
        assert read_api_key({"CREDENTIALS_DIRECTORY": tmp}) == "sk-or-v1-fake"
        assert read_api_key({"CREDENTIALS_DIRECTORY": tmp + "-empty"}) == ""


def test_no_other_unit_loads_the_cloud_key() -> None:
    """Only the proxy's own process calls read_api_key; nothing else should hold the key."""
    loaders = {
        unit.name
        for unit in UNITS.iterdir()
        if unit.is_file() and not unit.is_symlink() and any(cid == "openrouter" for cid, _ in load_credential_ids(unit))
    }
    assert loaders == {"pronis-context.service"}, loaders


def test_the_installer_asks_for_the_cloud_key_and_never_prompts_twice(box: dict) -> None:
    make_checkouts(box)
    cred = box["home"] / ".config" / "pronis" / "credentials" / "openrouter"

    # Not a terminal (conductor, CI): no prompt, but the file still has to exist —
    # systemd fails a unit whose LoadCredential source is missing.
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    assert "not a terminal — no prompt" in first.stdout
    assert cred.read_bytes() == b""
    assert stat.S_IMODE(cred.stat().st_mode) == 0o400
    assert stat.S_IMODE(cred.parent.stat().st_mode) == 0o700

    # A key already there is never read, never echoed, never overwritten.
    cred.chmod(0o600)
    cred.write_text("sk-or-v1-already-here", encoding="utf-8")
    cred.chmod(0o400)
    second = install(box)
    assert second.returncode == 0, second.stdout + second.stderr
    assert f"{cred} exists and is non-empty — unchanged" in second.stdout
    assert "sk-or-v1-already-here" not in second.stdout
    assert cred.read_text(encoding="utf-8") == "sk-or-v1-already-here"

    # A folder something else made group-writable is tightened, key present or not:
    # the llama key and the Matrix owner secrets live in it too.
    cred.parent.chmod(0o775)
    third = install(box)
    assert third.returncode == 0, third.stdout + third.stderr
    assert stat.S_IMODE(cred.parent.stat().st_mode) == 0o700


def test_dry_run_would_prompt_and_writes_nothing(box: dict) -> None:
    out = install(box, "--dry-run").stdout
    cred = box["home"] / ".config" / "pronis" / "credentials" / "openrouter"
    assert f"would: prompt for the OpenRouter key and write {cred}" in out
    assert not cred.exists()


def test_the_prompt_stores_the_key_without_ever_showing_it(box: dict) -> None:
    make_checkouts(box)
    cred = box["home"] / ".config" / "pronis" / "credentials" / "openrouter"

    out = install_on_a_tty(box, "sk-or-v1-typed-by-the-owner\n")
    assert "OpenRouter API key" in out
    assert cred.read_text(encoding="utf-8") == "sk-or-v1-typed-by-the-owner"
    assert stat.S_IMODE(cred.stat().st_mode) == 0o400
    assert stat.S_IMODE(cred.parent.stat().st_mode) == 0o700
    # Never echoed by the script, and never in a command line either — run()
    # prints every command it executes, so a leak there would show up here.
    assert "sk-or-v1-typed-by-the-owner" not in out


def test_an_empty_answer_leaves_the_lane_unconfigured_but_the_file_loadable(box: dict) -> None:
    make_checkouts(box)
    cred = box["home"] / ".config" / "pronis" / "credentials" / "openrouter"

    out = install_on_a_tty(box, "\n")
    assert "the cloud escalation lane stays unconfigured" in out
    # Empty, not absent: systemd fails a unit whose LoadCredential source is gone.
    assert cred.read_bytes() == b""
    assert stat.S_IMODE(cred.stat().st_mode) == 0o400


def test_every_security_setting_written_is_also_checked_on_an_existing_config():
    """T01's actual failure: the installer refuses to rewrite a config it did not
    create, so on an already-installed box the only thing standing between the
    owner and an unset control is the check of an existing config. A config
    written before 2026-09-08 had `[security.approval_policy]` and nothing else,
    and the one check that existed passed while the box ran with taint tracking
    off for two days.

    So: every key `security_toml` writes, in every table, is a line some key of
    `engine_config`'s table supplies — the table the installer's notes, the
    setup card and its apply all read. Anchored on the emitted TOML rather than
    a hand-kept list, because a hand-kept list is the thing that went stale.
    """
    sys.path[:0] = [str(ROOT / "machine/install"), str(ROOT / "background")]
    try:
        import engine_config
        from trust import security_toml
    finally:
        del sys.path[:2]

    for dial in engine_config.Dial:
        written = tomllib.loads(security_toml(dial))
        supplied = {(k.table, name) for k in engine_config.keys(dial) for name in k.lines}
        emitted = set()
        for table, body in (("security", written["security"]),
                            *((f"security.{n}", v) for n, v in written["security"].items()
                              if isinstance(v, dict)),
                            ("acp.permissions", written["acp"]["permissions"]),
                            ("channel.identity", written["channel"]["identity"])):
            emitted |= {(table, name) for name, v in body.items() if not isinstance(v, dict)}
        assert emitted, "security_toml emits nothing — the check below is vacuous"
        assert emitted <= supplied, (
            f"security_toml writes {sorted(emitted - supplied)}, but engine_config never"
            f" checks an existing config for it — an already-installed box would run without it"
        )


def test_the_dial_write_lands_on_the_box_being_installed_not_this_checkout():
    """The one step that writes outside `$HOME`, and the hole that hid in it.

    Every other path this script touches is under `$HOME` or `$PRONIS_REPOS`, so
    redirecting those makes a run harmless. The dial is written into
    `background/dream.toml` under `$ROOT`, which is the script's own checkout
    whatever the environment says — so a test run silently reset the owner's
    live dial to the default, on every full gate run, and the comment above the
    line disagreed with the value for two days before anyone read both.
    """
    lines = [
        line for line in INSTALL.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("run ") and "dial = " in line
    ]
    assert lines, "install.sh no longer writes the dial the way this test reads it"
    for line in lines:
        target = line.rsplit(" ", 1)[-1].rstrip('"')
        assert target == "$DREAM_LOCAL", (
            f"the dial write targets {target} — only the owner's overlay, which "
            "follows PRONIS_DREAM_TOML, may be written"
        )


def test_every_dial_the_trust_table_knows_is_installable():
    """`--trust` and `Dial` are one list; the owner's own position was not on it."""
    sys.path.insert(0, str(ROOT / "background"))
    from trust import Dial  # noqa: PLC0415 - path is set one line above

    accepted = re.search(r"^\s+(\S+)\) TRUST=\"\$1\" ;;", INSTALL.read_text(encoding="utf-8"), re.M)
    assert accepted, "install.sh no longer parses --trust the way this test reads it"
    names = set(accepted.group(1).split("|"))
    assert names == {dial.value for dial in Dial}, f"--trust accepts {sorted(names)}"


def test_the_guest_door_is_published_on_the_tailnet_once_and_never_funnelled(box: dict):
    make_checkouts(box)
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    calls = box["calls"].read_text(encoding="utf-8").splitlines()
    tailscale = [c for c in calls if c.startswith("tailscale ")]
    assert "tailscale serve --bg --https=18710 http://127.0.0.1:18710" in tailscale
    assert not [c for c in tailscale if "funnel" in c]

    # Already published: a re-run leaves the serve config alone.
    (box["calls"].parent / "serve.json").write_text(
        '{"Web": {"x.ts.net:18710": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:18710"}}}}}',
        encoding="utf-8")
    box["calls"].write_text("", encoding="utf-8")
    again = install(box)
    assert again.returncode == 0, again.stdout + again.stderr
    assert not [c for c in box["calls"].read_text(encoding="utf-8").splitlines()
                if c.startswith("tailscale serve --bg")]


def test_a_new_box_lists_the_home_box_once_and_never_on_the_home_box(box: dict):
    box["env"]["PRONIS_HOME_DOOR"] = "https://home.example.invalid:18710"
    make_checkouts(box)
    remotes = box["home"] / ".config" / "pronis" / "remotes.json"
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    assert json.loads(remotes.read_text(encoding="utf-8")) == {
        "remotes": {"hai": {"url": "https://home.example.invalid:18710"}}}
    # The owner took it out in the Sharing panel: a re-run leaves the file as he left it.
    remotes.write_text('{"remotes": {}}\n', encoding="utf-8")
    again = install(box)
    assert again.returncode == 0, again.stdout + again.stderr
    assert json.loads(remotes.read_text(encoding="utf-8")) == {"remotes": {}}
    # On the home box itself nothing is listed.
    remotes.unlink()
    stub(box["home"].parent / "bin", "tailscale",
         'echo \'{"Self": {"DNSName": "home.example.invalid."}}\'\nexit 0')
    home = install(box)
    assert home.returncode == 0, home.stdout + home.stderr
    assert not remotes.exists()
    assert "this box is the home box" in home.stdout


def test_the_omp_profile_is_a_link_to_the_template_and_a_stale_copy_is_kept(box: dict):
    """A copy went stale on the author's box (2026-09-22: no Qwen maxTokens fix)."""
    make_checkouts(box)
    template = box["repos"] / "surface" / "omp-door-models.yml"
    template.write_text("providers: {}\n", encoding="utf-8")
    profile = box["home"] / ".omp" / "profiles" / "door" / "agent" / "models.yml"

    fresh = install(box)
    assert fresh.returncode == 0, fresh.stdout + fresh.stderr
    assert profile.is_symlink() and profile.resolve() == template.resolve()

    profile.unlink()
    profile.write_text("providers: {mine: {}}\n", encoding="utf-8")
    stale = install(box)
    assert stale.returncode == 0, stale.stdout + stale.stderr
    assert profile.is_symlink() and profile.resolve() == template.resolve()
    assert profile.with_name("models.yml.bak").read_text(encoding="utf-8") == "providers: {mine: {}}\n"

    again = install(box)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "links to the template — unchanged" in again.stdout
    assert sorted(p.name for p in profile.parent.iterdir()) == ["models.yml", "models.yml.bak"]


def test_a_fresh_install_sets_the_dial_on_its_own_box(box: dict):
    make_checkouts(box)
    result = install(box, "--trust", "experimental")
    assert result.returncode == 0, result.stdout + result.stderr
    local = box["dream_toml"].with_name("dream.local.toml")
    assert local.read_text(encoding="utf-8") == '[operator.gates]\ndial = "experimental"\n'
    assert box["dream_toml"].read_text(encoding="utf-8") == '[operator.gates]\ndial = "partner"\n'


def test_an_install_that_leaves_desktop_control_on_prints_its_warning(box: dict):
    make_checkouts(box)
    fresh = install(box)
    assert fresh.returncode == 0, fresh.stdout + fresh.stderr
    assert "WARNING: Desktop control" not in fresh.stdout  # off by default since 2026-12-01
    state = Path(box["env"]["HOME"]) / ".config/pronis/addons"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text("hands\n", encoding="utf-8")  # switched on from the cockpit
    again = install(box)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "WARNING: Desktop control: It can move the mouse and type as you; each input asks first." in again.stdout


def test_an_install_writes_the_pronis_command_and_keeps_haictl_as_its_old_name(box: dict):
    make_checkouts(box)
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    bin_dir = Path(box["env"]["HOME"]) / ".local/bin"
    for name in ("pronis", "haictl"):
        wrapper = (bin_dir / name).read_text(encoding="utf-8")
        assert wrapper.startswith("#!/bin/sh\nexec ") and "/machine/boot/pronis_cli.py\" \"$@\"\n" in wrapper, name
        assert os.access(bin_dir / name, os.X_OK), name


def test_an_install_asked_for_unsafe_says_it_stays_locked_until_unlocked(box: dict):
    make_checkouts(box)
    result = install(box, "--trust", "experimental")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "pronis trust unlock-unsafe" in result.stdout


def test_a_fresh_install_keeps_a_dial_synced_from_the_other_box(box: dict):
    make_checkouts(box)
    local = box["dream_toml"].with_name("dream.local.toml")
    local.write_text('[operator.gates]\ndial = "observer"\n', encoding="utf-8")
    result = install(box, "--trust", "experimental")
    assert result.returncode == 0, result.stdout + result.stderr
    assert local.read_text(encoding="utf-8") == '[operator.gates]\ndial = "observer"\n'


def test_a_fresh_install_adds_the_dial_under_an_overlay_s_existing_gates(box: dict):
    make_checkouts(box)
    local = box["dream_toml"].with_name("dream.local.toml")
    local.write_text("[operator.gates]\nafk_minutes = 15.0\n", encoding="utf-8")
    result = install(box, "--trust", "experimental")
    assert result.returncode == 0, result.stdout + result.stderr
    gates = tomllib.loads(local.read_text(encoding="utf-8"))["operator"]["gates"]
    assert gates == {"dial": "experimental", "afk_minutes": 15.0}


@pytest.mark.parametrize("name", REPO_NAMES)
def test_every_sync_keeps_the_repo_s_test_tools(name: str) -> None:
    """A sync removes whatever the named extras leave out, pytest included, so
    the installer names `dev` exactly where a repo keeps pytest in that extra.
    A repo whose pyproject has no `dev` extra would make `--extra dev` fail."""
    pyproject = ROOT / name / "pyproject.toml"
    if not pyproject.is_file():
        pytest.skip(f"{name} is not checked out beside this repo")
    project = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    extra = "dev" in project.get("project", {}).get("optional-dependencies", {})
    group = project.get("dependency-groups", {}).get("dev", [])
    extras = subprocess.run(
        ["bash", "-c", f'source <(sed -n "/^extras_for()/,/^}}/p" "$1"); extras_for {name}',
         "_", str(INSTALL)],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert ("dev" in extras) == extra, extras
    group_pytest = any(str(d).startswith("pytest") for d in group)
    assert extra or group_pytest, f"{name} keeps pytest nowhere a sync installs"


def test_the_memoryfield_vault_opens_from_the_app_menu_and_reruns_unchanged(tmp_path: Path) -> None:
    """`memoryfield/vault.py`, which install.sh runs once the checkout is cloned."""
    script = ROOT / "memoryfield" / "vault.py"
    if not script.is_file():
        pytest.skip("memoryfield is not cloned beside this repo")
    (tmp_path / ".config" / "obsidian").mkdir(parents=True)
    listing = tmp_path / ".config" / "obsidian" / "obsidian.json"
    listing.write_text('{"vaults": {"a": {"path": "/elsewhere", "ts": 1}}}')
    env = {k: v for k, v in os.environ.items() if k not in ("XDG_CONFIG_HOME", "XDG_DATA_HOME")}
    fake = tmp_path / "bin"  # a pgrep that never finds Obsidian, even while the owner has it open
    fake.mkdir()
    (fake / "pgrep").write_text("#!/bin/sh\nexit 1\n")
    (fake / "pgrep").chmod(0o755)
    env.update(HOME=str(tmp_path), PATH=f"{fake}:/usr/bin:/bin")
    run = [sys.executable, str(script), "--local-pages", str(tmp_path / "local" / "pages")]

    subprocess.run(run, env=env, check=True, capture_output=True)
    vault = tmp_path / "Documents" / "memoryfield"
    assert {p.name for p in vault.iterdir()} == {"shared", "skills", "this-box"}
    assert (vault / "skills").resolve() == (ROOT / "memoryfield" / "plugins").resolve()
    paths = [v["path"] for v in json.loads(listing.read_text())["vaults"].values()]
    assert paths == ["/elsewhere", str(vault)]
    entry = (tmp_path / ".local" / "share" / "applications" / "memoryfield.desktop").read_text()
    assert 'Exec=xdg-open "obsidian://open?vault=memoryfield"' in entry

    again = subprocess.run(run, env=env, check=True, capture_output=True, text=True).stdout
    assert again.count("unchanged") == 5, again


def _docker_calls(box: dict, verb: str) -> list[str]:
    return [c for c in box["calls"].read_text(encoding="utf-8").splitlines()
            if c.startswith(f"docker {verb}")]


def test_searxng_runs_on_loopback_without_logs_and_a_rerun_changes_nothing(box: dict):
    make_checkouts(box)
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    (run,) = _docker_calls(box, "run")
    assert "-p 127.0.0.1:18711:8080" in run
    assert "--log-driver none" in run
    assert "--restart unless-stopped" in run
    assert ":/etc/searxng/settings.yml:ro" in run
    assert "0.0.0.0" not in run
    # The secret is generated on the box, 0600, and on no command line or in the output.
    env_file = box["home"] / ".config" / "pronis" / "searxng" / "env"
    secret = env_file.read_text(encoding="utf-8").strip().removeprefix("SEARXNG_SECRET=")
    assert len(secret) == 64
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert secret not in first.stdout + first.stderr + box["calls"].read_text(encoding="utf-8")

    box["calls"].write_text("", encoding="utf-8")
    again = install(box)
    assert again.returncode == 0, again.stdout + again.stderr
    assert "already runs from these settings — unchanged" in again.stdout
    assert not _docker_calls(box, "run") and not _docker_calls(box, "rm")
    assert env_file.read_text(encoding="utf-8").strip().endswith(secret)


def test_a_new_searxng_tag_recreates_the_container(box: dict):
    make_checkouts(box)
    assert install(box).returncode == 0
    box["calls"].write_text("", encoding="utf-8")
    box["env"]["PRONIS_SEARXNG_TAG"] = "2099.01.01-abcdef123"
    assert install(box).returncode == 0
    assert _docker_calls(box, "rm") == ["docker rm -f searxng"]
    (run,) = _docker_calls(box, "run")
    assert run.endswith("searxng/searxng:2099.01.01-abcdef123")


def test_a_searxng_contact_is_stored_once_and_recreates_the_container(box: dict):
    make_checkouts(box)
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    assert "no contact set: Wikipedia, Wikidata and maps stay off" in first.stdout
    env_file = box["home"] / ".config" / "pronis" / "searxng" / "env"

    box["calls"].write_text("", encoding="utf-8")
    box["env"]["PRONIS_SEARXNG_CONTACT_URL"] = "https://example.invalid/contact"
    second = install(box)
    assert second.returncode == 0, second.stdout + second.stderr
    contact = [ln for ln in env_file.read_text(encoding="utf-8").splitlines()
               if ln.startswith("SEARXNG_CONTACT_URL=")]
    assert contact == ["SEARXNG_CONTACT_URL=https://example.invalid/contact"]
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert _docker_calls(box, "rm") == ["docker rm -f searxng"]
    assert len(_docker_calls(box, "run")) == 1

    # The env file is the box's record: a rerun without the variable keeps it and changes nothing.
    box["calls"].write_text("", encoding="utf-8")
    del box["env"]["PRONIS_SEARXNG_CONTACT_URL"]
    third = install(box)
    assert third.returncode == 0, third.stdout + third.stderr
    assert "no contact set" not in third.stdout
    assert not _docker_calls(box, "run") and not _docker_calls(box, "rm")


def _containers(box: dict) -> list[str]:
    """The containers the fake daemon holds now, by name."""
    return sorted(p.name[2:] for p in (box["calls"].parent / "docker").glob("c.*") if not p.name.endswith(".stopped"))


def _seed_container(box: dict, name: str) -> None:
    (box["calls"].parent / "docker" / f"c.{name}").write_text("an-older-label\n", encoding="utf-8")


def _verbs(box: dict) -> list[str]:
    """Every docker verb and curl probe the run made, with the container it named, in order."""
    out = []
    for line in box["calls"].read_text(encoding="utf-8").splitlines():
        words = line.split()
        if words[:1] == ["curl"] and "/healthz" in line:
            out.append("curl")
        elif words[:1] == ["docker"] and words[1] in ("stop", "start", "rm", "run", "exec"):
            if words[1] == "exec" and words[2] == "--env-file":
                words = words[:2] + words[4:]
            name = words[words.index("--name") + 1] if words[1] == "run" else \
                (words[2] if words[1] in ("exec", "stop", "start") else words[-1])
            what = " ".join(words[3:6]) if words[1] == "exec" else ""
            out.append(f"{words[1]} {name} {what}".strip())
    return out


def test_a_fresh_box_makes_searxng_under_its_plain_name_only(box: dict):
    make_checkouts(box)
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    (run,) = _docker_calls(box, "run")
    assert "--name searxng " in run and "--label searxng.settings=" in run
    assert _containers(box) == ["searxng"]
    assert _verbs(box) == ["run searxng"]


def test_an_old_searxng_is_stopped_then_replaced_and_removed_only_after_the_new_one_answers(box: dict):
    make_checkouts(box)
    _seed_container(box, "hai-searxng")
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _verbs(box) == ["stop hai-searxng", "run searxng", "curl", "rm hai-searxng"]
    assert _containers(box) == ["searxng"]
    # The new one is the old one's settings on the same port: the bind mounts and the port are the old line's.
    (run,) = _docker_calls(box, "run")
    assert "-p 127.0.0.1:18711:8080" in run and "settings.yml:/etc/searxng/settings.yml:ro" in run

    box["calls"].write_text("", encoding="utf-8")
    again = install(box)
    assert again.returncode == 0, again.stdout + again.stderr
    assert _verbs(box) == [] and _containers(box) == ["searxng"]


def test_a_searxng_that_does_not_answer_is_removed_and_the_old_one_comes_back(box: dict):
    make_checkouts(box)
    _seed_container(box, "hai-searxng")
    box["env"]["FAKE_CURL_EXIT"] = "7"
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _verbs(box) == ["stop hai-searxng", "run searxng", "curl", "rm searxng", "start hai-searxng"]
    assert _containers(box) == ["hai-searxng"]
    assert "searxng did not answer" in result.stdout and "hai-searxng is running again" in result.stdout

    # The next run tries again and, now that it answers, finishes the swap.
    box["env"]["FAKE_CURL_EXIT"] = "0"
    box["calls"].write_text("", encoding="utf-8")
    assert install(box).returncode == 0
    assert _verbs(box) == ["stop hai-searxng", "run searxng", "curl", "rm hai-searxng"]
    assert _containers(box) == ["searxng"]


def test_a_searxng_left_beside_its_replacement_is_removed_once_the_new_one_answers(box: dict):
    make_checkouts(box)
    assert install(box).returncode == 0
    _seed_container(box, "hai-searxng")
    box["calls"].write_text("", encoding="utf-8")
    assert install(box).returncode == 0
    assert _verbs(box) == ["curl", "rm hai-searxng"]
    assert _containers(box) == ["searxng"]


def _push_box(box: dict) -> Path:
    """A box that has run push before: the account, a token, the topic and ntfy's data."""
    make_checkouts(box)
    conf = box["home"] / ".config" / "pronis"
    (conf / "ntfy" / "data").mkdir(parents=True)
    (conf / "ntfy" / "data" / "auth.db").write_text("accounts", encoding="utf-8")
    (conf / "ntfy" / "owner.env").write_text("NTFY_PASSWORD=x\n", encoding="utf-8")
    (conf / "ntfy" / "topic").write_text("hai-0123456789ab\n", encoding="utf-8")
    (conf / "push.env").write_text("NTFY_TOKEN=tk_before\nNTFY_URL=http://127.0.0.1:18712\nNTFY_TOPIC=hai-0123456789ab\n",
                                   encoding="utf-8")
    (box["calls"].parent / "docker" / "owner").touch()
    return conf


def test_a_fresh_push_makes_ntfy_under_its_plain_name_only(box: dict):
    make_checkouts(box)
    result = install(box, "--push", "on")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ntfy" in _containers(box) and not [v for v in _verbs(box) if "hai-ntfy" in v]
    (run,) = [c for c in _docker_calls(box, "run") if "binwiederhier/ntfy" in c]
    assert "--name ntfy " in run and "--label ntfy.settings=" in run
    assert "tk_abc123xyz" in (box["home"] / ".config" / "pronis" / "push.env").read_text(encoding="utf-8")


def test_an_old_ntfy_keeps_its_data_and_token_and_is_removed_after_the_new_one_answers(box: dict):
    conf = _push_box(box)
    _seed_container(box, "hai-ntfy")
    result = install(box, "--push", "on")
    assert result.returncode == 0, result.stdout + result.stderr
    ntfy_calls = [v for v in _verbs(box) if "ntfy" in v]
    assert ntfy_calls[:4] == ["stop hai-ntfy", "run ntfy", "exec ntfy ntfy user list", "rm hai-ntfy"]
    assert all("hai-ntfy" not in v for v in ntfy_calls[4:]), ntfy_calls
    (run,) = [c for c in _docker_calls(box, "run") if "binwiederhier/ntfy" in c]
    assert f"-v {conf}/ntfy/data:/var/lib/ntfy" in run  # the same bind mount, never a new empty one
    assert "user add" not in box["calls"].read_text(encoding="utf-8")  # the account is in that data
    assert "token add" not in box["calls"].read_text(encoding="utf-8")
    assert (conf / "push.env").read_text(encoding="utf-8").startswith("NTFY_TOKEN=tk_before\n")
    assert [c for c in _containers(box) if "ntfy" in c] == ["ntfy"]

    box["calls"].write_text("", encoding="utf-8")
    assert install(box, "--push", "on").returncode == 0
    assert not [v for v in _verbs(box) if v.split()[0] in ("stop", "start", "rm", "run")]


def test_an_old_ntfy_whose_data_is_missing_is_not_renamed(box: dict):
    conf = _push_box(box)
    (conf / "ntfy" / "data" / "auth.db").unlink()
    _seed_container(box, "hai-ntfy")
    result = install(box, "--push", "on")
    assert result.returncode == 0, result.stdout + result.stderr
    assert [v for v in _verbs(box) if "ntfy" in v][:2] == ["stop hai-ntfy", "start hai-ntfy"]
    assert not [c for c in _docker_calls(box, "run") if "binwiederhier/ntfy" in c]
    assert [c for c in _containers(box) if "ntfy" in c] == ["hai-ntfy"]
    assert "ntfy/data is empty or missing" in result.stdout


def test_a_ntfy_that_does_not_answer_is_removed_and_the_old_one_serves_the_rest_of_the_run(box: dict):
    _push_box(box)
    _seed_container(box, "hai-ntfy")
    box["env"]["FAKE_NTFY_SILENT"] = "ntfy"
    result = install(box, "--push", "on")
    assert result.returncode == 0, result.stdout + result.stderr
    ntfy_calls = [v for v in _verbs(box) if "ntfy" in v]
    assert ntfy_calls[:4] == ["stop hai-ntfy", "run ntfy", "exec ntfy ntfy user list", "rm ntfy"]
    assert ntfy_calls[4] == "start hai-ntfy"
    assert all("exec ntfy " not in v for v in ntfy_calls[5:]) and any(v.startswith("exec hai-ntfy ntfy access") for v in ntfy_calls)
    assert [c for c in _containers(box) if "ntfy" in c] == ["hai-ntfy"]
    assert "ntfy did not answer" in result.stdout


def test_push_off_removes_ntfy_under_either_name(box: dict):
    make_checkouts(box)
    for name in ("ntfy", "hai-ntfy"):
        _seed_container(box, name)
        assert install(box, "--push", "off").returncode == 0
        assert [c for c in _containers(box) if "ntfy" in c] == []


@pytest.mark.parametrize("bad", ["https://a b", "https://x' ; touch pwned '", "ftp://x", "https://"])
def test_a_malformed_searxng_contact_is_refused(box: dict, bad: str):
    make_checkouts(box)
    box["env"]["PRONIS_SEARXNG_CONTACT_URL"] = bad
    result = install(box)
    assert result.returncode == 1
    assert "PRONIS_SEARXNG_CONTACT_URL must be one https:// or mailto: address" in result.stderr
    env_file = box["home"] / ".config" / "pronis" / "searxng" / "env"
    assert "SEARXNG_CONTACT_URL" not in env_file.read_text(encoding="utf-8")
    # The quote payload runs in install's cwd, ours; an empty `pwned` there leaked once (2026-11-17).
    assert not Path("pwned").exists()


def test_a_box_without_a_reachable_docker_warns_and_installs_on(box: dict):
    make_checkouts(box)
    box["env"]["FAKE_DOCKER_INFO"] = "1"
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "docker daemon is not reachable" in result.stdout
    assert not _docker_calls(box, "run")

    # No docker at all: the warning names both package managers.
    bare = f"{box['env']['PATH'].split(':')[0]}:/usr/bin:/bin"
    if shutil.which("docker", path=bare):
        pytest.skip("docker lives in /usr/bin here, so it cannot be left off PATH")
    box["env"]["PATH"] = bare
    (box["home"] / ".config").rename(box["home"] / "cfg-old")
    shutil.rmtree(box["calls"].parent / "docker")
    (box["calls"].parent / "bin" / "docker").unlink()
    missing = install(box)
    assert missing.returncode == 0, missing.stdout + missing.stderr
    assert "docker is missing" in missing.stdout
    assert "pacman -S docker" in missing.stdout and "apt install docker.io" in missing.stdout


def test_hai_money_gets_npm_ci_and_nothing_else_runs(box: dict):
    make_checkouts(box)
    add_addon_checkout(box, "money")
    # The owner turned money on: a state file keeps exactly its list.
    (box["home"] / ".config" / "pronis").mkdir(parents=True, exist_ok=True)
    (box["home"] / ".config" / "pronis" / "addons").write_text("money research hands\n", encoding="utf-8")
    (box["repos"] / "money" / "package-lock.json").write_text("{}", encoding="utf-8")
    (box["repos"] / "money" / "bin").mkdir(exist_ok=True)
    (box["repos"] / "money" / "bin" / "money_sync.py").write_text("", encoding="utf-8")  # the manifest's sync.script
    stub(Path(box["env"]["PATH"].split(":")[0]), "npm", f'echo "npm $* in $PWD" >> {box["calls"]}\nexit 0')
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    calls = box["calls"].read_text(encoding="utf-8")
    # install.sh renamed the checkout to its GitHub name (D.180) before running the hooks.
    assert f"npm ci --no-audit --no-fund in {box['repos'] / 'money'}" in calls
    # Installing never starts Actual or the classifier, and money is no uv repo.
    assert not [l for l in calls.splitlines() if "/money" in l and not l.startswith("npm ci")]


def test_a_rerun_keeps_messages_off_when_the_owner_switched_it_off(box: dict) -> None:
    """The stored answer (own, since the box's first setup) is no consent to switch Messages back on: every
    Run setup re-enabled it after the owner turned it off in the Marketplace (2026-12-08)."""
    make_checkouts(box)
    # Every python3 call logged: an enable that the test box refuses for its own reasons still shows here.
    real = shutil.which("python3")
    stub(Path(box["env"]["PATH"].split(":")[0]), "python3", f'echo "python3 $*" >> {box["calls"]}\nexec {real} "$@"')
    config = box["home"] / ".config" / "pronis"
    config.mkdir(parents=True, exist_ok=True)
    (config / "messages").write_text("own\n", encoding="utf-8")
    (config / "addons").write_text("hands research\n", encoding="utf-8")
    (config / "addons-addressed").write_text("messages\n", encoding="utf-8")
    catalogue = tomllib.loads((ROOT / "machine/addons/catalogue.toml").read_text(encoding="utf-8"))["addons"]
    seen = box["home"] / ".local" / "state" / "pronis" / "addons-seen"
    seen.parent.mkdir(parents=True, exist_ok=True)
    seen.write_text(" ".join(sorted(catalogue)) + "\n", encoding="utf-8")
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (config / "addons").read_text(encoding="utf-8").split() == ["hands", "research"]
    assert (config / "messages").read_text(encoding="utf-8") == "own\n"
    assert not [l for l in box["calls"].read_text(encoding="utf-8").splitlines() if "addons.py enable messages" in l]


def test_a_fresh_install_runs_the_default_on_addons_only_and_the_card_offers_the_marketplace(box: dict) -> None:
    """The real install, then the sync git_sync runs after it, on a home with no addons file."""
    make_checkouts(box)
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    addons = ROOT / "machine" / "addons" / "addons.py"
    state_file = box["home"] / ".config" / "pronis" / "addons"
    assert not state_file.exists(), "install.sh writes no choice the owner did not make"

    def run(script: Path, *args: str) -> dict:
        done = subprocess.run([sys.executable, str(script), *args], env=box["env"], capture_output=True, text=True)
        assert done.returncode == 0, done.stdout + done.stderr
        return json.loads(done.stdout)

    run(addons, "sync")
    rows = run(addons)["addons"]
    catalogue = tomllib.loads((ROOT / "machine/addons/catalogue.toml").read_text(encoding="utf-8"))["addons"]
    wanted = sorted(a for a, row in catalogue.items() if row["default"])
    assert wanted and len(wanted) < len(catalogue), "the catalogue has both default-on and default-off rows"
    assert sorted(r["id"] for r in rows if r["enabled"]) == wanted
    assert not state_file.exists(), "a sync stores nothing for a box that chose nothing"
    # The setup card: the companion and new-addon steps are short, and each offers every row.
    steps = {s["id"]: s for s in run(ROOT / "machine/install/setup_state.py")["steps"]}
    assert steps["addons"]["ok"] is False and sorted(o["id"] for o in steps["addons"]["options"]) == sorted(catalogue)
    assert steps["companions"]["ok"] is False and steps["companions"]["options"]


def test_units_installed_through_the_root_link_point_the_link_at_the_checkout(box, tmp_path):
    """The cockpit's install tab runs the script by the root link's path. A root read
    as that logical path would point the link at itself and every unit would fail."""
    via = tmp_path / "via-link"
    via.symlink_to(ROOT)
    # A unit wrote into the missing link before: a real directory sits where the link goes.
    (box["home"] / ".local" / "share" / "pronis" / "root" / "surface").mkdir(parents=True)
    done = subprocess.run(["sh", str(via / "machine" / "boot" / "install.sh")], env=box["env"],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    link = box["home"] / ".local" / "share" / "pronis" / "root"
    assert os.readlink(link) == str(ROOT)
    assert [p for p in link.parent.iterdir() if p.name.startswith("root.stale.")]
    unit = box["home"] / ".config" / "systemd" / "user" / "pronis-surface.service"
    assert os.readlink(unit) == str(ROOT / "machine" / "boot" / "units" / "pronis-surface.service")


def test_a_failing_addon_hook_is_named_at_the_end_and_runs_again_next_time(box: dict) -> None:
    make_checkouts(box)
    hook = box["repos"] / "research" / tomllib.loads(
        manifest_file(ROOT / "research").read_text(encoding="utf-8"))["install"]["script"]
    marker = box["home"] / "hook-ok"
    anneal = box["home"] / ".local/bin/anneal-memory"
    anneal.parent.mkdir(parents=True)
    anneal.write_text("#!/bin/sh\n")
    anneal.chmod(0o755)
    hook.write_text(f'#!/bin/sh\n[ -f {marker} ] || {{ echo "hook broke" >&2; exit 1; }}\n', encoding="utf-8")
    first = install(box)
    assert first.returncode == 0, first.stdout + first.stderr
    tail = first.stdout.split("install: not everything finished:")[1]
    # install.sh renamed the checkout to its GitHub name (D.180) before running the hooks.
    assert f"addon hook {box['repos'] / 'research' / hook.relative_to(box['repos'] / 'research')} failed" in tail
    assert "companion anneal-memory" not in tail
    marker.write_text("")
    second = install(box)
    assert second.returncode == 0, second.stdout + second.stderr
    assert "not everything finished" not in second.stdout


def test_an_outdated_companion_is_updated_without_asking_and_a_failed_update_is_named(box: dict, tmp_path: Path) -> None:
    make_checkouts(box)
    app = box["home"] / ".local/bin/olda"
    app.parent.mkdir(parents=True)
    app.write_text("#!/bin/sh\necho old\n")
    app.chmod(0o755)
    catalogue = tmp_path / "cat.json"
    catalogue.write_text(json.dumps([{
        "id": "olda", "label": "Olda", "why": "w", "version": "2", "detect": [".local/bin/olda"],
        "current": {"run": [".local/bin/olda"], "has": "new"},
        "release": [{"url": "https://github.com/none/olda.bin", "dest": ".local/bin/olda", "unpack": "file",
                     "sha256": "0" * 64}]}]), encoding="utf-8")
    box["env"].update(PRONIS_COMPANIONS_CATALOGUE=str(catalogue), PRONIS_COMPANIONS_MIRROR="http://127.0.0.1:9",
                      PRONIS_COMPANIONS_NO_SYSTEMD="1")
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Install these updates now?" not in result.stdout
    assert "Olda -> 2" in result.stdout
    assert "a companion update failed" in result.stdout.split("install: not everything finished:")[1]


def test_the_install_names_the_one_obsidian_vault_holding_agents_md(box: dict) -> None:
    make_checkouts(box)
    notes = box["home"] / "Notes"
    notes.mkdir()
    (notes / "AGENTS.md").write_text("rules\n")
    reg = box["home"] / ".config/obsidian/obsidian.json"
    reg.parent.mkdir(parents=True)
    reg.write_text(json.dumps({"vaults": {"a1": {"path": str(notes), "ts": 1}}}))
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (box["home"] / ".config/pronis/vaults.toml").read_text() == f'private = "{notes}"\n'
    assert f"vault: {notes}, the Obsidian vault holding an AGENTS.md" in result.stdout



def test_run_setup_never_pulls_its_own_checkout(tmp_path):
    """Updating the code is the setup card's Update, apart from Run setup (D.192): the
    installer runs the copy on disk and leaves a newer one on the server to Update."""
    def git(cwd, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       cwd=cwd, check=True, capture_output=True)

    seed = tmp_path / "seed"
    for rel in ("machine/install/install.sh", "machine/boot/journal-tee.sh", "NAME"):
        (seed / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, seed / rel)
    git(seed, "init", "-q", "-b", "main")
    git(seed, "add", ".")
    git(seed, "commit", "-q", "-m", "old installer")
    git(tmp_path, "clone", "-q", "--bare", str(seed), str(tmp_path / "server.git"))
    box = tmp_path / "box"
    git(tmp_path, "clone", "-q", str(tmp_path / "server.git"), str(box))
    (seed / "machine/install/install.sh").write_text('#!/bin/sh\necho "new installer"\n')
    git(seed, "commit", "-q", "-am", "new installer")
    git(seed, "push", "-q", str(tmp_path / "server.git"), "main")

    env = {k: v for k, v in os.environ.items() if k not in ("PRONIS_REPOS", "PRONIS_REPOS")}
    env["HOME"] = str(tmp_path / "home")
    done = subprocess.run(["sh", str(box / "machine/install/install.sh"), "--trust", "observer"],
                          env=env, capture_output=True, text=True, timeout=60)
    # This trimmed tree cannot finish a real install; what matters is that it never pulled.
    assert "new installer" not in done.stdout + done.stderr
    assert "old installer" in subprocess.run(["git", "log", "-1", "--format=%s"], cwd=box, capture_output=True,
                                              text=True).stdout


def test_the_folder_move_runs_after_the_checkouts_are_renamed() -> None:
    """The moved units name `%h/.local/share/pronis/root/engine` and the like, which exist only once rename_folders ran."""
    text = INSTALL.read_text(encoding="utf-8")
    renamed, moved = text.index("install/rename_folders.py $REPOS"), text.index("install/migrate_pronis.py", text.index("install/rename_folders.py $REPOS"))
    bridge = text.index("install/migrate_pronis.py\" --bridge")
    assert bridge < text.index("box_folders\n", bridge) < renamed  # before anything is written under `pronis`
    assert renamed < moved < text.index("exec 9>&-")
    assert text[moved:].split("\n", 2)[1].startswith("box_folders; push_resolve")


def test_a_write_before_the_folder_move_on_a_hai_only_box_ends_up_under_pronis(box: dict) -> None:
    """The box still has only `hai`: the keys written before the move land there, the move carries them, and no
    second real folder is made (migrate_pronis refuses a pair)."""
    make_checkouts(box)
    box["env"]["FAKE_UNIT_ACTIVE"] = "3"  # no unit is running, so the move may stop none
    old = box["home"] / ".config" / "hai"
    old.mkdir(parents=True)
    (old / "mine").write_text("keep\n", encoding="utf-8")
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    new = box["home"] / ".config" / "pronis"
    assert new.is_dir() and not new.is_symlink()
    assert old.is_symlink() and os.readlink(old) == "pronis"
    assert (new / "mine").read_text(encoding="utf-8") == "keep\n"
    assert (new / "tokens").is_dir() and (new / "messages").is_file()  # written before the move, carried by it


def test_a_profile_link_to_the_checkouts_old_name_is_repointed_without_a_backup(box: dict) -> None:
    """An installed box links `$REPOS/hai-surface/...`; the checkout is now `surface` with a link at the old name."""
    make_checkouts(box)
    (box["repos"] / "surface" / "omp-door-models.yml").write_text("providers: {}\n", encoding="utf-8")
    (box["repos"] / "hai-surface").symlink_to("surface")
    profile = box["home"] / ".omp" / "profiles" / "door" / "agent" / "models.yml"
    profile.parent.mkdir(parents=True)
    profile.symlink_to(box["repos"] / "hai-surface" / "omp-door-models.yml")
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert os.readlink(profile) == str(box["repos"] / "surface" / "omp-door-models.yml")
    assert not profile.with_name("models.yml.bak").exists() and "is not a link to" not in result.stdout
    again = install(box)
    assert "models.yml links to the template — unchanged" in again.stdout


def test_a_profile_link_to_another_file_is_still_kept_as_a_backup(box: dict) -> None:
    make_checkouts(box)
    (box["repos"] / "surface" / "omp-door-models.yml").write_text("providers: {}\n", encoding="utf-8")
    elsewhere = box["home"] / "mine.yml"
    elsewhere.write_text("providers: {mine: {}}\n", encoding="utf-8")
    profile = box["home"] / ".omp" / "profiles" / "door" / "agent" / "models.yml"
    profile.parent.mkdir(parents=True)
    profile.symlink_to(elsewhere)
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "is not a link to" in result.stdout
    assert os.readlink(profile.with_name("models.yml.bak")) == str(elsewhere)
    assert profile.resolve() == (box["repos"] / "surface" / "omp-door-models.yml").resolve()


def test_an_addon_apply_that_cannot_stop_a_unit_is_noted_and_the_rest_of_the_install_runs(box: dict) -> None:
    """addons.py apply exits 1 on a unit it could not stop or start; stopping there leaves the box half converted."""
    make_checkouts(box)
    real = shutil.which("python3")
    stub(Path(box["env"]["PATH"].split(":")[0]), "python3",
         f'case "$*" in *"addons.py apply") echo "a unit could not be stopped" >&2; exit 1 ;; esac\nexec {real} "$@"')
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "an addon's units were not all stopped or started" in result.stdout
    assert "rename_runtime.py --box" in result.stdout or "pronis" in result.stdout
    assert result.stdout.index("addons.py apply") < result.stdout.index("rename_runtime.py --box") < result.stdout.rindex("not everything finished")


def test_the_pinned_openjarvis_home_moves_to_the_pronis_file_name_and_a_changed_old_file_stays(box: dict) -> None:
    make_checkouts(box)
    conf = box["home"] / ".config" / "environment.d"
    conf.mkdir(parents=True)
    old = conf / "50-hai-openjarvis.conf"
    old.write_text(f"OPENJARVIS_HOME={box['home']}/.openjarvis\n", encoding="utf-8")
    result = install(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert (conf / "50-pronis-openjarvis.conf").read_text(encoding="utf-8") == f"OPENJARVIS_HOME={box['home']}/.openjarvis\n"
    assert not old.exists()
    old.write_text("OPENJARVIS_HOME=/somewhere/else\n", encoding="utf-8")  # the owner's own value is never ours to delete
    assert install(box).returncode == 0 and old.exists()


def test_the_old_wakealarm_rule_goes_only_when_the_new_one_is_installed_and_the_same(box: dict, tmp_path: Path) -> None:
    make_checkouts(box)
    rules = tmp_path / "rules.d"
    rules.mkdir()
    box["env"]["PRONIS_UDEV_RULES_DIR"] = str(rules)
    shipped = (Path(__file__).parent / "90-pronis-wakealarm.rules").read_text(encoding="utf-8")
    assert [l for l in shipped.splitlines() if l and not l.startswith("#")], "the shipped rule has no rule line"
    old = rules / "90-hai-wakealarm.rules"
    old.write_text("# old header\n" + "".join(l + "\n" for l in shipped.splitlines() if not l.startswith("#")), encoding="utf-8")
    assert install(box).returncode == 0 and old.exists(), "removed before the new name was installed"
    (rules / "90-pronis-wakealarm.rules").write_text(shipped, encoding="utf-8")
    result = install(box)
    assert result.returncode == 0 and not old.exists() and "removed" in result.stdout
    old.write_text("ACTION==\"add\", SUBSYSTEM==\"rtc\", MODE=\"0666\"\n", encoding="utf-8")  # a different rule is kept
    assert install(box).returncode == 0 and old.exists()
