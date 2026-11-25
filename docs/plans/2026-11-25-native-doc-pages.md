# The handbook and the blueprint as native cockpit pages

The owner asked on 2026-11-25 for the two HTML documents, `docs/HAI-OS.html` (the handbook, library id `handbook`) and `docs/hai-os-blueprint.html` (library id `blueprint`, the Marketplace's Blueprint tab), to wear the cockpit's current style, to stop being framed external files and become part of the interface so they show well and open faster, and to gain a Share button that hands someone roughly their current version. Mid-task he added: refresh both to match today's system and interface, link to the other documents, make the handbook a great presentation of the whole thing for a stranger, and make the blueprint the page for someone who wants to go further and change HAI OS.

His choices (2026-11-25): **native, staged** (no frame; the handbook rendered into the reader's DOM, the blueprint a cockpit module), and Share produces **a standalone `.html` file** that opens offline, nothing published.

## Why it is slow and looks foreign today

- Each open sends the whole file over the socket (267 KB and 204 KB) into a `srcdoc` frame, which builds a fresh browsing context, parses 34 KB and 60 KB of the page's own CSS, and fetches Hanken Grotesk, Space Grotesk and JetBrains Mono from Google Fonts on an opaque origin (no shared cache, and a request to Google per open).
- Both pages carry their own light theme (`--bg:#F3F6FA`, blue accent, 14 px radii, a sidebar app shell), while the cockpit is dark by default with three other themes (`light-blue`, `synthwave`, `cyberpunk`, `style.css`), the system mono stack, 6 px radii and the teal state palette. A frame cannot follow the theme switch.

## Design brief (impeccable `shape`, direction set by the owner's answers)

- **Handbook — Read mode, for a stranger.** Someone who has never heard of HAI OS opens it from the library's "Start here" or from a shared file. Success: in five minutes they can say what it does for a person, why it is private, what they need to run it and where to go next. It opens on the pitch, not on internals. Every deeper subject is one link away (a library page), never restated.
- **Blueprint — Operate mode, for someone changing HAI OS.** Someone who wants to swap a part, write an addon or run a different stack. Success: they see every slot, what fills it on a fresh install and why, which addon fills which slot, and where to read or change each part; Ask an AI turns their selection into a question. It keeps the plate, presets, inspector and research view it has.
- **Visual authority is the cockpit** (`hai-surface/cockpit/style.css` tokens and its four themes). No new fonts, no Google Fonts, no light-only colours, no glow except on live values, no motion beyond `--t`/`--ease` and nothing that animates at rest (the window paints on the CPU under XWayland). Both pages must read correctly in all four themes.
- **Anti-goals:** a second design system beside the cockpit's; a page that restates a library page; any name of a person; content that only the owner's box makes true presented as everyone's.

## Contracts every chunk keeps

### The handbook fragment (`docs/HAI-OS.html`)

- No `<html>`, `<head>`, `<style>`, `<script>`, `<link>`, `style=` or `on*=` attributes. The file is one `<article class="doc" data-title="HAI OS">` holding `<section id="…" data-label="…">` blocks; the reader builds the section navigation from those.
- Vocabulary (styled by `cockpit/docpage.css`, nothing else): `h2`, `h3`, `p`, `p.lede`, `ul`, `ol`, `table`, `pre`, `code`, `figure` + `figcaption`, inline `svg` drawn with `currentColor` and the classes `.ink`, `.dim`, `.line`, `.accent`, `.think`, `.warn`, `.ok`; `div.cards > div.card` (an `h3` and a `p`); `aside.note`; `kbd`.
- A link to a library page is `<a data-doc="<library id>">text</a>` (ids from `hai-surface/src/hai_surface/library.py`); a link to the web is `<a href="https://…">`. Nothing else is a link.

### The blueprint (`hai-surface/cockpit/blueprint.js`, `blueprint.css`, `docs/hai-os-blueprint.json`)

- `blueprint.js` is an ES module with **no imports**, so its source can be inlined into a shared file. It exports `mountBlueprint(host, { data, state, onDoc, onAsk, standalone })` and returns `{ state() }` (the selection as the string the page's `buildHash` makes today). All DOM lookups are scoped to `host`; nothing touches `document.body`, `location` or global ids.
- `docs/hai-os-blueprint.json` holds what the page's script holds as tables today (`SLOTS`, `PRESETS`, `DOCS`, `DOC`, `RESEARCH`, `HERE`, `FEED`, the schematic data), so the library still reads and edits it (`kind="blueprint"`).
- `blueprint.css` styles only under `.blueprint`, on cockpit tokens.

### Share

- `cockpit/share.js` exports `shareDocPage(id, title, parts)`: it builds one standalone document, `<!doctype html>`, charset, viewport, `<title>`, a `:root{}` block holding the cockpit tokens as the current theme resolves them (`getComputedStyle(document.documentElement)`), `docpage.css` (and `blueprint.css`) fetched from the cockpit's own root, then the fragment, or the blueprint's module source with its data and current state. `data-doc` links become plain text naming the page ("Trust, in the HAI OS library"); Ask an AI downloads its Markdown, as the page already does outside the cockpit.
- Socket kind `library.share`, `principal=COCKPIT_ONLY`, body `{id, html}`: only an entry of kind `html` or `blueprint`, at most 4 MiB, written atomically to the XDG download directory (`xdg-user-dir DOWNLOAD`, else `~/Downloads`) as `<id>-<YYYYMMDD-HHMMSS>.html`, the name chosen by the gateway. Answer `library.shared {id, path}`. A second kind `library.reveal {id}` opens that folder through `desktop.launch(["xdg-open", dir])`. Both join `tests/support/message_kinds.txt`.
- The button sits in the reader's heading row for the handbook and in the Blueprint tab's bar; after a save it reads "Saved to ~/Downloads/…" with a Show button, on the button's own row.

## Chunks

Each chunk is one Sonnet subagent, run in order where a chunk reads another's output; `src/` and `window/` changes land in a git worktree of hai-surface merged `--no-ff` (its `CLAUDE.md`). Done-check per chunk is listed; Claude reads each diff in full before the next chunk starts.

| Chunk | Files | Done-check |
| --- | --- | --- |
| 0. Baseline | none committed | Time from `hai:library` dispatch to the page painted, for both pages, at HEAD in the selftest's headless browser; numbers written here. |
| A. Native reader and share | `cockpit/reader.js`, `cockpit/library.js`, `cockpit/docpage.css`, `cockpit/share.js`, `cockpit/index.html`, `src/hai_surface/library.py`, `src/hai_surface/handlers/library.py`, `tests/test_library.py`, `tests/support/message_kinds.txt` | pytest for library and the handlers; `node --check` on the modules; a headless render of a sample fragment in all four themes. |
| B. Handbook rewrite | `docs/HAI-OS.html` | Fragment contract above checked by a test in `tests/test_library.py`; every `data-doc` id resolves; nothing the old page said that exists nowhere else is dropped (listed in the report, moved into the blueprint's data or a library page). |
| C. Blueprint as a module | `cockpit/blueprint.js`, `cockpit/blueprint.css`, `cockpit/marketplace.js`, `docs/hai-os-blueprint.json`, `docs/hai-os-blueprint.html` (deleted), the blueprint tests in `tests/test_library.py` | Same plate, presets, inspector, research and Ask as before, side by side screenshots; the three blueprint tests pass against the JSON. |
| D. Blueprint refresh | `docs/hai-os-blueprint.json` | Defaults re-audited against `install.sh`, `engine_config.keys()`, `hai.target`, `jobs.toml` and the addon catalogue (D.143's method, after the 2026-11-23 addons split); each slot names the addons that fill it and the page to read before changing it. |
| E. Gate, docs, verify | `cockpit/selftest.py`, `docs/marketplace.md`, the handbook's own library entry text, `hai-surface/CLAUDE.md` (the iframe rule), `DECISIONS.md`, `machine/system` tests if paths moved | `./.conductor-check` in hai-surface and hai-os; screenshots of both pages in four themes on the running cockpit; open times against chunk 0; a shared file opened offline in a clean browser. |

## Status

- 2026-11-25: plan written.
- 2026-11-25, chunk 0 done. Baseline, measured with `hai-surface/cockpit/loadtime.py --doc <id> --runs 4` (headless Chrome against the live cockpit on the Galaxy Book, not the WebKitGTK window): handbook cold 3023 ms, warm 240–571 ms; blueprint cold 1929 ms, warm 145–273 ms.
- 2026-11-25, in progress, uncommitted. hai-surface work is on branch `docpages` in the worktree `hai-os/.wt-docpages` (inside hai-os so tests that read `parents[2]/docs` resolve; excluded through `.git/info/exclude`). Chunk A built: `cockpit/docpage.js` (allow-list rebuild, section nav), `docpage.css`, `share.js` (standalone file, Share control, `blueprintDocument`), `reader.js` (`renderDocPage` native first, frame only for a whole document such as the guest guide; `readerBack(..., extra)`), `library.js` (Share on native pages, `readerBlueprint`), `app.js` routes `library.shared`/`library.revealed`, `index.html` links both stylesheets, `style.css` reader rules, `src/hai_surface/library.py` (`PAGE_KINDS`, `downloads_dir`, `share`, `reveal_downloads`, blueprint entry → JSON, `kind="blueprint"`), handlers `library.share`/`library.reveal` (COCKPIT_ONLY), `tests/test_doc_pages.py`, `tests/test_gateway.py` GUARDED, `message_kinds.txt`. Chunk B: `docs/HAI-OS.html` rewritten as a 7-section fragment (hai-os main checkout); the deslop pass and a line-by-line source check are still owed. Chunk C: `cockpit/blueprint.js`, `blueprint.css`, `marketplace.js`, four blueprint tests in `tests/test_library.py`, `docs/hai-os-blueprint.json` (main checkout); `docs/hai-os-blueprint.html` still present until the merge. Material the handbook dropped with no home yet, for chunk D: the VRAM-to-model sizing table, the security reviewer's "six questions" and "what the gate can recognise", the sustainability pricing line.
- 2026-11-25, chunk E done. Handbook deslop and source check done; Share moved into the blueprint's own bar (`mountBlueprintPage` in `library.js`, shared by the reader and the Marketplace); light-blue contrast fixed (`--link` in `docpage.css`, `--accent`/`--warn`/`--ok` mixed toward the ink in `blueprint.css`). Docs: `docs/marketplace.md` (Blueprint tab), `docs/surface.md` (native pages, "Sharing a page"), README pointer, hai-surface `CLAUDE.md` iframe rule, D.163. Both shared files checked offline: built in headless Chrome, opened from `file://` with the network blocked, rendered in the theme they were saved in.
- 2026-11-25, landed: hai-surface `6fc9819` (merge of `5f4f4fd`) and `9cd7c60`, hai-os `1468201`; hai-surface restarted 12:31 onto it. Open times with the same harness as chunk 0 on the live cockpit (headless Chrome, Galaxy Book): handbook cold 1612 ms (was 3023), warm 119–488 ms, mostly about 150 (was 240–571); blueprint cold 1673 ms (was 1929), warm 147–230 ms (was 145–273). Gates: hai-surface suite 2347 passed and the cockpit leg green when run alone; in the full parallel gate the Python leg hit its 900 s limit at 98% and the cockpit's 800px header step missed, both CPU starvation beside the window and browser legs. hai-os suite 2064 passed; its only red is a peer's uncommitted file.

## Chunk F: the handbook's visual identity, restored in the cockpit's language

The owner, 2026-11-25 after the landing: the blueprint looks good, but the handbook lost the old page's visual uniqueness and did not get it back in the interface's style; it fills only a small part of the screen where the old page filled more; and he is not sure how well "the share part" was kept (read as both the Share button on the handbook and the old page's sharing material; check both).

Cause, measured: `docpage.css` caps the page at a 190 px nav plus a 74ch column (about 770 px in a 1440 px window), and chunk B turned the old page's components (hero with the avatar and pill chips, coloured cards with labels, status badges, the interface preview mock, the roadmap timeline, the numbered question cards, tables with chips, callouts) into prose, one table, ruled rows and one SVG.

Build (cockpit tokens only, nothing animates at rest, every block must read in all four themes and in a shared file):

- Layout: the page uses the window. A sticky nav rail on the left, content up to about 1120 px; prose paragraphs keep a 74ch measure, while visual blocks (hero, cards, preview, diagrams, tables) span the full content width.
- New vocabulary, styled in `docpage.css`, allow-listed in `docpage.js` and listed in `tests/test_doc_pages.py`: a hero (the avatar face as inline SVG, title, lede, a row of chips); cards as cockpit panels (layer background, hairline, engraved small-caps label, a state-colour rule per card: teal, violet, amber, green); status badges (live, opt-in, planned); an illustrative preview of the cockpit drawn from plain blocks (an Activity feed, a Messages thread with a drafted reply, the Morning page, Talk), labelled as an illustration; a day timeline (morning page, messages, research, evening, dreaming at night); the trust dial as four segments with their caps, the default marked; a pull quote; a numbered stepper for getting started; the architecture SVG with its nodes drawn as panels.
- Content stays the rewritten, checked text; no names of people (the old credits table is not restored).
- Done-check: screenshots at 1440 and 1920 px in all four themes in the reader; a shared file built and opened offline; the Share button visible on the handbook in the live cockpit; the cockpit gate leg; `tests/test_doc_pages.py`.
