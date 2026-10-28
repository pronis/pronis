# Messages

HAI OS lets the people who run it write to each other from the cockpit, and
will later bring each person's own messaging apps (WhatsApp, Signal and the
rest) into the same inbox. A message between people is encrypted on the
sender's machine and decrypted only on the readers' machines. No central
server is involved: every box runs its own small chat server, and the boxes
talk to each other directly over the tailnet. This page describes how that
works and how far it is built; every part is marked built or not built.

The decisions behind it are D.73 to D.76 and D.78 in `DECISIONS.md`. The detailed
implementation plan, step by step, is `hai-texting/docs/MESSAGING.md`.

## Two things in one system

1. **Chat between people.** Everyone who runs HAI OS can write to everyone
   else who does, one to one or in groups. This is built first.
2. **Your own messaging apps.** Your WhatsApp, Signal, Telegram and others,
   connected on your own box only and shown in the same inbox. This is built
   once the chat works, on the same foundation.

## It is your choice

Messages is off until you turn it on in setup, and each part is chosen on its
own: you can chat with the group without connecting any of your apps, or
connect your apps without chatting with anyone. The cockpit's setup card asks
once, with a button per answer, and stops asking when you have answered;
choosing *My own server* there opens the installer in a terminal tab to set it
up (`install.sh --messages off|own|friend` gives the same answer from a shell).
Setup offers three answers:

- **Off** (the default). Nothing is installed and nothing on your box is
  reachable for chat.
- **My own server** (recommended). Your box runs its own chat server, as
  described below. Setup shows one command to run with `sudo` once, which lets
  your server be reached by your friends' servers over the tailnet; until you
  run it, your server works but reaches nobody.
- **An account on a friend's server.** Nothing runs on your box: your cockpit
  signs in to an account a friend creates for you on their box. Messages are
  still encrypted so that their server cannot read them, but you can chat only
  while their box is on, and connecting your own apps later needs a server of
  your own.

## The idea in one paragraph

Matrix is an open protocol for chat in which servers talk to each other, the
way mail servers do. Tuwunel is a small Matrix server written in Rust. Each
HAI OS box runs its own Tuwunel with a single account, its owner's, created
during setup: there is nothing to sign up for and no password to remember.
When you write to a friend, your box's server delivers the message to your
friend's box's server over the tailnet. A conversation lives on the server of
every person in it, so no one person's machine is something the others depend
on. Later, the bridges that connect your other messaging apps will plug into
your own box's server too, so they never touch anyone else's machine.

## How a message travels

```
you type        in the Messages panel, on your machine
encrypt         it is encrypted for every device of every person in the chat
your server     your box's own server takes it at once, even with no network
deliver         your server sends it to each friend's box over the tailnet;
                a box that is off gets it when it is next on
decrypt         each reader's own cockpit decrypts it with keys only it holds
```

A message is never delivered twice: every send carries an id the receiving
server remembers, so a retry is recognised as the same message.

## Apps you will be able to connect

Built, for the networks listed below. Connecting an
app works through a bridge, a small program that runs on your own box, signs
in to that app as you (usually by scanning a QR code, the way you link a new
device), and shows its chats in this panel. Your bridges plug into your own
box's chat server only, so connecting one needs *My own server*; nobody else's
machine ever sees them.

To connect one, open Messages and choose **Connect a network** at the top of
the panel. The list shows each network with its risk and whether it is
connected; choosing one shows its full warning, and a high-risk network makes
you tick an acknowledgement. **Install** downloads the bridge in the
background: you can close the panel and the install carries on, and the row
reads "Installing…" until it turns into **Open**. **Open** shows your chat with
the network's bot, which sends the QR code or asks for what it needs; **Sign in
again** asks the bot for it a second time. A network that signs in without a QR code says
"start signing in" on that button instead, and its details say what to paste: for Slack, a
token and a cookie copied from the browser on a computer. If an install fails, the row says
why and offers **Retry**. To have bridges installed by setup instead, list them with
`install.sh --bridges signal,telegram` (see
[the how-to](how-to/how-to-connect-your-messaging-apps.md)).

The bridges are the open-source mautrix ones. Each network carries a warning,
shown in full before you connect, because some apps forbid unofficial
clients. Each level rests on the terms the panel links to:

| Risk | Apps | Why |
| --- | --- | --- |
| Low | Signal, Telegram, Google Messages, Bluesky, IRC, Zulip | They offer linked devices or an open interface. Telegram needs a key you create at my.telegram.org. Google Messages needs your phone to stay on. |
| Medium | WhatsApp | Its terms forbid unofficial clients, although it rarely acts against bridges. |
| Medium | Slack, Google Chat, Google Voice | Your workspace's or account's rules apply, and an administrator may see a new client sign in. |
| High | Instagram and Messenger, Discord, LinkedIn, Twitter/X | Their terms forbid unofficial clients and accounts do get restricted or banned; connecting one asks you to confirm you accept that. |
| Not available | iMessage | Its bridge needs a Mac. |

A bridged chat is not end to end encrypted the way chat between HAI OS boxes
is: the bridge on your box decrypts it to pass it on, and the other app sees an
ordinary chat. Each connected app's chats are grouped in a space named after
it, which the panel's sidebar lists. The box must be on for a bridge to
receive.

## What keeps it private

- **End to end.** Keys live on each person's devices. The servers carry
  messages they cannot read, your own included.
- **Verified devices.** Each account has a cross-signing key that vouches for
  its devices, so a device someone adds without your keys shows as untrusted.
- **Key backup.** Your keys are backed up, encrypted under a recovery key only
  you hold, so a new device can read old messages once you enter it. Lose the
  recovery key and every device at once, and old messages cannot be read by
  anyone.
- **Private network.** Servers answer only over the tailnet and only to the
  boxes of people you chat with.

## Knowing a message arrived

A new message raises a notification and lights an orange dot on the chat
button, even when the cockpit is closed. A message that came in through one of
your bridged apps (WhatsApp, Signal) shows in full in the notification and in
Activity, with the chat's name and who wrote: the bridge on your box encrypted
it, so your box holds its key and reads it locally. A message from a plain
Matrix chat says only who wrote and "New message", because only the open chat
panel holds the keys for it. The text is shown to your cockpit alone: agents
and the session log see only "New message". Clicking the notification, or its
line in Activity, opens Messages on that message. A message from a group chat
(a room that is not one of your direct chats) is quiet: it gets its line in
Activity and counts for the dot, but no popup and no orange line. To have a
group pop up, open the room's menu in Messages, choose Notifications, then All
Messages. WhatsApp's own Favorites list does not do this, because the bridge
ignores it. The notifications page (the "?" on the Activity panel) lists every
quiet case and do not disturb. Opening the conversation marks it
read, and the dot and the count clear with it. Your box learns of new messages
by asking its server every fifteen seconds, so a notice can lag by that much.

## What to know before relying on it

- **A friend must open Messages once before you write.** A message is
  encrypted for the devices its readers have at the moment it is sent. A
  friend who has never opened Messages has none yet, so what you send then
  stays unreadable for them for good. The panel does not warn about this.
- **A message written while your own server is down is lost.** The panel
  shows it as sent, but it never arrives, and after a reload it is gone. This
  only happens while your box's own chat server is restarting or updating; a
  friend's box being off is fine, since your server keeps the message for
  them. Keeping such messages until the server is back is the next thing to
  build.

- **A box must be on to receive.** A message to a friend whose box is off
  waits on your box and is delivered when theirs is next on. If the two of
  you are rarely on at the same time, a box that is always on (a home server)
  can join your chats as an ordinary member so messages wait there instead;
  it cannot read them. A box coming back fetches what it missed from that
  member the next time anyone writes in the chat, not before.
- **Your box's chat name is permanent.** It comes from your machine's tailnet
  name when setup first runs. Renaming that machine in Tailscale afterwards
  cuts it off from its own account and keys.
- **Who your server talks to.** It talks to no other server until you name
  one, and a chat needs both of you to name each other. On your box:
  `hai-texting/.venv/bin/python -m hai_texting.cli matrix friend add <their box's tailnet name>`
  (`friend remove` takes it off again, `friend` alone lists them); the server
  restarts by itself to apply it.
- **Friends on another tailnet** share their machine with yours in Tailscale
  (and you with theirs), the same way they share any other machine.

## Status

| Part | State |
| --- | --- |
| Decisions and design (D.73–D.75) | built |
| Federation between boxes, proven on throwaway servers | built: messages reach a box that was off exactly once, and servers off the list are refused |
| The Messages choice in setup, and a chat server on your box if you choose it | built: the setup card and `install.sh` both ask; "my own server" installs the server, creates your account and, once you have run the one root command it prints (`sudo tailscale serve --bg --https=8448 http://127.0.0.1:18707`, which publishes only the chat server's port to your tailnet), publishes it to friends. Two real boxes have exchanged encrypted messages this way. The "account on a friend's server" choice is recorded but not built |
| The Messages button and panel in the cockpit | built: the button left of the online dots opens the panel, which is Cinny, an open-source Matrix web app, served by your box on `127.0.0.1:18708`. It signs in by itself: the cockpit asks your server for a one-time sign-in code and hands it to Cinny, which keeps its own session. In the HAI window Cinny is a view of its own over the Messages dialog (since 2026-10-11), so that session survives a window restart; in a plain browser it is a frame. The dot and the notice still come from the cockpit. If you already have a Matrix account (the setup card asks), a button in the dialog switches to a second Cinny on `127.0.0.1:18709` where you sign in yourself; the HAI sign-in code is never given to it. That second Cinny loads with the window too, so the account keeps syncing, and its own new-message notifications go to the desktop's notification service like any application's, named "Other Matrix account" (since 2026-10-27; HAI OS cards of its own from 2026-10-23, which ignored do not disturb), so they get a popup card, an Activity line and do not disturb; clicking one opens Messages on that account. They carry no message text, are not told apart into group and one-to-one chats, and stay off the Messages dot, which is the HAI account's; the Inbox leaves them out unless that application is switched on there |
| Encryption, cross-signing and key backup in the panel | built, by Cinny, with its own screens for the recovery key and for verifying a new device |
| Rooms, conversations and sending | built, by Cinny: your chats, invitations, new chats by a friend's full Matrix id (`@name:server`), replies, reactions, images and files. Before 2026-10-10 this was a panel written for HAI OS (D.78 says why it was replaced) |
| Queue for messages written while your own server is restarting | not built: the panel written for HAI OS had one, Cinny has none (see "What to know" above). Messages queued in that old panel at the switch were never sent |
| Your messaging apps (bridges), with a warning per network | built: eleven networks are pinned with their risk and warning. Messages shows **Connect a network**: the list, the warning (a tick box for high risk), **Connect** (installs the bridge and registers it with your own server only), then your chat with the network's bot for the QR code. `install.sh --bridges <list>`, or the same stored setting, enables listed bridges on a box with *My own server*, and the git sync re-enables a bridge whose pinned version changed and keeps Cinny at its pin. Proven on a throwaway server up to the bot's QR code (`hai-texting/scripts/matrix-bridges-probe.py`). Discord, Google Chat and IRC have no usable release yet. Not built: disconnecting from the panel, a setup-card button for the bridge list (the list is shown there, set with `install.sh --bridges`). A network that needs your own key (Telegram's `api_id` and `api_hash`) asks for it on its page before Install, and a bridge that keeps stopping shows why in its row. Audited on a throwaway box 2026-10-10 (B6, below). Tuwunel's log no longer carries a bridge's `hs_token` (log filter in its config, proven by re-running the audit), and its data and config directories are private (0700). Still open: a redacted registration command stays readable in Tuwunel's database files, which is why those directories are private, not a fix (decided by Claude, open to the owner's review) |

Proven along the way: signing in to Tuwunel with a Forgejo account works
(`hai-texting/scripts/matrix-sso-probe.py`). The distributed design does not
need it, so it is kept as evidence, not used.

## Not covered yet

- **AIs in the chat.** Each person's assistant could one day join a chat, and
  people could talk to each other's assistants. What a friend may ask of your
  assistant has to be designed first, so for now no assistant joins, reads or
  answers.
- **Phones.** The cockpit is the client. Any Matrix app can sign in to your
  box's server over the tailnet, but that has not been tried or designed.

## Linking safety

Connecting an app means a phone is linked to your box. The box enforces what it can, and the
rest is yours to check.

- **Only you can talk to a bridge's bot.** Anyone else's invite is ignored and their commands
  (`help`, `login`, `list-logins`) get no answer at all, even if they are let into your chat with
  the bot. This is tested against the real WhatsApp and Signal bridges on a throwaway server.
- **One account per network.** The bridge refuses a second login until you log out of the first,
  telling you so in the chat. Bluesky's bridge is too old to do this; there, **Sign in again** is
  switched off and you log out and in by typing to the bot yourself.
- **Your link has a name.** The phone's linked-devices list shows "HAI OS" and your server's name
  for WhatsApp, Signal, Telegram and Google Messages, so you can tell it from any other. A new name
  only reaches the phone when you next link, so do not relink just to rename.
- **No log file.** The bridges write to the system journal only, because WhatsApp's warnings carry
  the phone numbers of your chats.
- **Backfill.** After a login the bridge copies the latest 50 messages of each chat, the setting
  Beeper's bridge manager uses. Longer history needs a server that can insert old messages, which
  this one cannot. A box on the network's install page raises it to 1000 per chat, at the cost of a
  slower first sync; it applies to chats linked after you tick it.
- **Old WhatsApp media is your choice.** Photos and videos WhatsApp no longer keeps can be requested
  from your phone automatically during backfill. That costs the phone battery and data, so it is
  off unless you tick the box when installing. You can still fetch one file by reacting to it with
  the recycle emoji.

What you still have to do: link only your own account; never scan a QR code someone sent you or one
shown anywhere but the chat the cockpit opened (linking someone else's account without their consent
is illegal interception); and after linking, open the linked-devices list on your phone and remove
anything you do not recognise. Do not use **Sign in again** repeatedly: WhatsApp has deactivated
accounts that were linked and logged out in a loop, so use it only when the bridge says it was logged
out. Details and tests: `hai-texting/docs/MESSAGING.md`, B7.

## Bridges audit (B6)

Date: 2026-10-10. Everything below ran on a throwaway Tuwunel in Docker (container
`haichat-audit-bridges-tuwunel`, a temporary home directory, removed afterwards) with the
real `hai-texting` code enabling the WhatsApp and Signal bridges. The run is
`hai-texting/scripts/matrix-bridges-audit.py`, which builds on the earlier probe
(`matrix-bridges-probe.py`). Nothing on the live box was touched. Tokens are named here
by their first four characters at most.

**1. Does a bridge connect up to its QR code? Yes.** The audit enabled WhatsApp and
Signal with `bridge_run.enable`, started each bridge binary, opened a direct chat with
each bot, and sent `login qr` to the WhatsApp bot. The bot answered with an `m.image`
message (the QR code), and the run printed `Q1 whatsapp: bot answered login qr with an
m.image (the QR): True`. No phone was paired. Both bots greeted the owner in an
unencrypted direct chat.

**2. Is the registration only on this box's own server, and does the bridge listen on
loopback only? Yes for the listener; the "no other server" half is argued, not tested.**
The generated `config.yaml` has `appservice.address: http://127.0.0.1:18720`
and `hostname: 127.0.0.1` (Signal: 18721), and `registration.yaml` carries the same
loopback `url`. `ss -ltnH` shows the bridges listening on `127.0.0.1:18720` and
`127.0.0.1:18721` only, and a connection to the same ports on the machine's LAN address
was refused (errno 111). The throwaway Tuwunel itself listened on `127.0.0.1` only. The
registration reaches the server through the admin room (`!admin appservices register`),
so it exists in that one server's database; Tuwunel has no way to send it to another
server, and a bridge token only works against the server that knows it. Not tested: a
second server asked to accept the token, and the live deployment's firewall.

**3. Do tokens appear in logs, tracked files or readable files? One leak found.**
The audit collected every secret from both bridges' `config.yaml` and
`registration.yaml` (`as_token`, `hs_token`, `pickle_key`, the provisioning
`shared_secret`, the signing and server keys; the double-puppet secret is the string
`as_token:<as_token>`, so it is covered by the as_token) plus the owner's access
token, and searched every file under the throwaway home as bytes. The bridge
logs (`whatsapp.log`, `signal.log`, at the default level) held none. The files that
hold them are the intended ones: `config.yaml` and `registration.yaml` (both mode 0600
in a 0700 directory), the owner's credential files (0600), and Tuwunel's database
files. In the tracked files of `hai-texting`, `hai-surface` and `hai-os` a search for
`as_token`, `hs_token`, `shared_secret` and `pickle_key` followed by a value of 20 or more
characters found nothing; the only matches are placeholders (`REPLACE_ME_*` in
`hai-texting/docs/compose.yaml`, the example config fixture, and test values). The
gateway logs only `matrix op <op name>` (`hai-surface/src/hai_surface/matrix_tunnel.py:157`)
and `matrix <METHOD> <path>` (line 189): no token and no network name. That was read from
the code, not from a live gateway log. **The leak:** Tuwunel's own container log contained each bridge's
`hs_token` four times, in the warning `Could not send request to appservice "whatsapp"
at http://127.0.0.1:18720: reqwest::Error { ... url: ".../transactions/<id>?access_token=<hs_token>" ...}`.
It is written whenever Tuwunel cannot reach a registered bridge: here between
registration and the bridge starting, and while it restarted. On a real box that goes to
the journal of the user running Tuwunel. The `hs_token` lets the holder send events to
the bridge's loopback listener, which is why it matters less than the `as_token`, but it
is a secret in a log.

**Fixed 2026-10-10.** Tuwunel 1.9.3 writes the warning from
`src/service/appservice/request.rs` (and a similar one in `ping.rs`), and the error it
prints carries the URL with `?access_token=<hs_token>`; no other module logs it again.
`hai_texting.matrix.render_config` now writes `log = "info,tuwunel_service::appservice=error"`
into `tuwunel.toml`, so those warnings are not written (the key takes an EnvFilter
directive string). Proof, with the same audit script on a fresh throwaway Tuwunel that
uses `render_config`'s output: Tuwunel's container log held each bridge's `hs_token`
4 times before (2 secrets per bridge, config and registration copy, 2 hits each), **0**
after; with the `log` line removed again the audit found them back (8 hits over the four
names), and with it restored 0. The git sync re-renders the config and restarts a running
`hai-tuwunel` after a pull that changes `matrix.py`, so a box already set up gets it too.
Also noted: the files in Tuwunel's database directory were mode 0644 in directories
0755; `init` now sets the config directory, the data directory and `db` to 0700 on every
run.

**4. Does the redacted `!admin appservices register` event still hold its content?
Yes, in the database files, and Tuwunel has no setting to purge it.** The admin room is
not encrypted (`GET .../state/m.room.encryption` answered 404), so the command, with both
tokens, is sent as plain text. `admin_command` redacts it after the server replies. To
tell the event apart from the registration Tuwunel legitimately stores, the audit also
sent a canary message (a random string used nowhere else) into the admin room and
redacted it the same way. After redaction, the client API no longer serves either
event's content: `/event` and `/context` returned `content: {}`, and Tuwunel's own
`!admin debug get-pdu` showed the redacted form with a `redacted_because` entry and no
secret. The raw database files told a different story: the canary and the text
`appservices register` followed within 3000 bytes by the WhatsApp `as_token` were found
in the RocksDB write-ahead log (`.log`) right after the redaction, and still in a table
file (`.sst`) after the server was restarted. The values are stored uncompressed here
(Tuwunel's default is zstd; small blocks were not compressed). So redaction hides the
content from clients but does not erase the bytes. How long they stay: until RocksDB
compaction rewrites that file, which is not tied to time and was not forced; Tuwunel's
example configuration has no redaction-retention key (searched for `redact` and
`retention`). The practical weight is limited: the same tokens are also stored in
Tuwunel's appservice registration table, so anyone who can read the database files has
them anyway; the extra exposure is a copy in the write-ahead log and table files, and in
any client that received the event before the redaction (for instance Cinny's local
cache; not checked). Decision, decided by Claude 2026-10-10, open to the owner's review: registration stays
through the admin room. Setting `appservice_dir` and writing `registration.yaml` there was
considered and rejected: the same tokens already live in Tuwunel's appservice table inside
the same database files, so the redacted copy adds little; `appservice_dir` is read only
at Tuwunel's startup (`src/service/appservice/mod.rs`, `load`), so every Connect would
restart the chat server (Cinny silently loses a message sent while it is down); and a
registration present both there and in the database makes startup fail with "Duplicate
id". Instead the data and config directories are 0700, so the database files are readable
by the owner only.

**5. Can a non-cockpit principal or a crafted network name reach a subprocess? No.**
`matrix_tunnel.serve` closes any principal other than the cockpit with code 1008 before
it reads a frame (`matrix_tunnel.py:112-113`); `test_only_the_cockpit_may_ask` in
`hai-surface/tests/test_bridges.py` connects as a non-cockpit principal, expects 1008,
and asserts the stub command was never run. The network name goes through `_row` in
`hai-surface/src/hai_surface/bridges.py`, which requires a string matching
`[a-z][a-z0-9_]{0,30}` in full, then a catalogue key that is installable, before
`enable` is spawned with the name as one argv item (never a shell).
`test_enable_refuses_a_bad_network_before_running_it` already covered `nope`,
`imessage` (not installable), `../x`, the empty string, `None`, `7` and `whatsapp --purge`;
this audit added `whatsapp;id`, `WhatsApp` and `$(id)`. All 16 tests in the file pass, and each refused
case leaves the stub's call log without any `enable` call.

Open issues from this audit: the redacted registration command surviving in the database
files (question 4; mitigated by 0700 directories, not removed), and the untested
second-server and live-firewall checks (question 2). The `hs_token` in the log
(question 3) is fixed.

