# ARCHITECTURE.md — template

Every HAI OS repo carries a filled-in copy of this page at `docs/ARCHITECTURE.md`. This file keeps the `.template.md` suffix so it is never mistaken for one: `machine/system/system_map.py` harvests `docs/ARCHITECTURE.md` verbatim, and a template sitting at that path is indexed into the KnowledgeStore as a real answer.

One page, clarity only — reasoning goes in commit messages and `BATCH.md`. `SYSTEM.md` in `hai-os` links the set; keep the two agreeing.

Copy this file to `docs/ARCHITECTURE.md`, replace every angle-bracket placeholder, and delete this paragraph.

## What it owns

<One sentence: the job no other repo does. Then the boundary — what callers must do themselves.>

## Contract

- Spec: <Spec N in the vault's `HAI OS Fabric Specs.md`, or the wire format it speaks when no Spec covers it>
- Port: <`:187NN` and its health path, or "none — <stdio MCP / library / CLI>">
- Auth: <the shared local token, or what replaces it>

## How it enters OpenJarvis

<Exactly one of: `[plugins] modules = [...]` and the registry key it registers; an MCP server entry; the engine `base_url` it becomes; a `KnowledgeStore` provenance prefix; an operator TOML. Name the file the engine reads.>

## Seams

| seam   | direction | contract                                                |
| ------ | --------- | ------------------------------------------------------- |
| <name> | in / out  | <what crosses it, and what a fake must honour in tests> |

## Modules

| path                  | what it is |
| --------------------- | ---------- |
| `src/<pkg>/<file>.py` | <one line> |

## Gate

`./.conductor-check` — <what it runs, and the closing line it prints on pass>.

## What breaks it

- <A change that silently invalidates this repo: an upstream rename, a Spec edit, a config key moving. One line each, no speculation.>

## Decisions

`BATCH.md` <section> — <the calls already made here, so a later change does not re-litigate them>.
