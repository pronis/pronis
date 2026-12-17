# What the box records about itself

The cockpit has a group of tiles that only report: they never ask for an answer. Each one reads something the box wrote down as it ran, so you can check what happened without opening a log. This page is the reference for those tiles, in the order they are drawn. When nothing has been recorded yet, a tile shows an empty line with the command that starts its source. No tile opens the content of a message, only counts and headers.

## Gateway runs

The gateway is the process that carries the engine's turns. The tile lists its recent runs: how long ago each one happened, how many events it produced beyond the poll, and, for a long run, the "beyond the poll, over N minutes" note. "Beyond the poll" is the number that matters: the gateway writes a budget update every 30 seconds, so a run with events beyond that did real work. If the gateway has never run, the tile says so and names `systemctl --user start pronis-gateway.service`.

## Engine thread

The conversation the engine holds, seen from outside. The heading line reads "N turns across M sessions". Each row is a channel with its message count. A channel whose traffic is between machines rather than with a person is marked "machine traffic, not shown", and its text is not quoted. Under it, **Last said** lists role, text and age. When nothing has come in on a channel a person types on, the tile says that every turn so far came from ingest.

## Model calls

Every model call the engine traced. The heading line reads "N calls · N tokens · Xs median". Each row is the age of the call, its duration in seconds (a dash when unknown) and the query; hovering shows the agent, the model, the engine and the token count. If nothing has asked the model anything, the tile points at `machine/doctor/hai-smoke`, the smoke test that makes one call through the proxy and shows up here.

## Audit

The engine's audit trail of events that tripped a check. The intended state is empty, and the tile says so. Otherwise it reads "N events on the engine's audit trail", with one row per event kind and its count, and a line "latest Xm ago" with the action that was taken.

## Work log

The progress trail: one row per entry with the date, the lane (which part of the system did it) and a title. It is the short history of what the box finished, read from the trail files rather than from the model.

## Replay

Replays a past session event by event. Pick a session in the list ("no sessions yet" when there are none) and press **Load**. A scrubber then moves through the events, the position reads "i / n", and the event shows as JSON beneath it. A session with no events reads "(empty session)". Loading also opens the full logged sequence in the reader, titled "N logged events".

## Managed agents

The agents the engine knows how to run. Each row is a name and an id, followed by counts per type. The actions waiting for your approval are the Approvals panel's cards (see the [trust page](trust.md)). With none registered, the tile names `jarvis agents list`.

A tile for which the box has taken no snapshot reads "No snapshot yet. Run background/observe.py in pronis."
