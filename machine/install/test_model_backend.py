"""model-backend.sh: the paths come from the unit, and nothing downloads twice.

Driven against the real script with `curl` and `tar` stubbed on PATH — the same
shape as test_install.py, so no test ever reaches the network or writes 656 MB.
"""

from __future__ import annotations

import fcntl
import functools
import hashlib
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "machine" / "install" / "model-backend.sh"

ASSET_BYTES = 16_746_939
MODEL_BYTES = 639_446_688
EMBED_BYTES = 146_146_432


@functools.cache
def zeros_sha(n: int) -> str:
    """sha256 of n zero bytes — what the stubbed curl writes."""
    h, chunk = hashlib.sha256(), bytes(1 << 20)
    for _ in range(n // len(chunk)):
        h.update(chunk)
    h.update(bytes(n % len(chunk)))
    return h.hexdigest()


def stub(bin_dir: Path, name: str, body: str) -> None:
    path = bin_dir / name
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def box(tmp_path: Path) -> dict:
    """A fake box: its own home, its own unit, and a curl that never leaves it."""
    home = tmp_path / "home"
    (home / "Documents").mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    calls = tmp_path / "calls.log"

    # The unit is what the script reads its two paths out of, so the test owns
    # a copy of it: if the script ever hardcodes a path instead, these fail.
    unit = tmp_path / "unit" / "pronis-llama-server.service"
    unit.parent.mkdir()
    unit.write_text(
        "[Service]\n"
        "ConditionPathExists=%h/somewhere/llama-server\n"
        "Environment=LLAMA_MODEL=%h/models/test.gguf\n"
        "Environment=LLAMA_PORT=18703\n",
        encoding="utf-8",
    )

    # -I (head request) answers a length; -o writes a file of that length.
    stub(bin_dir, "curl", f'''echo "curl $*" >> {calls}
for a in "$@"; do case "$a" in
  *.tar.gz) size={ASSET_BYTES} ;;
  *nomic*) size={EMBED_BYTES} ;;
  *.gguf)   size={MODEL_BYTES} ;;
esac; done
case " $* " in
  *" -sIL "*) echo "content-length: $size"; exit 0 ;;
esac
out=""; next=0
for a in "$@"; do [ "$next" = 1 ] && out="$a" && next=0; [ "$a" = "-o" ] && next=1; done
[ -n "$out" ] && : > "$out" && truncate -s "$size" "$out"
exit 0''')
    stub(bin_dir, "tar", f'''echo "tar $*" >> {calls}
dest=""; next=0
for a in "$@"; do [ "$next" = 1 ] && dest="$a" && next=0; [ "$a" = "-C" ] && next=1; done
[ -n "$dest" ] && mkdir -p "$dest" && printf '#!/bin/sh\\necho "version: stub"\\n' > "$dest/llama-server" && chmod 755 "$dest/llama-server"
exit 0''')

    env = dict(os.environ)
    env.update(HOME=str(home), PATH=f"{bin_dir}:{env['PATH']}")
    # The stub writes zeros, which can never match a pinned default hash; the
    # explicit hashes stand in for them. Tests of the defaults drop these.
    env.update(
        PRONIS_LLAMA_SHA256=zeros_sha(ASSET_BYTES),
        PRONIS_MODEL_SHA256=zeros_sha(MODEL_BYTES),
        PRONIS_EMBED_MODEL_SHA256=zeros_sha(EMBED_BYTES),
    )
    return {"home": home, "env": env, "unit": unit, "calls": calls, "tmp": tmp_path}


def run(box: dict, *args: str, embed_unit: bool = False) -> subprocess.CompletedProcess:
    # The script resolves the unit from its own location, so the fake unit is
    # installed over a copy of the tree's layout.
    script_dir = box["tmp"] / "tree" / "machine" / "install"
    script_dir.mkdir(parents=True, exist_ok=True)
    units = box["tmp"] / "tree" / "machine" / "boot" / "units"
    units.mkdir(parents=True, exist_ok=True)
    (units / "pronis-llama-server.service").write_text(
        box["unit"].read_text(encoding="utf-8"), encoding="utf-8"
    )
    # Off by default so the two-unit case is one explicit test rather than a
    # change to every assertion about step counts.
    if embed_unit:
        (units / "pronis-llama-embed.service").write_text(
            "[Service]\n"
            "ConditionPathExists=%h/somewhere/llama-server\n"
            "Environment=LLAMA_EMBED_MODEL=%h/models/embed.gguf\n"
            "Environment=LLAMA_EMBED_PORT=18706\n",
            encoding="utf-8",
        )
    copy = script_dir / "model-backend.sh"
    copy.write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
    copy.chmod(0o755)
    return subprocess.run(
        ["sh", str(copy), *args], env=box["env"], capture_output=True, text=True, timeout=60
    )


def test_paths_come_from_the_unit_not_the_script(box: dict) -> None:
    result = run(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    # The unit's own paths, %h expanded — not the tree's real ones.
    assert str(box["home"] / "somewhere" / "llama-server") in result.stdout
    assert str(box["home"] / "models" / "test.gguf") in result.stdout


def test_dry_run_downloads_nothing(box: dict) -> None:
    result = run(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "would download" in result.stdout
    assert "16.0 MB" in result.stdout and "609.8 MB" in result.stdout
    assert not (box["home"] / "somewhere" / "llama-server").exists()
    assert not (box["home"] / "models" / "test.gguf").exists()
    # Only the two header probes, never a body fetch.
    assert not any(line.startswith("tar ") for line in box["calls"].read_text().splitlines())


def test_a_comma_locale_still_prints_a_dot(box: dict) -> None:
    """awk's printf takes its decimal point from the locale, so every size this
    script reports came out as "609,8 MB" on a box with LC_NUMERIC=nl_BE — wrong
    to a reader and to anything parsing it. Measured 2026-09-19 on a real box."""
    have = subprocess.run(["locale", "-a"], capture_output=True, text=True).stdout
    comma = next((n for n in ("nl_BE.utf8", "de_DE.utf8", "fr_FR.utf8") if n in have), None)
    if comma is None:
        pytest.skip("no comma-decimal locale generated on this box")
    box["env"]["LC_ALL"] = comma
    result = run(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "609.8 MB" in result.stdout, result.stdout
    assert "609,8" not in result.stdout


def test_existing_nonrunnable_server_aborts_before_model_download(box: dict) -> None:
    binary = box["home"] / "somewhere" / "llama-server"
    binary.parent.mkdir()
    binary.write_text("#!/bin/sh\necho 'loader: missing libggml.so' >&2\nexit 126\n", encoding="utf-8")
    binary.chmod(0o755)

    result = run(box)

    assert result.returncode != 0
    assert "loader: missing libggml.so" in result.stderr
    assert "pronis-model-backend: done" not in result.stdout
    calls = box["calls"].read_text(encoding="utf-8") if box["calls"].exists() else ""
    assert " -o " not in calls


def test_extracted_nonrunnable_server_aborts_before_model_download(box: dict) -> None:
    stub(box["tmp"] / "bin", "tar", f'''echo "tar $*" >> {box["calls"]}
dest=""; next=0
for a in "$@"; do [ "$next" = 1 ] && dest="$a" && next=0; [ "$a" = "-C" ] && next=1; done
[ -n "$dest" ] && mkdir -p "$dest" && printf '#!/bin/sh\\necho "architecture: wrong ELF class" >&2\\nexit 126\\n' > "$dest/llama-server" && chmod 755 "$dest/llama-server"
exit 0''')

    result = run(box)

    assert result.returncode != 0
    assert "architecture: wrong ELF class" in result.stderr
    assert "pronis-model-backend: done" not in result.stdout
    calls = box["calls"].read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("tar ") for line in calls)
    assert not any(".gguf" in line and " -o " in line for line in calls)


def test_real_run_installs_both_then_says_unchanged(box: dict) -> None:
    first = run(box)
    assert first.returncode == 0, first.stdout + first.stderr
    model = box["home"] / "models" / "test.gguf"
    assert (box["home"] / "somewhere" / "llama-server").is_file()
    assert model.stat().st_size == MODEL_BYTES

    box["calls"].write_text("", encoding="utf-8")
    second = run(box)
    assert second.returncode == 0, second.stderr
    assert second.stdout.count("unchanged") == 2
    # A second run re-checks the sizes but re-downloads neither.
    assert not any(" -o " in c for c in box["calls"].read_text().splitlines())


def test_a_truncated_model_fails_loud_instead_of_serving_it(box: dict) -> None:
    # A curl that writes fewer bytes than the server promised: the exact shape
    # of a dropped mobile connection.
    stub(box["tmp"] / "bin", "curl", f'''case " $* " in
  *" -sIL "*) echo "content-length: {MODEL_BYTES}"; exit 0 ;;
esac
out=""; next=0
for a in "$@"; do [ "$next" = 1 ] && out="$a" && next=0; [ "$a" = "-o" ] && next=1; done
case "$out" in *.gguf) head -c 1024 /dev/zero > "$out" ;; *) head -c 100 /dev/zero > "$out" ;; esac
exit 0''')
    box["env"]["PRONIS_LLAMA_SHA256"] = zeros_sha(100)  # this curl's 100-byte archive
    result = run(box)
    assert result.returncode != 0
    assert "server said" in result.stderr


def test_the_embedding_gguf_comes_from_its_own_unit(box: dict) -> None:
    """D.42's second llama-server: same binary, its own GGUF, its own unit —
    and the path is read out of that unit, never written here."""
    result = run(box, "--dry-run", embed_unit=True)
    assert result.returncode == 0, result.stderr
    assert str(box["home"] / "models" / "embed.gguf") in result.stdout
    assert "3/3  embedding model (embed.gguf)" in result.stdout
    assert "139.4 MB" in result.stdout

    real = run(box, embed_unit=True)
    assert real.returncode == 0, real.stdout + real.stderr
    assert (box["home"] / "models" / "embed.gguf").stat().st_size == EMBED_BYTES


def test_a_checkout_without_the_embed_unit_skips_that_step(box: dict) -> None:
    result = run(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "3/3  embedding model" in result.stdout
    assert "skipped" in result.stdout
    assert "would download" in result.stdout  # step 2 still ran to completion


def test_a_right_sized_file_with_the_wrong_hash_is_deleted(box: dict) -> None:
    """Size passes, hash does not: the shape of a tampered GGUF. The file must
    not be left where the unit would serve it, and both hashes are named."""
    box["env"]["PRONIS_MODEL_SHA256"] = "ab" * 32
    result = run(box)
    model = box["home"] / "models" / "test.gguf"
    assert result.returncode != 0
    assert not model.exists()
    assert f"got [{zeros_sha(MODEL_BYTES)}], expected [{'ab' * 32}]" in result.stderr


def test_the_pinned_default_hash_rejects_other_bytes(box: dict) -> None:
    """No PRONIS_*_SHA256 and no override URL: the hash kept in the script applies,
    and the stub's zeros are not the Nemotron GGUF."""
    del box["env"]["PRONIS_MODEL_SHA256"]
    result = run(box)
    assert result.returncode != 0
    assert not (box["home"] / "models" / "test.gguf").exists()
    assert "expected [9efead1e9e5ae0e9c7cb1822ca2e5e1b50fb8c2f872071b9b217801e5eb474a9]" in result.stderr


def test_a_tampered_llama_archive_is_not_extracted(box: dict) -> None:
    box["env"]["PRONIS_LLAMA_SHA256"] = "cd" * 32
    result = run(box)
    assert result.returncode != 0
    assert "sha256 mismatch" in result.stderr
    assert not (box["home"] / "somewhere" / "llama-server").exists()
    assert not any(line.startswith("tar ") for line in box["calls"].read_text().splitlines())


def test_an_override_url_without_a_hash_installs_with_a_warning(box: dict) -> None:
    del box["env"]["PRONIS_MODEL_SHA256"]
    box["env"]["PRONIS_MODEL_URL"] = "https://example.invalid/x/resolve/abc/mine.gguf"
    result = run(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARNING" in result.stdout and "unverified" in result.stdout
    assert (box["home"] / "models" / "test.gguf").stat().st_size == MODEL_BYTES


def test_an_arm64_box_gets_the_arm64_asset_with_its_pinned_hash(box: dict) -> None:
    """A Linux VM on an Apple-silicon Mac is aarch64; the x64 asset would extract
    and then fail to exec, leaving no model."""
    stub(box["tmp"] / "bin", "uname", 'echo aarch64')
    box["env"].pop("PRONIS_LLAMA_SHA256")
    result = run(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "bin-ubuntu-arm64.tar.gz" in result.stdout, result.stdout
    assert "x64" not in result.stdout


def old_build(box: dict, number: int, *, cuda: bool = False) -> Path:
    """An installed llama-server that prints its version the way build 10867 does."""
    folder = box["home"] / "somewhere"
    folder.mkdir(exist_ok=True)
    stub(folder, "llama-server", f'echo "llama-server version: 0.4.0-dev (build {number}, commit f3f1a8f27)"')
    if cuda:
        (folder / "libggml-cuda.so").touch()
    return folder


def release(box: dict, version: str = "version: 1.2.0-dev (build 13852, commit 9bee00577)", code: int = 0) -> None:
    """A tar that unpacks a llama-server printing `version`, as build 13852 does."""
    stub(box["tmp"] / "bin", "tar", f'''echo "tar $*" >> {box["calls"]}
dest=""; next=0
for a in "$@"; do [ "$next" = 1 ] && dest="$a" && next=0; [ "$a" = "-C" ] && next=1; done
printf '#!/bin/sh\\necho "{version}"\\nexit {code}\\n' > "$dest/llama-server"; chmod 755 "$dest/llama-server"''')


def nvidia(box: dict, driver: str | None) -> None:
    path = box["tmp"] / "nvidia-version"
    if driver:
        path.write_text(driver + "\n", encoding="utf-8")
    box["env"]["PRONIS_NVIDIA_VERSION_FILE"] = str(path)
    stub(box["tmp"] / "bin", "uname", "echo x86_64")


def test_an_older_build_is_replaced_and_kept_beside(box: dict) -> None:
    folder = old_build(box, 10867)
    release(box)
    result = run(box)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "build 13852" in (folder / "llama-server").read_text()
    assert "build 10867" in (folder.parent / "somewhere.previous" / "llama-server").read_text()
    assert "somewhere.previous" in result.stdout
    assert not list(folder.parent.glob("somewhere.new*"))

    box["calls"].write_text("", encoding="utf-8")
    again = run(box)
    assert again.returncode == 0, again.stderr
    assert "unchanged" in again.stdout
    assert " -o " not in box["calls"].read_text()


@pytest.mark.parametrize("number", [13852, 14000])
def test_the_pinned_or_a_newer_build_is_left_alone(box: dict, number: int) -> None:
    folder = old_build(box, number)
    result = run(box)
    assert result.returncode == 0, result.stderr
    assert f"build {number}" in (folder / "llama-server").read_text()
    assert run(box, "--outdated").stdout == ""


def test_update_moves_the_program_and_fetches_no_model(box: dict) -> None:
    folder = old_build(box, 10867)
    release(box)
    result = run(box, "--update")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "build 13852" in (folder / "llama-server").read_text()
    assert "try-restart" in result.stdout
    calls = box["calls"].read_text()
    assert "llama-b13852" in calls and ".gguf" not in calls


def test_a_dry_run_over_an_older_build_changes_nothing(box: dict) -> None:
    folder = old_build(box, 10867)
    result = run(box, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "would update build 10867" in result.stdout
    assert "build 10867" in (folder / "llama-server").read_text()
    assert not (folder.parent / "somewhere.previous").exists()


def test_a_new_build_that_does_not_run_leaves_the_old_one(box: dict) -> None:
    folder = old_build(box, 10867)
    release(box, "GLIBC_2.38 not found", code=1)
    result = run(box)
    assert result.returncode != 0
    assert "nothing was replaced" in result.stderr and "GLIBC_2.38" in result.stderr
    assert "build 10867" in (folder / "llama-server").read_text()
    assert not list(folder.parent.glob("somewhere.new*"))


def test_a_tampered_update_leaves_the_old_one(box: dict) -> None:
    folder = old_build(box, 10867)
    box["env"]["PRONIS_LLAMA_SHA256"] = "cd" * 32
    result = run(box)
    assert result.returncode != 0
    assert "build 10867" in (folder / "llama-server").read_text()


def test_outdated_says_one_line_and_downloads_nothing(box: dict) -> None:
    assert run(box, "--outdated").stdout == ""  # no llama-server at all
    old_build(box, 10867)
    result = run(box, "--outdated")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "llama.cpp here is build 10867, the installer now has b13852\n"
    assert not box["calls"].exists()


def test_cuda_takes_both_archives_and_a_later_run_keeps_it(box: dict) -> None:
    nvidia(box, "580.178.04")
    old_build(box, 13852)
    result = run(box, "--cuda", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "/llama-b13852-bin-ubuntu-cuda-13.5-x64.tar.gz" in result.stdout
    assert "/cudart-llama-b13852-bin-ubuntu-cuda-13.5-x64.tar.gz" in result.stdout

    old_build(box, 10867, cuda=True)
    later = run(box, "--dry-run")
    assert "cuda-13.5" in later.stdout and "vulkan" not in later.stdout


def cuda_release(box: dict, devices: str) -> None:
    """A tar that unpacks either CUDA archive: the program, or NVIDIA's libraries beside it."""
    stub(box["tmp"] / "bin", "tar", f'''echo "tar $*" >> {box["calls"]}
dest=""; next=0
for a in "$@"; do [ "$next" = 1 ] && dest="$a" && next=0; [ "$a" = "-C" ] && next=1; done
case "$*" in
  *cudart-*) : > "$dest/libcudart.so.13" ;;
  *) : > "$dest/libggml-cuda.so"
     printf '#!/bin/sh\\ncase "$1" in --list-devices) echo "{devices}";; *) echo "version: 1.2.0-dev (build 13852, commit 9bee00577)";; esac\\n' > "$dest/llama-server"
     chmod 755 "$dest/llama-server" ;;
esac''')
    stub(box["tmp"] / "bin", "getconf", 'echo "glibc 2.39"')
    box["env"]["PRONIS_LLAMA_RUNTIME_SHA256"] = zeros_sha(ASSET_BYTES)


def test_cuda_installs_both_archives_in_one_folder(box: dict) -> None:
    nvidia(box, "580.178.04")
    folder = old_build(box, 13852)
    cuda_release(box, "  CUDA0: some card (8192 MiB)")
    result = run(box, "--cuda", "--update")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (folder / "libggml-cuda.so").exists() and (folder / "libcudart.so.13").exists()
    # The card is switched off later: a run that needs no download does not mind.
    nvidia(box, None)
    (box["tmp"] / "nvidia-version").unlink()
    again = run(box, "--update")
    assert again.returncode == 0, again.stderr
    assert "unchanged" in again.stdout


def test_cuda_that_finds_no_card_replaces_nothing(box: dict) -> None:
    nvidia(box, "580.178.04")
    folder = old_build(box, 13852)
    cuda_release(box, "Available devices:")
    result = run(box, "--cuda", "--update")
    assert result.returncode != 0
    assert "finds no NVIDIA card" in result.stderr
    assert not (folder / "libggml-cuda.so").exists()


def test_the_cuda_libraries_are_checked_against_their_own_hash(box: dict) -> None:
    nvidia(box, "580.178.04")
    folder = old_build(box, 13852)
    cuda_release(box, "  CUDA0: some card")
    del box["env"]["PRONIS_LLAMA_RUNTIME_SHA256"]  # the pinned one, which zeros never match
    result = run(box, "--cuda", "--update")
    assert result.returncode != 0
    assert "sha256 mismatch" in result.stderr and "cudart-" in result.stderr
    assert not (folder / "libggml-cuda.so").exists()


def test_cuda_on_an_older_system_is_refused_before_the_download(box: dict) -> None:
    nvidia(box, "580.178.04")
    stub(box["tmp"] / "bin", "getconf", 'echo "glibc 2.35"')
    result = run(box, "--cuda")
    assert result.returncode != 0
    assert "glibc 2.35" in result.stderr
    assert not box["calls"].exists()


def test_cuda_beside_a_named_asset_is_refused(box: dict) -> None:
    box["env"]["PRONIS_LLAMA_ASSET"] = "llama-b13852-bin-ubuntu-x64.tar.gz"
    result = run(box, "--cuda")
    assert result.returncode != 0
    assert not box["calls"].exists()


def test_a_box_on_the_plain_build_stays_on_it(box: dict) -> None:
    nvidia(box, None)  # x86_64
    folder = old_build(box, 10867)
    (folder / "libggml-cpu-x64.so").touch()
    out = run(box, "--update", "--dry-run").stdout
    assert "llama-b13852-bin-ubuntu-x64.tar.gz" in out


def test_a_folder_without_a_server_never_replaces_the_kept_build(box: dict) -> None:
    folder = old_build(box, 10867)
    folder.rename(folder.parent / "somewhere.previous")
    folder.mkdir()
    (folder / "junk").touch()
    release(box)
    result = run(box, "--update")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "build 13852" in (folder / "llama-server").read_text()
    assert "build 10867" in (folder.parent / "somewhere.previous" / "llama-server").read_text()
    assert len(list(folder.parent.glob("somewhere.aside.*/somewhere/junk"))) == 1


def test_a_second_run_at_the_same_time_is_refused(box: dict) -> None:
    folder = old_build(box, 10867)
    (folder.parent / "somewhere.new").mkdir()  # the first run is unpacking here
    release(box)
    held = os.open(folder.parent, os.O_RDONLY)
    try:
        fcntl.flock(held, fcntl.LOCK_EX)
        result = run(box, "--update")
    finally:
        os.close(held)
    assert result.returncode != 0
    assert "another run" in result.stderr
    assert (folder.parent / "somewhere.new").is_dir()
    assert run(box, "--update").returncode == 0  # and what a dead run left is cleared
    assert not (folder.parent / "somewhere.new").exists()


def test_a_run_stopped_halfway_leaves_the_old_build_and_no_litter(box: dict) -> None:
    folder = old_build(box, 10867)
    stub(box["tmp"] / "bin", "tar", "kill -TERM $PPID")
    result = run(box, "--update")
    assert result.returncode != 0
    assert "build 10867" in (folder / "llama-server").read_text()
    assert [p.name for p in folder.parent.glob("somewhere*")] == ["somewhere"]


@pytest.mark.parametrize(("driver", "says"), [(None, "no NVIDIA driver"), ("570.86.10", "needs 580")])
def test_cuda_without_a_fitting_driver_is_refused(box: dict, driver: str | None, says: str) -> None:
    nvidia(box, driver)
    result = run(box, "--cuda")
    assert result.returncode != 0
    assert says in result.stderr
    assert not box["calls"].exists()


def test_an_unknown_option_is_refused(box: dict) -> None:
    result = run(box, "--dryrun")
    assert result.returncode == 2
    assert not box["calls"].exists()
