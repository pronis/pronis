"""Private terminal only. No secret prompts, shell commands or path selection by the cockpit."""

import json
import os
import re
import secrets
import time
from datetime import datetime, timezone

from . import clues, desk, routes
from .policy import require


def create(path, data):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def setup(ask):
    with desk.locked() as state:
        require(desk.approved(state), "Accept the current plan in the private desk first.")
        file = desk.root() / "routes.json"
        require(not os.path.lexists(file), "Routes exist. Keep the old file; review changes privately.")
        plan = desk.report(state)
        names = ["primary", "second"][:plan["copies"]]
        spec: dict = {"sources": {}}
        for number in plan["required"]:
            data = state["answers"]["sets"][number - 1]
            label = "SQLite file" if data["method"] == "sqlite" else "curated folder"
            title = f"Set {number}, device {data['device']}: {data['kind']} ({data['method']})"
            spec["sources"][str(number)] = str(routes.clean(ask(f"{title}. Absolute path to the {label}: ")))
        for name in names:
            spec[name] = str(routes.clean(ask(f"{name.title()}: existing private destination directory: ")))
        missing = [desk.root() / (n + ".key") for n in names if not os.path.lexists(desk.root() / (n + ".key"))]
        if missing:
            require(not state.get("repos"), "Recover missing passwords from the offline kit. Do not regenerate.")
            require(ask("Generate new independent random passwords for missing key files? Type GENERATE: ") == "GENERATE",
                    "Cancelled. No passwords were generated.")
            for path in missing:
                create(path, secrets.token_urlsafe(48) + "\n")
        routes.preview(state, proposed=spec)
        require(ask("Save these paths privately? Type SAVE: ") == "SAVE", "Routes not saved. Keep the key files.")
        create(file, json.dumps(spec, indent=2) + "\n")
        return "Routes saved. Copy and verify the .key files offline separately. Then use ready."


def attest(state, recipe):
    state["prepared"] = state["revision"]
    state["offline"] = desk.digest([recipe["revision"], recipe["keys"]])
    desk.store(state)


def ready(ask):
    with desk.locked() as state:
        recipe = routes.preview(state)
        require(ask("Verified access to independent offline copies of all repository passwords? Type OFFLINE: ") == "OFFLINE",
                "Deployment held. Verify offline access first.")
        attest(state, recipe)
        return "Owner confirmation saved. Run review to inspect the proposed deployment."


def _utc(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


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
                 "Keep this card offline. Do not write passwords on it. Check for newer healthy snapshots.", ""]
        for name, snapshot in state["snapshots"].items():
            require(name in ("primary", "second") and re.fullmatch("[0-9a-f]{64}", snapshot))
            record = state["proof"] if name == "primary" else state["secondary"]
            lines.extend([f"## {name.title()} · captured {_utc(record['captured'])}", "",
                          f"Snapshot: `{snapshot}`", f"Last full check of this destination: {_utc(record['full'])}.",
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
        for number, item in enumerate(x["sets"], 1):
            covered = number in plan["required"]
            scope = item["method"] if covered else "NOT CAPTURED — arrange separate recovery"
            lines.append(f"- Set {number} · device {item['device']} · {item['kind']} · {item['loss']}: {scope}. Details: ______")
        for i in range(1, len(x["devices"]) + 1):
            if not any(x["sets"][k - 1]["device"] == i for k in plan["required"]):
                lines.append(f"- Device {i}: no automatic coverage.")
        lines.extend(["", "## On a trusted clean machine", "",
                      "Isolate the old machine. Recover access to storage and the independent password first.",
                      "Install trusted Restic. Set REPO to the directory containing config, KEY to its private password file,",
                      "and ID to the chosen full snapshot ID from before the incident. Stop on errors; try the other copy.",
                      "Never initialise, repair or restore over originals.", "", "```sh", "umask 077",
                      'restic -r "$REPO" -p "$KEY" snapshots', 'restic -r "$REPO" -p "$KEY" check --read-data',
                      'OUT=$(mktemp -d "$HOME/recovery.XXXXXXXX") || exit 1',
                      'restic -r "$REPO" -p "$KEY" restore "$ID" --target "$OUT" --verify', "```", "",
                      "Check numbered folders. Test database.sqlite using SQLite integrity_check on a copy.",
                      "Recreate app dependencies, import exports into clean profiles with sync off, check missing items,",
                      "then switch over only after verification. Account recovery and unexported changes are separate.",
                      "Last successful rehearsal: ______   Elapsed: ______   Missing: ______", ""])
        path = desk.root() / ("recovery-" + secrets.token_hex(8) + ".md")
        create(path, "\n".join(lines))
        return {"kit": str(path)}


def document(ask):
    revision = desk.request({"action": "status"})["revision"]
    path = routes.clean(ask("One non-sensitive Markdown document (absolute path, 64 KiB maximum): "))
    require(path.suffix.lower() == ".md" and path.is_file() and path.stat().st_size <= 65536,
            "Choose one small regular Markdown file.")
    require(ask("Read once, replace document hints and pause automation? Type READ: ") == "READ", "Cancelled.")
    rows = clues.collect(["brief"], path)
    require(not any(row["kind"] == "unavailable" for row in rows), "Cannot safely read this file.")
    selected = [dict(source="document", kind=row["kind"]) for row in rows]
    result = desk.request({"action": "clues", "revision": revision}, selected=selected)
    return {"hints": result["hints"]}
