## Video Generation

Generate MP4 or WebM videos (with synchronized audio on audio-capable models) from a text prompt, optionally conditioned on keyframes (`image`, `last_frame`), a reference `video`, or reference `audio`.

**Prerequisite:** A compatible video model, such as `Wan-AI/Wan2.2-TI2V-5B-Turbo`, must be running on the device.

Two interfaces are available:

- **Async job API (`/v1/videos`)**: submit a job, poll status, download the completed MP4, and optionally delete it. Best for standard REST clients and multipart image uploads.
- **Direct streaming & WebSocket API (`/v1/video/generate`, `WS /v1/video/generate/ws`)**: stream chunked fMP4/WebM directly or control generation over WebSocket (live progress, pause/resume, cancel, and fault recovery) without gateway polling.

### Endpoints

All paths are relative to `BASE_URL` and require your API key, except `GET /video/health`.

| Mode | Method | Path | Description |
| --- | --- | --- | --- |
| Async job | `POST` | `/videos` | Submit a text-to-video or image-guided video job managed by the gateway |
| Async job | `GET` | `/videos/{video_id}` | Retrieve a job and its current status |
| Async job | `GET` | `/videos/{video_id}/content` | Download the completed MP4 |
| Async job | `GET` | `/videos` | List jobs retained by the current gateway process |
| Async job | `DELETE` | `/videos/{video_id}` | Cancel/delete a job and release its retained result |
| Direct HTTP | `POST` | `/video/generate` | Stream chunked `video/mp4` (fMP4) or `video/webm` directly |
| Direct WS | WebSocket | `/video/generate/ws` | Generate with real-time progress, streaming/whole-file delivery, pause/resume, and fault recovery |
| Utility | `GET` | `/video/info` | Return full model capabilities: `canvases`, `frames`, `step_options`, `scheduler_options`, `inputs.media_combinations`, `audio`, and `conditioning` |
| Utility | `GET` | `/video/models` | Return the running video model list and capabilities |
| Utility | `GET` | `/video/health` | Check video runtime health (`status`, `busy`); no API key required |

### Model capabilities

Query `GET $BASE_URL/video/info?model=<model_id>` before generating. Do not hardcode model resolutions, frame counts, or step lists; always honor `canvases`, `frames`, `step_options`, `inputs.media_combinations`, `scheduler_options`, and feature flags returned by `/v1/video/info`.

| Model family | Text-to-video | First frame (`image`) | Last frame (`last_frame`) | Video/Audio conditioning | Negative prompt & CFG | Output audio track | Progressive resolution |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Wan2.2 TI2V 5B Turbo | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| MiniMax-H3 Turbo / Lightx2v | ✓ | ✓ | ✓ | ✓ (`video` + `audio` on Lightx2v Ref2VA) | ✓ | ✓ (AAC stereo) | ✓* |
| LTX-2.5 distilled | ✓ | ✓ | ✓ | ✓ (`image` or `video`, each combinable with `audio`) | ✓ | ✓ (16/48 kHz stereo) | ✓* (`enabled: true` only) |
| SANA-Video 2.5 Few-step | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ (32 kHz stereo) | ✓ |

---

### Async job API (`/v1/videos`)

The async workflow is:

1. Submit a job with `POST /v1/videos`.
2. Poll `GET /v1/videos/{video_id}` until `status` is `completed` or `failed`.
3. Download the MP4 from `GET /v1/videos/{video_id}/content`.
4. Optionally delete the job with `DELETE /v1/videos/{video_id}`.

`/v1/videos` jobs are held in gateway memory and are not durable across service restarts. Completed and failed jobs expire after one hour; completed MP4s share a **512 MiB** memory cap (older results may be evicted earlier). Create requests are limited to **64 MiB**, and each model runs one job at a time with a FIFO queue of up to **16** waiting jobs (`429 queue_full` when full).

#### Text-to-video example

<Tabs>
<Tab label="curl">

```bash
# 1. Submit a video generation job
curl -X POST "$BASE_URL/videos" \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "Wan-AI/Wan2.2-TI2V-5B-Turbo",
    "prompt": "A paper boat sailing through a neon-lit rainy city",
    "size": "1280x704",
    "seconds": 5,
    "seed": 42
  }'

# 2. Poll until status is completed or failed
curl "$BASE_URL/videos/<video_id>" \
  -H "Authorization: Bearer $API_KEY"

# 3. Download the completed MP4
curl -L "$BASE_URL/videos/<video_id>/content" \
  -H "Authorization: Bearer $API_KEY" \
  -o output.mp4
```

</Tab>
<Tab label="python">

```python
import time

import requests

BASE_URL = "http://<device-ip>/v1"
API_KEY = "<api-key>"

session = requests.Session()
session.headers["Authorization"] = f"Bearer {API_KEY}"

# 1. Submit a job
response = session.post(
    f"{BASE_URL}/videos",
    json={
        "model": "Wan-AI/Wan2.2-TI2V-5B-Turbo",
        "prompt": "A paper boat sailing through a neon-lit rainy city",
        "size": "1280x704",
        "seconds": 5,
        "seed": 42,
    },
)
response.raise_for_status()
video_id = response.json()["id"]

# 2. Poll until the job reaches a terminal state
while True:
    response = session.get(f"{BASE_URL}/videos/{video_id}")
    response.raise_for_status()
    video = response.json()

    if video["status"] == "completed":
        break
    if video["status"] == "failed":
        error = video.get("error") or {}
        raise RuntimeError(
            f"{error.get('code', 'video_failed')}: "
            f"{error.get('message', 'video generation failed')}"
        )

    time.sleep(3)

# 3. Download the MP4
response = session.get(f"{BASE_URL}/videos/{video_id}/content")
response.raise_for_status()
with open("output.mp4", "wb") as output:
    output.write(response.content)
```

</Tab>
<Tab label="CLI">

```bash
# Video Generation is not yet exposed by the Tiiny CLI.
```

</Tab>
</Tabs>

**Response (`POST /v1/videos`)**

```json
{
  "id": "video_0123456789abcdef0123456789abcdef",
  "object": "video",
  "model": "Wan-AI/Wan2.2-TI2V-5B-Turbo",
  "status": "queued",
  "progress": 0,
  "created_at": 1793167200,
  "completed_at": null,
  "expires_at": null,
  "size": "1280x704",
  "seconds": "5",
  "frames": 121,
  "fps": 24,
  "error": null,
  "usage": null
}
```

`seconds` is returned as a string. When `seconds` is supplied without native `frames`, the gateway uses `fps` (default `24`) and calculates `frames = round(seconds * fps) + 1`.

**Response (`GET /v1/videos/{video_id}`, completed)**

```json
{
  "id": "video_0123456789abcdef0123456789abcdef",
  "object": "video",
  "model": "Wan-AI/Wan2.2-TI2V-5B-Turbo",
  "status": "completed",
  "progress": 100,
  "created_at": 1793167200,
  "completed_at": 1793167320,
  "expires_at": 1793170920,
  "size": "1280x704",
  "seconds": "5",
  "frames": 121,
  "fps": 24,
  "error": null,
  "usage": {
    "prompt_tokens": 6,
    "completion_tokens": 8,
    "total_tokens": 14
  }
}
```

`usage` is `null` before completion and contains normalized token counts after completion when reported by the runtime.

**Response (`GET /v1/videos/{video_id}/content`)**

```text
HTTP/1.1 200 OK
Content-Type: video/mp4
Content-Disposition: attachment; filename="video_0123456789abcdef0123456789abcdef.mp4"
X-Frames: 121
X-Width: 1280
X-Height: 704
X-FPS: 24

<MP4 binary body>
```

#### Image-guided video example

Upload the first-frame reference image as the multipart file field `input_reference` (PNG, JPEG, or WebP). Numeric multipart fields are sent as text and parsed by the gateway; `input_reference` is converted to a data URI before forwarding and is not echoed in the response. Polling and download use the same responses shown above.

<Tabs>
<Tab label="curl">

```bash
curl -X POST "$BASE_URL/videos" \
  -H "Authorization: Bearer $API_KEY" \
  -F 'model=Wan-AI/Wan2.2-TI2V-5B-Turbo' \
  -F 'prompt=The subject slowly turns toward the camera' \
  -F 'size=1280x704' \
  -F 'seconds=5' \
  -F 'seed=42' \
  -F 'input_reference=@reference.png'
```

</Tab>
<Tab label="python">

```python
import requests

BASE_URL = "http://<device-ip>/v1"
API_KEY = "<api-key>"

with open("reference.png", "rb") as image:
    response = requests.post(
        f"{BASE_URL}/videos",
        headers={"Authorization": f"Bearer {API_KEY}"},
        data={
            "model": "Wan-AI/Wan2.2-TI2V-5B-Turbo",
            "prompt": "The subject slowly turns toward the camera",
            "size": "1280x704",
            "seconds": "5",
            "seed": "42",
        },
        files={"input_reference": ("reference.png", image, "image/png")},
    )
response.raise_for_status()
video_id = response.json()["id"]
# Poll GET /videos/{video_id} and download GET /videos/{video_id}/content as above.
```

</Tab>
<Tab label="CLI">

```bash
# Video Generation is not yet exposed by the Tiiny CLI.
```

</Tab>
</Tabs>

#### Job status and cancellation

| Status | Meaning | Terminal |
| --- | --- | --- |
| `queued` | Waiting for this model's generation slot | No |
| `in_progress` | The runtime is generating the video | No |
| `completed` | The MP4 is ready for download | Yes |
| `failed` | Generation ended with `error.code` and `error.message` | Yes |

There is no separate pause/resume/cancel endpoint on `/v1/videos`; delete the job to cancel it and free its memory:

<Tabs>
<Tab label="curl">

```bash
curl -X DELETE "$BASE_URL/videos/<video_id>" \
  -H "Authorization: Bearer $API_KEY"
```

</Tab>
<Tab label="python">

```python
import requests

response = requests.delete(
    f"{BASE_URL}/videos/<video_id>",
    headers={"Authorization": f"Bearer {API_KEY}"},
)
response.raise_for_status()
print(response.json())
```

</Tab>
<Tab label="CLI">

```bash
# Video Generation is not yet exposed by the Tiiny CLI.
```

</Tab>
</Tabs>

**Response (`DELETE /v1/videos/{video_id}`)**

```json
{
  "id": "video_0123456789abcdef0123456789abcdef",
  "object": "video.deleted",
  "deleted": true
}
```

#### Async job-only request fields (`POST /v1/videos`)

In addition to the shared [Generation parameters](#generation-parameters) below, `POST /v1/videos` accepts these gateway convenience fields:

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `size` | `string` | Yes (if `width`/`height` omitted) | `WIDTHxHEIGHT` (e.g. `1280x704`), translated to `width` and `height` (`width`/`height` take precedence) |
| `seconds` | `number` | No | Positive target duration; translated to `frames = round(seconds * fps) + 1` when `frames` is absent |
| `input_reference` | `file` | No | Multipart only: PNG, JPEG, or WebP first-frame reference image (`image` takes precedence if both are sent) |

---

### Direct streaming and WebSocket API

Use the direct streaming and WebSocket endpoints when you want lower latency, chunked streaming, real-time progress, pause/resume, or checkpoint fault recovery. Both endpoints require explicit `width` and `height` (they do not accept `/v1/videos`-only `size`, `seconds`, or multipart `input_reference`).

#### HTTP chunked streaming (`POST /v1/video/generate`)

Send a JSON body with the [Generation parameters](#generation-parameters) below (request body limit **256 MiB**; pass `?model=<model_id>` or `"model"`). The response streams chunked `video/mp4` (fMP4 for `av1`/`h264`) or `video/webm` (`vp9`) without `Content-Length`:

- Append chunks sequentially to one output file✓HTTP chunk boundaries do not align with MP4 boxes, and only normal chunked EOF indicates a complete file.
- Response headers include `X-Frames`, `X-Width`, `X-Height`, `X-FPS`, `X-Channels`, `X-Audio-Sample-Rate`, `X-Audio-Channels`, `X-Media-Format` (`fmp4` \| `webm`), `X-Video-Codec` (`av01` \| `vp09` \| `avc1`), and `X-Token-Usage`.

#### WebSocket generation (`WS /v1/video/generate/ws`)

Connect to `ws://<device-ip>/v1/video/generate/ws?model=<model_id>` with `Sec-WebSocket-Protocol: bearer, <API key>` (one active generation per connection; max **16 MiB** per WS message).

- **Client control messages** (JSON text frames):
  - `{"type": "generate", "request": {...}}`: start generation (`request` accepts the [Generation parameters](#generation-parameters) below, including `stream`).
  - `{"type": "pause"}` / `{"type": "resume"}`: pause at the next checkpoint (confirmed by a `checkpoint` event) and resume (confirmed by `resumed`).
  - `{"type": "cancel"}` / `{"type": "discard"}`: cancel the active generation.
  - `{"type": "recovery_decision", "action": "recover" | "discard", "checkpoint_id": <uint64>}`: respond to a recoverable `runtime_failure` event.
- **Server events & completion rules**:
  - Progress/control events: `started`, `progress`, `checkpoint`, `resumed`, and `runtime_failure` (fields: `stage`, `step`, `total_steps`, `overall_progress`, `checkpoint_id`, `execution_phase`, `recoverable`, `terminal`, `actions`). Do not send a new `generate` after a recoverable `runtime_failure` before sending `recovery_decision`.
  - When `stream: true` (default): `started` ✓ `progress` ✓ `media.started` (`format`, `codec`, `mime_type`, `frames`, `width`, `height`, `fps`, `audio_sample_rate`, `audio_channels`) ✓ sequential binary frames (✓¤ 16 KiB each) ✓ `completed` (adds `bytes` and `usage`). Complete only when `completed` arrives and total received bytes equal `completed.bytes`.
  - When `stream: false`: `started` ✓ `progress` ✓ `completed` ✓ one complete binary MP4/WebM frame of `completed.bytes` bytes.
  - Errors: `{"type": "error", "error": {"code": "...", "message": "...", "retry_after"?: <int>, "param"?: "..."}, "terminal": true | false}`.

---

### Generation parameters

These parameters are shared across `POST /v1/videos` (forwarded via passthrough), `POST /v1/video/generate`, and `WS /v1/video/generate/ws` (`generate.request`).

#### Core text, canvas, and sampling

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `model` | `string` | No | Running video model ID or alias (defaults to the gateway's default video model; use `?model=` on WebSocket) |
| `prompt` | `string` | Yes | Non-empty generation prompt |
| `width`, `height` | `integer` | Yes (or `size` on `/v1/videos`) | Positive dimensions (`1..2147483647`), supplied together; must match `/v1/video/info.canvases` (or `resolution` bounds when `dynamic_geometry: true`) |
| `frames` | `integer` (✓¥ 0) | No | Output frame count (`0` = canvas/model default; takes precedence over `seconds`). Must match the canvas range or enum values (for LTX 48 fps refinement, target 48 fps frame count) |
| `fps` | `integer` (✓¥ 0) | No | Frame rate (`0` = model default, typically `24`; MiniMax-H3 and SANA-Video 2.5 accept `0` or `/v1/video/info.fps` only; LTX accepts `fps_options` such as `48`) |
| `steps` | `integer` (✓¥ 0) | No | Denoising step count (`0` = canvas/model default; must match `step_options` when non-empty) |
| `seed` | `integer` | No | Random seed (negative or omitted = random) |
| `truncate_prompt` | `boolean` | No | Default `false`. Truncate overly long prompts instead of returning an error |
| `negative_prompt` | `string` | No | Negative prompt. Supported only when `default_guidance_scale >= 0` (Wan2.2); non-empty values return `400 invalid_request` on H3, LTX, and SANA-Video 2.5 |
| `guidance_scale` | `number` | No | CFG scale. Supported only when `default_guidance_scale >= 0` (effective when CFG is enabled and `> 1`); non-negative values return `400 invalid_request` on H3, LTX, and SANA-Video 2.5 |
| `top_p` | `number` | No | Default `1.0`, range `(0, 1]`. Values `< 1.0` enable sparse attention when `/v1/video/info.sparse_attention` is `true`; otherwise returns `400 invalid_request` |
| `scheduler` | `object` | No | Solver override `{"type": "...", "params": {...}}` when `supports_scheduler_override: true` (see below) |

#### Multimodal conditioning

Valid combinations are strictly checked against `/v1/video/info.inputs.media_combinations`.

| Field | Type | Description |
| --- | --- | --- |
| `image` | `string` | First-frame reference image as raw base64, data URI, or HTTP(S) URL |
| `last_frame` | `string` | Last-frame reference image (base64, data URI, or HTTP(S) URL). Supported on MiniMax-H3 and keyframe-enabled SANA-Video 2.5 (`max_keyframes >= 2`) |
| `video` | `string` | Reference video (base64, data URI, or HTTP(S) URL), sampled from the start at the model's FPS (LTX-2.5, MiniMax-H3 Ref2VA) |
| `audio` | `string` | Reference audio (base64, data URI, or HTTP(S) URL). LTX accepts mono or stereo; MiniMax-H3 Ref2VA requires stereo alongside `video` |
| `conditioning_frames` | `integer` | Valid only when `video` is provided. Video conditioning prefix frame count (`1 + n Ã conditioning.video_frame_step`, `<= frames`; on MiniMax-H3 Ref2VA must equal `frames`) |
| `conditioning_strength` | `number` | Visual conditioning strength (must be in `/v1/video/info.conditioning.strengths` when declared) |
| `audio_conditioning_strength` | `number` | Audio conditioning strength (must be in `/v1/video/info.conditioning.audio_strengths` when declared) |

#### Output encoding, audio, and optional features

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `codec` | `string` | `"av1"` | `"av1"` (fMP4/MP4), `"vp9"` (WebM; **requires no audio track** ✓ set `output_audio: false` on audio-capable models or receive `400`), or `"h264"` (licensed builds only) |
| `output_audio` | `boolean` | `true` | Set `false` to omit the output audio track (audio reference inputs on LTX remain usable) |
| `bandwidth_extension` | `boolean` | `true` | LTX only: `true` outputs 48 kHz stereo audio; `false` outputs 16 kHz stereo |
| `progressive_resolution` | `object` | Disabled | Requires `/v1/video/info.progressive_resolution: true`. Pass `{"enabled": true}` (model defaults; on LTX-2.5 uses its 2x neural spatial upsampler and requires 64-aligned dimensions✓custom `stages` are unsupported), `{"enabled": false}` / `{"stages": []}`, or (on MiniMax-H3) `{"stages": [{"width": ..., "height": ..., "steps": ...}]}` (stages `>= 256`, multiples of 32, strictly increasing, leaving at least 1 final-resolution step) |
| `stream` | `boolean` | `true` | WebSocket (`/v1/video/generate/ws`) only: `true` streams fMP4/WebM chunks; `false` sends one complete MP4/WebM frame after `completed` |

#### Scheduler override (`scheduler`)

When `/v1/video/info` reports `supports_scheduler_override: true`, pass `{"scheduler": {"type": "...", "params": {...}}}` to switch the step solver and its solver-specific parameters (inspect `/v1/video/info.scheduler_options` for the exact allowed types and JSON Schema):

- **Fixed (baked) schedule**: Video models on the device use baked timestep/sigma schedules✓only the solver `type` and solver-specific `params` below may be overridden. Passing schedule/curve fields (such as `shift`, `schedule_preset`, `sigmas`, or `timesteps`) returns `400 invalid_request`.
- **Supported Flow solvers**: `euler` (`euler_update_form`: `"blend"` \| `"velocity"`), `euler_ancestral_rf` (`eta`, `s_noise`), `flow_match_renoise`, `unipc_flow` (`lower_order_final`, `disable_corrector`; excluded if $\sigma_0 = 1$), `dpmpp_2m` (`lower_order_final`), `deis_2m` (`lower_order_final`), and `res_2m` (`lower_order_final`).

---

### Errors

#### Async job errors (`/v1/videos`)

If create succeeds but generation later fails, `GET /v1/videos/{video_id}` still returns HTTP `200` with `status: "failed"` and an `error` object. Always inspect `status` when polling.

| HTTP status | Common cause |
| --- | --- |
| `400` | Invalid prompt, size/canvas/frames/steps mismatch, disallowed `inputs.media_combinations`, unsupported scheduler curve override, or `/content` requested before completion / for a failed job |
| `400` / `404` | Invalid, ambiguous, or unknown `model` |
| `404` | Job does not exist, was deleted, expired, or was lost on service restart |
| `413` | Create request exceeds 64 MiB |
| `429` | The selected model already has 16 queued jobs (`queue_full`) |
| `503` | No suitable video model is running |

#### Direct HTTP and WebSocket errors (`/v1/video/generate`, `WS /v1/video/generate/ws`)

| HTTP / WS Close | `error.code` | Common cause |
| --- | --- | --- |
| `400` / `1007` | `invalid_json` | Request body or WS control frame is not valid JSON |
| `400` / `1008` | `invalid_request` / `unsupported_feature` | Missing `width`/`height`, unsupported canvas/frames/steps, disallowed `inputs.media_combinations`, unsupported scheduler curve override (e.g. `shift`/`sigmas`), or `vp9` without `output_audio: false` |
| `404` / `1008` | `not_found` | Unknown path or requested model is not loaded |
| `409` / `1008` | `conflict` | WS state conflict (e.g. duplicate `generate`, `pause`/`resume`/`discard` while idle) or cancelled job |
| `413` / `1009` | `request_too_large` | Exceeds direct HTTP 256 MiB or WS 16 MiB limit |
| `415` / `1003` | `unsupported_media` | Missing `Content-Type: application/json` or undecodable reference media |
| `500` / `1011` | `internal_error` | Internal execution or memory allocation failure |
| `503` / `1013` | `service_unavailable` | No video model running, or backend/NPU temporarily unavailable (retry after `Retry-After` / `error.retry_after`) |
| `504` / `1011` | `timeout` | Generation exceeded server timeout |

---
