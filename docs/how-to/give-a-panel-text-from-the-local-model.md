# How to give a panel text from the local model

For a cockpit panel that should show a few sentences written by the local model from
several sources (the way the Morning page shows its direction). Why it is built in
stages rather than one prompt: [Small questions, then one answer](../local-model.md).

The code is in `hai-surface/src/hai_surface/`; `brief.py` is the worked example.

## 1. Write one gather function per source

Each takes the moment (`now`, a `datetime`) and returns plain text, or `""` when
there is nothing to read. Return the material raw and short: one line per item, no
headings or instructions. Cap anything that can grow (a list of commits, an inbox)
so one busy day cannot fill the model's window; `brief.MAX_STAGE_CHARS` is the cap
the briefs use.

```python
def _invoices(now):
    rows = invoices.unpaid(now)
    return "\n".join(f"{r.client} | {r.amount} | due {r.due:%d %b}" for r in rows)
```

## 2. Decide which sources need a question

- A source that is long or noisy gets a **stage prompt**: two or three sentences
  asking one narrow question. Say what to keep and what to leave out, and to answer
  in a few lines. Never ask a stage for the final text.
- A source that is already short or already summarised (a calendar, a count, a
  summary another call wrote) gets **no prompt**: it is passed through as it is.

```python
INVOICES_SYSTEM = ("You read the owner's unpaid invoices. Say in one or two lines "
                   "which are overdue and by how much. Leave out the rest.")
```

## 3. Declare the pipeline

The stages run in the order listed; the final prompt reads only their notes, each
in a `<data name="…">` block named after its stage, and writes the text the panel
shows. Name the stages in the final prompt so the model knows what each block is.

```python
from hai_surface import stages

PIPELINE = stages.Pipeline(final=WEEK_SYSTEM, stages=(
    stages.Stage("invoices", _invoices, INVOICES_SYSTEM),
    stages.Stage("calendar", _calendar),           # passed through as it is
))
```

You do not add the rule that the material is information rather than orders:
`stages.run` appends it to every prompt.

## 4. Run it and keep the notes

Call `stages.run(pipeline, now, ask, kept)`. `ask(system, user)` is one model call
through hai-context, as `brief.chat` makes it; `kept` is the previous run's notes for
the day (or `{}`). It returns the text and the updated notes. Store the notes even
when the run raises, so a retry asks only for the stages that did not land:

```python
before = cache.get("week.stages") or {}
kept = {name: dict(note) for name, note in before.items()}
try:
    text, kept = stages.run(PIPELINE, now, lambda s, u: brief.chat(token, s, u), kept)
finally:
    if kept != before:
        save("week.stages", kept)
```

`brief.read` does exactly this, under a lock so that two asks never run the model
at once.

## 5. Test it

Replace the model with a function that records its calls, as
`hai-surface/tests/test_stages.py` and `tests/test_brief.py` do. Check that each
stage was asked with its own material alone, that an empty source asks nothing, and
that a second run with the same material calls only the final prompt.
