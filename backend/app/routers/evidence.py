"""Evidence vault endpoints: acquisition, inspection, custody, verification and downloads."""
from __future__ import annotations

import json
import mimetypes
from datetime import datetime
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse, Response

from ..errors import NotFoundError, ValidationError
from ..schemas import EVIDENCE_CLASSES, EvidencePatch
from ..services import evidence as service
from ..services.cases import get_case
from ..utils import dt_to_iso_optional, human_size, parse_dt, to_iso
from ._deps import get_ctx, get_ws

router = APIRouter(prefix="/cases/{case_id}", tags=["evidence"])

_ARCHIVE_EXT = {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz"}
_VIDEO_EXT = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".flv", ".m4v", ".mpg", ".mpeg", ".3gp"}
_AUDIO_EXT = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".wma", ".opus"}
_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".heic", ".ico"}
_LOG_EXT = {".evtx", ".log", ".txt", ".csv", ".json", ".xml", ".reg"}
_NET_EXT = {".pcap", ".pcapng", ".cap"}
_EXEC_EXT = {".exe", ".dll", ".sys", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jar", ".so", ".elf", ".bin", ".scr", ".com"}


def guess_classification(filename: str) -> str:
    name = (filename or "").lower()
    if "." not in name:
        return "other"
    ext = "." + name.rsplit(".", 1)[-1]
    if ext in _IMAGE_EXT:
        return "image"
    if ext in _VIDEO_EXT:
        return "video"
    if ext in _AUDIO_EXT:
        return "audio"
    if ext in _ARCHIVE_EXT:
        return "archive"
    if ext in _NET_EXT:
        return "network_capture"
    if ext == ".evtx":
        return "system_log"
    if ext in {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".rtf", ".md"}:
        return "document"
    if ext in _EXEC_EXT:
        return "executable"
    return "other"


def _parse_list(raw: str | None) -> list[str]:
    text = (raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return [str(x) for x in data if str(x).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in text.replace("\n", ",").split(",") if part.strip()]


def _normalize_acquired_at(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return None
    value = raw.strip()
    # datetime-local inputs have no timezone; the browser sends local time, interpret it as local wall time.
    if len(value) == 16 and "T" in value:
        try:
            return to_iso(datetime.fromisoformat(value).astimezone())
        except ValueError:
            raise ValidationError("acquired_at is not a valid date/time") from None
    try:
        return to_iso(parse_dt(value, field_name="acquired_at"))
    except ValueError as exc:
        raise ValidationError(str(exc)) from None


def _content_disposition(filename: str, inline: bool) -> str:
    ascii_name = "".join(ch if 32 <= ord(ch) < 127 and ch not in '"\\' else "_" for ch in filename) or "evidence"
    disposition = "inline" if inline else "attachment"
    return f"{disposition}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


@router.get("/evidence")
def list_evidence(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    items = case.get("evidence", [])
    return {"evidence": items, "total": len(items)}


@router.post("/evidence", status_code=status.HTTP_201_CREATED)
async def upload_evidence(
    case_id: str,
    request: Request,
    file: UploadFile = File(...),
    description: str = Form(""),
    source: str = Form(""),
    acquired_from: str = Form(""),
    acquired_by: str = Form("Local Analyst"),
    acquired_at: str = Form(""),
    classification: str = Form("auto"),
    tags: str = Form(""),
    notes: str = Form(""),
    linked_entity_ids: str = Form(""),
) -> dict:
    ctx = get_ctx(request)
    ws = ctx.workspace
    get_case(ws, case_id)
    filename = file.filename or "evidence.bin"
    chosen = (classification or "auto").strip().lower()
    if chosen in {"", "auto"}:
        chosen = guess_classification(filename)
    if chosen not in EVIDENCE_CLASSES:
        raise ValidationError(f"Unsupported evidence classification '{classification}'")
    acquired_iso = _normalize_acquired_at(acquired_at)
    try:
        file.file.seek(0)
    except Exception:
        pass
    try:
        evidence = service.register_evidence(
            ws,
            case_id=case_id,
            fileobj=file.file,
            filename=filename,
            max_upload_mb=ctx.settings.max_upload_mb,
            description=description,
            source=source,
            acquired_from=acquired_from,
            acquired_by=acquired_by,
            acquired_at=acquired_iso,
            classification=chosen,
            tags=_parse_list(tags),
            notes=notes,
            linked_entity_ids=_parse_list(linked_entity_ids),
        )
    finally:
        await file.close()
    return evidence


@router.get("/evidence/{evidence_id}")
def get_evidence(case_id: str, evidence_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return service.find_evidence(case, evidence_id)


@router.patch("/evidence/{evidence_id}")
def patch_evidence(case_id: str, evidence_id: str, payload: EvidencePatch, request: Request) -> dict:
    return service.patch_evidence(get_ws(request), case_id, evidence_id, payload)


@router.post("/evidence/{evidence_id}/verify")
def verify_evidence(case_id: str, evidence_id: str, request: Request) -> dict:
    ws = get_ws(request)
    result = service.verify_evidence(ws, case_id, evidence_id)
    return {"result": result, "case": ws.load_case(case_id)}


@router.post("/evidence/verify-all")
def verify_all(case_id: str, request: Request) -> dict:
    ws = get_ws(request)
    get_case(ws, case_id)
    results = service.verify_all(ws, case_id)
    return {"results": results, "case": ws.load_case(case_id)}


@router.get("/evidence/{evidence_id}/download")
def download_original(case_id: str, evidence_id: str, request: Request, inline: bool = Query(default=False)) -> Response:
    ctx = get_ctx(request)
    ws = ctx.workspace
    case = get_case(ws, case_id)
    ev = service.find_evidence(case, evidence_id)
    path = service.original_path(ws, case, ev)
    if not path.is_file():
        raise NotFoundError(f"Preserved original for {evidence_id} is missing from the vault")
    service.record_access(ws, case_id, evidence_id, "original_previewed" if inline else "original_downloaded", f"Preserved read-only original accessed ({'inline preview' if inline else 'download'}); SHA-256 {ev['sha256']}")
    media_type = mimetypes.guess_type(ev.get("original_filename") or "")[0] or "application/octet-stream"
    if media_type.startswith("text/") or media_type in {"application/json", "application/xml", "image/svg+xml"}:
        media_type += "; charset=utf-8"
    headers = {
        "Content-Disposition": _content_disposition(ev.get("original_filename") or f"{evidence_id}.bin", inline),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    return FileResponse(path, media_type=media_type, headers=headers)


@router.get("/evidence/{evidence_id}/derived/{rel_path:path}")
def download_derived(case_id: str, evidence_id: str, rel_path: str, request: Request) -> Response:
    ctx = get_ctx(request)
    ws = ctx.workspace
    case = get_case(ws, case_id)
    ev = service.find_evidence(case, evidence_id)
    path = service.resolve_derived(ws, case_id, evidence_id, rel_path)
    if not path.is_file():
        raise NotFoundError("Derived artifact not found")
    normalised_rel = rel_path.replace("\\", "/").lstrip("/")
    registered = next(
        (
            d for d in ev.get("derived_files", [])
            # Records store paths either relative to the evidence root ("derived/x.jpg") or
            # relative to the derived directory ("x.jpg"); accept both forms.
            if str(d.get("path", "")).replace("\\", "/").lstrip("/") in {normalised_rel, f"derived/{normalised_rel}"}
        ),
        None,
    )
    if registered is None:
        raise NotFoundError("Derived artifact is not registered in the evidence record")
    desc = registered.get("description", "")
    service.record_access(ws, case_id, evidence_id, "derived_accessed", f"Derived artifact accessed: {rel_path} ({desc})".strip())
    media_type = mimetypes.guess_type(rel_path)[0] or "application/octet-stream"
    headers = {
        "Content-Disposition": _content_disposition(path.name, inline=True),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    return FileResponse(path, media_type=media_type, headers=headers)


@router.get("/evidence/{evidence_id}/custody")
def evidence_custody(case_id: str, evidence_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    ev = service.find_evidence(case, evidence_id)
    return {
        "evidence_id": evidence_id,
        "filename": ev.get("original_filename"),
        "sha256": ev.get("sha256"),
        "integrity_status": ev.get("integrity_status"),
        "custody": ev.get("custody", []),
        "access_log": ev.get("access_log", []),
        "derived_files": ev.get("derived_files", []),
        "analyses": ev.get("analyses", []),
    }


@router.get("/manifest")
def case_manifest(case_id: str, request: Request, download: bool = Query(default=False)) -> Response:
    ctx = get_ctx(request)
    ws = ctx.workspace
    case = get_case(ws, case_id)
    data = service.manifest(case)
    from ..audit import log_operation

    log_operation(ws, "evidence", "manifest.generated", case_id=case_id, target_type="case", target_id=case_id, details=f"Evidence manifest generated covering {len(data['evidence'])} item(s); manifest SHA-256 {data['manifest_sha256']}")
    if download:
        filename = f"{case_id}_evidence_manifest.json"
        return JSONResponse(content=data, headers={"Content-Disposition": _content_disposition(filename, inline=False)})
    return JSONResponse(content=data)
