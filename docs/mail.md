# Mail

The Mail panel on the Morning page shows the newest mail of every inbox you have, the mail that matters first. This page explains where that mail is read from, how to add an account, and how the messages are ordered. It is part of [Messaging and mail](messaging.md); the rest of the Morning page is explained in [The Morning page](morning.md).

Nothing about your mail leaves the computer except the login the engine makes to your own mail server for an account you connected to it, and the only model that rates your mail is one you picked for the `morning-brief` job.

The "Morning brief, mail" addon orders the mail; with that addon off, the Morning page shows no mail.

## Where the mail comes from

The panel reads two places, and shows every account it finds in either:

1. **The accounts connected to the engine.** These are the inboxes you added in OpenJarvis's own Data Sources page ("Email (IMAP)" or "Gmail (IMAP)"), or with the **+** in this panel's heading. The engine logs in to each one over IMAP with the address and app password you gave it, and hands the page the newest twelve messages with their text. The page asks again at most every four minutes. An account whose login is refused, because the app password was revoked for example, is named under the list; add it again with a new password and it replaces the old one.
2. **Thunderbird's offline copy**, for every account the engine does not already hold. Thunderbird must keep the account's messages on this computer ("Keep messages for this account on this computer" under the account's Synchronization & Storage), and the mail is as fresh as Thunderbird's last fetch.

The **+** in the heading adds an account. It stays there in the evening too, as does the agenda's calendar **+**: an account can be added at any hour. It opens a form that takes an address, an app password and, if your provider is not a well-known one, its IMAP server. For an address at GMX, web.de, iCloud or Fastmail it also offers **Also show this account's calendar** (ticked by default): once the mailbox is connected, its calendar joins the Agenda too.

Gmail, Outlook, iCloud, Yahoo, Fastmail, GMX and a few others are recognised from the address; otherwise the server is guessed as `imap.` followed by the address's domain. Most providers ask for an app password rather than your normal one (for Gmail: Google Account, Security, App passwords). The engine checks the login before it stores anything, keeps the password in its own credentials file, readable by you alone, and then copies the whole inbox into its knowledge store, the same as when you connect an account from its Data Sources page. From then on your agents can search that mail; anything they read from it counts as external content, which the approval rules treat with more care.

Only the cockpit may read this mail or add an account: a coding agent running in a terminal holds its own key to the same services and is refused both.

Pronis only reads Thunderbird's files, never writes them, so Thunderbird's own maintenance is safe to run. When Thunderbird asks to **compact folders**, accept, and you can let it compact automatically. A message you delete stays in the inbox file, only marked as deleted, until a compaction removes it. The panel already skips messages marked deleted, but they still fill the end of the file, which is the part the panel reads, so compacting lets it see more live mail. The panel spots that the file changed and reads it again; messages are matched by sender, date, subject and message id, which compaction leaves alone. If the panel happens to read the folder's index while Thunderbird is rewriting it, that one refresh may show some messages as read or unread wrongly. The next refresh shows it correctly.

### Connecting mail, calendar and files from OpenJarvis

A new, empty chat in OpenJarvis shows three cards under its greeting: **Mail**, **Calendar** and **Files**. Each one says whether it is connected. Mail counts any connected inbox (Email (IMAP), Gmail (IMAP) or Gmail), Calendar counts Google Calendar, and Files counts Google Drive. When the box has a Google app (`~/.config/pronis/google-client.json`), a **Sign in with Google** button connects Gmail, Drive, Calendar, Contacts and Tasks at once; without one, each card opens its Data Sources card, and [Connect your Google account](how-to/connect-google.md) explains how to make your own app. The cards disappear once all three are connected. In a chat that already has messages, a one-line banner offers the same.

The Data Sources page marks each card with how far it can be trusted. **Tested** means it has run live on a Pronis box (Email (IMAP), Upload and Hacker News). **Beta** means its code is complete and tested, but it has not yet run live here. **Needs your own app** means you must first register an app with that service (Slack, Notion, Spotify, Strava, Dropbox, and the Google cards on a box with no Google app). Cards that cannot work are not shown: iMessage and the Apple apps on Linux or Windows, and WhatsApp and Outlook, whose cards ask for a different login than the connector uses.

Every connected account syncs on its own: once when the engine starts, and again five minutes after each round ends, one account at a time, fetching only what changed since its last sync. **Sync Now** and **Re-sync** on a card still start one at once. The interval is `connector_sync_minutes` under `[server]` in `~/.openjarvis/config.toml`; `0` turns automatic syncing off. For an IMAP account, a message the engine already stored is not downloaded again: the sync remembers which message number became which stored mail (`imap.uids.json` beside the account's credentials), and asks the server only for the Message-ID of one it has no record of. The mail list and the mail watch, which read the newest messages every few minutes, download each message once per engine run and afterwards ask only whether it was read or starred.

## How the mail is ordered

The mail panel lists the messages in up to three groups: **Important**, **Since last night** and **Earlier**.

**Important** comes first, while the "Morning brief, mail" addon is on. It is on by default; the Marketplace switches it off, and the group is then simply absent. It holds the unread mail the `morning-brief` background job rated 7 or more out of 10, at most ten (ten senders when grouped by person, below), the best first. A mail loses a fifth of a point for each day it has waited, so age only breaks near ties: last night's 8 sits above a 9 from a week ago, which still sits above this morning's 7.

A read mail is never Important. Opening an Important mail on this page only shows it: it stays in the group, unread, so you can come back to it. The **✓** at the right of each Important row is how you set one aside: it leaves the group, the next one takes its place, and the mail is marked read on its mail server (for an account connected to the engine; Thunderbird's copy is never written, so there it only leaves this list) and never comes back to Important. Each ✓ press is written to `mail-dismissed.jsonl` beside the rating's state (`~/.local/state/pronis/brief/`), with the score, sender and subject the rating had, so the rating can later be tuned against the mail you set aside.

A conversation takes one row in Important, however many of its mails are unread: its best-rated mail, the newest among equals, so the other places go to other mail. The mails of one conversation are those with the same subject once "Re:" and "Fwd:" are taken off. Pressing its **✓** sets the whole conversation aside, every mail of it marked read and logged; a reply that arrives later is new mail and is rated again. Two senders writing under the same subject (two "Invoice" mails) count as one conversation.

Pronis's own notice mails (subject `Claude Code · …`) are never rated and never Important.

Three kinds of mail lose 3 points:

- Mail that keeps coming in the same shape, such as a monthly receipt or a weekly meeting reminder, once two earlier messages from the same sender with the same subject (numbers and dates aside) have arrived, read or not. A reply or a forward never counts: that is a conversation. A receipt rated 9 drops to 6 and leaves Important, while a 10 still shows. The job remembers those shapes for four months, so the demotion starts working as mail arrives; a deep run (see **reads** below) teaches it the backlog at once.
- A confirmation of something you did yourself (a subject like "Registration confirmed", "Your booking is confirmed", "Confirmation de votre inscription"), the first time, unless someone forwarded it to you.
- Mailing lists, newsletters, promotions and automatic mail (see below), so such mail reaches Important only when the model rated it 10.

A sender your note names by its display name, as it shows in the panel, is judged by your note alone: the 3 points automatic or recurring mail loses are not taken off. Use it for a robot you want to see, such as a platform's daily "you have pending notifications"; a name under four letters is not looked for.

A thread you have already written in gains 2 points, up to 10, so the "I missed that" kind of mail rises without everything else you once answered taking over. The job knows you wrote in a thread when a reply quotes you: its quote names one of your addresses, as in "On Tuesday, you <your address> wrote:", "Le mardi, … a écrit :" or a "From: … <your address>" block. Once one reply shows it, the other mails of that conversation (the same subject without "Re:" or "Fwd:") count too for four months, even when their quote no longer reaches you. The model is also told "you wrote in this thread", and that such a thread usually, not always, needs your answer again. Your addresses are the accounts the panel reads; mail you sent from another address is not recognised.

None of the three applies to a mail whose subject names an obligation: "convocation", "obligatoire", "mandatory", "compulsory", "summons", "oproeping" or "verplicht". A public body's convocation sent from a no-reply address keeps the model's score.

A mail you starred (Thunderbird's star, or the flag of your mail app on an engine account) and left unread is one you kept on purpose: it heads Important with a 10, whatever the model gave it, and never loses points to age or drops off after two months. Take the star off and it goes back to its own score. A star is read at each rating run, so a mail starred after it was rated moves up at the next run, or at once with ↻ (below). Like any mail, a starred one is only seen among the unread messages the job reads (the newest 30 of each inbox by default).

The `morning-brief` job runs from 06:00 every half hour (Background panel), on the model picked on its row. By default that is the model on your inference box when one is plugged in, and this machine's otherwise. It reads the sender, the subject and how personal and urgent the headers say a message is, against your note **What mail matters** (`Profile/mail.md` in the prospecting folder; open it from the job's row or the library, and write in your own words what makes mail important to you). The job writes that note with a starting text the first time it runs; changing it, or the job's model, rates everything again on the next run. Each message is rated once, so most runs ask the model nothing. The page itself never asks the model.

- It rates the accounts connected to the engine, asking the mail server itself for the unread messages, and Thunderbird's offline copy only for an account the engine does not hold, the same rule as the list.
- It rates only unread mail. A message you read elsewhere leaves Important without waiting for the next run: one read in Thunderbird as soon as Thunderbird marks it read, and one read on another device once the page asks the server again (every four minutes at most for the newest twelve, at the next run for older ones).
- By default it rates the newest 30 unread messages of each inbox, however many read ones sit above them. To go through a backlog once, set **reads** on the job's row to a few hundred, press **Run now**, then clear it: what that run found stays under Important, even below the newest rows, until you read it or it is two months old.
- Until the job has run, the group is absent.
- The **↻** at the top of the Mail panel runs the job now, without waiting for its half hour, as **Run now** on its row does. The heading says _rating now…_ until the new rating lands, and Important redraws then; a run that rates many new messages on the model can take a few minutes.

The small button on the **Important** heading switches between one row per mail (**by mail**) and mail grouped by sender (**by person**). Grouped, each sender's name appears once, with how many mails, and a short line per mail under it, opened by a click as usual. Click a sender's name to fold their mails away under it (the caret turns to ▸), and click it again to open them. The page remembers the choice and which senders are folded.

Grouped, Important lists every important mail of its first ten senders instead of ten mails, so four mails from one person leave room for the others. When fewer than ten senders have mail rated 7 or more, the free places go to the next-best unread mail rated 5 or 6, its subject a step dimmer (a mail of that kind from a sender already listed joins them). One row per mail never shows it.

**Since last night** and **Earlier** follow. Inside each, mail you have not opened yet comes first, then the more personal and urgent. A message you have read is dimmed, and the line under the greeting says how many of the night's messages are still unread. Resting the pointer on any mail row shows the start of its text, about the first 480 characters, without opening it or marking it read. How personal a message is:

1. a person writing to you, alone or with up to three people;
2. a thread sent to more people than that;
3. mailing lists, newsletters, promotions and automatic mail, recognised by the headers they carry (an unsubscribe link, a list name, a "no-reply" sender, or the trace a sending service leaves).

A message is urgent when its sender marked it high priority, or when its subject asks for haste: "urgent", "deadline", "overdue", "action required", "security alert", "due today", or in French "rappel", "échéance", "dernier avis". An urgent message moves up one step, so an urgent mail from a person comes first, and an urgent thread sits with the mail written to you.

Both ratings are read off the message's headers and subject alone, with no model and without opening the message, so they work even when the model is off. The model is also shown them, and told to put urgent mail written to you directly first. A sender can lie in its headers and subjects, so the ratings only change the order: no message is ever hidden because of them.

Whether you read a message comes from Thunderbird's own index of the folder, which Thunderbird updates when you open a message. Nothing needs setting up. A message read on your phone shows as read once Thunderbird has synced the account again. For an account connected to the engine, the mail server itself says which messages were read, so a message read on any device shows as read the next time the page asks (every four minutes at most). Reading it this way never marks anything read.

## Technical details

**The page.** The code lives in `surface`: `src/surface/morning.py` reads the mail, the "Morning brief, mail" addon (`addons/morning/morning/mail_rank.py`) orders it, and `cockpit/morning.js` draws the panel. With that addon off, the Morning page shows no mail. The decision behind it is D.70 in `DECISIONS.md`.

**Where the mail comes from.** The engine's credentials file is under `~/.openjarvis/connectors/`.

**How the mail is ordered.** The trace a sending service leaves is a `Feedback-ID`, a bounce address or a SendGrid, Amazon SES, Mailgun or Mailchimp domain in `Return-Path` or `Message-ID`, which is how a platform's receipts and registration mails are told from a person's. Thunderbird's index of the folder is the `INBOX.msf` file beside the mail.
