"""One closed interview schema for the cockpit and the worker. No notes or identifiers."""

MOBILE = {"iphone": "phone", "android-phone": "phone", "ipad": "tablet", "android-tablet": "tablet"}
DEVICE = {
    "kind": ["Device / operating system", "computer", "phone", "tablet", *MOBILE, "server", "pi", "nas", "drive", "cloud", "other"],
    "owner": ["Who can authorise it?", "mine", "permission", "unknown", "exclude"],
    "seen": ["Availability", "here", "away", "offline", "lost"],
}
DATA = {
    "device": ["Device number", 1, 40],
    "kind": ["Data", "papers", "photos", "mail", "contacts", "messages", "projects", "database", "service", "settings", "media", "other"],
    "loss": ["Can you recreate it?", "unique", "rebuildable"],
    "method": ["Capture", "files", "sqlite", "export", "manual", "rebuild"],
    "gib": ["Capture limit (GiB, round up)", 1, 1000000],
}
RESOURCES = {
    "absent": ["Also checked absent phones, tablets, removable drives and cloud accounts?", "checked", "unsure"],
    "existing": ["What already protects you?", "none", "sync", "snapshots", "untested", "restored"],
    "privacy": ["Where may encrypted copies go?", "self", "trusted-host", "provider"],
    "rpo": ["Hours of work you can lose", 1, 720],
    "rto": ["Hours to get back to work", 1, 720],
    "target": ["First destination", "local", "server"],
    "second": ["Independent second destination", "none", "rotation", "remote", "provider"],
}
ACCESS = {
    "fallback": ["Recovery credentials without this device or its accounts", "offline", "dependent", "unknown"],
    "kit": ["Independent access rehearsal", "tested", "prepared", "missing"],
    "contacts": ["Who can help if you are unavailable?", "trusted", "nobody", "undecided"],
}
ROTATION = {"offsiteHours": ["Offsite loss window in hours · blank uses primary; 2160 = 90 days", 1, 8760]}
SCHEMA = {"devices": DEVICE, "sets": DATA, "resources": RESOURCES, "access": ACCESS, "rotation": ROTATION}


class Refused(ValueError):
    """Safe to show privately; never interpolate unvalidated input."""


def require(ok, message="Check each answer and remove extra fields."):
    if not ok:
        raise Refused(message)


def fields(row, spec):
    require(isinstance(row, dict) and row.keys() == spec.keys())
    for key, (_, *choices) in spec.items():
        value = row[key]
        if type(choices[0]) is int:
            require(type(value) is int and choices[0] <= value <= choices[1])
        else:
            require(value in choices)


def interview(answers):
    require(isinstance(answers, dict))
    spec = RESOURCES | ACCESS
    if answers.get("second") == "rotation" and "offsiteHours" in answers:
        spec = spec | ROTATION
    fields({k: v for k, v in answers.items() if k not in ("sets", "devices")}, spec)
    for key, spec in (("devices", DEVICE), ("sets", DATA)):
        rows = answers.get(key)
        require(isinstance(rows, list) and 1 <= len(rows) <= (40 if key == "devices" else 80))
        for row in rows:
            fields(row, spec)
    for row in answers["sets"]:
        require(row["device"] <= len(answers["devices"]), "Match every dataset to a device number.")


def plan(x) -> dict:
    interview(x)
    risks, blocks, required = {}, [], []
    for i, d in enumerate(x["devices"], 1):
        if d["owner"] == "unknown":
            blocks.append(f"Device {i}: verify permission or explicitly exclude it.")
        if d["owner"] == "exclude" or not any(s["device"] == i for s in x["sets"]):
            risks[f"device-{i}"] = f"Device {i} has no automatic coverage."
        if d["seen"] != "here":
            risks[f"absent-{i}"] = f"Device {i} is {d['seen']}. Changes after the last export may be lost."
    for i, data in enumerate(x["sets"], 1):
        d = x["devices"][data["device"] - 1]
        method = data["method"]
        if d["owner"] == "exclude" or method in ("manual", "rebuild"):
            risks[f"gap-{i}"] = f"Set {i}: {data['loss']} data outside the worker. Test a separate recovery or lose it."
            if method == "rebuild" and data["loss"] == "unique":
                blocks.append(f"Set {i}: unique data cannot be rebuilt.")
            continue
        required.append(i)
        if method == "export":
            risks[f"handoff-{i}"] = f"Set {i}: refresh the complete export before each run. Skipped items and app-only state can be lost. Test an import separately."
            if d["kind"] in ("iphone", "ipad"):
                risks[f"handoff-{i}"] += " Check iCloud originals, Files and app-specific exports. Test Apple account recovery without this device."
            elif d["kind"].startswith("android-"):
                risks[f"handoff-{i}"] += " Check Android DCIM, Downloads, app-private data and work profiles separately. Test the replacement-device import."
        elif MOBILE.get(d["kind"], d["kind"]) in ("phone", "tablet", "cloud") or d["seen"] != "here":
            blocks.append(f"Set {i}: arrange an export, or record a manual gap.")
        elif (data["kind"] in ("database", "service", "messages", "mail") and method == "files") or (
                method == "sqlite" and data["kind"] != "database"):
            blocks.append(f"Set {i}: use an app export or the SQLite database method, not live files.")
    if not required:
        blocks.append("Select at least one authorised automatic dataset.")
    if x["fallback"] != "offline" or x["kit"] != "tested":
        blocks.append("Test independent recovery credentials offline before deployment.")
    if x["contacts"] != "trusted":
        risks["succession"] = "No confirmed helper if you cannot recover it yourself."
    if x["absent"] != "checked":
        risks["inventory"] = "Missing devices may hold the only copy."
    if x["existing"] == "sync":
        risks["sync"] = "Sync can repeat a deletion. Keep older copies independently."
    elif x["existing"] != "restored":
        risks["baseline"] = "No demonstrated fallback. Keep any existing backups until an independent restore works."
    return strategy(x, required, risks, blocks)


def goals(x):
    # Never infer a longer window from a manual rotation or an older interview.
    hours = x.get("offsiteHours", x["rpo"]) if x["second"] == "rotation" else x["rpo"]
    return dict(primaryHours=x["rpo"], offsiteHours=hours if x["second"] != "none" else None)


def strategy(x, required, risks, blocks):
    size = sum(x["sets"][i - 1]["gib"] for i in required)
    second = x["second"]
    offsite = goals(x)["offsiteHours"]
    copies = 1 if second == "none" else 2
    if second == "provider" and x["privacy"] != "provider":
        blocks.append("The selected privacy policy excludes this provider.")
    if second == "rotation":
        risks["rotation"] = (f"Automatic primary runs continue while the disk is away. Site loss could cost {offsite} h "
                             f"of data even if the primary meets its {x['rpo']} h goal. Missing the return deadline risks more.")
    if second == "none":
        risks["site"] = "One backup destination. Theft or site loss could take everything."
    risks["time"] = (f"Aim for ≤{x['rpo']} h lost, restore within {x['rto']} h. "
                     "Measure a full recovery; sleep, exports and outages add delay.")
    risks["online"] = "An unlocked client can destroy writable copies. Keep an offline or server-protected version."
    losses = {"device": "Work since the last successful capture, manual gaps and unexported app state.",
              "deletion": "Edits between snapshots; synced deletions can spread before a capture.",
              "site": "All local copies." if copies == 1 else (
                  f"Everything since the oldest data in the last copy stored away. Offsite goal: {offsite} h; "
                  "a late rotation or an old export can mean more loss."),
              "lockout": "Encrypted copies are useless without the offline kit and access to storage.",
              "ransomware": "Every reachable writable snapshot, including remote ones."}
    return dict(risks=risks, blocks=blocks, required=required, capacity=size + 1, copies=copies,
                goals=goals(x), losses=losses)