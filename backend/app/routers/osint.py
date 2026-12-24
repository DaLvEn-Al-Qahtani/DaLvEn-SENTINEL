"""OSINT Center endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Request, status

from ..schemas import OSINTLookup, OSINTReview
from ..services import osint as service
from ..services.cases import get_case
from ._deps import get_ctx, get_ws

router = APIRouter(prefix="/cases/{case_id}/osint", tags=["osint"])


@router.get("")
def list_intel(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    records = list(reversed(case.get("intelligence", [])))
    return {"records": records, "total": len(records)}


@router.post("/lookup", status_code=status.HTTP_201_CREATED)
def lookup(case_id: str, payload: OSINTLookup, request: Request) -> dict:
    ctx = get_ctx(request)
    return service.run_lookup(ctx.workspace, ctx.settings, case_id, payload)


@router.get("/{record_id}")
def get_intel(case_id: str, record_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    record = next((r for r in case.get("intelligence", []) if r.get("id") == record_id), None)
    if record is None:
        from ..errors import NotFoundError

        raise NotFoundError(f"Intelligence record {record_id} not found")
    return record


@router.post("/{record_id}/review")
def review(case_id: str, record_id: str, payload: OSINTReview, request: Request) -> dict:
    case = service.review_intel(get_ws(request), case_id, record_id, payload)
    record = next((r for r in case.get("intelligence", []) if r.get("id") == record_id), None)
    return {"case": case, "record": record}
