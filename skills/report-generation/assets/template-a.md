# Template A — performance regression

Use when `issue_type` is `performance-regression` or `accuracy-regression`.

## Summary

<Describe the observed performance regression in the report's original language.>

### Test Configuration

| Property | Value |
|---|---|
| Model | <model> |
| Framework | <framework> |
| Framework Version | <framework_version> |
| ROCm Version | <rocm_version> |
| Hardware | <hardware> |
| GPU Count | <gpu_count> |
| Precision | <precision> |
| Tensor Parallelism | <tensor_parallelism> |
| Batch Size | <batch_size> |
| Input Length | <input_length> |
| Output Length | <output_length> |
| Concurrency | <concurrency> |
| Docker Image | <docker_image> |
| Commit SHA | <commit_sha> |
| Severity | <severity> |
| Priority | <priority> |
| Component | <component> |
| Platform | <platform> |
| Environment | <environment> |
| Test tool | <test_tool> |
| Testcase | <testcase> |
| Reference | <source_ref> |

### Performance Comparison

| Metric | Baseline | Current | Change |
|---|---|---|---|
| <metric> | <baseline> | <current> | <change> |

### Regression Information

- Last Known Good Build: <last_known_good_build>
- First Known Bad Build: <first_known_bad_build>
- Regression Threshold: <regression_threshold>
- Reproduction Rate: <reproduction_rate>
- Number Of Runs: <number_of_runs>

### Steps to Reproduce

1. <step>

### Expected Result

<expected>

### Actual Result

<actual>

### Evidence

- <evidence item>

### Source

report <report_id> · <report_type> · source: <source>

<!-- report-agent:fp=<fingerprint>;report_id=<report id>;component=<component>;platform=<platform> -->
