"""Intelligence fusion, hypotheses and analyst findings endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Request, status
from pydantic import Field

from ..schemas import HypothesisCreate, HypothesisEvidenceCreate, HypothesisUpdate, ManualFindingCreate, StrictModel
from ..services import analysis as service
from ..services.cases import get_case
from ._deps import get_ws

router = APIRouter(prefix="/cases/{case_id}", tags=["analysis"])


class FusionRunRequest(StrictModel):
    window_minutes: int = Field(default=30, ge=1, le=1440)


# ---- fusion ---------------------------------------------------------------

@router.get("/fusion")
def get_fusion(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return {"fusion": case.get("fusion"), "promotions": case.get("fusion_promotions", {})}


@router.post("/fusion/run")
def run_fusion(case_id: str, payload: FusionRunRequest, request: Request) -> dict:
    ws = get_ws(request)
    get_case(ws, case_id)
    return service.run_fusion(ws, case_id, window_minutes=payload.window_minutes)


@router.post("/fusion/findings/{finding_id}/promote")
def promote_finding(case_id: str, finding_id: str, request: Request) -> dict:
    ws = get_ws(request)
    return service.promote_finding(ws, case_id, finding_id)


# ---- manual findings ------------------------------------------------------

@router.get("/findings")
def list_findings(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return {"manual_findings": case.get("manual_findings", []), "fusion": case.get("fusion")}


@router.post("/findings", status_code=status.HTTP_201_CREATED)
def add_finding(case_id: str, payload: ManualFindingCreate, request: Request) -> dict:
    ws = get_ws(request)
    finding = service.add_manual_finding(ws, case_id, payload)
    case = ws.load_case(case_id)
    return {"finding": finding, "case": case}


@router.delete("/findings/{finding_id}")
def delete_finding(case_id: str, finding_id: str, request: Request) -> dict:
    return service.delete_manual_finding(get_ws(request), case_id, finding_id)


# ---- hypotheses -----------------------------------------------------------

@router.get("/hypotheses")
def list_hypotheses(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return {"hypotheses": case.get("hypotheses", [])}


@router.post("/hypotheses", status_code=status.HTTP_201_CREATED)
def create_hypothesis(case_id: str, payload: HypothesisCreate, request: Request) -> dict:
    ws = get_ws(request)
    hypothesis = service.create_hypothesis(ws, case_id, payload)
    return {"hypothesis": hypothesis, "case": ws.load_case(case_id)}


@router.patch("/hypotheses/{hypothesis_id}")
def update_hypothesis(case_id: str, hypothesis_id: str, payload: HypothesisUpdate, request: Request) -> dict:
    ws = get_ws(request)
    return service.update_hypothesis(ws, case_id, hypothesis_id, payload)


@router.post("/hypotheses/{hypothesis_id}/evidence", status_code=status.HTTP_201_CREATED)
def add_hypothesis_evidence(case_id: str, hypothesis_id: str, payload: HypothesisEvidenceCreate, request: Request) -> dict:
    return service.add_hypothesis_evidence(get_ws(request), case_id, hypothesis_id, payload)


@router.delete("/hypotheses/{hypothesis_id}/evidence/{entry_id}")
def remove_hypothesis_evidence(case_id: str, hypothesis_id: str, entry_id: str, request: Request) -> dict:
    return service.remove_hypothesis_evidence(get_ws(request), case_id, hypothesis_id, entry_id)
