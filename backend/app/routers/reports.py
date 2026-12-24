"""Reporting Center endpoints: narrative draft, preview, PDF and JSON export."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Query, Request, Response

from ..schemas import ReportDraft
from ..services import reports as service
from ..services.cases import get_case
from ._deps import get_ws

router = APIRouter(prefix="/cases/{case_id}", tags=["reports"])


@router.get("/reports")
def reports_index(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return {"reports": case.get("reports", []), "draft": case.get("report_draft") or {}}


@router.put("/reports/draft")
def save_draft(case_id: str, payload: ReportDraft, request: Request) -> dict:
    ws = get_ws(request)
    case = service.update_draft(ws, case_id, payload)
    return {"draft": case.get("report_draft") or {}, "case": case}


@router.get("/reports/preview")
def preview_report(case_id: str, request: Request, lang: str = Query(default="en", pattern="^(en|ar)$")) -> dict:
    case = get_case(get_ws(request), case_id)
    return service.build_report(case, lang)


@router.get("/reports/export")
def export_report(
    case_id: str,
    request: Request,
    format: str = Query(default="pdf", pattern="^(pdf|json)$"),
    lang: str = Query(default="en", pattern="^(en|ar)$"),
    inline: bool = Query(default=False),
) -> Response:
    ws = get_ws(request)
    get_case(ws, case_id)
    result = service.export_report(ws, case_id, fmt=format, lang=lang)
    disposition = "inline" if inline else "attachment"
    ascii_name = result["filename"].encode("ascii", "ignore").decode("ascii") or f"{case_id}_report.{format}"
    headers = {
        "Content-Disposition": f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(result['filename'])}",
        "X-Report-Id": result["record"]["id"],
        "X-Report-SHA256": result["record"]["sha256"],
        "Cache-Control": "no-store",
    }
    return Response(content=result["content"], media_type=result["media_type"], headers=headers)
