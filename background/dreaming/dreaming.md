# Dreaming

Dreaming is work Pronis does on its own memory while you are away. It is off when you install Pronis, and it is experimental: so far it has produced little worth keeping. Switch it on to try it.

It has three parts.

- **The dream** (`dream-tick`) writes a short briefing into your vault, looks back at what failed, and drafts facts from your finished coding sessions for you to check.
- **anneal** is a store of past episodes (`~/.local/state/pronis/anneal/`) that the engine can search. Nothing in Pronis writes episodes to it on its own yet.
- **The hourly wrap** (`dream-wrap`) compresses those episodes into one note.

## Switching it on

The switch installs anneal if this machine lacks it. Both jobs stay off until you switch each one on, with the switches on this page or in the Background panel. The engine starts anneal the next time it restarts: press **Restart engine**, which appears at the top of the Marketplace once the switch has finished, or leave it to the daily update.

## Switching it off

Both jobs leave the Background panel, and the engine stops using anneal the next time it restarts. Nothing is deleted: the store and the drafts stay on disk. Claude Code's own anneal memory is a different store and is not touched.

If one of the two jobs was on when the update that brought this switch arrived, the addon stays on. Otherwise it is off, and the update says so.

The Dreaming page in the library explains what each step does and when it may run.
