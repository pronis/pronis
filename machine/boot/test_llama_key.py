"""Both llama-server units ask a key of every caller, and mint it themselves on a box
that has none (hai-os plans/2026-10-22-local-model-hardening.md, F3)."""

import os
import re
import stat
import subprocess
from pathlib import Path

BOOT = Path(__file__).parent
UNITS = BOOT / "units"
MINT = BOOT / "llama-key.sh"
KEYED = ("hai-llama-server.service", "hai-llama-embed.service")


def mint(key: Path) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ["PATH"], "HOME": str(key.parent), "PRONIS_LLAMA_KEY_FILE": str(key)}
    return subprocess.run(["sh", str(MINT)], env=env, capture_output=True, text=True, timeout=10)


def test_mint_writes_a_private_key_once(tmp_path):
    key = tmp_path / "credentials" / "llama"
    assert mint(key).returncode == 0
    first = key.read_text()
    assert re.fullmatch(r"[0-9a-f]{64}", first)
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert stat.S_IMODE(key.parent.stat().st_mode) == 0o700
    assert mint(key).returncode == 0
    assert key.read_text() == first, "a second start must not rotate the key under its callers"
    assert not list(key.parent.glob("*.tmp"))


def test_every_llama_unit_mints_and_asks_for_the_same_key():
    files = set()
    for name in KEYED:
        unit = (UNITS / name).read_text(encoding="utf-8")
        files |= set(re.findall(r"^Environment=PRONIS_LLAMA_KEY_FILE=(.+)$", unit, re.M))
        assert "ExecStartPre=/bin/sh %h/.local/share/pronis/root/machine/boot/llama-key.sh" in unit, name
    assert files == {"%h/.config/pronis/credentials/llama"}
    server = (UNITS / "pronis-llama-server.service").read_text(encoding="utf-8")
    assert '--api-key-file "$${PRONIS_LLAMA_KEY_FILE:-$$HAI_LLAMA_KEY_FILE}"' in re.search(r"^ExecStart=.*$", server, re.M).group(0)
    assert '--api-key-file "${PRONIS_LLAMA_KEY_FILE:-${HAI_LLAMA_KEY_FILE:?}}"' in (BOOT / "llama-embed.sh").read_text()


def test_the_key_never_lands_in_the_principal_token_dir():
    # hai-context reads every file under tokens/ as a principal: a key there would
    # authenticate whoever holds it to the proxy, cloud lane included.
    assert "/tokens" not in MINT.read_text()
