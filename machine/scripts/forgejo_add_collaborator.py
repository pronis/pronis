"""Give someone a read-only Forgejo account on this box, the way the first collaborator got his.

Usage: python3 machine/scripts/forgejo_add_collaborator.py <username> <email> [--write]   (run unsandboxed)

It creates a restricted account with a random password that must be changed at first login,
adds it to the `collaborators` team of the `hai` org (read over every repository), with
`--write` also gives it direct write on `hai/hai-os`, and checks the permission Forgejo itself
reports there. The password is printed once, for the owner to hand over; nothing else is.
The API token is minted for the admin by the forgejo CLI for this run only and deleted from
Forgejo's database afterwards: the token git pushes with lacks the organization scope, and
Forgejo's API deletes a token only under password auth. Steps outside Forgejo (the person's
Tailscale login in `group:collab`) stay manual: docs/how-to/share-hai-os-over-tailscale.md, Part 3.
"""

import json
import re
import sqlite3
import subprocess
import time
import sys
import urllib.parse
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

FORGEJO = Path.home() / ".local/bin/forgejo"
CONFIG = Path.home() / ".config/forgejo/app.ini"
DB = Path.home() / ".local/share/forgejo/data/forgejo.db"
API = "http://127.0.0.1:18705/api/v1"
ORG, TEAM, PROBE_REPO = "hai", "collaborators", "hai-os"


def admin() -> str:
    """The first site admin, as the forgejo CLI lists it."""
    out = subprocess.run([str(FORGEJO), "-c", str(CONFIG), "admin", "user", "list", "--admin"],
                         capture_output=True, text=True, check=True).stdout
    return out.splitlines()[1].split()[1]


def mint(user: str, name: str) -> str:
    out = subprocess.run(
        [str(FORGEJO), "-c", str(CONFIG), "admin", "user", "generate-access-token", "-u", user,
         "-t", name, "--scopes", "write:organization,write:repository", "--raw"],
        capture_output=True, text=True, check=True).stdout
    return out.strip().splitlines()[-1]


def revoke(name: str, tok: str) -> None:
    """Delete the run's token row, then prove Forgejo no longer accepts it."""
    db = sqlite3.connect(DB, timeout=10)
    with db:
        db.execute("DELETE FROM access_token WHERE name = ?", (name,))
    db.close()
    try:
        api("GET", "/user", tok)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return
    sys.exit(f"token {name} still answers after deletion: delete it under Settings, Applications")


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
    args = [a for a in sys.argv[1:] if a != "--write"]
    write = "--write" in sys.argv[1:]
    if len(args) != 2:
        sys.exit("usage: forgejo_add_collaborator.py <username> <email> [--write]")
    name, email = args
    tok_name = f"add-collaborator-{int(time.time())}"
    tok = mint(admin(), tok_name)
    try:
        return add(name, email, write, tok)
    finally:
        revoke(tok_name, tok)


def add(name: str, email: str, write: bool, tok: str) -> int:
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
    if write:
        req = urllib.request.Request(
            f"{API}/repos/{ORG}/{PROBE_REPO}/collaborators/{name}", method="PUT",
            data=json.dumps({"permission": "write"}).encode(),
            headers={"Authorization": "token " + tok, "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).close()
    want = "write" if write else "read"
    perm = api("GET", f"/repos/{ORG}/{PROBE_REPO}/collaborators/{name}/permission", tok)
    if perm.get("permission") != want or perm.get("user", {}).get("is_admin"):
        sys.exit(f"unexpected permission on {PROBE_REPO}: {perm.get('permission')}")
    print(f"user {name} created, team {TEAM}, {PROBE_REPO} permission: {want}")
    print(f"password (must be changed at first login): {pw}")
    print("still to do: their Tailscale login in group:collab, this box plugged in;"
          " send them docs/tutorials/first-box.md"
          " (docs/how-to/share-hai-os-over-tailscale.md, 'Adding someone')")
    return 0


if __name__ == "__main__":
    assert password_from("New user 'x' has been successfully created!\ngenerated random password is 'a1-B'\n") == "a1-B"
    sys.exit(main())
