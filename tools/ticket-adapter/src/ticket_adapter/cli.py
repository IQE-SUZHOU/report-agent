from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .client import PlaneClient, build_client
from .models import IssueCreate, IssueUpdate, PlaneError, PlaneIssue
from .render import markdown_to_html
from .settings import TicketAdapterSettings

_PRIORITIES = ["urgent", "high", "medium", "low", "none"]


def _print_json(data) -> None:
    if hasattr(data, "model_dump"):
        data = data.model_dump()
    elif isinstance(data, list):
        data = [item.model_dump() if hasattr(item, "model_dump") else item for item in data]
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _print_issue(issue: PlaneIssue) -> None:
    labels = ",".join(issue.label_names)
    print(
        f"{issue.identifier}  [{issue.priority}]  ({issue.state_name or issue.state_id})  {issue.name}"
        + (f"  labels={labels}" if labels else "")
    )
    if issue.url:
        print(f"  url: {issue.url}")


def _description_html_from_args(args: argparse.Namespace) -> str | None:
    description_file = getattr(args, "description_file", None)
    description_html = getattr(args, "description_html", None)
    if description_file and description_html:
        raise ValueError("provide only one of: --description-file, --description-html")
    if description_file:
        return markdown_to_html(Path(description_file).read_text(encoding="utf-8"))
    if description_html:
        return description_html
    return None


# ---- issues ----


def _cmd_issues_list(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    issues = plane.list_issues()
    if args.json:
        _print_json(issues)
        return 0
    for issue in issues:
        _print_issue(issue)
    if not issues:
        print("no tickets")
    return 0


def _cmd_issues_get(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    issue = plane.get_issue(args.issue_id)
    if issue is None:
        print(f"error: issue {args.issue_id} not found", file=sys.stderr)
        return 2
    if args.json:
        _print_json(issue)
    else:
        _print_issue(issue)
        if issue.description_html:
            print(issue.description_html)
    return 0


def _cmd_issues_search(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    issues = plane.search_issues(args.query, limit=args.limit)
    if args.json:
        _print_json(issues)
        return 0
    for issue in issues:
        _print_issue(issue)
    if not issues:
        print("no matching tickets")
    return 0


def _cmd_issues_create(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    title = (args.title or "").strip()
    if not title:
        raise ValueError("--title must not be empty")
    description_html = _description_html_from_args(args) or ""
    labels = _split_csv(args.labels)
    label_ids = [plane.ensure_labels(labels)[label] for label in labels] if labels else []
    state_id = plane.resolve_state(name=args.state or settings.plane_default_state)[0]
    issue = plane.create_issue(
        IssueCreate(
            name=title,
            description_html=description_html,
            priority=args.priority,
            label_ids=label_ids,
            state_id=state_id,
        )
    )
    if args.json:
        _print_json(issue)
    else:
        _print_issue(issue)
    return 0


def _cmd_issues_update(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    description_html = _description_html_from_args(args)
    add_labels = _split_csv(args.add_labels)
    remove_labels = _split_csv(args.remove_labels)
    add_ids = [plane.ensure_labels(add_labels)[label] for label in add_labels] if add_labels else []
    remove_ids: list[str] = []
    if remove_labels:
        known = {name.casefold(): label_id for label_id, name in plane.label_names().items()}
        remove_ids = [known[label.casefold()] for label in remove_labels if label.casefold() in known]
    state_id = plane.resolve_state(name=args.state)[0] if args.state else None
    update = IssueUpdate(
        name=args.title,
        description_html=description_html,
        priority=args.priority,
        state_id=state_id,
        add_label_ids=add_ids,
        remove_label_ids=remove_ids,
    )
    if not update.has_changes():
        raise ValueError("nothing to update: provide at least one field option")
    issue = plane.update_issue(args.issue_id, update)
    if args.json:
        _print_json(issue)
    else:
        _print_issue(issue)
    return 0


def _comment_html_from_args(args: argparse.Namespace) -> str:
    sources = [name for name in ("body", "file", "html_file", "html") if getattr(args, name)]
    if len(sources) != 1:
        raise ValueError("provide exactly one of: --body, --file, --html-file, --html")
    if args.body:
        return markdown_to_html(args.body)
    if args.file:
        return markdown_to_html(Path(args.file).read_text(encoding="utf-8"))
    if args.html_file:
        return Path(args.html_file).read_text(encoding="utf-8")
    return args.html


def _cmd_issues_comment(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    comment = plane.add_comment(args.issue_id, _comment_html_from_args(args))
    if args.json:
        _print_json(comment)
    else:
        print(f"comment {comment.id} added to {args.issue_id}")
    return 0


def _cmd_issues_comments(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    comments = plane.list_comments(args.issue_id)
    if args.json:
        _print_json(comments)
        return 0
    for comment in comments:
        print(f"{comment.id}  {comment.created_at}  {comment.comment_html}")
    if not comments:
        print("no comments")
    return 0


# ---- labels & states ----


def _cmd_labels_list(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    names = plane.label_names()
    if args.json:
        _print_json(names)
        return 0
    for label_id, name in sorted(names.items(), key=lambda pair: pair[1].casefold()):
        print(f"{label_id}  {name}")
    if not names:
        print("no labels")
    return 0


def _cmd_labels_ensure(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    mapping = plane.ensure_labels(args.names)
    if args.json:
        _print_json(mapping)
        return 0
    for name, label_id in mapping.items():
        print(f"{label_id}  {name}")
    return 0


def _cmd_states_list(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    states = plane.list_states()
    if args.json:
        _print_json(states)
        return 0
    for state in states:
        print(f"{state['id']}  {state['name']}  [{state['group']}]")
    return 0


def _cmd_states_resolve(args: argparse.Namespace, plane: PlaneClient, settings: TicketAdapterSettings) -> int:
    if not args.name and not args.group:
        raise ValueError("provide --name or --group")
    state_id, name = plane.resolve_state(name=args.name, group=args.group)
    if args.json:
        _print_json({"id": state_id, "name": name})
    else:
        print(f"{state_id}  {name}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ticket-adapter", description="Plane defect ticket adapter CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    issues = sub.add_parser("issues", help="work with Plane tickets")
    issues_sub = issues.add_subparsers(dest="issues_command", required=True)

    p = issues_sub.add_parser("list", help="list all tickets")
    p.add_argument("--json", action="store_true")

    p = issues_sub.add_parser("get", help="show one ticket by id")
    p.add_argument("issue_id")
    p.add_argument("--json", action="store_true")

    p = issues_sub.add_parser("search", help="search tickets by title similarity")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--json", action="store_true")

    p = issues_sub.add_parser("create", help="create a ticket")
    p.add_argument("--title", required=True)
    p.add_argument("--description-file", help="markdown file rendered to HTML")
    p.add_argument("--description-html", help="raw HTML description")
    p.add_argument("--priority", choices=_PRIORITIES, default="medium")
    p.add_argument("--labels", help="comma separated label names")
    p.add_argument("--state", help="state name (defaults to PLANE_DEFAULT_STATE)")
    p.add_argument("--json", action="store_true")

    p = issues_sub.add_parser("update", help="update a ticket")
    p.add_argument("issue_id")
    p.add_argument("--title")
    p.add_argument("--description-file", help="markdown file rendered to HTML")
    p.add_argument("--description-html", help="raw HTML description")
    p.add_argument("--priority", choices=_PRIORITIES)
    p.add_argument("--state", help="state name")
    p.add_argument("--add-labels", help="comma separated label names to add")
    p.add_argument("--remove-labels", help="comma separated label names to remove")
    p.add_argument("--json", action="store_true")

    p = issues_sub.add_parser("comment", help="append a comment to a ticket")
    p.add_argument("issue_id")
    p.add_argument("--body", help="markdown/plain text body")
    p.add_argument("--file", help="markdown file rendered to HTML")
    p.add_argument("--html-file", help="raw HTML file")
    p.add_argument("--html", help="raw HTML string")
    p.add_argument("--json", action="store_true")

    p = issues_sub.add_parser("comments", help="list comments of a ticket")
    p.add_argument("issue_id")
    p.add_argument("--json", action="store_true")

    labels = sub.add_parser("labels", help="work with project labels")
    labels_sub = labels.add_subparsers(dest="labels_command", required=True)
    p = labels_sub.add_parser("list", help="list labels")
    p.add_argument("--json", action="store_true")
    p = labels_sub.add_parser("ensure", help="ensure labels exist, creating missing ones")
    p.add_argument("names", nargs="+")
    p.add_argument("--json", action="store_true")

    states = sub.add_parser("states", help="work with project states")
    states_sub = states.add_subparsers(dest="states_command", required=True)
    p = states_sub.add_parser("list", help="list states")
    p.add_argument("--json", action="store_true")
    p = states_sub.add_parser("resolve", help="resolve a state id by name or group")
    p.add_argument("--name")
    p.add_argument("--group")
    p.add_argument("--json", action="store_true")

    return parser


_HANDLERS = {
    ("issues", "list"): _cmd_issues_list,
    ("issues", "get"): _cmd_issues_get,
    ("issues", "search"): _cmd_issues_search,
    ("issues", "create"): _cmd_issues_create,
    ("issues", "update"): _cmd_issues_update,
    ("issues", "comment"): _cmd_issues_comment,
    ("issues", "comments"): _cmd_issues_comments,
    ("labels", "list"): _cmd_labels_list,
    ("labels", "ensure"): _cmd_labels_ensure,
    ("states", "list"): _cmd_states_list,
    ("states", "resolve"): _cmd_states_resolve,
}


def main(argv: list[str] | None = None, settings: TicketAdapterSettings | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = settings or TicketAdapterSettings()
    sub_command = getattr(args, f"{args.command}_command", None)
    handler = _HANDLERS[(args.command, sub_command)]
    try:
        plane = build_client(settings)
        return handler(args, plane, settings)
    except (PlaneError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
