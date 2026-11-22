# Distributed inference on laptops: what exists, November 2026

Two questions, surveyed 2026-11-22 for [the fleet plan](../plans/2026-11-22-fleet.md): can several laptops on one Ethernet link pool their memory to run one model none of them fits alone, and what routes requests across many machines that each serve a different model. Star counts and last-push dates were read from the GitHub API that day. Claims not checked against a primary source are marked.

## Pooling one model across machines

A model is split one of two ways. **Pipeline split** gives each machine a contiguous range of layers; per generated token only one activation vector (kilobytes) crosses each boundary, so bandwidth hardly matters and the round-trip latency of the link sets the cost. **Tensor split** divides every layer across machines and exchanges partial results at every layer; it needs RDMA or Thunderbolt-class latency and gains little over Ethernet.

Measured, llama.cpp RPC over 10 GbE (0.17 ms round trip), Apple M2 Ultra plus DGX Spark (third-party benchmark, kjaiswal): Qwen2.5-72B Q4 decode 11.1 tok/s on one machine versus 5.9 pooled; Qwen2.5-7B 91.8 versus 52.7; prompt reading gained 4.2x on the 7B and nothing on the 72B. Jeff Geerling's Mac Studio cluster (Thunderbolt 5) found llama.cpp RPC "scales but is inefficient". No clean 1 GbE numbers were found; expect decode below the 10 GbE figures. **Pooling adds capacity, never speed**: it pays only for a model that fits on no single machine.

The case it fits: a dense model around 27B parameters at 4-bit needs about 16 GB, more than one 8 GB laptop GPU; two such laptops pipeline-split it and both keep it in VRAM. The competing answer is a mixture-of-experts model with few active parameters (Qwen3.6-35B-A3B activates about 3B per token), which runs usably from plain RAM on one machine: the Tiiny runs it at about 24 tok/s.

| Tool | Stars, last push, licence | Split | GPU backends | Discovery, transport | Fit for Linux + NVIDIA + llama.cpp |
| --- | --- | --- | --- | --- | --- |
| llama.cpp RPC (`ggml-rpc-server`, `--rpc`) | 136k, 2026-11-22, MIT | pipeline (layers per host) | CUDA, Vulkan, Metal, CPU, mixed | manual `host:port`, raw TCP, no auth | Best: the same binary HAI OS already installs. Its README calls it "fragile and insecure" and says never to expose it on an open network. |
| Mesh-LLM | 4.2k, 2026-11-22, Apache-2.0 | pipeline ("Skippy" stages), single node preferred when the model fits | prebuilt CUDA, ROCm, Vulkan, CPU, Metal on patched llama.cpp | mDNS on a LAN, invite tokens, Nostr for public meshes; QUIC through iroh with relay fallback, end-to-end encrypted | Runner-up: discovery and NAT traversal built in, but it brings its own OpenAI router (`:9337`) beside hai-context, and splitting needs a certified model architecture. |
| exo | 48.5k, 2026-11-06, Apache-2.0 | pipeline and tensor, topology-aware | MLX; on Linux CPU only, GPU "under development" | automatic | Poor today on Linux. |
| distributed-llama | 3.1k, 2026-11-17, MIT | tensor, 2^n nodes | CPU, Vulkan | manual root and workers | Needs fast Ethernet; no NVIDIA CUDA path. |
| cake | 3.1k, 2026-04-24 | transformer blocks per node | CUDA, Metal, Vulkan, CPU | mDNS with cluster key | Quiet since April. |
| superfluid (basecompute) | 34, 2026-11-21, Apache-2.0, pre-1.0 | **none**: "The cluster replicates the model. It does not split it." | llama.cpp, MLX, BaseRT | mDNS or `node join` | Throughput and failover for one model on many nodes; not a memory pool. |
| Petals | 10.7k, 2024-09-07 | pipeline over the internet | — | — | Abandoned. |

Single-machine alternatives that avoid the network: colibri (MoE hot experts on GPU, warm in RAM, cold on NVMe; CUDA, Vulkan) and FreeToken (MoE CPU+GPU co-execution on RTX 30/40/50; speed claims not verified). hypura does the same on Apple silicon only.

Not verified: prima.cpp (upstream repository returned 404, only forks found), Parallax and dnet beyond their READMEs, Mesh-LLM's real multi-node speeds.

## Routing across machines that each serve a model

- **hai-context already does this** for the owner's own tailnet nodes, friends' doors and the Tiiny (D.99, D.105, D.120); what it lacks is load-aware choice between nodes and a plain OpenAI endpoint as a box.
- **Mesh-LLM** is the one tool found that registers peers, routes by model name and crosses NAT in one binary. Publishing to Nostr makes a mesh public.
- **GPUStack** (6.1k, Apache-2.0) is a cluster manager with a central server and Docker workers over vLLM, SGLang or TensorRT-LLM; heavier than needed.
- **Olla, LiteLLM, llama-swap** route or swap over configured endpoints; LiteLLM was rejected in D.99 because its scheduler cannot put the owner first.
- **LocalAI** has a libp2p peer-to-peer mode; its maturity was not checked.

On the orchestration side, OpenAI's Symphony (28.1k, Apache-2.0, "engineering preview") spawns isolated implementation runs from a task board; its specification is a pattern, not a dependency.

## Self-replication, why it bears on this

Anthropic's Frontier Red Team, "AI models may be capable of self-replicating without access to a datacenter" (William Zhou, Daniel Freeman, 2026-10-12, anthropic.com/research/self-replicating-ai): in a firewalled fleet of emulated Android devices, GLM-5.2 was the only open-weight model to copy itself end to end (8 of 8 nodes in 4 of 5 trials). The headline demonstration served Gemma4-26B-A4B by pipeline split across 15 cheap TV boxes at about 0.3 tok/s. Anthropic estimates, roughly, that a model of 30B parameters or fewer could reach GLM-5.2's level by the end of 2026. The intrusion step was deliberately trivial (unauthenticated ADB), so the result is an upper bound. Related: UK AISI's RepliBench (arXiv 2504.18565) found no credible end-to-end threat in 2025.

For HAI OS this means pooled inference is the substrate that study used: a pooling worker is an unauthenticated compute port, and nothing a model can call should be able to start one, add a peer or move weights.
