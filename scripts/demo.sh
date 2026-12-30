#!/usr/bin/env bash
# Offline demo: rule-based mock LLM + file-backed mock Plane. No network / intranet calls.
set -euo pipefail
cd "$(dirname "$0")/.."

HARNESS="harness/langchain/.venv/bin"
if [ ! -x "$HARNESS/python" ]; then
  echo "run 'make bootstrap' first" >&2
  exit 1
fi

export LLM_MODE=mock
export PLANE_BACKEND=mock
export DB_PATH="${DB_PATH:-$PWD/data/demo.db}"
export PLANE_MOCK_STORE="${PLANE_MOCK_STORE:-$PWD/data/demo_plane_mock.json}"
rm -f "$DB_PATH" "$DB_PATH"-* "$PLANE_MOCK_STORE"

RUN="$HARNESS/python -m report_agent"
TA="$HARNESS/ticket-adapter"

echo "== 1) single defect (structured JSON) =="
$RUN run examples/single_defect.json
echo
echo "== 2) summary test report (Markdown, 3 defects) =="
$RUN run examples/summary_report.md --report-out data/demo_report.html
echo "   HTML report: data/demo_report.html"
echo
echo "== 3) rerun same summary -> idempotent =="
$RUN run examples/summary_report.md
echo
echo "== 4) follow-up report -> duplicate comments + new ticket =="
$RUN run examples/followup_report.md
echo
echo "== 5) tickets via ticket-adapter CLI =="
$TA tickets list
echo
echo "== 6) pending reviews =="
$RUN reviews --status pending
REVIEW_ID="$($RUN reviews --status pending --json | "$HARNESS/python" -c 'import json,sys; print(json.load(sys.stdin)[0]["id"])')"
echo
echo "== 7) approve review $REVIEW_ID =="
$RUN approve "$REVIEW_ID" --reviewer demo --note "looks good"
echo
echo "== done =="