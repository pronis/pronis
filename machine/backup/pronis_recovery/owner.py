"""Private owner files and portable recovery instructions."""

import os
import re
import secrets
import time
from datetime import datetime, timezone

from . import desk
from .policy import require


def create(path, data, *, dir_fd=None):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=dir_fd), "w") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def attest(state, recipe):
    state["prepared"] = state["revision"]
    state["offline"] = desk.digest([recipe["revision"], recipe["keys"]])
    desk.store(state)


def _utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def fallback(number, prior):
    if not prior:
        return "; no earlier point recorded"
    check = "restored and compared" if prior["restored"] else "metadata only"
    return (f"; restore set {number} separately from `{prior['snapshot']}` · data {_utc(prior['effective'])}"
            f" · older set: {check}")


def kit():
    """Allow-list fields, not redaction: no input paths, credentials, choices or private cards."""
    with desk.locked() as state:
        require(state.get("proof") and desk.approved(state), "Prove the current plan first.")
        x = state["answers"]
        plan = desk.report(state)
        client = state["client"]
        require(re.fullmatch(r"client-[0-9a-f]{24}", client))
        lines = ["# Private recovery card", "", f"Client directory: `{client}`. Prepared {_utc(time.time())}.",
                 f"Primary goal: {x['rpo']} h of loss; resume within {x['rto']} hours. Not a guarantee.",
                 f"Site loss: {plan['losses']['site']}",
                 "Helper: ______   Clean machine: ______   App versions and restore order: ______",
                 "Keep this card offline. Do not write passwords on it. Check for newer healthy snapshots.",
                 "Keep each key file on separate encrypted storage away from its repository. Test access without",
                 "the original computer. Without the matching key you cannot recover the files.", ""]
        for name, snapshot in state["snapshots"].items():
            require(name in ("primary", "second") and re.fullmatch("[0-9a-f]{64}", snapshot))
            record = state["proof"] if name == "primary" else state["secondary"]
            previous = state.get("lastRestored", {}).get(name)
            restored = name in record.get("verified", []) if name == "primary" else record.get("restored")
            lines.extend([f"## {name.title()} · captured {_utc(record['captured'])}",
                          f"Restore compared: {_utc(record['full'])}." if restored else "This generation: metadata only.",
                          f"Snapshot: `{snapshot}`", f"Last full check of this destination: {_utc(record['full'])}.",
                          f"Last byte-checked snapshot: `{previous}`" if previous else "Check your previous recovery card.",
                          "Storage location: ______   Pairing / mount instructions: ______",
                          "Independent credential retrieval: ______   Physical custody checked: ______", ""])
        second = desk.secondary_status(state, time.time())
        if second:
            if second["clockInvalid"]:
                lines.append("Check clock: second copy timestamps are in the future. Age and deadline unknown.")
            elif second["freshnessUnknown"]:
                lines.append("Second copy freshness unknown. Refresh and verify before relying on it.")
            else:
                lines.append(f"Second copy data: {second['ageHours']} h old at issue; "
                             f"due {_utc(second['due'])}." + (" Already overdue." if second["overdue"] else ""))
                for number, at in second.get("exports", {}).items():
                    lines.append(f"Set {number} · oldest export in second copy: {_utc(at)}.")
        lines.extend(["", "## Contents and gaps", ""])
        exports = state["proof"].get("exports", {})
        if any(s["method"] == "export" for s in x["sets"]):
            lines.extend(["A transfer covers only exported files, not the phone or a live service.",
                          "A service rebuild needs its own consistent data, configuration and database.", ""])
        for number, item in enumerate(x["sets"], 1):
            covered = number in plan["required"]
            scope = item["method"] if covered else "NOT CAPTURED — arrange separate recovery"
            if item["method"] == "export" and str(number) in state["proof"].get("sets", {}):
                stamp = exports.get(str(number))
                cutoff = _utc(stamp) if stamp is not None else "unknown — check before relying on it"
                lines.append(f"Set {number} · primary export as of {cutoff}.")
            if str(number) in state["proof"].get("missing", []):
                prior = state.get("coverage", {}).get(str(number))
                scope = "NOT in latest primary" + fallback(number, prior)
            if str(number) in second.get("missing", []):
                prior = second.get("coverage", {}).get(str(number))
                scope += "; NOT in latest second copy" + fallback(number, prior)
            lines.append(f"- Set {number} · device {item['device']} · {item['kind']} · {item['loss']}: {scope}. Details: ______")
        for i in range(1, len(x["devices"]) + 1):
            if not any(x["sets"][k - 1]["device"] == i for k in plan["required"]):
                lines.append(f"- Device {i}: no automatic coverage.")
        lines.extend(["", "## On a trusted clean machine", "",
                      "Isolate the old machine. Recover access to storage and the independent password first.",
                      "Install trusted Restic. Set REPO to the directory containing config, KEY to its private password file,",
                      "and ID to the chosen full snapshot ID from before the incident. Stop on errors; try the other copy.",
                      "Never initialise, repair or restore over originals. List the numbered sets before restoring.",
                      "Use a new empty directory for each ID. For missing sets or deleted files, repeat with an older ID.",
                      "Replace these example paths and ID. Use primary.key for primary, second.key for second if present.",
                      "Never paste a password. Run each line separately and stop if a check fails.",
                      "", "```sh", "umask 077", f'REPO="/mounted/backup/{client}"', 'KEY="/separate/private/primary.key"',
                      'restic -r "$REPO" -p "$KEY" snapshots', 'restic -r "$REPO" -p "$KEY" check --read-data',
                      'ID="chosen-snapshot-id"', 'restic -r "$REPO" -p "$KEY" ls "$ID"',
                      'OUT=$(mktemp -d "$HOME/recovery.XXXXXXXX") || exit 1',
                      'restic -r "$REPO" -p "$KEY" restore "$ID" --target "$OUT" --verify', "```", "",
                      "Check numbered folders. Test database.sqlite using SQLite integrity_check on a copy.",
                      "Recreate app dependencies, import exports into clean profiles with sync off, check missing items,",
                      "then switch over only after verification. Account recovery and unexported changes are separate.",
                      "Last successful rehearsal: ______   Elapsed: ______   Missing: ______", ""])
        path = desk.root() / ("recovery-" + secrets.token_hex(8) + ".md")
        create(path, "\n".join(lines))
        return {"kit": str(path)}
