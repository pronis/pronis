# The product name as one variable

The owner asked on 2026-11-27 that the system's outer name (today "Pronis", before that "HAI OS") be one variable, so a rename is one change. Scope he chose: code and UI strings; Markdown docs stay plain prose and are renamed by hand.

## Shape

- **One source:** `hai-os/NAME`, one line, the display name (`Pronis`). Nothing else holds the literal name in code.
- **Python in hai-os:** `machine/name.py` exposes `NAME`, read from `NAME` at import, failing loudly if the file is missing.
- **Python in a sidecar:** a sidecar sits inside the hai-os checkout (`hai-os/<sidecar>/`), so each reads `<hai-os root>/NAME` through one small module of its own (`<pkg>/name.py`), the root located the way that repo already locates hai-os (an env override where it has one, else its `parents[N]`).
- **The cockpit (JS):** `machine/boot/cockpit_server.py` answers `/name.js` with `export const NAME = "<value>";` read from `NAME`; cockpit modules import it. Static `index.html` text (the header brand, titles, aria-labels) is filled from it at load, keeping the markup's text as the no-JS fallback only where a check needs it.
- **Android (EvolveJarvis):** Kotlin reads `R.string.app_name`.
- **Static files that cannot read a variable** (`tauri.conf.json`, `strings.xml`, `pyproject.toml` descriptions, systemd `Description=` lines, `background/jobs.toml` and `docs/hai-os-blueprint.json` prose data): listed in one table in the check below, which asserts each still contains the current `NAME`. After a rename the check names every one of them still carrying the old name.
- **The check:** a hai-os test walks every tracked `.py`, `.js`, `.kt`, `.sh` file in hai-os, its sidecars and EvolveJarvis's Android sources, and fails on the literal name outside `NAME`, the name modules and the static table. Comments and docstrings that mention the name are reworded ("the system", "the rename of 2026-11-27").
- Tests assert against `NAME`, never the literal.

## Chunks

| # | Repo | What | Done-check |
| --- | --- | --- | --- |
| A | hai-os | `NAME`, `machine/name.py`, every hai-os code site, `/name.js` in `cockpit_server.py`, the cross-repo check with its static table | machine suite; the check seen failing with one literal put back; gate |
| B | hai-surface | `hai_surface/name.py`, every Python and cockpit JS site, `index.html` filled at load, selftest compares against `NAME`; fixes "an Pronis notice" | suite; cockpit leg; a screenshot of the header; gate |
| C | sidecars + EvolveJarvis | hai-context, hai-research, hai-texting (Python and `cockpit/messages.js`), hai-voice and EvolveJarvis static entries, Android Kotlin to `R.string.app_name` | each repo's suite and gate; the hai-os check green over all repos |

A lands first (it creates `NAME` and `/name.js`); B and C then run in parallel on disjoint repos. Each chunk commits with a pathspec and quotes its gate's closing line; a gate dirty only from another session's uncommitted files is reported as such.

## Status

- 2026-11-27: plan written. Chunk A done (hai-os f8c560a; the check failed on one literal put back; gate suite 2103 passed, tree dirty only from another session's USER.template.md). B and C running.
- 2026-11-27: chunk B done (hai-surface d84fad6, d10d554; its gate was red on a dnd test broken by e5fddd7, fixed in e5f7351; at 076db8c every leg passed, the run closing only on another session's uncommitted header.js, index.html and selftest.py). Chunk C done (hai-context f491860, hai-research 430ce12, hai-texting 571842c, EvolveJarvis 88d29ad6; hai-voice, hai-hands, hai-money, hai-senses, hai-prospects had no sites). EvolveJarvis's gate stops on its old NOTICE file before the suite, untouched here. The check's sidecar half now holds (hai-os 1af9a84, `hai-surface/terminals.toml` added to STATIC). The header's hover tip spells out what the name stands for, so a rename rewrites that line in `cockpit/health.js` by hand.
