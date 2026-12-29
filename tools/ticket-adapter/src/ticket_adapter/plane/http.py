from __future__ import annotations

from typing import Any

import httpx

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


class PlaneHttpBackend:
    """Plane REST API v1 backend (cloud or self-hosted)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        workspace_slug: str,
        project_id: str,
        project_identifier: str = "",
        web_url: str | None = None,
        default_state: str = "Backlog",
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.workspace_slug = workspace_slug
        self.project_id = project_id
        self.project_identifier = project_identifier
        self.default_state = default_state
        self.web_url = (web_url or "https://app.plane.so").rstrip("/")
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if api_key:
            headers["X-API-Key"] = api_key
        self._client = httpx.Client(headers=headers, timeout=timeout, transport=transport)
        self._states: list[dict] | None = None
        self._labels: list[dict] | None = None

    def close(self) -> None:
        self._client.close()

    @property
    def backend_name(self) -> str:
        return "http"

    @property
    def _project_path(self) -> str:
        return f"/api/v1/workspaces/{self.workspace_slug}/projects/{self.project_id}"

    def _p(self, path: str) -> str:
        return f"{self._project_path}{path}"

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._client.request(method, f"{self.base_url}{path}", **kwargs)
        if response.status_code >= 400:
            snippet = response.text[:300]
            raise TicketError(f"Plane API {method} {path} failed ({response.status_code}): {snippet}")
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def _collect(self, path: str, params: dict | None = None) -> list[dict]:
        items: list[dict] = []
        query = dict(params or {})
        for _ in range(20):
            payload = self._request("GET", path, params=query)
            if isinstance(payload, list):
                items.extend(payload)
                break
            if isinstance(payload, dict):
                items.extend(payload.get("results") or payload.get("issues") or [])
                if not payload.get("next_page_results") or not payload.get("next_cursor"):
                    break
                query["cursor"] = payload["next_cursor"]
                continue
            break
        return items

    # ---- projects ----

    def list_projects(self) -> list[Project]:
        items = self._collect(f"/api/v1/workspaces/{self.workspace_slug}/projects/", {"per_page": 100})
        return [
            Project(
                id=str(item.get("id", "")),
                key=str(item.get("identifier", "")),
                name=str(item.get("name", "")),
                url=f"{self.web_url}/{self.workspace_slug}/projects/{item.get('id', '')}",
            )
            for item in items
        ]

    # ---- labels ----

    def _load_labels(self) -> list[dict]:
        if self._labels is None:
            self._labels = self._collect(self._p("/labels/"), {"per_page": 100})
        return self._labels

    def _label_names(self) -> dict[str, str]:
        return {str(item.get("id")): str(item.get("name", "")) for item in self._load_labels()}

    def list_labels(self) -> list[Label]:
        return [Label(id=str(item.get("id", "")), name=str(item.get("name", ""))) for item in self._load_labels()]

    def ensure_labels(self, names: list[str]) -> dict[str, str]:
        labels = self._load_labels()
        by_name = {str(item.get("name", "")).casefold(): item for item in labels}
        result: dict[str, str] = {}
        for raw in names:
            name = (raw or "").strip()
            if not name:
                continue
            existing = by_name.get(name.casefold())
            if existing is None:
                created = self._request("POST", self._p("/labels/"), json={"name": name})
                existing = {"id": str(created.get("id")), "name": name}
                labels.append(existing)
                by_name[name.casefold()] = existing
            result[raw] = str(existing["id"])
        return result

    # ---- states ----

    def _load_states(self) -> list[dict]:
        if self._states is None:
            self._states = self._collect(self._p("/states/"), {"per_page": 100})
        return self._states

    def _require_state(self, name: str) -> dict:
        for state in self._load_states():
            if str(state.get("name", "")).casefold() == name.strip().casefold():
                return state
        raise TicketError(f"state not found: {name!r}")

    def list_states(self) -> list[State]:
        return [
            State(id=str(state.get("id", "")), name=str(state.get("name", "")), group=str(state.get("group", "")))
            for state in self._load_states()
        ]

    def resolve_state(self, *, name: str | None = None, group: str | None = None) -> State:
        states = self._load_states()
        if name:
            for state in states:
                if str(state.get("name", "")).casefold() == name.strip().casefold():
                    return State(id=str(state["id"]), name=str(state["name"]), group=str(state.get("group", "")))
        if group:
            for state in states:
                if state.get("group") == group:
                    return State(id=str(state["id"]), name=str(state["name"]), group=str(state.get("group", "")))
        if name:
            for fallback in ("backlog", "unstarted", "started", "completed", "cancelled"):
                for state in states:
                    if state.get("group") == fallback:
                        return State(id=str(state["id"]), name=str(state["name"]), group=str(state.get("group", "")))
        raise TicketError(f"state not found (name={name!r}, group={group!r})")

    # ---- mapping ----

    def _to_ticket(self, item: dict) -> Ticket:
        state_ref = item.get("state")
        if isinstance(state_ref, dict):
            state_name = str(state_ref.get("name", ""))
            state_group = str(state_ref.get("group", ""))
        else:
            match = next((s for s in self._load_states() if str(s.get("id")) == str(state_ref)), None)
            state_name = str(match.get("name", "")) if match else ""
            state_group = str(match.get("group", "")) if match else ""
        label_map = self._label_names()
        label_names: list[str] = []
        for label_ref in item.get("labels") or []:
            if isinstance(label_ref, dict):
                label_name = str(label_ref.get("name", "")) or label_map.get(str(label_ref.get("id", "")), "")
            else:
                label_name = label_map.get(str(label_ref), "")
            if label_name:
                label_names.append(label_name)
        ticket_id = str(item.get("id", ""))
        sequence_id = int(item.get("sequence_id") or 0)
        key = f"{self.project_identifier}-{sequence_id}" if self.project_identifier else str(sequence_id)
        return Ticket(
            id=ticket_id,
            key=key,
            title=str(item.get("name", "")),
            description_html=str(item.get("description_html") or item.get("description") or ""),
            priority=str(item.get("priority") or "none"),
            state=state_name,
            state_group=state_group,
            labels=label_names,
            url=f"{self.web_url}/{self.workspace_slug}/projects/{self.project_id}/issues/{ticket_id}",
            created_at=str(item.get("created_at") or ""),
            updated_at=str(item.get("updated_at") or ""),
        )

    # ---- tickets ----

    def list_tickets(self) -> list[Ticket]:
        return [self._to_ticket(item) for item in self._collect(self._p("/issues/"), {"per_page": 100})]

    def get_ticket(self, ticket_id: str) -> Ticket | None:
        try:
            payload = self._request("GET", self._p(f"/issues/{ticket_id}/"))
        except TicketError:
            return None
        if not isinstance(payload, dict):
            return None
        return self._to_ticket(payload)

    def search_tickets(self, query: str, limit: int = 10) -> list[Ticket]:
        candidates = self.list_tickets()
        scored = [(title_similarity(ticket.title, query), ticket) for ticket in candidates]
        scored = [(score, ticket) for score, ticket in scored if score > 0.0]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [ticket for _, ticket in scored[:limit]]

    def create_ticket(self, data: TicketCreate) -> Ticket:
        payload: dict[str, Any] = {
            "name": data.title,
            "description_html": data.description_html,
            "priority": data.priority,
        }
        if data.labels:
            payload["labels"] = list(self.ensure_labels(data.labels).values())
        state = data.state or self.default_state
        if state:
            payload["state"] = str(self._require_state(state)["id"])
        created = self._request("POST", self._p("/issues/"), json=payload)
        return self._to_ticket(created)

    def update_ticket(self, ticket_id: str, data: TicketUpdate) -> Ticket:
        payload: dict[str, Any] = {}
        if data.title is not None:
            payload["name"] = data.title
        if data.description_html is not None:
            payload["description_html"] = data.description_html
        if data.priority is not None:
            payload["priority"] = data.priority
        if data.state is not None:
            payload["state"] = str(self._require_state(data.state)["id"])
        if data.add_labels or data.remove_labels:
            current = self.get_ticket(ticket_id)
            if current is None:
                raise TicketError(f"ticket {ticket_id!r} not found")
            name_to_id = {name.casefold(): label_id for label_id, name in self._label_names().items()}
            labels = [name_to_id[name.casefold()] for name in current.labels if name.casefold() in name_to_id]
            for label_id in self.ensure_labels(data.add_labels).values():
                if label_id not in labels:
                    labels.append(label_id)
            remove_ids = {name_to_id[name.casefold()] for name in data.remove_labels if name.casefold() in name_to_id}
            labels = [label_id for label_id in labels if label_id not in remove_ids]
            payload["labels"] = labels
        updated = self._request("PATCH", self._p(f"/issues/{ticket_id}/"), json=payload)
        return self._to_ticket(updated)

    # ---- comments ----

    def add_comment(self, ticket_id: str, body_html: str) -> Comment:
        created = self._request("POST", self._p(f"/issues/{ticket_id}/comments/"), json={"comment_html": body_html})
        return Comment(
            id=str(created.get("id", "")),
            ticket_id=ticket_id,
            body_html=str(created.get("comment_html") or body_html),
            created_at=str(created.get("created_at") or utcnow_iso()),
        )

    def list_comments(self, ticket_id: str) -> list[Comment]:
        return [
            Comment(
                id=str(item.get("id", "")),
                ticket_id=ticket_id,
                body_html=str(item.get("comment_html") or item.get("comment_stripped") or ""),
                created_at=str(item.get("created_at") or ""),
            )
            for item in self._collect(self._p(f"/issues/{ticket_id}/comments/"), {"per_page": 100})
        ]