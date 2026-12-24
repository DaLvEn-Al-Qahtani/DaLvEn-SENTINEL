"""GEOINT workspace: coordinate features, GeoJSON exchange and geographic relationship analysis."""
from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from ..audit import log_operation
from ..errors import NotFoundError, ValidationError
from ..schemas import GeoFeatureCreate, GeoFeatureUpdate
from ..storage import Workspace
from ..utils import clean_multiline, clean_text, new_id, now_iso, parse_dt, to_iso, unique_clean

GEO_CATEGORIES = {"evidence", "event", "infrastructure", "ip_geolocation", "other"}


def _known_refs(case: dict[str, Any]) -> tuple[set[str], set[str], set[str]]:
    return (
        {e["id"] for e in case.get("evidence", [])},
        {e["id"] for e in case.get("entities", [])},
        {e["id"] for e in case.get("timeline", [])},
    )


def _validate_refs(case: dict[str, Any], evidence_ids: list[str] | None, entity_ids: list[str] | None, timeline_event_ids: list[str] | None) -> tuple[list[str], list[str], list[str]]:
    known_ev, known_ent, known_tl = _known_refs(case)
    ev = unique_clean(evidence_ids or [], max_len=80, limit=100)
    ent = unique_clean(entity_ids or [], max_len=80, limit=100)
    tl = unique_clean(timeline_event_ids or [], max_len=80, limit=100)
    for label, items, known in (("evidence", ev, known_ev), ("entity", ent, known_ent), ("timeline event", tl, known_tl)):
        unknown = [i for i in items if i not in known]
        if unknown:
            raise ValidationError(f"Unknown {label} reference(s): {', '.join(unknown[:5])}")
    return ev, ent, tl


def _find_feature(case: dict[str, Any], feature_id: str) -> dict[str, Any]:
    for f in case.get("geo_features", []):
        if f["id"] == feature_id:
            return f
    raise NotFoundError(f"Geographic feature {feature_id} not found")


def add_feature(ws: Workspace, case_id: str, payload: GeoFeatureCreate) -> dict[str, Any]:
    created: dict[str, Any] = {}

    def mod(case: dict[str, Any]) -> None:
        ev, ent, tl = _validate_refs(case, payload.evidence_ids, payload.entity_ids, payload.timeline_event_ids)
        feature = {
            "id": new_id("GEO"), "name": payload.name, "latitude": float(payload.latitude), "longitude": float(payload.longitude),
            "category": payload.category, "description": clean_multiline(payload.description, max_len=4000),
            "source": clean_text(payload.source, max_len=300) or "Analyst entry",
            "accuracy_m": payload.accuracy_m, "observed_at": to_iso(payload.observed_at) if payload.observed_at else None,
            "evidence_ids": ev, "entity_ids": ent, "timeline_event_ids": tl,
            "notes": clean_multiline(payload.notes, max_len=4000), "created_at": now_iso(), "updated_at": now_iso(), "created_by": "Local Analyst",
        }
        case.setdefault("geo_features", []).append(feature)
        created.update(feature)

    ws.mutate_case(case_id, mod)
    log_operation(ws, "geoint", "geo.feature_added", case_id=case_id, target_type="geo_feature", target_id=created["id"], details=f"Location added: {created['name']} ({created['latitude']}, {created['longitude']}) [{created['category']}]", metadata={"accuracy_m": created["accuracy_m"], "evidence_ids": created["evidence_ids"]})
    return created


def update_feature(ws: Workspace, case_id: str, feature_id: str, payload: GeoFeatureUpdate) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)

    def mod(case: dict[str, Any]) -> None:
        feature = _find_feature(case, feature_id)
        if any(k in changes and changes[k] is not None for k in ("evidence_ids", "entity_ids", "timeline_event_ids")):
            ev, ent, tl = _validate_refs(
                case,
                changes.get("evidence_ids", feature.get("evidence_ids", [])),
                changes.get("entity_ids", feature.get("entity_ids", [])),
                changes.get("timeline_event_ids", feature.get("timeline_event_ids", [])),
            )
            feature["evidence_ids"], feature["entity_ids"], feature["timeline_event_ids"] = ev, ent, tl
        for key in ("name", "latitude", "longitude", "category", "description", "source", "accuracy_m", "notes"):
            if key in changes:
                if key == "accuracy_m" and changes[key] is None:
                    feature[key] = None
                elif changes[key] is not None:
                    feature[key] = clean_multiline(changes[key], max_len=4000) if key in {"description", "notes"} else changes[key]
        if "observed_at" in changes:
            feature["observed_at"] = to_iso(changes["observed_at"]) if changes["observed_at"] else None
        feature["updated_at"] = now_iso()

    ws.mutate_case(case_id, mod)
    log_operation(ws, "geoint", "geo.feature_updated", case_id=case_id, target_type="geo_feature", target_id=feature_id, details="Geographic feature updated", metadata={"fields": sorted(k for k in changes if changes[k] is not None)})
    return ws.load_case(case_id)


def delete_feature(ws: Workspace, case_id: str, feature_id: str) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        _find_feature(case, feature_id)
        case["geo_features"] = [f for f in case.get("geo_features", []) if f["id"] != feature_id]

    ws.mutate_case(case_id, mod)
    log_operation(ws, "geoint", "geo.feature_deleted", case_id=case_id, target_type="geo_feature", target_id=feature_id, status="warning", details="Geographic feature removed")
    return ws.load_case(case_id)


def _parse_observed(value: Any) -> str | None:
    if value in (None, ""):
        return None
    try:
        return to_iso(parse_dt(value, field_name="observed_at"))
    except ValueError:
        return None


def import_geojson(ws: Workspace, case_id: str, geojson: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(geojson, dict):
        raise ValidationError("GeoJSON payload must be an object")
    gtype = geojson.get("type")
    if gtype == "FeatureCollection":
        features = geojson.get("features")
    elif gtype == "Feature":
        features = [geojson]
    elif gtype == "Point":
        features = [{"type": "Feature", "geometry": geojson, "properties": {}}]
    else:
        raise ValidationError("GeoJSON must be a FeatureCollection, Feature or Point geometry")
    if not isinstance(features, list):
        raise ValidationError("GeoJSON FeatureCollection must contain a 'features' array")
    if len(features) > 500:
        raise ValidationError("GeoJSON import is limited to 500 features per request")
    summary = {"added": 0, "skipped": 0, "warnings": []}

    def mod(case: dict[str, Any]) -> None:
        known_ev, known_ent, known_tl = _known_refs(case)
        for idx, feat in enumerate(features):
            if not isinstance(feat, dict):
                summary["skipped"] += 1
                summary["warnings"].append(f"Feature #{idx + 1}: not an object")
                continue
            geom = feat.get("geometry") or (feat if feat.get("type") == "Point" else None)
            if not isinstance(geom, dict) or geom.get("type") != "Point":
                summary["skipped"] += 1
                summary["warnings"].append(f"Feature #{idx + 1}: only Point geometries are supported")
                continue
            coords = geom.get("coordinates")
            if not isinstance(coords, (list, tuple)) or len(coords) < 2:
                summary["skipped"] += 1
                summary["warnings"].append(f"Feature #{idx + 1}: missing [longitude, latitude] coordinates")
                continue
            try:
                lon, lat = float(coords[0]), float(coords[1])
            except (TypeError, ValueError):
                summary["skipped"] += 1
                summary["warnings"].append(f"Feature #{idx + 1}: non-numeric coordinates")
                continue
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                summary["skipped"] += 1
                summary["warnings"].append(f"Feature #{idx + 1}: coordinates out of range")
                continue
            props = feat.get("properties") if isinstance(feat.get("properties"), dict) else {}
            name = clean_text(str(props.get("name") or props.get("title") or props.get("NAME") or f"Imported feature {idx + 1}"), max_len=200)
            category = str(props.get("category") or "other").lower()
            if category not in GEO_CATEGORIES:
                category = "other"
            accuracy = props.get("accuracy_m")
            try:
                accuracy = float(accuracy) if accuracy is not None and float(accuracy) > 0 and float(accuracy) <= 50_000_000 else None
            except (TypeError, ValueError):
                accuracy = None
            desc = clean_multiline(str(props.get("description") or props.get("notes") or ""), max_len=4000)
            source = clean_text(str(props.get("source") or "GeoJSON import"), max_len=300)
            if not source:
                source = "GeoJSON import"
            def _filter_refs(value: Any, known: set[str]) -> list[str]:
                if not isinstance(value, list):
                    return []
                return [str(x) for x in value if isinstance(x, str) and x in known][:100]
            now = now_iso()
            case.setdefault("geo_features", []).append({
                "id": new_id("GEO"), "name": name, "latitude": lat, "longitude": lon, "category": category,
                "description": desc, "source": source, "accuracy_m": accuracy, "observed_at": _parse_observed(props.get("observed_at")),
                "evidence_ids": _filter_refs(props.get("evidence_ids"), known_ev),
                "entity_ids": _filter_refs(props.get("entity_ids"), known_ent),
                "timeline_event_ids": _filter_refs(props.get("timeline_event_ids"), known_tl),
                "notes": clean_multiline(str(props.get("notes") or ""), max_len=4000) if props.get("notes") != desc else "",
                "created_at": now, "updated_at": now, "created_by": "GeoJSON import",
            })
            summary["added"] += 1

    ws.mutate_case(case_id, mod)
    log_operation(ws, "geoint", "geo.imported", case_id=case_id, target_type="geojson", details=f"GeoJSON import: {summary['added']} feature(s) added, {summary['skipped']} skipped", metadata={"added": summary["added"], "skipped": summary["skipped"]})
    return {"summary": summary, "case": ws.load_case(case_id)}


def export_geojson(case: dict[str, Any]) -> dict[str, Any]:
    features = []
    for f in case.get("geo_features", []):
        features.append({
            "type": "Feature", "id": f["id"],
            "geometry": {"type": "Point", "coordinates": [f["longitude"], f["latitude"]]},
            "properties": {
                "name": f.get("name"), "category": f.get("category"), "description": f.get("description"),
                "source": f.get("source"), "accuracy_m": f.get("accuracy_m"), "observed_at": f.get("observed_at"),
                "evidence_ids": f.get("evidence_ids", []), "entity_ids": f.get("entity_ids", []),
                "timeline_event_ids": f.get("timeline_event_ids", []), "notes": f.get("notes", ""),
                "sentinel_feature_id": f["id"], "created_at": f.get("created_at"),
            },
        })
    payload = {
        "type": "FeatureCollection",
        "name": f"{case['id']} geographic features",
        "sentinel_export": {
            "exported_at": now_iso(), "case_id": case["id"], "crs": "WGS84 (EPSG:4326)",
            "caveat": "Coordinates are analyst-supplied or source-derived. IP geolocation features are approximate infrastructure locations and never a person's actual location.",
        },
        "features": features,
    }
    return payload


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def analyze_geoint(ws: Workspace, case_id: str, proximity_km: float = 5.0) -> dict[str, Any]:
    case = ws.load_case(case_id)
    features = case.get("geo_features", [])
    pairs_proximity: list[dict[str, Any]] = []
    shared_evidence: list[dict[str, Any]] = []
    shared_entity: list[dict[str, Any]] = []
    shared_event: list[dict[str, Any]] = []
    for i in range(len(features)):
        a = features[i]
        for j in range(i + 1, len(features)):
            b = features[j]
            dist = haversine_km(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
            if dist <= proximity_km:
                uncertainty = None
                if a.get("accuracy_m") is not None or b.get("accuracy_m") is not None:
                    uncertainty = f"Reported accuracy radius: {a.get('accuracy_m') or 0} m / {b.get('accuracy_m') or 0} m; true positions may be closer or farther."
                pairs_proximity.append({
                    "a": {"id": a["id"], "name": a["name"], "category": a.get("category")}, "b": {"id": b["id"], "name": b["name"], "category": b.get("category")},
                    "distance_km": round(dist, 3), "uncertainty_note": uncertainty,
                })
            ev = sorted(set(a.get("evidence_ids", [])) & set(b.get("evidence_ids", [])))
            if ev:
                shared_evidence.append({"a": a["id"], "a_name": a["name"], "b": b["id"], "b_name": b["name"], "shared": ev})
            ent = sorted(set(a.get("entity_ids", [])) & set(b.get("entity_ids", [])))
            if ent:
                shared_entity.append({"a": a["id"], "a_name": a["name"], "b": b["id"], "b_name": b["name"], "shared": ent})
            tl = sorted(set(a.get("timeline_event_ids", [])) & set(b.get("timeline_event_ids", [])))
            if tl:
                shared_event.append({"a": a["id"], "a_name": a["name"], "b": b["id"], "b_name": b["name"], "shared": tl})
    pairs_proximity.sort(key=lambda p: p["distance_km"])
    ip_features = [f for f in features if f.get("category") == "ip_geolocation"]
    warnings = [
        "Geographic proximity is a lead, not proof of a relationship between locations, people or events.",
        "Coordinates with no accuracy metadata should be treated as approximate to the precision supplied.",
    ]
    if ip_features:
        warnings.insert(0, f"{len(ip_features)} feature(s) are IP geolocation estimates. IP geolocation can reflect VPNs, proxies, NAT or carrier routing and must never be presented as a person's actual location.")
    result = {
        "generated_at": now_iso(), "proximity_km": proximity_km, "feature_count": len(features),
        "proximity_pairs": pairs_proximity[:200], "shared_evidence_pairs": shared_evidence[:200],
        "shared_entity_pairs": shared_entity[:200], "shared_event_pairs": shared_event[:200],
        "ip_geolocation_feature_ids": [f["id"] for f in ip_features], "warnings": warnings,
        "method": "Haversine great-circle distances on WGS84 coordinates; shared-reference pairs use exact evidence/entity/timeline IDs.",
    }
    log_operation(ws, "geoint", "geo.analyzed", case_id=case_id, target_type="geo_features", details=f"Geographic analysis: {len(pairs_proximity)} proximity pair(s) within {proximity_km} km, {len(shared_evidence)} shared-evidence pair(s), {len(shared_entity)} shared-entity pair(s)", metadata={"proximity_km": proximity_km, "feature_count": len(features)})
    return result
