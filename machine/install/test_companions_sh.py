"""companions.sh against a local file server and a fake release; HOME is a temp dir."""

import hashlib
import http.server
import json
import os
import subprocess
import sys
import threading
import zipfile
from functools import partial
from pathlib import Path

import pytest

import companions

SH = Path(__file__).with_name("companions.sh")
GH = "https://github.com"


@pytest.fixture
def box(tmp_path):
    """(env, home, catalogue-writer): a served fake release and a HOME to install into."""
    www = tmp_path / "www"
    www.mkdir()
    with zipfile.ZipFile(www / "aw.zip", "w") as z:
        z.writestr("activitywatch/aw-qt", "#!/bin/sh\n")
    (www / "obs.AppImage").write_bytes(b"appimage")
    (www / "anneal_memory-9-py3-none-any.whl").write_bytes(b"wheel")
    good = hashlib.sha256((www / "aw.zip").read_bytes()).hexdigest()
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            with open(tmp_path / "auth.log", "a") as f:
                f.write(f"{self.path} {self.headers.get('Authorization', '-')}\n")
            super().do_GET()

    handler = partial(Quiet, directory=str(www))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = tmp_path / "home"
    home.mkdir()

    def catalogue(sha=good):
        rows = [
            {"id": "activitywatch", "label": "AW", "why": "w", "version": "1", "detect": ["activitywatch/aw-qt"],
             "release": [{"url": f"{GH}/aw.zip", "sha256": sha, "dest": ".", "unpack": "zip"}]},
            {"id": "obsidian", "label": "Obs", "why": "w", "version": "1", "detect": [".local/bin/Obsidian.AppImage"],
             "release": [{"url": f"{GH}/obs.AppImage", "dest": ".local/bin/Obsidian.AppImage", "unpack": "file",
                          "sha256": hashlib.sha256(b"appimage").hexdigest()}]},
            {"id": "tailscale", "label": "TS", "why": "w", "version": "1", "detect": ["which:no-such-cmd-xyz"],
             "command": "sudo touch SUDO_RAN\necho second"},
            {"id": "anneal", "label": "AN", "why": "w", "version": "9", "detect": [".local/bin/anneal-memory"],
             "release": [{"url": f"{GH}/anneal_memory-9-py3-none-any.whl", "unpack": "file",
                          "dest": ".local/share/pronis/wheels/anneal_memory-9-py3-none-any.whl",
                          "sha256": hashlib.sha256(b"wheel").hexdigest()}]},
            {"id": "polybar", "label": "PB", "why": "w", "version": "1", "detect": [".config/polybar/config.ini"],
             "command": "sudo touch SUDO_RAN"},
        ]
        cat = tmp_path / "cat.json"
        cat.write_text(json.dumps(rows))
        return cat

    env = {**os.environ, "HOME": str(home), "PRONIS_PYTHON": sys.executable,
           "PRONIS_COMPANIONS_MIRROR": f"http://127.0.0.1:{srv.server_address[1]}",
           "PRONIS_COMPANIONS_NO_SYSTEMD": "1"}
    # A box that sets these (Omarchy does) would point the lock and app dirs outside the fake HOME.
    for var in ("XDG_STATE_HOME", "XDG_DATA_HOME"):
        env.pop(var, None)
    env["PRONIS_COMPANIONS_CATALOGUE"] = str(catalogue())
    yield env, home, lambda sha: env.update(PRONIS_COMPANIONS_CATALOGUE=str(catalogue(sha)))
    srv.shutdown()


def run(env, *args):
    return subprocess.run(["bash", str(SH), *args], env=env, capture_output=True, text=True, cwd=env["HOME"])


def tick(env, ids):
    subprocess.run([sys.executable, str(SH.with_name("companions.py")), "choose", ids], env=env, check=True,
                   capture_output=True)


def tree(home):
    return sorted(str(p.relative_to(home)) for p in home.rglob("*") if ".cache" not in p.parts)


def test_install_then_rerun_changes_nothing(box):
    env, home, _ = box
    tick(env, "activitywatch,obsidian")
    r = run(env)
    assert r.returncode == 0, r.stderr
    assert (home / "activitywatch/aw-qt").is_file()
    assert os.access(home / ".local/bin/Obsidian.AppImage", os.X_OK)
    assert (home / ".local/share/applications/obsidian.desktop").is_file()
    before = tree(home)
    r = run(env)
    assert r.returncode == 0 and r.stdout.count("already installed") == 2
    assert tree(home) == before


def test_wrong_checksum_stops_that_app(box):
    env, home, bad_sha = box
    bad_sha("0" * 64)
    tick(env, "activitywatch,obsidian")
    r = run(env)
    assert r.returncode != 0 and "sha256" in r.stderr
    assert not (home / "activitywatch").exists()
    assert not (home / ".config/activitywatch").exists()
    assert (home / ".local/bin/Obsidian.AppImage").is_file()  # the other app still ran


def test_sudo_app_prints_and_runs_nothing(box):
    env, home, _ = box
    tick(env, "tailscale")
    r = run(env)
    assert r.returncode == 0
    assert "TS needs sudo; run it yourself in a terminal:" in r.stdout
    assert "sudo touch SUDO_RAN" in r.stdout and "echo second" in r.stdout
    assert not (home / "SUDO_RAN").exists()


def test_sudo_app_still_gets_its_sudo_free_step(box):
    env, home, _ = box
    tick(env, "polybar")
    r = run(env)
    assert r.returncode == 0, r.stderr
    assert "PB needs sudo" in r.stdout and not (home / "SUDO_RAN").exists()
    conf = home / ".config/polybar"
    assert (conf / "config.ini").resolve() == SH.with_name("polybar").joinpath("config.ini").resolve()
    assert (conf / "scripts/gpu.sh").is_file() and (conf / "scripts/watts.sh").is_file()
    assert "Exec=polybar" in (home / ".config/autostart/polybar.desktop").read_text()
    before = tree(home)
    assert "already installed" in run(env).stdout
    assert tree(home) == before


def test_anneal_wheel_goes_to_uv_tool_install(box, tmp_path):
    env, home, _ = box
    fake = tmp_path / "bin"
    fake.mkdir()
    # Stands in for `uv tool install`: records the call and drops the entry point it would.
    (fake / "uv").write_text('#!/bin/sh\necho "$@" >"$HOME/uv-args"\nmkdir -p "$HOME/.local/bin"\n'
                             'touch "$HOME/.local/bin/anneal-memory"\n')
    (fake / "uv").chmod(0o755)
    env["PATH"] = f"{fake}:{env['PATH']}"
    tick(env, "anneal")
    r = run(env)
    assert r.returncode == 0, r.stderr
    whl = home / ".local/share/pronis/wheels/anneal_memory-9-py3-none-any.whl"
    assert whl.read_bytes() == b"wheel"
    assert (home / "uv-args").read_text().split() == ["tool", "install", "--quiet", "--force", str(whl)]
    assert "already installed" in run(env).stdout



def test_anneal_wheel_also_replaces_the_copy_inside_levains_venv(box, tmp_path):
    # levain's hooks run under its venv's python and fall back to `python -m anneal_memory`,
    # its bundled 0.9.9, which opens a 4.x store without refusing it.
    env, home, _ = box
    venv_py = home / ".local/share/pipx/venvs/levain/bin/python"
    venv_py.parent.mkdir(parents=True)
    venv_py.touch()
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "uv").write_text('#!/bin/sh\necho "$@" >>"$HOME/uv-args"\nmkdir -p "$HOME/.local/bin"\n'
                             'touch "$HOME/.local/bin/anneal-memory"\n')
    (fake / "uv").chmod(0o755)
    env["PATH"] = f"{fake}:{env['PATH']}"
    tick(env, "anneal")
    r = run(env)
    assert r.returncode == 0, r.stderr
    whl = home / ".local/share/pronis/wheels/anneal_memory-9-py3-none-any.whl"
    calls = [line.split() for line in (home / "uv-args").read_text().splitlines()]
    assert calls == [["tool", "install", "--quiet", "--force", str(whl)],
                     ["pip", "install", "--quiet", "--no-deps", "--python", str(venv_py), str(whl)]]

@pytest.mark.parametrize("checkout", ["voice"])
def test_voice_syncs_its_own_environment_only_when_ticked(box, tmp_path, checkout):
    env, home, _ = box
    repos = tmp_path / "repos"
    (repos / checkout).mkdir(parents=True)
    (repos / checkout / "pyproject.toml").write_text("")
    (home / ".local/share/pronis").mkdir(parents=True)
    (home / ".local/share/pronis/root").symlink_to(repos)
    voice = {"id": "voice", "label": "Voice", "why": "w", "version": "1.7 GB",
             "detect": next(r for r in json.loads(json.dumps(companions.TABLE)) if r["id"] == "voice")["detect"]}
    cat = tmp_path / "voice.json"
    cat.write_text(json.dumps([voice]))
    fake = tmp_path / "bin"
    fake.mkdir()
    # Stands in for `uv sync`: records where and how it ran, and leaves the interpreter detect looks for.
    (fake / "uv").write_text('#!/bin/sh\necho "$PWD $UV_PROJECT_ENVIRONMENT $*" >"$HOME/uv-args"\n'
                             'mkdir -p "$UV_PROJECT_ENVIRONMENT/bin" && touch "$UV_PROJECT_ENVIRONMENT/bin/python"\n')
    (fake / "uv").chmod(0o755)
    env.update(PATH=f"{fake}:{env['PATH']}", PRONIS_REPOS=str(repos), PRONIS_COMPANIONS_CATALOGUE=str(cat))

    assert "nothing ticked" in run(env).stdout
    assert not (home / "uv-args").exists()

    tick(env, "voice")
    r = run(env)
    assert r.returncode == 0, r.stderr
    assert (home / "uv-args").read_text().split() == [
        str(repos / checkout), ".venv-live", "sync", "--locked", "--inexact", "--quiet",
        "--python", "3.12", "--group", "live", "--group", "stt"]
    assert "already installed" in run(env).stdout


def test_sudo_app_keeps_an_existing_bar(box):
    env, home, _ = box
    (home / ".config/polybar/scripts").mkdir(parents=True)
    tick(env, "polybar")
    assert run(env).returncode == 0
    assert (home / ".config/polybar/scripts").is_dir() and not (home / ".config/polybar/scripts").is_symlink()
    assert (home / ".config/polybar/config.ini").is_symlink()


def test_dry_run_writes_nothing(box):
    env, home, _ = box
    tick(env, "activitywatch,obsidian,tailscale,polybar")
    before = tree(home)
    r = run(env, "--dry-run")
    assert r.returncode == 0 and "would download" in r.stdout
    assert tree(home) == before


def test_autostart_toml_written_or_preserved(box):
    env, home, _ = box
    tick(env, "activitywatch")
    assert run(env).returncode == 0
    toml = home / ".config/activitywatch/aw-qt/aw-qt.toml"
    assert 'autostart_modules = ["aw-server-rust", "aw-awatcher"]' in toml.read_text()

    # Existing file with the key: left byte for byte. Existing without: key added, rest kept.
    import shutil
    shutil.rmtree(home / "activitywatch")
    toml.write_text('[aw-qt]\nautostart_modules = ["mine"]\n[other]\nx = 1\n')
    assert run(env).returncode == 0
    assert toml.read_text() == '[aw-qt]\nautostart_modules = ["mine"]\n[other]\nx = 1\n'

    shutil.rmtree(home / "activitywatch")
    toml.write_text("[aw-qt]\n#autostart_modules = []\n[other]\nx = 1\n")
    assert run(env).returncode == 0
    text = toml.read_text()
    assert 'autostart_modules = ["aw-server-rust", "aw-awatcher"]' in text and "x = 1" in text


def test_update_reinstalls_an_outdated_app_only(box, tmp_path):
    env, home, _ = box
    cat = json.loads(Path(env["PRONIS_COMPANIONS_CATALOGUE"]).read_text())
    cat[0]["current"] = {"run": ["activitywatch/aw-qt"], "has": "new"}
    (tmp_path / "cat2.json").write_text(json.dumps(cat))
    env["PRONIS_COMPANIONS_CATALOGUE"] = str(tmp_path / "cat2.json")
    (home / "activitywatch").mkdir()
    old = home / "activitywatch/aw-qt"
    old.write_text("#!/bin/sh\necho old\n")
    old.chmod(0o755)
    r = run(env)
    assert r.returncode == 0 and "nothing ticked" in r.stdout and "echo old" in old.read_text()
    r = run(env, "--update")
    assert r.returncode == 0, r.stderr
    assert "installed" in r.stdout and old.read_text() == "#!/bin/sh\n"  # the served release


def _outdated_aw(env, home, tmp_path):
    cat = json.loads(Path(env["PRONIS_COMPANIONS_CATALOGUE"]).read_text())
    cat[0]["current"] = {"run": ["activitywatch/aw-qt"], "has": "new"}
    (tmp_path / "cat2.json").write_text(json.dumps(cat))
    env["PRONIS_COMPANIONS_CATALOGUE"] = str(tmp_path / "cat2.json")
    (home / "activitywatch").mkdir()
    old = home / "activitywatch/aw-qt"
    old.write_text("#!/bin/sh\necho old\n")
    old.chmod(0o755)
    return old


def test_only_installs_that_app_and_leaves_the_other_ticked_one(box):
    env, home, _ = box
    tick(env, "activitywatch,obsidian")
    r = run(env, "--only", "obsidian")
    assert r.returncode == 0, r.stderr
    assert (home / ".local/bin/Obsidian.AppImage").is_file()
    assert not (home / "activitywatch").exists()


@pytest.mark.parametrize("arg", ["-x", "../etc", "", "AW"])
def test_only_refuses_a_flag_or_path_id(box, arg):
    env, home, _ = box
    tick(env, "activitywatch")
    r = run(env, "--only", arg)
    assert r.returncode == 2 and not (home / "activitywatch").exists()
    assert run(env, "--only").returncode == 2


def test_update_only_reinstalls_the_outdated_app_and_nothing_else(box, tmp_path):
    env, home, _ = box
    old = _outdated_aw(env, home, tmp_path)
    tick(env, "obsidian")
    r = run(env, "--update", "--only", "activitywatch")
    assert r.returncode == 0, r.stderr
    assert old.read_text() == "#!/bin/sh\n"  # the served release
    assert not (home / ".local/bin/Obsidian.AppImage").exists()


def test_progress_file_passes_download_verify_unpack_done(box, tmp_path):
    env, home, _ = box
    tick(env, "activitywatch")
    prog = tmp_path / "progress"
    # Wrappers snapshot the progress file as each phase's tool starts, so no timing is involved.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    seen = tmp_path / "seen"
    for tool in ("sha256sum", "unzip"):
        w = bindir / tool
        real = subprocess.run(["which", tool], capture_output=True, text=True).stdout.strip()
        w.write_text(f"#!/bin/sh\ncat '{prog}' >> '{seen}'\nexec {real} \"$@\"\n")
        w.chmod(0o755)
    env.update(PRONIS_COMPANIONS_PROGRESS=str(prog), PATH=f"{bindir}:{env['PATH']}")
    r = run(env, "--only", "activitywatch")
    assert r.returncode == 0, r.stderr
    rows = [l.split("\t") for l in seen.read_text().splitlines()] + [prog.read_text().rstrip("\n").split("\t")]
    assert [x[:2] for x in rows] == [["activitywatch", "verify"], ["activitywatch", "unpack"], ["activitywatch", "done"]]
    assert all(len(x) == 4 and x[2] == x[3] == "" for x in rows)
    assert not prog.with_name("progress.tmp").exists()


def test_progress_download_phase_carries_file_and_total(box, tmp_path):
    env, home, _ = box
    tick(env, "activitywatch")
    prog = tmp_path / "progress"
    # A curl stand-in reads the progress file before the real download starts.
    bindir = tmp_path / "bin"
    bindir.mkdir()
    real = subprocess.run(["which", "curl"], capture_output=True, text=True).stdout.strip()
    w = bindir / "curl"
    w.write_text(f"#!/bin/sh\ncase \"$*\" in *-sIL*) ;; *) cat '{prog}' >> '{tmp_path}/dl' ;; esac\nexec {real} \"$@\"\n")
    w.chmod(0o755)
    env.update(PRONIS_COMPANIONS_PROGRESS=str(prog), PATH=f"{bindir}:{env['PATH']}")
    assert run(env, "--only", "activitywatch").returncode == 0
    row = (tmp_path / "dl").read_text().rstrip("\n").split("\t")
    size = (tmp_path / "www/aw.zip").stat().st_size
    assert row[:2] == ["activitywatch", "download"] and row[2].endswith("/activitywatch-1") and row[3] == str(size)


def test_missing_unzip_stops_that_app_before_download(box, tmp_path):
    env, home, _ = box
    bin_dir = tmp_path / "bin"  # every tool on PATH except unzip
    bin_dir.mkdir()
    for d in os.environ["PATH"].split(os.pathsep):
        for p in Path(d).glob("*") if Path(d).is_dir() else []:
            if p.name != "unzip" and not os.path.lexists(bin_dir / p.name):
                (bin_dir / p.name).symlink_to(p)
    env["PATH"] = str(bin_dir)
    tick(env, "activitywatch,obsidian")
    r = run(env)
    assert r.returncode != 0 and "unzip is missing" in r.stderr
    assert not (home / "activitywatch").exists()
    assert not list((home / ".cache/pronis/companions").rglob("activitywatch-*"))  # nothing downloaded
    assert (home / ".local/bin/Obsidian.AppImage").is_file()  # the other app still ran


def _openjarvis_catalogue(tmp_path, env, fork_sha, up_sha):
    """The two real OpenJarvis rows with their pins swapped for a fake release's, URLs untouched."""
    import companions
    rows = [dict(r) for r in companions.TABLE if r["id"].startswith("openjarvis")]
    assert [r["id"] for r in rows] == ["openjarvis", "openjarvis-upstream"]
    for r, sha in zip(rows, (fork_sha, up_sha)):
        r["release"] = [{**r["release"][0], "sha256": sha}]
    cat = tmp_path / "oj.json"
    cat.write_text(json.dumps(rows))
    env.update(PRONIS_COMPANIONS_CATALOGUE=str(cat), PRONIS_GIT_BASE=env["PRONIS_COMPANIONS_MIRROR"] + "/org")
    return rows


def _serve_openjarvis(tmp_path, rows):
    www = tmp_path / "www"
    for r, body in zip(rows, (b"fork-build", b"upstream-build")):
        url = r["release"][0]["url"].replace("{git_base}", "/org").removeprefix(GH)
        (www / url.lstrip("/")).parent.mkdir(parents=True, exist_ok=True)
        (www / url.lstrip("/")).write_bytes(body)


@pytest.mark.parametrize("pick,body,dest", [("openjarvis", b"fork-build", "OpenJarvis.AppImage"),
                                            ("openjarvis-upstream", b"upstream-build", "OpenJarvis-upstream.AppImage")])
def test_openjarvis_rows_install_from_a_fake_release(box, tmp_path, pick, body, dest):
    env, home, _ = box
    rows = _openjarvis_catalogue(tmp_path, env, hashlib.sha256(b"fork-build").hexdigest(),
                                 hashlib.sha256(b"upstream-build").hexdigest())
    _serve_openjarvis(tmp_path, rows)
    tick(env, pick)
    r = run(env)
    assert r.returncode == 0, r.stderr
    app = home / f".local/bin/{dest}"
    assert app.read_bytes() == body and os.access(app, os.X_OK)


def test_the_fork_download_carries_the_stored_git_login_and_none_without_one(box, tmp_path):
    """The fork's release sits in a private repo: curl gets git's stored login for that server, on stdin."""
    import base64
    env, home, _ = box
    rows = _openjarvis_catalogue(tmp_path, env, hashlib.sha256(b"fork-build").hexdigest(),
                                 hashlib.sha256(b"upstream-build").hexdigest())
    _serve_openjarvis(tmp_path, rows)
    (home / ".gitconfig").write_text('[credential]\n\thelper = "!f() { echo username=u; echo password=p:w; }; f"\n')
    tick(env, "openjarvis")
    assert run(env).returncode == 0
    want = "Basic " + base64.b64encode(b"u:p:w").decode()
    sent = [line.split(" ", 1)[1] for line in (tmp_path / "auth.log").read_text().splitlines() if "EvolveJarvis" in line]
    assert sent and all(h == want for h in sent), sent
    (home / ".gitconfig").unlink()
    (home / ".local/bin/OpenJarvis.AppImage").unlink()
    (tmp_path / "auth.log").unlink()
    assert run(env).returncode == 0
    assert all(line.split(" ", 1)[1] == "-" for line in (tmp_path / "auth.log").read_text().splitlines())


def test_openjarvis_changed_byte_is_refused(box, tmp_path):
    env, home, _ = box
    rows = _openjarvis_catalogue(tmp_path, env, hashlib.sha256(b"fork-build").hexdigest(),
                                 hashlib.sha256(b"upstream-build").hexdigest())
    _serve_openjarvis(tmp_path, rows)
    (tmp_path / "www/org/EvolveJarvis/releases/download/desktop-hai-v1.0.5-hai.1"
     / "OpenJarvis_1.0.5-hai.1_amd64.AppImage").write_bytes(b"fork-buile")
    tick(env, "openjarvis")
    r = run(env)
    assert r.returncode != 0 and "sha256" in r.stderr
    assert not (home / ".local/bin/OpenJarvis.AppImage").exists()


def test_openjarvis_without_a_git_base_is_left_for_hand_install(box, tmp_path):
    env, home, _ = box
    _openjarvis_catalogue(tmp_path, env, "0" * 64, "0" * 64)
    env.pop("PRONIS_GIT_BASE")
    env["GIT_DIR"] = str(tmp_path / "no-repo")  # the checkout has no remote here
    tick(env, "openjarvis")
    r = run(env)
    assert not (home / ".local/bin/OpenJarvis.AppImage").exists()
    assert "no git base" in r.stdout + r.stderr


def _hold(lock):
    """A flock holder on `lock`, like git_sync's heal or the gateway's Marketplace run."""
    import fcntl
    lock.parent.mkdir(parents=True, exist_ok=True)
    held = open(lock, "w")
    fcntl.flock(held, fcntl.LOCK_EX)
    return held


def test_a_run_waits_for_whoever_holds_the_lock_then_installs(box):
    env, home, _ = box
    tick(env, "obsidian")
    held = _hold(home / ".local/state/pronis/companions.lock")
    proc = subprocess.Popen(["bash", str(SH)], env=env, cwd=home, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    with pytest.raises(subprocess.TimeoutExpired):
        proc.wait(timeout=1.5)
    assert not (home / ".local/bin/Obsidian.AppImage").exists(), "nothing installs while the lock is held"
    held.close()
    out, err = proc.communicate(timeout=30)
    assert proc.returncode == 0, err
    assert (home / ".local/bin/Obsidian.AppImage").is_file()


def test_a_run_whose_parent_holds_the_lock_does_not_wait_on_it(box):
    env, home, _ = box
    tick(env, "obsidian")
    held = _hold(home / ".local/state/pronis/companions.lock")
    r = subprocess.run(["bash", str(SH)], env={**env, "PRONIS_COMPANIONS_LOCK_HELD": "1"}, cwd=home,
                       capture_output=True, text=True, timeout=30)
    held.close()
    assert r.returncode == 0, r.stderr
    assert (home / ".local/bin/Obsidian.AppImage").is_file()


def test_thunderbird_tar_xz_unpacks_under_local_with_its_command_and_menu_entry(box, tmp_path):
    import io
    import tarfile
    env, home, _ = box
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as t:
        data = b"#!/bin/sh\n"
        info = tarfile.TarInfo("thunderbird/thunderbird")
        info.size, info.mode = len(data), 0o755
        t.addfile(info, io.BytesIO(data))
    (tmp_path / "www/tb.tar.xz").write_bytes(buf.getvalue())
    row = {"id": "thunderbird", "label": "TB", "why": "w", "version": "1", "detect": [".local/thunderbird/thunderbird"],
           "release": [{"url": f"{GH}/tb.tar.xz", "dest": ".local", "unpack": "tar",
                        "sha256": hashlib.sha256(buf.getvalue()).hexdigest()}]}
    cat = tmp_path / "tb.json"
    cat.write_text(json.dumps([row]))
    env["PRONIS_COMPANIONS_CATALOGUE"] = str(cat)
    tick(env, "thunderbird")
    r = run(env)
    assert r.returncode == 0, r.stderr
    assert (home / ".local/thunderbird/thunderbird").is_file()
    assert (home / ".local/bin/thunderbird").resolve() == (home / ".local/thunderbird/thunderbird").resolve()
    assert "x-scheme-handler/mailto" in (home / ".local/share/applications/thunderbird.desktop").read_text()


def test_update_lists_and_reinstalls_anneal_when_the_binary_reports_1_0_1(box, tmp_path):
    env, home, _ = box
    cat = json.loads(Path(env["PRONIS_COMPANIONS_CATALOGUE"]).read_text())
    anneal = next(r for r in cat if r["id"] == "anneal")
    anneal["current"] = {"run": [".local/bin/anneal-memory", "--version"], "has": "9"}
    (tmp_path / "cat3.json").write_text(json.dumps(cat))
    env["PRONIS_COMPANIONS_CATALOGUE"] = str(tmp_path / "cat3.json")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "uv").write_text('#!/bin/sh\necho "$@" >"$HOME/uv-args"\n')
    (fake / "uv").chmod(0o755)
    env["PATH"] = f"{fake}:{env['PATH']}"
    old = home / ".local/bin/anneal-memory"
    old.parent.mkdir(parents=True)
    old.write_text("#!/bin/sh\necho 'anneal-memory 1.0.1'\n")
    old.chmod(0o755)
    listed = subprocess.run([sys.executable, str(SH.with_name("companions.py")), "outdated"], capture_output=True,
                            text=True, env=env).stdout
    assert listed.startswith("anneal\tAN\t9"), listed
    r = run(env, "--update", "--only", "anneal")
    assert r.returncode == 0, r.stderr
    whl = home / ".local/share/pronis/wheels/anneal_memory-9-py3-none-any.whl"
    assert (home / "uv-args").read_text().split() == ["tool", "install", "--quiet", "--force", str(whl)]
