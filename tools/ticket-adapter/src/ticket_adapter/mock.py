from __future__ import annotations

import json
import os
import threading
import uuid
from pathlib import Path

from .client import PlaneClient
from .models import IssueCreate, IssueUpdate, PlaneComment, PlaneError, PlaneIssue, utcnow_iso
from .textsim import title_similarity

DEFAULT_STATES = [
    {"id": "state-backlog", "name": "Backlog", "group": "backlog"},
    {"id": "state-todo", "name": "Todo", "group": "unstarted"},
    {"id": "state-in-progress", "name": "In Progress", "group": "started"},
    {"id": "state-done", "name": "Done", "group": "completed"},
    {"id": "state-cancelled", "name": "Cancelled", "group": "cancelled"},
]

_GROUP_FALLBACK_ORDER = ("backlog", "unstarted", "started", "completed", "cancelled")


class MockPlaneClient(PlaneClient):
    """File-backed fake of the Plane REST API. State is stored as JSON so tickets survive restarts."""

    def __init__(
        self,
        store_path: Path,
        *,
        project_id: str = "mock-project",
        project_identifier: str = "OPS",
        workspace_slug: str = "mock-workspace",
        web_url: str | None = None,
    ) -> None:
        self.store_path = Path(store_path)
        self.project_id = project_id
        self.project_identifier = project_identifier
        self.workspace_slug = workspace_slug
        self.web_url = (web_url or "http://localhost:8000/mock-plane").rstrip("/")
        self._lock = threading.RLock()
        with self._lock:
            data = self._load()
            self._save(data)

    # ---- persistence ----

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
            raise PlaneError(f"cannot read mock Plane store {self.store_path}: {exc}") from exc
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

    def _label_by_id(self, data: dict, label_id: str) -> dict | None:
        for label in data["labels"]:
            if label["id"] == label_id:
                return label
        return None

    def _to_issue(self, data: dict, item: dict) -> PlaneIssue:
        state = self._state_by_id(data, item.get("state_id")) or {}
        label_names = []
        for label_id in item.get("label_ids", []):
            label = self._label_by_id(data, label_id)
            if label:
                label_names.append(label["name"])
        sequence_id = int(item.get("sequence_id", 0))
        issue_id = item["id"]
        return PlaneIssue(
            id=issue_id,
            sequence_id=sequence_id,
            identifier=f"{self.project_identifier}-{sequence_id}",
            name=item.get("name", ""),
            description_html=item.get("description_html", ""),
            priority=item.get("priority", "none"),
            state_id=item.get("state_id", ""),
            state_name=state.get("name"),
            state_group=state.get("group"),
            label_ids=list(item.get("label_ids", [])),
            label_names=label_names,
            url=f"{self.web_url}/{self.workspace_slug}/projects/{self.project_id}/issues/{issue_id}",
            created_at=item.get("created_at", ""),
            updated_at=item.get("updated_at", ""),
        )

    @staticmethod
    def _new_id(prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:10]}"

    # ---- labels ----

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

    def label_names(self) -> dict[str, str]:
        with self._lock:
            data = self._load()
            return {label["id"]: label["name"] for label in data["labels"]}

    # ---- states ----

    def list_states(self) -> list[dict]:
        with self._lock:
            data = self._load()
            return [{"id": state["id"], "name": state["name"], "group": state["group"]} for state in data["states"]]

    def resolve_state(self, *, name: str | None = None, group: str | None = None) -> tuple[str, str]:
        with self._lock:
            data = self._load()
            if name:
                for state in data["states"]:
                    if state["name"].casefold() == name.strip().casefold():
                        return state["id"], state["name"]
            if group:
                for state in data["states"]:
                    if state["group"] == group:
                        return state["id"], state["name"]
            if name:
                for fallback in _GROUP_FALLBACK_ORDER:
                    for state in data["states"]:
                        if state["group"] == fallback:
                            return state["id"], state["name"]
            raise PlaneError(f"state not found (name={name!r}, group={group!r})")

    # ---- issues ----

    def list_issues(self) -> list[PlaneIssue]:
        with self._lock:
            data = self._load()
            items = sorted(data["issues"], key=lambda item: int(item.get("sequence_id", 0)))
            return [self._to_issue(data, item) for item in items]

    def get_issue(self, issue_id: str) -> PlaneIssue | None:
        with self._lock:
            data = self._load()
            for item in data["issues"]:
                if item["id"] == issue_id:
                    return self._to_issue(data, item)
            return None

    def search_issues(self, query: str, limit: int = 10) -> list[PlaneIssue]:
        with self._lock:
            data = self._load()
            scored: list[tuple[float, dict]] = []
            for item in data["issues"]:
                sim = title_similarity(item.get("name", ""), query)
                if sim > 0.0:
                    scored.append((sim, item))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [self._to_issue(data, item) for _, item in scored[:limit]]

    def create_issue(self, data: IssueCreate) -> PlaneIssue:
        with self._lock:
            store = self._load()
            if not data.name.strip():
                raise PlaneError("issue name must not be empty")
            known_labels = {label["id"] for label in store["labels"]}
            label_ids = [label_id for label_id in data.label_ids if label_id in known_labels]
            if not label_ids and data.label_ids:
                raise PlaneError("unknown label ids in create_issue")
            state_id = data.state_id
            if state_id is None:
                state_id = self.resolve_state(name="Backlog")[0]
            if self._state_by_id(store, state_id) is None:
                raise PlaneError(f"unknown state id {state_id!r}")
            now = utcnow_iso()
            sequence_id = int(store.get("next_sequence", 1))
            store["next_sequence"] = sequence_id + 1
            item = {
                "id": self._new_id("iss"),
                "sequence_id": sequence_id,
                "name": data.name,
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
            return self._to_issue(store, item)

    def update_issue(self, issue_id: str, data: IssueUpdate) -> PlaneIssue:
        with self._lock:
            store = self._load()
            item = next((issue for issue in store["issues"] if issue["id"] == issue_id), None)
            if item is None:
                raise PlaneError(f"issue {issue_id!r} not found")
            if data.name is not None:
                if not data.name.strip():
                    raise PlaneError("issue name must not be empty")
                item["name"] = data.name
            if data.description_html is not None:
                item["description_html"] = data.description_html
            if data.priority is not None:
                item["priority"] = data.priority
            if data.state_id is not None:
                if self._state_by_id(store, data.state_id) is None:
                    raise PlaneError(f"unknown state id {data.state_id!r}")
                item["state_id"] = data.state_id
            if data.add_label_ids or data.remove_label_ids:
                known_labels = {label["id"] for label in store["labels"]}
                labels = list(item.get("label_ids", []))
                for label_id in data.add_label_ids:
                    if label_id not in known_labels:
                        raise PlaneError(f"unknown label id {label_id!r}")
                    if label_id not in labels:
                        labels.append(label_id)
                labels = [label_id for label_id in labels if label_id not in set(data.remove_label_ids)]
                item["label_ids"] = labels
            item["updated_at"] = utcnow_iso()
            self._save(store)
            return self._to_issue(store, item)

    # ---- comments ----

    def add_comment(self, issue_id: str, comment_html: str) -> PlaneComment:
        with self._lock:
            store = self._load()
            item = next((issue for issue in store["issues"] if issue["id"] == issue_id), None)
            if item is None:
                raise PlaneError(f"issue {issue_id!r} not found")
            comment = {
                "id": self._new_id("cmt"),
                "comment_html": comment_html,
                "created_at": utcnow_iso(),
            }
            item.setdefault("comments", []).append(comment)
            item["updated_at"] = comment["created_at"]
            self._save(store)
            return PlaneComment(id=comment["id"], issue_id=issue_id, comment_html=comment_html, created_at=comment["created_at"])

    def list_comments(self, issue_id: str) -> list[PlaneComment]:
        with self._lock:
            store = self._load()
            item = next((issue for issue in store["issues"] if issue["id"] == issue_id), None)
            if item is None:
                raise PlaneError(f"issue {issue_id!r} not found")
            return [
                PlaneComment(
                    id=comment["id"],
                    issue_id=issue_id,
                    comment_html=comment.get("comment_html", ""),
                    created_at=comment.get("created_at", ""),
                )
                for comment in item.get("comments", [])
            ]
