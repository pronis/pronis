# Which local model should take which turn: the routing battery on the laptop

Measured 2026-12-11 and the night after, with this repository's routing battery (`machine/bench/routing_battery.py`, README "Which model should take which turn"), on the Galaxy Book laptop: an NVIDIA GeForce RTX 4050 Laptop GPU with 6 GB. Every case is synthetic (`routing_cases.json`), never the owner's own talks. No Tiiny model and no cloud model was measured. The plan this feeds is `docs/plans/2026-12-11-best-model-routing.md` (D.200); the candidates were chosen in `docs/research/2026-12-11-routing-and-small-models.md`.

## Conclusions

- **A model built for sorting sorts best, by a wide margin.** d3.1-nano, a 2.2B decision model from vLLM Semantic Router that answers choice questions instead of chatting, named the right kind and weight for 82% of 200 turns in 0.13 seconds each on the card. The best general model, granite-4.1-8b, managed 64% in 0.9 seconds, and the rules hai-context uses today 57%. This is the owner's point (2026-12-11): a model this small is worth keeping only for the one narrow job it was built for.
- **Small general chat models are no sorters.** Every general model of 3B or less got both words right for 30% of turns or fewer, mostly by not answering in the two words asked: Qwen3.5-0.8B gave 149 unreadable replies out of 199 (50 times a bare "light").
- **d3.1-nano has a price.** It needs torch and transformers in their own 5.4 GB environment beside the engine's, it runs Python it downloads, so it must stay sandboxed (here: bubblewrap, no network, no home folder), and on the processor a turn takes about 30 seconds instead of 0.13. It makes sense only on a box with a graphics card. Whether to adopt it is the owner's call.
- **Between the general models, the larger ones are surer but not by much, and much slower on this card.** Over the 70 single-turn tasks, Qwen3.5-4B, Qwen3.5-9B and granite-4.1-8b each passed between 0.57 and 1.0 in every cell; the 8B and 9B files do not fit the 6 GB card and run partly on the processor, so a heavy code task took them 20 to 60 seconds against 6 for the 4B. Each cell has 7 tasks, so one task moves a rate by 0.14 and most gaps between these three are within that.
- **Lucy is a search model, and it searches well, but no better than a general model of its speed.** On single-turn research, where the text is handed over whole, Lucy (1.7B) passed 0.43 of the light tasks against 0.86 for Qwen3.5-4B. Given search tools, it passed 7 of 7 light and 5 of 7 heavy searches in about a second each; Ministral-3-3B passed 7 and 6 at the same speed, and granite-4.1-8b all 14 at four to nine seconds. The larger Qwen models skipped the search on 3 of 14 tasks and answered from memory, wrongly.
- **The proposed order puts quality first.** The owner's rule (2026-12-12): a model that answers better ranks higher, and speed counts only once a model is too slow to use (a median over 10 seconds for a light cell, 60 for a heavy one) and between models that pass equally. Folded that way, Qwen3.5-4B leads both code cells and research heavy, and a smaller model leads a cell only where it passed as many tasks and was quicker: Ministral-3-3B on research light, granite-4.1-3b on human light and memory heavy, Lucy on memory light. With seven tasks a cell those ties are one task wide, so the order is a starting point to look at, not to apply blind.

## What was measured

- **Arms.** Nine GGUF files (Q4_K_M), each run by the battery on its own llama-server on the card, thinking off, 8192-token context, layers fitted to the card and the rest on the processor: Qwen3.5 at 0.8B, 2B, 4B and 9B, Ministral-3 at 3B and 8B, granite-4.1 at 3B and 8B, and Lucy (1.7B, a research model). Three sorters that are no chat model: `rules` (hai-context's own sorter, `POST /v1/route`), `embed` (the three nearest labelled turns on the embedder) and d3.1-nano (`d3_sort.py`, in bubblewrap, on the card). The arm `own-local`, the laptop's own model, errored on all 270 calls because that model is switched off on this computer, so it has no data.
- **Sorter set.** 200 turns in English, French and Dutch, each labelled with one of five kinds (code, research, reasoning, human, memory) and a weight (light or heavy). A model is asked for two words; only the fixed words count.
- **Task set.** 70 single-turn tasks, seven per kind and weight, each graded by code (a substring, every required phrase and none forbidden, one option of a list, a JSON object's fields, or the first tool called).
- **Search set.** 14 research tasks run as a loop: the model gets `web_search` and `fetch_url` over a small offline web of fictional pages that belong to the task, and the battery answers each call until the model answers in words, up to 6 turns for light and 10 for heavy. Light tasks need one search; heavy ones need a second hop (a name on one page, the fact on another) or must prefer a newer or official page over a stale one. The answer is graded like any task.

## The sorter

Both words right, then each word alone, over 200 turns. Seconds are the median per turn (95th percentile in brackets); "unreadable" counts replies that named no valid pair.

| Sorter | Both | Kind | Weight | Unreadable | Seconds |
| --- | --- | --- | --- | --- | --- |
| d3.1-nano (decision model, 2.2B) | 0.82 | 0.90 | 0.92 | 0 | 0.13 (0.19) |
| granite-4.1-8b | 0.64 | 0.73 | 0.86 | 3 | 0.9 (1.7) |
| Ministral-3-8B | 0.63 | 0.77 | 0.81 | 7 | 0.8 (1.4) |
| Qwen3.5-9B | 0.59 | 0.70 | 0.84 | 2 | 1.1 (2.6) |
| rules (today's default) | 0.57 | 0.67 | 0.87 | 0 | 0.1 (0.23) |
| Qwen3.5-4B | 0.56 | 0.71 | 0.78 | 4 | 0.3 (0.3) |
| embed (nearest neighbours) | 0.50 | 0.66 | 0.75 | 0 | 0.07 (0.07) |
| Qwen3.5-2B | 0.30 | 0.43 | 0.53 | 53 | 0.1 |
| Ministral-3-3B | 0.30 | 0.51 | 0.54 | 20 | 0.1 (0.3) |
| granite-4.1-3b | 0.29 | 0.35 | 0.63 | 58 | 0.1 |
| Qwen3.5-0.8B | 0.05 | 0.10 | 0.09 | 149 of 199 | 0.1 |

The rules' 0.57 is on the very turns they may have been written against, so it is if anything high. d3.1-nano was asked in its own format: the five kinds each described in a line, and "is this heavy work?" as a yes-or-no with heavy at a probability of 0.5 or more. The first full d3.1-nano run wrote no rows, because its runner counted every arm's answered turns as its own; the rerun (2026-12-12) is the one above.

## Single-turn tasks per kind and weight

Pass rate over the seven tasks of each cell, or six where one reply was cut off at the reply cap (a rate of 0.67 or 0.33). Bold marks the best in each column.

| Model | Code light | Code heavy | Research light | Research heavy | Reasoning light | Reasoning heavy | Human light | Human heavy | Memory light | Memory heavy |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen3.5-0.8B | 0.29 | 0.33 | 0.43 | 0.00 | 0.29 | 0.00 | 0.71 | 0.57 | 0.71 | 0.57 |
| Lucy (1.7B) | 0.29 | 0.43 | 0.43 | 0.86 | 0.71 | 0.57 | 0.86 | 0.43 | 0.86 | 0.71 |
| Qwen3.5-2B | 0.14 | 0.57 | 0.86 | 0.57 | 0.71 | 0.67 | 0.86 | 0.43 | 0.57 | 0.57 |
| Ministral-3-3B | 0.43 | 0.57 | **1.00** | 0.71 | 0.57 | 0.67 | **1.00** | 0.43 | 0.71 | 0.57 |
| granite-4.1-3b | 0.43 | 0.29 | 0.86 | 0.71 | 0.86 | 0.57 | **1.00** | 0.29 | 0.71 | **0.86** |
| Qwen3.5-4B | **1.00** | **0.86** | 0.86 | **1.00** | **1.00** | 0.71 | 0.57 | 0.71 | **0.86** | 0.71 |
| Ministral-3-8B | 0.43 | 0.43 | 0.86 | 0.86 | 0.71 | **0.86** | **1.00** | **0.86** | 0.71 | 0.71 |
| granite-4.1-8b | 0.57 | 0.71 | **1.00** | **1.00** | **1.00** | 0.71 | **1.00** | 0.71 | **0.86** | 0.71 |
| Qwen3.5-9B | 0.57 | **0.86** | **1.00** | **1.00** | **1.00** | 0.57 | **1.00** | 0.71 | **0.86** | **0.86** |

Median seconds per task, heavy cells, for the models that pass most: Qwen3.5-4B 1.4 to 12.3, granite-4.1-8b 4.1 to 42.9, Qwen3.5-9B 4.1 to 58.4, Ministral-3-8B 4.0 to 28.4. The 8B and 9B files (5.0 to 5.4 GB) leave part of the model on the processor of this 6 GB card; the 4B file (2.6 GB) fits whole. These seconds are this laptop's, not the models'.

A few rows of the smaller models were cut off at the reply cap and are left out of their rates as errors (1 to 3 per arm). Single-turn task rows keep no reply text, so a wrong answer cannot be read again; from the search run on, the battery keeps the final reply of every search row.

## Searches

Measured 2026-12-12 on the same laptop and card, every model in its own llama-server as above, over the 14 search tasks after the grader and task fixes under Noise and limits. Pass rate over the seven tasks of each weight; turns and seconds are medians per task (a turn is one model reply, so two turns is one search and the answer); "no search" counts tasks the model answered without calling a tool at all.

| Model | Search light | Search heavy | Turns | Seconds light | Seconds heavy | No search (of 14) |
| --- | --- | --- | --- | --- | --- | --- |
| Qwen3.5-0.8B | 0.29 | 0.57 | 1 to 2 | 0.3 | 0.8 | 5 |
| Lucy (1.7B, built for search) | **1.00** | 0.71 | 2 | 0.7 | 1.1 | 1 |
| Qwen3.5-2B | **1.00** | 0.57 | 2 to 3 | 0.7 | 1.5 | 0 |
| Ministral-3-3B | **1.00** | 0.86 | 2 to 3 | 0.6 | 1.3 | 0 |
| granite-4.1-3b | 0.71 | 0.43 | 2 | 0.7 | 0.7 | 2 |
| Qwen3.5-4B | 0.71 | 0.86 | 2 | 1.4 | 3.9 | 3 |
| Ministral-3-8B | **1.00** | 0.86 | 2 | 2.9 | 5.9 | 0 |
| granite-4.1-8b | **1.00** | **1.00** | 2 | 3.9 | 8.7 | 0 |
| Qwen3.5-9B | 0.57 | 0.86 | 2 | 3.8 | 7.0 | 3 |

What the failed replies show (each was read):

- **Lucy searches every time and answers fast, but it is not ahead of the general models of its speed.** It passed all seven light searches in under a second, as did Qwen3.5-2B and Ministral-3-3B. On the heavy ones it passed five of seven against six for Ministral-3-3B: once it answered a two-hop question from memory without searching, once it guessed a birthplace the pages never gave. With seven tasks a cell, one task is the whole gap, so this run does not show Lucy better or worse than Ministral-3-3B at search; it does show it far better at search than at single-turn research (0.43 on the light cells there).
- **The larger Qwen models often skip the search.** Qwen3.5-4B and 9B answered three of the 14 tasks each from what they believed they knew, every time wrong (a tram fare of "2", a tower height of "175"), although the prompt says the places are fictional and only on the pages. Qwen3.5-0.8B did so five times. The Ministral and granite 8B models always searched.
- **Several wrong answers were right facts in the wrong form.** Qwen3.5-0.8B, Qwen3.5-2B and Qwen3.5-9B found the right figure five times between them and then dropped or misspelled the answer line ("YEARDS=67", "U=08:00", or the figure with no line at all). The grader reads only the line the task asks for, as a caller's code would.
- **Most heavy tasks took one search, not two.** The median model searched once and read no page in full: the fake search shows each page's first 160 characters, and on several heavy tasks that snippet already holds the second-hop fact. The heavy set therefore measures choosing between pages (a 2026 change over a 2024 page) more than following a chain, and a harder set would cut snippets shorter or bury the fact deeper in the page.

## Noise and limits

- **Seven tasks a cell.** One task is 0.14 of a rate. Two models that differ by one or two tasks in a cell are not ranked by it; the table shows tendencies across cells, not winners per cell.
- **One run each.** No arm was repeated, so the run-to-run spread is unknown. The coding bench saw a third of its tasks change result between two runs of the same setup (`docs/research/2026-11-local-coding-bench.md`, Noise).
- **One laptop.** Seconds depend on how much of each model fits this card. On the Tiiny or a larger card the order by speed would change.
- **Graders and tasks found wrong three times, all on the search set.** On the first search runs, Lucy answered "YEAR=<1948>", echoing the angle brackets of "Finish with exactly: YEAR=<year>", and was graded wrong; the grader now reads a value in angle brackets as the value. A Dutch task asked for "the height only" and its grader demanded a unit, so a bare "64" failed; it now takes the bare number. Two tasks asked for a price and an opening hour "now", between a 2024 page and a change from 2026, without saying what day it was, and eight of the nine arms gave the 2024 value; the search prompt now states the date. Every failed search reply was read to find these, and the search set was rerun from scratch after the fixes. The single-turn tasks use the same kind of template and ran before the fix, so a model that echoed the brackets there lost a task it had right; their replies were not kept, so how often cannot be counted.
- **Grading a model is not measured.** The battery measures sorting and doing a task, not judging another model's work.

## What would settle it next

Suggested by Claude:

- **The Tiiny's models and a cloud arm** on the same sets, in a window the owner picks, so the ranking covers the models Talk actually uses (the battery sizes it with `cost`; a cloud arm spends at most `--max-usd`).
- **d3.1-nano as the sorter backend**, if the owner accepts its runtime: it would run on the laptop's card behind the `sorter` setting the plan's chunk 4 describes, with the rules as the fallback when it times out.
- **Two more runs of the best three general models** before a ranking is applied, to see whether their gaps survive the noise.

## How to rerun

    engine/.venv/bin/python machine/bench/routing_battery.py run gguf/Qwen3.5-4B-Q4_K_M gguf/Lucy-Q4_K_M rules embed --out ~/.local/state/pronis/bench/routing-<name>
    machine/bench/d3_box.sh machine/bench/routing_cases.json ~/.local/state/pronis/bench/routing-<name> gpu
    engine/.venv/bin/python machine/bench/routing_battery.py fold ~/.local/state/pronis/bench/routing-<name>

The search results above come from a run with `--only tasks --cases <file>`, the file holding the 14 tasks with a `web` key, so that only the search tasks ran. The GGUF files are read from `PRONIS_ROUTING_GGUF_DIR` (default `~/.cache/pronis-routing/gguf`); the d3.1-nano model and its environment from `PRONIS_D3_HOME` (bench README, "A sorter that is no chat model").
