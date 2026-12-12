# Desktop senses as endpoint defense — ideas

> Status: ideas only, for a maintainer to take further. Not a committed plan (2026-12-12).

## The idea in one line

Pronis already senses the desktop — presence, the box's own state, secret-detection findings. This note collects ideas for letting those senses also notice when the *machine itself* looks compromised, and wake a capable model to triage, so the box has a lightweight "is something wrong here" layer without becoming a heavyweight antivirus.

This is deliberately shallow. It names the directions; it does not design any of them. Whoever picks it up decides what (if anything) is worth building.

## Why it fits Pronis, not a bolt-on AV

The modern way a personal machine gets owned is not a classic virus. It is an infostealer that lifts browser credentials and *live session cookies* in one shot, or a command-and-control (C2) beacon that quietly calls out after a foothold. Both are behavioural — they show up as "this process is doing something unusual on the host and the network", not as a known-bad file signature. That is exactly the shape of thing a senses layer that already watches the box could notice, and a classic signature-based AV would not.

Pronis also has something an AV does not: a model that can look at a weak signal in context and decide whether it matters. So the interesting design is not "detect malware" — it is "notice something off, then let an AI triage it against what it knows about this box", which keeps false positives from becoming noise the owner learns to ignore.

## What senses already has to build on

- `background/observe.py` already reads a `security_events` table and surfaces `secret_detected` findings (and is careful never to read the matched secret text). A compromise-signal feed could sit alongside those events.
- `surface/src/surface/desk_idle.py` already knows whether a person is at the machine. "Network callouts while the owner is away for hours" is a very different signal from the same callouts while they work.
- The system can already run a local model and escalate to a stronger one. "Wake a better AI on a strong-enough signal" reuses an existing path rather than inventing one.

## Directions worth exploring (each one is its own investigation)

1. **Behavioural host signals, read-only.** What can be watched from userspace without a kernel module or root — unexpected persistence (new autostart entries, cron/systemd user units), a process reading the browser's cookie/credential store, a binary spawned from a download or temp dir making network connections. Open question: how much of this is visible and cheap on Linux (the primary target) vs. needing privileged hooks.

2. **Network callout anomalies.** Long-lived or beaconing connections (regular-interval callouts to one host), DNS to freshly registered or odd domains, connections while the desk is idle. The idle clock from `desk_idle` makes this far more precise.

3. **Known-technique catalogue instead of signatures.** Rather than a virus-signature database, map to a small set of adversary *behaviours* (MITRE ATT&CK has a vocabulary for this). A behaviour catalogue ages far better than file hashes. Tools like Caldera can emulate these behaviours to test whether a given detection actually fires — useful for building and validating this honestly rather than guessing.

4. **Model-in-the-loop triage.** A weak signal does not alert the owner directly; it wakes the local model to decide "noise or worth a look", and only a strong or correlated signal escalates to a capable model and then to the owner. This is the piece that makes a senses-based approach tolerable where a raw detector would be alarm fatigue.

5. **"Is my machine clean right now" on demand.** A simpler first step than continuous watching: a command/panel the owner runs that takes a read-only snapshot of persistence, listening ports, outbound connections and recently-run binaries, and has a model summarise anything unusual. Lower risk, immediately useful, and a natural seed for the continuous version.

## Honest caveats

- This is not, and should not pretend to be, a replacement for EDR/AV on a machine that needs compliance-grade protection. It is a lightweight, owner-facing "something looks off here" layer that plays to Pronis's strength (context + a model), not a security product.
- Most real detection on Linux worth having needs either privileged hooks (eBPF, auditd) or careful choices about what userspace can see. Scoping that honestly is the first real task, before any detection is written.
- False positives are the whole game. A detector the owner mutes is worse than none. The model-in-the-loop triage (direction 4) is what makes or breaks this.

## Suggested first step

Direction 5 ("is my machine clean right now", read-only, on demand) is the cheapest way to learn whether any of this is worth continuous investment, and it is useful on its own. Everything else can grow from what that snapshot can and can't see.

This is for a maintainer to take further: pick any direction worth building and drop the rest.
