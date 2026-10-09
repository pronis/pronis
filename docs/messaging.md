# Messages

HAI OS lets the people who run it write to each other from the cockpit, and
will later bring each person's own messaging apps (WhatsApp, Signal and the
rest) into the same inbox. A message between people is encrypted on the
sender's machine and decrypted only on the readers' machines. No central
server is involved: every box runs its own small chat server, and the boxes
talk to each other directly over the tailnet. This page describes how that
works and how far it is built; every part is marked built or not built.

The decisions behind it are D.73 to D.76 in `DECISIONS.md`. The detailed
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
you type        the cockpit panel keeps the message on your machine first
encrypt         it is encrypted for every device of every person in the chat
your server     your box's own server takes it at once, even with no network
deliver         your server sends it to each friend's box over the tailnet;
                a box that is off gets it when it is next on
decrypt         each reader's own cockpit decrypts it with keys only it holds
```

A message is never delivered twice: every send carries an id the receiving
server remembers, so a retry is recognised as the same message.

## Apps you will be able to connect

Not built yet: this part comes once chat between people works. Connecting an
app works through a bridge, a small program that runs on your own box, signs
in to that app as you (usually by scanning a QR code, the way you link a new
device), and shows its chats in this panel. Your bridges plug into your own
box's chat server only, so connecting one needs *My own server*; nobody else's
machine ever sees them.

The bridges are the open-source mautrix ones. Each network carries a warning,
shown in full before you connect, because some apps forbid unofficial
clients. These risk levels are a starting estimate, still to be checked
against each app's own terms:

| Risk | Apps | Why |
| --- | --- | --- |
| Low | Signal, Telegram, Google Messages, Bluesky, IRC, Zulip | They offer linked devices or an open interface. Telegram needs a key you create at my.telegram.org. Google Messages needs your phone to stay on. |
| Medium | WhatsApp | Its terms forbid unofficial clients, although it rarely acts against bridges. |
| Medium | Slack, Google Chat, Google Voice | Your workspace's or account's rules apply, and an administrator may see a new client sign in. |
| High | Instagram and Messenger, Discord, LinkedIn, Twitter/X | Their terms forbid unofficial clients and accounts do get restricted or banned; connecting one asks you to confirm you accept that. |
| Not available | iMessage | Its bridge needs a Mac. |

A bridged chat is not end to end encrypted the way chat between HAI OS boxes
is: the bridge on your box decrypts it to pass it on, and the other app sees an
ordinary chat. Each bridged room will say which app it comes from.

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
button, even when the cockpit is closed. The notification can say who wrote
but never what: messages are encrypted end to end, so only the open chat
panel, which holds your keys, can read them. Opening the conversation marks it
read, and the dot and the count clear with it. Your box learns of new messages
by asking its server every fifteen seconds, so a notice can lag by that much.

## What to know before relying on it

- **A friend must open Messages once before you write.** A message is
  encrypted for the devices its readers have at the moment it is sent. A
  friend who has never opened Messages has none yet, so the chat warns
  "Ana hasn't opened Messages yet, so they won't be able to read what you send
  now": what you send then stays unreadable for them for good. A message that
  cannot be read says why rather than showing a blank, for example "Sent
  before you joined this chat."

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
| The Messages button and panel in the cockpit | built: the button left of the online dots opens the panel, which signs in to your own server through the cockpit's connection; your access token never reaches the page |
| Encryption, cross-signing and key backup in the panel | built: the first time you open the panel it shows your recovery key once, to write down; a new device asks for it and then reads your backed-up keys. Proven on throwaway servers (`hai-surface/integration/matrix_panel.py`) |
| Rooms, conversations and sending | built: the panel lists your chats (direct ones first, unread counts, invitations at the top with Accept and Decline), shows the open chat with sender names and times, loads older messages as you scroll up, and sends plain text (Enter sends, Shift+Enter starts a new line). "New chat" takes a friend's full Matrix id (`@name:server`) and makes an encrypted room; every room the panel makes is encrypted, and a room made elsewhere without encryption opens with "This room is not encrypted" and no way to write. A message that cannot be read yet says so and fills in when the key arrives. Proven between two federated throwaway servers (`hai-surface/integration/matrix_chat.py`); a list of friends' ids is not built |
| Queue for messages written while your own server is restarting | built: a message you send is first saved in your browser, on your own machine, and shown as "waiting" until your server has it. If your server is down, or you close and reopen the cockpit, the panel keeps trying and sends it when the server is back, once and in the order you wrote them; the panel also counts what is waiting. While waiting, the text sits unencrypted in that browser's storage, and is encrypted only as it is sent. Proven on throwaway servers (`hai-surface/integration/matrix_outbox.py`). A message the server refuses for good (for example after you left the room) stays marked "not sent" and is not retried |
| Your messaging apps (bridges), with a warning per network | not built: after the chat works |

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
