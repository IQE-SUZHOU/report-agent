# RegressionVerdict contract

`RegressionVerdict` (`report_agent.models.RegressionVerdict`) is the deterministic output of `regression.compare_benchmarks(baseline, candidate)`. Use [../assets/verdict.example.json](../assets/verdict.example.json) as the JSON template.

## Enums

- `verdict`: `regression` / `no_regression` / `inconclusive`
- `confidence`: `high` / `medium` / `low`

## Fields

| Field | Type | Meaning |
|---|---|---|
| `verdict` | enum | `regression` when any comparable metric is at the `regression` tier or a previously passing run now fails; `inconclusive` when only `warning` rows remain or comparison is not possible; otherwise `no_regression` |
| `confidence` | enum | `inconclusive` -> `low`; floating image tag, comparability issues, or reliability issues -> `low`; otherwise `medium`; `high` requires repeated runs plus a single changed variable |
| `comparable` | bool | True when at least one pair passed all hard comparability gates |
| `comparability_issues` | array of strings | Unpaired cases, gate mismatches (`test_case_name`, `suite_name`, `model_name`, `task_type`, `framework`, `framework_mode`, `parameters`, `extra.measurement_basis`, `extra.num_prompts`), or trial-level `successful_requests` mismatch |
| `reliability_issues` | array of strings | Non-`passed` run status or increased `errored_requests` |
| `metric_table` | array of rows | Row fields: `metric`, `baseline`, `current`, `change`, `status`, `degradation`; `status` is one of `ok`, `improved`, `monitor`, `warning`, `regression`; latency rows and throughput rows use opposite degradation signs |
| `changed_items` | array of strings | Only items that actually changed between baseline and candidate (candidate causes) |
| `ruled_out_items` | array of strings | Groups verified identical and therefore ruled out |
| `supporting_evidence` | array of strings | Secondary signals such as `optimal_concurrency` changes |
| `verification_steps` | array of strings | Rerun, image pinning, variable isolation, and comparability fixes |
| `signature` | string | `performance-regression | <framework> | <model> | <gpu> | <precision> | tp<TP> | <measurement_basis> | <metric> | <branch>` (empty segments omitted) |
| `summary` | string | One-line summary: verdict, regressed/warning/evaluated counts, comparable case count, and worst change |

## Metric rows

- Latency (lower is better): `median_ttft_ms`, `median_itl_ms`, `median_tpot_ms`.
- Throughput (higher is better): `output_token_throughput_tok_s`.
- `available_kv_cache_gib` rows are supporting evidence: a drop above `KV_CACHE_WARN_THRESHOLD` (5%) is `warning` only and never drives the verdict.
- `degradation` is signed; positive means the candidate is worse. `change` is formatted as `+X.X%` / `-X.X%`.

## Handoff invariant

Only `verdict == "regression"` maps to a `Defect` via `regression.verdict_to_defect` (Template A). `no_regression` and `inconclusive` are report-only.
