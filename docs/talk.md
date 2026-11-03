# Talk

The Talk panel is where you write to the box and read its answers. It sits on the Cockpit page. Speaking to the orb lands in the same conversation, so the panel always shows what was said, whichever way it was said.

The code lives in `hai-surface`: `cockpit/talk.js` (the list of past talks), `cockpit/app.js` (the conversation itself) and `src/hai_surface/talks.py` (where past talks are kept).

## One conversation at a time, the others kept

The panel is laid out like the Research page. Past talks are listed on the left, the one most recently answered first, each named after the first thing you said in it. Opening a talk does not move it in the list: only a new reply does. The conversation you are having is on the right.

- **New talk** puts the current conversation away and starts an empty one. The model answering you sees only the messages of the conversation on screen, so a new talk is also a fresh start for it.
- **Clicking a past talk** brings it back. Writing in it carries on from where it stopped; the model is handed its earlier messages again.

The highlighted row (teal outline and tint) is the conversation on screen; clicking it does nothing. A talk you have just started is always listed, on top, as **New talk** until you say something, then under your first words, and it moves with each reply. While a reply is still being written, switching is refused until it ends, so an answer never lands in the wrong conversation.

Switching is the box's, not one window's: a second cockpit follows the conversation you open. The orb does not yet: it hands the model its own list of what you said to it, which a switch leaves as it was.

## The box you write in

Under the conversation is the compose box: a text field ("Message hai…"), then three buttons.

- **The mode switch**, which reads **agent** or **one completion**. In agent mode the model has its tools and memory, and approval cards apply. In one completion mode it gives a single answer with no tools. Clicking switches between the two (hover text explains both). When the model picked in the header can only complete, the switch is greyed and its hover text reads "This model answers in one completion only for now".
- **Talk** is the microphone: hold it to speak, release to send what was heard.
- **Send** sends the text.

Before anything has been said, the conversation reads "Nothing said yet." (the page shows that line first, and the box then adds that the box you type into is in the header, with the face), and the list of past talks reads "Looking for past talks…" until the box answers, then shows at least the conversation on screen.

## What the model knows about the box

In agent mode the model can answer two kinds of question about HAI OS itself, each with one lookup.

- **How something works** ("what is the Trust panel for?", "how do I change the model?"): it searches the HAI OS documentation, the same `?` pages and handbook you can open, and names the page its answer came from.
- **How the box is doing** ("are there updates?", "is anything broken?", "did my other computer's changes arrive?"): it calls `system_status`, which runs the doctor (about a second; its checks only read) and reads what is on disk now: commits waiting to arrive or not yet pushed, parts still running old code, parts the doctor finds broken, setup steps not done, and, only when another box shares its state with this one, when that box last reported. The answer is a few lines, problems first. A broken part is only named; the model asks the tool again, for that one part, when it needs the doctor's reason. Nothing from the tool stays in the conversation: the next turn carries only the replies themselves.

The model only reports. It never restarts or updates anything itself: for parts running old code it points you to the circular-arrow button in the header ("Restart what changed and reload"), and for a missing step to the setup card.

The local model sometimes writes a tool call out as text instead of making it, about once in a hundred calls. hai-context, which every local answer passes through, spots a reply that is nothing but such a call to a tool the model was offered, and turns it back into the call, so the tool runs and you never see the raw text. Its record keeps what the model actually wrote.

The rulebook it reads is the composed one in `~/.openjarvis/personas/owner/`, which a fresh install points the engine at. A box installed earlier is offered the switch on the setup card, as "persona".

## Where talks are kept

Each conversation is one file, `<id>.json`, written when you send a message and again when the reply ends, so a restart while the model is still answering keeps your question. The folder is `.hai-shared/talks/` in the composition root, which Syncthing carries, so each box lists the other box's talks too; the surface unit sets it through `HAI_TALKS_DIR`. Without that setting the folder is `~/.local/state/hai/talks/` and nothing leaves the box. Talks saved there before the setting was added move into the shared folder the first time the surface reads it. A conversation with nothing said in it is never written. Deleting a file removes that talk from the list, on both boxes.

If you continue the same talk on both boxes before Syncthing has carried the last exchange across, Syncthing keeps one version and saves the other as a `.sync-conflict-` copy beside it. The list ignores those copies, so that exchange is missing from the list until you merge it by hand.

When the box restarts it starts a new conversation; the one before is in the list. Only the cockpit can read or switch talks: a coding agent connected to the same gateway is refused.
