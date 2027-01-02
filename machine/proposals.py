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
  `memory_write` takes. Approving writes it through ``pronis-memory write``. Cancelling an applied page
  deletes it through ``pronis-memory delete <page_id>``, so the removal reaches every box.
- ``branch``: ``{"repo", "branch", "base"}``. Approving fast-forwards ``base`` to the
  branch in that checkout, and refuses when that is not a fast-forward. Rejecting leaves
  the branch where it is, so nothing the lane produced is deleted on a click.
- ``lesson``: ``{"bot", "text", "quote"}``. One sentence a talk taught the assistant, with the
  person's own words it rests on. Approving adds it to the remembered facts of the assistant
  (``bot`` empty) or of that room bot alone (`facts_path`); cancelling takes it out again. It
  waits for the owner, except when someone the bot's owner listed said yes in the room
  (``confirm``): it is then applied, and the review still shows it.

A pending skill may also be *approved and shared*: installed here like any approve,
and copied into the ``learned`` package of the ``kit`` marketplace
(``memoryfield/plugins/``), committed there, so git_sync publishes it to every
box and to anyone who installs ``learned@kit``. On every other box, ``offer-shared``
(the ``offer-shared-skills`` job) turns each skill in that package which the box has neither
installed nor been offered into a pending skill proposal: offered, never installed unasked.

``files`` and ``branch`` changes name paths on the box that made them: only that box
(``host``) may act on them. A ``page`` change crosses boxes with the memoryfield, so any
box may.

The surface reads and acts on proposals by running this file as a command
(``list``, ``show``, ``approve``, ``approve-share``, ``keep``, ``keep-applied``, ``cancel``,
``reject``, ``lesson``, ``confirm``); it prints one JSON object.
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

from machine import box_paths  # noqa: E402
from machine.addons.addons import switched_off  # noqa: E402
from machine.name import NAME  # noqa: E402
from machine.pronis_env import env as pronis_env, home as pronis_home  # noqa: E402 — stdlib: context's contract test loads this file
APPLIED, PENDING = "applied", "pending"
APPROVED, REJECTED, CANCELLED, KEPT = "approved", "rejected", "cancelled", "kept"
OPEN = (APPLIED, PENDING)
KINDS = ("skill", "page", "repo", "code", "lesson")
#: The marketplace package a shared skill goes into, and how kit describes it.
SHARED_PACKAGE = "learned"
SHARED_DESCRIPTION = f"Skills the {NAME} learning chain drafted and an owner reviewed and chose to share."
#: A diff past this is cut, with a line saying so: the review shows it, nobody reads more.
MAX_DIFF = 200_000


def proposals_dir() -> Path:
    return Path(pronis_env("PRONIS_PROPOSALS_DIR") or box_paths.shared(ROOT, "proposals"))


def memoryfield_repo() -> Path:
    """The ``memoryfield`` checkout the ``kit`` marketplace lives in."""
    return Path(pronis_env("PRONIS_MEMORYFIELD_REPO") or ROOT / "memoryfield")


def memory_cli() -> list[str]:
    """``pronis-memory`` with the field it must open, read when called (never at import)."""
    cli = pronis_env("PRONIS_MEMORY_CLI") or str(ROOT / "context" / ".venv" / "bin" / "pronis-memory")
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
    elif kind == "branch":
        done = subprocess.run(
            ["git", "-C", change["repo"], "diff", f"{change['base']}...{change['branch']}"],
            # a fork's files need not be UTF-8 (lane run 41's had Latin-1); the review only shows them
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        text = done.stdout if done.returncode == 0 else f"(no diff: {done.stderr.strip()})\n"
    elif kind == "lesson":
        return ""  # its one sentence is the title, its quote the reason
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
        tmp = path.with_name(path.name + ".pronis-tmp")
        tmp.write_text(content, encoding="utf-8")
        tmp.replace(path)


def memory_env() -> dict[str, str]:
    """pronis-memory opens only the field it is named. The cockpit runs this file with none
    set, so the default is the one every unit names (as `coder.PAGES` defaults too)."""
    root = pronis_env("PRONIS_MEMORYFIELD_ROOT") or str(box_paths.shared(ROOT, "memoryfield"))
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
        raise RuntimeError(f"pronis-memory {args[0]} failed: {(done.stderr or done.stdout).strip()[-400:]}")
    try:
        return json.loads(done.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"pronis-memory {args[0]} answered no JSON: {done.stdout[-200:]!r}") from exc


def _write_page(change: dict) -> str:
    return str(_run_memory(["write", "-"], json.dumps(change["page"]))["page_id"])


#: A bot's name as `bots.toml` allows it: it becomes a folder.
_BOT = re.compile(r"[A-Za-z0-9_-]+")
#: Lessons waiting at once, all talks together: past it nothing is added until the owner has looked,
#: so a busy room cannot bury the review. Set with PRONIS_LESSONS_WAITING.
LESSONS_WAITING = 40


def facts_path(bot: str) -> Path:
    """The fact store a lesson goes to: the engine's own for the assistant, a room bot's beside it.
    A bot's is never the assistant's, which every private prompt reads."""
    if bot and not _BOT.fullmatch(bot):
        raise ValueError(f"not a bot name: {bot!r}")
    explicit = pronis_env("PRONIS_FACTS_PATH")
    main = Path(explicit) if explicit else Path(
        os.environ.get("OPENJARVIS_HOME") or Path.home() / ".openjarvis") / "memory_facts.jsonl"
    return main.parent / "bots" / bot / main.name if bot else main


def _fact_store(bot: str):
    from openjarvis.memory.store import LocalFactStore  # the engine's venv, which runs this file

    path = facts_path(bot)
    path.parent.mkdir(parents=True, exist_ok=True)
    return LocalFactStore(path)


def _learn(change: dict) -> None:
    from openjarvis.memory.store import TRUST_TRUSTED

    _fact_store(change["bot"]).add_with_trust(change["text"], source="lesson", trust=TRUST_TRUSTED)


def _unlearn(change: dict) -> None:
    store = _fact_store(change["bot"])
    for i, fact in reversed(list(enumerate(store.list()))):
        if fact.text == change["text"]:
            store.forget(i, fact.text)


def _alike(a: str, b: str) -> bool:
    """The same lesson in nearly the same words: a correction made twice is one card."""
    one, two = (set(re.findall(r"\w+", t.casefold())) for t in (a, b))
    return bool(one and two) and len(one & two) / len(one | two) >= 0.75


def add_lesson(bot: str, text: str, quote: str, who: str, source: str) -> dict | None:
    """Put one lesson up for the owner's yes; None when it is known, was decided before (a refused
    one never comes back) or too many wait already."""
    facts_path(bot)
    text, quote = " ".join(text.split()), " ".join(quote.split())
    if not text or not quote:
        raise ValueError("a lesson has a text and the words it rests on")
    earlier = [r for r in listing(every=True) if r["change"]["type"] == "lesson"]
    known = [r["change"]["text"] for r in earlier if r["change"]["bot"] == bot]
    if any(_alike(text, t) for t in [*known, *(f.text for f in _fact_store(bot).list())]):
        return None
    if sum(r["state"] == PENDING for r in earlier) >= int(pronis_env("PRONIS_LESSONS_WAITING") or LESSONS_WAITING):
        return None
    return add("lesson", text, f"{who or 'You'} said: “{quote}”" + (f" (to the {bot} bot)" if bot else ""),
               source, {"type": "lesson", "bot": bot, "text": text, "quote": quote}, state=PENDING)


def confirm(proposal_id: str) -> dict:
    """A yes given in the room: the lesson is live, and the owner's review still shows it."""
    record = load(proposal_id)
    if record["state"] != PENDING or record["kind"] != "lesson":
        raise ValueError(f"{proposal_id} is a {record['state']} {record['kind']}, and only a pending lesson is confirmed")
    _local(record)
    _learn(record["change"])
    return _close(record, APPLIED, "confirmed in the room")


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
        elif change["type"] == "lesson":
            _learn(change)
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
    records = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(folder.glob("*.json"))]
    # A page a later write replaced is gone; the review shows only the replacing write.
    replaced = {r["change"]["page"].get("replaces") for r in records if r["change"]["type"] == "page"}
    replaced.discard(None)
    replaced.discard("")
    records = [r for r in records if every or (
        r["state"] in OPEN and r["change"].get("page_id") not in replaced)]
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
    elif change["type"] == "lesson":
        _learn(change)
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


#: Mirrors context `memoryfield._GENERIC_NAMES`: a distro's default hostname is no name.
_GENERIC_NAMES = frozenset({
    "localhost", "linux", "ubuntu", "debian", "fedora", "arch", "archlinux", "omarchy",
    "manjaro", "pop-os", "mint", "raspberrypi", "user", "admin", "root",
})


def _private_words() -> list[tuple[str, str]]:
    """Mirrors context `memoryfield._private_words` (this file may not import it): the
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
        raise RuntimeError("this box may not publish to memoryfield (hai.push is false)")
    if switched_off("memory"):
        raise RuntimeError("Shared memory is off on this box: switch it on in the Marketplace to share a skill")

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
                raise RuntimeError(f"git {args[0]} in memoryfield failed: {(done.stderr or done.stdout).strip()[-300:]}")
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
    """Offer each skill in ``learned`` that this box lacks as a pending skill proposal.
    A skill already installed, or offered or shared on this host before in any state, is
    left alone, so a rejected offer never comes back. Offering writes no skill file."""
    host = socket.gethostname()
    seen = {r.get("offered") or r.get("shared") or "" for r in listing(every=True) if r["host"] == host}
    offered = []
    for skill_md in sorted((memoryfield_repo() / "plugins" / SHARED_PACKAGE / "skills").glob("*/SKILL.md")):
        folder = skill_md.parent
        shared, installed = f"plugins/{SHARED_PACKAGE}/skills/{folder.name}", agent_skills() / folder.name
        if shared in seen or installed.exists():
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
    elif change["type"] == "lesson":
        _unlearn(change)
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
    for name in ("show", "approve", "approve-share", "keep", "cancel", "reject", "confirm"):
        sub.add_parser(name).add_argument("id")
    sub.add_parser("keep-applied", help="keep every applied proposal")
    sub.add_parser("offer-shared", help="offer the learned skills this box lacks")
    sub.add_parser("lesson", help="propose lessons: a JSON list of {bot, text, quote, who, source} on stdin")
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            out: dict = {"host": socket.gethostname(), "proposals": listing(every=args.all)}
        elif args.command == "keep-applied":
            out = {"kept": [r["id"] for r in keep_applied()]}
        elif args.command == "offer-shared":
            out = {"offered": [r["id"] for r in offer_shared()]}
        elif args.command == "lesson":
            out = {"proposals": [r for row in json.load(sys.stdin) if (r := add_lesson(
                *(str(row.get(k) or "") for k in ("bot", "text", "quote", "who", "source"))))]}
        else:
            action = {"confirm": confirm, "show": load, "approve": approve, "approve-share": approve_share, "keep": keep,
                      "cancel": cancel, "reject": reject}[args.command]
            out = {"proposal": action(args.id)}
    except (OSError, ValueError, RuntimeError, PermissionError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
