from __future__ import annotations

import json
import re
from typing import Any

from .dedupe import SIGNATURE_SEPARATOR
from .defects import to_defect
from .models import Defect, ExtractedDefect, MetricComparison, RegressionVerdict

LATENCY_METRICS = ("median_ttft_ms", "median_itl_ms", "median_tpot_ms")
THROUGHPUT_METRICS = ("output_token_throughput_tok_s",)
MAIN_METRICS = LATENCY_METRICS + THROUGHPUT_METRICS

# Thresholds mirror docs/ticket-management-best-practices.md §9 (guarded by test_skill_contract.py)
TIER_RECORD = 3.0
TIER_MONITOR = 5.0
TIER_RERUN = 10.0
TIER_ALERT = 20.0
KV_CACHE_WARN_THRESHOLD = 5.0

METRIC_LABELS = {
    "median_ttft_ms": "TTFT",
    "median_itl_ms": "ITL",
    "median_tpot_ms": "TPOT",
    "output_token_throughput_tok_s": "throughput",
}
_FRAMEWORK_DISPLAY = {
    "vllm": "vLLM",
    "sglang": "SGLang",
    "pytorch": "PyTorch",
    "huggingface": "HuggingFace",
    "onnxruntime": "ONNX Runtime",
}
COMPARABLE_FIELDS = (
    "test_case_name",
    "suite_name",
    "model_name",
    "task_type",
    "framework",
    "framework_mode",
)


# ---- helpers ----


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def _num_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _show(value: Any, limit: int = 160) -> str:
    if value is None:
        return "(missing)"
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    else:
        text = str(value)
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _pair_concurrency(result: dict) -> Any:
    return ((result.get("parameters") or {}).get("maximum_request_concurrency"))


def _pair_key(result: dict) -> tuple:
    return (
        str(result.get("model_name") or ""),
        str(result.get("task_type") or ""),
        str(result.get("framework_mode") or ""),
        result.get("index"),
        _pair_concurrency(result),
    )


def _pair_label(result: dict) -> str:
    model = result.get("test_case_name") or result.get("model_name") or "case"
    return f"{model} idx={result.get('index')} c={_num_text(_pair_concurrency(result))}"


def _errored(result: dict) -> float | None:
    for source in (result, result.get("performance_metrics") or {}, result.get("resource_metrics") or {}):
        if isinstance(source, dict):
            value = source.get("errored_requests")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
    return None


def _degradation(metric: str, baseline: float, current: float) -> float:
    """Signed degradation percent; positive means the candidate is worse."""
    if baseline == 0:
        return 0.0
    if metric in LATENCY_METRICS:
        return (current - baseline) / baseline * 100.0
    return (baseline - current) / baseline * 100.0


def _tier_status(degradation: float) -> str:
    if degradation >= TIER_RERUN:
        return "regression"
    if degradation >= TIER_MONITOR:
        return "warning"
    if degradation >= TIER_RECORD:
        return "monitor"
    if degradation <= -TIER_RECORD:
        return "improved"
    return "ok"


def _base_metric(display_metric: str) -> str:
    return display_metric.split(" (c=", 1)[0]


def _flag_value(command: str, *flags: str) -> str:
    for flag in flags:
        match = re.search(rf"(?:^|\s){re.escape(flag)}[\s=]+([^\s'\"]+)", command or "")
        if match:
            return match.group(1).strip()
    return ""


def _pick_main_pair(baseline: dict, candidate: dict) -> tuple[dict, dict]:
    baseline_results = [r for r in baseline.get("test_results") or [] if isinstance(r, dict)]
    candidate_results = [r for r in candidate.get("test_results") or [] if isinstance(r, dict)]
    cand_by_key = {_pair_key(r): r for r in candidate_results}
    pairs = [(b, cand_by_key[_pair_key(b)]) for b in baseline_results if _pair_key(b) in cand_by_key]
    if not pairs:
        return (
            baseline_results[0] if baseline_results else {},
            candidate_results[0] if candidate_results else {},
        )
    return max(pairs, key=lambda pair: _pair_concurrency(pair[1]) or 0)


def _pair_comparability_issues(baseline: dict, candidate: dict) -> list[str]:
    issues: list[str] = []
    for field in COMPARABLE_FIELDS:
        if baseline.get(field) != candidate.get(field):
            issues.append(f"{field} differs ({_show(baseline.get(field))!r} vs {_show(candidate.get(field))!r})")
    if _canonical(baseline.get("parameters")) != _canonical(candidate.get("parameters")):
        issues.append(
            f"parameters differ ({_show(baseline.get('parameters'))} vs {_show(candidate.get('parameters'))})"
        )
    baseline_extra = baseline.get("extra") or {}
    candidate_extra = candidate.get("extra") or {}
    for key in ("measurement_basis", "num_prompts"):
        if baseline_extra.get(key) != candidate_extra.get(key):
            issues.append(
                f"extra.{key} differs ({_show(baseline_extra.get(key))!r} vs {_show(candidate_extra.get(key))!r})"
            )
    return issues


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        flat: dict[str, Any] = {}
        for key in sorted(value):
            flat.update(_flatten(value[key], f"{prefix}.{key}" if prefix else str(key)))
        return flat
    return {prefix: value}


def _attribute_diff(baseline: dict, candidate: dict, main_pair: tuple[dict, dict]) -> tuple[list[str], list[str]]:
    """Only actually changed items become candidate causes; identical groups are explicitly ruled out."""
    changed: list[str] = []
    ruled_out: list[str] = []
    baseline_main, candidate_main = main_pair

    def compare(name: str, baseline_value: Any, candidate_value: Any) -> None:
        if baseline_value == candidate_value:
            ruled_out.append(name)
            return
        if isinstance(baseline_value, dict) and isinstance(candidate_value, dict):
            flat_baseline = _flatten(baseline_value)
            flat_candidate = _flatten(candidate_value)
            found = False
            for key in sorted(set(flat_baseline) | set(flat_candidate)):
                old, new = flat_baseline.get(key), flat_candidate.get(key)
                if old != new:
                    found = True
                    changed.append(f"{name}.{key}: {_show(old)} -> {_show(new)}")
            if not found:
                ruled_out.append(name)
            return
        changed.append(f"{name}: {_show(baseline_value)} -> {_show(candidate_value)}")

    compare("hardwareConfigs", baseline.get("hardwareConfigs"), candidate.get("hardwareConfigs"))
    compare("softwareConfigs", baseline.get("softwareConfigs"), candidate.get("softwareConfigs"))
    compare(
        "container_info.image_name",
        (baseline_main.get("container_info") or {}).get("image_name"),
        (candidate_main.get("container_info") or {}).get("image_name"),
    )
    compare("software_version", baseline_main.get("software_version"), candidate_main.get("software_version"))
    compare(
        "commands.client_command",
        (baseline_main.get("commands") or {}).get("client_command"),
        (candidate_main.get("commands") or {}).get("client_command"),
    )
    compare(
        "commands.server_command",
        (baseline_main.get("commands") or {}).get("server_command"),
        (candidate_main.get("commands") or {}).get("server_command"),
    )
    compare("parameters", baseline_main.get("parameters"), candidate_main.get("parameters"))

    baseline_extra = baseline_main.get("extra") or {}
    candidate_extra = candidate_main.get("extra") or {}
    for key in (
        "measurement_basis",
        "num_prompts",
        "hip_runtime_version",
        "aiter_available",
        "aiter_version",
        "prefix_cache_hit_rate_percent",
    ):
        compare(f"extra.{key}", baseline_extra.get(key), candidate_extra.get(key))
    baseline_ocs = baseline_extra.get("optimal_concurrency_search") or {}
    candidate_ocs = candidate_extra.get("optimal_concurrency_search") or {}
    if isinstance(baseline_ocs, dict) and isinstance(candidate_ocs, dict):
        for key in ("optimal_concurrency", "ttft_threshold_ms", "probe_workload", "search_method"):
            compare(
                f"optimal_concurrency_search.{key}",
                baseline_ocs.get(key),
                candidate_ocs.get(key),
            )
    return changed, ruled_out


def build_signature(candidate_main: dict, candidate_doc: dict, worst_metric: str | None) -> str:
    framework = str(candidate_main.get("framework") or "")
    model = str(candidate_main.get("model_name") or "")
    hardware = candidate_doc.get("hardwareConfigs") or {}
    details = hardware.get("details") if isinstance(hardware.get("details"), dict) else {}
    gpu = str(details.get("gpu") or details.get("cpu") or hardware.get("hostname") or "")
    server_command = str((candidate_main.get("commands") or {}).get("server_command") or "")
    tp = _flag_value(server_command, "--tensor-parallel-size", "--tensor_parallel_size")
    precision = _flag_value(server_command, "--dtype", "--quantization")
    basis = str((candidate_main.get("extra") or {}).get("measurement_basis") or "")
    metric = METRIC_LABELS.get(_base_metric(worst_metric), "") if worst_metric else ""
    repository = (candidate_doc.get("testMetadata") or {}).get("liqe-ai-benchmark_repository") or {}
    branch = str(repository.get("branch") or "")
    parts = [
        "performance-regression",
        framework,
        model,
        gpu,
        precision,
        f"tp{tp}" if tp else "",
        basis,
        metric,
        branch if branch and branch.lower() != "unknown" else "",
    ]
    return SIGNATURE_SEPARATOR.join(part for part in parts if part)


# ---- public API ----


def compare_benchmarks(
    baseline: dict,
    candidate: dict,
    *,
    baseline_ref: str = "baseline",
    candidate_ref: str = "candidate",
) -> RegressionVerdict:
    """Compare two benchmark summaries and return a structured verdict with attribution."""
    comparability_issues: list[str] = []
    reliability_issues: list[str] = []
    supporting_evidence: list[str] = []
    metric_rows: list[MetricComparison] = []

    baseline_results = [r for r in baseline.get("test_results") or [] if isinstance(r, dict)]
    candidate_results = [r for r in candidate.get("test_results") or [] if isinstance(r, dict)]
    if not baseline_results or not candidate_results:
        return RegressionVerdict(
            verdict="inconclusive",
            confidence="low",
            comparable=False,
            comparability_issues=["missing test_results in baseline or candidate"],
            summary="No test results available to compare.",
            verification_steps=["Provide benchmark summaries that contain test_results."],
        )

    candidate_by_key = {_pair_key(r): r for r in candidate_results}
    pairs: list[tuple[dict, dict]] = []
    for b in baseline_results:
        key = _pair_key(b)
        c = candidate_by_key.get(key)
        if c is None:
            comparability_issues.append(f"no candidate case paired with {_pair_label(b)}")
            continue
        pairs.append((b, c))

    if not pairs:
        return RegressionVerdict(
            verdict="inconclusive",
            confidence="low",
            comparable=False,
            comparability_issues=comparability_issues,
            summary="No overlapping test cases between baseline and candidate.",
            verification_steps=["Align the test matrix (model, task, framework mode, index, concurrency) and rerun."],
        )

    valid_pairs: list[tuple[dict, dict]] = []
    candidate_failed = False
    for b, c in pairs:
        label = _pair_label(c)
        issues = _pair_comparability_issues(b, c)
        if issues:
            comparability_issues.extend(f"{label}: {issue}" for issue in issues)
        else:
            valid_pairs.append((b, c))
        baseline_status = str(b.get("status") or "").lower()
        candidate_status = str(c.get("status") or "").lower()
        if candidate_status and candidate_status != "passed":
            reliability_issues.append(f"{label}: candidate run status is {c.get('status')!r}")
            if baseline_status == "passed":
                candidate_failed = True
        if baseline_status and baseline_status != "passed":
            reliability_issues.append(f"{label}: baseline run status is {b.get('status')!r}")
        baseline_errored = _errored(b)
        candidate_errored = _errored(c)
        if baseline_errored is not None and candidate_errored is not None and candidate_errored > baseline_errored:
            reliability_issues.append(
                f"{label}: errored_requests increased ({_num_text(baseline_errored)} -> {_num_text(candidate_errored)})"
            )

    regressed_any = False
    warning_any = False
    evaluated = 0
    worst_row: MetricComparison | None = None
    for b, c in valid_pairs:
        baseline_metrics = b.get("performance_metrics") or {}
        candidate_metrics = c.get("performance_metrics") or {}
        concurrency = _pair_concurrency(c)
        suffix = f" (c={_num_text(concurrency)})" if concurrency is not None else ""
        for name in MAIN_METRICS:
            baseline_value = baseline_metrics.get(name)
            candidate_value = candidate_metrics.get(name)
            if not isinstance(baseline_value, (int, float)) or not isinstance(candidate_value, (int, float)):
                continue
            if isinstance(baseline_value, bool) or isinstance(candidate_value, bool) or baseline_value == 0:
                continue
            degradation = _degradation(name, float(baseline_value), float(candidate_value))
            status = _tier_status(degradation)
            row = MetricComparison(
                metric=f"{name}{suffix}",
                baseline=_num_text(baseline_value),
                current=_num_text(candidate_value),
                change=f"{degradation:+.1f}%",
                status=status,
                degradation=round(degradation, 2),
            )
            metric_rows.append(row)
            evaluated += 1
            if status == "regression":
                regressed_any = True
            elif status == "warning":
                warning_any = True
            if worst_row is None or (row.degradation or 0) > (worst_row.degradation or 0):
                worst_row = row

    main_pair = (
        max(valid_pairs, key=lambda pair: _pair_concurrency(pair[1]) or 0) if valid_pairs else _pick_main_pair(baseline, candidate)
    )
    baseline_main, candidate_main = main_pair

    baseline_resource = baseline_main.get("resource_metrics") or {}
    candidate_resource = candidate_main.get("resource_metrics") or {}
    baseline_kv = baseline_resource.get("available_kv_cache_gib")
    candidate_kv = candidate_resource.get("available_kv_cache_gib")
    if (
        isinstance(baseline_kv, (int, float))
        and isinstance(candidate_kv, (int, float))
        and baseline_kv > 0
    ):
        drop = (baseline_kv - candidate_kv) / baseline_kv * 100.0
        status = "warning" if drop > KV_CACHE_WARN_THRESHOLD else ("improved" if drop <= -TIER_RECORD else "ok")
        concurrency = _pair_concurrency(candidate_main)
        suffix = f" (c={_num_text(concurrency)})" if concurrency is not None else ""
        metric_rows.append(
            MetricComparison(
                metric=f"available_kv_cache_gib{suffix}",
                baseline=_num_text(baseline_kv),
                current=_num_text(candidate_kv),
                change=f"{drop:+.1f}%",
                status=status,
                degradation=round(drop, 2),
            )
        )

    baseline_ocs = ((baseline_main.get("extra") or {}).get("optimal_concurrency_search") or {})
    candidate_ocs = ((candidate_main.get("extra") or {}).get("optimal_concurrency_search") or {})
    if isinstance(baseline_ocs, dict) and isinstance(candidate_ocs, dict):
        baseline_oc = baseline_ocs.get("optimal_concurrency")
        candidate_oc = candidate_ocs.get("optimal_concurrency")
        if baseline_oc is not None and candidate_oc is not None and baseline_oc != candidate_oc:
            supporting_evidence.append(f"optimal_concurrency changed: {baseline_oc} -> {candidate_oc}")
        baseline_trials = {t.get("concurrency"): t for t in (baseline_ocs.get("trials") or []) if isinstance(t, dict)}
        candidate_trials = {t.get("concurrency"): t for t in (candidate_ocs.get("trials") or []) if isinstance(t, dict)}
        mismatched = sorted(
            concurrency
            for concurrency in set(baseline_trials) & set(candidate_trials)
            if baseline_trials[concurrency].get("successful_requests")
            != candidate_trials[concurrency].get("successful_requests")
        )
        if mismatched:
            comparability_issues.append(
                f"trial-level successful_requests differ at concurrency {mismatched}; "
                "trial throughput is not directly comparable"
            )

    if candidate_failed or regressed_any:
        verdict = "regression"
    elif warning_any:
        verdict = "inconclusive"
    elif evaluated:
        verdict = "no_regression"
    else:
        verdict = "inconclusive"

    image = str((candidate_main.get("container_info") or {}).get("image_name") or "")
    floating_image = any(token in image.lower() for token in ("nightly", "latest"))
    if verdict == "inconclusive":
        confidence = "low"
    elif floating_image or comparability_issues or reliability_issues:
        confidence = "low"
    else:
        confidence = "medium"

    changed_items, ruled_out_items = _attribute_diff(baseline, candidate, main_pair)

    verification_steps: list[str] = []
    if verdict == "regression" or warning_any:
        verification_steps.append(
            "Rerun the affected configuration to confirm the degradation before filing "
            "(a single run per configuration has no variance data)."
        )
    else:
        verification_steps.append(
            "Repeat the measurement or keep monitoring subsequent runs; a single run per configuration has no variance data."
        )
    if floating_image:
        verification_steps.append("Pin the container image version instead of a floating tag (nightly/latest).")
    if changed_items:
        verification_steps.append("Isolate the changed variables one at a time (for example rerun the baseline with the candidate image).")
    if reliability_issues:
        verification_steps.append("Rerun under consistent measurement conditions and check the run status/error counts.")
    if comparability_issues:
        verification_steps.append("Fix the comparability gaps (paired cases, workload settings, probe window) before comparing again.")

    worst_metric = worst_row.metric if worst_row else None
    signature = build_signature(candidate_main, candidate, worst_metric)
    regressed_count = sum(1 for row in metric_rows if row.status == "regression")
    warning_count = sum(1 for row in metric_rows if row.status == "warning")
    summary = (
        f"{verdict}: {regressed_count} regressed, {warning_count} warning, {evaluated} metric(s) evaluated "
        f"across {len(valid_pairs)} comparable case(s)"
    )
    if worst_row is not None:
        summary += f"; worst change {worst_row.metric}: {worst_row.change}"

    return RegressionVerdict(
        verdict=verdict,
        confidence=confidence,
        comparable=bool(valid_pairs),
        comparability_issues=comparability_issues,
        reliability_issues=reliability_issues,
        metric_table=metric_rows,
        changed_items=changed_items,
        ruled_out_items=ruled_out_items,
        supporting_evidence=supporting_evidence,
        verification_steps=verification_steps,
        signature=signature,
        summary=summary,
    )


def verdict_to_defect(
    verdict: RegressionVerdict,
    baseline: dict,
    candidate: dict,
    *,
    baseline_ref: str = "",
    candidate_ref: str = "",
) -> Defect | None:
    """Map a regression verdict to a Template A defect; non-regression verdicts are not filed."""
    if verdict.verdict != "regression":
        return None

    baseline_main, candidate_main = _pick_main_pair(baseline, candidate)
    framework = str(candidate_main.get("framework") or "")
    model = str(candidate_main.get("model_name") or candidate_main.get("test_case_name") or "unknown")
    hardware = candidate.get("hardwareConfigs") or {}
    details = hardware.get("details") if isinstance(hardware.get("details"), dict) else {}
    gpu = str(details.get("gpu") or details.get("cpu") or hardware.get("hostname") or "")

    regressed_rows = [
        row
        for row in verdict.metric_table
        if row.status == "regression" and _base_metric(row.metric) in MAIN_METRICS
    ]
    worst = max(regressed_rows, key=lambda row: row.degradation or 0.0) if regressed_rows else None
    worst_metric = _base_metric(worst.metric) if worst else ""
    worst_short = METRIC_LABELS.get(worst_metric, worst_metric)
    framework_display = _FRAMEWORK_DISPLAY.get(framework.lower(), framework)
    prefix = "".join(f"[{part}]" for part in (framework_display, gpu) if part)
    if worst is not None:
        title = f"{prefix} {model} {worst_short} degrades by {abs(worst.degradation or 0):.0f}%".strip()
    else:
        title = f"{prefix} {model} performance regression".strip()

    worst_degradation = worst.degradation if worst and worst.degradation is not None else 0.0
    priority = "high" if worst_degradation >= TIER_ALERT else "medium"

    labels: list[str] = []
    if framework:
        labels.append(f"framework:{framework.lower()}")
    if worst_metric in LATENCY_METRICS:
        labels.append("symptom:latency-increase")
    elif worst_metric in THROUGHPUT_METRICS:
        labels.append("symptom:throughput-drop")

    server_command = str((candidate_main.get("commands") or {}).get("server_command") or "")
    software_version = candidate_main.get("software_version") or {}
    container = candidate_main.get("container_info") or {}
    parameters = candidate_main.get("parameters") or {}
    resource = candidate_main.get("resource_metrics") or {}
    extra = candidate_main.get("extra") or {}
    test_config = {
        "model": model,
        "framework": framework,
        "framework_version": str(software_version.get("vllm") or software_version.get("torch") or ""),
        "rocm_version": str(software_version.get("rocm") or extra.get("hip_runtime_version") or ""),
        "hardware": gpu,
        "gpu_count": _num_text(resource.get("gpu_count") or details.get("gpu_number")),
        "precision": _flag_value(server_command, "--dtype", "--quantization"),
        "tensor_parallelism": _flag_value(server_command, "--tensor-parallel-size", "--tensor_parallel_size"),
        "input_length": _num_text(parameters.get("input-len")),
        "output_length": _num_text(parameters.get("output-len")),
        "concurrency": _num_text(parameters.get("maximum_request_concurrency")),
        "docker_image": str(container.get("image_name") or ""),
    }

    baseline_id = str((baseline.get("testMetadata") or {}).get("id") or "") or baseline_ref
    candidate_id = str((candidate.get("testMetadata") or {}).get("id") or "") or candidate_ref

    description_parts = [verdict.summary]
    if verdict.comparability_issues:
        description_parts.append(
            "Comparability issues:\n" + "\n".join(f"- {item}" for item in verdict.comparability_issues)
        )
    if verdict.reliability_issues:
        description_parts.append(
            "Reliability issues:\n" + "\n".join(f"- {item}" for item in verdict.reliability_issues)
        )
    if verdict.changed_items:
        description_parts.append(
            "Suspected cause (changed items):\n" + "\n".join(f"- {item}" for item in verdict.changed_items)
        )
    if verdict.ruled_out_items:
        description_parts.append("Ruled out (identical): " + ", ".join(verdict.ruled_out_items))
    if verdict.verification_steps:
        description_parts.append(
            "Verification:\n" + "\n".join(f"- {item}" for item in verdict.verification_steps)
        )
    description = "\n\n".join(description_parts)

    evidence = []
    if baseline_id:
        evidence.append(f"baseline: {baseline_ref or baseline_id} (testMetadata.id={baseline_id})")
    if candidate_id:
        evidence.append(f"candidate: {candidate_ref or candidate_id} (testMetadata.id={candidate_id})")

    source_ref = f"{baseline_ref} vs {candidate_ref}".strip() if baseline_ref or candidate_ref else None
    extracted = ExtractedDefect(
        title=title,
        description=description,
        priority=priority,  # type: ignore[arg-type]
        issue_type="performance-regression",
        signature=verdict.signature or None,
        test_config=test_config,
        performance_metrics=verdict.metric_table,
        regression_info={
            "last_known_good_build": baseline_id,
            "first_known_bad_build": candidate_id,
            "regression_threshold": f"{int(TIER_MONITOR)}% warning / {int(TIER_RERUN)}% regression",
            "reproduction_rate": "unknown",
            "number_of_runs": "1",
        },
        evidence=evidence,
        labels=labels,
        source_ref=source_ref,
    )
    return to_defect(extracted)
