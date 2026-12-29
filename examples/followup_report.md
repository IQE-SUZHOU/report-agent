# Nightly Regression Summary — 2026-12-29

- Report ID: TR-2026-12-29
- Result: 138 passed, 4 failed on the Navi48 CI pool

## Defect 1: GPU reload fails with VCN IB self-test timeout
- Severity: P1
- Type: functional-failure
- Component: GPU / VCN
- Platform: Navi48-14
- Reference: RSL-41313

The VCN IB self-test timeout from last week reproduced again on the nightly run.

Expected: GPU reload completes and VCN self-test passes
Actual: VCN IB self-test times out after 120s again

## Defect 2: amdgpu ring timeout during suspend stress test
- Severity: P1
- Type: functional-failure
- Component: GPU / RLC
- Platform: Navi48-11
- Reference: RSL-41742

The suspend stress test still aborts with an amdgpu ring timeout around cycle 37.

Expected: All 100 suspend/resume cycles complete
Actual: Ring timeout after resume; job aborts
