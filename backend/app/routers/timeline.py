"""Timeline reconstruction endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from ..schemas import CorrelateRequest, TimelineEventCreate, TimelineEventUpdate
from ..services import timeline as service
from ..services.cases import get_case
from ..utils import now_iso
from ._deps import get_ws

router = APIRouter(prefix="/cases/{case_id}/timeline", tags=["timeline"])


@router.get("")
def list_events(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    events = sorted(case.get("timeline", []), key=lambda e: (e.get("event_time") or "", e.get("collection_at") or "", e.get("id") or ""))
    return {"events": events, "total": len(events)}


@router.post("", status_code=status.HTTP_201_CREATED)
def add_event(case_id: str, payload: TimelineEventCreate, request: Request) -> dict:
    case = service.add_manual_event(get_ws(request), case_id, payload)
    return {"case": case, "event": case["timeline"][-1]}


@router.patch("/{event_id}")
def update_event(case_id: str, event_id: str, payload: TimelineEventUpdate, request: Request) -> dict:
    return service.update_event(get_ws(request), case_id, event_id, payload)


@router.delete("/{event_id}")
def delete_event(case_id: str, event_id: str, request: Request) -> dict:
    return service.delete_event(get_ws(request), case_id, event_id)


@router.post("/correlate")
def correlate(case_id: str, payload: CorrelateRequest, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return service.correlate(case, window_minutes=payload.window_minutes, require_different_sources=payload.require_different_sources)


@router.get("/export")
def export_timeline(case_id: str, request: Request, format: str = Query(default="json", pattern="^(json|csv)$")) -> Response:
    case = get_case(get_ws(request), case_id)
    content, media_type, filename = service.build_export(case.get("timeline", []), format)
    headers = {"Content-Disposition": f'attachment; filename="{case_id}_{filename}"'}
    return Response(content=content, media_type=media_type, headers=headers)
