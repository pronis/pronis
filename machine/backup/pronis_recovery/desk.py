"""Private state and optimistic review. A decision is not authority to execute a command."""

import contextlib
import fcntl
import hashlib
import json
import os
import secrets
import re
import shutil
import stat
import tempfile
import time
from pathlib import Path

from . import lifecycle, policy
from .policy import require


def root():
    return Path.home().resolve() / ".local/state/pronis/backup"


def private(path, directory=False):
    s = path.lstat()
    require(path.resolve() == path and s.st_uid == os.getuid() and not s.st_mode & 0o077 and
            (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1),
            "Use owner-only files and directories without links.")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def store(state, filename="desk-v2.json"):
    with tempfile.NamedTemporaryFile(dir=root(), delete=False) as out:
        out.write(json.dumps(state, sort_keys=True).encode())
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, root() / filename)
    fd = os.open(root(), os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def reap(expected=None):
    # No glob, no owner restores. A replaced directory is not ours to erase.
    receipt = root() / "scratch.json"
    if not os.path.lexists(receipt):
        return
    private(root(), True)
    private(receipt)
    with receipt.open("rb") as record:
        try:
            fcntl.flock(record, fcntl.LOCK_EX if expected else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Busy from exc
        if receipt.exists() and os.path.samestat(receipt.stat(), os.fstat(record.fileno())):
            _discard(receipt, json.load(record), expected)


def _discard(receipt, recorded, expected):
    name, device, inode = recorded
    if expected and name != expected:
        return
    require(re.fullmatch(r"run-[a-z0-9_]{8}", name), "Check interrupted scratch state.")
    path = root() / name
    if os.path.lexists(path):
        private(path, True)
        info = path.stat()
        require((info.st_dev, info.st_ino) == (device, inode), "Scratch directory changed. Inspect it privately.")
        shutil.rmtree(path)
    receipt.unlink()


class Busy(BlockingIOError):
    """Only contention on the desk lock, not an I/O failure during a backup."""


@contextlib.contextmanager
def locked():
    base = root()
    require(base.resolve() == base, "State cannot use links.")
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    private(base, True)
    with os.fdopen(os.open(base / "lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+") as lock:
        private(base / "lock")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Busy from exc
        reap()
        path = base / "desk-v2.json"
        old = base / "state.json"
        if not os.path.lexists(path) and os.path.lexists(old):
            private(old)
            # Both versions take this lock. The old timer can only read
            # state.json; it must never inherit new execution permission.
            os.replace(old, path)
        if os.path.lexists(path):
            private(path)
            state = json.loads(path.read_bytes())
            if "wallets" in state.get("answers", {}) or state.get("hints"):
                # Never reinterpret old decisions as consent. Preserve repository
                # locations and recovery references, not the retired interview.
                state = {k: v for k, v in state.items() if k in (
                    "client", "repos", "snapshots", "summaries", "second_summaries", "paused", "schedule")}
                state.update(revision=secrets.token_hex(16), choices={},
                             interrupted=bool(state.pop("schedule", None)), legacy=True)
                store(state)
            yield state
        else:
            yield {"revision": "", "choices": {}}


def report(state):
    if "answers" in state:
        return policy.plan(state["answers"])
    return {}


def review_id(state, plan):
    return digest([state["answers"], plan])


def approved(state):
    plan = report(state)
    return bool(plan and not plan["blocks"] and state.get("review") == review_id(state, plan) and
                state["choices"] == dict.fromkeys(plan["risks"], "accept"))


def secondary_status(state, now):
    """Use the oldest data in this copy, never the timestamps of a newer primary."""
    record = state.get("secondary", {}).copy()
    if not record:
        return {}
    # Older records did not retain export times. Reuse them only for the exact
    # originating snapshot; a newer primary says nothing about an absent disk.
    if ("exports" not in record and state.get("second_origin") and
            state["second_origin"] == state["snapshots"]["primary"]):
        record["exports"] = state["proof"].get("exports", {}).copy()
    exports = record.get("exports", {})
    unknown = any(str(i) in record.get("sets", {}) and item["method"] == "export" and str(i) not in exports
                  for i, item in enumerate(state["answers"]["sets"], 1))
    fallback = [record["coverage"][n]["effective"] for n in record.get("missing", [])
                if n in record.get("coverage", {})]
    times = [record["captured"], *exports.values(), *fallback]
    invalid = any(at > now for at in (*times, record["checked"], record["full"]))
    oldest = min(times)
    hours = policy.goals(state["answers"])["offsiteHours"]
    due = oldest + hours * 3600
    uncertain = invalid or unknown
    return dict(record, effective=None if uncertain else oldest, windowHours=hours, clockInvalid=invalid,
                freshnessUnknown=unknown, due=None if uncertain else due, overdue=now > due,
                ageHours=None if uncertain else int((now - oldest) // 3600))


def view(state) -> dict:
    result = {k: state[k] for k in ("revision", "answers", "choices") if k in state}
    proof = state.get("proof", {})
    now = time.time()
    secondary = secondary_status(state, now)
    alerts = ["automation-interrupted"] if state.get("interrupted") else []
    if state.get("second_pending", {}).get("attempts", 0) >= 3:
        alerts.append("second-retry-held")
    if state.get("pending"):
        result["attempt"] = digest(state["pending"])
        alerts.append("retry-held" if state["pending"]["attempts"] >= 3 else "verification-pending")
    if state.get("legacy"):
        alerts.append("review-legacy-timer")
    missing = set(proof.get("missing", [])) | set(state.get("unavailable", []))
    if missing:
        alerts.append("partial")
    result["coverage"] = {n: dict(row, missing=n in missing, due=row["effective"] + state["answers"]["rpo"] * 3600)
                          for n, row in state.get("coverage", {}).items()}
    if not proof:
        alerts.append("not-proven")
    else:
        age = now - proof["captured"]
        if proof["checked"] > now or proof.get("full", 0) > now:
            alerts.append("primary-clock-invalid")
        if age < 0 or age > 3600 * state["answers"]["rpo"]:
            alerts.append("stale")
        if any(not 0 <= now - at <= 3600 * state["answers"]["rpo"] for at in proof.get("exports", {}).values()):
            alerts.append("export-stale")
        if proof["checked"] - proof["captured"] > 3600 * state["answers"]["rto"]:
            alerts.append("check-exceeds-recovery-goal")
        if secondary:
            if secondary.get("missing"):
                alerts.append("second-partial")
            if state["second_origin"] != state["snapshots"]["primary"]:
                alerts.append("second-behind")
            if secondary["freshnessUnknown"]:
                alerts.append("second-freshness-unknown")
            if secondary["clockInvalid"]:
                alerts.append("second-clock-invalid")
            if secondary["overdue"]:
                alerts.append("second-overdue")
            if secondary["clockInvalid"] or not secondary["checked"] <= state.get("away", 0) <= now:
                alerts.append("offsite-unconfirmed")
            if now - secondary["full"] >= 30 * 86400:
                alerts.append("second-full-check-due")
            if state.get("second_failure"):
                alerts.append("second-refresh-failed")
        elif state["answers"]["second"] != "none" and (
                "second" not in proof["verified"] or state.get("away", 0) < proof["checked"]):
            alerts.append("offsite-unconfirmed")
        if now - proof.get("full", proof["checked"]) >= 30 * 86400:
            alerts.append("full-check-due")
        if not 0 <= now - state.get("drill", 0) <= 90 * 86400:
            alerts.append("owner-drill-due")
        if not state.get("schedule"):
            alerts.append("not-scheduled")
        else:
            if not 0 <= now - state.get("automaticCheck", 0) < 1800:
                alerts.append("timer-unseen")
            if not 0 <= now - state.get("automatic", 0) <= state["answers"]["rpo"] * 3600:
                alerts.append("automatic-backup-unseen")
    if state.get("failure"):
        alerts.append(state["failure"])
    evidence = [state["revision"], proof, state.get("snapshots"), state.get("second_generation"),
                state.get("second_origin"), state.get("secondary")]
    valid = (proof and not missing and not state.get("failure") and not state.get("second_failure")
             and not secondary.get("clockInvalid") and not secondary.get("freshnessUnknown"))
    token = digest(evidence) if valid else None
    result["secondary"] = secondary
    result["lastRestored"] = state.get("lastRestored", {})
    armable = (proof and "primary" in proof["verified"] and not state.get("second_failure")
               and not {"stale", "export-stale", "second-behind", "second-overdue", "primary-clock-invalid"}.intersection(alerts))
    arm_token = token
    if token and state.get("pauseEpoch"):
        arm_token = digest([token, state["pauseEpoch"]])
    result["refresh"] = digest(["refresh", evidence]) if result["secondary"] else None
    result["evidence"] = {k: state[k] for k in ("drill", "away", "heartbeat") if k in state}
    plan = report(state)
    accepted = approved(state)
    life = lifecycle.describe(state, accepted, alerts, now)
    result["lifecycle"] = life
    if life["armed"] and life["timer"] != "active":
        alerts.append("timer-" + life["timer"])
    return dict(result, schema=policy.SCHEMA, plan=plan, goals=plan.get("goals", {}), approved=accepted,
                proof=proof, alerts=alerts, evidenceTicket=token, arm=arm_token if armable else None, scheduled=bool(state.get("schedule")))


def request(message):
    with locked() as state:
        action = message.get("action")
        if action == "status":
            return view(state)
        require(message.get("revision") == state["revision"], "Another change arrived. Refresh and review again.")
        if action in ("away", "drill"):
            require(message.get("proof") and message["proof"] == view(state)["evidenceTicket"],
                    "Check the latest proof before recording a rehearsal.")
            require(action != "away" or state.get("secondary") or "second" in state["proof"]["verified"], "No verified second copy.")
            state[action] = int(time.time())
            store(state)
            return view(state)
        if action == "pause":
            state.pop("interrupted", None)
            state.pop("request", None)
            state["paused"] = True
            # Revoke any previously displayed approval, even on a repeated pause.
            state["pauseEpoch"] = secrets.token_hex(16)
            state.pop("schedule", None)
            state.pop("heartbeat", None)
            store(state)
            return view(state)
        if action == "decide":
            plan = report(state)
            choices = message.get("choices")
            require(plan and isinstance(choices, dict) and choices.keys() == plan["risks"].keys() and
                    all(v in ("accept", "defer") for v in choices.values()), "Answer each risk separately.")
            if choices == state["choices"] and state.get("review") == review_id(state, plan):
                return view(state)
            state.update(choices=choices, review=review_id(state, plan))
        elif action == "plan":
            if state.get("answers") and digest(message.get("answers")) == digest(state["answers"]):
                return view(state)
            state["answers"] = message.get("answers")
            policy.plan(state["answers"])
            state.update(choices={}, review=None)
        else:
            raise ValueError("Unknown action.")
        if state.get("schedule"):
            state["interrupted"] = True
        state["revision"] = secrets.token_hex(16)
        for k in ("proof", "deployment", "schedule", "request", "pending", "handoffs", "coverage", "unavailable", "second_pending", "lastRestored", "failure", "away", "drill", "heartbeat",
                  "secondary", "second_origin", "second_generation", "second_failure", "pauseEpoch", "prepared", "automatic", "automaticCheck"):
            state.pop(k, None)
        store(state)
        return view(state)