---
name: regression-analysis
description: Decide whether test results or AI benchmark data show a performance regression relative to a baseline, provide a preliminary root-cause analysis, and produce the structured RegressionVerdict contract and its handoff to ticket filing. Use when comparing two benchmark summaries (baseline vs candidate) or when judging duplicate/recurring defects in summary test reports.
---

# Regression Analysis

## Overview

Compare a baseline and candidate benchmark summary, apply comparability, reliability, and tiered degradation rules, and emit a deterministic `RegressionVerdict`. Map a confirmed regression to a `performance-regression` `Defect` for `report-generation` (Template A), and judge whether a recurring defect matches an existing ticket.

## When to Use

- Two `benchmark-summary-*.json` files with the same structure must be compared (earlier date = baseline, later date = candidate), for example `examples/ai_benchmark/benchmark-summary-1019.json` vs `benchmark-summary-1021.json`.
- A defect in a new summary report must be judged as duplicate / recurring against existing tickets.
- CLI: `report-agent regression <baseline.json> <candidate.json> [--file] [--json]`.

## Authority

Thresholds, priority criteria, and ticket templates live in `docs/ticket-management-best-practices.md` (§5 template A, §7 priority, §9 thresholds). This skill defines the procedure and the structured output contract. Code authority: `harness/langchain/src/report_agent/regression.py` (`compare_benchmarks`, `verdict_to_defect`); worked example: `docs/benchmark-regression-analysis.md`.

## Scenario A: benchmark performance regression

### Procedure

1. **Pair test cases** by `(model_name, task_type, framework_mode, index, maximum_request_concurrency)`; unpaired cases are a comparability issue.
2. **Hard comparability gates** per pair: `test_case_name`, `suite_name`, `model_name`, `task_type`, `framework`, `framework_mode`, `parameters`, `extra.measurement_basis`, and `extra.num_prompts` must match. A pair failing a gate is excluded from metric evaluation; when no comparable pair remains the verdict is `inconclusive`.
3. **Reliability criteria** (first-class): the run `status` must be `passed`, and `errored_requests` must not increase. A configuration that passed in the baseline and fails in the candidate is a `regression` regardless of latency.
4. **Metric direction and degradation** (`metric_table`):
   - Latency (lower is better): `median_ttft_ms`, `median_itl_ms`, `median_tpot_ms`.
   - Throughput (higher is better): `output_token_throughput_tok_s`.
   - degradation = `100 * (current - baseline) / baseline` for latency; reversed for throughput; positive means the candidate is worse.
5. **Tiered thresholds and actions** (mirror best-practices §9; constants `TIER_RECORD=3.0`, `TIER_MONITOR=5.0`, `TIER_RERUN=10.0`, `TIER_ALERT=20.0`):

   | Degradation | Status | Action |
   |---|---|---|
   | Below 3% | record | record the measurement |
   | 3% to below 5% | monitor | monitor subsequent runs |
   | 5% to below 10% | warning | rerun automatically; verdict stays `inconclusive` until confirmed |
   | 10% to below 20% | regression | rerun and file if confirmed |
   | 20% or more | regression (alert) | prioritize investigation |

   Negative degradation beyond 3% is `improved`; otherwise `ok`.
6. **Noise / rerun gate**: a single run per configuration has no variance data -> confidence `low`; a single fluctuation is not a regression; floating image tags (`nightly` / `latest`) must be pinned and repeated; `regression` requires the rerun confirmation step recorded in `verification_steps` before or when filing.
7. **Supporting evidence**: direction consistency across `extra.optimal_concurrency_search.trials`; a mismatch in trial `successful_requests` means trial-level throughput is not directly comparable (caveat only, it does not block main-bench metrics); `optimal_concurrency` change; a `resource_metrics.available_kv_cache_gib` drop > 5% (`KV_CACHE_WARN_THRESHOLD`) is flagged `warning` only and never drives the verdict.
8. **Emit the verdict** per [references/verdict-contract.md](references/verdict-contract.md) using [assets/verdict.example.json](assets/verdict.example.json) as the JSON template.
9. **Handoff to `report-generation` (Template A)** when `verdict` is `regression`:
   - `issue_type` = `performance-regression`.
   - `title` = `[Framework][GPU] <model> <metric> degrades by <pct>%` (metric label in `TTFT` / `ITL` / `TPOT` / `throughput`).
   - `priority` = `high` when the worst degradation is >= 20%, otherwise `medium`.
   - `labels` = `framework:<framework>`, `symptom:latency-increase` or `symptom:throughput-drop` (the pipeline adds `type:performance-regression` and `source:agent`).
   - `test_config` from the candidate run (model, framework, framework_version, rocm_version, hardware, gpu_count, precision, tensor_parallelism, input_length, output_length, concurrency, docker_image); `performance_metrics` from the metric table; `regression_info` (`last_known_good_build`, `first_known_bad_build`, `regression_threshold` = `5% warning / 10% regression`, `reproduction_rate` = `unknown`, `number_of_runs` = `1`).
   - `description` = summary + comparability issues + reliability issues + changed items + ruled out + verification steps; `evidence` = baseline/candidate references; `source_ref` = `<baseline_ref> vs <candidate_ref>`; `signature` = `RegressionVerdict.signature`.
   - Signature template (`regression.build_signature`): `performance-regression | <framework> | <model> | <gpu> | <precision> | tp<TP> | <measurement_basis> | <metric> | <branch>` (empty segments omitted; branch `unknown` omitted).
   - `no_regression` and `inconclusive` are never filed — report only.

### Preliminary root-cause analysis

Use [references/root-cause-checklist.md](references/root-cause-checklist.md): list only items that actually changed as candidate causes, and explicitly list the identical groups that were ruled out. Confidence rubric: `high` requires repeated runs plus a single changed variable; a single run, a floating tag, or co-changed stacks keep confidence `low`.

## Scenario B: defect recurrence / duplicate judgment

- Identity derivation is defined in `failure-analysis`: failure signature -> testcase tuple -> title fingerprint.
- Same fingerprint / signature -> confirmed duplicate.
- Title similarity >= 0.82 (default, `DEDUPE_SIMILARITY_THRESHOLD`) with compatible component/platform -> probable duplicate. The action is an append-only recurrence comment; the ticket is never closed as a duplicate, and triage/review confirms it (best-practices §8: a matching title alone is not enough to merge).
- Component/platform conflict -> not merged (same title in a different environment stays separate).
- Actions:
  - Existing ticket reappears in a new report -> `duplicate_commented` (append a recurrence comment, no new ticket).
  - Same report rerun -> `already_recorded` (idempotent, no duplicate comment).
  - Uncertain matches stay in the review / triage queue.

## Quality Checklist

- [ ] Every pair passed all hard comparability gates or was excluded for a recorded reason.
- [ ] Reliability failures and `errored_requests` increases are recorded and drive `regression`.
- [ ] Tiers follow `TIER_RECORD` / `TIER_MONITOR` / `TIER_RERUN` / `TIER_ALERT`; warning-tier-only stays `inconclusive`.
- [ ] `verdict` is one of `regression` / `no_regression` / `inconclusive`; `confidence` is one of `high` / `medium` / `low`.
- [ ] `changed_items` contains only fields that changed; `ruled_out_items` lists identical groups.
- [ ] `verification_steps` includes the rerun step and the image-pinning step when applicable.
- [ ] Only a `regression` verdict maps to a `Defect` (Template A); `no_regression` / `inconclusive` are report-only.

## Resources

- [references/verdict-contract.md](references/verdict-contract.md): `RegressionVerdict` field contract and enums.
- [references/root-cause-checklist.md](references/root-cause-checklist.md): diff checklist and verification suggestions.
- [assets/verdict.example.json](assets/verdict.example.json): `RegressionVerdict` JSON template.
- [docs/benchmark-regression-analysis.md](../../docs/benchmark-regression-analysis.md): complete worked example.
- Code: `harness/langchain/src/report_agent/regression.py` (`compare_benchmarks`, `verdict_to_defect`).
