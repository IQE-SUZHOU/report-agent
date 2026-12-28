---
name: regression-analysis
description: Decide whether test results or AI benchmark data show a performance regression relative to a baseline, and give a preliminary root-cause analysis. Use when comparing two benchmark summaries (baseline vs candidate) or when judging duplicate/recurring defects in summary test reports.
---

# Regression Analysis

## Scenario A: AI benchmark performance regression judgment

### Input

Two `benchmark-summary-*.json` files with the same structure: baseline (earlier date) and candidate (later date).
Example: `examples/ai_benchmark/benchmark-summary-1019.json` (baseline) and `benchmark-summary-1021.json` (candidate).

### Procedure

1. **Comparability check**: `test_case_name` / `suite_name` / `model_name` / `task_type` / `framework` / `framework_mode` / `parameters` (input-len, output-len, maximum_request_concurrency) must match; otherwise the verdict can only be `inconclusive`
2. **Pair test cases**: match baseline and candidate `test_results` by `(model_name, task_type, framework_mode, index, maximum_request_concurrency)`
3. **Metric direction and thresholds** (`performance_metrics`):
   - Latency (lower is better): `median_ttft_ms`, `median_itl_ms`, `median_tpot_ms`
   - Throughput (higher is better): `output_token_throughput_tok_s`
   - Any main metric on the main bench degrading >= 5% is a warning, >= 10% is a regression; a single minor fluctuation alone is not a regression
4. **Supporting evidence**:
   - Direction consistency across `extra.optimal_concurrency_search.trials`
   - Whether `optimal_concurrency` dropped (under the TTFT SLO constraint)
   - `resource_metrics.available_kv_cache_gib` / `gpu_kv_cache_tokens`: flag only when capacity drops > 5%
   - `successful_requests` / `errored_requests` / `elapsed_s`: different completed request counts inside the probe window mean slightly different measurement conditions; note it
5. **Verdict**: `regression` / `no_regression` / `inconclusive` + a metric comparison table (baseline, candidate, percent change) + evidence items

### Preliminary root-cause analysis (diff checklist)

List only items that **actually changed** as candidate causes, and explicitly list the identical items that were ruled out:

- Hardware: `hardwareConfigs` (CPU / GPU / RAM / hostname)
- System: `softwareConfigs.platform` (OS / kernel), `driver`
- Container & software stack: `container_info.image_name`, `software_version` (vllm / torch / transformers / triton / python / rocm), `extra` (`hip_runtime_version`, `aiter_available`, `aiter_version`, `prefix_cache_hit_rate_percent`)
- Workload config: `commands.client_command` / `commands.server_command`, `parameters`, `extra.measurement_basis`
- State confidence and verification suggestions (pin the image and rerun, isolate variables one at a time); when the image tag floats (nightly / latest), note that a single run has no variance data

See `docs/benchmark-regression-analysis.md` for a complete worked example.

## Scenario B: defect recurrence / duplicate judgment

- Same fingerprint (`<!-- report-agent:fp=... -->` marker in the ticket description) -> same defect
- Title similarity >= threshold (default 0.82) without component/platform conflict -> likely duplicate
- Actions:
  - Existing ticket reappears in a new report -> `duplicate_commented` (append a recurrence comment, no new ticket)
  - Same report rerun -> `already_recorded` (idempotent, no duplicate comment)
  - Same title in a different environment (component or platform conflict) is not merged
