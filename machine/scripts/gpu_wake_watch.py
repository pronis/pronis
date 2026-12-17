"""Log who opens the NVIDIA card's device nodes and when its power state changes.

Usage: python3 machine/scripts/gpu_wake_watch.py [seconds]   (default 600; run unsandboxed)

It never touches the card: inotify IN_OPEN on the device nodes for the opens, sysfs
`power/runtime_status` for the state, an fd scan of /proc for who holds them. NVML or
`nvidia-smi` would wake a suspended card and hold it awake for ~17 s, which is the
behaviour this script exists to find (gpu-quiet plan, 2026-10-16).

Reading it: a "resuming" state right after an OPEN of /dev/nvidiactl names the waker. An OPEN
of the card's /dev/dri render node alone does not wake it.
"""

import ctypes
import glob
import os
import select
import struct
import sys
import time

IN_OPEN = 0x20


def card() -> str | None:
    """The NVIDIA PCI device's sysfs directory, or None."""
    found = sorted(glob.glob("/sys/bus/pci/drivers/nvidia/0000:*"))
    return found[0] if found else None


def nodes(dev: str) -> list[str]:
    """/dev/nvidia* plus the /dev/dri nodes that belong to this card."""
    drm = [f"/dev/dri/{os.path.basename(d)}" for d in glob.glob("/sys/class/drm/*")
           if os.path.basename(d).startswith(("card", "renderD")) and "-" not in os.path.basename(d)
           and os.path.realpath(f"{d}/device") == os.path.realpath(dev)]
    return sorted(glob.glob("/dev/nvidia*")) + sorted(drm)


def watch(paths: list[str]) -> tuple[int, dict[int, str]]:
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK)
    return fd, {libc.inotify_add_watch(fd, p.encode(), IN_OPEN): p for p in paths}


def opened(fd: int, wd: dict[int, str], timeout: float) -> set[str]:
    """The paths opened within `timeout` seconds, or an empty set."""
    if not select.select([fd], [], [], timeout)[0]:
        return set()
    buf, paths, i = os.read(fd, 65536), set(), 0
    while i < len(buf):
        w, _mask, _cookie, length = struct.unpack_from("iIII", buf, i)
        paths.add(wd.get(w, "?"))
        i += 16 + length
    return paths


def holders(paths: list[str]) -> list[str]:
    out = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            links = [os.readlink(f"/proc/{pid}/fd/{f}") for f in os.listdir(f"/proc/{pid}/fd")]
            if not set(links) & set(paths):
                continue
            cmd = open(f"/proc/{pid}/cmdline", "rb").read().replace(b"\0", b" ").decode()[:150]
            ppid = open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[1]
            pcmd = open(f"/proc/{ppid}/cmdline", "rb").read().replace(b"\0", b" ").decode()[:90]
        except OSError:
            continue
        out.append(f"{pid} [{cmd}] parent {ppid} [{pcmd}]")
    return out


def main() -> int:
    dev = card()
    if dev is None:
        print("no NVIDIA card bound to the nvidia driver")
        return 1
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 600
    paths = nodes(dev)
    fd, wd = watch(paths)
    prev, seen, end = None, set(), time.time() + duration
    while time.time() < end:
        state = open(f"{dev}/power/runtime_status").read().strip()
        if state != prev:
            print(time.strftime("%H:%M:%S"), "STATE", state, flush=True)
            prev = state
        got = opened(fd, wd, 0.5)
        if got:
            print(time.strftime("%H:%M:%S"), "OPEN", sorted(got), flush=True)
            for h in holders(paths):
                if h.split()[0] not in seen:
                    seen.add(h.split()[0])
                    print(time.strftime("%H:%M:%S"), "  holder", h, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
