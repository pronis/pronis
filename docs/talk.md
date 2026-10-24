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

## The box you write in

Under the conversation is the compose box: a text field ("Message hai…"), then
three buttons.

- **The mode switch**, which reads **agent** or **one completion**. In agent
  mode the model has its tools and memory, and approval cards apply. In one
  completion mode it gives a single answer with no tools. Clicking switches
  between the two (hover text explains both). When the model picked in the
  header can only complete, the switch is greyed and its hover text reads
  "This model answers in one completion only for now".
- **Talk** is the microphone: hold it to speak, release to send what was heard.
- **Send** sends the text.

Before anything has been said, the conversation reads "Nothing said yet." (the
page shows that line first, and the box then adds that the box you type into is
in the header, with the face), and the list of past talks reads "Looking for past talks…" until the box
answers, then "No past talks yet. New talk keeps this one here." when there are
none.

## Where talks are kept

Each conversation is one file, `<id>.json`, rewritten after every exchange. The
folder is `.hai-shared/talks/` in the composition root, which Syncthing carries,
so each box lists the other box's talks too; the surface unit sets it through
`HAI_TALKS_DIR`. Without that setting the folder is `~/.local/state/hai/talks/`
and nothing leaves the box. Talks saved there before the setting was added move
into the shared folder the first time the surface reads it. A conversation with
nothing said in it is never written. Deleting a file removes that talk from the
list, on both boxes.

If you continue the same talk on both boxes before Syncthing has carried the
last exchange across, Syncthing keeps one version and saves the other as a
`.sync-conflict-` copy beside it. The list ignores those copies, so that
exchange is missing from the list until you merge it by hand.

When the box restarts it starts a new conversation; the one before is in the
list. Only the cockpit can read or switch talks: a coding agent connected to
the same gateway is refused.
