# Notifications

When an application on the desktop sends a notification (a message in WhatsApp Web, a build that finished, a coding agent waiting for an answer), the cockpit shows it instead of the desktop's own popup. This page explains where it appears, which one stays on screen, which ones stay quiet, and what a click does.

## Where a notification appears

| Where | What it shows | How long |
| --- | --- | --- |
| **A popup card** next to the orb or the cockpit | the application, the title and the text. It sits level with the middle of the orb, moved down or up as far as it takes to stay whole on the screen. One an application sends again with the same text replaces its card rather than adding a second. Never for a quiet notification (see below) | 12 seconds from the latest send, or until you click it; a right click puts it away without opening anything |
| **A card under the cockpit's header**, at the top right, on a cockpit page without the Activity panel | the same card as the popup beside the orb: the application, the title and two lines of text, at most three at once, newest on top. Clicking it opens what double-clicking its Activity line would, and marks it seen. A page that has the Activity panel shows none, since the panel already lists it. Never for a quiet notification, nor for an answer to the talk the Talk panel is showing | 12 seconds, until you click it or its ×, or until you switch to a page with the Activity panel |
| **The Activity panel** | every notification on one line, quiet ones included: the minute, a coloured icon for the kind of sender (hover over it for the application's name), then as much of the text as the panel's width allows (click a line for all of it, double-click it to open where it came from). A notification you have seen where it was sent turns dim. One an application sends again with the same text keeps a single line, moved to the newest time and unread again, with the number of times it came beside the title (five reports from friends read "Feedback from a friend ×5"), even when you had seen the earlier ones. Several from the same sender (the same person or room in a messenger, the same terminal) share one line, newest message first with the count beside the name, even when others arrived in between. Once you have seen that line, the sender's next message starts a new one, and clicking the line reads all of them | the recent ones, kept across a reload of the page and a restart of surface (`pronis restart`, or one after a code change), but not a reboot |
| **The orange line** under the dock in the cockpit | the most important notification of the last twelve hours that you have not seen, quiet ones left out. The small orange × left of the music's track name marks the notification on the line read, as clicking its Activity line would. It stays in the same place, so clicking it again reads the next one, and it shows only while the line holds a notification | until you have seen it (its Activity line turns dim), a more important one arrives, or twelve hours pass; then the next one down takes its place |

## Answers from the box

Each answer the box finishes writing in Talk arrives as a notification from **Pronis**, whether you typed the question into the orb, the cockpit or said it aloud. The title is your question and the text is the answer.

It behaves like any other notification: a popup card beside the orb, and one line in Activity marked with the quote sign ❝ that turns dim once you have seen it. The popup card beside the orb shows only while the window is closed to the orb. The card shows the first two lines of the answer; the whole answer is in Talk. Clicking the card or double-clicking its line opens the talk it was written in.

An answer that lands while the Talk panel is on screen showing the talk it was written in counts as read as soon as it arrives: its Activity line is dim, it never takes the orange line, and no card shows under the cockpit's header either. Reading an older talk in the Talk panel does not count, since the answer went into the live one.

Activity has no other line for the exchange: none for what you sent, none for the turn running and none for the answer as it is written. In the toggles above Activity, answers belong to **agents**.

An answer to an @jarvis message in a chat room never puts its text in the notification, only "Answered in Talk", since the card can show on a screen others see. A stopped answer, or a turn that wrote no text, sends nothing.

The assistant has a `notify` tool for something that cannot wait, such as a background run that died. It cannot use it during a turn of your own Talk: the answer itself is where it tells you, so the tool refuses there and the assistant writes it in the answer. A turn answering someone else (a trusted @jarvis caller) and the background jobs can still use it.

Nothing is written under the orb: no line saying what the box is doing (the orb's own label says thinking, listening or speaking), no answer and no unseen notification. Only a failure you need to know about, such as speech that could not be transcribed or an approval that was not recorded, comes up as a popup card from Pronis.

## Web sign-ins

While the browser site is on (see [How to open your assistant to friends in a browser](how-to/web-access.md)), each Google sign-in attempt gets one Activity line titled "Web sign-in: <address>", read from the sign-in proxy's journal by the Web door check of [Desktop senses](desktop-senses.md):

- **"Signed in at 10:14."** is a quiet row: no popup, no orange line.
- **"Refused at 10:14: not let in, most likely not on the Sharing list."** is an ordinary notification with a popup, so you see a stranger trying. The proxy logs the same word for any address it refuses, so the line says "most likely" rather than naming the cause. A sign-in that failed for another reason says "Sign-in failed at 10:14", with a short reason when it is a known one; the proxy's own text is never copied, so no code, cookie or token reaches the line.

The same address with the same outcome inside 10 minutes shows once, so a session renewing is not repeated; the window is `"signin_repeat_s"` (seconds, default 600) under `web` in `checks` in `~/.config/pronis/senses.json`. An attempt that names no address (a visitor who never reached Google) has no line and only counts toward the failed sign-ins of the day. At most 10 popups an hour go out across all addresses (`"signin_popups_per_hour"`, same place); past that the lines are quiet rows, so a scan cannot bury the desktop. A line missed while the box is off is not shown afterwards. One the sender refused is kept in `~/.local/state/pronis/senses/web-signins.json`, up to 50, and tried again after 5 minutes (`"signin_retry_s"`), also after a restart; a box whose state folder is wiped loses them. The address stays on this box; the lines never leave it. Switching the Web door check off in Watching stops them.

## Problem reports from friends

When a friend sends a chat as a problem report, from the browser site or a guest app, Activity gets a notification titled "Feedback from a friend", with a popup. It names no one: the report is stored without the friend's login (see [Sharing](sharing.md)). Reports that arrive between two looks (once a minute) share one notification with their count; later ones join the same Activity line, which counts them all (see the table above), and past 6 popups an hour (counted since senses last started) the lines are quiet rows. Each report is kept for up to 72 hours. The Web door check of [Desktop senses](desktop-senses.md) watches for them, whether the browser site is on or off, as long as that check is on in Watching.

## Which one stays on the orange line

The line keeps the most important notification rather than the newest, so a message from a person is still there after a dozen automatic ones arrived on top of it. Importance is a simple rule, with no model involved:

1. **Most important:** a message from a messaging application that names no sender before its text, which is how a one-to-one chat usually looks; and anything the application itself marks as urgent.
2. **Next:** a messaging application's text that starts with a name and a colon ("Ana: see you at 8"), which is how a group chat shows who spoke.
3. **Then:** every other application (a build, a download, a calendar).
4. **Last:** anything the application marks as low priority.

Within the same level, the newer one wins. The messaging applications are Signal, WhatsApp, Telegram, ZapZap, Element, Discord, Messenger, Messages, Slack and Teams, matched in the application's name or in the site a browser names at the top of a web notification. The list can be replaced with the `PRONIS_MESSAGING_APPS` setting in `~/.config/pronis/surface.env` (comma-separated names, lower case). Importance only decides what stays on the line: no notification is ever hidden from the Activity panel because of it.

## Reading the Activity panel at a glance

Each line starts with a small mark instead of a word, so the kind and the importance read before the text does. Hovering over a mark names it.

On a page that has the Activity panel, the setup card (and an approval waiting on a page without the Approvals panel) floats just under the panel's heading, as wide as the panel and as tall as the card. It covers the newest lines until you close it with its ×, which keeps it closed, also after a reload, until a step it lists changes (an update coming or going on a box that updates itself does not count); or drag it by its heading to wherever it is out of your way: it stays there, also after a reload, until you double-click its heading to put it back. On a page without the panel, those cards float under the cockpit's header, at the top right. Nor does a box without a backup: switching the Backup & Recovery addon on says once, in a desktop notification, that no backup exists yet, and the card only lists it. A box without a local model never gets the card for that alone, since the model is optional: the light beside the cockpit's title names it in its tooltip, and the card lists it only when something else opens it. When setup or Update finishes with every step in order, the card says so in green once; a box that ticked "Update automatically" skips that card, since the run's own tab turning green already says it. On such a box an update held up by uncommitted edits, usually an agent still at work on the same files, opens the card and sends "git sync: … needs you" only once it has waited two hours; both say when the files were last edited.

| Mark | Kind |
| --- | --- |
| briefcase | a work message (Slack, or the others in `PRONIS_WORK_APPS`) |
| speech bubble | a message from a messaging application (Signal, WhatsApp, Discord, Messages and the others in `PRONIS_MESSAGING_APPS`) |
| envelope | a notification from a mail application (Thunderbird, Gmail and the others in `PRONIS_MAIL_APPS`); hovering names the application |
| inbox tray | new mail the dashboard found itself in one of its own accounts; hovering names the address it came to |
| terminal | a notification from a cockpit terminal (a coding agent) |
| bell | a notification from any other application |
| ◆ amber | an approval waiting on you; once it is answered the same line turns green and starts with the answer, so a request and its outcome are one line |
| ✕ red | an error |
| ▲ red | a security event |
| ▸ green | a run starting or finishing |
| › violet | a step inside a run |
| ◇ teal | a tool call |
| ◉ | a message from one of the senses (a desktop toast the system noticed) |
| ▣ violet notification | a research run finished: "Research finished", the page's title and how many sources it read; this is the run's only line, its page does not add a ▣ line of its own |
| ▣, ▤ | a panel or a page an agent sent to the cockpit, named by its first heading |

A notification's icon takes the colour of its importance: red for the most important (a message to you alone, or anything urgent, also in bold), amber for a group chat, teal for every other one, faint grey for one marked low priority. The icon stands in for the application's name, which shows when you hover over it. Clicking or double-clicking the icon itself does nothing: it neither marks the notification read nor opens it.

A notification turns dim, keeping its colour, once you have seen it where it came from:

- **Any notification:** once you click its line in the Activity panel. It stays dim when the cockpit is closed and reopened, and the application that sent it is not clicked in your name (a double-click does that, below).
- **From an application:** once the application takes its own popup back, which messaging applications such as Signal do when you open the conversation there; or once you click its popup card or the line under the orb. This needs the default `takeover` route (the cockpit itself receiving the notifications), since only the receiver hears an application take one back.
- **From Messages:** once you have read the message in Messages or in a chat application on your phone, usually within fifteen seconds, or up to about a minute for an older one; or once its sender deletes the message or takes the reaction back, since nothing is left to read.
- **From a cockpit terminal** (a coding agent waiting for an answer, or a Claude Code or omp approval asked from that terminal, along with the line its answer adds, and Claude Code asking you a question): once that terminal is on screen, on the page shown and with the cockpit in view. Selecting its tab while another page is showing does not count. The cockpit stays loaded while the window is closed to the orb, but it is hidden then and the page knows it (the browser reports the page as hidden), so nothing sent from a terminal dims while the window is closed; it dims when you open the cockpit on that terminal. A line dimmed this way stays dim when the cockpit is closed and reopened.

Opening the cockpit does not dim anything: seeing the panel is not reading the application or the terminal it points to. The engine's own lines (its runs, their steps and tool calls, its errors) are a log of what it did rather than something addressed to you, so they never dim.

## Sorting the Activity panel

The panel lists the newest line first. The **newest** button on its heading cycles through three orders:

- **newest** lists the newest line first.
- **priority** orders the lines by the same importance rule, most important first and newest first within a level. Approvals, errors and security events count as most important, since they wait on you; every other line (a tool call, a run) counts as an ordinary notification.
- **unread** puts first the lines that can dim and have not yet (notifications, and approvals from a cockpit terminal), newest first, and every other line follows newest first. A line you see while the panel is sorted this way moves down among the seen ones.

Pressing the button once more returns to newest first. The choice is remembered by the cockpit on this box.

The panel keeps the last 300 lines; while it is sorted by priority, the ones it lets go first are the least important rather than the oldest. When you have scrolled down the list, a new line arriving at the top does not move what you are reading; scroll back to the top to see it. At the very top, new lines appear as they come.

## Filtering the Activity panel, and marking it read

Left of the sort button sit five toggles joined in one pill, each an icon for a kind of line:

- **work** (a briefcase): work messages, Slack's, see above.
- **messages** (a speech bubble): messages from every other messaging application.
- **mail** (an envelope): both a mail application's notifications and the new mail the dashboard found itself.
- **notices** (a bell): every other notification.
- **agents** (a chip): the engine's runs, their steps, tool calls, answers from Talk, approvals, and notifications from a cockpit terminal.

Each one switches its kind on or off on its own, so you can show messages and agents together and leave the rest out. A lit icon is shown, a faded one is hidden, and hovering one says which it is ("Showing messages; click to hide them"). No line belongs to two kinds. A line that belongs to none of them, such as an error, a security alert or a panel, always shows. The count on the heading counts what is shown.

Each page keeps its own toggles, so the Activity panel on one page can show only messages while the one on another shows the agents' lines. The choice is remembered by the cockpit on this box, through closing the window and restarts, until you change it again.

The check mark left of the toggles marks every notification read at once: each one dims as if its line had been clicked, the orange line under the dock lets go of them, and no application is clicked in your name.

As the panel narrows, the title is the first thing to give way: it shortens to "Act…" and then "A…", while the buttons keep their full size. Every panel's heading shortens its title the same way. When even "A…" no longer fits beside the buttons, the check mark, the toggles, the sort and the `?` move to a second line under the title, at its right end, rather than running past the panel's edge.

## Clicking a notification

Clicking a popup card asks the application that sent it to show itself: Brave opens the tab that sent the message, a messaging application opens the conversation. This is the notification's "default action" in the desktop's own notification standard, so it works for any application that offers one, with no rule written per application.

A notification that came from a coding agent in one of the cockpit's terminals opens that terminal instead.

A notification about a message in Messages opens the cockpit's Messages on that message, scrolled to it, whether you click its popup card or double-click its line in the Activity panel. A reaction opens the message it reacts to. If the box could not ask the Messages server where the conversation is filed, Messages opens without choosing one.

In the Activity panel a single click only opens the line onto its whole text and marks it read. A double-click opens where it came from, as a click on its popup card does: the terminal it was sent from, Messages on that message, or else the application itself, when it offers to open on a click. A line about something inside the cockpit opens the page holding it:

- "Research finished" opens that research page in the Research panel.
- A finished or failed coding run opens the run ledger, and so does any other run.
- A reply opens the chat scrolled to it.
- An @jarvis answer ("Answered in Talk", or a failure that says "see Talk") opens that conversation in the Talk panel.
- A panel or a page opens where it was drawn.
- An approval opens the Approvals list.

A chat turn shows as its reply alone, named by its talk's title (your first words in that talk, as in the Talk list), with no line for its start or its finish; your own message shows as "you". A page opened after the reply (a window reload) draws that line from the finished turn, so the answer is still there, without the narration the model wrote before a tool call.

The cockpit stays on the page you are on when that page holds the panel; otherwise it switches to the first page that does. When no page has it (Research, Prospects and Approvals in the shipped layout) the panel opens on top of the page you are on. A message that also reaches the desktop through its own application (the Slack or WhatsApp desktop app) shows twice: the Messages line opens Messages, the application's line opens the application.

A line from Pronis itself that leads nowhere else, such as a background job's report that a bridge update was held, asks Claude about it instead. Its tooltip says "Double-click to ask about it". The double-click, or a click on its popup card, opens a new tab in the Terminal panel, started in the Pronis folder, with the agent picked in the Terminal panel's heading (Claude Code to start with; see [Terminal](terminal.md)). Once Claude's input box is ready, the notice is typed into it as one line: a request to look into it, the background job that sent it, when it arrived, its title and its text. Only the first 700 characters are typed, because Claude Code folds a longer paste into "[Pasted text]", which you could not read before sending. With an omp agent the same text is placed in its input box when the tab opens. It is only typed, never sent: read it, change it, and press Enter yourself. If the box does not appear within a minute, nothing is typed and the tab is left as it is. Do not disturb changes none of this: it only keeps the popup card away, so a background job's notice that arrived while it was on still asks Claude about it.

Each time the cockpit service starts on a box (a page reload is not a start), one quiet line arrives: "Get to know this computer", until you act on it. It comes also when the box took the welcome tour long ago. Double-clicking the line or clicking it (which dims it, as for any line) counts, and so does marking every line read; after that it never comes back (the file `~/.config/pronis/first-steps-sent` records it). If the start finds the line still in Activity it is not sent a second time, and if a reboot or a crash cleared it, or a line that could not be stored (on a full disk say), the next start offers it again. Its double-click opens the same agent tab, with one line typed in instead of the notice: a request to follow [the agent's procedure](how-to/get-to-know-this-computer.agent.md), which looks at the computer first without changing anything and asks before every change. What it does and what it sees of your files is explained in [Get to know this computer](how-to/get-to-know-this-computer.md), which stays in the library under How-to after a reboot has cleared the Activity line.

An alert about the computer itself (the disk is nearly full, a service is down) opens an agent tab in the same way, with the alert typed in and a first place to look. When a Claude Code tab is the likely cause of a memory or heat alert, the notification names it, and the double-click opens that tab instead, with a message typed in that asks it to slow down, unsent. The alert also stays open in the [Desktop senses](desktop-senses.md) panel, where you can snooze it or mark it as expected.

Any other line that leads nowhere does nothing when double-clicked: another application's notice, a quiet report of finished work, and a low-importance notice such as a finished merge. Its popup card only puts itself away and marks the line seen.

One notice from Claude Code is also turned into an approval. When Claude Code in a cockpit terminal holds a message from another session and says "A message from another session needs your approval", the cockpit adds a card to the approvals, "Held message from another session", showing who sent the message and what it says and asking "Deliver it to that session's Claude?". It appears only for a terminal the cockpit can trace, since the answer is typed into that terminal's pane. See [Trust, approvals and spending](trust.md).

When the click goes to an application that offers to open on a click (Thunderbird opening the mail), its window is also brought to the front. On Wayland an application may raise its own window only with a permission the notification service hands it, which the cockpit cannot give, so it asks the desktop to bring that window forward instead: KDE Plasma through a small KWin script, Hyprland directly. An application with several windows may come forward on a different one than the notification is about.

## Focus mode

**Focus mode** is the step past [do not disturb](#quiet-notifications-and-do-not-disturb), for a film, a call or work you are concentrating on. It silences everything do not disturb silences, with the same exceptions, and it also holds back what a coding agent opens on your screen. A page or a picture an agent wants to show you waits, and opens by itself about ten seconds after focus mode ends. The agent is told that it waits and carries on with the rest of its work.

Both are on one button in the cockpit's header, beside the microphone, and on the small orb. Each press goes one step further: the first turns on do not disturb, the second focus mode, the third turns both off. The three look different. Off, the button is the outline of a circle with a bar across. In do not disturb the circle is filled. In focus mode the whole button is filled in slate grey-blue and the sign sits inside a camera's focus frame. Hovering it says which one is on and what the next press does.

On KDE Plasma an activity is a separate desktop with its own windows, and each one remembers its own focus mode. Turn it on once in the activity you watch films in: from then on, going there turns it on and coming back ends it, and what waited opens. It is off in every activity until you turn it on there. On a desktop without activities there is one switch. Do not disturb is for the whole computer, whichever activity you are in; pressing on to focus mode replaces it, so it does not stay on in your other activities.

What an agent tests never reaches your screen, with focus mode on or off: the commands it runs have no display. Two limits: only Claude Code's windows are held back today, and a program that a script starts by its full path, or a browser a script starts directly, is not seen. `systemctl --user list-units 'agent-open-*'` in a terminal lists what is waiting, and `systemctl --user stop 'agent-open-*'` drops it.

## Quiet notifications and do not disturb

A **quiet** notification gets only its line in the Activity panel. It has no popup card, no sound cue, and no orange line under the dock at the top of the cockpit. It still counts for the orange dot on the Messages button, and it dims and clears like any other. Four things make a notification quiet:

- **A message from a group chat.** A group chat can be busy, so it does not interrupt you; a one-to-one chat still does. The box treats a Messages room as a group when it is not one of your direct chats and you have not asked for all of its messages. If the box cannot ask the Messages server which it is, the message is not made quiet.
- **Mail.** A notification from a mail application is quiet, because seeing it in Activity is enough. The mail applications are Thunderbird, Gmail (`mail.google.com` in a browser), Outlook, Evolution, KMail, Geary and Proton, matched in the application's name or in the site a browser names at the top of a web notification. The list can be replaced with the `PRONIS_MAIL_APPS` setting in `~/.config/pronis/surface.env` (comma-separated names, lower case), the same way as `PRONIS_MESSAGING_APPS`.
  - New mail in the mail accounts the dashboard reads itself (the ones connected through the engine and shown on the Morning page) gets a quiet line too, with no mail application involved. Every five minutes, whether or not a cockpit window is open, Pronis checks those accounts, and each unread message that was not there at the previous check gets a line with the sender, the subject and the address it came to. Double-clicking that line opens the mail panel.
  - The check interval is the `PRONIS_MAIL_CHECK_MIN` setting in `~/.config/pronis/surface.env` (whole minutes, default 5). Mail can therefore take up to the interval to appear, where a mail application connected for instant updates shows it within seconds.
  - What each account held is remembered across restarts, so mail that arrived while Pronis restarted is still announced. The first check of a newly connected mailbox only learns what is already in it and adds no lines.
- **A finished background job.** A background job that wrote a report (a report file a job may leave; see [Dreaming](dreaming.md)) posts a notification titled "<job id> finished", with the report's text cut at 500 characters. It is marked low priority and quiet: no popup, no orange line, only a row in Activity. A job that wrote no report, or an empty one, posts nothing.
- **Do not disturb.** While it is on, every notification is quiet, except one from a favourite person, or work when you let work through (below).

**To make a group pop up again,** open Messages, open the room's menu, choose Notifications, then All Messages. The box reads that choice and stops silencing that group. Muting the room there silences it altogether. WhatsApp's own Favorites list cannot be used for this: the bridge that connects WhatsApp ignores it, so a favourite chat there changes nothing here.

**Do not disturb** is the button with the phones' do-not-disturb sign (a circle with a bar across) in the cockpit's header, beside the microphone, and on the small orb, in the ring's bottom-left corner: there it shows while the pointer is over the orb, and stays shown while it is on. Click it and the circle fills slate grey-blue, the bar cut out of it (amber is kept for what needs you, and this is your own choice): nothing pops up and nothing takes the orange line, while Activity and the Messages dot keep updating. It stays on until you press the button on to focus mode and then off (one press on a box without [focus mode](#focus-mode)). The box keeps the setting, not the page, so it survives a reload of the page and a restart, and the small orb and the cockpit always agree. Only the cockpit can change it: a coding agent in a terminal is refused.

It also silences Messages itself: Messages plays its own chime for a new message, which no notification setting reaches, so while do not disturb or focus mode is on its own sounds (a new message, an invitation, a ringing call) are muted, even for a favourite person whose card still pops up. A voice message or a video you play in Messages is heard as usual. Sounds other applications play themselves (a browser tab, KDE's system sounds) are not covered. To change the chime itself, set `notification_sound` in `~/.config/pronis/tuwunel/settings.json` to a sound file's path (for example `/usr/share/sounds/freedesktop/stereo/message-new-instant.oga`, a soft one) and run `python -m texting.cli matrix install-cinny` in the Messages addon; Messages plays it from its next start. Clearing the setting and running it again brings Cinny's own chime back.

**Favourite people** still pop up while do not disturb is on. Who they are is kept on each box, never in the code: the file `~/.config/pronis/favorites.json` lists the Messages accounts that count, by the sender's Matrix name without the `@` and the server (for example `whatsapp_lid-…`, `signal_…` or `slack_…`), each with a label for you to read:

```json
{ "matrix": { "whatsapp_lid-123456789": "A friend (WhatsApp)" } }
```

The box reads the file on every message, so an edit takes effect at once. With no file, nobody gets through; a file the box cannot read is reported in the gateway's log and also lets nobody through. Only Messages notifications count, and a favourite's message in a group chat stays quiet, just as it would with do not disturb off. The file is not synced: a second box needs its own copy.

**Work** can come through do not disturb too. Every notification from Slack counts as work: the Slack application's own, Slack open in the browser, and a Slack message relayed into Messages by its bridge. Activity marks a work line with a briefcase instead of a speech bubble. To let work through, add a `classes` list naming it to the same file; either key can be left out:

```json
{
  "matrix": { "whatsapp_lid-123456789": "A friend (WhatsApp)" },
  "classes": ["work"]
}
```

Without `classes`, work stays quiet under do not disturb like everything else. As with a favourite, a Slack channel you have not set to All Messages stays quiet, and a `classes` list the box cannot read lets no work through and is reported in the gateway's log. Which applications count as work is the `PRONIS_WORK_APPS` setting in `~/.config/pronis/surface.env` (comma-separated, `slack` by default); a bridged message counts when its sender's name starts with one of them and an underscore, as `slack_…` does.

**Calendar reminders** also come through do not disturb. The box reads the same calendars as the Morning page's Today panel (Thunderbird's and the ones added in the Agenda panel) once a minute and announces each timed event once, as a notification from "Calendar":

- an event with a physical place (its location is an address or a room, not a meeting link) in time to leave, titled "Leave for …" with the place in the text: one hour before it starts, or, with travel times turned on (below), the trip time plus twenty minutes;
- any other timed event, online or with no location, ten minutes before.

When an event has both a room and a video link, the room wins: Google adds a Meet link to most invitations, including ones held in person. All-day events get no reminder. A box that wakes up inside the window still announces the event, and a restart of surface does not announce it twice. Calendar reminders are on by default; `PRONIS_REMIND=off` turns them off.

A click on a reminder's popup card, or a double-click on its Activity line, opens where the event happens in your browser: the trip in Transitous's planner (or openstreetmap.org's directions, for walking, cycling or driving) when the trip time is known, the place on openstreetmap.org for any other event with a place, or the meeting link (Meet, Zoom, Teams and the like) for an online one. The link comes from the event's conference field, its location, or a meeting link in its description. An event with neither opens nothing.

Once the event is over (at its end time, or its start when it has none), its reminder marks itself read: the Activity line dims as if you had clicked it, without opening anything. This holds across a restart of surface.

**Travel times** are off by default. Turned on, the reminder for an in-person event comes when you need to leave plus a margin, instead of a fixed hour before. The box works out how long the trip takes from where you will be: the previous in-person event of the day if it ends before this one starts, otherwise home. Home is the weather's coordinates, `PRONIS_WEATHER_LAT` and `PRONIS_WEATHER_LON`. The trip time is the latest departure that still arrives on time, so the wait for a bus or tram counts, not only the ride. The reminder text says it, for example "39 min by transit". When the time cannot be worked out (the location is a room name, the place is not found, the service does not answer), the reminder falls back to the fixed hour.

Home is only as precise as the coordinates you wrote. Two decimals (`50.85`) are about a kilometre, enough for the weather but not for a trip: the trip would start at the wrong street, possibly the wrong stop. Write four decimals (`50.8466`, about ten metres) before turning travel times on; the box logs a warning when there are fewer than three. Where you are right now is never detected.

All of these go in `~/.config/pronis/surface.env`, which surface reads when it starts, so an edit takes effect after `systemctl --user restart pronis-surface`. To set home without typing coordinates, run `engine/.venv/bin/python surface/scripts/set_home.py` in your own terminal: it asks for the address, writes the coordinates at four decimals and turns travel times on, and prints neither.

| Setting | Default | What it does |
| --- | --- | --- |
| `PRONIS_REMIND` | on | `off` turns calendar reminders off. |
| `PRONIS_REMIND_ONLINE_MIN` | 10 | Minutes before an online event, or one with no location. |
| `PRONIS_REMIND_PLACE_MIN` | 60 | Minutes before an in-person event when no trip time is known. |
| `PRONIS_TRAVEL` | off | `on` works out trip times for in-person events. |
| `PRONIS_TRAVEL_MODE` | transit | `transit`, `walk`, `bike` or `car`. |
| `PRONIS_REMIND_BUFFER_MIN` | 20 | Minutes added to the trip time, so you are told before you must leave, with room for a late bus or a slow start. |

Turning travel times on sends data out of the box. For each in-person event in the next four hours, the event's location text goes to OpenStreetMap's Nominatim, which says where it is. The two ends of the trip, rounded to about 100 metres, go to Transitous, a free public-transport planner run on open timetable data, which says how long the trip takes. Neither needs an account. Both answers are kept in `~/.local/state/pronis/travel.json`, so each place is looked up once, and each trip once per event. A place found more than 150 km from home is treated as a wrong match and not used. When Nominatim finds nothing for the location as written, it is asked again with the leading parts dropped one at a time ("Example Hub, 1 Example Street, 1000 City" becomes "Rue de la Madeleine 51, 1000 Bruxelles"), because a venue whose map entry has no address of its own matches only by its address. A shortened form counts only when it lands on a street or a building, never on a city's centre.

**An account you have on another Matrix server**, connected in Messages as the Matrix network, notifies like WhatsApp or Signal: its messages arrive in the same panel, with their text, and the rules above for quiet groups and do not disturb apply to them.

## Looking up Activity lines from a terminal

An agent asked about a line in the Activity panel ("I was asked for a permission, is that you?") runs `engine/.venv/bin/python machine/scripts/activity.py` from the Pronis folder rather than asking you. It lists the notifications of the last six hours (`--hours` changes that, `--unread` keeps the lines not yet read). For each one it gives the time, the application, the kind of line (the same kinds as the panel's toggles) and whether it is read. When a line came from a coding agent, it also names the cockpit terminal and the Claude Code session that sent it. A question or a plan from Claude Code often reaches the cockpit without its terminal. The script then names the session from the permission hook's log (`~/.local/state/pronis/claude-approvals.log`), and, if that session has ended, from the title of its transcript. It never prints a notification's text.

It reads the same record the panel replays when it opens: surface's session store, where each notification is one event and each "seen" event marks lines read. A Claude Code question is marked read there once it is answered in the terminal. One thing the store cannot tell is whether you have opened a terminal tab: a line from a cockpit terminal also dims when its tab is shown, and the cockpit keeps that in its own browser storage. Such a line therefore reads "unread or tab shown".

## What only the cockpit may do

Marking notifications as seen and clicking them are allowed only from the cockpit's own connection. A coding agent working in a terminal holds a different key and is refused, so it cannot clear a notification you have not seen or act on one in your name. The cockpit shows the application's name and text and nothing else; a notification's content is never sent to a model.

## When nothing appears

The cockpit only receives notifications while it holds the desktop's notification service. On KDE Plasma it takes it over at start; if another notification program holds it, the desktop shows its own popups and the cockpit sees nothing.

While the orb is hidden (the bar at its top right) or closed (the cross), no popup appears from any application, since its window draws them all; they still reach the Activity panel. A question waiting for your answer brings a hidden orb back, not a closed one. The summon key (`SUPER + F10`) brings back either; `pronis up` in a terminal starts a closed one.

## Technical details

**Where a notification appears.** The code lives in `surface`: `src/surface/dbus_daemon.py` receives the notifications, `translate.py` rates them, `cockpit/app.js` and `avatar/link.js` show them, and `window/window.py` draws the popup cards.

**Filtering the Activity panel, and marking it read.** A page never set starts from the filter last chosen before the toggles replaced it.

**Clicking a notification.** A Messages line from before notices named their conversation opens Messages without choosing one.

**Quiet notifications and do not disturb.** The report file a background job may leave is the `PRONIS_JOB_REPORT` file. Lines that arrived before the briefcase existed get it too, the next time Pronis restarts.

**Looking up Activity lines from a terminal.** The session store is `~/.local/state/pronis/surface/sessions.db`.

**When nothing appears.** The README of `surface` describes the takeover.
