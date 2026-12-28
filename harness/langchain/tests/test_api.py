from fastapi.testclient import TestClient

from report_agent.api import create_app

from conftest import EXAMPLES


def _client(settings):
    return TestClient(create_app(settings))


def test_health_and_root(settings):
    client = _client(settings)
    assert client.get("/").status_code == 200
    health = client.get("/api/health").json()
    assert health == {"status": "ok", "llm_mode": "mock", "plane_backend": "mock"}


def test_report_text_and_review_flow(settings):
    client = _client(settings)
    summary_text = (EXAMPLES / "summary_report.md").read_text(encoding="utf-8")

    response = client.post("/api/reports", json={"text": summary_text})
    assert response.status_code == 200
    run = response.json()
    assert run["report_type"] == "test_summary"
    assert run["counts"]["created"] == 3
    assert all(outcome["review_id"] for outcome in run["outcomes"])

    issues = client.get("/api/plane/issues").json()
    assert len(issues) == 3
    assert all("needs-review" in issue["label_names"] for issue in issues)

    reviews = client.get("/api/reviews", params={"status": "pending"}).json()
    assert len(reviews) == 3

    first_id = reviews[0]["id"]
    edited = client.post(f"/api/reviews/{first_id}/edit", json={"title": "Retitled by API reviewer", "priority": "low"})
    assert edited.status_code == 200
    assert edited.json()["title"] == "Retitled by API reviewer"
    assert edited.json()["status"] == "pending"

    approved = client.post(f"/api/reviews/{first_id}/approve", json={"reviewer": "api-user", "note": "ok"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    second_id = reviews[1]["id"]
    rejected = client.post(f"/api/reviews/{second_id}/reject", json={"reviewer": "api-user", "note": "duplicate"})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    assert client.post(f"/api/reviews/{first_id}/approve", json={}).status_code == 409
    assert client.post("/api/reviews/rev-missing/approve", json={}).status_code == 404
    assert client.get("/api/reviews", params={"status": "bogus"}).status_code == 422

    run_detail = client.get(f"/api/runs/{run['run_id']}")
    assert run_detail.status_code == 200
    assert run_detail.json()["report_id"] == "TR-2026-12-28"
    assert len(client.get("/api/runs").json()) == 1


def test_report_structured_payload_and_validation(settings):
    client = _client(settings)
    payload = {
        "report_type": "single",
        "report_id": "API-DR-1",
        "defect": {
            "title": "API filed defect",
            "severity": "P2",
            "component": "Display",
            "platform": "Navi48-05",
        },
    }
    response = client.post("/api/reports", json={"report": payload})
    assert response.status_code == 200
    run = response.json()
    assert run["report_id"] == "API-DR-1"
    assert run["counts"]["created"] == 1

    again = client.post("/api/reports", json={"report": payload}).json()
    assert again["counts"]["already_recorded"] == 1

    assert client.post("/api/reports", json={}).status_code == 422
    assert client.post("/api/reports", json={"text": "x", "report": payload}).status_code == 422
    assert client.post("/api/reports", json={"report": {"report_type": "summary", "defects": []}}).status_code == 422
    assert client.post("/api/reports", json={"text": "   "}).status_code == 422


def test_review_not_found_and_invalid_edit(settings):
    client = _client(settings)
    assert client.get("/api/reviews/rev-missing").status_code == 404
    assert client.post("/api/reviews/rev-missing/reject", json={}).status_code == 404

    summary_text = (EXAMPLES / "summary_report.md").read_text(encoding="utf-8")
    client.post("/api/reports", json={"text": summary_text})
    review_id = client.get("/api/reviews", params={"status": "pending"}).json()[0]["id"]
    assert client.post(f"/api/reviews/{review_id}/edit", json={}).status_code == 422
