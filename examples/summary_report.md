# Weekly Regression Test Summary — Build 2026.12.1

- Report ID: TR-2026-12-28
- Result: 142 passed, 7 failed, 3 blocked on the Navi48 CI pool

## Defect 1: GPU reload fails with VCN IB self-test timeout
- Severity: P1
- Type: functional-failure
- Component: GPU / VCN
- Platform: Navi48-14
- Environment: Ubuntu 24.04, kernel 6.8.0-45, ROCm 6.3
- Testcase: igt@gem_reload
- Test tool: IGT
- Labels: gpu-reload, vcn, firmware
- Reference: RSL-41313

Running `igt --run gem_reload` triggers a GPU reload; the VCN IB self-test times out and the job aborts after 120s.

Steps:
- Boot Navi48-14 with firmware 2026.11.2
- Run `igt --run gem_reload --r vcn_selftest`
- Wait for the reload to complete

Expected: GPU reload completes within 30s and VCN self-test passes
Actual: VCN IB self-test times out after 120s, dmesg reports `vcn_selftest timed out`

Evidence:
- dmesg: [ 842.117] amdgpu: [VCN] IB self-test timed out
- Jarvis report 512840

## Defect 2: KFDAISTest read-back data pattern mismatch
- Severity: P2
- Type: functional-failure
- Component: Memory / KFD
- Platform: Navi48-07
- Testcase: KFDAISTest.pattern
- Test tool: KFDAISTest
- Labels: memory, kfd
- Reference: RSL-40510

After a full read pass, KFDAISTest reports a data pattern mismatch in buffer regions allocated above 4GB.

Expected: Read-back data matches the written pattern in every buffer
Actual: Buffer at 0x7f00 reports a mismatch at offset 0x1200

## Defect 3: IPKVM shows no display output on Navi48-09
- Severity: P2
- Type: functional-failure
- Component: Display / IPKVM
- Platform: Navi48-09
- Labels: display, ipkvm
- Reference: RSL-36586

CI node Navi48-09 reports "No displays connected" during the display smoke test.

Expected: Display smoke test detects connected outputs
Actual: Jarvis report shows "No displays connected"
