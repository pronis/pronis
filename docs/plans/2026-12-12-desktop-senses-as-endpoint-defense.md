# Desktop senses as endpoint defense — ideas and a proposal

> Status: ideas, then a proposal for review. Not a committed plan (2026-12-12). The first half is the original ideas note; "What already exists", "What the research says" and "Proposal" were added after review and are suggested by Claude, for the maintainer to accept, change or drop.

## The idea in one line

Pronis already senses the desktop — presence, the box's own state, secret-detection findings. This note collects ideas for letting those senses also notice when the *machine itself* looks compromised, and wake a capable model to triage, so the box has a lightweight "is something wrong here" layer without becoming a heavyweight antivirus.

## Why it fits Pronis, not a bolt-on AV

The modern way a personal machine gets owned is not a classic virus. It is an infostealer that lifts browser credentials and *live session cookies* in one shot, or a command-and-control (C2) beacon that quietly calls out after a foothold. Both are behavioural — they show up as "this process is doing something unusual on the host and the network", not as a known-bad file signature. That is exactly the shape of thing a senses layer that already watches the box could notice, and a classic signature-based AV would not.

Pronis also has something an AV does not: a model that can look at a weak signal in context and decide whether it matters. So the interesting design is not "detect malware" — it is "notice something off, then let an AI triage it against what it knows about this box", which keeps false positives from becoming noise the owner learns to ignore.

## What senses already has to build on

- `background/observe.py` already reads a `security_events` table and surfaces `secret_detected` findings (and is careful never to read the matched secret text). A compromise-signal feed could sit alongside those events.
- `surface/src/surface/desk_idle.py` already knows whether a person is at the machine. "Network callouts while the owner is away for hours" is a very different signal from the same callouts while they work.
- `senses/src/senses/triage.py` already scores every sensed event into four bands (`drop`, `acknowledge`, `react`, `escalate`), behind a plain-code change gate that drops repeats before any model wakes, with per-source caps so a source cannot escalate itself. A security feed could be one more source on that table rather than a second triage system.
- The system can already run a local model. Model calls go through hai-context, so they are capped and logged like every other call.

## Directions worth exploring (each one is its own investigation)

1. **Behavioural host signals, read-only.** What can be watched from userspace without a kernel module or root — unexpected persistence (new autostart entries, cron/systemd user units), a binary spawned from a download or temp dir making network connections. Seeing which process read the browser's cookie store needs fanotify, auditd or eBPF, so root: that example is not a cheap one.

2. **Network callout anomalies.** Long-lived or beaconing connections (regular-interval callouts to one host), DNS to freshly registered or odd domains, connections while the desk is idle. The idle clock from `desk_idle` makes this far more precise.

3. **Signatures and a behaviour catalogue together.** Signatures are cheap, almost never wrong, and catch known commodity malware; a catalogue of adversary *behaviours* (MITRE ATT&CK has the vocabulary) catches what is new. The two complement each other, and neither needs to be written here (see "What already exists").

4. **Model-in-the-loop triage.** A weak signal does not alert the owner directly; the local model looks at it first. The research below changes how far that model may be trusted: it explains, and code decides.

5. **"Is my machine clean right now" on demand.** A simpler first step than continuous watching: a command or panel the owner runs that takes a read-only snapshot of persistence, listening ports, outbound connections and recently-run binaries, and has a model summarise anything unusual.

## Honest caveats

- This is not, and should not pretend to be, a replacement for EDR/AV on a machine that needs compliance-grade protection. It is a lightweight, owner-facing "something looks off here" layer.
- Pronis runs on Linux only. On Windows or a Mac it runs inside WSL2 or a virtual machine, where these senses would watch the virtual machine, not the computer where the browser and its cookies live. As planned, this protects people whose own desktop is Linux.
- False positives are the whole game. A detector the owner mutes is worse than none.

## What already exists (use it, do not rebuild it)

Checked on one box (Linux Mint 22.3) on 2026-12-12: none of these was installed, `auditd` was inactive, and the kernel exposes BTF, so current eBPF tools run without a kernel module. Each tool below is named from general knowledge; its licence, upkeep and current packaging are still to check before any is adopted.

| Layer | Tool | What it would give | Needs root |
|---|---|---|---|
| Snapshot | osquery | SQL over the live machine: processes and their open connections, listening ports, cron and systemd units, autostart entries, browser extensions; a built-in `yara` table. Runs on Linux, Windows and macOS with the same queries. | Partly: without it, only the user's own processes |
| Snapshot | ClamAV with YARA rules | Signature scan of the risky places: downloads, temp folders, `~/.local/bin`, autostart targets. Most ClamAV signatures target Windows malware, so its Linux coverage is thinner. | No |
| Snapshot | Lynis | Hardening audit: weak settings, missing updates. | Better with it |
| Snapshot | `dpkg -S` / `debsums`, `pacman -Qo` / `pacman -Qkk` | Whether a package owns a file and whether that file is unmodified: the strongest "this is fine" fact a box has. | No for most files |
| Continuous | Falco | eBPF runtime detection with stock rules mapped to ATT&CK (a sensitive file read, an unexpected shell, an odd outbound connection); JSON alerts. | Yes, a daemon |
| Continuous | OpenSnitch | A per-application outbound firewall that asks before an app connects somewhere new; the most direct answer to "what are my apps doing". | Yes, a daemon |
| Later | Tetragon, Wazuh | Tetragon can also stop a process; Wazuh is a full open XDR with Windows and macOS agents, too heavy for one desktop but the route if this grows to several machines. | Yes |
| Testing | Atomic Red Team, Caldera | Run real attacker techniques on purpose, so detection is measured against known positives. | Depends on the test |

Pronis's own part would then be small: collect these tools' output, triage it, show it, and learn from it.

## What the research says (peer-reviewed)

Read from abstracts and summaries, not the full papers; worth reading in full before the design is settled.

- **The attacker writes part of what the model reads.** Karanjai et al. (USENIX Security 2026) showed that log content an adversary controls, such as a process name or a command line, steered an LLM's triage verdict in 87% of attempts when the model had unrestricted access to the logs. On a compromised box this is the normal case, so the alert text is untrusted input and the model's verdict cannot be what closes an alert.
- **LLMs help sort, not rank.** A study in *Expert Systems with Applications* (Elsevier, 2026) tested eight general-purpose LLMs on 178 labelled SOC alerts: useful for first triage, unreliable for prioritisation.
- **Context matters more than cleverness.** Schärmer et al. (*Let the Alerts Speak*, Springer) found zero-shot identification of attack-related alerts at 31%; few-shot examples helped attacks but hurt benign alerts, and adding context about the system balanced the two (above 94% precision on Wazuh alerts). Lázaro et al. (Springer, 2026) found added context mainly lowered the false-alarm rate.
- **The closest setting to ours works, at small scale.** Mustafa, Trad and Chehab (Springer AINA 2025) classified endpoint alerts with locally fine-tuned LLMs over each process's execution graph, on about 700 real and false cases, with high precision and recall in a preliminary evaluation.
- **How an alert is shown matters.** CyberShapley (*Computers & Security*) turns an alert into a small ranked graph a person can read; users in its study triaged faster and more accurately than with SHAP or LEMNA explanations.
- **The core tension is catching everything versus crying wolf.** The ACM survey on alert fatigue in SOCs (2025) frames automation as a balance between recall and precision; *99% false positives* (USENIX Security 2022) is the analysts' side of it.

## Proposal (suggested by Claude)

The principle: existing tools gather evidence, code decides from facts it can check, the local model explains, and the owner is asked only about their own life.

**Who decides what.**

- **Code decides.** An alert is closed automatically only when checkable facts settle it: the file belongs to a package and is unmodified, no signature matched, the behaviour is in this box's learned baseline. A rule that cannot be settled this way escalates; nothing that could be a real compromise is closed by a model (the recall-first rule from the alert-fatigue literature, and the USENIX result above).
- **The local model explains.** It reads the facts code gathered, with the raw alert text clearly marked as untrusted data, and writes the plain-language explanation and the question for the owner. It picks a band from the fixed list; code checks its pick against the facts and overrides it when they disagree. Nothing leaves the box: no cloud model sees process names, domains or connections.
- **The owner answers context, never verdicts.** The question is "did you install this yesterday?" or "do you expect this app to connect at night?", never "is this malware?", which the owner usually cannot answer either. Each answer goes into the box's baseline.
- **The detector is graded against known attacks, not by the owner.** Atomic Red Team runs give the known positives; an ordinary week of use gives the false-alarm rate. Both are measured before continuous watching is offered.

**Steps, each one useful on its own.**

1. **On-demand snapshot.** A command and a cockpit panel run osquery's queries, a ClamAV/YARA scan of the risky places and the package-integrity checks; the raw output is stored as it came, each finding becomes a `security_events` row, and the panel lists them with the facts behind each. No model yet, no root needed for a first useful version, off by default.
2. **Triage on that snapshot.** Each distinct finding goes through the senses triage table, is judged once by the local model against the fixed bands and cached; code applies the closing rules; the panel shows the explanation and asks the owner's context questions.
3. **Measure.** Atomic Red Team techniques on a test box: what step 1 sees and what step 2 keeps. Only if the numbers are good does step 4 start.
4. **Continuous watching, off by default.** Falco and, for the apps question, OpenSnitch, both needing sudo, which setup names (the pacman and apt lines). Alerts flow into the same table and triage.
5. **Other machines, later.** Because osquery runs on Windows and macOS, the same queries could run on a guest's laptop through the guest app, which already runs natively on Windows; that is a separate decision.

**Open questions for the owner.**

- Whether step 1 belongs in this repo or in the desktop senses addon (`senses-sources`, off by default).
- Whether the box may ask the owner context questions through notifications, or only in the panel.
- Which tools may be installed by setup at all, given each needs a system package.

## Sources

- Karanjai et al., USENIX Security 2026: https://www.usenix.org/system/files/usenixsecurity26-karanjai.pdf
- Possibilities and limitations of using LLMs for alert classification and prioritisation in SOCs, Expert Systems with Applications: https://www.sciencedirect.com/science/article/pii/S0957417426021032
- Let the Alerts Speak, Springer: https://link.springer.com/chapter/10.1007/978-3-032-35579-9_19
- Leveraging LLMs for reducing false positives and prioritizing alerts in IDS, Springer AINA 2025: https://link.springer.com/chapter/10.1007/978-3-031-87772-8_37
- AI-driven alert triage with human-in-the-loop contextual bias modeling, Springer 2026: https://link.springer.com/chapter/10.1007/978-3-032-30805-4_11
- CyberShapley, Computers & Security: https://www.sciencedirect.com/science/article/abs/pii/S0167404824005765
- Alert Fatigue in Security Operations Centres, ACM: https://dl.acm.org/doi/full/10.1145/3723158
- Towards Human-AI Teaming to Mitigate Alert Fatigue, ACM: https://dl.acm.org/doi/10.1145/3670009
