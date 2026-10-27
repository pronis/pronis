"""Give someone a read-only Forgejo account on this box, the way the first collaborator got his.

Usage: python3 machine/scripts/forgejo_add_collaborator.py <username> <email>   (run unsandboxed)

It creates a restricted account with a random password that must be changed at first login,
adds it to the `collaborators` team of the `hai` org (read over every repository), and checks
the permission Forgejo itself reports on `hai/hai-os`. The password is printed once, for the
owner to hand over; nothing else is. The API token is the one git already uses to push here,
read from ~/.git-credentials in this process. Steps outside Forgejo (the person's Tailscale
login in `group:collab`) stay manual: docs/how-to/share-hai-os-over-tailscale.md, Part 3.
"""

import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

FORGEJO = Path.home() / ".local/bin/forgejo"
CONFIG = Path.home() / ".config/forgejo/app.ini"
API = "http://127.0.0.1:18705/api/v1"
ORG, TEAM, PROBE_REPO = "hai", "collaborators", "hai-os"


def token() -> str:
    """The token git pushes with: the password field of the Forgejo line in ~/.git-credentials."""
    for line in (Path.home() / ".git-credentials").read_text().splitlines():
        u = urllib.parse.urlsplit(line.strip())
        if u.hostname and u.hostname.startswith("hai.") and u.password:
            return urllib.parse.unquote(u.password)
    sys.exit("no Forgejo token in ~/.git-credentials")


def api(method: str, path: str, tok: str) -> Any:
    req = urllib.request.Request(API + path, method=method, headers={"Authorization": "token " + tok})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read()
    return json.loads(body) if body else None


def password_from(output: str) -> str:
    """`admin user create --random-password` prints "generated random password is '<pw>'"."""
    m = re.search(r"generated random password is '([^']+)'", output)
    if not m:
        sys.exit("forgejo did not report a generated password:\n" + output)
    return m.group(1)


def main() -> int:
    if len(sys.argv) != 3:
        sys.exit("usage: forgejo_add_collaborator.py <username> <email>")
    name, email = sys.argv[1], sys.argv[2]
    tok = token()
    team = next((t for t in api("GET", f"/orgs/{ORG}/teams", tok) if t["name"] == TEAM), None)
    if team is None:
        sys.exit(f"team {TEAM} not found in org {ORG}")
    made = subprocess.run(
        [str(FORGEJO), "-c", str(CONFIG), "admin", "user", "create", "--username", name,
         "--email", email, "--random-password", "--random-password-length", "24",
         "--must-change-password", "--restricted"],
        capture_output=True, text=True)
    if made.returncode != 0:
        sys.exit(made.stderr or made.stdout)
    pw = password_from(made.stdout + made.stderr)
    api("PUT", f"/teams/{team['id']}/members/{name}", tok)
    perm = api("GET", f"/repos/{ORG}/{PROBE_REPO}/collaborators/{name}/permission", tok)
    if perm.get("permission") != "read" or perm.get("user", {}).get("is_admin"):
        sys.exit(f"unexpected permission on {PROBE_REPO}: {perm.get('permission')}")
    print(f"user {name} created, team {TEAM}, {PROBE_REPO} permission: read")
    print(f"password (must be changed at first login): {pw}")
    print("still to do: their Tailscale login in group:collab, write on hai-os if they run a box,"
          " this box plugged in; send them docs/tutorials/first-box.md"
          " (docs/how-to/share-hai-os-over-tailscale.md, 'Adding someone')")
    return 0


if __name__ == "__main__":
    assert password_from("New user 'x' has been successfully created!\ngenerated random password is 'a1-B'\n") == "a1-B"
    sys.exit(main())
