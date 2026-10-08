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
| **A popup card** next to the orb or the cockpit | the application, the title and the text | 12 seconds, or until you click it |
| **The Activity panel** | every notification, newest at the top, with its time | the recent ones, kept across a reload |
| **The orange line** under the dock in the cockpit | the most important notification of the last twelve hours | until a more important one arrives, or twelve hours pass |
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

## When the orb forgets one

The line under the small orb is a reminder of something you may have missed.
It clears in two ways:

- **You open the cockpit.** Everything that arrived before that moment counts
  as seen.
- **You click it**, on the line or on its popup card. That notification
  counts as seen, and the next most important one takes its place.

## Clicking a notification

Clicking a popup card, or the line under the orb, asks the application that
sent it to show itself: Brave opens the tab that sent the message, a messaging
application opens the conversation. This is the notification's "default
action" in the desktop's own notification standard, so it works for any
application that offers one, with no rule written per application.

A notification that came from a coding agent in one of the cockpit's terminals
opens that terminal instead.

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
