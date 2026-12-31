"""The embedder picks its own device (D.67) and stops when idle, like the chat model.

`llama-embed.sh` reads a fake sysfs tree and execs a fake `llama-server` that writes
down what it was given, so the choice is graded on the environment and arguments the
real binary would have received.
"""

import os
import re
import subprocess
from pathlib import Path

BOOT = Path(__file__).parent
UNITS = BOOT / "units"
LAUNCHER = BOOT / "llama-embed.sh"
INTEL, AMD, NVIDIA = "0x8086", "0x1002", "0x10de"


def read(name: str) -> str:
    return (UNITS / name).read_text(encoding="utf-8")


# --- unit wiring: the same pattern as the chat model (test_llama_lazy.py) -----------


def test_socket_owns_the_public_port_and_the_proxy_forwards_to_the_backend_port():
    embed = read("pronis-llama-embed.service")
    public = re.search(r"^Environment=LLAMA_EMBED_PORT=(\d+)$", embed, re.M).group(1)
    backend = re.search(r"^Environment=LLAMA_EMBED_BACKEND_PORT=(\d+)$", embed, re.M).group(1)
    assert public == "18706" and public != backend
    assert f"ListenStream=127.0.0.1:{public}" in read("pronis-llama-embed-proxy.socket")
    assert f"systemd-socket-proxyd $LLAMA_PROXY_ARGS 127.0.0.1:{backend}" in read("pronis-llama-embed-proxy.service")
    assert re.search(r"^Wants=pronis-llama-embed\.service$", read("pronis-llama-embed-proxy.service"), re.M)
    assert '--port "$LLAMA_EMBED_BACKEND_PORT"' in LAUNCHER.read_text()
    assert "LLAMA_EMBED_PORT" not in LAUNCHER.read_text()


def test_the_embedder_stops_with_its_idle_proxy_and_nothing_starts_it_at_login():
    embed = read("pronis-llama-embed.service")
    assert re.search(r"^StopWhenUnneeded=yes$", embed, re.M)
    assert not re.search(r"^(WantedBy|RequiredBy)=", embed, re.M)  # [Install] holds only the old name as Alias=
    assert "${LLAMA_EMBED_BACKEND_PORT}/health" in embed
    for unit in UNITS.glob("pronis*"):
        for line in unit.read_text(encoding="utf-8").splitlines():
            if line.startswith(("Wants=", "Requires=")) and "pronis-llama-embed.service" in line:
                assert unit.name == "pronis-llama-embed-proxy.service", f"{unit.name} starts the embedder at login"
    assert "pronis-llama-embed-proxy.socket" in read("pronis.target")


def test_the_unit_calls_the_launcher_and_hardcodes_no_device():
    embed = read("pronis-llama-embed.service")
    assert "machine/boot/llama-embed.sh" in re.search(r"^ExecStart=.*$", embed, re.M).group(0)
    assert re.search(r"^Environment=PRONIS_EMBED_DEVICE=auto$", embed, re.M)
    assert "VK_LOADER_DRIVERS" not in re.sub(r"(?m)^#.*$", "", embed)
    assert "-ngl" not in re.sub(r"(?m)^#.*$", "", embed)


# --- the launcher's choice ------------------------------------------------------------


def gpus(tmp_path: Path, *cards: tuple[str, int]) -> Path:
    """A fake /sys with one DRM card per (vendor, boot_vga), plus a connector that
    links back to its card's device, as the kernel does."""
    sysfs = tmp_path / "sys"
    for n, (vendor, boot) in enumerate(cards, start=1):
        device = sysfs / f"class/drm/card{n}/device"
        device.mkdir(parents=True)
        (device / "vendor").write_text(vendor + "\n")
        (device / "boot_vga").write_text(f"{boot}\n")
        connector = sysfs / f"class/drm/card{n}-DP-1"
        connector.mkdir()
        (connector / "device").symlink_to(device)
    (sysfs / "class/drm").mkdir(parents=True, exist_ok=True)
    return sysfs


def launch(tmp_path: Path, sysfs: Path, device: str | None = None) -> dict:
    fake = tmp_path / "llama-server"
    seen = tmp_path / "seen"
    fake.write_text(
        "#!/bin/sh\n"
        f'{{ echo "SELECT=${{VK_LOADER_DRIVERS_SELECT-unset}}"; echo "DISABLE=${{VK_LOADER_DRIVERS_DISABLE-unset}}"; '
        f'echo "CUDA=${{CUDA_VISIBLE_DEVICES-unset}}"; echo "ARGS=$*"; }} > {seen}\n'
    )
    fake.chmod(0o755)
    env = {
        "PATH": os.environ["PATH"],
        "LLAMA_EMBED_BIN": str(fake),
        "LLAMA_EMBED_MODEL": "m.gguf",
        "LLAMA_EMBED_BACKEND_PORT": "18716",
        "LLAMA_EMBED_CTX_SIZE": "2048",
        "LLAMA_SLEEP_ARGS": "",
        "PRONIS_LLAMA_KEY_FILE": "/k",
        "PRONIS_EMBED_SYSFS": str(sysfs),
    }
    if device is not None:
        env["PRONIS_EMBED_DEVICE"] = device
    done = subprocess.run(["sh", str(LAUNCHER)], env=env, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    got = dict(line.split("=", 1) for line in seen.read_text().splitlines())
    got["stderr"] = done.stderr
    return got


def test_auto_picks_the_integrated_gpu_so_the_discrete_one_can_sleep(tmp_path):
    got = launch(tmp_path, gpus(tmp_path, (INTEL, 1), (NVIDIA, 0)))
    assert got["SELECT"] == "*intel*"
    assert "-ngl 99" in got["ARGS"] and "--device none" not in got["ARGS"]
    assert "--port 18716" in got["ARGS"] and "-m m.gguf" in got["ARGS"] and "--embeddings" in got["ARGS"]
    assert "--api-key-file /k" in got["ARGS"]


def test_auto_picks_an_amd_igpu_beside_an_nvidia_card(tmp_path):
    assert launch(tmp_path, gpus(tmp_path, (NVIDIA, 0), (AMD, 1)))["SELECT"] == "*radeon*"


def test_auto_uses_the_only_gpu_even_when_it_is_nvidia(tmp_path):
    got = launch(tmp_path, gpus(tmp_path, (NVIDIA, 1)))
    assert got["SELECT"] == "unset" and got["DISABLE"] == "unset"
    assert "-ngl 99" in got["ARGS"]


def test_auto_uses_the_only_gpu_when_it_is_integrated(tmp_path):
    got = launch(tmp_path, gpus(tmp_path, (INTEL, 1)))
    assert got["SELECT"] == "unset" and "-ngl 99" in got["ARGS"]


def test_auto_runs_on_the_cpu_with_no_gpu_and_never_opens_a_vulkan_driver(tmp_path):
    got = launch(tmp_path, gpus(tmp_path))
    assert "-ngl 0" in got["ARGS"] and "--device none" in got["ARGS"]
    assert got["DISABLE"] == "*"


def test_a_boot_gpu_that_is_discrete_is_not_called_integrated(tmp_path):
    """A MUX switched to the dGPU makes NVIDIA the boot display; the Intel part is then
    the one that is not, and is not offered as 'integrated' either."""
    got = launch(tmp_path, gpus(tmp_path, (INTEL, 0), (NVIDIA, 1)))
    assert got["SELECT"] == "unset"


def test_the_preference_cpu_is_honoured_on_any_hardware(tmp_path):
    got = launch(tmp_path, gpus(tmp_path, (INTEL, 1), (NVIDIA, 0)), "cpu")
    assert "-ngl 0" in got["ARGS"] and "--device none" in got["ARGS"] and got["DISABLE"] == "*"


def test_the_preference_discrete_picks_the_card_auto_would_avoid(tmp_path):
    got = launch(tmp_path, gpus(tmp_path, (INTEL, 1), (NVIDIA, 0)), "discrete")
    assert got["SELECT"] == "*nvidia*" and "-ngl 99" in got["ARGS"]


def test_a_cuda_build_sees_the_nvidia_card_only_when_it_was_picked(tmp_path):
    hybrid = gpus(tmp_path, (INTEL, 1), (NVIDIA, 0))
    seen = {want: launch(tmp_path, hybrid, want)["CUDA"] for want in ("auto", "integrated", "discrete", "cpu")}
    assert seen == {"auto": "", "integrated": "", "discrete": "unset", "cpu": ""}


def test_the_preference_integrated_on_a_box_with_none_falls_back_to_what_exists(tmp_path):
    got = launch(tmp_path, gpus(tmp_path, (NVIDIA, 1)), "integrated")
    assert got["SELECT"] == "unset" and "-ngl 99" in got["ARGS"]
    assert "no integrated" in got["stderr"]


def test_an_unknown_preference_is_an_error_not_a_silent_auto(tmp_path):
    fake = tmp_path / "x"
    done = subprocess.run(
        ["sh", str(LAUNCHER)],
        env={"PATH": os.environ["PATH"], "PRONIS_EMBED_DEVICE": "gpu", "PRONIS_EMBED_SYSFS": str(tmp_path), "LLAMA_EMBED_BIN": str(fake)},
        capture_output=True, text=True, timeout=30,
    )
    assert done.returncode == 2 and "PRONIS_EMBED_DEVICE" in done.stderr
