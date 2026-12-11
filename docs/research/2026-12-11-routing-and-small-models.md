# Routing models, an 8B rung, a small vision model, and OpenRouter auto: candidates for the "best" battery

Researched 2026-12-11 for `docs/plans/2026-12-11-best-model-routing.md` (chunk 1) and D.200. Nothing was installed or run. Facts come from model cards, licence files, papers and OpenRouter's docs, fetched today; where only a search snippet or a secondary page was available it says so. Proposals are labelled "suggested by Claude". GGUF sizes come from the Hugging Face file listings read today.

## Short answers

- The owner's "jev" is almost certainly **Jev, TypeSafe's hosted "decision model"** on OpenRouter (also the engine behind `typesafe/jev-router`). It is proprietary, with no published weights, so it cannot run on the fleet. I found **no Thinking Machines routing model**; their only open release I found, Inkling-Small, is a 276B generative model. See question 1.
- **The open counterpart of Jev is vLLM Semantic Router's d3 family** (Apache-2.0, weights on Hugging Face under `vllm-sr`): non-generative decision models that answer choice, yes/no and score questions with a probability per option, like Jev; `d3` (26B) is first on the Jev Decision Index text board. `d3.1-nano` (2.2B, Qwen3.5-2B base, reads images) scores 62.96 on the public suite and is the sorter candidate (added after the owner's question, 2026-12-11).
- **Arch-Router-1.5B is not usable under its current licence**: the licence requires a separate commercial licence for commercial use (quoted below). Whether Pronis use is "commercial" is the owner's call.
- **NVIDIA's classifier is the only candidate that emits exactly "task kind plus complexity"**, but it is English-only, 512 tokens, and needs torch and a GPU, so it cannot run in the engine as it stands.
- **OpenRouter's `openrouter/auto` is now OpenRouter's own engine** (docs no longer say NotDiamond), has no extra fee, filters its pool by ZDR first, and tells you the chosen model in the response `model` field.
- The 8B rung has three solid, Apache-2.0 candidates with GGUFs. For vision, Qwen3.5-9B and Gemma 4 E4B both take images; Qwen3-VL-4B is the small one.

## 1. Routing and sorting models

Search log (the "jev / thinkingmachines" lead): web searches "Thinking Machines Lab router model OR jev model routing small classifier", "TypeSafe Jev decision model OpenRouter router announcement Thinking Machines", "thinkingmachines.ai Inkling-Small open weights model". Then OpenRouter's Jev docs and blog, and the Hugging Face post for Inkling. Result: Jev and Thinking Machines are unrelated in every source read. Neither the [Jev blog post](https://openrouter.ai/blog/insights/what-is-jev/) nor the [Jev docs](https://openrouter.ai/docs/guides/community/jev) mention Thinking Machines. The owner may have conflated two names; **to check with him**.

| Candidate | What it does | Size / runtime | Licence | Source | Fit for Pronis (suggested by Claude) |
| --- | --- | --- | --- | --- | --- |
| Katanemo Arch-Router-1.5B | Generative router: you pass `<routes>` as JSON name+description and the conversation; it answers `{"route": "name"}` or `other`. Routes are free text, so the five kinds fit; "light/heavy" would be two more route sets or a second call. Paper: 93.17% routing accuracy vs 89.74% GPT-4o on the authors' benchmark; 51 ms on an L40S. | Qwen2.5-1.5B-Instruct finetune. Official GGUF repo `katanemo/Arch-Router-1.5B.gguf`: Q4_K_M 986 MB, Q6_K 1.27 GB. llama-server works. | Katanemo Community Licence (2026-04-02): "If you use, reproduce, modify, distribute, and create derivative works from the Katanemo Materials for commercial purposes, you must obtain a separate commercial license from DigitalOcean". Also "Built with DigitalOcean" attribution on redistribution. | [card](https://huggingface.co/katanemo/Arch-Router-1.5B), [LICENSE](https://huggingface.co/katanemo/Arch-Router-1.5B/raw/main/LICENSE), [GGUF](https://huggingface.co/katanemo/Arch-Router-1.5B.gguf), [paper](https://arxiv.org/html/2506.16655) | Could run on the laptop in well under a second. The licence blocks Ingram or friend-shared use unless DigitalOcean grants one; for the owner's private fleet it is arguably non-commercial, which is his judgement. Paper's own limit: overlapping route descriptions route arbitrarily, and errors cluster on turn one. |
| NVIDIA prompt-task-and-complexity-classifier | One forward pass, many heads. 11 task labels (Open QA, Closed QA, Summarization, Text Generation, Code Generation, Chatbot, Classification, Rewrite, Brainstorming, Extraction, Other) and scores 0-1 for creativity, reasoning, constraints, domain knowledge, contextual knowledge, plus few-shot count, combined as 0.35 creativity + 0.25 reasoning + 0.15 constraints + 0.15 domain + 0.05 contextual + 0.05 few-shot. | DeBERTa-v3-base, 0.2B, F32 safetensors. Python 3.10, NeMo Curator, NVIDIA GPU compute 7.0+, CUDA 12. 512-token input, English. | NVIDIA Open Model License; card: "ready for commercial use". Last modified 2025-09-22. | [card](https://huggingface.co/nvidia/prompt-task-and-complexity-classifier) | Labels do not match our five kinds (no memory, no research); a mapping table plus a "complexity" threshold could stand in for light/heavy. Needs torch plus CUDA, which the engine does not have; could run only as a side service or be exported to ONNX/GGUF (not published; to check). English-only is a problem for EN/FR/NL turns. Probably a comparison baseline, not a deployment. |
| RouteLLM (LMSYS) | Routes between exactly two models (strong/weak) by a learned win-probability: `mf` matrix factorisation (recommended), `sw_ranking` weighted Elo, `bert`, `causal_llm`, `random`. Claims up to 85% cost cut at 95% of GPT-4 on MT Bench (authors' benchmark). | `mf`/`sw_ranking` need OpenAI embeddings (an `OPENAI_API_KEY`); LiteLLM for calls. Torch need not stated on the README. | Apache-2.0 | [repo](https://github.com/lm-sys/RouteLLM) | Answers "is this hard", not "which kind". Could supply the heavy/light bit only; needs retraining on our pairs. Low priority. |
| NotDiamond (open pieces) | `notdiamond-0001`: a GPT-3.5 vs GPT-4 classifier, Apache-2.0, old. RoRF: random-forest routers on jina-embeddings-v3 or voyage embeddings, training framework included. | RoRF: sklearn-style, embedding model needed (jina-v3 is open). | notdiamond-0001 Apache-2.0 per its card; RoRF licence not found in my read, check the repo. | [0001 card](https://huggingface.co/notdiamond/notdiamond-0001), [RoRF](https://github.com/Not-Diamond/RoRF/) | Pattern is the useful part (embeddings plus a small trained head); same as the kNN idea below. Not a ready sorter. |
| Jev (TypeSafe), hosted | Non-generative "decision model": you send `state` and typed questions (Choice, Noul yes/no, Score); it returns calibrated probabilities, not text. Fits "pick one of five kinds" and "heavy? yes/no" directly. | Hosted only via OpenRouter: `typesafe/jev-1.14`, 262,144 context, input tokens billed, output free. "There are no published weights and no paper." | Proprietary hosted service; no licence text published in the pages read. | [docs](https://openrouter.ai/docs/guides/community/jev), [blog](https://openrouter.ai/blog/insights/what-is-jev/) | Could be a quality ceiling arm in the battery (sorter accuracy per kind), never the shipped sorter: it sends the prompt to a third party (conflicts with D.129, privacy mode), and it adds a network hop. Its ZDR status is not stated in these pages; to check on the model page. |
| Jev Router `typesafe/jev-router` | Router built on Jev: picks a model and reasoning effort; `cost_tier`, `models`/`allowed_models`, `excluded_models`. | Hosted, global data region only. | See above. | [router docs](https://openrouter.ai/docs/guides/routing/routers/jev-router) | Second OpenRouter arm next to auto (see question 4). |
| vLLM Semantic Router d3 (Decision 3.0) | Non-generative decision models: give a `state` (text or JSON, images, videos) and typed questions (choice, yes/no, score); one call returns a probability for every option, no text. Fits "one of five kinds" plus "heavy? yes/no" as two questions of one call. Jev Decision Index 0.3.2 text board: d3 66.3 (first), d3-flash 55.8, d3-mini 52.6, d3-nano 38.9, d3-lite 32.3, d3-edge 20.2; d3.1-nano public suite 62.96 (official board pending). | d3-edge 0.59B and d3-lite 0.85B (Qwen3.5-0.8B base), d3-nano and d3.1-nano 2.21B (Qwen3.5-2B), d3-mini 4.54B, d3-flash 8.39B, d3 26.09B. `transformers` + torch with `trust_remote_code`; no GGUF, so not llama-server. Vendor latency for d3.1-nano: p50 462 ms on an MI300X on Decision Index requests (many questions, long inputs); d3-nano 13.4 ms median on one text request on an MI325X. | Apache-2.0 (each card) | [collection](https://huggingface.co/collections/vllm-sr/decision-30), [d3](https://huggingface.co/vllm-sr/d3), [d3.1-nano](https://huggingface.co/vllm-sr/d3.1-nano), [repo](https://github.com/vllm-project/semantic-router) | The shipped-sorter candidate: open licence, multilingual base, image input. Runs as its own small service with torch (2.2B in bf16 is about 4.4 GB: fits the laptop's 6 GB card or runs on CPU), never inside the engine's venv. Speed on the laptop and French/Dutch accuracy unmeasured: the battery decides. |
| Embedding nearest-neighbour | No generation: embed the turn, compare to labelled examples, take the majority label of the k nearest. We already run nomic-embed-text on llama-server. | stdlib only (cosine over a few hundred stored vectors). | n/a | [Li 2025](https://arxiv.org/html/2505.12601v1), [Routing Plateau](https://arxiv.org/pdf/2606.07587), [RouterBench](https://arxiv.org/pdf/2403.12031) | Best fit to the runtime limits. Evidence: kNN matches or beats learned routers (Li 2025); a later paper finds the top 15 routers within 0.23 pp on RouterBench and kNN at 0.768 concordance vs 0.762-0.772. Caveat: those are model-choice benchmarks, not kind-labelling; our own labelled set decides. |

Thinking Machines' [Inkling / Inkling-Small](https://huggingface.co/blog/thinkingmachines-inkling) (975B/41B and 276B/12B active, generative MoE): not routers; the only "routing" in the post is MoE expert routing. Not a candidate.

## 2. An 8B-class generalist rung

| Candidate | What it does | Size / runtime | Licence | Source | Fit for Pronis (suggested by Claude) |
| --- | --- | --- | --- | --- | --- |
| IBM Granite 4.1 8B (2026-04-29) | Dense, tool calling in OpenAI function schema. Card: IFEval avg 87.06, BFCL v3 68.27. | 131,072 context. GGUF (official): Q4_K_M 5.35 GB, Q5_K_M 6.25 GB, Q8_0 9.35 GB. | Apache 2.0 | [card](https://huggingface.co/ibm-granite/granite-4.1-8b), [GGUF](https://huggingface.co/ibm-granite/granite-4.1-8b-GGUF) | Could suit tool-heavy light turns; Q4_K_M leaves little room for KV on 6 GB, so likely Tiiny, or partial offload on the laptop (to check). |
| Qwen3.5-9B | Hybrid thinking (on by default), vision encoder. Card: BFCL-V4 66.1, IFEval 91.5, TAU2-Bench 79.1. | 262,144 native context. GGUF (unsloth): Q4_K_M 5.68 GB, UD-Q4_K_XL 5.97 GB, mmproj 0.92 GB. | Apache-2.0 | [card](https://huggingface.co/Qwen/Qwen3.5-9B), [GGUF](https://huggingface.co/unsloth/Qwen3.5-9B-GGUF) | Strongest published numbers here, same family as the fleet's Qwen3.x, and doubles as the vision model. Thinking default means a turn must set non-thinking for light work (to check in llama-server). |
| Ministral 3 8B Instruct 2512 | 8.4B LM + 0.4B vision encoder; "native function calling and JSON outputting". Card: Arena Hard 0.509, WildBench 66.8; no tool benchmark on the card. | 256k context. GGUF (official): Q4_K_M 5.2 GB, Q5_K_M 6.06 GB. | Apache 2.0 | [card](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512), [GGUF](https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512-GGUF) | Fast non-reasoning default and good French is plausible but unverified here; no published tool number, so the battery's own tool eval decides. |
| Gemma 4 E4B (runner-up) | 4.5B effective / 8B with embeddings, native function calling, text+image+audio in. Card: Tau2 42.2, MMLU Pro 69.4, MMMU Pro 52.6. | 128K context. Official QAT GGUF: Q4_0 5.15 GB + mmproj 0.99 GB. | Apache 2.0 | [card](https://huggingface.co/google/gemma-4-E4B-it), [GGUF](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf) | Tau2 42.2 sits far under Qwen3.5-9B's TAU2 79.1, but the harnesses may differ; do not compare directly. Better as a vision candidate. |

Not found: a Qwen3.8 8B (the Qwen3.8 repos I saw are 27B and "Flash Next"). Numbers above are the vendors' own; they use different benchmark versions (BFCL v3 vs v4), so the battery's own tool eval decides, not this table.

## 3. A small vision-language model

| Candidate | What it does | Size / runtime | Licence | Source | Fit for Pronis (suggested by Claude) |
| --- | --- | --- | --- | --- | --- |
| Qwen3.5-9B | Text and image in one model. | Q4_K_M 5.68 GB + mmproj 0.92 GB. | Apache-2.0 | [card](https://huggingface.co/Qwen/Qwen3.5-9B) | Could fold the 8B rung and image-in into one model on the Tiiny; too big for 6 GB with its projector. |
| Qwen3-VL-4B-Instruct | Vision-language, 256K context expandable to 1M. Card gives its benchmarks as chart images only; no numbers read. | Official GGUF: Q4_K_M 2.5 GB, Q8_0 4.28 GB, mmproj Q8_0 0.45 GB. | Apache-2.0 | [card](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct), [GGUF](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF) | The one that fits the 6 GB card with room for context; could serve "image in" turns locally. |
| Gemma 4 E4B | Text, image, audio in. MMMU Pro 52.6, MATH-Vision 59.5, OmniDocBench 0.181 (lower is better). | Q4_0 5.15 GB + mmproj 0.99 GB. | Apache 2.0 | [card](https://huggingface.co/google/gemma-4-E4B-it) | Only candidate with published vision numbers on its card; tight on 6 GB, comfortable on the Tiiny. |

Whether llama-server loads each mmproj is untested here; vendor GGUF repos ship them, which is the only evidence.

## 4. OpenRouter's auto router

| Item | What the docs say | Source |
| --- | --- | --- |
| How it chooses | "Picks a model and a reasoning effort for each request." Steps: narrow the pool (guardrails, ZDR, capabilities, provider restrictions, BYOK, allow/exclude lists); "a fast decision model rates the request on eleven aspects in one call"; a policy weighs that against live prices, cache status and benchmark performance within the cost tier; later turns avoid switches that rebuild the prompt cache. The current page does not mention NotDiamond. A search snippet of an older docs version said "Auto (openrouter/auto) — powered by NotDiamond ... Deprecated"; the current routers page says Auto is "OpenRouter's routing engine". So NotDiamond is the older generation (snippet only, not re-read). | [auto-router](https://openrouter.ai/docs/guides/routing/routers/auto-router.md), [routers](https://openrouter.ai/docs/guides/routing/routers), [auto-model-selection](https://openrouter.ai/docs/guides/routing/auto-model-selection) |
| Family | `openrouter/auto` (general), `openrouter/auto-code` (coding agents), `openrouter/auto-beta` (experimental channel, plugin id `auto-beta-router`), plus `pareto-code`, `fusion`, `free`, `nvidia/switchyard`, `typesafe/jev-router`. | routers page |
| Restricting | Plugin `{"id": "auto-router", "allowed_models": [...], "excluded_models": [...], "cost_tier": "low"/"medium"/"high"}`. Patterns are wildcards (`anthropic/*`), case-sensitive; `allowed_models` is "a hard restriction"; exclusions apply after the allow list; `xhigh`/`max` route as `high`. `cost_quality_tradeoff` and `pin_model` are the previous generation. Settings under the wrong plugin id are "accepted but silently ignored". Saved defaults exist on the Routing page. | auto-router |
| ZDR | The pool is narrowed by "zero data retention" before choosing; after that, "provider health, latency, price, and your provider preferences still apply". The ZDR page does not mention routers and gives no ZDR-specific error. If nothing remains eligible: 404 naming the fields to change. So expect: picks only from ZDR-capable endpoints, and 404 if the allow list has none. Not tested. Setting `provider.zdr: true` on the request is an OR with the account setting. | auto-router, [ZDR](https://openrouter.ai/docs/guides/features/zdr) |
| Pricing | "There is no additional fee for using the Auto Router." Standard rate of the selected model. | auto-router |
| Which model answered | Response `model` is the model used. Send header `X-OpenRouter-Metadata: enabled` to get `openrouter_metadata.pipeline` with `resolved_models`, `candidates` (estimated cost, not billed), `reason`. | auto-router, [Jev router](https://openrouter.ai/docs/guides/routing/routers/jev-router) |
| Limits | Needs `messages`/`input`; global data region only; cannot be combined with another router model. | auto-router |
| Quality evidence | OpenRouter's own [router benchmarks](https://openrouter.ai/benchmarks/routers) (last run 2026-12-03): Auto Code 74.3% on Deep SWE at $1.98 per task; Auto (Medium) 53.1% on Tau3 Banking. These are big agentic tasks, vendor-run; I found **no published evaluation on small chat tasks**, and nothing independent. Our battery would be the first. | benchmarks page |

## Shortlist for the battery (suggested by Claude)

**Sorter arms**
1. Rules in code (already planned).
2. nomic embedding kNN over labelled turns: runtime-compatible, best evidence.
3. vLLM Semantic Router `d3.1-nano` (Apache-2.0): the candidate to ship if it beats kNN; needs a torch side service on the laptop, which the battery's arm list gains with that service (chunk 4). `d3-lite` as the smaller comparison.
4. Arch-Router-1.5B Q4_K_M: only as a measurement arm, superseded by d3 for shipping (licence).
5. NVIDIA classifier: baseline run once on a GPU box with the label mapping; not deployable in the engine as is.
6. Jev (`typesafe/jev-1.14`): ceiling arm through OpenRouter on synthetic turns only (no owner talks); check ZDR on its model page first.
Skip: RouteLLM (two-model, needs OpenAI embeddings), NotDiamond-0001 (obsolete).

**8B rung**: Qwen3.5-9B Q4_K_M, Granite 4.1 8B Q4_K_M, Ministral 3 8B Instruct Q4_K_M (run non-thinking for Qwen).

**Where they run** (owner, 2026-12-11): models above 4B on the Tiiny, smaller ones on the laptop; the sorter always on the laptop, whatever its size, because the Tiiny's single cache slot would evict the chat it sorts for.

**Vision**: Qwen3-VL-4B-Instruct Q4_K_M (laptop), Gemma 4 E4B QAT Q4_0 (Tiiny, laptop tight), Qwen3.5-9B (reuse of the rung).

**OpenRouter auto requests to test** (set `PRONIS_CLOUD_ALLOW_AUTO=1` for the run only):
```json
{
  "model": "openrouter/auto",
  "messages": [{"role": "user", "content": "..."}],
  "plugins": [{
    "id": "auto-router",
    "allowed_models": ["deepseek/*", "z-ai/glm-*", "qwen/qwen3.8-27b", "google/gemma-4-31b*"],
    "cost_tier": "low"
  }],
  "provider": {"zdr": true}
}
```
with header `X-OpenRouter-Metadata: enabled`. Repeat for `cost_tier` `medium` and `high`, for an unrestricted request (does it refuse or pick only ZDR models?), for an `allowed_models` list with a non-ZDR model only (expected 404), and once on `openrouter/auto-code` for code turns. Record `model`, `usage.cost` and `openrouter_metadata.pipeline[].reason`. The allowed-model slugs above are placeholders; confirm real slugs from the model list. The `auto-router` plugin id is correct for `openrouter/auto`; `auto-beta-router` only for `auto-beta`.

## Unverified

- Whether Pronis use counts as "commercial" under the Katanemo licence.
- Torch-free export of the NVIDIA classifier; d3.1-nano's speed on the laptop card and its accuracy in French and Dutch.
- llama-server loading of each mmproj; 6 GB-card fit of 8B Q4 with usable context.
- Auto's exact ZDR failure mode; Jev's ZDR status.
- Which of Jev or Thinking Machines the owner meant: he asked for an open counterpart, which is d3.
