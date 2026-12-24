"""Forensic analysis endpoints: file, image, video, system logs and network captures."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request, status
from pydantic import Field

from ..errors import NotFoundError, ValidationError
from ..schemas import ImageCompareRequest, LiveSystemRequest, StrictModel, VideoRequest
from ..services import evidence as evidence_service
from ..services import forensics_file, forensics_network, forensics_system, forensics_video
from ..services import timeline as timeline_service
from ..services.cases import get_case
from ._deps import get_ctx, get_ws

router = APIRouter(prefix="/cases/{case_id}", tags=["forensics"])


class AnalyzeRequest(StrictModel):
    kind: Literal["file", "image", "video", "system", "network"] = "file"
    extract_frames: bool = True
    max_keyframes: int = Field(default=6, ge=0, le=12)


class TimelineImportRequest(StrictModel):
    limit: int = Field(default=100, ge=1, le=500)


def _check_evidence(ws, case_id: str, evidence_id: str) -> None:
    case = get_case(ws, case_id)
    evidence_service.find_evidence(case, evidence_id)


@router.post("/evidence/{evidence_id}/analyze")
def analyze_evidence(case_id: str, evidence_id: str, payload: AnalyzeRequest, request: Request) -> dict:
    ctx = get_ctx(request)
    ws = ctx.workspace
    _check_evidence(ws, case_id, evidence_id)
    if payload.kind == "file":
        return forensics_file.analyze_file(ws, case_id, evidence_id)
    if payload.kind == "image":
        return forensics_file.analyze_image(ws, case_id, evidence_id)
    if payload.kind == "video":
        return forensics_video.analyze_video(ws, ctx.settings, case_id, evidence_id, extract_frames=payload.extract_frames, max_keyframes=payload.max_keyframes)
    if payload.kind == "system":
        return forensics_system.analyze_system(ws, ctx.settings, case_id, evidence_id)
    if payload.kind == "network":
        return forensics_network.analyze_network(ws, ctx.settings, case_id, evidence_id)
    raise ValidationError(f"Unsupported analysis kind: {payload.kind}")


@router.post("/evidence/{evidence_id}/video")
def analyze_video(case_id: str, evidence_id: str, payload: VideoRequest, request: Request) -> dict:
    ctx = get_ctx(request)
    ws = ctx.workspace
    _check_evidence(ws, case_id, evidence_id)
    return forensics_video.analyze_video(ws, ctx.settings, case_id, evidence_id, extract_frames=payload.extract_frames, max_keyframes=payload.max_keyframes)


@router.post("/forensics/image-compare")
def image_compare(case_id: str, payload: ImageCompareRequest, request: Request) -> dict:
    ws = get_ws(request)
    get_case(ws, case_id)
    if payload.a == payload.b:
        raise ValidationError("Select two different evidence items to compare")
    return forensics_file.compare_images(ws, case_id, payload.a, payload.b)


@router.post("/forensics/live-system", status_code=status.HTTP_201_CREATED)
def live_system(case_id: str, payload: LiveSystemRequest, request: Request) -> dict:
    ctx = get_ctx(request)
    get_case(ctx.workspace, case_id)
    return forensics_system.capture_live_system(ctx.workspace, ctx.settings, case_id, mode=payload.mode, log_name=payload.log_name, max_events=payload.max_events)


@router.get("/forensics/runs")
def list_runs(case_id: str, request: Request, kind: str | None = Query(default=None), evidence_id: str | None = Query(default=None)) -> dict:
    case = get_case(get_ws(request), case_id)
    runs = list(case.get("forensics_runs", []))
    if kind:
        runs = [r for r in runs if r.get("kind") == kind]
    if evidence_id:
        runs = [r for r in runs if r.get("evidence_id") == evidence_id]
    runs.sort(key=lambda r: (r.get("created_at") or "", r.get("id") or ""), reverse=True)
    return {"runs": runs, "total": len(runs)}


@router.get("/forensics/runs/{run_id}")
def get_run(case_id: str, run_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    run = next((r for r in case.get("forensics_runs", []) if r.get("id") == run_id), None)
    if run is None:
        raise NotFoundError(f"Forensics run {run_id} not found")
    return run


@router.post("/forensics/runs/{run_id}/timeline")
def import_run_timeline(case_id: str, run_id: str, payload: TimelineImportRequest, request: Request) -> dict:
    ws = get_ws(request)
    get_case(ws, case_id)
    result = timeline_service.import_from_run(ws, case_id, run_id, limit=payload.limit)
    return {"added": result["added"], "skipped": result["skipped"], "event_ids": result["event_ids"], "run_id": result["run_id"], "case": result["case"]}
