# Ticket management best practices for LLM CI

**Track one independently actionable problem per ticket.** Jenkins keeps the execution history. Plane tracks ownership, investigation, and resolution. Report Agent can group failures across builds and link the supporting evidence to each ticket.

This guide proposes a workflow for Plane Community Edition. Engineers and Report Agent should use the same filing rules and templates.

## 1. Start with one project

| Setting | Suggested value |
| --- | --- |
| Workspace | LAI Engineering |
| Project | LLM CI Tracking |
| Identifier | LCI |
| Description | Track LLM CI failures, performance regressions, and engineering issues. |

Keep tickets such as `LCI-101` and `LCI-102` in one project. Models, frameworks, and ROCm releases overlap. Splitting projects along those dimensions makes shared defects harder to find.

## 2. Classify the issue

Choose **one primary type**. If the evidence is inconclusive, start with `type:investigation` and revise it during triage.

| Label | Use when |
| --- | --- |
| `type:performance-regression` | A performance metric deteriorates against a comparable baseline. |
| `type:functional-failure` | A functional test fails or produces incorrect output. |
| `type:accuracy-regression` | Model accuracy drops against a baseline. |
| `type:script-error` | An internal test or automation script fails. |
| `type:infrastructure` | A worker, network, or CI service fails. |
| `type:environment` | Dependencies or runtime configuration prevent a valid run. |
| `type:flaky-test` | The same configuration intermittently passes and fails. |
| `type:investigation` | The failure still needs classification. |
| `type:improvement` | An engineering change would improve the workflow. |
| `type:task` | The work is a general engineering task. |

Add applicable labels from the following groups. Record symptoms separately from the confirmed cause. An out-of-memory error could originate in the framework, model configuration, or test script.

| Group | Suggested labels |
| --- | --- |
| Framework | `framework:vllm`, `framework:sglang`, `framework:pytorch`, `framework:huggingface`, `framework:onnxruntime` |
| Hardware | `gpu:mi300x`, `gpu:mi325x`, `gpu:mi350x`, `gpu:mi355x` |
| Runtime symptoms | `symptom:oom`, `symptom:timeout`, `symptom:crash`, `symptom:hang` |
| Build and import symptoms | `symptom:build-failure`, `symptom:import-error` |
| Result symptoms | `symptom:throughput-drop`, `symptom:latency-increase`, `symptom:incorrect-output` |
| Impact and dependencies | `release-blocker`, `known-issue`, `external-dependency` |
| Follow-up | `needs-reproduction`, `needs-verification` |
| Creator (choose one) | `source:agent`, `source:manual` |

Report Agent adds `type:<issue_type>` (the one primary type), `source:agent`, and the managed identity label `fp:<fingerprint>` automatically at filing time; the extraction skills never emit `type:`, `source:`, or `fp:` labels themselves.

## 3. Decide where information belongs

| Location | Information |
| --- | --- |
| Native fields | Priority, Assignee, State |
| Labels | Stable categories that engineers filter on frequently |
| Description | Model, exact framework and ROCm versions, precision, tensor parallelism, Docker image, commit SHA, regression percentage, and root cause |
| Evidence links | Jenkins job and build ID, logs, artifacts, and reports |

For a long-lived release series, a label such as `rocm:7.x` can help with filtering. Keep the exact version in the description. This approach avoids a dependency on custom properties or work item types. Check [Plane plans](https://plane.so/pricing) before introducing those dependencies.

## 4. Write a searchable English title

Use `[Framework or system][GPU or component] Observed problem`. Include the model, failing stage, or magnitude of the change when known.

```text
[vLLM][MI300X] Llama-3.1-70B throughput drops by 15%
[SGLang][MI325X] Qwen3-32B TTFT increases by 20%
[vLLM][MI300X] DeepSeek-R1 fails during model initialization
[SGLang][MI300X] Qwen3 inference hangs during warmup
[CI][Benchmark] Parser fails to read vLLM benchmark results
[CI][Automation] Generator produces an incorrect model configuration
[Infra][Jenkins] GPU worker becomes unavailable during testing
[Infra][Docker] Worker fails to pull the ROCm container image
```

Report Agent uses this title convention for LLM CI reports; for other test domains the concise original-language title is acceptable. Ticket identity for deduplication comes from the failure signature (§8), never from the title.

## 5. Choose a description template

Copy the relevant template into the work item. Mark missing evidence as unknown and complete the investigation and resolution sections as work progresses. Keep hypotheses separate from confirmed findings.

### A. Performance regression

Include units for every metric. TTFT means time to first token and TPOT means time per output token.

```markdown
## Summary

Describe the observed performance regression.

## Test Configuration

| Property          | Value |
|-------------------|-------|
| Model             |       |
| Framework         |       |
| Framework Version |       |
| ROCm Version      |       |
| Hardware          |       |
| GPU Count         |       |
| Precision         |       |
| Tensor Parallelism|       |
| Batch Size        |       |
| Input Length      |       |
| Output Length     |       |
| Concurrency       |       |
| Docker Image      |       |

## Performance Comparison

| Metric     | Baseline | Current | Change |
|------------|----------|---------|--------|
| Throughput |          |         |        |
| TTFT       |          |         |        |
| TPOT       |          |         |        |
| Latency    |          |         |        |

## Regression Information

- Last Known Good Build:
- First Known Bad Build:
- Regression Threshold:
- Reproduction Rate:
- Number of Runs:

## Reproduction

- Benchmark Command:
- Configuration File:

## Evidence

- Baseline Jenkins URL:
- Current Jenkins URL:
- Performance Report:
- Logs:

## Investigation

- Suspected Cause:
- Confirmed Root Cause:
- Related Tickets:

## Resolution

- Fix:
- Fix Commit:
- Verification Build:
- Verification Result:
```

### B. Functional failure

```markdown
## Summary

## Environment

- Model:
- Framework:
- Framework Version:
- ROCm Version:
- Hardware:
- Docker Image:
- Commit SHA:

## Steps to Reproduce

1.
2.
3.

## Expected Result

## Actual Result

## Error Message

## Reproduction Rate

## Evidence

- Jenkins Build URL:
- Logs:
- Artifacts:

## Investigation

- Last Known Good Build:
- First Known Bad Build:
- Root Cause:

## Resolution

- Fix:
- Verification Result:
```

### C. Internal script or infrastructure issue

```markdown
## Summary

## Affected Component

- Repository:
- Script / Service:
- Jenkins Job:
- Commit SHA:

## Impact

- Affected Models:
- Affected Frameworks:
- Number of Failed Jobs:

## Expected Behaviour

## Actual Behaviour

## Error Message

## Evidence

- Jenkins URL:
- Logs:

## Root Cause

## Proposed Solution

## Verification
```

## 6. Move tickets through verification

Start with regular work items and the proposed states below. If the team later adopts [Plane Intake](https://docs.plane.so/core-concepts/intake), agree on who will handle acceptance, rejection, and duplicate review with the project admins.

```mermaid
flowchart TD
    A[New] --> B[Triage]
    B --> C[Confirmed]
    C --> D[In Progress]
    D --> E[Resolved]
    E --> F[In Verification]
    F -->|Passed| G[Closed]
    F -->|Failed| D
    B --> H[Duplicate]
    B --> I[Invalid]
    C --> J[Waiting for External Team]
    J --> E
    J --> D
```

| State group | State | Action |
| --- | --- | --- |
| Backlog | New | Capture the observation and build links. |
| Unstarted | Triage | Check for duplicates, classify the issue, and assess impact. |
| Unstarted | Confirmed | Assign an owner and agree on the next step. |
| Started | In Progress | Reproduce, investigate, and implement a fix. |
| Started | Waiting for External Team | Link the dependency and record the team responsible. |
| Started | Resolved | Record the submitted fix and identify the verification build. |
| Started | In Verification | Rerun the affected configuration. Return failures to In Progress. |
| Completed | Closed | Attach passing verification evidence. |
| Cancelled | Duplicate | Link the primary ticket and transfer any new evidence. |
| Cancelled | Invalid | Explain why the report requires no action. |

## 7. Set priority by impact

Use Plane's Priority field. Report Agent can suggest a priority. Have a human confirm high-impact decisions.

| Priority | Criteria | Example |
| --- | --- | --- |
| Urgent | Release blocked or widespread outage | Every model test fails. |
| High | A critical test clearly deteriorates | A core model shows a substantial throughput drop. |
| Medium | Limited impact | One model configuration fails. |
| Low | Minor inconvenience | A report has a formatting defect. |
| None | Impact still unknown | An automated check flags an anomaly. |

## 8. Check for duplicates before filing

A nightly matrix of 20 models × 3 frameworks × 2 ROCm versions × 2 GPU platforms × 3 precisions yields **720 configurations**. One broken parser can affect hundreds of them.

| Observation | Action |
| --- | --- |
| One script breaks 100 jobs | File one ticket with the affected jobs and scope. |
| The same issue persists for seven days | Update the existing ticket with the latest build and occurrence count. |
| One model shows distinct errors in two frameworks | File separate tickets for independent failures. |
| One framework defect affects multiple models | Track all affected models in one primary ticket. |
| One model has two independent defects | File two tickets. |
| A performance metric fluctuates once | Rerun the benchmark before filing. |
| A previously verified fix regresses in a new version | Open a new ticket and link the closed ticket. |

### Failure signatures

Generate signatures deterministically in code to find candidate matches. For example, combine the script, exception, and missing key for a parser error. For a regression, include the workload and release branch.

```text
script-error | benchmark_parser.py | KeyError | output_throughput
performance-regression | vllm | llama-3.1-70b | mi300x | fp16 | tp8 | workload-profile | throughput | release-branch
```

Report Agent fills the signature deterministically when a report does not state one: from the failing testcase, or from the quoted error phrase / cleaned first evidence line. The signature always carries a discriminating segment (testcase or error phrase), so distinct defects in the same component/platform never collapse.

Compare the evidence and likely causes before updating a candidate. Report Agent can assess semantic similarity. A matching title alone is insufficient to merge tickets. Send uncertain matches to triage.

## 9. Evaluate performance regressions

Compare runs with equivalent models, hardware, precision, parallelism, and workload settings. Record any intentional change, such as a new framework or ROCm version.

| Metric | Better direction | Regression |
| --- | --- | --- |
| Throughput, accuracy | Higher | Decrease |
| TTFT, TPOT, latency | Lower | Increase |

For a positive baseline, calculate degradation as `100 × (baseline − current) / baseline` for higher-is-better metrics. Reverse the subtraction for lower-is-better metrics. For example, a throughput drop from 200 to 170 tokens/s is a 15% regression.

These **pilot thresholds** apply to performance metrics. Calibrate them against historical variance for each workload. Investigate persistent small changes even when individual runs fall below the filing threshold.

| Degradation | Suggested action |
| --- | --- |
| Below 3% | Record the measurement. |
| 3% to below 5% | Monitor subsequent runs. |
| 5% to below 10% | Rerun automatically. |
| 10% to below 20% | Rerun and file or update a ticket if confirmed. |
| 20% or more | Alert immediately and prioritize investigation. |

These thresholds are implemented in `harness/langchain/src/report_agent/regression.py`; the skill contract test keeps this table and the code constants in sync.

## 10. Save common Plane views

| View | Filter |
| --- | --- |
| New Issues | State = New |
| Pending Triage | State = Triage |
| Performance Regressions | Label = `type:performance-regression` |
| Functional Failures | Label = `type:functional-failure` |
| Internal Script Issues | Label = `type:script-error` |
| Infrastructure Issues | Label = `type:infrastructure` |
| Release Blockers | Label = `release-blocker` |
| Pending Verification | State = In Verification |
| Agent Created | Label = `source:agent` |
| My Tickets | Assignee = Me |

## 11. Integrate Report Agent

The proposed workflow groups related observations before writing to Plane.

```mermaid
flowchart TD
    A[Jenkins Nightly CI] --> B[Invoker Service]
    B --> C[Collect Test Results]
    C --> D[Report Agent]

    D --> E[Failure Classification]
    D --> F[Performance Analysis]

    E --> G[Issue Aggregation]
    F --> G

    G --> H[Deduplication]
    H --> I{Existing Ticket?}

    I -->|Yes| J[Update Existing Ticket]
    I -->|No| K[Create New Ticket]

    J --> L[Ticket Adapter CLI]
    K --> L

    L --> M[Plane]
    M --> N[Daily Summary Report]
```

Following the [proposed repository layout](../README.md), this document is the authority for the team workflow, label taxonomy, issue types, title conventions, templates, priority criteria, and regression thresholds. The skills apply it:

- `skills/failure-analysis/` — extraction, classification (`issue_type`), granularity, failure signature / identity
- `skills/regression-analysis/` — baseline comparison procedure, verdict contract, and handoff to Template A
- `skills/report-generation/` — template selection and rendering, labels, markers, comments, review state mapping
- `tools/ticket-adapter/skills/ticket-management/` — CLI instructions for the platform-neutral ticket adapter

Add `skills/ticket-triage/` and `skills/ticket-deduplication/` as needed. Keep template selection in the business skills and CLI instructions in `tools/ticket-adapter/skills/ticket-management/`. Use `skills/report-generation/` for the daily summary.

## Rollout checklist

- [ ] Create the LLM CI Tracking project.
- [ ] Configure states and verification transitions.
- [ ] Create the shared labels.
- [ ] Agree on priority criteria.
- [ ] Publish the three templates for engineers and Report Agent.
- [ ] Save the team views.
- [ ] Replay historical Jenkins failures and review grouping, missed matches, and false merges.
- [ ] Enable automated ticket creation and updates after reviewing the pilot results.
