"""One closed interview schema for the cockpit and the worker. No notes or identifiers."""

PRIVATE = {
    "software": "Plan for loss of the device. Follow the official offline recovery procedure on a trusted spare. Check passphrase and derivation dependencies separately; never paste anything here.",
    "hardware": "Check the vendor recovery process on trusted hardware. Rehearse losing the unit and its PIN together; keep the independent offline recovery kit apart from both.",
    "multisig": "Map the quorum and replacement signers offline. Preserve public configuration privately as well as independent signer kits. Rehearse one site and one signer missing together.",
    "exchange": "Check provider identity and lockout rules, recovery mail and second factor without the phone. Record support and succession routes offline; provider failure can still block access.",
    "account": "Recover the password manager, email, passkeys and second factor in dependency order. Test spare factors without the original phone; break circular recovery paths.",
}
MOBILE = {"iphone": "phone", "android-phone": "phone", "ipad": "tablet", "android-tablet": "tablet"}
DEVICE = {
    "kind": ["Device / operating system", "computer", "phone", "tablet", *MOBILE, "server", "pi", "nas", "drive", "cloud", "other"],
    "owner": ["Who can authorise it?", "mine", "permission", "unknown", "exclude"],
    "seen": ["Availability", "here", "away", "offline", "lost"],
    "clue": ["Match clue number (0 for manual)", 0, 100],
}
DATA = {
    "device": ["Device number", 1, 40],
    "kind": ["Data", "papers", "photos", "mail", "contacts", "messages", "projects", "database", "service", "settings", "media", "other"],
    "loss": ["Can you recreate it?", "unique", "rebuildable"],
    "method": ["Capture", "files", "sqlite", "export", "manual", "rebuild"],
    "gib": ["Size in GiB (round up)", 1, 1000000],
}
RESOURCES = {
    "absent": ["Also checked absent phones, tablets, removable drives and cloud accounts?", "checked", "unsure"],
    "existing": ["What already protects you?", "none", "sync", "snapshots", "untested", "restored"],
    "gear": ["Available hardware · select all", "none", "disk", "two-disks", "remote-space", "pi", "server", "nas"],
    "buy": ["Open to buying", "nothing", "disk", "pi-plus-disk", "server-plus-disk"],
    "spare": ["Free GiB per destination now", 0, 10000000],
    "budget": ["One-time ceiling (€)", 0, 100000],
    "monthly": ["Monthly ceiling (€)", 0, 10000],
    "privacy": ["Where may encrypted copies go?", "self", "trusted-host", "provider"],
    "upkeep": ["Time for hands-on checks", "weekly", "monthly", "rarely"],
    "churn": ["Changed GiB per day (round up)", 0, 100000],
    "rpo": ["Hours of work you can lose", 1, 720],
    "rto": ["Hours to get back to work", 1, 720],
    "target": ["First destination", "local", "server"],
    "second": ["Independent second destination", "none", "rotation", "remote", "provider"],
}
ACCESS = {
    "wallets": ["Any crypto wallets or critical accounts? Select all, or choose skip for privacy.", "skip", "none", *PRIVATE],
    "fallback": ["Recovery credentials without this device or its accounts", "offline", "dependent", "unknown"],
    "kit": ["Independent access rehearsal", "tested", "prepared", "missing"],
    "contacts": ["Who can help if you are unavailable?", "trusted", "nobody", "undecided"],
}
CHECKS = {
    "software": "Could you recover on a clean spare, including any passphrase and compatibility requirements?",
    "hardware": "Could you replace a lost or discontinued unit without its PIN or companion app?",
    "multisig": "Could independent signers still reach quorum after one site disappears, with the configuration available?",
    "exchange": "Can you pass provider identity and lockout checks without the usual email or phone session?",
    "account": "Can you recover mail and the password manager without each depending on the other?",
}
ROTATION = {"offsiteHours": ["Offsite loss window in hours · blank uses primary; 2160 = 90 days", 1, 8760]}
SCHEMA = {"devices": DEVICE, "sets": DATA, "resources": RESOURCES, "access": ACCESS, "rotation": ROTATION,
          "checks": {k: [q, "rehearsed", "prepared", "missing", "unsure", "private"] for k, q in CHECKS.items()}}


class Refused(ValueError):
    """Safe to show privately; never interpolate unvalidated input."""


def require(ok, message="Check each answer and remove extra fields."):
    if not ok:
        raise Refused(message)


def fields(row, spec):
    require(isinstance(row, dict) and row.keys() == spec.keys())
    for key, (_, *choices) in spec.items():
        value = row[key]
        if key in ("gear", "wallets"):
            require(isinstance(value, list) and 1 <= len(value) <= len(choices))
            require(all(v in choices for v in value) and len(set(value)) == len(value))
            require(len(value) == 1 or not {"none", "skip"}.intersection(value), "Choose none or skip alone.")
        elif type(choices[0]) is int:
            require(type(value) is int and choices[0] <= value <= choices[1])
        else:
            require(value in choices)


def interview(answers):
    require(isinstance(answers, dict))
    spec = RESOURCES | ACCESS
    if answers.get("second") == "rotation" and "offsiteHours" in answers:
        spec = spec | ROTATION
    fields({k: v for k, v in answers.items() if k not in ("sets", "devices", "checks")}, spec)
    fields(answers.get("checks"), {k: SCHEMA["checks"][k] for k in answers["wallets"] if k in CHECKS})
    for key, spec in (("devices", DEVICE), ("sets", DATA)):
        rows = answers.get(key)
        require(isinstance(rows, list) and 1 <= len(rows) <= (40 if key == "devices" else 80))
        for row in rows:
            fields(row, spec)
    for row in answers["sets"]:
        require(row["device"] <= len(answers["devices"]), "Match every dataset to a device number.")
    return {"private": {key: PRIVATE[key] for key in answers["wallets"] if key in PRIVATE}}


def plan(x, hints):
    report = interview(x)
    risks, blocks, required, matched = {}, [], [], set()
    for i, d in enumerate(x["devices"], 1):
        n = d["clue"]
        if n:
            require(n <= len(hints), "That clue is no longer listed. Check the device number.")
            if n in matched or hints[n - 1]["kind"] != MOBILE.get(d["kind"], d["kind"]):
                risks[f"conflict-{n}"] = f"Clue {n} disagrees or is matched twice. Device {i} uses your answer."
            matched.add(n)
        if d["owner"] == "unknown":
            blocks.append(f"Device {i}: verify permission or explicitly exclude it.")
        if d["owner"] == "exclude" or not any(s["device"] == i for s in x["sets"]):
            risks[f"device-{i}"] = f"Device {i} has no automatic coverage."
        if d["seen"] != "here":
            risks[f"absent-{i}"] = f"Device {i} is {d['seen']}. Changes after the last export may be lost."
    for n, hint in enumerate(hints, 1):
        if hint["kind"] == "backup":
            if x["existing"] == "none":
                risks["existing-conflict"] = "Backup clues conflict with your answer. Check for older recoverable copies."
            continue
        if hint["kind"] == "scratch":
            if hint["free"] < 1 + 2 * sum(s["gib"] for s in x["sets"] if s["method"] not in ("manual", "rebuild")):
                risks["scratch"] = "The home volume may lack private staging and restore space. Check before deployment."
            continue
        if n not in matched and hint["kind"] != "empty" and not any(
                s["kind"] == hint["kind"] for s in x["sets"]):
            risks[f"unmatched-{n}"] = f"Clue {n} ({hint['source']}: {hint['kind']}) needs a manual check."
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
    for key, readiness in x["checks"].items():
        if readiness != "rehearsed":
            risks["access-" + key] = f"{key}: no recorded independent rehearsal. {CHECKS[key]}"
    if x["wallets"] != ["none"]:
        risks["private"] = "Private recovery is outside file backup. Keep independent instructions offline and rehearse without this box."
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
    return report | strategy(x, required, risks, blocks)


def goals(x):
    # Never infer a longer window from a manual rotation or an older interview.
    hours = x.get("offsiteHours", x["rpo"]) if x["second"] == "rotation" else x["rpo"]
    return dict(primaryHours=x["rpo"], offsiteHours=hours if x["second"] != "none" else None)


def strategy(x, required, risks, blocks):
    size = sum(x["sets"][i - 1]["gib"] for i in required)
    capacity = ((size + 30 * x["churn"]) * 5 + 3) // 4
    second = x["second"]
    offsite = goals(x)["offsiteHours"]
    copies = 1 if second == "none" else 2
    disk = 65 * max(1, (capacity + 899) // 900)  # round usable GiB down per advertised TB
    gear = x["gear"]
    has_host = bool({"server", "pi", "nas"}.intersection(gear))
    host = 0 if has_host else (90 if x["buy"] == "pi-plus-disk" else 250)
    enough = x["spare"] >= capacity
    local = 0 if enough and {"disk", "two-disks"}.intersection(gear) else disk
    rotation = 0 if enough and "two-disks" in gear else disk
    remote = 0 if enough and "remote-space" in gear else disk
    server = x["target"] == "server"
    need = local + (host if server else 0) + {"rotation": rotation, "remote": remote}.get(second, 0)
    if second == "remote" and "remote-space" not in gear:
        risks["remote-host"] = "Arrange an independent remote host. The disk estimate excludes another host, power and bandwidth."
    rental = max(1, (capacity + 99) // 100)
    options = [f"Local disk · €{local} extra. Fast return; disconnect between runs or malware can reach it.",
               f"Pi + disk · €{local + (0 if 'pi' in gear else 90)}. Check USB power, cooling and restore speed.",
               f"Server/NAS · €{local + (0 if has_host else 250)}. Separate account and quota per client. Needs patching and power.",
               f"Add rotation · €{rotation}. Carry the encrypted disk away after each check; changes wait until reconnected."]
    if x["privacy"] == "provider":
        options.append(f"Hosted offsite · about €{rental}/month plus egress. Requires a private POSIX mount and independent account recovery.")
    if second == "provider" and x["privacy"] != "provider":
        blocks.append("Hosted storage conflicts with your privacy choice.")
    if need > x["budget"] or (second == "provider" and rental > x["monthly"]):
        risks["budget"] = "Estimated cost exceeds your ceiling. Reuse verified storage or revise the target."
    if (server and host and x["buy"] not in ("pi-plus-disk", "server-plus-disk")) or (need and x["buy"] == "nothing"):
        risks["hardware"] = "Chosen equipment not reported available or on the shopping list. Arrange it first."
    if capacity > x["spare"]:
        risks["space"] = "Reported free space falls short. Check each destination and quota before writing."
    if second == "rotation":
        risks["rotation"] = (f"Automatic primary runs continue while the disk is away. Site loss could cost {offsite} h "
                             f"of data even if the primary meets its {x['rpo']} h goal. Missing the return deadline risks more.")
    if second == "none":
        risks["site"] = "One backup destination. Theft or site loss could take everything."
    if x["upkeep"] == "rarely" or (server and x["upkeep"] != "weekly"):
        risks["maintenance"] = "Assign someone to patch the host and respond to failures weekly."
    risks["time"] = (f"Aim for ≤{x['rpo']} h lost, restore within {x['rto']} h. Need at least "
                     f"{size / x['rto']:.1f} GiB/h plus setup. Measure a full recovery; sleep, exports and outages add delay.")
    risks["online"] = "An unlocked client can destroy writable copies. Keep an offline or server-protected version."
    losses = {"device": "Work since the last successful capture, manual gaps and unexported app state.",
              "deletion": "Edits between snapshots; synced deletions can spread before a capture.",
              "site": "All local copies." if copies == 1 else (
                  f"Everything since the oldest data in the last copy stored away. Offsite goal: {offsite} h; "
                  "a late rotation or an old export can mean more loss."),
              "lockout": "Encrypted copies are useless without the offline kit and access to storage.",
              "ransomware": "Every reachable writable snapshot, including remote ones."}
    if need > x["budget"] or "budget" in risks:
        recommendation = "Do not buy yet. Check usable space, price a smaller unique-data set first and keep old copies."
    elif server and "pi" in gear:
        recommendation = "Reuse the Pi after testing USB power and a timed restore. Keep a disk independent of its power supply."
    elif server and has_host:
        recommendation = "Reuse your server with an isolated account, quota and a separate protected copy."
    elif not need:
        recommendation = "Reuse the available storage after verifying usable space and separate failure domains."
    elif server:
        recommendation = "Price the host and disk together; compare the maintenance burden with a direct disk first."
    else:
        recommendation = "Prioritise a dedicated local disk for fast recovery before adding an always-on server."
    if second == "none":
        recommendation += " Site loss remains open: add a rotated disk or an independent remote host."
    elif second == "rotation":
        recommendation += f" Refresh and return the disk within {offsite} hours of the oldest data captured."
    return dict(risks=risks, blocks=blocks, required=required, capacity=capacity, copies=copies,
                recommendation=recommendation, goals=goals(x),
                estimate=need, monthly=rental if second == "provider" else 0, options=options, losses=losses)
