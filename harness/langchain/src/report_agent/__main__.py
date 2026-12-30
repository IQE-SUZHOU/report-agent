from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agent import ReportAgent
from .ingest import InputError
from .models import Priority, ReviewItem, RunResult
from ticket_adapter import TicketError, build_backend
from .regression import compare_benchmarks, verdict_to_defect
from .report import ReportError, build_report_document, render_report_html
from .reviews import ReviewEdits, ReviewError, ReviewService
from .settings import Settings
from .store import Store

_PRIORITIES = ["urgent", "high", "medium", "low", "none"]


def _print_json(data) -> None:
    if hasattr(data, "model_dump"):
        data = data.model_dump()
    elif isinstance(data, list):
        data = [item.model_dump() if hasattr(item, "model_dump") else item for item in data]
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def _print_run(result: RunResult) -> None:
    print(
        f"run {result.run_id}  report={result.report_id}  type={result.report_type}  "
        f"input={result.input_mode}  llm={result.llm_mode}"
    )
    if result.summary:
        print(f"summary: {result.summary}")
    for outcome in result.outcomes:
        line = f"  [{outcome.action}] {outcome.plane_issue_identifier or '-'}  {outcome.title}"
        extras = []
        if outcome.review_id:
            extras.append(f"review={outcome.review_id}")
        if outcome.detail:
            extras.append(outcome.detail)
        if outcome.error:
            extras.append(f"error={outcome.error}")
        if outcome.plane_issue_url and outcome.action == "created":
            extras.append(outcome.plane_issue_url)
        print(line + (f"\n      ({'; '.join(extras)})" if extras else ""))
    counts = result.counts
    print(
        "counts: total={} created={} duplicate_commented={} already_recorded={} failed={}".format(
            counts.get("total", 0),
            counts.get("created", 0),
            counts.get("duplicate_commented", 0),
            counts.get("already_recorded", 0),
            counts.get("failed", 0),
        )
    )


def _print_review(item: ReviewItem) -> None:
    print(f"{item.id}  [{item.status}]  {item.plane_issue_identifier or item.plane_issue_id}  {item.title}")
    if item.plane_issue_url:
        print(f"  url: {item.plane_issue_url}")
    if item.reviewer:
        print(f"  reviewer: {item.reviewer}")
    if item.note:
        print(f"  note: {item.note}")


def _edits_from_args(args: argparse.Namespace) -> ReviewEdits | None:
    description = None
    if getattr(args, "description_file", None):
        description = Path(args.description_file).read_text(encoding="utf-8")
    edits = ReviewEdits(title=args.title, description=description, priority=args.priority)
    return None if edits.empty() else edits


def _write_run_report(settings: Settings, run_id: str, out_path: Path, *, backend=None) -> Path:
    store = Store(settings.db_path)
    document = build_report_document(store, run_id, backend=backend)
    html_text = render_report_html(document, template_path=settings.report_template_path)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_text, encoding="utf-8")
    return out


def _cmd_run(args: argparse.Namespace, settings: Settings) -> int:
    agent = ReportAgent(settings)
    if args.input == "-":
        result = agent.run(text=sys.stdin.read())
    elif Path(args.input).exists():
        result = agent.run(source=args.input)
    else:
        result = agent.run(text=args.input)
    if args.json:
        _print_json(result)
    else:
        _print_run(result)
    if args.report_out:
        out = _write_run_report(settings, result.run_id, Path(args.report_out), backend=agent.backend)
        if args.json:
            print(f"report: {out}", file=sys.stderr)
        else:
            print(f"report: {out}")
    return 0 if result.counts.get("failed", 0) == 0 else 1


def _cmd_report(args: argparse.Namespace, settings: Settings) -> int:
    run_id = args.run_id
    store = Store(settings.db_path)
    document = build_report_document(store, run_id, backend=build_backend())
    html_text = render_report_html(document, template_path=settings.report_template_path)
    out = Path(args.out) if args.out else settings.report_output_dir / f"report-{run_id}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_text, encoding="utf-8")
    if args.json:
        print(json.dumps({"run_id": run_id, "path": str(out)}, ensure_ascii=False))
    else:
        print(f"report: {out}")
    return 0


def _cmd_runs(args: argparse.Namespace, settings: Settings) -> int:
    runs = Store(settings.db_path).list_runs(limit=args.limit)
    if args.json:
        _print_json(runs)
        return 0
    for run in runs:
        counts = run.counts
        print(
            f"{run.run_id}  {run.created_at}  report={run.report_id} ({run.report_type})  "
            f"created={counts.get('created', 0)} dup_comment={counts.get('duplicate_commented', 0)} "
            f"already={counts.get('already_recorded', 0)} failed={counts.get('failed', 0)}"
        )
    if not runs:
        print("no runs yet")
    return 0


def _cmd_show(args: argparse.Namespace, settings: Settings) -> int:
    run = Store(settings.db_path).get_run(args.run_id)
    if run is None:
        print(f"error: run {args.run_id} not found", file=sys.stderr)
        return 2
    if args.json:
        _print_json(run)
    else:
        _print_run(run)
    return 0


def _cmd_reviews(args: argparse.Namespace, settings: Settings) -> int:
    items = ReviewService(settings).list(status=args.status)
    if args.json:
        _print_json(items)
        return 0
    for item in items:
        _print_review(item)
    if not items:
        print("no reviews")
    return 0


def _cmd_review_show(args: argparse.Namespace, settings: Settings) -> int:
    item = ReviewService(settings).get(args.review_id)
    if args.json:
        _print_json(item)
    else:
        _print_review(item)
    return 0


def _cmd_approve(args: argparse.Namespace, settings: Settings) -> int:
    edits = _edits_from_args(args)
    item = ReviewService(settings).approve(
        args.review_id, reviewer=args.reviewer, note=args.note, edits=edits
    )
    if args.json:
        _print_json(item)
    else:
        _print_review(item)
    return 0


def _cmd_edit(args: argparse.Namespace, settings: Settings) -> int:
    edits = _edits_from_args(args)
    if edits is None:
        print("error: provide at least one of --title, --priority, --description-file", file=sys.stderr)
        return 2
    item = ReviewService(settings).edit(args.review_id, edits, reviewer=args.reviewer)
    if args.json:
        _print_json(item)
    else:
        _print_review(item)
    return 0


def _cmd_reject(args: argparse.Namespace, settings: Settings) -> int:
    item = ReviewService(settings).reject(args.review_id, reviewer=args.reviewer, note=args.note)
    if args.json:
        _print_json(item)
    else:
        _print_review(item)
    return 0


def _print_verdict(verdict) -> None:
    print(f"verdict: {verdict.verdict}  confidence: {verdict.confidence}  comparable: {verdict.comparable}")
    if verdict.summary:
        print(f"summary: {verdict.summary}")
    for row in verdict.metric_table:
        print(f"  [{row.status}] {row.metric}: {row.baseline} -> {row.current} ({row.change})")
    sections = (
        ("comparability", verdict.comparability_issues),
        ("reliability", verdict.reliability_issues),
        ("changed", verdict.changed_items),
        ("ruled out", verdict.ruled_out_items),
        ("evidence", verdict.supporting_evidence),
        ("verify", verdict.verification_steps),
    )
    for label, items in sections:
        for item in items:
            print(f"  {label}: {item}")
    if verdict.signature:
        print(f"signature: {verdict.signature}")


def _regression_report_id(baseline: dict, candidate: dict, baseline_path: str, candidate_path: str) -> str:
    baseline_id = str((baseline.get("testMetadata") or {}).get("id") or Path(baseline_path).stem)
    candidate_id = str((candidate.get("testMetadata") or {}).get("id") or Path(candidate_path).stem)
    return f"regression-{baseline_id}-vs-{candidate_id}"


def _cmd_regression(args: argparse.Namespace, settings: Settings) -> int:
    baseline_path = Path(args.baseline)
    candidate_path = Path(args.candidate)
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    verdict = compare_benchmarks(
        baseline, candidate, baseline_ref=str(baseline_path), candidate_ref=str(candidate_path)
    )
    if not args.file:
        if args.report_out:
            raise ValueError("--report-out requires --file")
        if args.json:
            _print_json(verdict)
        else:
            _print_verdict(verdict)
        return 0
    defect = verdict_to_defect(
        verdict, baseline, candidate, baseline_ref=str(baseline_path), candidate_ref=str(candidate_path)
    )
    if defect is None:
        print(f"no ticket filed: verdict is {verdict.verdict}")
        return 0
    payload = {
        "report_type": "single",
        "report_id": _regression_report_id(baseline, candidate, str(baseline_path), str(candidate_path)),
        "source": "regression-analysis",
        "defect": defect.model_dump(),
    }
    agent = ReportAgent(settings)
    result = agent.run(payload=payload, verdict=verdict)
    if args.json:
        _print_json(result)
    else:
        _print_run(result)
    if args.report_out:
        out = _write_run_report(settings, result.run_id, Path(args.report_out), backend=agent.backend)
        if args.json:
            print(f"report: {out}", file=sys.stderr)
        else:
            print(f"report: {out}")
    return 0 if result.counts.get("failed", 0) == 0 else 1


def _cmd_serve(args: argparse.Namespace, settings: Settings) -> int:
    import uvicorn

    from .api import create_app

    uvicorn.run(create_app(settings), host=args.host, port=args.port)
    return 0


def _cmd_issues(args: argparse.Namespace, settings: Settings) -> int:
    tickets = build_backend().list_tickets()
    if args.json:
        _print_json([ticket.model_dump() for ticket in tickets])
        return 0
    for ticket in tickets:
        labels = ",".join(ticket.labels)
        print(
            f"{ticket.key or ticket.id}  [{ticket.priority}]  ({ticket.state})  {ticket.title}"
            + (f"  labels={labels}" if labels else "")
        )
    if not tickets:
        print("no tickets")
    return 0


def _add_edit_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--title", help="corrected ticket title")
    parser.add_argument("--priority", choices=_PRIORITIES, help="corrected priority")
    parser.add_argument("--description-file", help="path to a markdown file replacing the defect description")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="report-agent", description="File Plane defect tickets from reports")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="process a report file, literal text, or '-' for stdin")
    run_parser.add_argument("input", help="path to a report file, literal report text, or '-'")
    run_parser.add_argument("--report-out", help="write an HTML run report to this path")
    run_parser.add_argument("--json", action="store_true", help="print the full run result as JSON")

    report_parser = sub.add_parser("report", help="render an HTML report for a stored run")
    report_parser.add_argument("--run", dest="run_id", required=True, help="run id")
    report_parser.add_argument(
        "--out", help="output HTML path (default: REPORT_OUTPUT_DIR/report-<run_id>.html)"
    )
    report_parser.add_argument("--json", action="store_true")

    runs_parser = sub.add_parser("runs", help="list recent runs")
    runs_parser.add_argument("--limit", type=int, default=20)
    runs_parser.add_argument("--json", action="store_true")

    show_parser = sub.add_parser("show", help="show a run by id")
    show_parser.add_argument("run_id")
    show_parser.add_argument("--json", action="store_true")

    reviews_parser = sub.add_parser("reviews", help="list review queue items")
    reviews_parser.add_argument("--status", choices=["pending", "approved", "rejected"])
    reviews_parser.add_argument("--json", action="store_true")

    review_show = sub.add_parser("review-show", help="show one review item")
    review_show.add_argument("review_id")
    review_show.add_argument("--json", action="store_true")

    approve = sub.add_parser("approve", help="approve a pending review (optionally with corrections)")
    approve.add_argument("review_id")
    approve.add_argument("--reviewer")
    approve.add_argument("--note")
    _add_edit_flags(approve)
    approve.add_argument("--json", action="store_true")

    edit = sub.add_parser("edit", help="apply corrections to a pending review's ticket")
    edit.add_argument("review_id")
    edit.add_argument("--reviewer")
    _add_edit_flags(edit)
    edit.add_argument("--json", action="store_true")

    reject = sub.add_parser("reject", help="reject a pending review (closes the ticket)")
    reject.add_argument("review_id")
    reject.add_argument("--reviewer")
    reject.add_argument("--note")
    reject.add_argument("--json", action="store_true")

    issues = sub.add_parser("issues", help="list tickets in Plane (mock or real)")
    issues.add_argument("--json", action="store_true")

    regression = sub.add_parser(
        "regression", help="compare two benchmark summaries; optionally file a regression ticket"
    )
    regression.add_argument("baseline", help="baseline benchmark-summary JSON")
    regression.add_argument("candidate", help="candidate benchmark-summary JSON")
    regression.add_argument("--file", action="store_true", help="file a defect ticket when the verdict is regression")
    regression.add_argument("--report-out", help="write an HTML report for the filed run to this path")
    regression.add_argument("--json", action="store_true")

    serve = sub.add_parser("serve", help="start the HTTP API (uvicorn)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    return parser


_COMMANDS = {
    "run": _cmd_run,
    "report": _cmd_report,
    "runs": _cmd_runs,
    "show": _cmd_show,
    "reviews": _cmd_reviews,
    "review-show": _cmd_review_show,
    "approve": _cmd_approve,
    "edit": _cmd_edit,
    "reject": _cmd_reject,
    "issues": _cmd_issues,
    "regression": _cmd_regression,
    "serve": _cmd_serve,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = Settings()
    try:
        return _COMMANDS[args.command](args, settings)
    except (InputError, ReportError, ReviewError, TicketError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
