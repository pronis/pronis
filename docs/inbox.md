# The Inbox

The Inbox collects the notifications that matter to you in one panel. You choose the apps and the people. Messages from them wait there until you deal with them, and for a message the local model writes a reply you can change before using it.

The Inbox is still rough, so the shipped layout leaves it out. To use it, add the Inbox panel in edit mode, best on a page of its own, where the waiting conversations sit side by side and several can be read and answered without scrolling past each other.

## What lands there

Every desktop notification the box sees comes from an app. Only the apps you switch on under **Apps & people** reach the Inbox. Notifications from the other apps still show in Activity as before.

One conversation is one card: the app, who it is from (the contact or the group the notification names), how long ago the last message came, and the most recent messages, oldest first. Your own messages show on the right, marked **You**.

- For a chat that comes through Messages (a connected Signal or WhatsApp), the card shows the chat itself, both sides, as the last draft read it: what you wrote from your phone is there on your side, and in a group each message carries its sender's name. Messages that arrived after that draft follow it.
- For any other app the card shows what its notifications brought, plus the replies you sent from the card.

For a network you have connected in Messages (Signal and WhatsApp on this box), the bridge is the source. It receives every message whether or not the app is open on your desktop, and the card is filed under the network's name, so a conversation reached both ways stays one card. **Open** then opens the chat in Messages. Once the bridge has delivered a message, that app's own desktop notifications are dropped as copies. The desktop app is the source again before you have scanned the bridge's QR code, if its messages cannot be decrypted, or after a week in which it delivered nothing, so nothing is lost while a bridge is down. The bridge's own bot, which sends sign-in codes, never becomes a card.

A card stays until you reply or dismiss it. The count beside the panel's name is how many cards are waiting. The same number shows on the tab of the page that holds the panel, so you can see it from any page, unless you untick **Count on the page tab** under Apps & people.

## Apps & people

Open **Apps & people** at the top of the panel to change what the Inbox collects. Each change is saved as soon as you make it.

- **Apps.** Every app that has sent a notification is listed, messaging apps first. The switch puts that app's notifications in the Inbox. **Instant draft** asks the local model to write a reply the moment a new message from that app arrives. It is off for an app you have not chosen for, so a new app is collected but not drafted until you turn it on. The hint says whether the app is installed here and how often it has sent a notification.
- **People.** Add a name exactly as the app shows it. Messages from these people go first, and their cards are marked with a ★. Remove a name with the × beside it.

## Drafts

A draft is written by the local model on this box. Nothing you receive is sent to a cloud service to write it. While the model is still writing, the reply box says _Drafting with the local model…_. A draft takes a few model calls, about 10 to 20 seconds with a 27B model. A conversation must be quiet for 15 seconds before its reply is drafted (`PRONIS_INBOX_SETTLE_S` in `~/.config/pronis/surface.env`), so a burst of messages gets one draft, not one each.

A message often raises several things at once, and a chat left unanswered for a while piles up topics. The draft first lists the topics the other person raised since your last message (a question, a request, news, a feeling worth acknowledging). Messages about the same thing are one topic, however far apart they came.

- A topic that needs action within the hour is marked urgent and answered first.
- A topic a later message already settled (_never mind, found it_) is only acknowledged, never answered as if still open.

Up to five open topics are then read one at a time, and only then is the reply written, answering each. Where a point turns on something only you know (a reason, a yes or no, a time, a promise), the draft leaves a short gap in brackets, like `[yes/no]` or `[reason]`, for you to fill in, rather than make it up. Where a point is unclear, the reply asks the sender one short question about it.

**Notes for you** under the reply lists those open topics, each with the model's reading of it: what the sender wants, and what an unfamiliar word, name or reference most likely means and how sure it is. Use it to check that the reply covers everything, and to understand a message before you answer it. Under a note, in italics, are the earlier messages it rests on, such as where a meeting place was settled 40 messages back. They are found by the words the note shares with them, not chosen by the model, so a message shown there is always one the chat really holds. The notes come from the model's own knowledge; nothing is looked up on the web, since that would send your chat's words to a search engine.

You can change a draft as much as you like. Your text is saved when you click out of the box, and a new draft never replaces it unless you ask. If a new message arrives after you edited the draft, the card says so and offers **Redraft**, which throws your edit away and writes a reply to the whole conversation.

If the model is not answering, a line at the top of the panel says so, and each card shows why it has no draft. **Try again** asks for a new draft.

### Drafting in the background

The Instant draft switch is one way to get drafts; the other is the `inbox-drafts` background job (Background panel, off until you turn it on). When it runs, it writes one draft for every waiting conversation of an app whose switch in **Apps & people** is on, whatever that app's Instant draft says, and then stops. Each conversation is tried once per run, so a draft that fails shows its reason on the card and is not asked for again until you press **Try again**. A conversation that is still receiving messages is left for the next run. Like the other jobs it runs only while you are away from the computer and not on battery, at most every 15 minutes, and the cards show the drafts the next time the panel reads the Inbox.

## What the draft knows

The model keeps no memory of its own; each draft starts fresh. It is given:

- **The conversation so far:** up to the last 60 messages, as long as they fit in about 12,000 characters. Older ones are left out first. For a chat that comes through Messages (a connected Signal or WhatsApp, or a chat with another Pronis box), they are read from the chat itself, both sides: what you wrote from your phone is in it, marked as yours, and in a group each message carries its sender's name. They are decrypted on this box, as the notifications are. For any other app they are the messages its notifications brought, plus the replies you sent with **Copy reply & open**.
- **Your note about the contact:** the line under the name on each card, e.g. _my manager, keep it short and professional_. It sets the draft's tone and is never quoted in it. One note covers that name in every app. Saving a note redrafts a waiting reply you have not edited.
- **What the box remembers about them:** up to five remembered facts that name the contact, newest first. **Remembered** under the note lists them, so you see what the draft read. A fact marked as untrusted is never used.

For an app with no bridge, the model cannot see messages you sent from the app itself or from your phone, or anything that never made a notification. A muted chat, or an app set to hide message text in its notifications, gives it less to go on. If Messages cannot be read for a moment, a bridged chat falls back to the same.

## Replying

Nothing is ever sent from the Inbox, and nothing is sent without your click. For now, **Copy reply & open <app>** copies the reply to the clipboard, marks the card replied and opens the chat. There you paste the reply and send it yourself. Sending straight from the Inbox will come later. **Open <app>** opens the chat without copying anything. **Dismiss** puts a card away without a reply.

For a connected network (Signal, WhatsApp) the chat opens in Messages, inside the cockpit, and the buttons say **Messages**. That holds for a card that came from the desktop app's notification too: the Inbox finds the same chat in Messages by its name, the contact's or the group's. If no chat has that name, or two do, Messages opens on your chat list with a note saying so. The desktop app is never launched for a connected network; only an app with no bridge opens on the desktop.

Replied and dismissed cards from the last seven days are listed under **Handled**, with the reply you copied. **Reopen** puts a card back with the waiting ones. Use it when you dismissed something by mistake or the reply did not go out.

A card for a connected network also closes by itself, as replied, when you answer in the chat from anywhere else (your phone, Messages): once a minute the gateway looks at the newest message of each waiting chat, and a message of yours newer than the contact's closes the card.

Reading closes it too, by default: a chat whose newest message you have read in Messages or on your phone moves to Handled as dismissed, at the next 15 second poll of the Matrix server. The **Reading clears it** box under Apps & people turns this off; then a card waits until you answer or dismiss it. A new message reopens a card either way.

## Reminders

Anything you have not dealt with stays waiting. The **Inbox** tab shows how many conversations wait. The Home page lists up to eight of them under **Waiting on you**, above the mail. Each line shows the app, who it is from, how long ago and the last message. Clicking a line opens the Inbox panel at that card, on whichever page holds it. The list is empty when nothing is waiting, and it is not shown at all while no page holds the Inbox panel, since a line would have nowhere to open.

## Technical details

**Replying.** The interval at which the gateway looks at each waiting chat is `PRONIS_INBOX_REPLY_CHECK_S` (default 60, at least 5). The **Reading clears it** box stores its state as `read_clears` in `prefs.json`.
