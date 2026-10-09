# Talk

The Talk panel is where you write to the box and read its answers. It sits on
the Cockpit page. Speaking to the orb lands in the same conversation, so the
panel always shows what was said, whichever way it was said.

The code lives in `hai-surface`: `cockpit/talk.js` (the list of past talks),
`cockpit/app.js` (the conversation itself) and `src/hai_surface/talks.py` (where
past talks are kept).

## One conversation at a time, the others kept

The panel is laid out like the Research page. Past talks are listed on the
left, newest first, each named after the first thing you said in it. The
conversation you are having is on the right.

- **New talk** puts the current conversation away and starts an empty one. The
  model answering you sees only the messages of the conversation on screen, so
  a new talk is also a fresh start for it.
- **Clicking a past talk** brings it back. Writing in it carries on from where
  it stopped; the model is handed its earlier messages again.

The highlighted row is the conversation on screen. While a reply is still being
written, switching is refused until it ends, so an answer never lands in the
wrong conversation.

Switching is the box's, not one window's: a second cockpit follows the
conversation you open. The orb does not yet: it hands the model its own list of
what you said to it, which a switch leaves as it was.

## Where talks are kept

Each conversation is one file, `~/.local/state/hai/talks/<id>.json`, rewritten
after every exchange. Nothing leaves the box, and a conversation with nothing
said in it is never written. Deleting a file removes that talk from the list.

When the box restarts it starts a new conversation; the one before is in the
list. Only the cockpit can read or switch talks: a coding agent connected to
the same gateway is refused.
