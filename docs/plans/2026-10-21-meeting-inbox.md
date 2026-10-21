# Meeting recordings, transcribed and drafted in the background

A recording made on the laptop should become a transcript and a meeting-note
draft on the home box without anyone starting it. The owner decided (2026-10-21):

- **Inbox:** `hai-os/.hai-shared/recordings/<hostname>/`, which already travels over
  Syncthing (`machine/sync/hai-os.stignore`). Each box writes only its own
  subfolder: the laptop (`omarchy`) drops audio into `recordings/omarchy/`.
- **Output:** the home box (`my-laptop`, the server) writes the transcript
  and the draft into `recordings/my-laptop/<recording name>/`, which syncs
  back, and copies the draft and the plain transcript into the sandbox office vault's
  `team/alexandre/meetings/`, which reaches his pod.
- **Drafting model:** hai-context on `:18701` as the `scheduler` principal, the local
  model only. Never ollama directly, never a cloud tier.
- **Code:** his whisperX fork (`~/Documents/GitHub/whisperX`, `scripts/meeting.sh` +
  `scripts/analyze_meeting.py`) does the work; hai-os only registers the job.

## Chunks

1. **whisperX: the inbox entrypoint.** `scripts/meeting_inbox.py`, run by the hai-os
   job runner as `<repo>/.venv/bin/python scripts/meeting_inbox.py` with no arguments
   (`background/runner.py` `_launch`). It scans every other box's
   `recordings/<host>/` for audio, skips a recording whose output folder already
   holds a finished draft, runs `meeting.sh` on the rest, writes outputs only under
   this box's own hostname, and never deletes or edits an inbox file (another box
   owns it). Paths come from env with defaults (`HAI_RECORDINGS`, the vault path), so
   tests point them at a temp dir.
   Done when a test over a temp inbox drives it end to end with the transcription and
   the model stubbed, and a second run does nothing.
2. **whisperX: hai-context as a backend.** `analyze_meeting.py --api openai` sends no
   `Authorization`; add a bearer read in-process from a token file named by env
   (`~/.config/hai/tokens/scheduler`), never on a command line. Done when the selftest
   pins the header and the existing two backends still pass.
3. **hai-os: register the job.** `[jobs.meeting-inbox]` in `background/jobs.toml`,
   `repo = "~/Documents/GitHub/whisperX"`, `trigger = "idle"`, gates `afk` and
   `battery` (whisper takes the CPU or GPU for an hour), `min_interval = "15m"`.
   Done when `background/` tests pass and the runner lists the job.
4. **Docs.** A how-to in whisperX (drop a file, where results appear, how to name
   speakers and re-run), one line in hai-os `PROGRESS.md`.

## Checked here, not on the home box

The home box may lack a whisperX checkout with its `.venv`, the `large-v3-turbo`
weights, and the Hugging Face token diarization needs. `git_sync` does not carry
whisperX. Whatever the home box needs ships as setup or is named to the owner.
