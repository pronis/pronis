# Meeting recordings, transcribed and drafted in the background

A recording made on the laptop should become a transcript and a meeting-note draft on the home box without anyone starting it. The owner decided (2026-10-21):

- **Inbox:** `hai-os/.hai-shared/recordings/<hostname>/`, which already travels over Syncthing (`machine/sync/hai-os.stignore`). Each box writes only its own subfolder: the laptop (`omarchy`) drops audio into `recordings/omarchy/`.
- **Output:** the home box (`my-laptop`, the server) writes the transcript and the draft into `recordings/my-laptop/<recording name>/`, which syncs back, and copies the draft and the plain transcript into the sandbox office vault's `team/alexandre/meetings/`, which reaches his pod.
- **Drafting model:** hai-context on `:18701` as the `scheduler` principal, the local model only. Never ollama directly, never a cloud tier.
- **Code:** his whisperX fork (`~/Documents/GitHub/whisperX`, `scripts/meeting.sh` + `scripts/analyze_meeting.py`) does the work; hai-os only registers the job.

**Revised 2026-10-28:** the inbox is a folder the owner names per machine (`MEETINGS_INBOX` under `[jobs.meeting-inbox.env]` in `jobs.local.toml`, the runner's new `env` table), on this box the team vault's `projects/meetings/`, which the Solid pod syncs. The draft and transcript are written into that folder beside the recording, and the audio moves to `recordings/<this host>/<name>/` with the whisperX files, which is the archive. The per-host drop folders and the `team/alexandre/meetings/` copy are gone. Unset on a box, the job does nothing, so two boxes sharing the folder never both take a recording. When the team's note for that day (`M-DD-YY.md`) already exists, the model merges the draft into it after reading it; plain code keeps the merge only when every line of the note survives in order and the note did not change meanwhile, and archives the note as it was. Otherwise the draft goes beside it. **Revised 2026-11-09:** plain code now keeps the team's note first, untouched, and puts the model's notes under it; the model reads the note, the photos it embeds (shrunk to 1536 px, each read in its own request: two images in one request stopped the Tiiny's 35B twice) and the draft, and writes notes that work them together. On this laptop the job drafts on the Tiiny's Qwen3.6-35B-A3B with no cloud purpose (`LLM_MODEL`, `LLM_ESCALATE` in `jobs.local.toml`).

## Chunks

1. **whisperX: the inbox entrypoint.** `scripts/meeting_inbox.py`, run by the hai-os job runner as `<repo>/.venv/bin/python scripts/meeting_inbox.py` with no arguments (`background/runner.py` `_launch`). It scans every other box's `recordings/<host>/` for audio, skips a recording whose output folder already holds a finished draft, runs `meeting.sh` on the rest, writes outputs only under this box's own hostname, and never deletes or edits an inbox file (another box owns it). Paths come from env with defaults (`HAI_RECORDINGS`, the vault path), so tests point them at a temp dir. Done when a test over a temp inbox drives it end to end with the transcription and the model stubbed, and a second run does nothing.
2. **whisperX: hai-context as a backend.** `analyze_meeting.py --api openai` sends no `Authorization`; add a bearer read in-process from a token file named by env (`~/.config/hai/tokens/scheduler`), never on a command line. Done when the selftest pins the header and the existing two backends still pass.
3. **hai-os: register the job.** `[jobs.meeting-inbox]` in `background/jobs.toml`, `repo = "~/Documents/GitHub/whisperX"`, `trigger = "idle"`, gates `afk` and `battery` (whisper takes the CPU or GPU for an hour), `min_interval = "15m"`. Done when `background/` tests pass and the runner lists the job.
4. **Docs.** A how-to in whisperX (drop a file, where results appear, how to name speakers and re-run), one line in hai-os `PROGRESS.md`.

## Checked here, not on the home box

The home box may lack a whisperX checkout with its `.venv`, the `large-v3-turbo` weights, and the Hugging Face token diarization needs. `git_sync` does not carry whisperX. Whatever the home box needs ships as setup or is named to the owner.
