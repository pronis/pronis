# Evening review: context for the local model's verdict, and no personal words on pages

The local model's sentence on each proposal (`hai-surface/src/hai_surface/proposals.py`, `review`) only paraphrased it: it saw the change alone, never the memoryfield it lands in, and a page an agent wrote said only "an agent wrote this through memory_write". Separately, the private-words check on page writes (`hai-context` `memoryfield.personal_mark`) had no list on the owner's box, so only the username and home path were caught, and 171 applied pages went out with box names and hardware in some of them.

## Constraints

- The surface holds none of the memoryfield's code: it calls `hai-memory search` as a subprocess, like `proposals.py` calls `machine/proposals.py`.
- A verdict is cached on the proposal alone, so a new page elsewhere does not re-read every card.
- `hai-context` must not import hai-os code, and `machine/` runs on stdlib + openjarvis: the skill-share check mirrors the list reading.
- The list of words is the owner's config (`~/.config/hai/private-words.txt`), never a tracked file.

## Chunks

1. **hai-context: `memory_write` takes a required `why`.** Files: `src/hai_context/memory/mcp_server.py`, `src/hai_context/memory/proposals.py`, `tests/test_memory_proposals.py`. The agent path refuses a write with no `why`; `hai-memory write -` (an approval) does not need one. Done: a test refuses the missing `why` and finds the given one as the record's `why`; hai-context gate.
2. **hai-surface: the review reads the nearest pages.** Files: `src/hai_surface/proposals.py`, its test. Per proposal, `hai-memory search "<title> <why>" --top-k 4`, the proposal's own page dropped, the rest given to the model as data; the prompt asks whether it duplicates, extends or is new against them, naming the page. Code puts the nearest page and its score on the card. Done: a test with a stand-in `hai-memory`; hai-surface gate; the `?` page for the evening review says so.
3. **hai-os: the skill-share check reads the same list.** Files: `machine/proposals.py`, its test. Done: a test with `HAI_PRIVATE_WORDS` pointing at a temp list refuses a skill naming one of its words.
4. **The owner's list, and the pages already out.** Write `~/.config/hai/private-words.txt` (box names, hardware, tailnet name, people). A Sonnet subagent lists every page `personal_mark` flags and rewrites each through `memory_write` with `replaces`, the names replaced by what they stand for. Done: a rescan flags no page.

## Progress

- 2026-11-20: plan written.
- 2026-11-20: chunks 1 to 3 done (hai-context 98f9838, hai-surface proposals review, hai-os share check). Live: the real `hai-memory search` found web-to-markdown, defuddle and knap for the markdownify skill; the local model answered "distinct from existing skills that handle web URLs or CLI-based extraction". The search also surfaced two "Tiiny HTTP contract" pages, a duplicate the review will now name.
- 2026-11-20: chunk 4: the list written on this box only (`~/.config` does not sync). A Sonnet subagent rewrote the 12 pages whose body named a box (old ids deleted, a word diff of two showed only the name changed). Open: the writer itself stamps `host:` (hostname) and `author:` (username) on every page's frontmatter (D.35, D.52), so all 150 shared pages still carry both; that is the owner's call.
- 2026-11-20: the owner chose the Forgejo identity: hai-context 3d8b096, a shared page now carries `author:` = the box's Forgejo login and no `host:`, its commit made under that login (D.147). The 150 pages already out still carry the old stamps; rewriting them edits every existing file, which D.52's rebase assumption rules out without the owner's word.
