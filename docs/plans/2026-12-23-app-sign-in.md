# The app signs in through the friend's website

Owner, 2026-12-23. Decision D.212. Branch `app-sign-in` here, in `context`, `surface` and `engine`. Shipped in app release 1.1.0.

## Why

The app (desktop and Android) reaches a friend's Pronis only over Tailscale: the friend adds the person to their tailnet, the person installs Tailscale and signs in. That is the step people stop at. Since D.209 the same door also answers on the friend's website behind Google sign-in, so the app can sign in there the way most apps do: it opens the browser on the site, the person signs in with Google, and the app gets a token for that device. Owner, 2026-12-23: "logging in online, that's what most apps do"; for the desktop app and Android; "go for it fully"; "test it thoroughly on this pc".

## Shape

```
app ──"Sign in"──> system browser: https://<site>/app/link?challenge=&redirect=&state=&device=
                     └─ oauth2-proxy (Google, Sharing list) ─> context web listener: "Link <device> to <email>?" [Allow]
                          └─ 303 to redirect?code=&state=   (desktop: http://127.0.0.1:<port>/callback, Android: pronis://link)
app ──POST https://<site>/app/token {code, verifier}──> Caddy ─> context web listener ─> {token}
app ──Authorization: Bearer pdt_…──> Caddy (refusals, rate limit, then straight to context, not oauth2-proxy)
                                      └─ context: token → login → the same door handlers as a tailnet login
```

- **The token stands for a tailnet login, guest only.** Each request re-checks the login against the Sharing list and limits, exactly as `Tailscale-User-Login` is checked; the owner's email is refused at linking and at use (`owner_on_web`, D.209), so his door is never one Google password from the internet.
- **The code is useless when caught.** One-time, 120 s, bound to the app's PKCE challenge (S256): a program that catches the redirect (another app claiming `pronis://`) lacks the verifier. The first `/app/token` call takes the code whatever the verifier, so it cannot be guessed at. PKCE covers interception only: a program on the friend's own device can start its own flow with its own verifier, so the consent page, which names the device and the account and says to allow only a sign-in just started in the app, is the defence against that (an https App Link on Android could replace `pronis://` later).
- **Consent page.** The site shows which device is being linked to which account and links only on **Allow** (a same-origin POST), so a link URL someone else crafted does not link silently.
- **Stored hashed.** `~/.local/state/pronis/web-devices.json` holds the SHA-256 of each token, the login, the device name, created and last used; written atomically by context only. A token unused for `PRONIS_WEB_DEVICE_IDLE_DAYS` (30), or older than `PRONIS_WEB_DEVICE_MAX_DAYS` (90) however often used, stops working, and a friend taken off the guest list loses all their tokens at their next request; a login keeps at most `PRONIS_WEB_DEVICES_PER_LOGIN` (5), the least recently used goes first.
- **Revoked from both ends.** The Sharing panel lists each friend's devices with a two-press **Revoke**; the app's sign-out deletes its own token (`DELETE /app/token`). Removing a friend from the Sharing list stops all their devices at once.
- **Routes a token reaches.** What a tailnet guest reaches: `/agent/…`, `/v1/models`, `/v1/chat/completions`, `/v1/search`, `/mcp`, `/v1/audio/speech`, `/v1/audio/transcriptions`, `/v1/images/generations`, `/queue`, `/reviews`. Not `/updates/` (public builds update from GitHub), not the owner's routes, not `/as/<key>`. `/owner` is routed to context so the app's "is this the owner?" check gets its 404 instead of a sign-in redirect it would retry forever.
- **Caddy.** A request carrying `Authorization: Bearer pdt_…` on those paths, a `POST /app/token`, or any request from an app origin (a preflight, or the app's check before it has a token, which context answers with a 401 the app can read) goes straight to context's web listener with `X-Door-Secret`, after the blocklist, country, rate and probe refusals. Everything else goes through oauth2-proxy as today. `Authorization` is still stripped on the oauth2-proxy path.
- **The app.** "A friend's Pronis" takes either a tailnet door (as today) or a site address. For a site, **Sign in** runs the flow above and keeps the token where the custom source keeps its API key; the desktop engine sends it as that API key, the Android app as a header on its door calls. A 401 from the door shows "Signed out: sign in again".

## Chunks

Each verified before the next starts; each repo's gate closing line quoted.

0. **This plan and D.212.** pronis, branch `app-sign-in`.
1. **context: device tokens on the web listener** (`src/context/guests.py` `web_door`, a new `web_devices.py`, owner routes in `app.py`). `/app/link` GET (consent page, HTML with no outside resources) and POST (code, 303), `/app/token` POST and DELETE, bearer → login on every route above, `GET /v1/guests/devices` and `POST /v1/guests/devices/revoke` on the owner's port for surface. Settings in `config.py`. Done: unit tests for each break below; an end-to-end test through a real uvicorn on two ports (link with a forged `test-harness@hai.invalid` behind the door secret, exchange, chat through `/v1/chat/completions` and `/agent/`, revoke, idle expiry); gate green.
2. **pronis: Caddy and oauth2-proxy** (`machine/install/web/Caddyfile`, `machine/boot/units/pronis-web-auth.service` gets `--upstream=http://127.0.0.1:18717/app/`), contract tests in `machine/install/test_web_sh.py`; docs `docs/how-to/web-access.md`, `docs/sharing.md`, `docs/guest-guide.html`; D.212. Done: `caddy validate` on the built binary, tests green.
3. **surface: the Sharing panel's devices** — under each friend, their linked devices (name, last used) and a two-press Revoke, through context's owner routes; the panel's `?` page. Done: surface tests green, panel shown.
4. **engine: the app signs in** — desktop (Rust loopback listener, system browser, token saved with the door source, given to the engine as the door's API key) and Android (`pronis://link` deep link, token sent on every door call, 401 handling); the friend card's text says Tailscale or the friend's website. Done: Rust and vitest tests, Android built.
5. **Release 1.1.0 and the test on this PC** — pins bumped, `docs/releases/app-v1.1.0.md`, tag. Done when, on this PC against the live site (cocobrain.eu through Caddy): the 1.1.0 AppImage's engine answers a chat, a tool call and a research run through a linked token; the 1.1.0 APK on an emulator signs in, chats and survives a context restart; revoke in the panel cuts both; a tailnet guest still works unchanged. The Google step itself needs a listed account that is not the owner's: the owner signs in once with one.

## How it can break, each a test or a named skip

- A bearer that is unknown, revoked, idle past its days, or malformed: 401, nothing else said.
- A bearer for a login removed from Sharing, or with sharing off: refused as a tailnet login would be.
- The owner's email at `/app/link` or with a token: refused (`owner_on_web`).
- A request carrying both `X-Forwarded-Email` and a bearer: 400. A bearer on the oauth2-proxy path never arrives (Caddy strips it).
- A code used twice, after 120 s, with a wrong verifier, or with `plain` instead of S256: refused, and the code is gone after the first try.
- A redirect that is not `http://127.0.0.1:<port>/callback` or `pronis://link`: refused before the consent page.
- `/app/link` POST from another site (cross-site form): refused by the same-origin check.
- A crafted link the friend did not start: the consent page names the device; nothing links without Allow.
- `/as/<key>`, `/owner`, `/updates/` with a bearer: not found.
- Context restarted mid-chat: tokens survive (on disk); the answer is cut and the app retries as today.
- A box on the previous release (no device route in Caddy): the app's `/app/link` reaches oauth2-proxy's 404 path and the app says the friend's Pronis is too old for signing in without Tailscale.
- Two devices for one login, six devices: each works; the sixth drops the least recently used.
- The store file corrupt: context refuses every token and logs it, never reads it as empty-and-writable over the old one.
- Preflight from a non-app origin: no CORS headers.

## Risks

- A stolen token works until revoked or idle for 30 days, as a stolen site cookie works for 24 hours. Kept in the app's own storage; revocable per device.
- The device path skips oauth2-proxy, so context's token check is the only gate there: covered by the tests above and the review before merge.
