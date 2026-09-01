# Hardware profile

Generated 2026-09-01 17:53 UTC by `machine/scripts/profile_hardware.py`. Every value below is quoted from a command run at generation time, failures included.

## Detection tools

### fastfetch

not installed — skipped.

### inxi

not installed — skipped.

## GPU

### nvidia-smi

`$ nvidia-smi` — exit 9

```
NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver. Make sure that the latest NVIDIA driver is installed and running.
```

## Memory

### free

`$ free -h` — ok

```
total        used        free      shared  buff/cache   available
Mem:            15Gi       8.2Gi       2.5Gi       1.1Gi       5.9Gi       7.0Gi
Swap:          8.0Gi       3.3Gi       4.7Gi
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
CPU(s) scaling MHz:                      37%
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
      "context_length": 131072,
      "disk_size_gb": 12.48,
      "estimated_tps": 61.3,
      "fit_level": "Good",
      "gguf_sources": [
        {
          "provider": "unsloth",
          "repo": "unsloth/gpt-oss-20b-GGUF"
        },
        {
          "provider": "ggml-org",
          "repo": "ggml-org/gpt-oss-20b-GGUF"
        },
        {
          "provider": "mradermacher",
          "repo": "mradermacher/gpt-oss-20b-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 8.0,
      "memory_required_gb": 1.38,
      "moe_offloaded_gb": 9.66,
      "name": "openai/gpt-oss-20b",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 131072; use --max-context to override)",
        "MoE: 4/32 experts active in VRAM (1.4 GB) at Q2_K",
        "Inactive experts offloaded to system RAM (6.2 GB)",
        "Baseline estimated speed: 61.3 tok/s"
      ],
      "parameter_count": "21.5B",
      "params_b": 21.51,
      "provider": "openai",
      "release_date": null,
      "run_mode": "MoE",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 88.9,
      "score_components": {
        "context": 100.0,
        "fit": 73.8,
        "quality": 84.0,
        "speed": 100.0
      },
      "total_memory_gb": 11.04,
      "use_case": "General purpose",
      "utilization_pct": 17.2
    },
    {
      "best_quant": "Q6_K",
      "category": "General",
      "context_length": 128000,
      "disk_size_gb": 6.67,
      "estimated_tps": 153.3,
      "fit_level": "Perfect",
      "gguf_sources": [
        {
          "provider": "unsloth",
          "repo": "unsloth/LFM2-8B-A1B-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 8.0,
      "memory_required_gb": 4.3,
      "moe_offloaded_gb": null,
      "name": "LiquidAI/LFM2-8B-A1B",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 128000; use --max-context to override)",
        "GPU: model loaded into VRAM",
        "MoE: all 32 experts loaded in VRAM (optimal)",
        "Best quantization for hardware: Q6_K (model default: Q4_K_M)",
        "Baseline estimated speed: 153.3 tok/s"
      ],
      "parameter_count": "8.3B",
      "params_b": 8.34,
      "provider": "Liquid AI",
      "release_date": "2025-10-07",
      "run_mode": "GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 88.3,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 74.0,
        "speed": 100.0
      },
      "total_memory_gb": 4.3,
      "use_case": "General purpose text generation",
      "utilization_pct": 53.8
    },
    {
      "best_quant": "Q5_K_M",
      "category": "General",
      "context_length": 8192,
      "disk_size_gb": 6.37,
      "estimated_tps": 324.2,
      "fit_level": "Good",
      "gguf_sources": [
        {
          "provider": "mradermacher",
          "repo": "mradermacher/academic-ds-9B-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 8.0,
      "memory_required_gb": 4.8,
      "moe_offloaded_gb": null,
      "name": "ByteDance-Seed/academic-ds-9B",
      "notes": [
        "GPU: model loaded into VRAM",
        "MoE: all 256 experts loaded in VRAM (optimal)",
        "Best quantization for hardware: Q5_K_M (model default: Q4_K_M)",
        "Baseline estimated speed: 324.2 tok/s"
      ],
      "parameter_count": "9.4B",
      "params_b": 9.37,
      "provider": "bytedance-seed",
      "release_date": null,
      "run_mode": "GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 87.9,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 73.0,
        "speed": 100.0
      },
      "total_memory_gb": 4.8,
      "use_case": "General purpose",
      "utilization_pct": 60.0
    },
    {
      "best_quant": "AWQ-4bit",
      "category": "General",
      "context_length": 40960,
      "disk_size_gb": 4.1,
      "estimated_tps": 35.5,
      "fit_level": "Perfect",
      "gguf_sources": [],
      "installed": false,
      "is_moe": false,
      "license": null,
      "memory_available_gb": 8.0,
      "memory_required_gb": 5.13,
      "moe_offloaded_gb": null,
      "name": "Qwen/Qwen3-8B-AWQ",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 40960; use --max-context to override)",
        "Insufficient VRAM and system RAM",
        "Need 4.2 GB VRAM or 4.6 GB system RAM",
        "Baseline estimated speed: 35.5 tok/s"
      ],
      "parameter_count": "8.2B",
      "params_b": 8.19,
      "provider": "Alibaba",
      "release_date": null,
      "run_mode": "GPU",
      "runtime": "vLLM",
      "runtime_label": "vLLM",
      "score": 84.9,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 74.0,
        "speed": 88.6
      },
      "total_memory_gb": 5.13,
      "use_case": "General purpose",
      "utilization_pct": 64.2
    },
    {
      "best_quant": "AWQ-4bit",
      "category": "General",
      "context_length": 262144,
      "disk_size_gb": 7.37,
      "estimated_tps": 287.5,
      "fit_level": "Marginal",
      "gguf_sources": [],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 8.0,
      "memory_required_gb": 7.5,
      "moe_offloaded_gb": null,
      "name": "cyankiwi/Qwen3-Next-80B-A3B-Thinking-AWQ-4bit",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 262144; use --max-context to override)",
        "GPU: model loaded into VRAM",
        "MoE: all 512 experts loaded in VRAM (optimal)",
        "Baseline estimated speed: 287.5 tok/s"
      ],
      "parameter_count": "14.7B",
      "params_b": 14.74,
      "provider": "cyankiwi",
      "release_date": null,
      "run_mode": "GPU",
      "runtime": "vLLM",
      "runtime_label": "vLLM",
      "score": 84.0,
      "score_components": {
        "context": 100.0,
        "fit": 50.0,
        "quality": 81.0,
        "speed": 100.0
      },
      "total_memory_gb": 7.5,
      "use_case": "General purpose",
      "utilization_pct": 93.8
    }
  ],
  "system": {
    "available_ram_gb": 7.01,
    "backend": "CUDA",
    "cpu_cores": 20,
    "cpu_name": "13th Gen Intel(R) Core(TM) i7-13700H",
    "gpu_count": 1,
    "gpu_name": "GeForce RTX 4050 Max-Q / Mobile",
    "gpu_vram_gb": 8.0,
    "gpus": [
      {
        "backend": "CUDA",
        "count": 1,
        "name": "GeForce RTX 4050 Max-Q / Mobile",
        "unified_memory": false,
        "vram_gb": 8.0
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
| openai/gpt-oss-20b | 88.9 | Good | MoE | 61.3 |
| LiquidAI/LFM2-8B-A1B | 88.3 | Perfect | GPU | 153.3 |
| ByteDance-Seed/academic-ds-9B | 87.9 | Good | GPU | 324.2 |
| Qwen/Qwen3-8B-AWQ | 84.9 | Perfect | GPU | 35.5 |
| cyankiwi/Qwen3-Next-80B-A3B-Thinking-AWQ-4bit | 84.0 | Marginal | GPU | 287.5 |

## llmfit candidates — this box, CPU-only (`--memory 0`)

### llmfit --memory 0 recommend -n 5 --use-case general

`$ llmfit --json --memory 0 recommend -n 5 --use-case general` — ok

```
{
  "models": [
    {
      "best_quant": "Q5_K_M",
      "category": "General",
      "context_length": 128000,
      "disk_size_gb": 5.67,
      "estimated_tps": 80.7,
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
      "memory_available_gb": 7.49,
      "memory_required_gb": 4.7,
      "moe_offloaded_gb": null,
      "name": "LiquidAI/LFM2-8B-A1B",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 128000; use --max-context to override)",
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Best quantization for hardware: Q5_K_M (model default: Q4_K_M)",
        "Baseline estimated speed: 80.7 tok/s"
      ],
      "parameter_count": "8.3B",
      "params_b": 8.34,
      "provider": "Liquid AI",
      "release_date": "2025-10-07",
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 87.9,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 73.0,
        "speed": 100.0
      },
      "total_memory_gb": 4.7,
      "use_case": "General purpose text generation",
      "utilization_pct": 62.7
    },
    {
      "best_quant": "Q5_K_M",
      "category": "General",
      "context_length": 8192,
      "disk_size_gb": 6.37,
      "estimated_tps": 162.1,
      "fit_level": "Good",
      "gguf_sources": [
        {
          "provider": "mradermacher",
          "repo": "mradermacher/academic-ds-9B-GGUF"
        }
      ],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 7.49,
      "memory_required_gb": 5.2,
      "moe_offloaded_gb": null,
      "name": "ByteDance-Seed/academic-ds-9B",
      "notes": [
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Best quantization for hardware: Q5_K_M (model default: Q4_K_M)",
        "Baseline estimated speed: 162.1 tok/s"
      ],
      "parameter_count": "9.4B",
      "params_b": 9.37,
      "provider": "bytedance-seed",
      "release_date": null,
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 87.9,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 73.0,
        "speed": 100.0
      },
      "total_memory_gb": 5.2,
      "use_case": "General purpose",
      "utilization_pct": 69.4
    },
    {
      "best_quant": "Q6_K",
      "category": "General",
      "context_length": 262144,
      "disk_size_gb": 5.1,
      "estimated_tps": 226.1,
      "fit_level": "Good",
      "gguf_sources": [],
      "installed": false,
      "is_moe": true,
      "license": null,
      "memory_available_gb": 7.49,
      "memory_required_gb": 3.6,
      "moe_offloaded_gb": null,
      "name": "apolo13x/Qwen3.5-35B-A3B-quantized.w4a16",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 262144; use --max-context to override)",
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Best quantization for hardware: Q6_K (model default: Q4_K_M)",
        "Baseline estimated speed: 226.1 tok/s"
      ],
      "parameter_count": "6.4B",
      "params_b": 6.38,
      "provider": "apolo13x",
      "release_date": null,
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 82.2,
      "score_components": {
        "context": 100.0,
        "fit": 98.4,
        "quality": 61.0,
        "speed": 100.0
      },
      "total_memory_gb": 3.6,
      "use_case": "General purpose",
      "utilization_pct": 48.0
    },
    {
      "best_quant": "Q6_K",
      "category": "General",
      "context_length": 131072,
      "disk_size_gb": 5.55,
      "estimated_tps": 119.1,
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
      "memory_available_gb": 7.49,
      "memory_required_gb": 3.9,
      "moe_offloaded_gb": null,
      "name": "ibm-granite/granite-4.0-h-tiny",
      "notes": [
        "Context capped at 8192 tokens for estimation (model supports up to 131072; use --max-context to override)",
        "MoE: insufficient VRAM for expert offloading",
        "Spilling entire model to system RAM",
        "Performance will be significantly reduced",
        "Best quantization for hardware: Q6_K (model default: Q4_K_M)",
        "Baseline estimated speed: 119.1 tok/s"
      ],
      "parameter_count": "6.9B",
      "params_b": 6.94,
      "provider": "ibm-granite",
      "release_date": "2025-09-16",
      "run_mode": "CPU+GPU",
      "runtime": "llama.cpp",
      "runtime_label": "llama.cpp",
      "score": 81.6,
      "score_components": {
        "context": 100.0,
        "fit": 100.0,
        "quality": 59.0,
        "speed": 100.0
      },
      "total_memory_gb": 3.9,
      "use_case": "Lightweight, edge deployment",
      "utilization_pct": 52.0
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
      "memory_available_gb": 7.49,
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
      "score": 79.0,
      "score_components": {
        "context": 100.0,
        "fit": 80.3,
        "quality": 60.0,
        "speed": 100.0
      },
      "total_memory_gb": 1.9,
      "use_case": "General purpose",
      "utilization_pct": 25.4
    }
  ],
  "system": {
    "available_ram_gb": 7.49,
    "backend": "CUDA",
    "cpu_cores": 20,
    "cpu_name": "13th Gen Intel(R) Core(TM) i7-13700H",
    "gpu_count": 1,
    "gpu_name": "GeForce RTX 4050 Max-Q / Mobile",
    "gpu_vram_gb": 0.0,
    "gpus": [
      {
        "backend": "CUDA",
        "count": 1,
        "name": "GeForce RTX 4050 Max-Q / Mobile",
        "unified_memory": false,
        "vram_gb": 0.0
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
| LiquidAI/LFM2-8B-A1B | 87.9 | Good | CPU+GPU | 80.7 |
| ByteDance-Seed/academic-ds-9B | 87.9 | Good | CPU+GPU | 162.1 |
| apolo13x/Qwen3.5-35B-A3B-quantized.w4a16 | 82.2 | Good | CPU+GPU | 226.1 |
| ibm-granite/granite-4.0-h-tiny | 81.6 | Good | CPU+GPU | 119.1 |
| ibm-research/PowerMoE-3b | 79.0 | Good | CPU+GPU | 119.5 |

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
| This box — CPU tier, now (nvidia-smi driver call failing; see GPU section above) | LiquidAI/LFM2-8B-A1B (Good, ~80.7 tok/s) |
| This box — GPU tier, once the driver call works (RTX 4050; llmfit's own hardware detection already sees it independent of nvidia-smi) | openai/gpt-oss-20b (Good, ~61.3 tok/s) |
| Tiiny AI Pocket Lab tier — 80GB unified LPDDR5X, 12-core ARM, ~190 TOPS NPU | Qwen/Qwen3.5-27B — Marginal fit, CpuOnly, ~3.19 tok/s (llmfit cpu_only heuristic; the device's ~190 TOPS NPU is not modeled, so this is a floor, not a ceiling) |
