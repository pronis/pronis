"""model-backend.sh: the paths come from the unit, and nothing downloads twice.

Driven against the real script with `curl` and `tar` stubbed on PATH — the same
shape as test_install.py, so no test ever reaches the network or writes 656 MB.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "machine" / "install" / "model-backend.sh"

ASSET_BYTES = 16_746_939
MODEL_BYTES = 639_446_688
EMBED_BYTES = 146_146_432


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
    unit = tmp_path / "unit" / "hai-llama-server.service"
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
[ -n "$out" ] && head -c "$size" /dev/zero > "$out"
exit 0''')
    stub(bin_dir, "tar", f'''echo "tar $*" >> {calls}
dest=""; next=0
for a in "$@"; do [ "$next" = 1 ] && dest="$a" && next=0; [ "$a" = "-C" ] && next=1; done
[ -n "$dest" ] && mkdir -p "$dest" && printf '#!/bin/sh\\necho "version: stub"\\n' > "$dest/llama-server" && chmod 755 "$dest/llama-server"
exit 0''')

    env = dict(os.environ)
    env.update(HOME=str(home), PATH=f"{bin_dir}:{env['PATH']}")
    return {"home": home, "env": env, "unit": unit, "calls": calls, "tmp": tmp_path}


def run(box: dict, *args: str, embed_unit: bool = False) -> subprocess.CompletedProcess:
    # The script resolves the unit from its own location, so the fake unit is
    # installed over a copy of the tree's layout.
    script_dir = box["tmp"] / "tree" / "machine" / "install"
    script_dir.mkdir(parents=True, exist_ok=True)
    units = box["tmp"] / "tree" / "machine" / "boot" / "units"
    units.mkdir(parents=True, exist_ok=True)
    (units / "hai-llama-server.service").write_text(
        box["unit"].read_text(encoding="utf-8"), encoding="utf-8"
    )
    # Off by default so the two-unit case is one explicit test rather than a
    # change to every assertion about step counts.
    if embed_unit:
        (units / "hai-llama-embed.service").write_text(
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
