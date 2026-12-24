"""Link analysis endpoints: entities, relationships, layers and potential-match review."""
from __future__ import annotations

from fastapi import APIRouter, Request, status

from ..schemas import EntityCreate, EntityUpdate, LayerCreate, MatchDecision, RelationshipCreate, RelationshipUpdate
from ..services import graph as service
from ..services.cases import get_case
from ._deps import get_ws

router = APIRouter(prefix="/cases/{case_id}", tags=["graph"])


@router.get("/graph")
def get_graph(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return service.graph_payload(case)


@router.get("/matches")
def get_matches(case_id: str, request: Request) -> dict:
    case = get_case(get_ws(request), case_id)
    return {"candidates": service.potential_matches(case), "decisions": case.get("match_decisions", [])}


@router.post("/matches/decide")
def decide_match(case_id: str, payload: MatchDecision, request: Request) -> dict:
    ws = get_ws(request)
    case = service.decide_match(ws, case_id, payload)
    decisions = case.get("match_decisions", [])
    decision = decisions[-1] if decisions else None
    # The decided pair is no longer a pending candidate; the decision is retained for audit.
    return {"case": case, "decision": decision, "candidates": service.potential_matches(case)}


@router.post("/entities", status_code=status.HTTP_201_CREATED)
def create_entity(case_id: str, payload: EntityCreate, request: Request) -> dict:
    case = service.create_entity(get_ws(request), case_id, payload)
    return {"case": case, "entity": case["entities"][-1]}


@router.patch("/entities/{entity_id}")
def update_entity(case_id: str, entity_id: str, payload: EntityUpdate, request: Request) -> dict:
    return service.update_entity(get_ws(request), case_id, entity_id, payload)


@router.delete("/entities/{entity_id}")
def delete_entity(case_id: str, entity_id: str, request: Request) -> dict:
    return service.delete_entity(get_ws(request), case_id, entity_id)


@router.post("/relationships", status_code=status.HTTP_201_CREATED)
def create_relationship(case_id: str, payload: RelationshipCreate, request: Request) -> dict:
    case = service.create_relationship(get_ws(request), case_id, payload)
    return {"case": case, "relationship": case["relationships"][-1]}


@router.patch("/relationships/{relationship_id}")
def update_relationship(case_id: str, relationship_id: str, payload: RelationshipUpdate, request: Request) -> dict:
    return service.update_relationship(get_ws(request), case_id, relationship_id, payload)


@router.delete("/relationships/{relationship_id}")
def delete_relationship(case_id: str, relationship_id: str, request: Request) -> dict:
    return service.delete_relationship(get_ws(request), case_id, relationship_id)


@router.post("/layers", status_code=status.HTTP_201_CREATED)
def add_layer(case_id: str, payload: LayerCreate, request: Request) -> dict:
    return service.add_layer(get_ws(request), case_id, payload)
