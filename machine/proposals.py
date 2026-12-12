"""Every change the machine proposes, as one file the owner's evening review lists (D.83).

A proposal is one JSON file in ``.hai-shared/proposals/``. It is one of two kinds:

- **applied**: already live (a learned memoryfield page). *Keep* closes it as it is;
  *Cancel* puts back what was there before.
- **pending**: not live (a repository page, any ``code/`` page, a coding-lane
  branch). *Approve* brings it in; *reject* drops it.

A closed proposal keeps its file with its final state (``kept``, ``cancelled``,
``approved`` or ``rejected``), so the review can show what was decided and nothing is lost.

What a change is, by ``change["type"]``:

- ``files``: ``{"files": [{"path", "before", "after"}]}``. Text contents, ``None``
  meaning "absent". Approving writes every ``after``; cancelling writes every ``before``.
  A directory left empty by a removal is removed too, so a skill folder disappears whole.
- ``page``: ``{"page": {title, body, category, provenance, ...}}``. These are the arguments
  `memory_write` takes. Approving writes it through ``hai-memory write``. Cancelling an applied page
  deletes it through ``hai-memory delete <page_id>``, so the removal reaches every box.
- ``branch``: ``{"repo", "branch", "base"}``. Approving fast-forwards ``base`` to the
  branch in that checkout, and refuses when that is not a fast-forward. Rejecting leaves
  the branch where it is, so nothing the lane produced is deleted on a click.

A pending skill may also be *approved and shared*: installed here like any approve,
and copied into the ``learned`` package of the ``kit`` marketplace
(``memoryfield/plugins/``), committed there, so git_sync publishes it to every
box and to anyone who installs ``learned@kit``. On every other box, ``offer-shared``
(the ``offer-shared-skills`` job) turns each skill in that package which the box has neither
installed nor been offered into a pending skill proposal: offered, never installed unasked.

A memoryfield page another box wrote arrives with the sync's pull, but this box's agents
use it only once it is trusted here (context ``memoryfield.trusted_path``). ``offer-pages``
(the ``offer-shared-pages`` job) turns each untrusted page into a pending ``page`` proposal of
type ``trust``: *approve* adds its content hash to that list, *reject* leaves it unused, and
neither is offered again.

``files`` and ``branch`` changes name paths on the box that made them: only that box
(``host``) may act on them. A ``page`` change crosses boxes with the memoryfield, so any
box may.

The surface reads and acts on proposals by running this file as a command
(``list``, ``show``, ``approve``, ``approve-share``, ``keep``, ``keep-applied``, ``cancel``,
``reject``); it prints one JSON object.
"""

from __future__ import annotations

import argparse
import difflib
import getpass
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from machine.name import NAME  # noqa: E402
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402 — stdlib: context's contract test loads this file
APPLIED, PENDING = "applied", "pending"
APPROVED, REJECTED, CANCELLED, KEPT = "approved", "rejected", "cancelled", "kept"
OPEN = (APPLIED, PENDING)
KINDS = ("skill", "page", "repo", "code")
#: The marketplace package a shared skill goes into, and how kit describes it.
SHARED_PACKAGE = "learned"
#: shortcut: a box still on the old root may share into this folder, removed in chunk F7.
OLD_SHARED_PACKAGE = "hai-learned"
SHARED_DESCRIPTION = f"Skills the {NAME} learning chain drafted and an owner reviewed and chose to share."
#: A diff past this is cut, with a line saying so: the review shows it, nobody reads more.
MAX_DIFF = 200_000


def proposals_dir() -> Path:
    return Path(pronis_env("PRONIS_PROPOSALS_DIR") or ROOT / ".hai-shared" / "proposals")


def memoryfield_repo() -> Path:
    """The ``hai-memoryfield`` checkout the ``kit`` marketplace lives in."""
    return Path(pronis_env("PRONIS_MEMORYFIELD_REPO") or ROOT / "memoryfield")


def trusted_path() -> Path:
    """Mirrors context ``memoryfield.trusted_path`` (this file may not import it)."""
    return Path(pronis_env("PRONIS_MEMORYFIELD_TRUSTED")
                or Path.home() / ".local" / "state" / "pronis" / "memoryfield-trusted.txt")


def memory_cli() -> list[str]:
    """``hai-memory`` with the field it must open, read when called (never at import)."""
    cli = pronis_env("PRONIS_MEMORY_CLI") or str(ROOT / "context" / ".venv" / "bin" / "hai-memory")
    return [cli]


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write(record: dict) -> None:
    folder = proposals_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{record['id']}.json"
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _udiff(before: str | None, after: str | None, name: str) -> str:
    return "".join(
        difflib.unified_diff(
            (before or "").splitlines(keepends=True),
            (after or "").splitlines(keepends=True),
            fromfile=f"a/{name}" if before is not None else "/dev/null",
            tofile=f"b/{name}" if after is not None else "/dev/null",
        )
    )


def diff_of(change: dict) -> str:
    kind = change["type"]
    if kind == "files":
        text = "".join(_udiff(f.get("before"), f.get("after"), f["path"]) for f in change["files"])
    elif kind == "page":
        page = change["page"]
        text = _udiff(None, f"# {page.get('title', '')}\n\n{page.get('body', page.get('content', ''))}\n", page.get("category", "page"))
    elif kind == "trust":
        text = _udiff(None, change["text"], change["path"])
    elif kind == "branch":
        done = subprocess.run(
            ["git", "-C", change["repo"], "diff", f"{change['base']}...{change['branch']}"],
            capture_output=True, text=True, check=False,
        )
        text = done.stdout if done.returncode == 0 else f"(no diff: {done.stderr.strip()})\n"
    else:
        raise ValueError(f"unknown change type {kind!r}")
    if len(text) > MAX_DIFF:
        text = text[:MAX_DIFF] + f"\n... cut at {MAX_DIFF} characters\n"
    return text


def _apply_files(files: list[dict], side: str) -> None:
    for entry in files:
        path = Path(entry["path"]).expanduser()
        content = entry.get(side)
        if content is None:
            if path.exists():
                path.unlink()
            parent = path.parent
            while parent != parent.parent and parent.exists() and not any(parent.iterdir()):
                parent.rmdir()
                parent = parent.parent
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".hai-tmp")
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(path)


def memory_env() -> dict[str, str]:
    """hai-memory opens only the field it is named. The cockpit runs this file with none
    set, so the default is the one every unit names (as `coder.PAGES` defaults too)."""
    root = pronis_env("PRONIS_MEMORYFIELD_ROOT") or str(ROOT / ".hai-shared" / "memoryfield")
    return {**os.environ, "PRONIS_MEMORYFIELD_ROOT": root}


def _reseed() -> None:
    """Rewrite the memoryfield's skill pages, so a skill just installed has one and the
    learning chain's first look finds it. Detached: the review's click never waits on it,
    and a seed that cannot start leaves the approve standing."""
    try:
        subprocess.Popen(memory_cli() + ["seed"], env=memory_env(), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        print(f"memoryfield reseed did not start: {exc}", file=sys.stderr)


def _run_memory(args: list[str], stdin: str | None = None) -> dict:
    done = subprocess.run(memory_cli() + args, input=stdin, capture_output=True, text=True, check=False,
                          env=memory_env())
    if done.returncode != 0:
        raise RuntimeError(f"hai-memory {args[0]} failed: {(done.stderr or done.stdout).strip()[-400:]}")
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"hai-memory {args[0]} answered no JSON: {done.stdout[-200:]!r}") from exc


def _write_page(change: dict) -> str:
    return str(_run_memory(["write", "-"], json.dumps(change["page"]))["page_id"])


def add(kind: str, title: str, why: str, source: str, change: dict, *,
        state: str | None = None, evidence: dict | None = None, apply: bool = True) -> dict:
    """Record a proposal. Skills and non-code pages are applied at once unless `state`
    says otherwise; repos, code and ``code/`` pages wait. With ``apply`` False an
    applied proposal only records a change its caller already made (the caller holds
    the ``before`` it overwrote)."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}, not {kind!r}")
    if state is None:
        is_code_page = change["type"] == "page" and str(change["page"].get("category", "")).startswith("code/")
        state = PENDING if kind in ("repo", "code") or is_code_page else APPLIED
    if state not in OPEN:
        raise ValueError(f"a new proposal is {OPEN}, not {state!r}")
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime())
    digest = hashlib.sha256(json.dumps(change, sort_keys=True).encode()).hexdigest()[:8]
    record = {
        "id": f"{kind}-{stamp}-{digest}",
        "at": _now(),
        "host": socket.gethostname(),
        "kind": kind,
        "state": state,
        "title": title,
        "why": why,
        "source": source,
        "change": change,
        "diff": diff_of(change),
        "evidence": evidence or {},
        "history": [],
    }
    if state == APPLIED and apply:
        if change["type"] == "files":
            _apply_files(change["files"], "after")
        elif change["type"] == "page":
            record["change"]["page_id"] = _write_page(change)
        else:
            raise ValueError("a branch is never applied unasked: it is pending until approved")
    _write(record)
    return record


def load(proposal_id: str) -> dict:
    if "/" in proposal_id or proposal_id.startswith("."):
        raise ValueError(f"not a proposal id: {proposal_id!r}")
    path = proposals_dir() / f"{proposal_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def listing(*, every: bool = False) -> list[dict]:
    folder = proposals_dir()
    if not folder.is_dir():
        return []
    records = []
    for path in sorted(folder.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if every or record["state"] in OPEN:
            records.append(record)
    return sorted(records, key=lambda r: r["at"])


def _close(record: dict, state: str, note: str = "") -> dict:
    record["history"].append({"at": _now(), "from": record["state"], "to": state, "note": note})
    record["state"] = state
    _write(record)
    return record


def _local(record: dict) -> None:
    if record["change"]["type"] != "page" and record["host"] != socket.gethostname():
        raise PermissionError(
            f"{record['id']} changes files on {record['host']}; act on it there, not here"
        )


def approve(proposal_id: str) -> dict:
    record = load(proposal_id)
    if record["state"] != PENDING:
        raise ValueError(f"{proposal_id} is {record['state']}, and only a pending proposal is approved")
    _local(record)
    change = record["change"]
    if change["type"] == "files":
        _apply_files(change["files"], "after")
        if record["kind"] == "skill":
            _reseed()
    elif change["type"] == "page":
        change["page_id"] = _write_page(change)
    elif change["type"] == "trust":
        page = memoryfield_repo() / change["path"]
        if not page.is_file() or hashlib.sha256(page.read_bytes()).hexdigest() != change["sha"]:
            raise RuntimeError(f"{change['path']} changed or went away since it was offered; nothing trusted")
        listed = trusted_path()
        listed.parent.mkdir(parents=True, exist_ok=True)
        with listed.open("a", encoding="utf-8") as out:
            out.write(change["sha"] + "\n")
    elif change["type"] == "branch":
        head = subprocess.run(
            ["git", "-C", change["repo"], "symbolic-ref", "--short", "HEAD"],
            capture_output=True, text=True, check=False,
        ).stdout.strip()
        if head != change["base"]:
            raise RuntimeError(
                f"the branch checked out is {head!r}, not {change['base']!r}; "
                f"check {change['base']} out in {change['repo']} first"
            )
        done = subprocess.run(
            ["git", "-C", change["repo"], "merge", "--ff-only", change["branch"]],
            capture_output=True, text=True, check=False,
        )
        if done.returncode != 0:
            raise RuntimeError(f"not a fast-forward of {change['base']}: {done.stderr.strip()[-300:]}")
    return _close(record, APPROVED)


#: Mirrors hai-context `memoryfield._GENERIC_NAMES`: a distro's default hostname is no name.
_GENERIC_NAMES = frozenset({
    "localhost", "linux", "ubuntu", "debian", "fedora", "arch", "archlinux", "omarchy",
    "manjaro", "pop-os", "mint", "raspberrypi", "user", "admin", "root",
})


def _private_words() -> list[tuple[str, str]]:
    """Mirrors hai-context `memoryfield._private_words` (this file may not import it): the
    hostname, the username and the owner's own list, read on every check."""
    path = Path(pronis_env("PRONIS_PRIVATE_WORDS")
                or pronis_home("config") / "private-words.txt")
    pairs = [(label, word) for label, word in (("the hostname", socket.gethostname()),
                                               ("the username", getpass.getuser()))
             if word.lower() not in _GENERIC_NAMES]
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    return pairs + [(f"{line.strip()!r} from {path.name}", line.strip())
                    for line in lines if line.strip() and not line.lstrip().startswith("#")]


def _personal(text: str) -> str | None:
    """What in `text` names this box or its owner, which a shared skill must not carry."""
    home = str(Path.home())
    if home not in ("", "/") and home in text:
        return "a home path"
    for label, word in _private_words():
        if word and re.search(rf"(?<![\w.-]){re.escape(word)}(?![\w-])", text, re.IGNORECASE):
            return label
    return None


def _listed(market: Path) -> str:
    """marketplace.json with the shared package listed once, after the other local packages.
    Only that entry is added: refresh.py would re-list *this* box's enabled plugins, and
    on anyone else's box that replaces the owner's list with theirs."""
    path = market / ".claude-plugin" / "marketplace.json"
    listing = json.loads(path.read_text(encoding="utf-8"))
    plugins = listing["plugins"]
    if not any(p.get("name") == SHARED_PACKAGE for p in plugins):
        local = [i for i, p in enumerate(plugins) if str(p.get("source", "")).startswith("./plugins/")]
        entry = {"name": SHARED_PACKAGE, "description": SHARED_DESCRIPTION, "source": f"./plugins/{SHARED_PACKAGE}"}
        plugins.insert(local[-1] + 1 if local else 0, entry)
    return json.dumps(listing, indent=2, ensure_ascii=False) + "\n"


def approve_share(proposal_id: str) -> dict:
    """Approve a pending skill and publish it in kit's ``learned`` package.
    Everything that could refuse is checked before anything is written; the share is
    committed before the install, and a commit that fails takes its files back out."""
    record = load(proposal_id)
    change = record["change"]
    if record["state"] != PENDING or record["kind"] != "skill" or change["type"] != "files":
        raise ValueError(f"{proposal_id} is a {record['state']} {record['kind']}, and only a pending skill is shared")
    if record.get("offered"):
        raise ValueError(f"{proposal_id} came from kit: it is shared already")
    _local(record)
    skill_md = min((Path(f["path"]) for f in change["files"] if Path(f["path"]).name == "SKILL.md"),
                   key=lambda p: len(p.parts), default=None)
    if skill_md is None:
        raise ValueError(f"{proposal_id} carries no SKILL.md")
    folder = skill_md.parent
    for entry in change["files"]:
        if entry.get("after") is not None and (found := _personal(entry["after"])):
            raise ValueError(f"{Path(entry['path']).name} holds {found}: personal data is never shared")
    market = memoryfield_repo()
    if not (market / ".claude-plugin" / "marketplace.json").is_file():
        raise RuntimeError(f"no kit marketplace at {market}")
    if subprocess.run(["git", "-C", str(market), "config", "--bool", "--get", "hai.push"],
                      capture_output=True, text=True, check=False).stdout.strip() == "false":
        raise RuntimeError("this box may not publish to hai-memoryfield (hai.push is false)")

    shared = f"plugins/{SHARED_PACKAGE}/skills/{folder.name}"
    target = market / shared
    after = {str(Path(e["path"]).relative_to(folder)): e["after"] for e in change["files"] if e.get("after") is not None}
    old = {str(p.relative_to(target)) for p in target.rglob("*") if p.is_file()} if target.is_dir() else set()
    manifest = market / "plugins" / SHARED_PACKAGE / ".claude-plugin" / "plugin.json"
    writes = [{"path": str(target / rel), "after": after.get(rel)} for rel in sorted(old | set(after))]
    writes.append({"path": str(market / ".claude-plugin" / "marketplace.json"), "after": _listed(market)})
    if not manifest.exists():
        writes.append({"path": str(manifest), "after": json.dumps(
            {"name": SHARED_PACKAGE, "description": SHARED_DESCRIPTION}, indent=2) + "\n"})
    for w in writes:
        path = Path(w["path"])
        w["before"] = path.read_text(encoding="utf-8") if path.is_file() else None
    _apply_files(writes, "after")
    paths = [str(Path(w["path"]).relative_to(market)) for w in writes]
    try:
        for args in (["add", "-A", "--", *paths],
                     ["commit", "-q", "-m", f"share({SHARED_PACKAGE}): {folder.name}", "--", *paths]):
            done = subprocess.run(["git", "-C", str(market), *args], capture_output=True, text=True, check=False)
            if done.returncode != 0:
                raise RuntimeError(f"git {args[0]} in hai-memoryfield failed: {(done.stderr or done.stdout).strip()[-300:]}")
    except RuntimeError:
        _apply_files(writes, "before")
        subprocess.run(["git", "-C", str(market), "reset", "-q", "--", *paths], capture_output=True, check=False)
        raise
    record = approve(proposal_id)
    record["shared"] = shared
    _write(record)
    return record


def agent_skills() -> Path:
    """Where this box's agents read skills, the folder an approved drafted skill lands in."""
    return Path(pronis_env("PRONIS_AGENT_SKILLS") or Path.home() / ".agents" / "skills")


def offer_shared() -> list[dict]:
    """Offer each skill in ``learned`` (or the old ``hai-learned``) that this box lacks as a pending skill proposal.
    A skill already installed, or offered or shared on this host before in any state, is
    left alone, so a rejected offer never comes back. Offering writes no skill file."""
    host = socket.gethostname()
    # An offer made from the old folder counts for the same skill in the new one.
    seen = {(r.get("offered") or r.get("shared") or "").replace(f"/{OLD_SHARED_PACKAGE}/", f"/{SHARED_PACKAGE}/")
            for r in listing(every=True) if r["host"] == host}
    found: dict[str, tuple[str, Path]] = {}
    for package in (SHARED_PACKAGE, OLD_SHARED_PACKAGE):
        for skill_md in sorted((memoryfield_repo() / "plugins" / package / "skills").glob("*/SKILL.md")):
            found.setdefault(skill_md.parent.name, (package, skill_md.parent))
    offered = []
    for name, (package, folder) in sorted(found.items()):
        shared, installed = f"plugins/{package}/skills/{name}", agent_skills() / name
        if shared.replace(f"/{OLD_SHARED_PACKAGE}/", f"/{SHARED_PACKAGE}/") in seen or installed.exists():
            continue
        try:
            files = [{"path": str(installed / p.relative_to(folder)), "before": None,
                      "after": p.read_text(encoding="utf-8")}
                     for p in sorted(folder.rglob("*")) if p.is_file()]
        except UnicodeDecodeError:
            print(f"{folder.name}: holds a file that is not text, not offered", file=sys.stderr)
            continue
        record = add("skill", folder.name, "shared through kit", "kit",
                     {"type": "files", "files": files}, state=PENDING)
        record["offered"] = shared
        _write(record)
        offered.append(record)
    return offered


def _committer(path: Path) -> str:
    """The account the last commit of `path` names: whatever its writer set, so a hint only."""
    done = subprocess.run(["git", "-C", str(memoryfield_repo()), "log", "-1", "--format=%an", "--", str(path)],
                          check=False, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return done.stdout.strip() if done.returncode == 0 else ""


def offer_pages() -> list[dict]:
    """Offer each shared page this box does not trust as a pending card. Before context has
    begun the list (it trusts every page present on its first look), nothing is offered.
    A pending card for an older version of a page closes when the new version is offered."""
    listed, pages = trusted_path(), memoryfield_repo() / "pages"
    if not listed.exists() or not pages.is_dir():
        return []
    trusted = set(listed.read_text(encoding="utf-8").split())
    host = socket.gethostname()
    mine = [r for r in listing(every=True) if r["host"] == host and r.get("offered_page")]
    seen = {r["offered_page"] for r in mine}
    offered = []
    for path in sorted(pages.rglob("*.md")):
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        if sha in trusted or sha in seen:
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        rel = str(path.relative_to(memoryfield_repo()))
        for old in mine:
            if old["state"] == PENDING and old["change"].get("path") == rel:
                _close(old, CANCELLED, "the page changed; a new card offers this version")
        title = next((line.split(":", 1)[1].strip().strip('"') for line in text.splitlines()
                      if line.startswith("title:")), path.stem)
        who = _committer(path)
        why = (f"Written on another box{f', committed as {who}' if who else ''}. Your agents do not "
               "use it until you approve it. Reject is final for this version of the page.")
        record = add("page", title, why, "memoryfield",
                     {"type": "trust", "path": rel, "sha": sha, "text": text, "committer": who},
                     state=PENDING)
        record["offered_page"] = sha
        _write(record)
        offered.append(record)
    return offered


def keep(proposal_id: str) -> dict:
    """Close an applied change as it stands. Nothing is written, so any box may keep it."""
    record = load(proposal_id)
    if record["state"] != APPLIED:
        raise ValueError(f"{proposal_id} is {record['state']}, and only an applied proposal is kept")
    return _close(record, KEPT)


def keep_applied() -> list[dict]:
    """Keep every applied change at once: the review's way to clear what it has read."""
    return [_close(r, KEPT) for r in listing() if r["state"] == APPLIED]


def cancel(proposal_id: str) -> dict:
    record = load(proposal_id)
    if record["state"] != APPLIED:
        raise ValueError(f"{proposal_id} is {record['state']}, and only an applied proposal is cancelled")
    _local(record)
    change = record["change"]
    if change["type"] == "files":
        _apply_files(change["files"], "before")
    elif change["type"] == "page":
        if change.get("page_id"):
            _run_memory(["delete", change["page_id"]])
    return _close(record, CANCELLED)


def reject(proposal_id: str) -> dict:
    record = load(proposal_id)
    if record["state"] != PENDING:
        raise ValueError(f"{proposal_id} is {record['state']}, and only a pending proposal is rejected")
    return _close(record, REJECTED)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Every change the machine proposes (D.83).")
    sub = parser.add_subparsers(dest="command", required=True)
    shown = sub.add_parser("list", help="open proposals, oldest first")
    shown.add_argument("--all", action="store_true", help="closed ones too")
    for name in ("show", "approve", "approve-share", "keep", "cancel", "reject"):
        sub.add_parser(name).add_argument("id")
    sub.add_parser("keep-applied", help="keep every applied proposal")
    sub.add_parser("offer-shared", help="offer the learned skills this box lacks")
    sub.add_parser("offer-pages", help="offer the shared pages this box does not trust yet")
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            out: dict = {"host": socket.gethostname(), "proposals": listing(every=args.all)}
        elif args.command == "keep-applied":
            out = {"kept": [r["id"] for r in keep_applied()]}
        elif args.command == "offer-shared":
            out = {"offered": [r["id"] for r in offer_shared()]}
        elif args.command == "offer-pages":
            out = {"offered": [r["id"] for r in offer_pages()]}
        else:
            action = {"show": load, "approve": approve, "approve-share": approve_share, "keep": keep,
                      "cancel": cancel, "reject": reject}[args.command]
            out = {"proposal": action(args.id)}
    except (OSError, ValueError, RuntimeError, PermissionError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
