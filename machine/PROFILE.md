# Hardware profile

Generated 2026-09-01 18:04 UTC by `machine/scripts/profile_hardware.py`. Every value below is quoted from a command run at generation time, failures included.

## Detection tools

### fastfetch

not installed — skipped.

### inxi

not installed — skipped.

## GPU

`nvidia-smi` exits 9 inside a sandboxed agent task even though the driver is healthy — regenerate this file unsandboxed if the section below shows that failure.

### nvidia-smi

`$ nvidia-smi` — ok

```
Tue Sep  1 20:04:48 2026       
+-----------------------------------------------------------------------------------------+
| NVIDIA-SMI 580.173.02             Driver Version: 580.173.02     CUDA Version: 13.0     |
+-----------------------------------------+------------------------+----------------------+
| GPU  Name                 Persistence-M | Bus-Id          Disp.A | Volatile Uncorr. ECC |
| Fan  Temp   Perf          Pwr:Usage/Cap |           Memory-Usage | GPU-Util  Compute M. |
|                                         |                        |               MIG M. |
|=========================================+========================+======================|
|   0  NVIDIA GeForce RTX 4050 ...    Off |   00000000:01:00.0 Off |                  N/A |
| N/A   50C    P3             12W /   35W |      14MiB /   6141MiB |      0%      Default |
|                                         |                        |                  N/A |
+-----------------------------------------+------------------------+----------------------+

+-----------------------------------------------------------------------------------------+
| Processes:                                                                              |
|  GPU   GI   CI              PID   Type   Process name                        GPU Memory |
|        ID   ID                                                               Usage      |
|=========================================================================================|
|    0   N/A  N/A            2376      G   /usr/lib/xorg/Xorg                        4MiB |
+-----------------------------------------------------------------------------------------+
```

## Memory

### free

`$ free -h` — ok

```
total        used        free      shared  buff/cache   available
Mem:            15Gi        10Gi       462Mi       492Mi       5.5Gi       5.1Gi
Swap:          8.0Gi       3.7Gi       4.3Gi
```

## Disk

### df

`$ df -h /` — ok

```
Filesystem      Size  Used Avail Use% Mounted on
/dev/nvme0n1p5  390G  258G  116G  70% /
```

## CPU

### lscpu

`$ lscpu` — ok

```
Architecture:                            x86_64
CPU op-mode(s):                          32-bit, 64-bit
Address sizes:                           39 bits physical, 48 bits virtual
Byte Order:                              Little Endian
CPU(s):                                  20
On-line CPU(s) list:                     0-19
Vendor ID:                               GenuineIntel
Model name:                              13th Gen Intel(R) Core(TM) i7-13700H
CPU family:                              6
Model:                                   186
Thread(s) per core:                      2
Core(s) per socket:                      14
Socket(s):                               1
Stepping:                                2
CPU(s) scaling MHz:                      71%
CPU max MHz:                             5000.0000
CPU min MHz:                             400.0000
BogoMIPS:                                5836.80
Flags:                                   fpu vme de pse tsc msr pae mce cx8 apic sep mtrr pge mca cmov pat pse36 clflush dts acpi mmx fxsr sse sse2 ss ht tm pbe syscall nx pdpe1gb rdtscp lm constant_tsc art arch_perfmon pebs bts rep_good nopl xtopology nonstop_tsc cpuid aperfmperf tsc_known_freq pni pclmulqdq dtes64 monitor ds_cpl vmx smx est tm2 ssse3 sdbg fma cx16 xtpr pdcm pcid sse4_1 sse4_2 x2apic movbe popcnt tsc_deadline_timer aes xsave avx f16c rdrand lahf_lm abm 3dnowprefetch cpuid_fault epb ssbd ibrs ibpb stibp ibrs_enhanced tpr_shadow flexpriority ept vpid ept_ad fsgsbase tsc_adjust bmi1 avx2 smep bmi2 erms invpcid rdseed adx smap clflushopt clwb intel_pt sha_ni xsaveopt xsavec xgetbv1 xsaves split_lock_detect user_shstk avx_vnni dtherm ida arat pln pts hwp hwp_notify hwp_act_window hwp_epp hwp_pkg_req hfi vnmi umip pku ospke waitpkg gfni vaes vpclmulqdq rdpid movdiri movdir64b fsrm md_clear serialize arch_lbr ibt flush_l1d arch_capabilities
Virtualization:                          VT-x
L1d cache:                               544 KiB (14 instances)
L1i cache:                               704 KiB (14 instances)
L2 cache:                                11.5 MiB (8 instances)
L3 cache:                                24 MiB (1 instance)
NUMA node(s):                            1
NUMA node0 CPU(s):                       0-19
Vulnerability Gather data sampling:      Not affected
Vulnerability Ghostwrite:                Not affected
Vulnerability Indirect target selection: Not affected
Vulnerability Itlb multihit:             Not affected
Vulnerability L1tf:                      Not affected
Vulnerability Mds:                       Not affected
Vulnerability Meltdown:                  Not affected
Vulnerability Mmio stale data:           Not affected
Vulnerability Old microcode:             Not affected
Vulnerability Reg file data sampling:    Mitigation; Clear Register File
Vulnerability Retbleed:                  Not affected
Vulnerability Spec rstack overflow:      Not affected
Vulnerability Spec store bypass:         Mitigation; Speculative Store Bypass disabled via prctl
Vulnerability Spectre v1:                Mitigation; usercopy/swapgs barriers and __user pointer sanitization
Vulnerability Spectre v2:                Mitigation; Enhanced / Automatic IBRS; IBPB conditional; PBRSB-eIBRS SW sequence; BHI BHI_DIS_S
Vulnerability Srbds:                     Not affected
Vulnerability Tsa:                       Not affected
Vulnerability Tsx async abort:           Not affected
Vulnerability Vmscape:                   Mitigation; IBPB before exit to userspace
```

## llmfit candidates — this box, as detected

### llmfit recommend -n 5 --use-case general

`$ llmfit --json recommend -n 5 --use-case general` — ok

```
{
  "models": [
    {
      "best_quant": "Q4_K_M",
      "category": "General",
      "context_length": 163840,
      "disk_size_gb": 9.11,
      "estimated_tps": 101.9,
      "fit_level": "Good",
      "gguf_sources": [
        {
          "provider": "mradermacher",
          "repo": "mradermacher/DeepSeek-V2-Lite-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 6.0,
      "memory_required_gb": 0.83,
      "moe_offloaded_gb": 7.3,
      "name": "deepseek-ai/DeepSeek-V2-Lite",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 163840; use --max-context to override)",
        "MoE: 6/64 experts active in VRAM (0.8 GB) at Q2_K",
        "Inactive experts offloaded to system RAM (4.7 GB)",
        "Baseline estimated speed: 101.9 tok/s"
      ],
      "parameter_count": "15.7B",
      "params_b": 15.71,
      "provider": "DeepSeek",
      "release_date": null,
      "run_mode": "MoE",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 86.7,
      "score_components": {
        "context": 100.0,
        "fit": 71.0,
        "quality": 80.0,
        "speed": 100.0
      },
      "total_memory_gb": 8.13,
      "use_case": "General purpose",
      "utilization_pct": 13.8
    },
    {
      "best_quant": "Q4_K_M",
      "category": "General",
      "context_length": 128000,
      "disk_size_gb": 4.84,
      "estimated_tps": 185.5,
      "fit_level": "Good",
      "gguf_sources": [
        {
          "provider": "unsloth",
          "repo": "unsloth/LFM2-8B-A1B-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 6.0,
      "memory_required_gb": 4.3,
      "moe_offloaded_gb": null,
      "name": "LiquidAI/LFM2-8B-A1B",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 128000; use --max-context to override)",
        "GPU: model loaded into VRAM",
        "MoE: all 32 experts loaded in VRAM (optimal)",
        "Baseline estimated speed: 185.5 tok/s"
      ],
      "parameter_count": "8.3B",
      "params_b": 8.34,
      "provider": "Liquid AI",
      "release_date": "2025-10-07",
      "run_mode": "GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 86.5,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 70.0,
        "speed": 100.0
      },
      "total_memory_gb": 4.3,
      "use_case": "General purpose text generation",
      "utilization_pct": 71.7
    },
    {
      "best_quant": "AWQ-4bit",
      "category": "General",
      "context_length": 262144,
      "disk_size_gb": 7.37,
      "estimated_tps": 230.0,
      "fit_level": "Good",
      "gguf_sources": [],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 6.0,
      "memory_required_gb": 0.5,
      "moe_offloaded_gb": 6.39,
      "name": "cyankiwi/Qwen3-Next-80B-A3B-Thinking-AWQ-4bit",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 262144; use --max-context to override)",
        "MoE: 10/512 experts active in VRAM (0.5 GB) at Q2_K",
        "Inactive experts offloaded to system RAM (4.7 GB)",
        "Baseline estimated speed: 230.0 tok/s"
      ],
      "parameter_count": "14.7B",
      "params_b": 14.74,
      "provider": "cyankiwi",
      "release_date": null,
      "run_mode": "MoE",
      "runtime": "vLLM",
      "runtime_label": "vLLM",
      "score": 86.5,
      "score_components": {
        "context": 100.0,
        "fit": 66.7,
        "quality": 81.0,
        "speed": 100.0
      },
      "total_memory_gb": 6.89,
      "use_case": "General purpose",
      "utilization_pct": 8.3
    },
    {
      "best_quant": "Q4_K_M",
      "category": "General",
      "context_length": 8192,
      "disk_size_gb": 8.3,
      "estimated_tps": 137.2,
      "fit_level": "Good",
      "gguf_sources": [],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 6.0,
      "memory_required_gb": 0.61,
      "moe_offloaded_gb": 6.86,
      "name": "Qwen/Qwen1.5-MoE-A2.7B",
      "notes": [
        "MoE: 4/60 experts active in VRAM (0.6 GB) at Q2_K",
        "Inactive experts offloaded to system RAM (4.4 GB)",
        "Baseline estimated speed: 137.2 tok/s"
      ],
      "parameter_count": "14.3B",
      "params_b": 14.32,
      "provider": "Alibaba",
      "release_date": null,
      "run_mode": "MoE",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 85.8,
      "score_components": {
        "context": 100.0,
        "fit": 68.2,
        "quality": 79.0,
        "speed": 100.0
      },
      "total_memory_gb": 7.47,
      "use_case": "General purpose",
      "utilization_pct": 10.3
    },
    {
      "best_quant": "Q4_K_M",
      "category": "General",
      "context_length": 40960,
      "disk_size_gb": 9.04,
      "estimated_tps": 130.6,
      "fit_level": "Good",
      "gguf_sources": [],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 6.0,
      "memory_required_gb": 0.65,
      "moe_offloaded_gb": 7.5,
      "name": "nvidia/Qwen3-30B-A3B-NVFP4",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 40960; use --max-context to override)",
        "MoE: 8/128 experts active in VRAM (0.6 GB) at Q2_K",
        "Inactive experts offloaded to system RAM (4.8 GB)",
        "Baseline estimated speed: 130.6 tok/s"
      ],
      "parameter_count": "15.6B",
      "params_b": 15.58,
      "provider": "nvidia",
      "release_date": null,
      "run_mode": "MoE",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 85.8,
      "score_components": {
        "context": 100.0,
        "fit": 68.6,
        "quality": 79.0,
        "speed": 100.0
      },
      "total_memory_gb": 8.14,
      "use_case": "General purpose",
      "utilization_pct": 10.8
    }
  ],
  "system": {
    "available_ram_gb": 5.09,
    "backend": "CUDA",
    "cpu_cores": 20,
    "cpu_name": "13th Gen Intel(R) Core(TM) i7-13700H",
    "gpu_count": 1,
    "gpu_name": "NVIDIA GeForce RTX 4050 Laptop GPU",
    "gpu_vram_gb": 6.0,
    "gpus": [
      {
        "backend": "CUDA",
        "count": 1,
        "name": "NVIDIA GeForce RTX 4050 Laptop GPU",
        "unified_memory": false,
        "vram_gb": 6.0
      },
      {
        "backend": "Vulkan",
        "count": 1,
        "name": "Intel(R) Iris(R) Xe Graphics (RPL-P)",
        "unified_memory": false,
        "vram_gb": null
      }
    ],
    "has_gpu": true,
    "total_ram_gb": 15.18,
    "unified_memory": false
  }
}
```


| model | score | fit | run_mode | tok/s est. |
|---|---|---|---|---|
| deepseek-ai/DeepSeek-V2-Lite | 86.7 | Good | MoE | 101.9 |
| LiquidAI/LFM2-8B-A1B | 86.5 | Good | GPU | 185.5 |
| cyankiwi/Qwen3-Next-80B-A3B-Thinking-AWQ-4bit | 86.5 | Good | MoE | 230.0 |
| Qwen/Qwen1.5-MoE-A2.7B | 85.8 | Good | MoE | 137.2 |
| nvidia/Qwen3-30B-A3B-NVFP4 | 85.8 | Good | MoE | 130.6 |

## llmfit candidates — this box, CPU-only (`--memory 0`)

### llmfit --memory 0 recommend -n 5 --use-case general

`$ llmfit --json --memory 0 recommend -n 5 --use-case general` — ok

```
{
  "models": [
    {
      "best_quant": "Q4_K_M",
      "category": "General",
      "context_length": 262144,
      "disk_size_gb": 3.7,
      "estimated_tps": 273.7,
      "fit_level": "Good",
      "gguf_sources": [],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 5.24,
      "memory_required_gb": 3.6,
      "moe_offloaded_gb": null,
      "name": "apolo13x/Qwen3.5-35B-A3B-quantized.w4a16",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 262144; use --max-context to override)",
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Baseline estimated speed: 273.7 tok/s"
      ],
      "parameter_count": "6.4B",
      "params_b": 6.38,
      "provider": "apolo13x",
      "release_date": null,
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 80.7,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 57.0,
        "speed": 100.0
      },
      "total_memory_gb": 3.6,
      "use_case": "General purpose",
      "utilization_pct": 68.7
    },
    {
      "best_quant": "Q3_K_M",
      "category": "General",
      "context_length": 128000,
      "disk_size_gb": 4.0,
      "estimated_tps": 100.8,
      "fit_level": "Marginal",
      "gguf_sources": [
        {
          "provider": "unsloth",
          "repo": "unsloth/LFM2-8B-A1B-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 5.24,
      "memory_required_gb": 4.7,
      "moe_offloaded_gb": null,
      "name": "LiquidAI/LFM2-8B-A1B",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 128000; use --max-context to override)",
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Best quantization for hardware: Q3_K_M (model default: Q4_K_M)",
        "Baseline estimated speed: 100.8 tok/s"
      ],
      "parameter_count": "8.3B",
      "params_b": 8.34,
      "provider": "Liquid AI",
      "release_date": "2025-10-07",
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 80.7,
      "score_components": {
        "context": 100.0,
        "fit": 70.0,
        "quality": 67.0,
        "speed": 100.0
      },
      "total_memory_gb": 4.7,
      "use_case": "General purpose text generation",
      "utilization_pct": 89.7
    },
    {
      "best_quant": "Q8_0",
      "category": "General",
      "context_length": 4096,
      "disk_size_gb": 3.54,
      "estimated_tps": 119.5,
      "fit_level": "Good",
      "gguf_sources": [
        {
          "provider": "mradermacher",
          "repo": "mradermacher/PowerMoE-3b-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 5.24,
      "memory_required_gb": 1.9,
      "moe_offloaded_gb": null,
      "name": "ibm-research/PowerMoE-3b",
      "notes": [
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Best quantization for hardware: Q8_0 (model default: Q4_K_M)",
        "Baseline estimated speed: 119.5 tok/s"
      ],
      "parameter_count": "3.4B",
      "params_b": 3.37,
      "provider": "ibm-research",
      "release_date": null,
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 80.4,
      "score_components": {
        "context": 100.0,
        "fit": 89.0,
        "quality": 60.0,
        "speed": 100.0
      },
      "total_memory_gb": 1.9,
      "use_case": "General purpose",
      "utilization_pct": 36.3
    },
    {
      "best_quant": "Q4_K_M",
      "category": "General",
      "context_length": 131072,
      "disk_size_gb": 4.02,
      "estimated_tps": 144.2,
      "fit_level": "Good",
      "gguf_sources": [
        {
          "provider": "unsloth",
          "repo": "unsloth/granite-4.0-h-tiny-GGUF"
        },
        {
          "provider": "mradermacher",
          "repo": "mradermacher/granite-4.0-h-tiny-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 5.24,
      "memory_required_gb": 3.9,
      "moe_offloaded_gb": null,
      "name": "ibm-granite/granite-4.0-h-tiny",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 131072; use --max-context to override)",
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Baseline estimated speed: 144.2 tok/s"
      ],
      "parameter_count": "6.9B",
      "params_b": 6.94,
      "provider": "ibm-granite",
      "release_date": "2025-09-16",
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 79.8,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 55.0,
        "speed": 100.0
      },
      "total_memory_gb": 3.9,
      "use_case": "Lightweight, edge deployment",
      "utilization_pct": 74.4
    },
    {
      "best_quant": "Q8_0",
      "category": "General",
      "context_length": 4096,
      "disk_size_gb": 3.18,
      "estimated_tps": 31.9,
      "fit_level": "Good",
      "gguf_sources": [],
      "installed": false,
      "is_moe": false,
      "license": null,
      "memory_available_gb": 5.24,
      "memory_required_gb": 3.78,
      "moe_offloaded_gb": null,
      "name": "google/paligemma2-3b-mix-224",
      "notes": [
        "GPU: insufficient VRAM, spilling to system RAM",
        "Performance will be significantly reduced",
        "Best quantization for hardware: Q8_0 (model default: Q4_K_M)",
        "Baseline estimated speed: 31.9 tok/s"
      ],
      "parameter_count": "3.0B",
      "params_b": 3.03,
      "provider": "Google",
      "release_date": null,
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 76.4,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 61.0,
        "speed": 79.8
      },
      "total_memory_gb": 3.78,
      "use_case": "General purpose",
      "utilization_pct": 72.2
    }
  ],
  "system": {
    "available_ram_gb": 5.24,
    "backend": "CUDA",
    "cpu_cores": 20,
    "cpu_name": "13th Gen Intel(R) Core(TM) i7-13700H",
    "gpu_count": 1,
    "gpu_name": "NVIDIA GeForce RTX 4050 Laptop GPU",
    "gpu_vram_gb": 0.0,
    "gpus": [
      {
        "backend": "CUDA",
        "count": 1,
        "name": "NVIDIA GeForce RTX 4050 Laptop GPU",
        "unified_memory": false,
        "vram_gb": 0.0
      },
      {
        "backend": "Vulkan",
        "count": 1,
        "name": "Intel(R) Iris(R) Xe Graphics (RPL-P)",
        "unified_memory": false,
        "vram_gb": null
      }
    ],
    "has_gpu": true,
    "total_ram_gb": 15.18,
    "unified_memory": false
  }
}
```


| model | score | fit | run_mode | tok/s est. |
|---|---|---|---|---|
| apolo13x/Qwen3.5-35B-A3B-quantized.w4a16 | 80.7 | Good | CPU+GPU | 273.7 |
| LiquidAI/LFM2-8B-A1B | 80.7 | Marginal | CPU+GPU | 100.8 |
| ibm-research/PowerMoE-3b | 80.4 | Good | CPU+GPU | 119.5 |
| ibm-granite/granite-4.0-h-tiny | 79.8 | Good | CPU+GPU | 144.2 |
| google/paligemma2-3b-mix-224 | 76.4 | Good | CPU+GPU | 31.9 |

## llmfit plan — Qwen/Qwen3.5-27B on Tiiny AI Pocket Lab (80G unified RAM, 12-core ARM, no discrete GPU)

### llmfit plan

`$ llmfit --json --ram 80G --cpu-cores 12 --memory 0 plan Qwen/Qwen3.5-27B --context 8192` — ok

```
{
  "estimate_notice": "Estimate-based output using current llmfit fit/speed heuristics; not an exact benchmark.",
  "model_name": "Qwen/Qwen3.5-27B",
  "provider": "Alibaba",
  "context": 8192,
  "quantization": "Q4_K_M",
  "target_tps": null,
  "minimum": {
    "vram_gb": 18.43391187442227,
    "ram_gb": 8.0,
    "cpu_cores": 4
  },
  "recommended": {
    "vram_gb": 25.9,
    "ram_gb": 12.0,
    "cpu_cores": 8
  },
  "run_paths": [
    {
      "path": "gpu",
      "feasible": true,
      "minimum": {
        "vram_gb": 18.43391187442227,
        "ram_gb": 8.0,
        "cpu_cores": 4
      },
      "recommended": {
        "vram_gb": 25.9,
        "ram_gb": 12.0,
        "cpu_cores": 8
      },
      "estimated_tps": 9.106803308927335,
      "fit_level": "Marginal",
      "notes": [
        "Estimated from quant/context memory and fit headroom thresholds"
      ]
    },
    {
      "path": "cpu_offload",
      "feasible": true,
      "minimum": {
        "vram_gb": 2.0,
        "ram_gb": 18.43391187442227,
        "cpu_cores": 4
      },
      "recommended": {
        "vram_gb": 4.0,
        "ram_gb": 22.120694249306727,
        "cpu_cores": 8
      },
      "estimated_tps": 4.553401654463667,
      "fit_level": "Marginal",
      "notes": [
        "RAM is the primary memory pool for CPU offload"
      ]
    },
    {
      "path": "cpu_only",
      "feasible": true,
      "minimum": {
        "vram_gb": null,
        "ram_gb": 18.43391187442227,
        "cpu_cores": 4
      },
      "recommended": {
        "vram_gb": null,
        "ram_gb": 22.120694249306727,
        "cpu_cores": 8
      },
      "estimated_tps": 2.897619234658698,
      "fit_level": "Marginal",
      "notes": [
        "CPU-only fit is always capped at Marginal in current heuristics"
      ]
    }
  ],
  "current": {
    "fit_level": "Marginal",
    "run_mode": "CpuOnly",
    "estimated_tps": 3.187381158124568
  },
  "upgrade_deltas": [
    {
      "resource": "vram_gb",
      "add_gb": 18.43391187442227,
      "add_cores": null,
      "target_fit": "Good",
      "path": "gpu",
      "description": "+18.4 GB VRAM -> Good"
    },
    {
      "resource": "vram_gb",
      "add_gb": 25.9,
      "add_cores": null,
      "target_fit": "Perfect",
      "path": "gpu",
      "description": "+25.9 GB VRAM -> Perfect"
    }
  ]
}
```

## Presets

| Tier | Top candidate |
|---|---|
| This box — CPU tier (no GPU offload) | apolo13x/Qwen3.5-35B-A3B-quantized.w4a16 (Good, ~273.7 tok/s) |
| This box — GPU tier (RTX 4050, 6 GB) | deepseek-ai/DeepSeek-V2-Lite (Good, ~101.9 tok/s) |
| Tiiny AI Pocket Lab tier — 80GB unified LPDDR5X, 12-core ARM, ~190 TOPS NPU | Qwen/Qwen3.5-27B — Marginal fit, CpuOnly, ~3.19 tok/s (llmfit cpu_only heuristic; the device's ~190 TOPS NPU is not modeled, so this is a floor, not a ceiling) |
