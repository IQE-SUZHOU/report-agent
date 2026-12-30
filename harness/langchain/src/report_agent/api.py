from __future__ import annotations

from typing import Any, Callable, TypeVar

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .agent import ReportAgent
from .ingest import InputError
from .models import ReviewItem, RunResult
from ticket_adapter import TicketBackend, TicketError, build_backend
from .report import ReportError, ReportRunNotFound, build_report_document, render_report_html
from .reviews import ReviewEdits, ReviewError, ReviewNotFound, ReviewService, ReviewStateError
from .settings import Settings
from .store import Store

T = TypeVar("T")

_VALID_REVIEW_STATUS = {"pending", "approved", "rejected"}


class ReportRequest(BaseModel):
    text: str | None = None
    report: dict[str, Any] | None = None


class ReviewActionRequest(BaseModel):
    reviewer: str | None = None
    note: str | None = None


class ApproveRequest(ReviewActionRequest):
    edits: ReviewEdits | None = None


def _guarded(fn: Callable[[], T]) -> T:
    try:
        return fn()
    except ReviewNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReviewStateError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ReviewError, InputError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TicketError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def create_app(settings: Settings | None = None, backend: TicketBackend | None = None) -> FastAPI:
    settings = settings or Settings()
    backend = backend or build_backend()
    store = Store(settings.db_path)
    agent = ReportAgent(settings, backend=backend, store=store)
    reviews = ReviewService(settings, backend=backend, store=store)

    app = FastAPI(title="Report Agent", version="0.1.0")
    app.state.settings = settings
    app.state.agent = agent
    app.state.reviews = reviews
    app.state.store = store

    @app.get("/")
    def root() -> dict:
        return {"service": "report-agent", "docs": "/docs", "health": "/api/health"}

    @app.get("/api/health")
    def health() -> dict:
        return {
            "status": "ok",
            "llm_mode": agent.llm_mode,
        }

    @app.post("/api/reports", response_model=RunResult)
    def create_report(request: ReportRequest) -> RunResult:
        if (request.text is None) == (request.report is None):
            raise HTTPException(status_code=422, detail="provide exactly one of: text, report")
        return _guarded(
            lambda: agent.run(payload=request.report) if request.report is not None else agent.run(text=request.text)
        )

    @app.get("/api/runs", response_model=list[RunResult])
    def list_runs(limit: int = Query(50, ge=1, le=500)) -> list[RunResult]:
        return store.list_runs(limit=limit)

    @app.get("/api/runs/{run_id}", response_model=RunResult)
    def get_run(run_id: str) -> RunResult:
        run = store.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"run {run_id} not found")
        return run

    @app.get("/api/runs/{run_id}/report.html", response_class=HTMLResponse)
    def get_run_report(run_id: str) -> HTMLResponse:
        try:
            document = build_report_document(store, run_id, backend=backend)
            content = render_report_html(document, template_path=settings.report_template_path)
        except ReportRunNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ReportError, OSError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return HTMLResponse(content=content)

    @app.get("/api/reviews", response_model=list[ReviewItem])
    def list_reviews(status: str | None = Query(None)) -> list[ReviewItem]:
        if status is not None and status not in _VALID_REVIEW_STATUS:
            raise HTTPException(status_code=422, detail="status must be one of: pending, approved, rejected")
        return reviews.list(status=status)

    @app.get("/api/reviews/{review_id}", response_model=ReviewItem)
    def get_review(review_id: str) -> ReviewItem:
        return _guarded(lambda: reviews.get(review_id))

    @app.post("/api/reviews/{review_id}/approve", response_model=ReviewItem)
    def approve_review(review_id: str, request: ApproveRequest | None = None) -> ReviewItem:
        request = request or ApproveRequest()
        return _guarded(
            lambda: reviews.approve(
                review_id, reviewer=request.reviewer, note=request.note, edits=request.edits
            )
        )

    @app.post("/api/reviews/{review_id}/edit", response_model=ReviewItem)
    def edit_review(review_id: str, edits: ReviewEdits, reviewer: str | None = Query(None)) -> ReviewItem:
        return _guarded(lambda: reviews.edit(review_id, edits, reviewer=reviewer))

    @app.post("/api/reviews/{review_id}/reject", response_model=ReviewItem)
    def reject_review(review_id: str, request: ReviewActionRequest | None = None) -> ReviewItem:
        request = request or ReviewActionRequest()
        return _guarded(lambda: reviews.reject(review_id, reviewer=request.reviewer, note=request.note))

    @app.get("/api/plane/issues")
    def list_plane_issues() -> list[dict]:
        return _guarded(lambda: [ticket.model_dump() for ticket in backend.list_tickets()])

    return app
