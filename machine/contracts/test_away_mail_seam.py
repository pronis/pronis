"""The away-mail seam: surface writes the desk's idle verdict, memoryfield's notify hook reads it.

The two sit in repos that cannot import each other, and each has its own test with its own copy
of the path. When the rename moved surface's writer to `pronis/desk.json`, the hook kept reading
`hai/desk.json` and both tests stayed green: a permission prompt raised while the owner was away
mailed nobody (2026-12-12). This test runs surface's own writer, then the hook against what it
wrote, so a path or format that drifts on either side fails here.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SURFACE_PY = ROOT / "surface" / ".venv" / "bin" / "python"
HOOK = ROOT / "memoryfield" / "claude" / "hooks" / "notify.sh"

# -I keeps the box's PYTHONPATH out; surface's src goes on the path by hand.
WRITE = """
import json, sys, time
sys.path.insert(0, sys.argv[2])
from surface import away_mail, statefile
statefile.write_json(away_mail.desk_path(), {"idle": json.loads(sys.argv[1]), "at": time.time()})
print(away_mail.desk_path())
"""


def _box(tmp_path: Path) -> dict[str, str]:
    for sub in ("config/hooks", "run", "state", "bin", "home"):
        (tmp_path / sub).mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "resend.env").write_text("")
    mailer = tmp_path / "config" / "hooks" / "notify-mail.sh"
    mailer.write_text(f'#!/bin/sh\nprintf "%s\\n" "$1" >>"{tmp_path}/mails"\n')
    for name in ("notify-send", "paplay"):
        (tmp_path / "bin" / name).write_text("#!/bin/sh\nexit 0\n")
    for script in (
        mailer,
        tmp_path / "bin" / "notify-send",
        tmp_path / "bin" / "paplay",
    ):
        script.chmod(0o755)
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("HYPRLAND_INSTANCE_SIGNATURE", "TMUX")
    }
    env.update(
        CLAUDE_CONFIG_DIR=str(tmp_path / "config"),
        XDG_RUNTIME_DIR=str(tmp_path / "run"),
        XDG_STATE_HOME=str(tmp_path / "state"),
        HOME=str(tmp_path / "home"),
        CLAUDE_NOTIFY_MARK_WAIT="0",
        PRONIS_DND_FILE=str(tmp_path / "dnd.json"),
        PATH=f"{tmp_path / 'bin'}:{env.get('PATH', '/usr/bin:/bin')}",
        XDG_SESSION_TYPE="x11",
        DISPLAY="",
    )
    return env


def _write(env: dict[str, str], idle: bool) -> Path:
    out = subprocess.run(
        [
            str(SURFACE_PY),
            "-I",
            "-c",
            WRITE,
            json.dumps(idle),
            str(ROOT / "surface" / "src"),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    return Path(out.stdout.strip())


def _prompt(env: dict[str, str], session: str) -> None:
    event = {
        "session_id": session,
        "hook_event_name": "Notification",
        "notification_type": "permission_prompt",
        "message": "Claude needs your permission to use Bash",
    }
    subprocess.run(
        ["sh", str(HOOK)],
        input=json.dumps(event),
        env=env,
        text=True,
        timeout=30,
        check=False,
    )


def _mails(tmp_path: Path) -> int:
    path = tmp_path / "mails"
    return len(path.read_text().splitlines()) if path.exists() else 0


@pytest.mark.skipif(
    not (SURFACE_PY.exists() and HOOK.exists()),
    reason="needs the surface and memoryfield checkouts",
)
def test_the_hook_mails_on_the_idle_verdict_surface_writes(tmp_path):
    env = _box(tmp_path)
    desk = _write(env, False)
    assert desk.is_relative_to(tmp_path / "run"), desk
    _prompt(env, "busy")
    assert _mails(tmp_path) == 0, (
        "mailed while surface's verdict said the desk is in use"
    )

    _write(env, True)
    _prompt(env, "away")
    deadline = time.monotonic() + 5
    while _mails(tmp_path) == 0 and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _mails(tmp_path) == 1, (
        f"no mail on surface's idle verdict at {desk}: the hook reads another file"
    )
