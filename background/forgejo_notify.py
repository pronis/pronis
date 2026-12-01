"""forgejo-notify: Forgejo activity as notices, by who this box signs in as.

Polls the account's unread Forgejo notifications (`GET /api/v1/notifications`) on each
scheduler pass. Forgejo already decides who hears about what: a thread exists for a repository
the account watches, and never for the account's own actions.

The server's admin (the owner) hears of each issue or pull request opened, once per thread,
ever: the id goes into a per-box state file and is never pruned, so a later comment that makes
an old thread unread again does not read as a new one. Anyone else (owner, 2026-11-14: "I don't
want them to get notified, except if I was to comment on their PRs", then "comments on issues
they opened too") hears only of a comment
someone else left on an issue or pull request they opened, once per comment. Forgejo shows no one else's
admin flag, so "someone else" cannot be narrowed to the owner. Each box keeps its own file.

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
from machine.sync.git_sync import OLD_REMOTE as REMOTE  # noqa: E402  (Forgejo only)

STATE_FILE = Path(os.environ.get("HAI_FORGEJO_NOTIFIED") or "~/.local/state/hai/forgejo-notified.json").expanduser()
CREDENTIALS = Path.home() / ".git-credentials"
KINDS = {"Issue": "issue", "Pull": "pull request"}


def server(root: Path = HERE.parent, credentials: Path = CREDENTIALS) -> tuple[str, str, str] | None:
    """The API base, a Basic auth header and the login name for the remote's host, or None when
    this box has no such remote or no stored login for it."""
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
            login = urllib.parse.unquote(u.username)
            pair = f"{login}:{urllib.parse.unquote(u.password)}"
            base = f"{remote.scheme}://{remote.netloc.rsplit('@', 1)[-1]}/api/v1"
            return base, "Basic " + base64.b64encode(pair.encode()).decode(), login
    return None


def api(base: str, auth: str) -> Callable[[str], dict | list]:
    """GET one API path, or a full URL Forgejo handed back (a thread's subject or comment)."""
    def get(path: str) -> dict | list:
        url = path if path.startswith(base) else base + path
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": auth}),
                                    timeout=15) as r:
            return json.load(r)
    return get


def is_admin(get: Callable[[str], dict | list]) -> bool:
    """Whether this box signs in as the server's admin, the owner. A token without the read:user
    scope is refused `/user`; only the owner's box needs the answer, and it signs in with more."""
    try:
        me = get("/user")
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            return False
        raise
    return isinstance(me, dict) and me.get("is_admin") is True


def refusal(exc: urllib.error.HTTPError) -> str:
    """Forgejo's own reason: a 403 is a missing token scope or an account without the second
    factor the server requires, and only the body says which."""
    try:
        return str(json.loads(exc.read(2000)).get("message", ""))[:200] or "no reason given"
    except (ValueError, AttributeError, OSError):
        return "no reason given"


def load_seen(state_file: Path) -> set[int | str]:
    try:
        return set(json.loads(state_file.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return set()


def save_seen(state_file: Path, seen: set[int | str]) -> None:
    state_file.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=state_file.parent, prefix=state_file.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(sorted(seen, key=str), handle)
        os.replace(tmp, state_file)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _send(send: Callable[..., None], title: str, body: str, what: object) -> bool:
    """A notice that fails to send is reported and left unrecorded, so the next pass tries again."""
    try:
        send(title, body, "normal", app_name="Forgejo")
    except Exception as exc:  # noqa: BLE001 - no surface and no notify-send: retry next pass
        print(f"forgejo-notify: {what} not sent: {exc}", file=sys.stderr)
        return False
    return True


def announce(threads: list[dict], seen: set[int | str], send: Callable[..., None]) -> set[int | str]:
    """The admin's box: one notice per Issue or Pull thread not in `seen`; returns the ids that
    went out."""
    sent: set[int | str] = set()
    for t in threads:
        subject = t.get("subject") or {}
        kind = KINDS.get(subject.get("type", ""))
        if kind is None or t["id"] in seen:
            continue
        repo = (t.get("repository") or {}).get("full_name", "")
        if _send(send, f"New {kind}: {subject.get('title', '')}", f"{repo} · {subject.get('html_url', '')}",
                 f"thread {t['id']}"):
            sent.add(t["id"])
    return sent


def announce_replies(threads: list[dict], seen: set[int | str], send: Callable[..., None], me: str,
                     get: Callable[[str], dict | list]) -> set[int | str]:
    """Anyone else's box: no notice for what is opened, only for a comment someone else left on a
    issue or pull request `me` opened. Keyed by the comment's URL, so each new comment is heard once."""
    sent: set[int | str] = set()
    for t in threads:
        subject = t.get("subject") or {}
        comment_url = subject.get("latest_comment_url") or ""
        kind = KINDS.get(subject.get("type", ""))
        if kind is None or not comment_url or comment_url in seen:
            continue
        pull, comment = get(subject["url"]), get(comment_url)
        assert isinstance(pull, dict) and isinstance(comment, dict)
        author = (comment.get("user") or {}).get("login", "")
        if (pull.get("user") or {}).get("login") != me or author == me:
            continue
        repo = (t.get("repository") or {}).get("full_name", "")
        if _send(send, f"{author} commented on your {kind}: {subject.get('title', '')}",
                 f"{repo} · {subject.get('latest_comment_html_url') or subject.get('html_url', '')}",
                 comment_url):
            sent.add(comment_url)
    return sent


def main() -> int:
    found = server()
    if found is None:
        print("forgejo-notify: no forgejo remote with a stored login on this box", file=sys.stderr)
        return 0
    base, auth, login = found
    get = api(base, auth)
    try:
        threads = get("/notifications?status-types=unread&limit=50")
        assert isinstance(threads, list)
        seen = load_seen(STATE_FILE)
        if is_admin(get):
            sent = announce(threads, seen, notify.send)
        else:
            sent = announce_replies(threads, seen, notify.send, login, get)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            notify.notice("forgejo_notify:auth", "Forgejo refused the notifications request",
                          f"{base} answered {exc.code} ({refusal(exc)}) to the login git pushes with; "
                          "Forgejo notices are not being shown. A token needs the read:notification "
                          "and read:issue scopes as well as the repository one.")
            return 0
        print(f"forgejo-notify: {base} answered {exc.code}", file=sys.stderr)
        return 0
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"forgejo-notify: {base} unreachable: {exc}", file=sys.stderr)
        return 0
    notify.clear_resolved(set(), prefix="forgejo_notify:")
    if sent:
        save_seen(STATE_FILE, seen | sent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
