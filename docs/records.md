# What the box records about itself

The cockpit has a group of tiles that only report: they never ask for an answer. Each one reads something the box wrote down as it ran, so you can check what happened without opening a log. This page is the reference for those tiles, in the order they are drawn. Each shows an empty line with the command that starts its source when nothing has been recorded yet; none of them opens the content of a message, only counts and headers.

## Gateway runs

The gateway is the process that carries the engine's turns. The tile lists its recent runs: how long ago each one happened, how many events it produced beyond the poll, and, for a long run, the "beyond the poll, over N minutes" note. "Beyond the poll" is the number that matters: the gateway writes a budget update every 30 seconds, so a run with events beyond that is one that did real work. Under it, **Last said** shows the role and text of the newest message. If the gateway has never run, the tile says so and names `systemctl --user start hai-gateway.service`.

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

## Senses

What the senses lane decided about each event it noticed, as the engine decided it. A table with one row per decision, newest first, up to 50: the source, the kind, an urgency score to two decimals, the decision the lane took and its reason. The decision colours the row: escalate in red, react in amber, acknowledge in the accent colour and drop dimmed. The heading carries the count. The table fills as decisions arrive and starts empty after a reboot. A repeat that the lane's change gate answered without scoring (an unchanged reading from the same source) gets no decision and no row. The message itself never reaches this table, only its source, kind and the decision.

## Senses queue

The same lane seen as a backlog. The heading line reads "N events in, all handled · newest Xm ago", or "N of M still waiting" when some are not yet handled. Rows count events by source, then by kind, then by trust (the taint the lane assigned). The payloads are never opened. When nothing has been noticed, the tile says the lane watches the desktop and the vault and names `systemctl --user start hai-senses.service`.

## Managed agents

The agents the engine knows how to run. Each row is a name and an id, followed by counts per type. The heading line says how many actions wait for your approval, or that no approvals queue on this box (the approvals themselves are decided on the [trust page](trust.md)). With none registered, the tile names `jarvis agents list`.

## Agent sessions

The coding agents' sessions on this machine, one row per agent: the number of sessions, then "N projects · size in MB · last Xm ago". It counts the session files; to read or resume one, use the [terminal](terminal.md)'s History.

A tile for which the box has taken no snapshot reads "No snapshot yet. Run background/observe.py in hai-os."
