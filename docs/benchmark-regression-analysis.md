# AI Benchmark Regression Analysis Example (1019 vs 1021)

- Baseline: `examples/ai_benchmark/benchmark-summary-1019.json` (2026-10-19, testMetadata.id `20261019081933`)
- Candidate: `examples/ai_benchmark/benchmark-summary-1021.json` (2026-10-21, testMetadata.id `20261021043945`)
- Case: Qwen/Qwen3.5-9B, `vllm_bench-serve_image-text-to-text`, 1x GPU (AMD Ryzen AI MAX+ 395 / Radeon 8060S, 123 GiB RAM); both runs `passed`

## Verdict

**No performance regression; broad performance improvement** (optimal concurrency remains 15; c=16 still exceeds the 1000 ms TTFT SLO in both runs).

| Metric (main bench c=15, 150 prompts) | 1019 baseline | 1021 candidate | Change |
|---|---|---|---|
| median_ttft_ms | 6453.51 | 3486.55 | **-46.0%** |
| median_itl_ms | 102.85 | 89.06 | **-13.4%** |
| median_tpot_ms | 113.32 | 99.91 | **-11.8%** |
| output_token_throughput_tok_s | 76.23 | 86.94 | **+14.0%** |

| Metric (single request c=1, 100 prompts) | 1019 baseline | 1021 candidate | Change |
|---|---|---|---|
| median_ttft_ms | 375.65 | 346.11 | -7.9% |
| median_itl_ms | 80.12 | 74.30 | -7.3% |
| median_tpot_ms | 80.12 | 74.28 | -7.3% |
| output_token_throughput_tok_s | 12.09 | 13.09 | +8.3% |

The guidellm concurrency-search trials (c=8/12/14/15/16) improved in TTFT / ITL / TPOT across the board (roughly 6%-20%).

## Preliminary root-cause analysis

**The only significant variable is the container image / software stack switch**; everything else is identical:

- Identical items (ruled out):
  - Hardware: `hardwareConfigs` identical (CPU / GPU / RAM / hostname)
  - System: `softwareConfigs` (Ubuntu 24.04.4 LTS, kernel 6.17.0-1032-oem)
  - Model & workload: `Qwen/Qwen3.5-9B`; `client_command` / `server_command` are verbatim identical (max_model_len 14410, max-num-seqs 10, gpu_mem_util 0.9, prefix caching disabled, seed 42, random-mm 512/128, one 256x256 image, etc.)
- Changed items (software stack):

| Item | 1019 baseline | 1021 candidate |
|---|---|---|
| Image | `rocm/vllm:rocm10.0.0_ubuntu24.04_py3.14_pytorch_2.12.0_vllm_0.27.0` | `rocm/pytorch:pytorch-nightly-latest` |
| vLLM | 0.27.1.dev5+gf46a9dfe2 | 0.32.1rc1.dev165+g88077b746 |
| PyTorch | 2.12.0+rocm10.0.0 | 2.16.0a0+git210bb7c |
| transformers | 5.16.1 | 5.20.2 |
| triton | 3.8.0+git4cff872c.rocm10.0.0 | 3.7.1+git0263a6a6.rocm7.14.0 |
| HIP runtime | 7.15.26333 | 7.14.60850 |
| Python | 3.14.7 | 3.12.3 |
| aiter | 0.1.20.post1 (enabled) | disabled (`aiter_available=false`) |

- Attribution: the improvement most likely comes from the **newer vLLM (0.32.x dev) + PyTorch nightly** scheduler / kernel / memory-management changes. aiter is disabled in 1021, so the gain is not from aiter. The Python / ROCm / HIP version strings look "lower", but they come from a different build lineage (official vllm rocm10 image vs pytorch-nightly image) and cannot be compared by version number alone.
- Minor non-regression change: available KV cache 37.0 -> 36.72 GiB (-0.8%, 1.067M -> 1.059M tokens), negligible and did not affect optimal concurrency; it reflects a slightly different memory footprint of the new stack, not a regression.

## Automated verdict

`report-agent regression examples/ai_benchmark/benchmark-summary-1019.json examples/ai_benchmark/benchmark-summary-1021.json` returns `verdict: no_regression` with `confidence: low` (floating `pytorch-nightly-latest` image; trial-level `successful_requests` differ at concurrency `[12, 14, 15, 16]`), the metric table above (all main metrics `improved`), attribution (`changed_items`: image, software stack, `extra`; `ruled_out_items`: `hardwareConfigs`, `softwareConfigs`, `commands`, `parameters`) and verification steps (pin the image, rerun, isolate variables). Thresholds follow `docs/ticket-management-best-practices.md` §9 (3% record / 5% warning / 10% regression / 20% alert). A `regression` verdict can be filed as a Template A ticket with `--file`.

## Data limitations

- In the guidellm concurrency-search trials, 1019 finished only 90/100 requests within the 120 s probe window (c=12-16) while 1021 finished 100/100, so trial-level throughput / rps are not perfectly comparable (the main c=15 bench uses a fixed 150 prompts and is directly comparable, with the same direction).
- 1021 is missing `prefix_cache_hit_rate_percent` (baseline 0.0; both explicitly disable prefix caching, so impact is negligible).
- One run per configuration, no variance data; 1021 uses a floating nightly image. To confirm attribution, pin the image version and repeat 3 times.
