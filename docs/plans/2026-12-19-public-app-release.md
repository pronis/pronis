# The apps on GitHub Releases, usable without a friend's box (2026-12-19)

The owner asked (2026-12-19) for the phone app and the desktop app (Windows, Linux) to be downloadable from GitHub, and for the desktop app to work without a friend's box.

Today every installer is built on the owner's box with his door and model compiled in (`OPENJARVIS_GUEST_DOOR`, `OPENJARVIS_GUEST_MODEL`; `frontend/src-tauri/src/lib.rs`, `build_guest_profile`), the APK is signed with a debug keystore, and updates come only from the door's updates folder. Upstream OpenJarvis already ships what standalone needs: the desktop app runs Ollama as a sidecar and pulls a model sized to the machine's RAM, and `frontend/src/components/InferenceSourceSetup.tsx` lets a person pick local Ollama or an OpenAI-compatible server with a key. The guest build skips that picker because the door is baked in.

Owner decisions (2026-12-19): the desktop app offers three sources at first run (a friend's Pronis, a model on this computer, your own API key); the phone connects to any box, the door entered at first run, with no engine of its own; no Docker image; builds run in GitHub Actions only on a release tag or a manual dispatch.

## Chunks

1. **A friend's Pronis is a first-run choice.** A third card in `InferenceSourceSetup`: a door address, the model read from the door. A build without a baked door shows the picker; a build with one starts on it as today, so friends' installs upgrade unchanged. The phone app takes its door at first run instead of `VITE_API_URL` at build time when the build has none. Done: Rust tests of the source decision with and without a baked door, vitest of the card and of the phone's door entry, and a grep of the public bundle showing no door host.
2. **Public builds update from GitHub.** A build without a door reads `https://github.com/pronis/engine/releases/latest/download/latest.json` (Tauri updater) and `.../android.json` (phone), with the same size and SHA-256 check; door builds keep the door. Done: a test of the URL per build; the hash-mismatch test still refuses.
3. **Release workflow.** `.github/workflows/release.yml`, on `push: tags: ['app-v*']` and `workflow_dispatch` only, runs the existing build scripts and opens a draft release the owner publishes. The upstream workflows that would run on every push are removed or put on `workflow_dispatch`, since Actions are switched off on `pronis/engine` today and switching them on would start them all. Signing comes from repo secrets the owner adds. Done: a dispatch on a test tag yields AppImage, .deb, setup.exe and APK in a draft release; an ordinary push starts nothing.

## Constraints

- No door URL, tailnet name, home path or person's name in a public build or a tracked file.
- The owner's phone build (`VITE_OWNER_TALK`, `-owner` files) is never in a public release.
- `applicationId` and the Tauri `identifier` stay. The public APK is signed with a new release key: a friend who has the door's APK keeps updating from the door, and moving to the public one means uninstalling it first.

## Progress

- 2026-12-19: plan written; chunks 1-2 and 3 handed to two agents on separate branches.
- 2026-12-19: chunks 1-3 on engine branch `public-app-release` (workflow branch merged in). The review after the agents found and fixed three defects: the phone could not read GitHub's manifest (no CORS on release files; the shell reads it now), its installer refused every GitHub APK URL, and leaving a friend's door kept web search, speech and pages pointed at it. The Android crate's Tauri 2.12 against npm 2.13 also stopped every APK build on origin/main; fixed. Verified: vitest 714 passed, cargo test 106 passed, a public APK built with no door, its bundle naming no door host. Not run: the workflow itself (Actions are off on pronis/engine), the Windows installer, the app on a device. README, docs and the org profile on pronis `front-door` and `.github` `start-here`.

## Later: Windows code signing

The owner decided on 2026-12-19 to ship 1.0.0 unsigned (SmartScreen warns; the release notes say how to get past it) and to apply to SignPath Foundation much later. Starting point: upstream OpenJarvis's unmerged branch `elliot/windows-signpath-signing` (a Tauri `signCommand` hook submitting each file to SignPath from the release workflow); its Windows-only signature check needs another tool here, since our Windows build runs on Linux. The Foundation names itself as publisher, requires MFA, a code-signing policy page and an attribution line, and reviews a test signing before issuing the certificate.

## Before 1.0.0 is published (owner, 2026-12-19 evening)

- **The local model must work with nothing else installed.** Today "a model on this computer" needs Ollama installed separately, which Windows users cannot be asked to do. Upstream OpenJarvis bundles the Ollama binary as a Tauri `externalBin` sidecar on every desktop target (`frontend/src-tauri/scripts/download-ollama.sh`, upstream `.github/workflows/desktop.yml` "Download Ollama sidecar"); our `release.yml` and `scripts/{windows,linux}/build-installer.sh` skip that step. To do: measure what each target needs (Windows x64: `ollama.exe` alone, or also its `lib/ollama` runner DLLs, as upstream already stages for ARM64; size with and without the GPU libraries), add the download to both build scripts, make `resolve_bin` prefer the bundled binary on every target (today only Windows ARM64), and prove it on the release build: Linux AppImage with no system Ollama answers a chat; Windows untestable here (named). Then rewrite the notes' "quickest start" without the Ollama step. Weighed: bundling llama.cpp's `llama-server` instead; Ollama is kept because the engine, the model table sized by RAM and the pull code already use it.
- **One announcement, later.** The release and the browser door (pronis/pronis#89) are announced together, mentioning every pronis org member and every pending invitee by GitHub login. Where it is posted and its exact text go to the owner for approval first; no login goes in a tracked file.
