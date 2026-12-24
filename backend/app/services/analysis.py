"""Intelligence fusion, hypotheses, unresolved gaps and manual analytical findings.

Fusion output is decision support only. Suggested relationships never enter the graph
without an explicit analyst promotion, and every finding retains references to its
underlying intelligence records, evidence, timeline events or hypotheses.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

from ..audit import log_operation
from ..errors import NotFoundError, ValidationError
from ..schemas import HypothesisCreate, HypothesisEvidenceCreate, HypothesisUpdate, ManualFindingCreate, RelationshipCreate
from ..storage import Workspace
from ..utils import clean_multiline, clean_text, new_id, normalize_identifier, normalize_name, now_iso, unique_clean
from . import graph as graph_service
from . import timeline as timeline_service

MODULE_ENTITY_TYPE = {"domain": "domain", "ip": "ip_address", "email": "email", "username": "username", "url": "url", "certificates": "domain"}

FLEXIBLE_TYPES = {"person", "organization", "device", "location", "event", "file", "digital_evidence"}


def finding_id(key: str) -> str:
    return "FUS-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:10].upper()


# ---------------------------------------------------------------------------
# Manual findings
# ---------------------------------------------------------------------------

def add_manual_finding(ws: Workspace, case_id: str, payload: ManualFindingCreate) -> dict[str, Any]:
    created: dict[str, Any] = {}

    def mod(case: dict[str, Any]) -> None:
        known = {e["id"] for e in case.get("evidence", [])}
        unknown = [i for i in payload.evidence_ids if i not in known]
        if unknown:
            raise ValidationError(f"Unknown evidence reference(s): {', '.join(unknown[:5])}")
        finding = {
            "id": new_id("FND"), "title": payload.title, "description": clean_multiline(payload.description, max_len=8000),
            "finding_type": payload.finding_type, "confidence": payload.confidence,
            "evidence_ids": unique_clean(payload.evidence_ids, max_len=80, limit=100),
            "created_at": now_iso(), "created_by": "Local Analyst",
        }
        case.setdefault("manual_findings", []).append(finding)
        created.update(finding)

    ws.mutate_case(case_id, mod)
    log_operation(ws, "fusion", "finding.added", case_id=case_id, target_type="manual_finding", target_id=created["id"], details=f"Analyst finding ({created['finding_type']}): {created['title']}", metadata={"confidence": created["confidence"], "evidence_ids": created["evidence_ids"]})
    return created


def delete_manual_finding(ws: Workspace, case_id: str, finding_id_: str) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        if not any(f["id"] == finding_id_ for f in case.get("manual_findings", [])):
            raise NotFoundError(f"Finding {finding_id_} not found")
        case["manual_findings"] = [f for f in case["manual_findings"] if f["id"] != finding_id_]
        for hyp in case.get("hypotheses", []):
            for bucket in ("supporting", "contradicting"):
                hyp[bucket] = [e for e in hyp.get(bucket, []) if not (e.get("ref_type") == "manual_finding" and e.get("ref_id") == finding_id_)]

    ws.mutate_case(case_id, mod)
    log_operation(ws, "fusion", "finding.deleted", case_id=case_id, target_type="manual_finding", target_id=finding_id_, status="warning", details="Analyst finding deleted; references removed from hypotheses")
    return ws.load_case(case_id)


# ---------------------------------------------------------------------------
# Hypotheses
# ---------------------------------------------------------------------------

def create_hypothesis(ws: Workspace, case_id: str, payload: HypothesisCreate) -> dict[str, Any]:
    created: dict[str, Any] = {}

    def mod(case: dict[str, Any]) -> None:
        now = now_iso()
        hyp = {
            "id": new_id("HYP"), "title": payload.title, "description": clean_multiline(payload.description, max_len=8000),
            "confidence": payload.confidence, "confidence_justification": clean_multiline(payload.confidence_justification, max_len=4000),
            "alternative_explanation": clean_multiline(payload.alternative_explanation, max_len=8000),
            "status": payload.status, "gaps": unique_clean(payload.gaps, max_len=500, limit=50),
            "supporting": [], "contradicting": [], "created_at": now, "updated_at": now, "created_by": "Local Analyst",
        }
        case.setdefault("hypotheses", []).append(hyp)
        created.update(hyp)

    ws.mutate_case(case_id, mod)
    log_operation(ws, "hypothesis", "hypothesis.created", case_id=case_id, target_type="hypothesis", target_id=created["id"], details=f"Hypothesis created: {created['title']}", metadata={"confidence": created["confidence"], "status": created["status"]})
    return created


def _find_hypothesis(case: dict[str, Any], hypothesis_id: str) -> dict[str, Any]:
    for hyp in case.get("hypotheses", []):
        if hyp["id"] == hypothesis_id:
            return hyp
    raise NotFoundError(f"Hypothesis {hypothesis_id} not found")


def update_hypothesis(ws: Workspace, case_id: str, hypothesis_id: str, payload: HypothesisUpdate) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)

    def mod(case: dict[str, Any]) -> None:
        hyp = _find_hypothesis(case, hypothesis_id)
        for key in ("title", "description", "confidence_justification", "alternative_explanation", "status"):
            if key in changes and changes[key] is not None:
                value = changes[key]
                if key in {"description", "confidence_justification", "alternative_explanation"}:
                    value = clean_multiline(value, max_len=8000)
                hyp[key] = value
        if "confidence" in changes and changes["confidence"] is not None:
            hyp["confidence"] = int(changes["confidence"])
        if "gaps" in changes and changes["gaps"] is not None:
            hyp["gaps"] = unique_clean(changes["gaps"], max_len=500, limit=50)
        if hyp["confidence"] > 0 and len(str(hyp.get("confidence_justification", "")).strip()) < 3:
            raise ValidationError("A confidence justification is required when confidence is above zero")
        hyp["updated_at"] = now_iso()

    ws.mutate_case(case_id, mod)
    log_operation(ws, "hypothesis", "hypothesis.updated", case_id=case_id, target_type="hypothesis", target_id=hypothesis_id, details="Hypothesis updated", metadata={k: changes[k] for k in ("confidence", "status") if k in changes and changes[k] is not None})
    return ws.load_case(case_id)


def _ref_label(case: dict[str, Any], ref_type: str, ref_id: str) -> str:
    if ref_type == "evidence":
        item = next((e for e in case.get("evidence", []) if e["id"] == ref_id), None)
        return f"Evidence {ref_id}: {item.get('original_filename') if item else '?'}"
    if ref_type == "timeline_event":
        item = next((e for e in case.get("timeline", []) if e["id"] == ref_id), None)
        return f"Timeline {ref_id}: {item.get('title') if item else '?'}"
    if ref_type == "intel_record":
        item = next((e for e in case.get("intelligence", []) if e["id"] == ref_id), None)
        return f"OSINT {ref_id}: {item.get('module') if item else '?'} · {item.get('target') if item else '?'}"
    if ref_type == "manual_finding":
        item = next((e for e in case.get("manual_findings", []) if e["id"] == ref_id), None)
        return f"Finding {ref_id}: {item.get('title') if item else '?'}"
    return ref_id


def add_hypothesis_evidence(ws: Workspace, case_id: str, hypothesis_id: str, payload: HypothesisEvidenceCreate) -> dict[str, Any]:
    created: dict[str, Any] = {}

    def mod(case: dict[str, Any]) -> None:
        hyp = _find_hypothesis(case, hypothesis_id)
        exists = {
            "evidence": any(e["id"] == payload.ref_id for e in case.get("evidence", [])),
            "timeline_event": any(e["id"] == payload.ref_id for e in case.get("timeline", [])),
            "intel_record": any(e["id"] == payload.ref_id for e in case.get("intelligence", [])),
            "manual_finding": any(e["id"] == payload.ref_id for e in case.get("manual_findings", [])),
        }[payload.ref_type]
        if not exists:
            raise ValidationError(f"Referenced {payload.ref_type} '{payload.ref_id}' does not exist in this case")
        bucket = "supporting" if payload.stance == "supporting" else "contradicting"
        if any(e.get("ref_type") == payload.ref_type and e.get("ref_id") == payload.ref_id for e in hyp.get(bucket, [])):
            raise ValidationError("That item is already registered on this side of the hypothesis")
        entry = {
            "id": new_id("HEV"), "ref_type": payload.ref_type, "ref_id": payload.ref_id,
            "ref_label": _ref_label(case, payload.ref_type, payload.ref_id),
            "stance": payload.stance, "note": clean_multiline(payload.note, max_len=2000), "weight": payload.weight,
            "added_at": now_iso(), "added_by": "Local Analyst",
        }
        hyp.setdefault(bucket, []).append(entry)
        hyp["updated_at"] = now_iso()
        created.update(entry)

    ws.mutate_case(case_id, mod)
    log_operation(ws, "hypothesis", f"hypothesis.evidence_{payload.stance}", case_id=case_id, target_type="hypothesis", target_id=hypothesis_id, details=f"{payload.stance.title()} item added: {created['ref_label']} ({payload.weight} weight) — {clean_text(payload.note, max_len=200)}")
    return ws.load_case(case_id)


def remove_hypothesis_evidence(ws: Workspace, case_id: str, hypothesis_id: str, entry_id: str) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        hyp = _find_hypothesis(case, hypothesis_id)
        found = False
        for bucket in ("supporting", "contradicting"):
            before = len(hyp.get(bucket, []))
            hyp[bucket] = [e for e in hyp.get(bucket, []) if e["id"] != entry_id]
            if len(hyp[bucket]) < before:
                found = True
        if not found:
            raise NotFoundError(f"Hypothesis evidence entry {entry_id} not found")
        hyp["updated_at"] = now_iso()

    ws.mutate_case(case_id, mod)
    log_operation(ws, "hypothesis", "hypothesis.evidence_removed", case_id=case_id, target_type="hypothesis", target_id=hypothesis_id, details=f"Hypothesis evidence entry {entry_id} removed")
    return ws.load_case(case_id)


# ---------------------------------------------------------------------------
# Fusion engine
# ---------------------------------------------------------------------------

def _entity_index(case: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    by_identifier: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_typed_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ent in case.get("entities", []):
        for ident in ent.get("identifiers", []):
            norm = normalize_identifier(ident.get("value", ""))
            if norm:
                by_identifier[norm].append(ent)
        etype = ent.get("type")
        if etype in {"domain", "ip_address", "email", "url", "username", "phone"}:
            norm = normalize_identifier(ent.get("name", ""))
            if norm:
                by_typed_name[f"{etype}:{norm}"].append(ent)
        elif etype in {"organization", "person"}:
            norm = normalize_name(ent.get("name", ""))
            if norm:
                by_typed_name[f"{etype}:{norm}"].append(ent)
    return by_identifier, by_typed_name


def _match_entities(ind_type: str, value: str, by_identifier: dict[str, list[dict[str, Any]]], by_typed_name: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    norm = normalize_identifier(value)
    found: dict[str, dict[str, Any]] = {}
    if norm:
        for ent in by_identifier.get(norm, []):
            found[ent["id"]] = ent
    # Typed name match only for identifier-like types; organisations/people never auto-link by name alone.
    name_key = f"{ind_type}:{norm}" if ind_type not in {"organization", "person"} else f"{ind_type}:{normalize_name(value)}"
    if ind_type in {"domain", "ip_address", "email", "url", "username", "phone", "organization"}:
        for ent in by_typed_name.get(name_key, []):
            found[ent["id"]] = ent
    return list(found.values())


def _suggestion_label(label_text: str, ind_type: str) -> tuple[str, bool, str]:
    """Return (edge label, is_confirmed_observation, layer)."""
    label_lower = label_text.lower()
    if "a/aaaa" in label_lower:
        return "resolves to IP address (DNS A/AAAA)", True, "Infrastructure"
    if "ns record" in label_lower or "name server" in label_lower:
        return "delegated to name server", True, "Infrastructure"
    if "mx exchange" in label_lower:
        return "mail exchange (MX)", True, "Infrastructure"
    if "cname" in label_lower:
        return "CNAME target", True, "Infrastructure"
    if "ptr" in label_lower:
        return "reverse DNS (PTR) name", True, "Infrastructure"
    if "certificate" in label_lower:
        return "name in certificate transparency logs", False, "Infrastructure"
    if "profile" in label_lower:
        return "profile/presence recorded in OSINT", False, "Social"
    if ind_type == "organization":
        return "organisation referenced in public records", False, "General"
    if ind_type == "url":
        return "URL referenced in OSINT record", False, "Social"
    if ind_type == "domain":
        return "domain referenced in OSINT record", False, "Infrastructure"
    if ind_type == "email":
        return "email referenced in OSINT record", False, "Communications"
    if ind_type == "ip_address":
        return "IP address referenced in OSINT record", False, "Infrastructure"
    return "indicator match in OSINT record", False, "General"


def _source_refs(record: dict[str, Any], providers: list[str] | None = None) -> list[dict[str, Any]]:
    refs = []
    for res in record.get("providers", []):
        if providers and res.get("provider") not in providers:
            continue
        if res.get("status") == "success":
            refs.append({"type": "intel_source", "id": record["id"], "provider": res.get("provider"), "source_url": res.get("source_url"), "collected_at": res.get("collected_at")})
    return refs[:4]


def _base_finding(key: str, category: str, title: str, detail: str, *, confidence: int, basis: list[Any] | None = None, **extra: Any) -> dict[str, Any]:
    return {
        "id": finding_id(key), "category": category, "title": title, "detail": detail, "confidence": confidence,
        "basis": basis or [], "evidence_ids": extra.pop("evidence_ids", []), "entity_ids": extra.pop("entity_ids", []),
        "intel_ids": extra.pop("intel_ids", []), "timeline_event_ids": extra.pop("timeline_event_ids", []),
        "hypothesis_ids": extra.pop("hypothesis_ids", []), "supporting": extra.pop("supporting", []),
        "contradicting": extra.pop("contradicting", []), "suggestion": extra.pop("suggestion", None),
        "caveat": extra.pop("caveat", None), **extra,
    }


def _dedupe(seq: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in seq:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def run_fusion(ws: Workspace, case_id: str, window_minutes: int = 30) -> dict[str, Any]:
    case = ws.load_case(case_id)
    findings: list[dict[str, Any]] = []
    by_identifier, by_typed_name = _entity_index(case)
    entities_by_id = {e["id"]: e for e in case.get("entities", [])}
    intel_records = case.get("intelligence", [])
    generated_at = now_iso()

    # 1) Traceable links between registered entities supported by OSINT records.
    unlinked_targets: list[tuple[dict[str, Any], str]] = []
    for record in intel_records:
        review = record.get("analyst_review") or {}
        if review.get("verification_status") == "disputed":
            findings.append(_base_finding(
                f"disputed-intel:{record['id']}", "conflicting", f"Analyst disputed OSINT record {record['id']}",
                f"{record['module']} lookup for {record['target']} was marked disputed at review: {review.get('note') or 'no note'}. Automated links from this record were suppressed.",
                confidence=70, basis=[{"intel_id": record["id"], "review": review}], intel_ids=[record["id"]], caveat="Disputed records should be re-collected or corroborated before being relied upon.",
            ))
            continue
        target_type = MODULE_ENTITY_TYPE.get(record["module"], "domain")
        target_entities = _match_entities(target_type, record["target"], by_identifier, by_typed_name)
        if not target_entities and record.get("status") in {"completed", "partial"}:
            unlinked_targets.append((record, target_type))
        if review.get("verification_status") == "analyst_verified":
            # Analyst review elevates trust in the record, not the identity of any entity.
            pass
        for ind in record.get("indicators", []):
            matched = _match_entities(ind["type"], ind["value"], by_identifier, by_typed_name)
            for target_ent in target_entities:
                for match_ent in matched:
                    if match_ent["id"] == target_ent["id"]:
                        continue
                    label, confirmed, layer = _suggestion_label(ind.get("label", ""), ind["type"])
                    key = f"intel-link:{record['id']}:{target_ent['id']}:{match_ent['id']}:{ind['type']}:{normalize_identifier(ind['value'])}"
                    sources = _source_refs(record, ind.get("providers"))
                    suggestions = {
                        "type": "relationship", "source_id": target_ent["id"], "target_id": match_ent["id"], "label": label,
                        "relation_type": "confirmed" if confirmed and review.get("verification_status") != "disputed" else "potential",
                        "strength": 4 if confirmed else 3, "layer": layer,
                        "source_description": f"OSINT {record['id']} ({', '.join(ind.get('providers') or [])}) · indicator '{ind['value']}' ({ind.get('label')}) · collected {record.get('collected_at')}"[:2000],
                        "evidence_ids": [], "source_intel_id": record["id"],
                    }
                    detail = (f"Intelligence record {record['id']} ({record['module']}, collected {record.get('collected_at')}) recorded '{ind['value']}' ({ind.get('label')}). "
                              f"This exactly matches a registered identifier or typed name on {match_ent['name']} ({match_ent['id']}). "
                              f"The target {record['target']} is represented by {target_ent['name']} ({target_ent['id']}).")
                    findings.append(_base_finding(
                        key, "confirmed" if suggestions["relation_type"] == "confirmed" else "potential",
                        f"{target_ent['name']} — {label} — {match_ent['name']}"[:240], detail,
                        confidence=88 if suggestions["relation_type"] == "confirmed" else 62,
                        basis=[{"record": record["id"], "indicator": ind["value"], "indicator_type": ind["type"], "providers": ind.get("providers", []), "target_entity": target_ent["id"], "matched_entity": match_ent["id"]}],
                        entity_ids=[target_ent["id"], match_ent["id"]], intel_ids=[record["id"]], supporting=sources,
                        suggestion=suggestions,
                        caveat=("DNS/registry observations are point-in-time facts; they do not establish ownership, control or identity." if suggestions["relation_type"] == "confirmed" else "Indicator coincidence may reflect shared infrastructure, re-use or template content. Corroborate independently before accepting this relationship."),
                    ))

    if unlinked_targets:
        items = unlinked_targets[:15]
        findings.append(_base_finding(
            "unlinked-osint-targets", "missing", f"{len(unlinked_targets)} OSINT target(s) are not registered as entities",
            "These intelligence records were collected but their targets do not yet match any registered entity, so cross-module correlation is limited.",
            confidence=90, basis=[{"intel_id": r["id"], "module": r["module"], "target": r["target"]} for r in items],
            intel_ids=[r["id"] for r in items], caveat="Registering an entity is an analyst action; SENTINEL does not auto-create or auto-merge entities.",
        ))

    # 1b) Failed or partial OSINT collections are explicit intelligence gaps.
    failed_intel = [r for r in intel_records if r.get("status") == "failed"]
    if failed_intel:
        findings.append(_base_finding(
            "failed-osint-collections", "missing", f"{len(failed_intel)} OSINT collection(s) failed and produced no usable data",
            "Network or provider errors prevented collection. No result was inferred or fabricated for these lookups.",
            confidence=95, basis=[{"intel_id": r["id"], "module": r["module"], "target": r["target"], "errors": [{"provider": p["provider"], "error": p.get("error")} for p in r.get("providers", []) if p.get("status") == "error"]} for r in failed_intel[:10]],
            intel_ids=[r["id"] for r in failed_intel[:10]], caveat="Retry when connectivity or provider rate limits permit.",
        ))
    partial_intel = [r for r in intel_records if r.get("status") == "partial"]
    if partial_intel:
        findings.append(_base_finding(
            "partial-osint-collections", "missing", f"{len(partial_intel)} OSINT collection(s) were only partially successful",
            "At least one provider failed, so the intelligence picture for these targets is incomplete.",
            confidence=90, basis=[{"intel_id": r["id"], "module": r["module"], "target": r["target"], "failed_providers": [p["provider"] for p in r.get("providers", []) if p.get("status") == "error"]} for r in partial_intel[:10]],
            intel_ids=[r["id"] for r in partial_intel[:10]],
        ))

    # 2) Duplicate evidence content (hash-confirmed, not inferred).
    hash_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ev in case.get("evidence", []):
        hash_groups[ev.get("sha256", "")].append(ev)
    dups = {h: items for h, items in hash_groups.items() if h and len(items) > 1}
    if dups:
        findings.append(_base_finding(
            "duplicate-evidence", "confirmed", f"{len(dups)} set(s) of byte-identical evidence detected",
            "Multiple registered evidence items share the same SHA-256 hash. They are preserved separately for chain-of-custody reasons but represent identical content.",
            confidence=100, basis=[{"sha256": h, "evidence_ids": [e["id"] for e in items], "filenames": [e.get("original_filename") for e in items]} for h, items in list(dups.items())[:20]],
            evidence_ids=[e["id"] for items in dups.values() for e in items],
            caveat="Identical content does not by itself prove identical acquisition source; compare custody records.",
        ))

    # 3) Integrity conflicts.
    bad_integrity = [e for e in case.get("evidence", []) if e.get("integrity_status") == "mismatch"]
    if bad_integrity:
        findings.append(_base_finding(
            "integrity-mismatch", "conflicting", f"Integrity mismatch on {len(bad_integrity)} evidence item(s)",
            "The preserved original's current SHA-256 no longer matches the value recorded at acquisition. Treat analyses and conclusions relying on this item as unreliable until resolved.",
            confidence=100, basis=[{"evidence_id": e["id"], "filename": e.get("original_filename"), "sha256": e.get("sha256"), "verified_at": e.get("verified_at")} for e in bad_integrity],
            evidence_ids=[e["id"] for e in bad_integrity], caveat="A mismatch may indicate tampering, storage corruption or an interrupted copy. Preserve the item and investigate.",
        ))

    # 4) Evidence not yet analysed.
    unanalysed = [e for e in case.get("evidence", []) if not e.get("analyses")]
    if unanalysed:
        findings.append(_base_finding(
            "evidence-unanalysed", "missing", f"{len(unanalysed)} evidence item(s) have not been analysed",
            "Registered evidence without a forensic run has unverified content characteristics. Registration hashes are verified, but signature, metadata and content analysis are outstanding.",
            confidence=95, basis=[{"evidence_id": e["id"], "filename": e.get("original_filename"), "classification": e.get("classification")} for e in unanalysed[:20]],
            evidence_ids=[e["id"] for e in unanalysed[:20]],
        ))

    # 5) Entities with no attached evidence.
    rels = case.get("relationships", [])
    supported_entity_ids: set[str] = set()
    for ent in case.get("entities", []):
        if ent.get("evidence_ids"):
            supported_entity_ids.add(ent["id"])
    for rel in rels:
        if rel.get("evidence_ids"):
            supported_entity_ids.update([rel["source_id"], rel["target_id"]])
    unsupported = [e for e in case.get("entities", []) if e["id"] not in supported_entity_ids]
    if unsupported:
        findings.append(_base_finding(
            "entities-without-evidence", "missing", f"{len(unsupported)} entity/entities have no directly attached evidence",
            "These nodes are not yet supported by a registered evidence item (directly or through an evidenced relationship). Their identifiers should be corroborated.",
            confidence=85, basis=[{"entity_id": e["id"], "name": e["name"], "type": e["type"]} for e in unsupported[:25]],
            entity_ids=[e["id"] for e in unsupported[:25]],
        ))

    # 6) 'Confirmed' relationships lacking evidence.
    confirmed_no_ev = [r for r in rels if r.get("relation_type") == "confirmed" and not r.get("evidence_ids")]
    if confirmed_no_ev:
        findings.append(_base_finding(
            "confirmed-without-evidence", "missing", f"{len(confirmed_no_ev)} relationship(s) are marked confirmed but have no attached evidence",
            "A confirmed relationship should be traceable to at least one registered evidence item or an OSINT record. Attach supporting evidence or downgrade the relationship status.",
            confidence=90, basis=[{"relationship_id": r["id"], "label": r.get("label"), "source": r.get("source_id"), "target": r.get("target_id"), "source_description": r.get("source_description")} for r in confirmed_no_ev[:20]],
            entity_ids=_dedupe([i for r in confirmed_no_ev[:20] for i in (r["source_id"], r["target_id"])]),
            caveat="An OSINT-backed relationship may legitimately carry its source in the description; attach the intelligence record as evidence if appropriate.",
        ))

    # 7) Cross-source temporal correlation (explicit indicator keys only).
    corr = timeline_service.correlate(case, window_minutes=window_minutes, require_different_sources=True)
    for cluster in corr.get("clusters", [])[:12]:
        explicit = [k for k in cluster["shared_keys"] if not k.startswith(("evidence:", "entity:"))]
        if not explicit:
            continue
        ev_ids = _dedupe([i for ev in cluster["events"] for i in ev.get("evidence_ids", [])])
        findings.append(_base_finding(
            f"timeline-cluster:{candidate_key(cluster)}", "potential",
            f"Cross-source event cluster shares {len(explicit)} indicator(s): {', '.join(explicit[:3])}"[:240],
            f"{len(cluster['events'])} events from {len(cluster['sources'])} source type(s) occurred within a {cluster['span_minutes']} minute span and share explicit indicators. This is a temporal correlation lead, not evidence of causation.",
            confidence=50, basis=[{"events": cluster["events"], "shared_keys": explicit, "sources": cluster["sources"], "span_minutes": cluster["span_minutes"]}],
            evidence_ids=ev_ids, timeline_event_ids=cluster["event_ids"], caveat="Co-occurrence in time and shared indicators may be coincidental or expected. Corroborate with content evidence.",
        ))

    # 8) Differing observations across OSINT collections (potential conflicts).
    snapshots: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in intel_records:
        if record.get("status") not in {"completed", "partial"}:
            continue
        for res in record.get("providers", []):
            if res.get("status") != "success":
                continue
            data = res.get("data") or {}
            prov = res.get("provider", "")
            if prov in {"DNS records", "URL hostname DNS records"} and isinstance(data.get("records"), dict):
                a = sorted(str(x) for x in data["records"].get("A", []))
                aaaa = sorted(str(x) for x in data["records"].get("AAAA", []))
                if a or aaaa:
                    snapshots[(record["module"], record["target"])].append({"kind": "dns", "record_id": record["id"], "collected_at": record.get("collected_at"), "provider": prov, "A": a, "AAAA": aaaa})
            if prov == "IP geolocation & ASN (ipwho.is)" and data.get("country_code"):
                snapshots[(record["module"], record["target"])].append({"kind": "geo", "record_id": record["id"], "collected_at": record.get("collected_at"), "provider": prov, "country_code": data.get("country_code"), "city": data.get("city"), "asn": data.get("asn"), "asn_org": data.get("asn_org"), "latitude": data.get("latitude"), "longitude": data.get("longitude")})
    for (module, target), snaps in snapshots.items():
        for kind in ("dns", "geo"):
            group = [s for s in snaps if s["kind"] == kind]
            if len(group) < 2:
                continue
            signatures = set()
            for s in group:
                if kind == "dns":
                    signatures.add((tuple(s.get("A", [])), tuple(s.get("AAAA", []))))
                else:
                    signatures.add((s.get("country_code"), s.get("city"), s.get("asn"), s.get("asn_org")))
            if len(signatures) > 1:
                ids = _dedupe([s["record_id"] for s in group])
                if kind == "dns":
                    title = f"Differing DNS observations for {target} across {len(group)} collections"
                    detail = "A/AAAA answer sets differ between OSINT collections of the same target. This may reflect legitimate DNS changes, load balancing, geo-DNS or provider differences; verify chronology before treating it as a contradiction."
                else:
                    title = f"Differing IP geolocation/ASN observations for {target} across {len(group)} collections"
                    detail = "Geolocation or ASN attributes differ between collections of the same IP. IP geolocation is approximate and IP assignments change over time; do not infer a person's location from this data."
                findings.append(_base_finding(
                    f"conflict:{kind}:{module}:{target}:{sorted(ids)}", "conflicting", title, detail, confidence=65,
                    basis=group, intel_ids=ids,
                    caveat="Differing point-in-time observations are not automatically a contradiction. Confirm whether the target changed between collection times.",
                ))

    # 9) Hypothesis-level conflicts and gaps.
    for hyp in case.get("hypotheses", []):
        contradicting = hyp.get("contradicting", [])
        supporting = hyp.get("supporting", [])
        if contradicting and int(hyp.get("confidence", 0)) >= 60:
            ev_ids = _dedupe([e["ref_id"] for e in contradicting if e.get("ref_type") == "evidence"])
            intel_ids = _dedupe([e["ref_id"] for e in contradicting if e.get("ref_type") == "intel_record"])
            findings.append(_base_finding(
                f"hyp-conflict:{hyp['id']}:{len(contradicting)}:{hyp.get('confidence')}", "conflicting",
                f"Hypothesis '{hyp['title']}' is rated {hyp.get('confidence')}% despite {len(contradicting)} contradicting item(s)",
                "The stated confidence is high relative to the registered contradicting material. Re-assess the confidence justification, or explain why the contradicting items are unreliable.",
                confidence=75, basis=[{"hypothesis_id": hyp["id"], "confidence": hyp.get("confidence"), "justification": hyp.get("confidence_justification"), "contradicting": [{"label": e.get("ref_label"), "note": e.get("note"), "weight": e.get("weight")} for e in contradicting]}],
                evidence_ids=ev_ids, intel_ids=intel_ids, hypothesis_ids=[hyp["id"]],
                contradicting=[{"type": "hypothesis_item", "hypothesis_id": hyp["id"], **e} for e in contradicting],
            ))
        if int(hyp.get("confidence", 0)) > 0 and not supporting:
            findings.append(_base_finding(
                f"hyp-no-support:{hyp['id']}", "missing", f"Hypothesis '{hyp['title']}' has {hyp.get('confidence')}% confidence but no registered supporting evidence",
                "Confidence should be traceable to supporting items. Add supporting evidence or lower the confidence until evidence is available.",
                confidence=85, basis=[{"hypothesis_id": hyp["id"], "confidence": hyp.get("confidence"), "justification": hyp.get("confidence_justification"), "contradicting_count": len(contradicting)}],
                hypothesis_ids=[hyp["id"]], caveat="Analyst reasoning may exist outside the workspace; record it as an observation or attach the relevant item.",
            ))

    # 10) Unresolved questions.
    open_questions = [q for q in case.get("questions", []) if q.get("status") == "open"]
    if open_questions:
        findings.append(_base_finding(
            "open-questions", "missing", f"{len(open_questions)} unresolved investigation question(s) remain",
            "Open questions should be answered, re-scoped or explicitly carried into the report limitations.",
            confidence=95, basis=[{"question_id": q["id"], "text": q.get("text"), "created_at": q.get("created_at")} for q in open_questions[:20]],
            caveat="Pending questions are intelligence gaps, not findings.",
        ))

    promotions = case.get("fusion_promotions", {})
    for finding in findings:
        promo = promotions.get(finding["id"])
        finding["promoted"] = bool(promo)
        finding["promoted_relationship_id"] = promo.get("relationship_id") if promo else None
        finding["promoted_at"] = promo.get("promoted_at") if promo else None

    order = {"confirmed": 0, "potential": 1, "conflicting": 2, "missing": 3}
    findings.sort(key=lambda f: (order.get(f["category"], 9), -f["confidence"], f["id"]))
    counts = {cat: sum(1 for f in findings if f["category"] == cat) for cat in order}
    result = {
        "run_id": new_id("FUSRUN"), "case_id": case_id, "generated_at": generated_at, "window_minutes": window_minutes,
        "findings": findings, "stats": {"total": len(findings), **counts, "promotable": sum(1 for f in findings if f.get("suggestion")), "promoted": sum(1 for f in findings if f.get("promoted"))},
        "limitations": [
            "Fusion only correlates records already present in this case; absence of a finding is not absence of a relationship.",
            "Suggested links are candidates. They enter the graph only after explicit analyst promotion and remain labelled by relation type and source.",
            "OSINT observations are point-in-time and may reflect shared infrastructure, NAT, VPN, CDNs or third-party errors.",
            "Similar names or identifiers are never treated as proof of identity; potential matches stay separate until verified.",
            "Temporal co-occurrence does not establish causation.",
        ],
    }

    def mod(case_obj: dict[str, Any]) -> None:
        case_obj["fusion"] = result

    ws.mutate_case(case_id, mod)
    log_operation(ws, "fusion", "fusion.run", case_id=case_id, target_type="fusion_run", target_id=result["run_id"], details=f"Fusion run: {counts['confirmed']} confirmed, {counts['potential']} potential, {counts['conflicting']} conflicting, {counts['missing']} missing", metadata={"stats": result["stats"]})
    return result


def candidate_key(cluster: dict[str, Any]) -> str:
    return "|".join(sorted(cluster.get("event_ids", [])))[:500] + ":" + ",".join(sorted(k for k in cluster.get("shared_keys", []) if not k.startswith(("evidence:", "entity:"))))


def promote_finding(ws: Workspace, case_id: str, finding_id_: str) -> dict[str, Any]:
    case = ws.load_case(case_id)
    fusion = case.get("fusion")
    if not fusion:
        raise ValidationError("Run fusion before promoting a finding")
    finding = next((f for f in fusion.get("findings", []) if f["id"] == finding_id_), None)
    if finding is None:
        raise ValidationError("Finding not found in the latest fusion run; re-run fusion first")
    if finding.get("promoted"):
        raise ValidationError("This finding has already been promoted to the graph")
    suggestion = finding.get("suggestion")
    if not suggestion or suggestion.get("type") != "relationship":
        raise ValidationError("This finding does not carry a promotable relationship suggestion")
    entities = {e["id"] for e in case.get("entities", [])}
    if suggestion["source_id"] not in entities or suggestion["target_id"] not in entities:
        raise ValidationError("Suggestion references an entity that no longer exists")
    existing = next((r for r in case.get("relationships", []) if r["source_id"] == suggestion["source_id"] and r["target_id"] == suggestion["target_id"] and r["label"] == suggestion["label"] and r.get("source_intel_id") == suggestion.get("source_intel_id")), None)
    if existing:
        rel_id = existing["id"]
        created = False
    else:
        payload = RelationshipCreate(
            source_id=suggestion["source_id"], target_id=suggestion["target_id"], label=suggestion["label"],
            relation_type=suggestion.get("relation_type", "potential"), strength=int(suggestion.get("strength", 3)),
            layer=suggestion.get("layer", "General"), source_description=suggestion["source_description"],
            evidence_ids=suggestion.get("evidence_ids", []), notes=f"Promoted from fusion finding {finding_id_} ({finding.get('category')}). {finding.get('caveat') or ''}".strip()[:4000],
            source_intel_id=suggestion.get("source_intel_id"),
        )
        case = graph_service.create_relationship(ws, case_id, payload)
        rel_id = case["relationships"][-1]["id"]
        created = True
    promo = {"relationship_id": rel_id, "promoted_at": now_iso(), "promoted_by": "Local Analyst", "finding_id": finding_id_}

    def mod(case_obj: dict[str, Any]) -> None:
        case_obj.setdefault("fusion_promotions", {})[finding_id_] = promo
        fus = case_obj.get("fusion")
        if fus:
            for f in fus.get("findings", []):
                if f["id"] == finding_id_:
                    f["promoted"] = True
                    f["promoted_relationship_id"] = rel_id
                    f["promoted_at"] = promo["promoted_at"]
            fus["stats"]["promoted"] = sum(1 for f in fus.get("findings", []) if f.get("promoted"))

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "fusion", "fusion.promoted", case_id=case_id, target_type="relationship", target_id=rel_id, details=f"Fusion finding {finding_id_} promoted to graph as {suggestion.get('relation_type')} relationship '{suggestion['label']}'" + ("" if created else " (linked to existing relationship)"), metadata={"finding_id": finding_id_, "relationship_id": rel_id})
    updated = next((f for f in case["fusion"]["findings"] if f["id"] == finding_id_), finding)
    return {"case": case, "finding": updated, "relationship_id": rel_id, "created": created}
