# Our doctor calls the engine's doctor

Agreed with the owner on 2026-12-25. Pronis's doctor (`machine/doctor`) checks the parts of the composition: units, ports, tokens, addons, the vault. The engine's doctor (`jarvis doctor`, upstream OpenJarvis) checks the engine itself: its config, model engines, optional packages, speech, plugins. Instead of growing our own checks of engine internals, our doctor runs theirs and shows its rows beside its own. A check about the engine goes in `jarvis doctor`, where every OpenJarvis user gets it; ours keeps only what exists because of Pronis.

## Why theirs cannot be called as it is

Run on the owner's box on 2026-12-25 (`jarvis doctor --json`, 11.3 s), it gave 30 rows, 15 of them warnings, most wrong for a box behind the door:

- `Engine: llamacpp Unreachable`: the door on :18701 wants a bearer and the probe sends none.
- `Default model: any-local not found`: follows from the probe above; the door lists the model.
- `Plugin modules 0/4 loaded`: run without the gateway unit's `PYTHONPATH`.
- Ten engines the config never names (Apple, AMD, exo, vLLM...) each read `warn Unreachable`.
- `Speech backend` runs the real Whisper check (a child process loads the model and decodes a second of silence, engine a9735417): about 10 s and a GPU wake-up, too heavy for a doctor that runs on every `pronis status` and every `system_status` ask (D.108).

Our doctor runs in about 2 s, and `--recheck` never asks parts that were up because some probes wake the card. Whatever it calls has to stay quick.

## Chunk 1: `jarvis doctor` is correct behind a door, and quick by default (engine)

Files: `engine/src/openjarvis/cli/doctor_cmd.py`, `engine/tests/cli/test_doctor_cmd.py`, the engine's CLI docs.

- The llamacpp probe (and the default-model lookup through it) sends `LLAMACPP_API_KEY` as a bearer when set, as the engine's own llamacpp client does.
- An engine the config does not select or configure is `info` ("not configured"), not `warn`; only the selected engine being unreachable warns.
- `--deep` runs the heavy checks: today the speech backend's `verify()`. Without it, the speech row says what is configured and known without loading anything (installed, backend, device once checked).
- `--json` keeps its row shape (`name`, `status`, `message`, `details`).

Done when: on the owner's box, `jarvis doctor --json` under the gateway unit's environment shows no warning that is false for that box, in under 3 s; each change has a unit test that fails before it; the engine gate passes.

## Chunk 2: our doctor shows the engine's rows (pronis)

Files: `machine/doctor/doctor.py`, `machine/doctor/test_doctor.py`, `machine/doctor/README.md`, the doctor's `?` page.

- One part kind that runs `engine/.venv/bin/jarvis doctor --json` with the gateway unit's environment and `LLAMACPP_API_KEY` (the doctor's own token, read in-process, passed in the environment, never on a command line or in the JSON twin), with a timeout. The gateway's anneal command is left out of it: a plugin import would start a second server on the live store.
- Each of its rows becomes one of ours, named `engine: <name>`: `ok` is up, `warn` (advice) is the amber `missing`, `error` and `fail` are impaired, `info` rows are left out (they stay in `jarvis doctor`). A failed run or a timeout is one impaired row with the verbatim error; an engine older than this doctor is one amber row and is not run.
- `--recheck` reruns it only when an engine row was red.

As built (2026-12-25): the first version mapped `warn` to impaired; the cockpit's dot turns any impaired row red and shows every `missing` row as an amber chip, so it was changed before review. The review found the engine's doctor imported every plugin, which started a second anneal server on the live store; the engine's quick doctor now only finds them (`--deep` imports them), and the cockpit names the engine's advice "advice" (pronis/surface#73).

Done when: our doctor prints the engine rows on the owner's box with none red that is fine; a test drives the part against a recorded `jarvis doctor --json` output copied from a real run; our doctor stays under 5 s; the README and the `?` page (`docs/surface.md`, `docs/how-to/find-out-what-is-broken.md`) say where engine checks now come from.

## Not in this plan

- The engine's speech going to the door's GPU worker: landed as pronis 92c5b5fa (the `speech` key).
- Loading models in `--deep` (llama-server, the embedder): a later addition, once `--deep` exists.
