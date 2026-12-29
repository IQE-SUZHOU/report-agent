# Preliminary root-cause checklist

List only items that **actually changed** in `changed_items` as candidate causes, and explicitly list the identical groups in `ruled_out_items`. Code authority: `regression._attribute_diff`.

## Diff checklist

- Hardware: `hardwareConfigs` (CPU / GPU / RAM / hostname)
- System: `softwareConfigs` (OS / kernel), `driver`
- Container and software stack: `container_info.image_name`, `software_version` (vllm / torch / transformers / triton / python / rocm), `extra` (`hip_runtime_version`, `aiter_available`, `aiter_version`, `prefix_cache_hit_rate_percent`)
- Workload config: `commands.client_command` / `commands.server_command`, `parameters`, `extra.measurement_basis`, `extra.num_prompts`, `optimal_concurrency_search` (`optimal_concurrency`, `ttft_threshold_ms`, `probe_workload`, `search_method`)
- Version strings from different image lineages (official ROCm image vs pytorch-nightly) are not comparable by version number; attribute by stack / lineage.

## Confidence rubric

- `high` requires repeated runs plus a single changed variable.
- A single run, a floating image tag, or co-changed stacks keep confidence `low`.

## Verification suggestions

- Pin the container image instead of a floating tag (`nightly` / `latest`).
- Rerun the affected configuration under comparable conditions before filing.
- Isolate variables one at a time (for example rerun the baseline with the candidate image).
- Fix comparability gaps (paired cases, workload settings, probe window) before comparing again.
- Check the run `status` and `errored_requests` under consistent measurement conditions.
