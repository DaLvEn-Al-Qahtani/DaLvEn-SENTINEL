"""Operations Center dashboard aggregation. All figures are computed from stored case data."""
from __future__ import annotations

from collections import Counter
from typing import Any

from ..storage import Workspace, _summarise_case
from ..utils import now_iso


def _pct(n: int, d: int) -> int:
    return int(round((n / d) * 100)) if d else 0


def _collect_metrics(cases: list[dict[str, Any]]) -> dict[str, Any]:
    evidence = [e for c in cases for e in c.get("evidence", [])]
    entities = [(c, e) for c in cases for e in c.get("entities", [])]
    relationships = [(c, r) for c in cases for r in c.get("relationships", [])]
    intel = [(c, r) for c in cases for r in c.get("intelligence", [])]
    events = [e for c in cases for e in c.get("timeline", [])]
    hypotheses = [h for c in cases for h in c.get("hypotheses", [])]
    questions = [(c, q) for c in cases for q in c.get("questions", [])]
    objectives = [o for c in cases for o in c.get("objectives", [])]
    verified = [e for e in evidence if e.get("integrity_status") == "verified"]
    mismatched = [e for e in evidence if e.get("integrity_status") == "mismatch"]
    analysed = [e for e in evidence if e.get("analyses")]
    reviewed = [r for _, r in intel if (r.get("analyst_review") or {}).get("verification_status") in {"analyst_verified", "disputed"}]
    assessed = [h for h in hypotheses if int(h.get("confidence") or 0) > 0 and (h.get("confidence_justification") or "").strip()]
    rel_counts = Counter(r.get("relation_type") for _, r in relationships)
    intel_counts = Counter(r.get("status") for _, r in intel)
    return {
        "totals": {
            "cases": len(cases), "cases_open": sum(1 for c in cases if c.get("status") != "closed"),
            "evidence": len(evidence), "evidence_verified": len(verified), "evidence_mismatch": len(mismatched), "evidence_analysed": len(analysed),
            "entities": len(entities), "relationships": len(relationships), "relationships_confirmed": rel_counts.get("confirmed", 0),
            "relationships_potential": rel_counts.get("potential", 0), "relationships_suspected": rel_counts.get("suspected", 0),
            "intel_records": len(intel), "intel_completed": intel_counts.get("completed", 0), "intel_partial": intel_counts.get("partial", 0), "intel_failed": intel_counts.get("failed", 0),
            "intel_reviewed": len(reviewed), "timeline_events": len(events), "hypotheses": len(hypotheses),
            "questions_open": sum(1 for _, q in questions if q.get("status") == "open"),
            "questions_resolved": sum(1 for _, q in questions if q.get("status") == "resolved"),
            "objectives_total": len(objectives), "objectives_achieved": sum(1 for o in objectives if o.get("status") == "achieved"),
        },
        "progress": {
            "objectives_percent": _pct(sum(1 for o in objectives if o.get("status") == "achieved"), len(objectives)),
            "evidence_integrity_percent": _pct(len(verified), len(evidence)),
            "evidence_analysis_percent": _pct(len(analysed), len(evidence)),
            "osint_review_percent": _pct(len(reviewed), len(intel)),
            "hypotheses_assessed_percent": _pct(len(assessed), len(hypotheses)),
        },
        "evidence_by_classification": dict(Counter(e.get("classification") or "other" for e in evidence).most_common()),
        "intelligence": intel, "relationships": relationships, "entities": entities, "questions": questions,
    }


def get_dashboard(ws: Workspace, case_id: str | None = None) -> dict[str, Any]:
    all_cases = ws.list_cases(summaries=False)
    summaries = [_summarise_case(c) for c in all_cases]
    summaries.sort(key=lambda c: (c.get("updated_at") or "", c["id"]), reverse=True)
    selected_case = None
    if case_id:
        selected_case = next((c for c in all_cases if c["id"] == case_id), None)
        if selected_case is None:
            raise KeyError(case_id)
    scope_cases = [selected_case] if selected_case else all_cases
    m = _collect_metrics(scope_cases)
    case_titles = {c["id"]: c["title"] for c in all_cases}

    degrees: dict[tuple[str, str], int] = Counter()
    for c, rel in m["relationships"]:
        degrees[(c["id"], rel["source_id"])] += 1
        degrees[(c["id"], rel["target_id"])] += 1
    top_entities = []
    for c, ent in m["entities"]:
        deg = degrees.get((c["id"], ent["id"]), 0)
        top_entities.append({"id": ent["id"], "name": ent["name"], "type": ent["type"], "case_id": c["id"], "case_title": c["title"], "degree": deg, "evidence_count": len(ent.get("evidence_ids", []))})
    top_entities.sort(key=lambda e: (-e["degree"], e["name"]))
    top_entities = top_entities[:10]

    indicators = []
    for c, rec in m["intelligence"]:
        review = rec.get("analyst_review") or {}
        for ind in rec.get("indicators", []):
            indicators.append({
                "type": ind.get("type"), "value": ind.get("value"), "label": ind.get("label"),
                "providers": ind.get("providers", []), "module": rec.get("module"), "target": rec.get("target"),
                "record_id": rec["id"], "case_id": c["id"], "case_title": c["title"], "collected_at": rec.get("collected_at"),
                "record_status": rec.get("status"), "verification_status": review.get("verification_status", "unverified"),
            })
    indicators.sort(key=lambda i: (i.get("collected_at") or "", i.get("value") or ""), reverse=True)
    indicators = indicators[:24]

    discoveries = []
    sources_ev = {c["id"]: {e["id"]: e.get("original_filename") for e in c.get("evidence", [])} for c in scope_cases}
    for c, rel in m["relationships"]:
        names = {e["id"]: e["name"] for e in c.get("entities", [])}
        discoveries.append({
            "id": rel["id"], "case_id": c["id"], "case_title": c["title"], "source_id": rel["source_id"], "target_id": rel["target_id"],
            "source_name": names.get(rel["source_id"], rel["source_id"]), "target_name": names.get(rel["target_id"], rel["target_id"]),
            "label": rel.get("label"), "relation_type": rel.get("relation_type"), "strength": rel.get("strength"), "layer": rel.get("layer"),
            "source_description": rel.get("source_description"), "created_at": rel.get("created_at"),
            "evidence_count": len(rel.get("evidence_ids", [])), "source_intel_id": rel.get("source_intel_id"),
            "promoted_from_fusion": bool(rel.get("source_intel_id")) and str(rel.get("notes", "")).startswith("Promoted from fusion"),
        })
    discoveries.sort(key=lambda d: d.get("created_at") or "", reverse=True)
    discoveries = discoveries[:12]

    recent_findings = []
    for c in scope_cases:
        for f in c.get("manual_findings", []):
            recent_findings.append({
                "id": f["id"], "origin": "analyst", "finding_type": f.get("finding_type"), "category": f.get("finding_type"),
                "title": f.get("title"), "detail": f.get("description"), "confidence": f.get("confidence"),
                "case_id": c["id"], "case_title": c["title"], "created_at": f.get("created_at"),
            })
        fusion = c.get("fusion") or {}
        for f in fusion.get("findings", []):
            if f.get("category") == "missing":
                continue
            recent_findings.append({
                "id": f["id"], "origin": "fusion", "finding_type": "fusion", "category": f.get("category"),
                "title": f.get("title"), "detail": f.get("detail"), "confidence": f.get("confidence"),
                "case_id": c["id"], "case_title": c["title"], "created_at": fusion.get("generated_at"), "promoted": f.get("promoted", False),
            })
    recent_findings.sort(key=lambda f: f.get("created_at") or "", reverse=True)
    recent_findings = recent_findings[:12]

    audit = ws.read_audit().get("operations", [])
    recent_activity = [op for op in reversed(audit) if (not case_id or op.get("case_id") == case_id)][:15]

    return {
        "generated_at": now_iso(), "scope_case_id": case_id, "scope_case_title": case_titles.get(case_id) if case_id else None,
        "cases": summaries, "totals": m["totals"], "progress": m["progress"],
        "evidence_by_classification": m["evidence_by_classification"],
        "top_entities": top_entities, "threat_indicators": indicators, "relationship_discoveries": discoveries,
        "recent_findings": recent_findings, "recent_activity": recent_activity,
        "errors_recent": ws.read_audit().get("errors", [])[-5:][::-1],
    }


def query_audit(ws: Workspace, *, case_id: str | None = None, category: str | None = None, status: str | None = None, q: str | None = None, limit: int = 500, offset: int = 0) -> dict[str, Any]:
    audit = ws.read_audit()
    ops = list(reversed(audit.get("operations", [])))
    if case_id:
        ops = [o for o in ops if o.get("case_id") == case_id]
    if category:
        ops = [o for o in ops if o.get("category") == category]
    if status:
        ops = [o for o in ops if o.get("status") == status]
    if q:
        needle = q.casefold()
        ops = [o for o in ops if needle in (str(o.get("action", "")) + " " + str(o.get("details", "")) + " " + str(o.get("target_id", ""))).casefold()]
    return {"total": len(ops), "operations": ops[offset:offset + limit], "errors": list(reversed(audit.get("errors", [])))[:200]}
