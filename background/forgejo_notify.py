"""forgejo-notify: a notice for each issue or pull request opened on the Forgejo this box syncs with.

Polls the owner's Forgejo notifications (`GET /api/v1/notifications`, unread only) on each
scheduler pass and sends one notice per new Issue or Pull thread. Forgejo already decides who
hears about what: a thread exists for a repository the account watches, and never for the
account's own actions, so an issue the owner opens himself stays silent.

A thread is notified once, ever: its id goes into a per-box state file and is never pruned, so a
later comment that makes an old thread unread again does not read as a new one. Each box keeps
its own file, so the owner hears it on whichever box he sits at.

The server is the `forgejo` remote of this checkout (git_sync's), and the login is the one git
pushes with, read from ~/.git-credentials in this process. A box with neither, or a server that
is asleep, is routine: the job exits 0 and git_sync already reports an unreachable server. A
refused login is a notice of its own (`notify.notice`), since nothing else would say it.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from machine import notify  # noqa: E402
from machine.sync.git_sync import REMOTE  # noqa: E402

STATE_FILE = Path(os.environ.get("HAI_FORGEJO_NOTIFIED") or "~/.local/state/hai/forgejo-notified.json").expanduser()
CREDENTIALS = Path.home() / ".git-credentials"
KINDS = {"Issue": "issue", "Pull": "pull request"}


def server(root: Path = HERE.parent, credentials: Path = CREDENTIALS) -> tuple[str, str] | None:
    """The API base and a Basic auth header for the remote's host, or None when this box has no
    such remote or no stored login for it."""
    got = subprocess.run(["git", "-C", str(root), "remote", "get-url", REMOTE],
                         capture_output=True, text=True, check=False)
    remote = urllib.parse.urlsplit(got.stdout.strip())
    if got.returncode != 0 or not remote.hostname:
        return None
    try:
        lines = credentials.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in lines:
        u = urllib.parse.urlsplit(line.strip())
        if u.hostname == remote.hostname and u.username and u.password:
            pair = f"{urllib.parse.unquote(u.username)}:{urllib.parse.unquote(u.password)}"
            base = f"{remote.scheme}://{remote.netloc.rsplit('@', 1)[-1]}/api/v1"
            return base, "Basic " + base64.b64encode(pair.encode()).decode()
    return None


def fetch_unread(base: str, auth: str) -> list[dict]:
    req = urllib.request.Request(base + "/notifications?status-types=unread&limit=50",
                                 headers={"Authorization": auth})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def refusal(exc: urllib.error.HTTPError) -> str:
    """Forgejo's own reason: a 403 is a missing token scope or an account without the second
    factor the server requires, and only the body says which."""
    try:
        return str(json.loads(exc.read(2000)).get("message", ""))[:200] or "no reason given"
    except (ValueError, AttributeError, OSError):
        return "no reason given"


def load_seen(state_file: Path) -> set[int]:
    try:
        return set(json.loads(state_file.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return set()


def save_seen(state_file: Path, seen: set[int]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=state_file.parent, prefix=state_file.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(sorted(seen), handle)
        os.replace(tmp, state_file)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def announce(threads: list[dict], seen: set[int], send: Callable[..., None]) -> set[int]:
    """Send one notice per Issue or Pull thread not in `seen`; return the ids that went out. A
    notice that fails to send is left out, so the next pass tries it again."""
    sent = set()
    for t in threads:
        subject = t.get("subject") or {}
        kind = KINDS.get(subject.get("type", ""))
        if kind is None or t["id"] in seen:
            continue
        repo = (t.get("repository") or {}).get("full_name", "")
        try:
            send(f"New {kind}: {subject.get('title', '')}", f"{repo} · {subject.get('html_url', '')}",
                 "normal", app_name="Forgejo")
        except Exception as exc:  # noqa: BLE001 - no surface and no notify-send: retry next pass
            print(f"forgejo-notify: thread {t['id']} not sent: {exc}", file=sys.stderr)
            continue
        sent.add(t["id"])
    return sent


def main() -> int:
    found = server()
    if found is None:
        print("forgejo-notify: no forgejo remote with a stored login on this box", file=sys.stderr)
        return 0
    base, auth = found
    try:
        threads = fetch_unread(base, auth)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            notify.notice("forgejo_notify:auth", "Forgejo refused the notifications request",
                          f"{base} answered {exc.code} ({refusal(exc)}) to the login git pushes with; "
                          "new issues and pull requests are not being announced. A token needs the "
                          "read:notification scope as well as the repository one.")
            return 0
        print(f"forgejo-notify: {base} answered {exc.code}", file=sys.stderr)
        return 0
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"forgejo-notify: {base} unreachable: {exc}", file=sys.stderr)
        return 0
    notify.clear_resolved(set(), prefix="forgejo_notify:")
    seen = load_seen(STATE_FILE)
    sent = announce(threads, seen, notify.send)
    if sent:
        save_seen(STATE_FILE, seen | sent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
