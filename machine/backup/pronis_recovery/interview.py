"""Stateless rule-based planning. Closed choices only, no inference or storage."""

from .policy import require

# A question also defines its answer vocabulary. No path, name, amount or free text.
QUESTIONS = {
    "upload": ("Where do new phone photos go today?", {
        "phone": "They stay on the phone", "nextcloud": "They upload to Nextcloud",
        "sync": "Another upload or sync service", "transfer": "I copy them myself"}),
    "originals": ("Can you get the full originals, including videos?", {
        "yes": "Yes, I checked", "partial": "Some are previews or missing", "unsure": "I need to check"}),
    "received": ("Have you checked that recent uploads arrived and open?", {
        "yes": "I’ve opened recent originals", "no": "Not yet, or some never arrived"}),
    "delay": ("What seems to hold up the uploads?", {
        "wifi": "Waiting for Wi-Fi", "space": "Storage may be full", "unknown": "I’m not sure"}),
    "host": ("What could stay on to collect files?", {
        "pc": "An existing computer", "nas": "A network storage device (NAS)",
        "server": "A small server", "none": "Nothing available"}),
    "upkeep": ("Would you run a household file server?", {
        "yes": "I can set it up, patch it and test recovery", "no": "No, keep maintenance low"}),
    "budget": ("What would you spend on a hub, beyond backup drives?", {
        "reuse": "Reuse what I have", "buy": "I could budget for hardware and power", "none": "Nothing"}),
    "drives": ("How many separate external drives can you use?", {
        "zero": "None yet", "one": "One drive", "two": "Two separate drives"}),
    "offsite": ("Could you keep one encrypted drive somewhere else?", {
        "yes": "Yes, a trusted place I can revisit", "no": "No reliable place or way to rotate it"}),
    "loss": ("If you lost the originals, how far back could you go?", {
        "hours": "Just a few hours", "day": "About a day", "longer": "Several days"}),
    "restore": ("How soon would you need the files again?", {
        "urgent": "The same day", "wait": "I could wait for a drive or replacement computer"}),
}


def topics(facts):
    require(isinstance(facts, dict) and {"files", "existing"} <= facts.keys())
    files = facts["files"]
    require(isinstance(files, list) and 1 <= len(files) <= 3 and
            all(k in ("phone", "photos", "docs") for k in files) and len(set(files)) == len(files))
    require(facts["existing"] in ("none", "sync", "snapshots", "untested", "restored"))
    keys = []
    if "phone" in files:
        keys += ["upload", "originals"]
        if facts.get("upload") in ("nextcloud", "sync"):
            keys.append("received")
            if facts.get("received") == "no":
                keys.append("delay")
    if facts.get("upload") != "nextcloud" and ("phone" not in files or "upload" in facts):
        keys += ["host", "upkeep"]
        if facts.get("upkeep") == "yes":
            keys.append("budget")
    keys.append("drives")
    if facts.get("drives") == "two":
        keys.append("offsite")
    keys += ["loss", "restore"]
    require(facts.keys() <= set(keys) | {"files", "existing"})
    for key in keys:
        require(key not in facts or (isinstance(facts[key], str) and facts[key] in QUESTIONS[key][1]))
    return [k for k in keys if k not in facts]


def strategies(f):
    plans = {}
    if f.get("upload") == "nextcloud":
        plans["received"] = "Start with a checked export from Nextcloud"
    if f.get("offsite") == "yes":
        plans["rotate"] = "Keep a second encrypted copy away from home"
    plans["direct"] = "Start with local files and a separate drive"
    if f.get("budget") == "buy" or (f.get("budget") == "reuse" and f["host"] != "none"):
        plans["hub"] = "Consider a household hub after the first independent backup"
    if f["drives"] != "zero":
        plans["rehearse"] = "Prioritize a fast local restore and rehearse it on a spare"
    return plans


def proposal(f, mode, selection, plans):
    # Highlight one practical next step without removing other gaps.
    notes = []
    phone = "phone" in f["files"]
    if phone:
        if f["originals"] != "yes" or f.get("received") == "no":
            notes.append("Some originals may be missing. Compare counts and open recent full-size photos and videos "
                         "before relying on an export. Keep the originals.")
        if f["upload"] in ("sync", "nextcloud"):
            notes.append("An upload is delivery, not a backup. Sync can spread deletions. Check failed or paused uploads.")
        if f.get("delay") == "wifi":
            notes.append("Check the queue on trusted Wi-Fi. If you’re away too long, transfer by cable before the deadline.")
        if f.get("delay") == "space":
            notes.append("Check storage at both ends. Don’t delete originals to free space before a verified restore.")
        notes.append("Make a complete manual export in a dedicated local folder. Only received files in that folder "
                     "get independent, versioned copies. Nothing still on the phone or in transit is covered.")
    if "hub" in plans:
        notes.append("Optional later: provision a household hub such as Nextcloud yourself and connect clients "
                     "manually. Check capacity first. Allow for hardware, power, security patches and restore drills. "
                     "The hub can collect files, not replace your independent drive.")
    elif "received" not in plans:
        notes.append("Keep it simple: no server required. Reuse a suitable drive to avoid a new purchase. "
                     "You’ll need to connect it, check space and test recovery regularly.")
    if "received" in plans or "hub" in plans:
        notes.append("This does not configure or recover Nextcloud. Export through the client, not its live data tree. "
                     "Service recovery needs a separate, consistent backup of data, configuration and database, "
                     "plus a tested rebuild. That takes more work than a file restore.")
    drive = "two" if "rotate" in plans else "one" if f["drives"] != "zero" else "zero"
    if drive == "zero":
        notes.append("Files are not protected by this plan. Size the folders, allow for growth, then obtain a separate drive.")
    if drive == "two":
        notes.append("Two drives cost more than one. Rotate an encrypted copy to your trusted offsite place yourself. "
                     "Changes since its last update can be lost. Allow time to retrieve it.")
    else:
        notes.append("One drive here cannot cover site loss. Add a second encrypted drive when you can store it elsewhere.")
    if f["loss"] == "hours":
        notes.append("A few hours of loss may be unrealistic. Every transfer and backup must finish inside that window.")
    else:
        notes.append("Count time waiting for transfers, sleep and disconnected drives as well as time between backups.")
    notes.append(("For same-day recovery, keep a local copy and a spare ready; " if f["restore"] == "urgent" else
                  "Budget time to get a clean computer and independent keys; ") +
                 "test the restore and open the files. A checked copy doesn’t prove the time goal.")
    first = {
        "received": "Check the latest upload against the phone, then download originals outside the sync folder.",
        "rotate": "Agree on a return interval and who can retrieve the drive. Store its key separately.",
        "direct": "Start small. Check a folder you can open on this computer before adding infrastructure.",
        "hub": "Keep the drive route below. Compare running a hub with manual transfers before spending anything.",
        "rehearse": "Line up the clean computer, applications and access you’ll need. Time a practice recovery.",
    }
    assumptions = [choices[f[key]] for key, (_, choices) in QUESTIONS.items() if key in f]
    return dict(mode=mode, topic="proposal", focus=selection, title=plans[selection], first=first[selection],
                drive=drive, assumptions=assumptions, notes=notes)


def turn(facts, mode):
    # Older panels may still ask for a model. Never forward the answers.
    require(mode in ("own-local", "manual"))
    mode = "manual" if mode == "manual" else "unavailable"
    remaining = topics(facts)
    if remaining:
        topic = remaining[0]
        title, choices = QUESTIONS[topic]
        return dict(mode=mode, topic=topic, title=title, choices=choices)
    options = strategies(facts)
    if "received" in options and (facts["received"] == "no" or facts["originals"] != "yes"):
        focus = "received"
    elif "rotate" in options:
        focus = "rotate"
    elif "received" in options:
        focus = "received"
    elif "hub" in options and facts["drives"] != "zero":
        focus = "hub"
    elif "rehearse" in options and facts["restore"] == "urgent":
        focus = "rehearse"
    else:
        focus = "direct"
    return proposal(facts, mode, focus, options)
