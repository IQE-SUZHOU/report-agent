from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .backend import TicketBackend, build_backend
from .models import PRIORITIES, Ticket, TicketCreate, TicketError, TicketUpdate
from .render import markdown_to_html
from .settings import TicketAdapterSettings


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


def _print_ticket(ticket: Ticket) -> None:
    labels = ",".join(ticket.labels)
    print(
        f"{ticket.key or ticket.id}  [{ticket.priority}]  ({ticket.state})  {ticket.title}"
        + (f"  labels={labels}" if labels else "")
    )
    if ticket.url:
        print(f"  url: {ticket.url}")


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


# ---- projects ----


def _cmd_projects_list(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    projects = backend.list_projects()
    if args.json:
        _print_json(projects)
        return 0
    for project in projects:
        print(f"{project.id}  {project.key}  {project.name}")
    if not projects:
        print("no projects")
    return 0


# ---- tickets ----


def _cmd_tickets_list(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    tickets = backend.list_tickets()
    if args.json:
        _print_json(tickets)
        return 0
    for ticket in tickets:
        _print_ticket(ticket)
    if not tickets:
        print("no tickets")
    return 0


def _cmd_tickets_get(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    ticket = backend.get_ticket(args.ticket_id)
    if ticket is None:
        print(f"error: ticket {args.ticket_id} not found", file=sys.stderr)
        return 2
    if args.json:
        _print_json(ticket)
    else:
        _print_ticket(ticket)
        if ticket.description_html:
            print(ticket.description_html)
    return 0


def _cmd_tickets_search(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    tickets = backend.search_tickets(args.query, limit=args.limit)
    if args.json:
        _print_json(tickets)
        return 0
    for ticket in tickets:
        _print_ticket(ticket)
    if not tickets:
        print("no matching tickets")
    return 0


def _cmd_tickets_create(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    title = (args.title or "").strip()
    if not title:
        raise ValueError("--title must not be empty")
    description_html = _description_html_from_args(args) or ""
    ticket = backend.create_ticket(
        TicketCreate(
            title=title,
            description_html=description_html,
            priority=args.priority,
            labels=_split_csv(args.labels),
            state=args.state or settings.ticket_default_state,
        )
    )
    if args.json:
        _print_json(ticket)
    else:
        _print_ticket(ticket)
    return 0


def _cmd_tickets_update(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    update = TicketUpdate(
        title=args.title,
        description_html=_description_html_from_args(args),
        priority=args.priority,
        state=args.state,
        add_labels=_split_csv(args.add_labels),
        remove_labels=_split_csv(args.remove_labels),
    )
    if not update.has_changes():
        raise ValueError("nothing to update: provide at least one field option")
    ticket = backend.update_ticket(args.ticket_id, update)
    if args.json:
        _print_json(ticket)
    else:
        _print_ticket(ticket)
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


def _cmd_tickets_comment(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    comment = backend.add_comment(args.ticket_id, _comment_html_from_args(args))
    if args.json:
        _print_json(comment)
    else:
        print(f"comment {comment.id} added to {args.ticket_id}")
    return 0


def _cmd_tickets_comments(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    comments = backend.list_comments(args.ticket_id)
    if args.json:
        _print_json(comments)
        return 0
    for comment in comments:
        print(f"{comment.id}  {comment.created_at}  {comment.body_html}")
    if not comments:
        print("no comments")
    return 0


# ---- labels & states ----


def _cmd_labels_list(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    labels = backend.list_labels()
    if args.json:
        _print_json(labels)
        return 0
    for label in sorted(labels, key=lambda item: item.name.casefold()):
        print(f"{label.id}  {label.name}")
    if not labels:
        print("no labels")
    return 0


def _cmd_labels_ensure(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    mapping = backend.ensure_labels(args.names)
    if args.json:
        _print_json(mapping)
        return 0
    for name, label_id in mapping.items():
        print(f"{label_id}  {name}")
    return 0


def _cmd_states_list(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    states = backend.list_states()
    if args.json:
        _print_json(states)
        return 0
    for state in states:
        print(f"{state.id}  {state.name}  [{state.group}]")
    return 0


def _cmd_states_resolve(args: argparse.Namespace, backend: TicketBackend, settings: TicketAdapterSettings) -> int:
    if not args.name and not args.group:
        raise ValueError("provide --name or --group")
    state = backend.resolve_state(name=args.name, group=args.group)
    if args.json:
        _print_json(state)
    else:
        print(f"{state.id}  {state.name}  [{state.group}]")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ticket-adapter",
        description="Platform-neutral defect ticket adapter CLI (Plane backend today; Jira / Azure DevOps planned)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    projects = sub.add_parser("projects", help="discover projects on the ticket platform")
    projects_sub = projects.add_subparsers(dest="projects_command", required=True)
    p = projects_sub.add_parser("list", help="list projects")
    p.add_argument("--json", action="store_true")

    tickets = sub.add_parser("tickets", help="work with defect tickets")
    tickets_sub = tickets.add_subparsers(dest="tickets_command", required=True)

    p = tickets_sub.add_parser("list", help="list all tickets in the configured project")
    p.add_argument("--json", action="store_true")

    p = tickets_sub.add_parser("get", help="show one ticket by id")
    p.add_argument("ticket_id")
    p.add_argument("--json", action="store_true")

    p = tickets_sub.add_parser("search", help="search tickets by title similarity")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--json", action="store_true")

    p = tickets_sub.add_parser("create", help="create a ticket")
    p.add_argument("--title", required=True)
    p.add_argument("--description-file", help="markdown file rendered to HTML")
    p.add_argument("--description-html", help="raw HTML description")
    p.add_argument("--priority", choices=PRIORITIES, default="medium")
    p.add_argument("--labels", help="comma separated label names (created if missing)")
    p.add_argument("--state", help="state name (defaults to TICKET_DEFAULT_STATE)")
    p.add_argument("--json", action="store_true")

    p = tickets_sub.add_parser("update", help="update a ticket")
    p.add_argument("ticket_id")
    p.add_argument("--title")
    p.add_argument("--description-file", help="markdown file rendered to HTML")
    p.add_argument("--description-html", help="raw HTML description")
    p.add_argument("--priority", choices=PRIORITIES)
    p.add_argument("--state", help="state name (must exist)")
    p.add_argument("--add-labels", help="comma separated label names to add")
    p.add_argument("--remove-labels", help="comma separated label names to remove")
    p.add_argument("--json", action="store_true")

    p = tickets_sub.add_parser("comment", help="append a comment to a ticket")
    p.add_argument("ticket_id")
    p.add_argument("--body", help="markdown/plain text body")
    p.add_argument("--file", help="markdown file rendered to HTML")
    p.add_argument("--html-file", help="raw HTML file")
    p.add_argument("--html", help="raw HTML string")
    p.add_argument("--json", action="store_true")

    p = tickets_sub.add_parser("comments", help="list comments of a ticket")
    p.add_argument("ticket_id")
    p.add_argument("--json", action="store_true")

    labels = sub.add_parser("labels", help="work with project labels")
    labels_sub = labels.add_subparsers(dest="labels_command", required=True)
    p = labels_sub.add_parser("list", help="list labels")
    p.add_argument("--json", action="store_true")
    p = labels_sub.add_parser("ensure", help="ensure labels exist, creating missing ones")
    p.add_argument("names", nargs="+")
    p.add_argument("--json", action="store_true")

    states = sub.add_parser("states", help="work with project workflow states")
    states_sub = states.add_subparsers(dest="states_command", required=True)
    p = states_sub.add_parser("list", help="list states with canonical groups")
    p.add_argument("--json", action="store_true")
    p = states_sub.add_parser("resolve", help="resolve a state by name or group")
    p.add_argument("--name")
    p.add_argument("--group")
    p.add_argument("--json", action="store_true")

    return parser


_HANDLERS = {
    ("projects", "list"): _cmd_projects_list,
    ("tickets", "list"): _cmd_tickets_list,
    ("tickets", "get"): _cmd_tickets_get,
    ("tickets", "search"): _cmd_tickets_search,
    ("tickets", "create"): _cmd_tickets_create,
    ("tickets", "update"): _cmd_tickets_update,
    ("tickets", "comment"): _cmd_tickets_comment,
    ("tickets", "comments"): _cmd_tickets_comments,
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
        backend = build_backend(settings)
        return handler(args, backend, settings)
    except (TicketError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())