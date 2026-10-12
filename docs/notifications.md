# Notifications

When an application on the desktop sends a notification (a message in
WhatsApp Web, a build that finished, a coding agent waiting for an answer), the
cockpit shows it instead of the desktop's own popup. This page explains where
it appears, which one stays on screen, and what a click does.

The code lives in `hai-surface`: `src/hai_surface/dbus_daemon.py` receives the
notifications, `translate.py` rates them, `cockpit/app.js` and `avatar/link.js`
show them, and `window/hai_window.py` draws the popup cards.

## Where a notification appears

| Where | What it shows | How long |
| --- | --- | --- |
| **A popup card** next to the orb or the cockpit | the application, the title and the text; one an application sends again with the same text replaces its card rather than adding a second | 12 seconds from the latest send, or until you click it |
| **The Activity panel** | every notification on one line: the minute, a coloured icon for the kind of sender (hover over it for the application's name), then as much of the text as the panel's width allows (click a line for all of it, double-click it to open where it came from); a notification you have seen where it was sent turns dim; one an application sends again with the same text keeps a single line, moved to the newest time | the recent ones, kept across a reload of the page and a restart of hai-surface (`haictl restart`, or one after a code change), but not a reboot |
| **The orange line** under the dock in the cockpit | the most important notification of the last twelve hours that you have not seen | until you have seen it (its Activity line turns dim), a more important one arrives, or twelve hours pass; then the next one down takes its place |
| **The orange line** under the small orb | the most important notification you have not seen yet | until you open the cockpit, or click it |

## Which one stays on the orange line

The line keeps the most important notification rather than the newest, so a
message from a person is still there after a dozen automatic ones arrived on
top of it. Importance is a simple rule, with no model involved:

1. **Most important:** a message from a messaging application that names no
   sender before its text, which is how a one-to-one chat usually looks; and
   anything the application itself marks as urgent.
2. **Next:** a messaging application's text that starts with a name and a
   colon ("Ana: see you at 8"), which is how a group chat shows who spoke.
3. **Then:** every other application (a build, a download, a calendar).
4. **Last:** anything the application marks as low priority.

Within the same level, the newer one wins. The messaging applications are
Signal, WhatsApp, Telegram, ZapZap, Element, Discord, Messenger, Messages, Slack
and Teams, matched in the application's name or in the site a browser names
at the top of a web notification. The list can be replaced with the
`HAI_MESSAGING_APPS` setting in `~/.config/hai/surface.env` (comma-separated
names, lower case). Importance only decides what stays on the line: no
notification is ever hidden because of it.

## Reading the Activity panel at a glance

Each line starts with a small mark instead of a word, so the kind and the
importance read before the text does. Hovering over a mark names it.

| Mark | Kind |
| --- | --- |
| speech bubble | a message from a messaging application (Signal, WhatsApp, Discord, Messages and the others in `HAI_MESSAGING_APPS`) |
| terminal | a notification from a cockpit terminal (a coding agent) |
| bell | a notification from any other application |
| ◆ amber | an approval waiting on you |
| ✕ red | an error |
| ▲ red | a security event |
| ▸ green | a run starting or finishing |
| › violet | a step inside a run |
| ◇ teal | a tool call |
| ◉ | a message from one of the senses (a desktop toast the system noticed) |
| ▣, ▤ | a panel or a page an agent sent to the cockpit |

A notification's icon takes the colour of its importance: red for the most
important (a message to you alone, or anything urgent, also in bold), amber for
a group chat, teal for every other one, faint grey for one marked low priority.
The icon stands in for the application's name, which shows when you hover over it.

A notification turns dim, keeping its colour, once you have seen it where it
came from:

- **From a cockpit terminal** (a coding agent waiting for an answer, or a
  Claude Code or omp approval asked from that terminal, along with the line
  its answer adds, and Claude Code asking you a question): once that
  terminal is on screen, on the page shown and with the cockpit in view. Selecting its tab while another page is showing
  does not count. The cockpit stays loaded while the window is closed to the
  orb, but it is hidden then and the page knows it (the browser reports the page
  as hidden), so nothing sent from a terminal dims while the window is closed;
  it dims when you open the cockpit on that terminal. A line dimmed this way
  stays dim when the cockpit is closed and reopened.
- **From an application:** once the application takes its own popup back,
  which messaging applications such as Signal do when you open the
  conversation there; or once you click its popup card or the line under the
  orb. This needs the default `takeover` route (the cockpit itself receiving
  the notifications), since only the receiver hears an application take one
  back.
- **Any notification:** once you click its line in the Activity panel. It
  stays dim when the cockpit is closed and reopened, and the application that
  sent it is not clicked in your name (a double-click does that, below).

Opening the cockpit does not dim anything: seeing the panel is not reading
the application or the terminal it points to. The engine's own lines (its
runs, their steps and tool calls, its errors) are a log of what it did rather
than something addressed to you, so they never dim.

## Sorting the Activity panel

The panel lists the newest line first. The **newest** button on its heading
switches it to **priority**: the lines are then ordered by the same importance
rule, most important first and newest first within a level. Approvals, errors
and security events count as most important, since they wait on you; every
other line (a tool call, a run) counts as an ordinary notification. Pressing
it again switches to **unread**: the lines that can dim and have not yet
(notifications, and approvals from a cockpit terminal) come first, newest
first, and every other line follows newest first. A line you see while the
panel is sorted this way moves down among the seen ones.
Pressing the button once more returns to newest first. The choice is
remembered by the cockpit on this box. The panel keeps the last 300 lines;
while it is sorted by priority, the ones it lets go first are the least
important rather than the oldest.

## Filtering the Activity panel, and marking it read

Left of the sort button, a second button filters the panel and shows only an
icon for what it lets through. Each press moves to the next filter: **all**
(three lines, every line shown), **messages** (a speech bubble, only messages
from messaging applications), **notices** (a bell, every notification) and
**agents** (a chip: the engine's runs, their steps, tool calls and replies,
approvals, and notifications from a cockpit terminal). The count on the
heading counts what the filter shows. The choice is remembered by the cockpit
on this box.

The check mark left of it marks every notification read at once: each one
dims as if its line had been clicked, the orange lines under the dock and under
the orb let go of them, and no application is clicked in your name.

## When the orb forgets one

The line under the small orb is a reminder of something you may have missed.
It clears in two ways:

- **You open the cockpit.** Everything that arrived before that moment counts
  as seen.
- **You click it**, on the line or on its popup card. That notification
  counts as seen, and the next most important one takes its place.
- **Its application takes it back**, as a messaging application does once you
  read the conversation there. The next most important one takes its place.

## Clicking a notification

Clicking a popup card, or the line under the orb, asks the application that
sent it to show itself: Brave opens the tab that sent the message, a messaging
application opens the conversation. This is the notification's "default
action" in the desktop's own notification standard, so it works for any
application that offers one, with no rule written per application.

A notification that came from a coding agent in one of the cockpit's terminals
opens that terminal instead.

In the Activity panel a single click only opens the line onto its whole text and
marks it read; a double-click opens where it came from, as a click on its popup
card does: the terminal it was sent from, Messages on that message, or else the
application itself, when it offers to open on a click. An application's line does this only while hai-surface has
not restarted since it arrived: the desktop numbers notifications from one again
after a restart, so an older number may now belong to another application's
notification, and the click is not passed on. A message that also reaches the
desktop through its own application (the Slack or WhatsApp desktop app) shows
twice: the Messages line opens Messages, the application's line opens the
application.

A notification about a message in Messages opens the cockpit's Messages on that
message, scrolled to it, whether you click its popup card or double-click its
line in the Activity panel. A reaction opens the message it reacts to. If the box could not
ask the Messages server where the conversation is filed, Messages opens without
choosing one.

Whether the application's window then comes to the front depends on the
desktop: KDE Plasma may only highlight it in the taskbar.

## What only the cockpit may do

Marking notifications as seen and clicking them are allowed only from the
cockpit's own connection. A coding agent working in a terminal holds a
different key and is refused, so it cannot clear a notification you have not
seen or act on one in your name. The cockpit shows the application's name and
text and nothing else; a notification's content is never sent to a model.

## When nothing appears

The cockpit only receives notifications while it holds the desktop's
notification service. On KDE Plasma it takes it over at start; if another
notification program holds it, the desktop shows its own popups and the
cockpit sees nothing. The README of `hai-surface` describes the takeover.
