# Who is the owner? — identity for a local agent with several inboxes

This is a design document, not a runbook and not a record of a decision already taken. It exists because the security assessment produced a finding (T11) that looks like a configuration problem and is not one, and because the fix everybody reaches for first — switch the trust tiers on — does not work until something underneath it is built. It ends with one question that only the owner of the machine can answer, written in the shape `DECISIONS.md` uses so it can be pasted straight in.

The finding identifiers used below (T11, and leaf 2.2 of the T02 attack tree) come from the security assessment, which lives outside this repository. The evidence for each of them is in `machine/THREAT_MODEL.md`, which is in it.

## The problem, stated cold

HAI OS is a set of programs that run on one person's laptop and act on their behalf. Some of what it acts on is typed by that person. Much of it is not: a message that arrived over a chat network, a file that changed on disk, a web page a research agent fetched, the output of a tool. The system can run a shell, write files, drive the desktop, spend money on a cloud model, and read a private notes vault.

That combination is well understood as dangerous. Simon Willison named it the _lethal trifecta_: private data, untrusted content and a way to communicate outward, all in one system, means an instruction hidden in the untrusted content gets carried out with the owner's privileges, and the owner never sees it happen.[^trifecta] The standard defence is to keep track of _who wrote_ each piece of text and give a stranger's words fewer powers than the owner's.

The engine has that mechanism. It is called `[channel.identity]`, it sorts every inbound message into one of three tiers — `owner`, `trusted`, `unknown` — and the tier decides whether the message may reach a code-execution tool, whether it may answer a pending approval, and whether the private persona memory goes into the prompt for that turn. The design is careful in the way that matters: the tier is resolved once, at the moment the message enters the process, and is never recomputed from anything the message says afterwards.

It is switched off. That is finding T11.

Switching it on is a one-line configuration change, and doing that today would be a mistake. The reason is the gap this document is about, and it is a level below the finding.

**The system has no way to establish that the human at the other end is the owner.** There is no login. Since 2026-09-08 there is one secret _per caller_ — `~/.config/hai/tokens/<principal>`, minted by the installer, mode `0600` — so a service knows which of its neighbours is calling, and hai-context refuses the cloud escalation lane to anything but `gateway`. That names machines, not people: whatever can read those files is still the system. The cockpit page in a browser, the voice loop, the background operator running unattended at three in the morning, and any program at all running as the same Unix user are, to every service in the composition, one indistinguishable caller.

That has a sharp consequence, and it is worth saying in one sentence, because it is the whole problem. The approval gate is the only trust boundary this box currently enforces — a privileged tool call parks and waits for a human to say yes — and _"the owner approved this"_ today means _"something holding the token file said yes."_ The last line of defence is authenticated by a secret that every component of the system already has.

This is exactly what leaf 2.2 of the attack tree is marked MUST NOT SHIP for: **arriving on a local socket must never, by itself, mean trusted.**

### The mechanical detail, for a reader who wants to check it

`resolve_trust` (`EvolveJarvis/src/openjarvis/security/trust.py:61-74`) is a lookup table, not an authenticator. It takes a channel name and a sender string, normalises them, and checks whether either the bare sender (`alex`) or the channel-qualified form (`matrix-nio:@alex:server`) appears in the configured `owner` or `trusted` lists. Anything unlisted is `unknown`. It authenticates nothing. Its correctness rests entirely on whether the _channel_ that supplied the sender string authenticated it.

For a real Matrix channel it did: the homeserver asserts the sender. For the `senses` channel it did not. The ingest door at `:18702` reads `sender` straight off the request body (`hai-senses/src/hai_senses/event.py:41-44`), and the bridge that drains the queue onto the engine's channel bus sets `ChannelMessage.sender = event.sender or event.source` (`hai-senses/src/hai_senses/channel.py:210`). The senses channel itself is scrupulous and never resolves a tier — its module docstring says so — but the generic bridge that stamps trust on every channel message does (`server/channel_bridge.py:151-166`, `system/core.py:229-245`).

So if `[channel.identity]` were enabled today with an unqualified entry such as `alex` in the `owner` list, anything able to POST to the senses door with the shared token could declare itself the owner and be believed. Turning the feature on in that configuration would be worse than leaving it off, because it would create a tier that reads as authenticated and is not.

Three further facts shape what can be built. Every HAI OS port is TCP on loopback, not a Unix domain socket, so the kernel's peer-credential mechanisms are not available without changing transport. Authentication in each sidecar is a single constant-time comparison returning a boolean (`hai-context/src/hai_context/auth.py:27-31`, and the same shape in hai-surface and hai-senses), so it currently cannot return _who_ even if it knew. And nothing anywhere in the composition — not the voice loop, not the senses adapters — identifies a person.

## What comparable systems do

### Odysseus: the same problem, answered with a login

the owner named "odysseus" as a system that solved this. It checks out. **Odysseus** is a self-hosted AI workspace released by Felix Kjellberg (PewDiePie) under AGPL-3.0 and now maintained at [`odysseus-dev/odysseus`](https://github.com/odysseus-dev/odysseus). It is close in shape to HAI OS: chat, autonomous agents, local model serving, shell, file read and write, email, MCP tools, notes and calendar, all running on the owner's own machine.

It has a login. First boot mints or prompts for an admin password; users are admin or non-admin; and the high-risk capabilities are gated on the admin role rather than on the network being local. Its [`SECURITY.md`](https://github.com/odysseus-dev/odysseus/blob/main/SECURITY.md) says, in order: _"Keep `AUTH_ENABLED=true` for any network-accessible deployment"_, _"Leave high-risk agent tools restricted to admins: shell, Python, file read/write, email send/read, MCP, app API, task/skill/memory management, settings, tokens, and model serving"_, and — the sentence that matters most here — _"Keep `LOCALHOST_BYPASS=false` outside local development."_

`LOCALHOST_BYPASS` is leaf 2.2 as a named configuration flag. A project that started from "it's local, it's fine" grew a switch for exactly that assumption, and then wrote in its own security policy that the switch is for development only. Users noticed the change: someone opened [issue #142](https://github.com/pewdiepie-archdaemon/odysseus/issues/142) in May 2026 because they were pushed to a login screen despite setting both flags off. The lesson HAI OS should take is not the password prompt specifically. It is that a workspace with a shell and an inbox eventually needs a principal, and that "reachable only from loopback" is not one.

The honest caveat: Odysseus solves the multi-_user_ problem, which is not quite HAI OS's. Its non-admin users are people you deliberately gave accounts to. HAI OS's `unknown` tier is a stranger who messaged you, who never had an account and never will. The mechanism transfers; the user model does not.

### What the operating system can and cannot attest

Unix domain sockets carry peer credentials. `SO_PEERCRED` returns the peer's process id, user id and group id, and `SCM_CREDENTIALS` passes the same structure as an ancillary message.[^unix] Two limits are documented and both matter. The credentials are _"those that were in effect at the time of the call to `connect(2)`"_ — a snapshot, not a live fact — and a privileged process may specify values in `SCM_CREDENTIALS` that do not match its own. Linux 6.5 added `SO_PEERPIDFD`/`SCM_PIDFD` specifically so that callers need not _"care about the PID reuse problem"_ that pid-based identity has.[^pidfd]

D-Bus builds on this: the client authenticates with `AUTH EXTERNAL` over `SCM_CREDENTIALS`, and the specification notes that the sender field is _"as reliable and trustworthy as the message bus itself."_[^dbus] systemd's `sd_bus` exposes a richer credential set but is explicit that fields it read later out of `/proc` rather than receiving from the kernel are _"unsuitable for authorization decisions, as they may be retrieved at different times, thus being subject to races."_[^sdbus]

polkit sits on top and is the only piece of ordinary Linux plumbing that answers "is the owner actually there right now." It authorizes a _subject_ that carries a seat and a session from logind, with booleans for whether that session is local and active, and its result values include `auth_admin` and `auth_admin_keep`, which hand the decision to an authentication agent that asks the human at that moment and optionally caches the answer for a few minutes.[^polkit] Note how it answers the question: by asking, not by inspecting.

The pitfall is documented with a CVE. polkit once identified a process subject by pid and start time and then read its user id out of `/proc`; an attacker could flip identities inside that window and _"bypass polkit authorizations or even [achieve] privilege escalation"_ (CVE-2013-4288). The fix was to supply the uid alongside the pid, or to use a bus name instead.[^polkitcve] macOS has the same class of bug in XPC.[^xpc]

PAM is worth naming only to set it aside. PAM authenticates a _login_ — it is the stack that `login` and `su` defer to, and it runs once, when a session is granted.[^pam] A daemon receiving a message an hour later has only the artefacts that run left behind. There is no per-message PAM check and there was never meant to be one.

**The summary for HAI OS:** the kernel can attest a Unix account and a process. logind can attest a local, active session. Neither distinguishes "the owner typed this" from "a program running as the owner typed this" — and since every part of HAI OS runs as that same account, the user id is a container boundary, not a principal.

### Capabilities: label the channel, do not interrogate the caller

The capability tradition answers the question by refusing it. In the object-capability model, authority travels only along unforgeable references — _only connectivity begets connectivity_ — which removes the ambient authority that makes confused-deputy attacks structural in identity-and-ACL systems.[^miller] Cap'n Proto states it operationally: an interface reference _"both designate[s] an object to call and confer[s] permission to call it."_[^capnp] A Fuchsia process's authority is the set of handles it holds, not who it is.[^fuchsia]

The most directly transferable instance is Wayland's `security-context-v1`. A sandbox creates a listening socket, hands the file descriptor to the compositor together with a sandbox engine name, an application id and an instance id, and every client that connects on that socket inherits that label. Nesting is forbidden, precisely so a sandboxed client cannot relabel itself.[^wayland] A Wayland and portals maintainer argues directly that this is better than reading peer credentials: getting the pid is easy, but _"the hard part is knowing what to do with the pid"_ — a pid identifies a process, not an application.[^wick]

This is the cheapest correct answer to the "another local process" half of HAI OS's problem, and it is a much smaller change than a login.

### Agent frameworks: nobody ships this

The search for precedent among agent frameworks came back close to empty, which is itself worth recording. The MCP authorization specification is HTTP-only and explicitly declines the local case: implementations over stdio _"SHOULD NOT follow this specification, and instead retrieve credentials from the environment."_[^mcp] The Agent2Agent protocol pushes identity out of the protocol entirely and states that its payloads _"don't carry user or client identity information directly."_[^a2a] LangGraph Platform comes closest, with an `@auth.authenticate` hook that returns an identity and `@auth.on` handlers that filter resources by owner — but self-hosted deployments have no default authentication, so it is a place to hang the mechanism rather than the mechanism itself.[^langgraph]

No agent framework today ships a multi-principal inbox. Every one of them assumes a single trusted caller. If HAI OS wants stranger, owner and local process as distinct principals, that layer is its own to build.

### What the messaging layer already gives you

This is the good news, and it is specific to the Matrix hub.

Matrix cross-signing gives each user three ed25519 keys: a master signing key that _"serves as the user's identity in cross-signing"_, a self-signing key that signs that user's own devices, and a user-signing key that signs other users' master keys. Verifying somebody means your user-signing key has signed their master key. The specification is blunt about what a bare user id proves: the verification process _"requires an out-of-band channel: there is no way to do it within Matrix without trusting the administrators of the homeservers."_[^matrix] The device list is server-supplied, so a compromised homeserver can add a device. Emoji (SAS) verification is a short authenticated key exchange whose shared secret is rendered for humans to compare — and it has had its own implementation failures, so the mechanism must be used, not merely invoked.[^sas]

For an inbox, that yields a genuine and usable split per incoming event: the sender is cross-sign-verified by you; the sender's device is signed by their own self-signing key but you have attested nothing; the device is unknown or unsigned; or the user id is one you have never signed at all. That maps onto `owner` / `trusted` / `unknown` with one rule that must not be broken — the second case must never be collapsed into the first. Signal's safety numbers are the same idea with one number per pair, and its behaviour on a key change is instructive: a contact you had marked verified whose key changes requires manual approval before the next message goes out.[^signal]

### Unlock-then-cache: the shape a local daemon actually uses

Two long-running local daemons already solve "a human proved something once, and that fact expires."

`gpg-agent` holds secret keys, obtains the passphrase through a separate trusted prompt program (`pinentry`), caches it for `default-cache-ttl` seconds with a hard ceiling at `max-cache-ttl`, and supports a per-key `confirm` flag that pops the prompt on every use.[^gpgagent] `systemd-cryptenroll` does the hardware version: `--fido2-device=` enrols a FIDO2 token, with user presence required by default (a physical tap) and a client PIN on by default.[^cryptenroll] FIDO2 is reachable from an ordinary program without a browser — `libfido2` talks to the token over USB or NFC, and `fido2-assert` produces a signed assertion from the command line.[^libfido2]

What a token proves is worth being precise about: possession of a specific authenticator, plus, if user presence is required, that a human was physically present at that moment, plus, if a PIN is required, that they knew it. It proves nothing about _which_ human beyond "whoever holds this token and its PIN". And every assertion is an interactive event — a tap, a prompt on a terminal a daemon may not have — so it is viable as a gate on privileged actions with a short cache, and not viable as per-message authentication.

## Three options for HAI OS

Each is described by what it actually authenticates, what it costs to build, what it breaks, and which findings it closes. They are not exclusive; the recommendation composes them.

### Option 1 — One credential per principal

Replace the single shared token with one token per caller, minted by the installer into a directory the owner never has to look at, and change each sidecar's authentication from a boolean to the name of whoever presented the credential. `is_authorized(headers, token) -> bool` becomes `principal(headers) -> str | None`. This is the Wayland security-context answer: the channel is labelled when it is created, and nothing has to interrogate an anonymous connection afterwards.

**What it authenticates.** Which credential was presented, and therefore which component or channel is speaking. Not which human. A caller can no longer claim to be a channel it is not, because the claim is no longer in the request body.

**What it costs.** Small, and confined. Three `auth.py` files change shape (each is currently a five-line comparison); `machine/install/install.sh` mints a set of tokens instead of one and writes a principals table; the senses door stops reading `sender` from the body for anything the trust map consults. Everything stays stdlib, which `RULES.md` requires. It is the only option here that could land in a day.

**What it breaks.** Any client that reads `~/.config/hai/token` and expects it to work everywhere, which today is all of them, so the installer and the systemd units have to be updated in the same change. The `terminal.py` path that hands the shared token into a launched coding agent's environment needs a decision about which credential that child gets — and the right answer is the narrowest one, not the one it has now.

**What it closes.** The forgeable-sender half of T11: `[channel.identity]` can be turned on with channel-qualified entries and mean something, because a peer cannot impersonate a channel. It closes leaf 2.2 for local processes: arriving on a local socket no longer implies anything, since what matters is which credential arrived with it. It does **not** close leaf 2.2 for humans — a credential in a file still proves nothing about who is at the keyboard.

### Option 2 — An owner session with a lifetime

Add an unlock step that creates an owner session and expires it, in the shape `gpg-agent` and polkit both use. Outside a live owner session, no message resolves to the `owner` tier and no approval can be answered; privileged calls park and wait, which they already know how to do, and time out into a denial, which they already do. Inside it, the owner tier exists.

The unlock factor is deliberately pluggable, because the factor is the cheap part and the session is the expensive part. A passphrase into a prompt the agent cannot drive; a FIDO2 tap via `libfido2`; or delegation to polkit's own `auth_admin` through `pkcheck`, which reuses the desktop's existing authentication agent and inherits its seat and session logic for free.

**What it authenticates.** That a human who holds or knows the factor was present at a specific moment, and that the moment was recently enough. This is the only option that produces a statement about a person.

**What it costs.** Real work. A session store with a clock, a prompt path that the model provably cannot type into (`hai-hands` already refuses to type into password fields and terminals, and that guard would have to cover this surface too), plumbing into the approvals route so an answer carries a session, and a policy for what the background operator may do at three in the morning when no session is live.

**What it breaks.** The unattended agent, on purpose, and this is the crux. An always-on background operator that can act as the owner between unlocks is precisely what leaf 2.2 forbids; an operator that cannot is an operator with less reach than the one HAI OS is being built to have. Where that line sits is a judgement about how the owner wants to live with the machine, not an engineering question.

**What it closes.** T11 completely, for the owner tier. Leaf 2.2 completely.

### Option 3 — Cryptographic verification at the channel, for the hub

Before the Matrix hub ships, grant the `owner` tier only to a sender whose master signing key has been signed by the bot's own user-signing key, through a one-time out-of-band verification the owner performs by hand. Everything else that is merely self-consistent is `trusted` at best; everything unknown is `unknown`.

**What it authenticates.** That the sender's identity key is one the owner personally attested, out of band, at some point in the past — and, per event, that the message came from a device that identity has signed. It does not authenticate presence: a stolen, unlocked phone is a verified device.

**What it costs.** Cross-signing support in the `matrix-nio` channel, which `hai-senses` does not have today, plus a verification ceremony that is the owner's own step and cannot be scripted (`hai-texting/docs/compose.yaml` already records that pairing a login is his). Plus one refusal that has to be written and tested: a device signed only by its own user must never be read as verified.

**What it breaks.** Nothing that exists yet, which is the argument for doing it before the hub rather than after.

**What it closes.** The leaf 2.2 precondition for the Matrix hub — the reason the threat model calls the hub the crown jewel is that it puts every bridged conversation in one database on this box, and a hub that treats any homeserver account as the owner is the whole system's front door.

## Recommendation

**Do Option 1 now. Do Option 3 before the Matrix hub ships. Hold Option 2 until the owner answers the question at the end of this document.**

The reasoning is that these three options answer three different questions, and only two of them are urgent.

Option 1 answers _"which component is speaking"_, and it is the thing that makes `channel.identity` safe to switch on at all. Today the feature cannot be enabled honestly, because on the `senses` channel the sender is attacker-supplied. After Option 1, it can: the entries are channel-qualified, the channel is proved by the credential, and the tier means what it says. This is a day's work in three small files and it converts T11 from "a mechanism we dare not enable" into "a mechanism that is on."

Option 3 answers _"which account is speaking"_ on the one channel where strangers actually arrive, and it has to be built before the hub rather than retrofitted after, because after the hub exists the cost of getting it wrong is every bridged conversation the owner has ever had.

Option 2 answers _"is a human present, and is it him"_, and it is the only one that closes leaf 2.2 for humans rather than for processes. It is also the only one with a real cost to the owner's daily life, because its whole mechanism is the periodic refusal of an unattended system to act with full authority. That tradeoff is his to make, not a security team's.

### Sequencing, concretely

**Enough to turn `channel.identity` on today** — that is, this week, without Option 2:

1. Per-principal credentials (Option 1), so a channel cannot be impersonated by anything else holding a token.
2. `[channel.identity]` entries written only in the channel-qualified form (`matrix-nio:@alex:server`), never bare. A bare entry is matched against every channel, including the ones whose sender is not authenticated.
3. The `senses` channel excluded from the trust map entirely. It already refuses to resolve a tier itself; the generic bridge should not do it on the channel's behalf.
4. `owner` claimed by nothing that a local process can present. Until Option 2 exists, the honest configuration has an **empty `owner` list**: the tier that cannot be authenticated is the tier nobody gets. `trusted` and `unknown` alone already buy the stranger protections that T11 is about — a stranger cannot reach `code_interpreter`, cannot answer somebody else's approval, and does not get the persona memory in the prompt.

That last point is the useful one and it is easy to miss. Most of the value of finding T11 is in the `unknown` tier, and `unknown` needs no login at all: it is the default for anyone unlisted. Turning the feature on with an empty `owner` list closes the stranger half of the finding immediately, costs nothing, and leaves no tier claiming an authentication that does not exist.

**What the Matrix hub needs before it ships:** Option 3, plus Option 1 already landed, plus the data-at-rest control the threat model already names. The hub is where an unauthenticated `owner` tier stops being a theoretical finding and becomes a stranger with a shell.

## Where facial recognition fits, and where it does not

the owner's thought is that `hai-senses` could later carry facial recognition, so the login need not be a password prompt. The honest answer, on the evidence, is that **a commodity webcam face match is a presence signal, not an authenticator** — and that there is a genuinely useful place for it anyway, which is not the login.

`hai-senses` has no camera today. Nothing in this section describes existing code.

### Why it is not an authenticator

NIST's Digital Identity Guidelines do not treat a biometric as a factor at all. SP 800-63B says: _"Biometrics SHALL only be used as part of multi-factor authentication with a physical authenticator (something you have)"_, and _"An alternative non-biometric authentication option SHALL always be provided."_[^80063b4] The reason it gives is not about accuracy: _"Biometric characteristics do not constitute secrets. They can be obtained online or by taking a picture of someone with a camera phone (e.g., facial images) with or without their knowledge."_[^80063b3] A face cannot be kept secret and cannot be revoked. The security in any working face-unlock therefore lives in the binding between the sensor and the verifier, never in the face — which is why the same document requires an authenticated protected channel from a sensor that _"resists sensor replacement"_ before capture even counts.

Android encodes the same conclusion as a hardware requirement. Its biometric classes are separated by spoof acceptance rate, and Class 2 _"can integrate with `BiometricPrompt`, but cannot integrate with Keystore"_ — it cannot release a key.[^android] Camera-only 2D face lands in Class 1 or 2 on typical hardware. Apple's Face ID is the contrast case that shows what the missing hardware buys: a projected dot pattern and an infrared image, matched against depth information _"which isn't found in print or 2D digital photographs"_, plus attention detection.[^faceid] That is a different sensor, not a better model.

The empirical picture on ordinary cameras is worse than the standards imply. Windows Hello face authentication was bypassed by a custom USB device feeding a single valid infrared frame (CVE-2021-34466); Microsoft's mitigation was to stop trusting external USB cameras, and full protection requires firmware shipped by the manufacturer.[^hello] An HAI OS camera would be exactly the untrusted external or laptop webcam with no attested capture path that this fix excluded. Researchers defeated commercial motion-based liveness in roughly half of trials using textured 3D models built from an average of fifteen public photographs.[^virtualu] And the open-source stacks a sidecar would actually use — dlib's `face_recognition`, InsightFace — are embedding-and-distance with no liveness check at all, so a phone screen held to the lens is an accepted match. There is no bug there to fix; there is simply no check.[^deepface]

NIST has measured how well passive liveness detection works, in NIST IR 8491, and the results cut both ways. The best commercial algorithms drive printed-photo and replay attacks to essentially zero, but the report's own summary is that _"PAD performance varied widely across algorithms, use cases, and PA types, with only a small percentage of algorithms evaluated demonstrating notable detection capabilities"_, and it is explicitly silent on attacks that subvert the software after capture.[^ir8491] That last exclusion is the one that decides the question locally: creating a fake camera on Linux is `modprobe v4l2loopback` and one `ffmpeg` command, needing no privilege beyond the account being authenticated.

Everyone else who ships this locally reaches the same place. Frigate's face recognition attaches a name to a detected person as a label for the interface and for notifications; its documentation discusses training data and overfitting and does not mention liveness, spoofing or authorization, and Frigate's own login is a separate subsystem.[^frigate] The common Home Assistant stack drives presence, lights and notifications; Home Assistant's own authentication is a password with optional TOTP. No local system found in this survey authorizes anything on a face.

Then there is the asymmetry that settles it. The threat model here is a person physically at the desk, and the attack costs a printed photograph or an unlocked phone showing a stored picture. That is cheaper than the lock in every case where the lock is worth having.

### Where it does fit

Two places, both real, neither of them a login.

**As an activation factor on top of a possession factor.** This is the shape NIST blesses: something-you-have carries the security — the machine's TPM, a hardware token, a key file — and the face unlocks it locally, with the comparison never leaving the box and the sample erased after the transaction. The claim becomes "this key is on this machine _and_ a face matched", which is a multi-factor authenticator with a biometric activation step rather than a biometric login. If Option 2 is ever built, this is how a face can plug into it, and the possession factor has to exist first regardless.

**As continuity that can only take privileges away.** A stronger factor opens the owner session; the camera answers "is the same person still sitting there", and its only permitted effects are _degrading_ ones — end the session early, drop to read-only, force a fresh unlock. This is exactly how the desktop operating systems treat presence, and Microsoft's own taxonomy draws the line for us: a presence sensor performs facial presence detection, and _"facial presence detection does not involve distinguishing one face from another face"_; presence wakes the machine, and Hello authenticates it.[^presence] Zero-trust practice treats such signals as inputs to a risk decision that can force a step-up, never as the credential.[^80207]

The design rule that falls out of this is short enough to state once and enforce forever: **a face may shorten an owner session, never start one and never extend one.** A signal that is monotone in the safe direction cannot be attacked with a photograph, because nobody spoofs a face in order to be logged out.

## The open question

This is the one thing an agent must not resolve by guessing. It is written in `DECISIONS.md`'s entry shape and can be pasted into section D as it stands.

---

### D.11 What the `owner` trust tier is allowed to mean

**Today:** nothing authenticates a _human_ anywhere in HAI OS. Since 2026-09-08 each component has a token of its own (`~/.config/hai/tokens/<principal>`, minted by `machine/install/install.sh`), so the components are distinguishable from one another — but the owner, the unattended background operator, and any process running as the same Unix user can read every one of those files and so are still one principal. `[channel.identity]` is off (`machine/THREAT_MODEL.md`, "What is actually switched on"), and `resolve_trust` (`EvolveJarvis/src/openjarvis/security/trust.py:61`) is a lookup table over sender strings, not an authenticator. An approval answered through `/v1/approvals/{id}/approve` means "something holding the token said yes".

**Alternative:** an owner session with a lifetime — an unlock through a factor the agent cannot drive (a passphrase to a trusted prompt, a FIDO2 tap via `libfido2`, or delegation to polkit's `auth_admin`), cached for a TTL the way `gpg-agent` caches a passphrase, outside which no message resolves to `owner` and no approval can be answered. The cost is not the code. It is that the background operator loses the ability to act with the owner's authority whenever the session has lapsed, which is the point of the control and also a direct reduction in what an always-on system can do unattended. Where that line sits — how long the session lasts, whether an unattended tick may hold one at all, whether a lapsed session parks work or drops it — is a judgement about how he wants to live with the machine.

**Files that would change:** `machine/install/install.sh` (mints the credential set), `hai-context/src/hai_context/auth.py`, `hai-surface/src/hai_surface/gateway.py` and `hai-senses/src/hai_senses/ingest.py` (authentication returns a principal, not a boolean), `EvolveJarvis/src/openjarvis/server/approval_routes.py` (an answer carries a session), `background/runner.py` (what an unattended tick may do without one), and `~/.openjarvis/config.toml` (`[channel.identity]`).

**Independent of the answer**, and not blocked on it: per-principal credentials, `[channel.identity]` enabled with channel-qualified entries and an empty `owner` list, and the `senses` channel excluded from the trust map. That closes the stranger half of T11 without claiming an authentication that does not exist. See `docs/identity.md`.

**Who:** owner only.

---

## Sources

[^trifecta]: Simon Willison, _The lethal trifecta for AI agents_, 16 June 2025. <https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/>

[^unix]: `unix(7)`, Linux man-pages. <https://man7.org/linux/man-pages/man7/unix.7.html> and `socket(7)` <https://man7.org/linux/man-pages/man7/socket.7.html>

[^pidfd]: _File descriptors for process credentials_, LWN. <https://lwn.net/Articles/926312/>

[^dbus]: D-Bus Specification, authentication and message bus. <https://dbus.freedesktop.org/doc/dbus-specification.html>

[^sdbus]: `sd_bus_creds_new_from_pid(3)`. <https://man.archlinux.org/man/sd_bus_creds_new_from_pid.3.en>

[^polkit]: polkit(8), subjects, authorization results and authentication agents. <https://polkit.pages.freedesktop.org/polkit/polkit.8.html>

[^polkitcve]: CVE-2013-4288, Red Hat Bugzilla 1002375. <https://bugzilla.redhat.com/show_bug.cgi?id=1002375>

[^xpc]: _XPC audit token spoofing_, Computest Sector 7 (CVE-2023-32405). <https://sector7.computest.nl/post/2023-10-xpc-audit-token-spoofing/>

[^pam]: `PAM(8)`, Linux man-pages. <https://man7.org/linux/man-pages/man8/PAM.8.html>

[^miller]: Mark S. Miller, _Robust Composition: Towards a Unified Approach to Access Control and Concurrency Control_. <https://papers.agoric.com/assets/pdf/papers/robust-composition.pdf>

[^capnp]: Cap'n Proto RPC: capabilities. <https://capnproto.org/rpc.html>

[^fuchsia]: Fuchsia, _Zircon handles_. <https://fuchsia.dev/fuchsia-src/concepts/kernel/handles>

[^wayland]: `security-context-v1`, Wayland protocols. <https://wayland.app/protocols/security-context-v1>

[^wick]: Sebastian Wick, _On the usefulness of SO_PEERPIDFD_. <https://blog.sebastianwick.net/posts/so-peerpidfd-usefulness/>

[^mcp]: Model Context Protocol, _Authorization_ (2025-06-18). <https://modelcontextprotocol.io/specification/2025-06-18/basic/authorization>

[^a2a]: A2A Protocol specification and _Enterprise-ready_. <https://a2a-protocol.org/latest/specification/> · <https://a2a-protocol.org/latest/topics/enterprise-ready/>

[^langgraph]: LangGraph Platform, _Authentication and access control_. <https://docs.langchain.com/langgraph-platform/auth>

[^matrix]: Matrix client-server API, _Device verification_ and cross-signing. <https://spec.matrix.org/latest/client-server-api/#device-verification>

[^sas]: matrix-js-sdk advisory GHSA-5w8r-8pgj-5jmf (SAS device/key confusion). <https://github.com/matrix-org/matrix-js-sdk/security/advisories/GHSA-5w8r-8pgj-5jmf>

[^signal]: Signal, _Verified safety number updates_. <https://signal.org/blog/verified-safety-number-updates/>

[^gpgagent]: GnuPG manual, _Agent Options_ (`default-cache-ttl`, `max-cache-ttl`, `pinentry-program`, the `confirm` flag). <https://www.gnupg.org/documentation/manuals/gnupg/Agent-Options.html>

[^cryptenroll]: `systemd-cryptenroll(1)`, `--fido2-device`, `--fido2-with-user-presence`, `--fido2-with-client-pin`. <https://man.archlinux.org/man/systemd-cryptenroll.1.en>

[^libfido2]: Yubico `libfido2` and `fido2-assert(1)`. <https://developers.yubico.com/libfido2/> · <https://developers.yubico.com/libfido2/Manuals/fido2-assert.html>

[^80063b4]: NIST SP 800-63B-4, _Digital Identity Guidelines: Authentication and Authenticator Management_, §3.2.3 Biometrics (final, July 2025). <https://pages.nist.gov/800-63-4/sp800-63b.html>

[^80063b3]: NIST SP 800-63B (rev. 3), §5.2.3 Use of Biometrics. <https://pages.nist.gov/800-63-3/sp800-63b.html>

[^android]: Android, _Measuring biometric unlock security_ (Class 1/2/3, spoof acceptance rate, Keystore integration). <https://source.android.com/docs/security/features/biometric/measure>

[^faceid]: Apple Platform Security, _Face ID and Touch ID security_. <https://support.apple.com/guide/security/face-id-and-touch-id-security-sec067eb0c9e/web>

[^hello]: Microsoft, KB5005478 — Windows Hello CVE-2021-34466. <https://support.microsoft.com/en-us/topic/kb5005478-windows-hello-cve-2021-34466-6ef266bb-c68a-4083-aed6-31d7d9ec390e>

[^virtualu]: Xu et al., _Virtual U: Defeating Face Liveness Detection by Building Virtual Models from Your Public Photos_, USENIX Security 2016. <https://www.usenix.org/conference/usenixsecurity16/technical-sessions/presentation/xu>

[^deepface]: DeepFace's opt-in `anti_spoofing` flag, the exception among open-source stacks. <https://sefiks.com/2024/06/08/face-anti-spoofing-for-facial-recognition-in-python/>

[^ir8491]: NIST IR 8491, _FATE Part 10: Performance of Passive, Software-Based Presentation Attack Detection Algorithms_, September 2023. <https://doi.org/10.6028/NIST.IR.8491> · track page <https://pages.nist.gov/frvt/html/frvt_pad.html>

[^frigate]: Frigate NVR, _Face recognition_. <https://docs.frigate.video/configuration/face_recognition/>

[^presence]: Microsoft, _Presence sensing_ (Category I presence sensor; lock on leave; wake on approach). <https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/sensors-presence-sensing>

[^80207]: NIST SP 800-207, _Zero Trust Architecture_. <https://csrc.nist.gov/pubs/sp/800/207/final>
