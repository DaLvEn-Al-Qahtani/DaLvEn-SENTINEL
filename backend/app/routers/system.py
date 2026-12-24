"""System, dashboard and audit endpoints."""
from __future__ import annotations

import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse

from ..config import APP_NAME, VERSION
from ..errors import NotFoundError
from ..services import dashboard as dashboard_service
from ..services.cases import get_case
from ..utils import now_iso
from ._deps import get_ctx, get_ws

router = APIRouter(tags=["system"])


def _dir_size(path) -> int:
    total = 0
    try:
        for p in path.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


@router.get("/health")
def health(request: Request) -> dict:
    ctx = get_ctx(request)
    return {
        "status": "ok", "app": APP_NAME, "version": VERSION, "time": now_iso(),
        "case_count": len(ctx.workspace.list_cases(summaries=True)),
    }


@router.get("/system/info")
def system_info(request: Request) -> dict:
    ctx = get_ctx(request)
    ws = ctx.workspace
    settings = ctx.settings

    def _check_scapy() -> bool:
        try:
            import scapy  # noqa: F401

            return True
        except Exception:
            return False

    def _check_pillow() -> bool:
        try:
            import PIL  # noqa: F401

            return True
        except Exception:
            return False

    def _check_dns() -> bool:
        try:
            import dns  # noqa: F401

            return True
        except Exception:
            return False

    from ..services.reports import _register_fonts

    fonts = _register_fonts()
    cases = ws.list_cases(summaries=False)
    usage = shutil.disk_usage(str(ws.data_dir))
    return {
        "app": APP_NAME, "version": VERSION, "time": now_iso(),
        "platform": {"system": platform.system(), "release": platform.release(), "python": sys.version.split()[0]},
        "capabilities": {
            "ffmpeg": bool(settings.ffmpeg_path), "ffprobe": bool(settings.ffprobe_path),
            "scapy": _check_scapy(), "pillow": _check_pillow(), "dnspython": _check_dns(),
            "pdf_font": fonts.get("regular"), "arabic_pdf_font": fonts.get("regular") not in {"Helvetica", None},
            "osint_enabled": bool(settings.osint_enabled),
            "live_windows_events": platform.system() == "Windows",
        },
        "limits": {"max_upload_mb": settings.max_upload_mb, "osint_timeout_s": settings.osint_timeout, "max_pcap_packets": settings.max_pcap_packets, "max_events_per_analysis": settings.max_events_per_analysis},
        "workspace": {
            "data_dir": str(ws.data_dir), "cases": len(cases), "evidence_items": sum(len(c.get("evidence", [])) for c in cases),
            "storage_bytes": _dir_size(ws.data_dir), "disk_free_bytes": usage.free, "disk_total_bytes": usage.total,
            "audit_operations": len(ws.read_audit().get("operations", [])),
        },
        "storage_engine": "Local JSON documents + preserved evidence files (no SQL database)",
        "processing": "Local workstation by default; external OSINT lookups occur only on explicit analyst request.",
    }


@router.get("/dashboard")
def dashboard(request: Request, case_id: str | None = Query(default=None)) -> dict:
    ws = get_ws(request)
    if case_id and not ws.case_exists(case_id):
        raise NotFoundError(f"Case {case_id} was not found")
    return dashboard_service.get_dashboard(ws, case_id or None)


@router.get("/audit")
def audit(request: Request, case_id: str | None = Query(default=None), category: str | None = Query(default=None), status: str | None = Query(default=None), q: str | None = Query(default=None), limit: int = Query(default=300, ge=1, le=2000), offset: int = Query(default=0, ge=0)) -> dict:
    ws = get_ws(request)
    if case_id:
        get_case(ws, case_id)
    return dashboard_service.query_audit(ws, case_id=case_id or None, category=category or None, status=status or None, q=q or None, limit=limit, offset=offset)


@router.get("/audit/export")
def audit_export(request: Request, case_id: str | None = Query(default=None)) -> Response:
    ws = get_ws(request)
    audit_data = ws.read_audit()
    ops = audit_data.get("operations", [])
    errors = audit_data.get("errors", [])
    if case_id:
        get_case(ws, case_id)
        ops = [o for o in ops if o.get("case_id") == case_id]
        errors = [e for e in errors if e.get("case_id") == case_id]
    payload = {
        "exported_at": now_iso(), "app": APP_NAME, "version": VERSION, "case_id": case_id,
        "operation_count": len(ops), "error_count": len(errors), "operations": ops, "errors": errors,
        "note": "Audit log is append-only within SENTINEL; entries are retained as JSON documents.",
    }
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    filename = f"{case_id or 'workspace'}_audit.json"
    headers = {"Content-Disposition": f"attachment; filename=\"{filename}\"; filename*=UTF-8''{quote(filename)}"}
    return Response(content=content, media_type="application/json; charset=utf-8", headers=headers)
