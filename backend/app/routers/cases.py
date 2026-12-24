"""Case management, notes, objectives and investigation questions."""
from __future__ import annotations

from fastapi import APIRouter, Request, status

from ..schemas import CaseCreate, CaseUpdate, NoteCreate, ObjectiveCreate, ObjectiveUpdate, QuestionCreate, QuestionUpdate
from ..services import cases as service
from ..services.cases import summary
from ._deps import get_ws

router = APIRouter(prefix="/cases", tags=["cases"])


@router.get("")
def list_cases(request: Request) -> dict:
    ws = get_ws(request)
    items = service.list_case_summaries(ws)
    return {"cases": items, "total": len(items)}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_case(payload: CaseCreate, request: Request) -> dict:
    ws = get_ws(request)
    return service.create_case(ws, payload)


@router.get("/{case_id}")
def get_case(case_id: str, request: Request) -> dict:
    ws = get_ws(request)
    case = service.get_case(ws, case_id)
    return case


@router.get("/{case_id}/summary")
def get_case_summary(case_id: str, request: Request) -> dict:
    ws = get_ws(request)
    return summary(service.get_case(ws, case_id))


@router.patch("/{case_id}")
def update_case(case_id: str, payload: CaseUpdate, request: Request) -> dict:
    ws = get_ws(request)
    return service.update_case(ws, case_id, payload)


@router.post("/{case_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(case_id: str, payload: NoteCreate, request: Request) -> dict:
    ws = get_ws(request)
    return service.add_note(ws, case_id, payload)


@router.delete("/{case_id}/notes/{note_id}")
def delete_note(case_id: str, note_id: str, request: Request) -> dict:
    ws = get_ws(request)
    return service.delete_note(ws, case_id, note_id)


@router.post("/{case_id}/objectives", status_code=status.HTTP_201_CREATED)
def add_objective(case_id: str, payload: ObjectiveCreate, request: Request) -> dict:
    ws = get_ws(request)
    return service.add_objective(ws, case_id, payload)


@router.patch("/{case_id}/objectives/{objective_id}")
def update_objective(case_id: str, objective_id: str, payload: ObjectiveUpdate, request: Request) -> dict:
    ws = get_ws(request)
    return service.update_objective(ws, case_id, objective_id, payload)


@router.post("/{case_id}/questions", status_code=status.HTTP_201_CREATED)
def add_question(case_id: str, payload: QuestionCreate, request: Request) -> dict:
    ws = get_ws(request)
    return service.add_question(ws, case_id, payload)


@router.patch("/{case_id}/questions/{question_id}")
def update_question(case_id: str, question_id: str, payload: QuestionUpdate, request: Request) -> dict:
    ws = get_ws(request)
    return service.update_question(ws, case_id, question_id, payload)
