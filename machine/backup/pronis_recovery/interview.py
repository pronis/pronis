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
    "loss": ("How much recent work could you afford to lose?", {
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
    remaining = [key for key in keys if key not in facts]
    # A turn can supply an answered prefix, never skip ahead or mix branches.
    require(not remaining or keys[-len(remaining):] == remaining)
    for key in keys:
        require(key not in facts or (isinstance(facts[key], str) and facts[key] in QUESTIONS[key][1]))
    return remaining


def proposal(f):
    notes = []
    nextcloud = f.get("upload") == "nextcloud"
    hub = f.get("budget") == "buy" or (f.get("budget") == "reuse" and f["host"] != "none")
    if "phone" in f["files"]:
        if f["originals"] != "yes" or f.get("received") == "no":
            notes.append("Some originals may be missing. Compare counts and open recent full-size photos and videos "
                         "before relying on an export. Keep the originals.")
        if f["upload"] in ("sync", "nextcloud"):
            notes.append("An upload is delivery, not a backup. Sync can spread deletions. Check failed or paused uploads.")
        if f.get("delay") == "wifi":
            notes.append("Check the queue on trusted Wi-Fi. If you’re away too long, transfer by cable before the deadline.")
        if f.get("delay") == "space":
            notes.append("Check storage at both ends. Don’t delete originals to free space before a verified restore.")
        notes.append("Make a complete manual export in a dedicated local folder. A backup can copy only files that "
                     "arrived there. Nothing still on the phone or in transit is covered.")
    if hub:
        notes.append("Optional later: provision a household hub such as Nextcloud yourself and connect clients "
                     "manually. Check capacity first. Allow for hardware, power, security patches and restore drills. "
                     "The hub can collect files, not replace your independent drive.")
    if nextcloud or hub:
        notes.append("This does not configure or recover Nextcloud. Export through the client, not its live data tree. "
                     "Service recovery needs a separate, consistent backup of data, configuration and database, "
                     "plus a tested rebuild. That takes more work than a file restore.")
    drive = f["drives"]
    if drive == "two":
        drive = "two-offsite" if f["offsite"] == "yes" else "two-local"
    if drive == "zero":
        notes.append("No new protection yet. Size the folders, allow for growth, then obtain a separate drive. "
                     "Keep any existing copies.")
    elif drive == "two-offsite":
        notes.append("Keep one primary drive here. Bring the second drive back to refresh the encrypted copy, then "
                     "return it offsite yourself. Until the copy is verified and stored away, you are not protected "
                     "by it against site loss. Changes since its last update can be lost; allow time to retrieve it.")
    elif drive == "two-local":
        notes.append("You have two drives at the same site. This plan makes one primary backup; the second drive is "
                     "an unused spare, not a backup. There is no independent offsite copy. To protect against site loss, "
                     "arrange a trusted site where you can keep a separate encrypted copy and bring it back to update it.")
    else:
        notes.append("Use the drive for one primary backup. There is no independent offsite copy; a fire or theft "
                     "could take both the originals and the backup. Add a second encrypted drive you can keep elsewhere.")
    if f["loss"] == "hours":
        notes.append("A few hours of loss may be unrealistic. Every transfer and backup must finish inside that window.")
    else:
        notes.append("Count time waiting for transfers, sleep and disconnected drives as well as time between backups.")
    if drive != "zero":
        notes.append(("For same-day recovery, have a clean computer, apps and keys ready. " if f["restore"] == "urgent" else
                      "Allow time to obtain a clean computer, apps and independent keys. ") +
                     "Time a restore and open the files. A checked copy doesn’t prove the time goal.")
    if nextcloud and (f["received"] == "no" or f["originals"] != "yes"):
        first = "Check the latest upload against the phone, then download originals outside the sync folder."
    elif drive == "two-offsite":
        first = "Agree on a return interval and who can retrieve the drive. Store its key separately."
    else:
        first = "Start small. Check the size of a folder you can open on this computer before adding infrastructure."
    assumptions = [choices[f[key]] for key, (_, choices) in QUESTIONS.items() if key in f]
    title = {"zero": "No external drive yet", "one": "One external drive",
             "two-local": "Two drives at the same site", "two-offsite": "Two drives with trusted offsite rotation"}[drive]
    return dict(topic="proposal", title=title, first=first, drive=drive,
                assumptions=assumptions, notes=notes)


def turn(facts):
    remaining = topics(facts)
    if remaining:
        topic = remaining[0]
        title, choices = QUESTIONS[topic]
        return dict(topic=topic, title=title, choices=choices)
    return proposal(facts)
