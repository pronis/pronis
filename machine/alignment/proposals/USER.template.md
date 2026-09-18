# USER.md — the owner (template)

The user model every box composes its personas from. The real file beside this
one, `USER.md`, describes one particular person and is deliberately not tracked
by git: a second box belongs to a second person, who should write their own
rather than inherit someone else's.

Copy this to `USER.md` in this directory and fill each section in. The
`**Audience:**` line under every heading is what `compose.py` splits on, so it
has to stay, and its names have to come from `AUDIENCES` — `owner`, `trusted`,
`unknown`, `judge`, `synth`, or `none` for a section no audience ever receives.
Deciding who sees a section is the point of the file: `unknown` is a stranger,
and giving them a line here is giving it to anyone who talks to the box.

## Who

**Audience:** owner, trusted.

Name, age, where you live, what you do. The one paragraph you would give
someone who is about to work with you.

## Rhythm

**Audience:** owner.

When you work well, when you do not, and what a normal working session looks
like.

## People

**Audience:** owner.

Who you work with and what each relationship is for.

## Projects

**Audience:** owner, judge.

What you are building now, what is finished, and what is only cloned rather
than written by you — the last of these keeps the box from crediting you with
someone else's work.

## Privacy

**Audience:** owner, trusted.

What you are relaxed about and what you are strict about, in enough detail that
a machine could act on it.

## Direction

**Audience:** owner, judge.

What you are for. Two or three sentences.

## Seeding

**Audience:** none.

Where the content above came from, if it was generated rather than written by
hand. `seed.py` fills this in and no audience ever sees it.
