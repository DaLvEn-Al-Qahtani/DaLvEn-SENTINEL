"""Link analysis: entities, sourced relationships, potential-match candidates and layers.

IMPORTANT ANALYTICAL SAFEGUARD
Potential matches are *candidates only*. Nothing in this module merges entities or
asserts that two entities are the same person. Analysts must verify or reject each
candidate explicitly, and even verified decisions never collapse the separate nodes.
"""
from __future__ import annotations

import difflib
import hashlib
from typing import Any

from ..audit import log_operation
from ..errors import NotFoundError, ValidationError
from ..schemas import EntityCreate, EntityUpdate, LayerCreate, MatchDecision, RelationshipCreate, RelationshipUpdate
from ..storage import Workspace
from ..utils import clean_multiline, clean_text, new_id, normalize_identifier, normalize_name, now_iso, sha256_text, unique_clean


def _evidence_set(case: dict[str, Any]) -> set[str]:
    return {e["id"] for e in case.get("evidence", [])}


def _validate_evidence(case: dict[str, Any], ids: list[str] | None) -> list[str]:
    clean = unique_clean(ids or [], max_len=80, limit=200)
    unknown = [i for i in clean if i not in _evidence_set(case)]
    if unknown:
        raise ValidationError(f"Unknown evidence reference(s): {', '.join(unknown[:5])}")
    return clean


def _validate_entity_ids(case: dict[str, Any], ids: list[str] | None) -> list[str]:
    known = {e["id"] for e in case.get("entities", [])}
    clean = unique_clean(ids or [], max_len=80, limit=100)
    unknown = [i for i in clean if i not in known]
    if unknown:
        raise ValidationError(f"Unknown entity reference(s): {', '.join(unknown[:5])}")
    return clean


def _find_entity(case: dict[str, Any], entity_id: str) -> dict[str, Any]:
    for entity in case.get("entities", []):
        if entity["id"] == entity_id:
            return entity
    raise NotFoundError(f"Entity {entity_id} not found")


def _find_relationship(case: dict[str, Any], relationship_id: str) -> dict[str, Any]:
    for rel in case.get("relationships", []):
        if rel["id"] == relationship_id:
            return rel
    raise NotFoundError(f"Relationship {relationship_id} not found")


def _ensure_layers(case: dict[str, Any], names: list[str]) -> None:
    layers = case.setdefault("layers", ["General"])
    for name in names:
        if name and name not in layers:
            layers.append(name)


def _clean_identifiers(items: list[Any]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in items or []:
        data = item.model_dump() if hasattr(item, "model_dump") else dict(item)
        label = clean_text(data.get("label"), max_len=60)
        value = clean_text(data.get("value"), max_len=500)
        if not label or not value:
            continue
        key = (label.casefold(), normalize_identifier(value))
        if key in seen:
            continue
        seen.add(key)
        out.append({"label": label, "value": value})
    return out


def create_entity(ws: Workspace, case_id: str, payload: EntityCreate) -> dict[str, Any]:
    created: dict[str, Any] = {}

    def mod(case: dict[str, Any]) -> None:
        evidence_ids = _validate_evidence(case, payload.evidence_ids)
        intel = None
        if payload.source_intel_id:
            intel = next((r for r in case.get("intelligence", []) if r["id"] == payload.source_intel_id), None)
            if intel is None:
                raise ValidationError(f"Intelligence record {payload.source_intel_id} not found")
        layers = unique_clean(payload.layers, max_len=60, limit=20) or ["General"]
        _ensure_layers(case, layers)
        now = now_iso()
        entity = {
            "id": new_id("ENT"),
            "type": payload.type,
            "name": clean_text(payload.name, max_len=200),
            "aliases": unique_clean(payload.aliases, max_len=200, limit=50),
            "description": clean_multiline(payload.description, max_len=8000),
            "identifiers": _clean_identifiers(payload.identifiers),
            "attributes": payload.attributes or {},
            "layers": layers,
            "evidence_ids": evidence_ids,
            "source_intel_id": payload.source_intel_id,
            "notes": clean_multiline(payload.notes, max_len=4000),
            "verified": False,
            "created_at": now,
            "updated_at": now,
        }
        case.setdefault("entities", []).append(entity)
        if intel is not None:
            intel.setdefault("promoted_entity_ids", [])
            if entity["id"] not in intel["promoted_entity_ids"]:
                intel["promoted_entity_ids"].append(entity["id"])
        # Keep evidence-side linkage bidirectional and auditable.
        for ev in case.get("evidence", []):
            if ev["id"] in evidence_ids:
                linked = ev.setdefault("linked_entity_ids", [])
                if entity["id"] not in linked:
                    linked.append(entity["id"])
        created.update(entity)

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "entity.created", case_id=case_id, target_type="entity", target_id=created["id"], details=f"Entity created: {created['name']} ({created['type']})", metadata={"type": created["type"], "source_intel_id": payload.source_intel_id})
    return case


def update_entity(ws: Workspace, case_id: str, entity_id: str, payload: EntityUpdate) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)

    def mod(case: dict[str, Any]) -> None:
        entity = _find_entity(case, entity_id)
        if "evidence_ids" in changes and changes["evidence_ids"] is not None:
            evidence_ids = _validate_evidence(case, changes["evidence_ids"])
            old = set(entity.get("evidence_ids", []))
            new = set(evidence_ids)
            for ev in case.get("evidence", []):
                linked = set(ev.get("linked_entity_ids", []))
                if ev["id"] in new:
                    linked.add(entity_id)
                if ev["id"] in old and ev["id"] not in new:
                    linked.discard(entity_id)
                ev["linked_entity_ids"] = sorted(linked)
            entity["evidence_ids"] = evidence_ids
        if "layers" in changes and changes["layers"] is not None:
            layers = unique_clean(changes["layers"], max_len=60, limit=20) or ["General"]
            _ensure_layers(case, layers)
            entity["layers"] = layers
        if "aliases" in changes and changes["aliases"] is not None:
            entity["aliases"] = unique_clean(changes["aliases"], max_len=200, limit=50)
        if "identifiers" in changes and changes["identifiers"] is not None:
            entity["identifiers"] = _clean_identifiers(changes["identifiers"])
        for key in ("type", "name", "description", "attributes", "notes"):
            if key in changes and changes[key] is not None:
                value = changes[key]
                if key == "name":
                    value = clean_text(value, max_len=200)
                elif key == "description":
                    value = clean_multiline(value, max_len=8000)
                elif key == "notes":
                    value = clean_multiline(value, max_len=4000)
                entity[key] = value
        entity["updated_at"] = now_iso()

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "entity.updated", case_id=case_id, target_type="entity", target_id=entity_id, details="Entity updated", metadata={k: (v if k in {"type", "layers"} else "changed") for k, v in changes.items() if v is not None})
    return case


def delete_entity(ws: Workspace, case_id: str, entity_id: str) -> dict[str, Any]:
    removed_relationships = 0

    def mod(case: dict[str, Any]) -> int:
        nonlocal removed_relationships
        entity = _find_entity(case, entity_id)
        case["entities"] = [e for e in case.get("entities", []) if e["id"] != entity_id]
        before = len(case.get("relationships", []))
        case["relationships"] = [r for r in case.get("relationships", []) if r["source_id"] != entity_id and r["target_id"] != entity_id]
        removed_relationships = before - len(case["relationships"])
        case["match_decisions"] = [d for d in case.get("match_decisions", []) if entity_id not in {d.get("entity_a"), d.get("entity_b")}]
        for event in case.get("timeline", []):
            event["entity_ids"] = [i for i in event.get("entity_ids", []) if i != entity_id]
        for feature in case.get("geo_features", []):
            feature["entity_ids"] = [i for i in feature.get("entity_ids", []) if i != entity_id]
        for ev in case.get("evidence", []):
            ev["linked_entity_ids"] = [i for i in ev.get("linked_entity_ids", []) if i != entity_id]
        for intel in case.get("intelligence", []):
            intel["promoted_entity_ids"] = [i for i in intel.get("promoted_entity_ids", []) if i != entity_id]
        return removed_relationships

    case, removed_relationships = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "entity.deleted", case_id=case_id, target_type="entity", target_id=entity_id, status="warning", details=f"Entity deleted; {removed_relationships} relationship(s) removed")
    return case


def create_relationship(ws: Workspace, case_id: str, payload: RelationshipCreate) -> dict[str, Any]:
    created: dict[str, Any] = {}

    def mod(case: dict[str, Any]) -> None:
        if payload.source_id == payload.target_id:
            raise ValidationError("A relationship must connect two different entities")
        _find_entity(case, payload.source_id)
        _find_entity(case, payload.target_id)
        evidence_ids = _validate_evidence(case, payload.evidence_ids)
        if payload.source_intel_id and not any(r["id"] == payload.source_intel_id for r in case.get("intelligence", [])):
            raise ValidationError(f"Intelligence record {payload.source_intel_id} not found")
        layer = clean_text(payload.layer, max_len=60) or "General"
        _ensure_layers(case, [layer])
        now = now_iso()
        rel = {
            "id": new_id("REL"),
            "source_id": payload.source_id,
            "target_id": payload.target_id,
            "label": clean_text(payload.label, max_len=160),
            "relation_type": payload.relation_type,
            "strength": int(payload.strength),
            "layer": layer,
            "source_description": clean_multiline(payload.source_description, max_len=2000),
            "evidence_ids": evidence_ids,
            "notes": clean_multiline(payload.notes, max_len=4000),
            "source_intel_id": payload.source_intel_id,
            "created_at": now,
            "updated_at": now,
        }
        if not rel["label"] or not rel["source_description"]:
            raise ValidationError("Relationship label and source description are required")
        case.setdefault("relationships", []).append(rel)
        created.update(rel)

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "relationship.created", case_id=case_id, target_type="relationship", target_id=created["id"], details=f"{created['label']} ({created['relation_type']})", metadata={"source_id": created["source_id"], "target_id": created["target_id"], "evidence_ids": created["evidence_ids"]})
    return case


def update_relationship(ws: Workspace, case_id: str, relationship_id: str, payload: RelationshipUpdate) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)

    def mod(case: dict[str, Any]) -> None:
        rel = _find_relationship(case, relationship_id)
        if "evidence_ids" in changes and changes["evidence_ids"] is not None:
            rel["evidence_ids"] = _validate_evidence(case, changes["evidence_ids"])
        if "layer" in changes and changes["layer"] is not None:
            layer = clean_text(changes["layer"], max_len=60) or "General"
            _ensure_layers(case, [layer])
            rel["layer"] = layer
        if "source_description" in changes and changes["source_description"] is not None:
            rel["source_description"] = clean_multiline(changes["source_description"], max_len=2000)
        for key in ("label", "relation_type", "strength", "notes"):
            if key in changes and changes[key] is not None:
                value = changes[key]
                rel[key] = clean_multiline(value, max_len=4000) if key == "notes" else value
        if rel["relation_type"] not in {"confirmed", "potential", "suspected"}:
            raise ValidationError("Invalid relationship type")
        if not rel["label"] or not rel["source_description"]:
            raise ValidationError("Relationship label and source description are required")
        rel["updated_at"] = now_iso()

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "relationship.updated", case_id=case_id, target_type="relationship", target_id=relationship_id, details="Relationship updated", metadata={k: "changed" for k in changes if changes[k] is not None})
    return case


def delete_relationship(ws: Workspace, case_id: str, relationship_id: str) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        _find_relationship(case, relationship_id)
        case["relationships"] = [r for r in case.get("relationships", []) if r["id"] != relationship_id]

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "relationship.deleted", case_id=case_id, target_type="relationship", target_id=relationship_id, status="warning", details="Relationship removed from graph")
    return case


def add_layer(ws: Workspace, case_id: str, payload: LayerCreate) -> dict[str, Any]:
    name = clean_text(payload.name, max_len=60)
    if not name:
        raise ValidationError("Layer name cannot be empty")

    def mod(case: dict[str, Any]) -> None:
        layers = case.setdefault("layers", ["General"])
        if name in layers:
            raise ValidationError(f"Layer '{name}' already exists")
        if len(layers) >= 30:
            raise ValidationError("A case cannot hold more than 30 layers")
        layers.append(name)

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "layer.created", case_id=case_id, target_type="layer", target_id=name, details=f"Investigation layer created: {name}")
    return case


def pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def _match_id(a: str, b: str) -> str:
    x, y = pair_key(a, b)
    return "PM-" + sha256_text(f"{x}|{y}")[:10].upper()


def potential_matches(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Return candidate entity matches. Candidates are never merged automatically."""
    entities = case.get("entities", [])
    decisions = {tuple(sorted((d["entity_a"], d["entity_b"]))): d for d in case.get("match_decisions", [])}
    confirmed_pairs = {pair_key(r["source_id"], r["target_id"]) for r in case.get("relationships", []) if r.get("relation_type") == "confirmed"}
    results: list[dict[str, Any]] = []

    identifier_index: dict[str, list[tuple[str, str, str]]] = {}
    for ent in entities:
        for ident in ent.get("identifiers", []):
            norm = normalize_identifier(ident.get("value", ""))
            if len(norm) >= 4:
                identifier_index.setdefault(norm, []).append((ent["id"], ident.get("label", ""), ident.get("value", "")))

    for i in range(len(entities)):
        a = entities[i]
        name_a = normalize_name(a["name"])
        for j in range(i + 1, len(entities)):
            b = entities[j]
            key = pair_key(a["id"], b["id"])
            decision = decisions.get(tuple(sorted(key)))
            if decision and decision["decision"] == "rejected":
                continue
            if key in confirmed_pairs:
                continue
            basis: list[dict[str, str]] = []
            score = 0.0

            shared = sorted(set(normalize_identifier(x.get("value", "")) for x in a.get("identifiers", [])) & set(normalize_identifier(x.get("value", "")) for x in b.get("identifiers", [])) - {""})
            for value in shared:
                if len(value) < 4:
                    continue
                label = next((x.get("label", "identifier") for x in a.get("identifiers", []) if normalize_identifier(x.get("value", "")) == value), "identifier")
                basis.append({"kind": "shared_identifier", "detail": f"{label}: {value}"})
                score = max(score, 90.0)

            if a.get("type") == b.get("type") and len(name_a) >= 3:
                name_b = normalize_name(b["name"])
                if name_a and name_a == name_b:
                    basis.append({"kind": "exact_name", "detail": f"Identical normalised {a['type']} name"})
                    score = max(score, 80.0)
                elif len(name_a) >= 4 and len(name_b) >= 4:
                    ratio = difflib.SequenceMatcher(None, name_a, name_b).ratio()
                    tokens_a, tokens_b = set(name_a.split()), set(name_b.split())
                    overlap = len(tokens_a & tokens_b) / max(1, min(len(tokens_a), len(tokens_b)))
                    if ratio >= 0.86 or (overlap >= 0.75 and len(tokens_a) >= 2 and len(tokens_b) >= 2 and ratio >= 0.7):
                        basis.append({"kind": "similar_name", "detail": f"Name similarity {ratio * 100:.0f}% (not identity proof)"})
                        score = max(score, min(86.0, 55.0 + ratio * 35.0))
            if not basis:
                continue
            if len(basis) > 1:
                score = min(98.0, score + 4.0 * (len(basis) - 1))
            results.append({
                "id": _match_id(a["id"], b["id"]),
                "entity_a": {"id": a["id"], "name": a["name"], "type": a["type"]},
                "entity_b": {"id": b["id"], "name": b["name"], "type": b["type"]},
                "score": round(score, 1),
                "basis": basis,
                "status": decision["decision"] if decision else "unverified",
                "decision": decision,
                "caveat": "Potential match only — entities remain separate until an analyst verifies them. Similar names are not proof of identity.",
            })
    results.sort(key=lambda r: (-r["score"], r["id"]))
    return results[:100]


def decide_match(ws: Workspace, case_id: str, payload: MatchDecision) -> dict[str, Any]:
    if payload.entity_a == payload.entity_b:
        raise ValidationError("Cannot compare an entity with itself")

    def mod(case: dict[str, Any]) -> dict[str, Any]:
        a = _find_entity(case, payload.entity_a)
        b = _find_entity(case, payload.entity_b)
        x, y = pair_key(a["id"], b["id"])
        decision = {
            "id": _match_id(x, y),
            "entity_a": x,
            "entity_b": y,
            "decision": payload.decision,
            "justification": clean_multiline(payload.justification, max_len=1000),
            "decided_at": now_iso(),
            "decided_by": "Local Analyst",
        }
        case["match_decisions"] = [d for d in case.get("match_decisions", []) if pair_key(d["entity_a"], d["entity_b"]) != (x, y)]
        case["match_decisions"].append(decision)
        return decision

    case, decision = ws.mutate_case(case_id, mod)
    log_operation(ws, "graph", "match.decided", case_id=case_id, target_type="match_candidate", target_id=decision["id"], details=f"Potential match {decision['decision']}: {decision['justification']}", metadata={"entity_a": decision["entity_a"], "entity_b": decision["entity_b"], "decision": decision["decision"]})
    return case


def graph_payload(case: dict[str, Any]) -> dict[str, Any]:
    connected: set[str] = set()
    degrees: dict[str, int] = {}
    for rel in case.get("relationships", []):
        connected.add(rel["source_id"])
        connected.add(rel["target_id"])
        degrees[rel["source_id"]] = degrees.get(rel["source_id"], 0) + 1
        degrees[rel["target_id"]] = degrees.get(rel["target_id"], 0) + 1
    entities = case.get("entities", [])
    return {
        "case_id": case["id"],
        "nodes": [{**e, "degree": degrees.get(e["id"], 0)} for e in entities],
        "edges": case.get("relationships", []),
        "layers": case.get("layers", ["General"]),
        "isolated_node_ids": [e["id"] for e in entities if e["id"] not in connected],
        "potential_matches": potential_matches(case),
        "legend": {
            "relation_types": {"confirmed": "Documented / verified relationship", "potential": "Possible link; requires corroboration", "suspected": "Analyst suspicion; not verified"},
            "caveat": "Node proximity or a candidate match does not imply identity or guilt.",
        },
    }
