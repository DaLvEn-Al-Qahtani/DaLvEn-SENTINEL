"""Case management service."""
from __future__ import annotations

from typing import Any

from ..audit import log_operation
from ..errors import NotFoundError, ValidationError
from ..schemas import CaseCreate, CaseUpdate, NoteCreate, ObjectiveCreate, ObjectiveUpdate, QuestionCreate, QuestionUpdate
from ..storage import Workspace, _summarise_case
from ..utils import clean_multiline, clean_text, new_id, now_iso, unique_clean

DEFAULT_LAYERS = ["General", "Communications", "Infrastructure", "Social", "Custody"]


def get_case(ws: Workspace, case_id: str) -> dict[str, Any]:
    try:
        return ws.load_case(case_id)
    except (KeyError, Exception) as exc:
        if isinstance(exc, KeyError) or not ws.case_exists(case_id):
            raise NotFoundError(f"Case {case_id} was not found") from None
        raise


def create_case(ws: Workspace, payload: CaseCreate) -> dict[str, Any]:
    case_id = ws.next_case_id()
    now = now_iso()
    objectives = [{"id": new_id("OBJ"), "text": t, "status": "open", "created_at": now} for t in unique_clean(payload.objectives, max_len=500, limit=50)]
    case: dict[str, Any] = {
        "id": case_id,
        "title": payload.title,
        "description": clean_multiline(payload.description, max_len=8000),
        "status": payload.status,
        "priority": payload.priority,
        "analyst": clean_text(payload.analyst, max_len=120) or "Local Analyst",
        "closure_summary": "",
        "created_at": now,
        "updated_at": now,
        "closed_at": now if payload.status == "closed" else None,
        "objectives": objectives,
        "notes": [],
        "questions": [],
        "evidence": [],
        "entities": [],
        "relationships": [],
        "layers": list(DEFAULT_LAYERS),
        "intelligence": [],
        "timeline": [],
        "hypotheses": [],
        "geo_features": [],
        "manual_findings": [],
        "fusion": None,
        "fusion_promotions": {},
        "reports": [],
        "report_draft": {"executive_summary": "", "scope": "", "methodology": "", "limitations": "", "conclusions": "", "prepared_by": clean_text(payload.analyst, max_len=160) or "Local Analyst"},
        "forensics_runs": [],
        "match_decisions": [],
        "schema_version": 1,
    }
    ws.create_case(case)
    log_operation(ws, "case", "case.created", case_id=case_id, target_type="case", target_id=case_id, details=f"Case created: {case['title']}", metadata={"priority": case["priority"], "status": case["status"]})
    return case


def list_case_summaries(ws: Workspace) -> list[dict[str, Any]]:
    return ws.list_cases(summaries=True)


def update_case(ws: Workspace, case_id: str, payload: CaseUpdate) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return get_case(ws, case_id)

    def mod(case: dict[str, Any]) -> None:
        now = now_iso()
        old_status = case.get("status")
        for key, value in changes.items():
            if value is None:
                continue
            if key == "description":
                value = clean_multiline(value, max_len=8000)
            elif key == "closure_summary":
                value = clean_multiline(value, max_len=8000)
            case[key] = value
        if "status" in changes and changes["status"] is not None:
            if changes["status"] == "closed" and old_status != "closed":
                case["closed_at"] = now
            elif changes["status"] != "closed":
                case["closed_at"] = None

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "case", "case.updated", case_id=case_id, target_type="case", target_id=case_id, details=f"Case metadata updated: {', '.join(sorted(k for k, v in changes.items() if v is not None))}", metadata={k: v for k, v in changes.items() if k not in {"description", "closure_summary"} and v is not None})
    return case


def add_note(ws: Workspace, case_id: str, payload: NoteCreate) -> dict[str, Any]:
    note = {"id": new_id("NOTE"), "text": clean_multiline(payload.text, max_len=12000), "author": clean_text(payload.author, max_len=120) or "Local Analyst", "created_at": now_iso()}
    if len(note["text"]) < 1:
        raise ValidationError("Note text cannot be empty")

    def mod(case: dict[str, Any]) -> None:
        case.setdefault("notes", []).append(note)

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "case", "note.added", case_id=case_id, target_type="note", target_id=note["id"], details=f"Analyst note added ({len(note['text'])} chars)")
    return case


def delete_note(ws: Workspace, case_id: str, note_id: str) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        notes = case.get("notes", [])
        if not any(n["id"] == note_id for n in notes):
            raise NotFoundError(f"Note {note_id} not found")
        case["notes"] = [n for n in notes if n["id"] != note_id]

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "case", "note.deleted", case_id=case_id, target_type="note", target_id=note_id, details="Analyst note deleted")
    return case


def add_objective(ws: Workspace, case_id: str, payload: ObjectiveCreate) -> dict[str, Any]:
    objective = {"id": new_id("OBJ"), "text": clean_text(payload.text, max_len=500), "status": "open", "created_at": now_iso()}

    def mod(case: dict[str, Any]) -> None:
        objectives = case.setdefault("objectives", [])
        if len(objectives) >= 100:
            raise ValidationError("A case cannot hold more than 100 objectives")
        objectives.append(objective)

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "case", "objective.added", case_id=case_id, target_type="objective", target_id=objective["id"], details=objective["text"])
    return case


def update_objective(ws: Workspace, case_id: str, objective_id: str, payload: ObjectiveUpdate) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        for obj in case.get("objectives", []):
            if obj["id"] == objective_id:
                changes = payload.model_dump(exclude_unset=True)
                if changes.get("text") is not None:
                    obj["text"] = clean_text(changes["text"], max_len=500)
                if changes.get("status") is not None:
                    obj["status"] = changes["status"]
                obj["updated_at"] = now_iso()
                return
        raise NotFoundError(f"Objective {objective_id} not found")

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "case", "objective.updated", case_id=case_id, target_type="objective", target_id=objective_id, details="Objective updated", metadata=payload.model_dump(exclude_unset=True))
    return case


def _validate_question_hypothesis(case: dict[str, Any], hypothesis_id: str | None) -> None:
    if hypothesis_id and not any(h["id"] == hypothesis_id for h in case.get("hypotheses", [])):
        raise ValidationError(f"Hypothesis {hypothesis_id} does not exist in this case")


def add_question(ws: Workspace, case_id: str, payload: QuestionCreate) -> dict[str, Any]:
    question = {"id": new_id("Q"), "text": clean_text(payload.text, max_len=1000), "status": "open", "hypothesis_id": payload.hypothesis_id, "resolution": "", "created_at": now_iso(), "resolved_at": None}

    def mod(case: dict[str, Any]) -> None:
        _validate_question_hypothesis(case, payload.hypothesis_id)
        case.setdefault("questions", []).append(question)

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "case", "question.added", case_id=case_id, target_type="question", target_id=question["id"], details=question["text"])
    return case


def update_question(ws: Workspace, case_id: str, question_id: str, payload: QuestionUpdate) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        for q in case.get("questions", []):
            if q["id"] == question_id:
                if payload.text is not None:
                    q["text"] = clean_text(payload.text, max_len=1000)
                if payload.status is not None:
                    q["status"] = payload.status
                    q["resolved_at"] = now_iso() if payload.status == "resolved" else None
                if payload.resolution is not None:
                    q["resolution"] = clean_multiline(payload.resolution, max_len=4000)
                q["updated_at"] = now_iso()
                return
        raise NotFoundError(f"Question {question_id} not found")

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "case", "question.updated", case_id=case_id, target_type="question", target_id=question_id, details="Unresolved question updated", metadata=payload.model_dump(exclude_unset=True))
    return case


def summary(case: dict[str, Any]) -> dict[str, Any]:
    return _summarise_case(case)
