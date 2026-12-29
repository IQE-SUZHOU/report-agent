from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path

from ..models import (
    Comment,
    Label,
    Project,
    State,
    Ticket,
    TicketCreate,
    TicketError,
    TicketUpdate,
    utcnow_iso,
)
from ..textsim import title_similarity

DEFAULT_STATES = [
    {"id": "state-backlog", "name": "Backlog", "group": "backlog"},
    {"id": "state-todo", "name": "Todo", "group": "unstarted"},
    {"id": "state-in-progress", "name": "In Progress", "group": "started"},
    {"id": "state-done", "name": "Done", "group": "completed"},
    {"id": "state-cancelled", "name": "Cancelled", "group": "cancelled"},
]

_GROUP_FALLBACK_ORDER = ("backlog", "unstarted", "started", "completed", "cancelled")


class PlaneMockBackend:
    """File-backed fake of the Plane REST API. State is stored as JSON so tickets survive restarts."""

    def __init__(
        self,
        store_path: Path,
        *,
        project_id: str = "mock-project",
        project_identifier: str = "OPS",
        workspace_slug: str = "mock-workspace",
        web_url: str | None = None,
        default_state: str = "Backlog",
    ) -> None:
        self.store_path = Path(store_path)
        self.project_id = project_id
        self.project_identifier = project_identifier
        self.workspace_slug = workspace_slug
        self.default_state = default_state
        self.web_url = (web_url or "http://localhost:8000/mock-plane").rstrip("/")
        self._lock = threading.RLock()
        with self._lock:
            data = self._load()
            self._save(data)

    # ---- persistence ----

    @property
    def backend_name(self) -> str:
        return "mock"

    def _default_data(self) -> dict:
        return {
            "states": [dict(item) for item in DEFAULT_STATES],
            "labels": [],
            "issues": [],
            "next_sequence": 1,
        }

    def _load(self) -> dict:
        if not self.store_path.exists():
            return self._default_data()
        try:
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise TicketError(f"cannot read mock Plane store {self.store_path}: {exc}") from exc
        base = self._default_data()
        for key, value in base.items():
            data.setdefault(key, value)
        return data

    def _save(self, data: dict) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store_path.with_suffix(self.store_path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.store_path)

    # ---- helpers ----

    def _state_by_id(self, data: dict, state_id: str | None) -> dict | None:
        for state in data["states"]:
            if state["id"] == state_id:
                return state
        return None

    def _require_state(self, data: dict, name: str) -> dict:
        for state in data["states"]:
            if state["name"].casefold() == name.strip().casefold():
                return state
        raise TicketError(f"state not found: {name!r}")

    def _label_by_id(self, data: dict, label_id: str) -> dict | None:
        for label in data["labels"]:
            if label["id"] == label_id:
                return label
        return None

    def _to_ticket(self, data: dict, item: dict) -> Ticket:
        state = self._state_by_id(data, item.get("state_id")) or {}
        label_names = []
        for label_id in item.get("label_ids", []):
            label = self._label_by_id(data, label_id)
            if label:
                label_names.append(label["name"])
        sequence_id = int(item.get("sequence_id", 0))
        ticket_id = item["id"]
        return Ticket(
            id=ticket_id,
            key=f"{self.project_identifier}-{sequence_id}",
            title=item.get("name", ""),
            description_html=item.get("description_html", ""),
            priority=item.get("priority", "none"),
            state=state.get("name", ""),
            state_group=state.get("group", ""),
            labels=label_names,
            url=f"{self.web_url}/{self.workspace_slug}/projects/{self.project_id}/issues/{ticket_id}",
            created_at=item.get("created_at", ""),
            updated_at=item.get("updated_at", ""),
        )

    @staticmethod
    def _new_id(prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:10]}"

    # ---- projects ----

    def list_projects(self) -> list[Project]:
        return [
            Project(
                id=self.project_id,
                key=self.project_identifier,
                name=self.project_identifier,
                url=f"{self.web_url}/{self.workspace_slug}/projects/{self.project_id}",
            )
        ]

    # ---- labels ----

    def list_labels(self) -> list[Label]:
        with self._lock:
            data = self._load()
            return [Label(id=label["id"], name=label["name"]) for label in data["labels"]]

    def ensure_labels(self, names: list[str]) -> dict[str, str]:
        with self._lock:
            data = self._load()
            result: dict[str, str] = {}
            by_name = {label["name"].casefold(): label for label in data["labels"]}
            for raw in names:
                name = (raw or "").strip()
                if not name:
                    continue
                existing = by_name.get(name.casefold())
                if existing is None:
                    existing = {"id": self._new_id("lbl"), "name": name}
                    data["labels"].append(existing)
                    by_name[name.casefold()] = existing
                result[raw] = existing["id"]
            self._save(data)
            return result

    # ---- states ----

    def list_states(self) -> list[State]:
        with self._lock:
            data = self._load()
            return [State(id=state["id"], name=state["name"], group=state["group"]) for state in data["states"]]

    def resolve_state(self, *, name: str | None = None, group: str | None = None) -> State:
        with self._lock:
            data = self._load()
            if name:
                for state in data["states"]:
                    if state["name"].casefold() == name.strip().casefold():
                        return State(**state)
            if group:
                for state in data["states"]:
                    if state["group"] == group:
                        return State(**state)
            if name:
                for fallback in _GROUP_FALLBACK_ORDER:
                    for state in data["states"]:
                        if state["group"] == fallback:
                            return State(**state)
            raise TicketError(f"state not found (name={name!r}, group={group!r})")

    # ---- tickets ----

    def list_tickets(self) -> list[Ticket]:
        with self._lock:
            data = self._load()
            items = sorted(data["issues"], key=lambda item: int(item.get("sequence_id", 0)))
            return [self._to_ticket(data, item) for item in items]

    def get_ticket(self, ticket_id: str) -> Ticket | None:
        with self._lock:
            data = self._load()
            for item in data["issues"]:
                if item["id"] == ticket_id:
                    return self._to_ticket(data, item)
            return None

    def search_tickets(self, query: str, limit: int = 10) -> list[Ticket]:
        with self._lock:
            data = self._load()
            scored: list[tuple[float, dict]] = []
            for item in data["issues"]:
                sim = title_similarity(item.get("name", ""), query)
                if sim > 0.0:
                    scored.append((sim, item))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [self._to_ticket(data, item) for _, item in scored[:limit]]

    def create_ticket(self, data: TicketCreate) -> Ticket:
        if not data.title.strip():
            raise TicketError("ticket title must not be empty")
        label_ids = list(self.ensure_labels(data.labels).values())
        with self._lock:
            store = self._load()
            state = data.state or self.default_state
            if state:
                state_id = self._require_state(store, state)["id"]
            else:
                state_id = self.resolve_state(group="backlog").id
            now = utcnow_iso()
            sequence_id = int(store.get("next_sequence", 1))
            store["next_sequence"] = sequence_id + 1
            item = {
                "id": self._new_id("iss"),
                "sequence_id": sequence_id,
                "name": data.title,
                "description_html": data.description_html,
                "priority": data.priority,
                "state_id": state_id,
                "label_ids": label_ids,
                "comments": [],
                "created_at": now,
                "updated_at": now,
            }
            store["issues"].append(item)
            self._save(store)
            return self._to_ticket(store, item)

    def update_ticket(self, ticket_id: str, data: TicketUpdate) -> Ticket:
        add_ids = list(self.ensure_labels(data.add_labels).values()) if data.add_labels else []
        with self._lock:
            store = self._load()
            item = next((issue for issue in store["issues"] if issue["id"] == ticket_id), None)
            if item is None:
                raise TicketError(f"ticket {ticket_id!r} not found")
            if data.title is not None:
                if not data.title.strip():
                    raise TicketError("ticket title must not be empty")
                item["name"] = data.title
            if data.description_html is not None:
                item["description_html"] = data.description_html
            if data.priority is not None:
                item["priority"] = data.priority
            if data.state is not None:
                item["state_id"] = self._require_state(store, data.state)["id"]
            if add_ids or data.remove_labels:
                labels = list(item.get("label_ids", []))
                for label_id in add_ids:
                    if label_id not in labels:
                        labels.append(label_id)
                if data.remove_labels:
                    removed_names = {name.strip().casefold() for name in data.remove_labels}
                    labels = [
                        label_id
                        for label_id in labels
                        if (self._label_by_id(store, label_id) or {}).get("name", "").casefold() not in removed_names
                    ]
                item["label_ids"] = labels
            item["updated_at"] = utcnow_iso()
            self._save(store)
            return self._to_ticket(store, item)

    # ---- comments ----

    def add_comment(self, ticket_id: str, body_html: str) -> Comment:
        with self._lock:
            store = self._load()
            item = next((issue for issue in store["issues"] if issue["id"] == ticket_id), None)
            if item is None:
                raise TicketError(f"ticket {ticket_id!r} not found")
            comment = {
                "id": self._new_id("cmt"),
                "comment_html": body_html,
                "created_at": utcnow_iso(),
            }
            item.setdefault("comments", []).append(comment)
            item["updated_at"] = comment["created_at"]
            self._save(store)
            return Comment(id=comment["id"], ticket_id=ticket_id, body_html=body_html, created_at=comment["created_at"])

    def list_comments(self, ticket_id: str) -> list[Comment]:
        with self._lock:
            store = self._load()
            item = next((issue for issue in store["issues"] if issue["id"] == ticket_id), None)
            if item is None:
                raise TicketError(f"ticket {ticket_id!r} not found")
            return [
                Comment(
                    id=comment["id"],
                    ticket_id=ticket_id,
                    body_html=comment.get("comment_html", ""),
                    created_at=comment.get("created_at", ""),
                )
                for comment in item.get("comments", [])
            ]