# Pool several laptops into one model

This guide joins two or more laptops on a wired link so that a model too big for any one of them runs across all of them. It assumes each laptop already runs Pronis with the model backend installed (`machine/install/model-backend.sh`). Pooling is off by default: every box ships with the pooling worker bound to loopback and the model server naming no peer.

## When it is worth it

Pooling adds memory, not speed. The model is split by layers: each laptop holds a range of them, and every generated token crosses the link once per laptop boundary. A third-party benchmark of the same mechanism over 10 GbE halved decode speed on a 72B model (11.1 to 5.9 tokens per second). Gigabit Ethernet is slower still, and Wi-Fi is not worth trying.

So pool only for a model that fits on no single laptop. The typical case: Pronis works well from a dense model around 27B parameters, which needs about 16 GB at 4-bit. Two laptops with 8 GB of GPU memory each can hold it between them entirely in VRAM.

Check the alternative first: a mixture-of-experts model with few active parameters (Qwen3.6-35B-A3B uses about 3B per token) runs usably from ordinary RAM on one machine, with no link at all. With an NVIDIA card, [A model bigger than your graphics card](../models.md#a-model-bigger-than-your-graphics-card) makes that faster.

## What you need

- Two or more laptops on a direct cable or a wired switch (USB-C Ethernet adapters work), all on your own tailnet under one Tailscale login.
- The same llama.cpp release on every laptop, so the worker and the model server speak the same protocol version. When one laptop updates (`machine/install/model-backend.sh --update`), update every other one too, then restart `pronis-rpc-worker.service` on the workers. `model-backend.sh` installs it under `~/Documents/GitHub/llama.cpp/build-vulkan/bin/`, with `ggml-rpc-server` beside `llama-server`.
- The GGUF file on the head laptop only, the one that serves the model. The workers receive their layers over the link and keep a copy in `~/.cache/llama.cpp/rpc`, so a restart does not resend them.

## Keep the worker private

`ggml-rpc-server` has no password or login: anyone who reaches its port can run work on that laptop and read what is sent to it. Its own documentation says never to expose it on an open network. Pronis therefore binds it to the laptop's tailnet address only, never to the LAN or `0.0.0.0`, and your tailnet policy must let only your own devices reach the port. In Tailscale's grants syntax, a rule such as this lets each person reach port 50052 only on their own devices:

```json
{ "src": ["autogroup:member"], "dst": ["autogroup:self"], "ip": ["tcp:50052"] }
```

Check that no other rule opens it to `autogroup:shared` (friends you share the door with), tagged devices or other users. Over a direct cable Tailscale finds the direct path on its own, and `tailscale ping <worker>` should answer "via" a LAN address, not a relay (DERP).

## On each worker laptop

1. Find its tailnet address: `tailscale ip -4`.
2. Give the worker that address in a drop-in:

   ```sh
   systemctl --user edit pronis-rpc-worker.service
   ```

   and write:

   ```ini
   [Service]
   Environment=PRONIS_RPC_HOST=100.x.y.z
   ```

3. Start it now and at every login: `systemctl --user enable --now pronis-rpc-worker.service`.
4. Check it listens: `journalctl --user -u pronis-rpc-worker -n 20` shows the address and the memory it offers.

## On the head laptop

1. Name the workers in a drop-in:

   ```sh
   systemctl --user edit pronis-llama-server.service
   ```

   ```ini
   [Service]
   Environment=LLAMA_MODEL=%h/Documents/models/<the big model>.gguf
   Environment=LLAMA_RPC_ARGS=--rpc 100.x.y.z:50052,100.a.b.c:50052
   ```

2. Restart it: `systemctl --user restart pronis-llama-server.service`. The first load sends each worker its layers and takes minutes over gigabit.
3. Check the split: `~/Documents/GitHub/llama.cpp/build-vulkan/bin/llama-server --rpc 100.x.y.z:50052 --list-devices` lists each worker as `RPC0`, `RPC1`, … with its free memory. The model server's journal names the buffers placed on each.

By default llama.cpp divides the layers by free memory across this laptop's GPU and every worker. To make one laptop carry less, set `--tensor-split` in the same `LLAMA_RPC_ARGS`.

## What everything else sees

Nothing changes for the rest of Pronis. The pooled model is the head laptop's own model, answered under the usual `own-local` name. The head's chat, its coding lane, your phone through the door, and your other boxes through the tailnet all reach it the way they reached the single-laptop model. A worker laptop's own model server is unaffected, but it shares the same GPU memory, so a worker should not also serve a large model of its own.

## Turning it off

On the head: `systemctl --user revert pronis-llama-server.service` (or remove the `LLAMA_RPC_ARGS` line) and restart it. On each worker: `systemctl --user disable --now pronis-rpc-worker.service`.

## What has been checked

On one laptop over loopback, a worker on `127.0.0.1` and the model server with `--rpc` and `--device RPC0` served a 0.6B model's completion entirely through the worker. Pronis has measured no two-laptop run and no speed over a real link yet. If you run one, the numbers belong on a memoryfield measurements page with both laptops and the link named.

## Technical details

**Intro.** Pooling being off by default, with the worker bound to loopback and no peer named, is D.149.

**What has been checked.** The loopback run (2026-11-22) is the only one measured.
