"""Timeline reconstruction service."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ..errors import NotFoundError, ValidationError
from ..utils import clean_multiline, clean_text, dt_to_iso_optional, new_id, now_iso, parse_dt, to_iso, unique_clean


def normalize_key(key: str) -> str:
    return clean_text(key, max_len=300).casefold().rstrip("/")


def normalize_keys(keys: list[str] | None) -> list[str]:
    return unique_clean([normalize_key(k) for k in (keys or [])], max_len=300, limit=50)


def add_event(
    case: dict[str, Any],
    *,
    title: str,
    event_time: str | datetime,
    description: str = "",
    event_time_end: str | datetime | None = None,
    certainty: str = "exact",
    source_type: str = "manual",
    source_label: str = "Analyst entry",
    evidence_ids: list[str] | None = None,
    entity_ids: list[str] | None = None,
    correlation_keys: list[str] | None = None,
    notes: str = "",
    origin: str = "manual",
    origin_ref: str | None = None,
    dedupe_key: str | None = None,
    collection_at: str | None = None,
) -> dict[str, Any] | None:
    if dedupe_key:
        for existing in case.get("timeline", []):
            if existing.get("dedupe_key") == dedupe_key:
                return None
    if certainty not in {"exact", "approximate", "uncertain"}:
        raise ValidationError("certainty must be exact, approximate or uncertain")
    start = parse_dt(event_time, field_name="event_time")
    end_iso = dt_to_iso_optional(event_time_end, "event_time_end") if event_time_end is not None else None
    if end_iso and parse_dt(end_iso) < start:
        raise ValidationError("event_time_end cannot be earlier than event_time")
    known_evidence = {e["id"] for e in case.get("evidence", [])}
    known_entities = {e["id"] for e in case.get("entities", [])}
    event = {
        "id": new_id("TL"),
        "title": clean_text(title, max_len=240),
        "description": clean_multiline(description, max_len=8000),
        "event_time": to_iso(start),
        "event_time_end": end_iso,
        "certainty": certainty,
        "source_type": source_type,
        "source_label": clean_text(source_label, max_len=200) or "Unattributed source",
        "evidence_ids": [i for i in unique_clean(evidence_ids or [], max_len=80, limit=100) if i in known_evidence],
        "entity_ids": [i for i in unique_clean(entity_ids or [], max_len=80, limit=100) if i in known_entities],
        "correlation_keys": normalize_keys(correlation_keys),
        "notes": clean_multiline(notes, max_len=4000),
        "origin": origin,
        "origin_ref": origin_ref,
        "dedupe_key": dedupe_key,
        "collection_at": collection_at or now_iso(),
        "created_at": now_iso(),
        "created_by": "Local Analyst",
    }
    if not event["title"]:
        raise ValidationError("Timeline event title cannot be empty")
    case.setdefault("timeline", []).append(event)
    return event


def _sorted_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(events, key=lambda e: (e.get("event_time") or "", e.get("collection_at") or "", e.get("id") or ""))


def correlate(case: dict[str, Any], window_minutes: int = 15, require_different_sources: bool = True) -> dict[str, Any]:
    events = _sorted_events(case.get("timeline", []))
    if len(events) < 2:
        return {"generated_at": now_iso(), "window_minutes": window_minutes, "clusters": [], "caveat": "Temporal correlation does not establish causation."}

    parsed = [(e, parse_dt(e["event_time"])) for e in events]
    window = timedelta(minutes=window_minutes)

    def key_set(event: dict[str, Any]) -> set[str]:
        keys = set(event.get("correlation_keys") or [])
        keys |= {f"evidence:{i}" for i in event.get("evidence_ids") or []}
        keys |= {f"entity:{i}" for i in event.get("entity_ids") or []}
        keys.discard("")
        return keys

    keys_by_event = {e["id"]: key_set(e) for e in events}
    parent = {e["id"]: e["id"] for e in events}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    edges: list[tuple[str, str, list[str]]] = []
    for i in range(len(parsed)):
        e1, t1 = parsed[i]
        k1 = keys_by_event[e1["id"]]
        if not k1:
            continue
        for j in range(i + 1, len(parsed)):
            e2, t2 = parsed[j]
            if t2 - t1 > window:
                break  # events are sorted by event_time
            if require_different_sources and e1.get("source_type") == e2.get("source_type"):
                continue
            shared = sorted((k1 & keys_by_event[e2["id"]]))
            if shared:
                union(e1["id"], e2["id"])
                edges.append((e1["id"], e2["id"], shared))

    groups: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        groups.setdefault(find(event["id"]), []).append(event)

    clusters: list[dict[str, Any]] = []
    for root, members in groups.items():
        if len(members) < 2:
            continue
        ids = {m["id"] for m in members}
        relevant = [edge for edge in edges if edge[0] in ids and edge[1] in ids]
        if not relevant:
            continue
        shared_keys: dict[str, int] = {}
        for _, _, shared in relevant:
            for key in shared:
                shared_keys[key] = shared_keys.get(key, 0) + 1
        first = parse_dt(members[0]["event_time"])
        last = parse_dt(members[-1]["event_time"])
        clusters.append({
            "id": new_id("COR"),
            "event_ids": [m["id"] for m in members],
            "events": [
                {
                    "id": m["id"], "title": m["title"], "event_time": m["event_time"],
                    "source_type": m.get("source_type"), "source_label": m.get("source_label"),
                    "certainty": m.get("certainty"), "evidence_ids": m.get("evidence_ids", []),
                }
                for m in members
            ],
            "shared_keys": sorted(shared_keys, key=lambda k: (-shared_keys[k], k)),
            "sources": sorted({str(m.get("source_type")) for m in members}),
            "start": members[0]["event_time"],
            "end": members[-1]["event_time"],
            "span_minutes": round((last - first).total_seconds() / 60.0, 2),
            "caveat": "Co-occurrence in time and shared indicators are investigative leads, not proof of causation.",
        })
    clusters.sort(key=lambda c: c["start"])
    return {
        "generated_at": now_iso(),
        "window_minutes": window_minutes,
        "event_count": len(events),
        "clusters": clusters,
        "caveat": "Temporal correlation does not establish causation. Verify each cluster against source evidence.",
    }


def build_export(events: list[dict[str, Any]], fmt: str = "json") -> tuple[str, str, str]:
    """Return (content, media_type, filename)."""
    if fmt == "csv":
        import csv
        import io
        import json

        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "event_time", "event_time_end", "certainty", "collection_at", "source_type", "source_label", "title", "description", "evidence_ids", "entity_ids", "correlation_keys"])
        for e in _sorted_events(events):
            writer.writerow([
                e.get("id"), e.get("event_time"), e.get("event_time_end") or "", e.get("certainty"),
                e.get("collection_at"), e.get("source_type"), e.get("source_label"), e.get("title"),
                e.get("description"), ";".join(e.get("evidence_ids") or []), ";".join(e.get("entity_ids") or []),
                json.dumps(e.get("correlation_keys") or []),
            ])
        return buffer.getvalue(), "text/csv; charset=utf-8", "timeline.csv"
    import json

    payload = {
        "exported_at": now_iso(),
        "legend": {"event_time": "When the event is assessed to have occurred", "collection_at": "When the record was collected or registered in SENTINEL", "certainty": ["exact", "approximate", "uncertain"]},
        "events": _sorted_events(events),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2), "application/json", "timeline.json"


def find_event(case: dict[str, Any], event_id: str) -> dict[str, Any]:
    for event in case.get("timeline", []):
        if event["id"] == event_id:
            return event
    raise NotFoundError(f"Timeline event {event_id} not found")


def add_manual_event(ws, case_id: str, payload) -> dict[str, Any]:
    """Create an analyst-authored event and return the case."""
    from ..audit import log_operation

    def mod(case: dict[str, Any]) -> None:
        known_ev = {e["id"] for e in case.get("evidence", [])}
        known_ent = {e["id"] for e in case.get("entities", [])}
        missing_ev = [i for i in payload.evidence_ids if i not in known_ev]
        if missing_ev:
            raise ValidationError(f"Unknown evidence reference(s): {', '.join(missing_ev[:5])}")
        missing_ent = [i for i in payload.entity_ids if i not in known_ent]
        if missing_ent:
            raise ValidationError(f"Unknown entity reference(s): {', '.join(missing_ent[:5])}")
        event = add_event(
            case, title=payload.title, description=payload.description, event_time=payload.event_time,
            event_time_end=payload.event_time_end, certainty=payload.certainty, source_type=payload.source_type,
            source_label=payload.source_label, evidence_ids=payload.evidence_ids, entity_ids=payload.entity_ids,
            correlation_keys=payload.correlation_keys, notes=payload.notes, origin="manual",
        )
        if event is None:  # pragma: no cover - add_event only dedupes when dedupe_key is supplied
            raise ValidationError("Event could not be created")

    case, _ = ws.mutate_case(case_id, mod)
    event = case["timeline"][-1]
    log_operation(ws, "timeline", "timeline.event_added", case_id=case_id, target_type="timeline_event", target_id=event["id"], details=f"Manual timeline event: {event['title']} @ {event['event_time']} ({event['certainty']})", metadata={"source_type": event["source_type"], "evidence_ids": event["evidence_ids"]})
    return case


def update_event(ws, case_id: str, event_id: str, payload) -> dict[str, Any]:
    from ..audit import log_operation

    changes = payload.model_dump(exclude_unset=True)

    def mod(case: dict[str, Any]) -> None:
        event = find_event(case, event_id)
        try:
            start = parse_dt(changes["event_time"], field_name="event_time") if changes.get("event_time") is not None else parse_dt(event["event_time"])
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        if "event_time" in changes and changes["event_time"] is not None and changes["event_time"].tzinfo is None:
            raise ValidationError("event_time must include a timezone offset")
        if "event_time_end" in changes:
            if changes["event_time_end"] is not None and changes["event_time_end"].tzinfo is None:
                raise ValidationError("event_time_end must include a timezone offset")
            try:
                end_iso = dt_to_iso_optional(changes["event_time_end"], "event_time_end") if changes["event_time_end"] is not None else None
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
        else:
            end_iso = event.get("event_time_end")
        if end_iso and parse_dt(end_iso) < start:
            raise ValidationError("event_time_end cannot be earlier than event_time")
        if "evidence_ids" in changes and changes["evidence_ids"] is not None:
            known_ev = {e["id"] for e in case.get("evidence", [])}
            unknown = [i for i in changes["evidence_ids"] if i not in known_ev]
            if unknown:
                raise ValidationError(f"Unknown evidence reference(s): {', '.join(unknown[:5])}")
            event["evidence_ids"] = unique_clean(changes["evidence_ids"], max_len=80, limit=100)
        if "entity_ids" in changes and changes["entity_ids"] is not None:
            known_ent = {e["id"] for e in case.get("entities", [])}
            unknown = [i for i in changes["entity_ids"] if i not in known_ent]
            if unknown:
                raise ValidationError(f"Unknown entity reference(s): {', '.join(unknown[:5])}")
            event["entity_ids"] = unique_clean(changes["entity_ids"], max_len=80, limit=100)
        if "certainty" in changes and changes["certainty"] is not None:
            event["certainty"] = changes["certainty"]
        if "source_type" in changes and changes["source_type"] is not None:
            event["source_type"] = changes["source_type"]
        for key in ("title", "source_label"):
            if changes.get(key) is not None:
                cleaned = clean_text(changes[key], max_len=240 if key == "title" else 200)
                if not cleaned:
                    raise ValidationError(f"{key} cannot be empty")
                event[key] = cleaned
        for key, limit in (("description", 8000), ("notes", 4000)):
            if changes.get(key) is not None:
                event[key] = clean_multiline(changes[key], max_len=limit)
        if "correlation_keys" in changes:
            event["correlation_keys"] = normalize_keys(changes["correlation_keys"] or [])
        event["event_time"] = to_iso(start)
        event["event_time_end"] = end_iso
        event["updated_at"] = now_iso()
        event["edited_by"] = "Local Analyst"

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "timeline", "timeline.event_updated", case_id=case_id, target_type="timeline_event", target_id=event_id, details=f"Timeline event updated: {', '.join(sorted(k for k, v in changes.items() if v is not None))}")
    return case


def delete_event(ws, case_id: str, event_id: str) -> dict[str, Any]:
    from ..audit import log_operation

    def mod(case: dict[str, Any]) -> None:
        event = find_event(case, event_id)
        if event.get("origin") != "manual":
            raise ValidationError("Only analyst-created timeline events can be deleted. Evidence-, OSINT- and forensics-derived events are retained for traceability.")
        case["timeline"] = [e for e in case.get("timeline", []) if e["id"] != event_id]
        for ev in case.get("evidence", []):
            if event_id in ev.get("timeline_event_ids", []):
                ev["timeline_event_ids"] = [i for i in ev["timeline_event_ids"] if i != event_id]

    ws.mutate_case(case_id, mod)
    log_operation(ws, "timeline", "timeline.event_deleted", case_id=case_id, target_type="timeline_event", target_id=event_id, status="warning", details="Manual timeline event deleted")
    return ws.load_case(case_id)


def import_from_run(ws, case_id: str, run_id: str, limit: int = 100) -> dict[str, Any]:
    """Explicitly import parsed forensic records (system events or network flows) into the timeline."""
    from ..audit import log_operation
    from ..utils import extract_indicators

    limit = max(1, min(int(limit), 500))
    case = ws.load_case(case_id)
    run = next((r for r in case.get("forensics_runs", []) if r["id"] == run_id), None)
    if run is None:
        raise NotFoundError(f"Forensics run {run_id} not found")
    ev = next((e for e in case.get("evidence", []) if e["id"] == run["evidence_id"]), None)
    filename = ev["original_filename"] if ev else run["evidence_id"]
    result = run.get("result") or {}
    added = 0
    skipped = 0
    added_ids: list[str] = []

    def mod(case_obj: dict[str, Any]) -> None:
        nonlocal added, skipped
        if run["kind"] == "system":
            events = result.get("events") or []
            for idx, item in enumerate(events):
                if added >= limit:
                    break
                if not item.get("timestamp"):
                    skipped += 1
                    continue
                message = item.get("message") or ""
                title_text = clean_text(message, max_len=110) or f"{item.get('provider') or 'System'} event {item.get('event_id') or 'unknown'}"
                data_blob = item.get("data")
                keys = [k["value"] for k in extract_indicators(message, data_blob, item.get("extra") or {})][:20]
                certainty = item.get("timestamp_certainty") if item.get("timestamp_certainty") in {"exact", "approximate", "uncertain"} else "uncertain"
                event = add_event(
                    case_obj,
                    title=title_text,
                    description=f"Source: {item.get('provider') or 'unknown provider'} · Event ID {item.get('event_id') or 'n/a'} · Computer {item.get('computer') or 'n/a'}. {message}",
                    event_time=item["timestamp"], certainty=certainty, source_type="system_log",
                    source_label=f"{item.get('provider') or result.get('log_format') or 'System log'} · {filename}"[:200],
                    evidence_ids=[run["evidence_id"]], correlation_keys=keys,
                    notes="Imported from parsed system log evidence. Timestamp certainty reflects timezone information in the source record.",
                    origin="forensics", origin_ref=run_id, dedupe_key=f"run:{run_id}:event:{idx}", collection_at=run["created_at"],
                )
                if event:
                    added += 1
                    added_ids.append(event["id"])
                else:
                    skipped += 1
        elif run["kind"] == "network":
            conversations = result.get("conversations") or []
            for idx, flow in enumerate(conversations):
                if added >= limit:
                    break
                start = flow.get("first_seen")
                if not start:
                    skipped += 1
                    continue
                src = f"{flow.get('src')}:{flow.get('src_port')}" if flow.get("src_port") is not None else str(flow.get("src"))
                dst = f"{flow.get('dst')}:{flow.get('dst_port')}" if flow.get("dst_port") is not None else str(flow.get("dst"))
                proto = flow.get("app_protocol") or flow.get("protocol") or "IP"
                keys = [str(flow.get("src")), str(flow.get("dst"))]
                if flow.get("src_port") is not None:
                    keys.append(str(flow.get("src_port")))
                if flow.get("dst_port") is not None:
                    keys.append(str(flow.get("dst_port")))
                event = add_event(
                    case_obj,
                    title=f"Network flow: {src} → {dst} ({proto})"[:240],
                    description=f"{flow.get('packets', 0)} packet(s), {flow.get('bytes', 0)} byte(s), transport {flow.get('protocol')}. Conversation observed in PCAP evidence {run['evidence_id']}.",
                    event_time=start, event_time_end=flow.get("last_seen") if flow.get("last_seen") and flow.get("last_seen") != start else None,
                    certainty="exact", source_type="network", source_label=f"PCAP conversation · {filename}"[:200],
                    evidence_ids=[run["evidence_id"]], correlation_keys=keys,
                    notes="Imported from parsed network flow. Packet timestamps are exact to the capture clock; clock accuracy of the capturing host is not independently verified.",
                    origin="forensics", origin_ref=run_id, dedupe_key=f"run:{run_id}:flow:{idx}", collection_at=run["created_at"],
                )
                if event:
                    added += 1
                    added_ids.append(event["id"])
                else:
                    skipped += 1
        else:
            raise ValidationError("Only system-log and network-forensics runs can be imported into the timeline. File timestamps are added automatically during analysis.")

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "timeline", "timeline.forensics_imported", case_id=case_id, target_type="forensics_run", target_id=run_id, details=f"Imported {added} event(s) from {run['kind']} run into timeline ({skipped} skipped)", metadata={"added": added, "skipped": skipped, "limit": limit})
    return {"added": added, "skipped": skipped, "event_ids": added_ids, "run_id": run_id, "case": case}
