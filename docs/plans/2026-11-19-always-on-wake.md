# Always-on wake word, pinned to a non-Bluetooth microphone

2026-11-19. Owner's ask: "hey jarvis" works whether or not the cockpit is open, and it never records from a Bluetooth headset.

## Why

Today the spotter runs in the cockpit page (`hai-surface/cockpit/wake/wake.js`, armed by `syncWake()` in `cockpit/microphone.js` only while the page is visible). Two faults follow:

1. Hide the cockpit and the wake word stops.
2. The page's `getUserMedia` takes the default source. With a Bluetooth headset connected, that is the headset's mic, and WirePlumber's `bluetooth.autoswitch-to-headset-profile` switches the headset from A2DP to HFP. The A2DP sink disappears and a browser playing video through it pauses (seen 2026-11-19 on omarchy with Fairbuds XL and Brave).

WirePlumber's `autoswitch-bluetooth-profile.lua` switches only when a capture stream is linked to a `bluez5.loopback` source. A stream pinned to a non-Bluetooth source never triggers it, on any device, and calls keep their autoswitch. A page cannot reliably pin its source under PipeWire; `parec --device=<node.name>` can.

## Decisions taken with the owner

- The spotter becomes a hai-voice background service, `hai-wake.service`, in `hai.target`. The in-page spotter is removed so the two never both fire.
- After the phrase, the service records until the quiet the owner picked (`wake.set`), and the utterance goes to hai-surface as **one** voice turn. The reply lands in Talk and the avatar window speaks it, minimised orb included.
- The source is the first non-Bluetooth microphone; a per-box override, `HAI_WAKE_ARGS=--source <node.name>` in `~/.config/hai/wake.env`, names an exact device. Later: let the owner choose other devices, Bluetooth included, knowingly. Not built now.

## Chunks

Each chunk ends verified before the next starts.

### 1. hai-voice: choose the source

- Files: `hai-voice/src/hai_voice/devices.py`, `hai-voice/tests/test_devices.py`, a fixture copied from real `pactl -f json list sources` output on omarchy.
- `pick_source(sources, override)` — pure. Skips monitors and anything with `device.api == "bluez5"`; prefers the override when present, else an internal/ALSA input, else any remaining input; `None` when none is left (the service then logs and waits, never falls back to Bluetooth).
- `record_command(..., device=None)` adds `--device=<name>`.
- Done: tests on the fixture (headset present, override present, only a headset present), gate green.

### 2. hai-surface: a spoken turn the gateway starts itself

- Files: `hai-surface/src/hai_surface/handlers/speech.py`, `handlers/chat.py` if the turn start is shared, tests beside the existing voice tests, `docs` for the frame.
- `{"type": "voice", "end": true, "ask": true}` transcribes as today, then starts the turn from `gw.state.messages` plus the transcript, so a client with no page history can ask. Empty transcript: no turn.
- Broadcasts `wake.listening` / `wake.done` customs so open pages and the orb show "Listening…".
- Check first: which principal the service uses (cockpit token, owner) and that the window speaks a reply to a turn no page started.
- Done: test that an `ask` end with a stub transcript starts exactly one turn on the server-side history; an empty one starts none.

### 3. hai-voice: the wake daemon

- Files: `hai-voice/src/hai_voice/wake_service.py` (new), `__main__.py` (`--wake-service`), tests driven by frame lists, README section.
- Loop: `parec` on the chosen source → `SherpaWakeWord`; on a hit, open the gateway socket, stream `voice` chunks until Silero hears the picked quiet, send `end` + `ask`. Quiet seconds come from the gateway's settings file (`model.json`, written atomically by `wake.set`); 0 disarms the spotter and closes `parec`.
- The mic is held only by this process; the gateway is reached over its socket, never imported.
- Done: frame-list tests (phrase then speech then quiet sends chunks + one end; no phrase sends nothing; quiet 0 opens no recorder); a WAV run against a stub gateway.

### 4. hai-surface: retire the in-page spotter

- Files: `cockpit/microphone.js`, `cockpit/wake/` (spotter load removed; the quiet control stays and drives the service), `avatar/link.js` (listening state), docs.
- Done: cockpit selftest; the "hey jarvis" control still sends `wake.set`; no `getUserMedia` on page load.

### 5. hai-os: the unit and the decision

- Files: `machine/boot/units/hai-wake.service`, `hai.target` wiring, installer, `DECISIONS.md` (new D entry), `docs/` voice page.
- The unit runs hai-voice's `.venv-live` (needs `sentencepiece`: missing on omarchy 2026-11-19, `uv sync --group live --group stt`).
- Done: unit starts, `pactl list source-outputs` shows `parec` on `alsa_input…`, never `bluez_input…`.

### 6. Live check with the owner

Video playing in Brave through the Fairbuds; cockpit closed; say "hey jarvis, what time is it". Pass: the headset stays `a2dp-sink` throughout (`pactl list cards`), the video never pauses, the orb answers, the turn is in Talk.

## Out of scope, named

- The box's own voice triggering the spotter through the speakers: covered since hai-voice fb5803d, which records the mic through WebRTC echo cancellation and noise suppression (the raw mic was too noisy for the spotter, 2026-11-19).
- A device picker in the cockpit.
