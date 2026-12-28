from __future__ import annotations

from typing import Any

import httpx

from .client import PlaneClient
from .models import IssueCreate, IssueUpdate, PlaneComment, PlaneError, PlaneIssue, utcnow_iso
from .textsim import title_similarity


class HttpPlaneClient(PlaneClient):
    """Plane REST API v1 client (cloud or self-hosted)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        workspace_slug: str,
        project_id: str,
        project_identifier: str = "",
        web_url: str | None = None,
        timeout: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.workspace_slug = workspace_slug
        self.project_id = project_id
        self.project_identifier = project_identifier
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
    def _project_path(self) -> str:
        return f"/api/v1/workspaces/{self.workspace_slug}/projects/{self.project_id}"

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._client.request(method, f"{self.base_url}{self._project_path}{path}", **kwargs)
        if response.status_code >= 400:
            snippet = response.text[:300]
            raise PlaneError(f"Plane API {method} {path} failed ({response.status_code}): {snippet}")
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

    # ---- labels ----

    def _load_labels(self) -> list[dict]:
        if self._labels is None:
            self._labels = self._collect("/labels/", {"per_page": 100})
        return self._labels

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
                created = self._request("POST", "/labels/", json={"name": name})
                existing = {"id": str(created.get("id")), "name": name}
                labels.append(existing)
                by_name[name.casefold()] = existing
            result[raw] = str(existing["id"])
        return result

    def label_names(self) -> dict[str, str]:
        return {str(item.get("id")): str(item.get("name", "")) for item in self._load_labels()}

    # ---- states ----

    def _load_states(self) -> list[dict]:
        if self._states is None:
            self._states = self._collect("/states/", {"per_page": 100})
        return self._states

    def list_states(self) -> list[dict]:
        return [
            {"id": str(state.get("id", "")), "name": str(state.get("name", "")), "group": str(state.get("group", ""))}
            for state in self._load_states()
        ]

    def resolve_state(self, *, name: str | None = None, group: str | None = None) -> tuple[str, str]:
        states = self._load_states()
        if name:
            for state in states:
                if str(state.get("name", "")).casefold() == name.strip().casefold():
                    return str(state["id"]), str(state["name"])
        if group:
            for state in states:
                if state.get("group") == group:
                    return str(state["id"]), str(state["name"])
        if name:
            for fallback in ("backlog", "unstarted", "started", "completed", "cancelled"):
                for state in states:
                    if state.get("group") == fallback:
                        return str(state["id"]), str(state["name"])
        raise PlaneError(f"state not found (name={name!r}, group={group!r})")

    # ---- mapping ----

    def _to_issue(self, item: dict) -> PlaneIssue:
        state_ref = item.get("state")
        state_id = state_ref.get("id") if isinstance(state_ref, dict) else state_ref
        state_name = state_ref.get("name") if isinstance(state_ref, dict) else None
        state_group = state_ref.get("group") if isinstance(state_ref, dict) else None
        label_map = self.label_names()
        label_ids: list[str] = []
        label_names_list: list[str] = []
        for label_ref in item.get("labels") or []:
            if isinstance(label_ref, dict):
                label_id = str(label_ref.get("id", ""))
                label_name = str(label_ref.get("name", "")) or label_map.get(label_id, "")
            else:
                label_id = str(label_ref)
                label_name = label_map.get(label_id, "")
            label_ids.append(label_id)
            if label_name:
                label_names_list.append(label_name)
        issue_id = str(item.get("id", ""))
        sequence_id = int(item.get("sequence_id") or 0)
        identifier = f"{self.project_identifier}-{sequence_id}" if self.project_identifier else str(sequence_id)
        return PlaneIssue(
            id=issue_id,
            sequence_id=sequence_id,
            identifier=identifier,
            name=str(item.get("name", "")),
            description_html=str(item.get("description_html") or item.get("description") or ""),
            priority=str(item.get("priority") or "none"),
            state_id=str(state_id or ""),
            state_name=state_name,
            state_group=state_group,
            label_ids=label_ids,
            label_names=label_names_list,
            url=f"{self.web_url}/{self.workspace_slug}/projects/{self.project_id}/issues/{issue_id}",
            created_at=str(item.get("created_at") or ""),
            updated_at=str(item.get("updated_at") or ""),
        )

    # ---- issues ----

    def list_issues(self) -> list[PlaneIssue]:
        return [self._to_issue(item) for item in self._collect("/issues/", {"per_page": 100})]

    def get_issue(self, issue_id: str) -> PlaneIssue | None:
        try:
            payload = self._request("GET", f"/issues/{issue_id}/")
        except PlaneError:
            return None
        if not isinstance(payload, dict):
            return None
        return self._to_issue(payload)

    def search_issues(self, query: str, limit: int = 10) -> list[PlaneIssue]:
        candidates = self.list_issues()
        scored = [(title_similarity(issue.name, query), issue) for issue in candidates]
        scored = [(score, issue) for score, issue in scored if score > 0.0]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [issue for _, issue in scored[:limit]]

    def create_issue(self, data: IssueCreate) -> PlaneIssue:
        payload: dict[str, Any] = {
            "name": data.name,
            "description_html": data.description_html,
            "priority": data.priority,
        }
        if data.label_ids:
            payload["labels"] = data.label_ids
        if data.state_id:
            payload["state"] = data.state_id
        created = self._request("POST", "/issues/", json=payload)
        return self._to_issue(created)

    def update_issue(self, issue_id: str, data: IssueUpdate) -> PlaneIssue:
        payload: dict[str, Any] = {}
        if data.name is not None:
            payload["name"] = data.name
        if data.description_html is not None:
            payload["description_html"] = data.description_html
        if data.priority is not None:
            payload["priority"] = data.priority
        if data.state_id is not None:
            payload["state"] = data.state_id
        if data.add_label_ids or data.remove_label_ids:
            current = self.get_issue(issue_id)
            if current is None:
                raise PlaneError(f"issue {issue_id!r} not found")
            labels = list(current.label_ids)
            for label_id in data.add_label_ids:
                if label_id not in labels:
                    labels.append(label_id)
            labels = [label_id for label_id in labels if label_id not in set(data.remove_label_ids)]
            payload["labels"] = labels
        updated = self._request("PATCH", f"/issues/{issue_id}/", json=payload)
        return self._to_issue(updated)

    # ---- comments ----

    def add_comment(self, issue_id: str, comment_html: str) -> PlaneComment:
        created = self._request("POST", f"/issues/{issue_id}/comments/", json={"comment_html": comment_html})
        return PlaneComment(
            id=str(created.get("id", "")),
            issue_id=issue_id,
            comment_html=str(created.get("comment_html") or comment_html),
            created_at=str(created.get("created_at") or utcnow_iso()),
        )

    def list_comments(self, issue_id: str) -> list[PlaneComment]:
        return [
            PlaneComment(
                id=str(item.get("id", "")),
                issue_id=issue_id,
                comment_html=str(item.get("comment_html") or item.get("comment_stripped") or ""),
                created_at=str(item.get("created_at") or ""),
            )
            for item in self._collect(f"/issues/{issue_id}/comments/", {"per_page": 100})
        ]
