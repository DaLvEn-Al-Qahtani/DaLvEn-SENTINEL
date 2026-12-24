"""Timeline reconstruction: manual events, editing, deletion guards, correlation, export."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone

from tests.helpers import add_manual_event, create_case, create_entity, error_code, get_case, upload_ok


def _post_event(client, cid, **payload):
    return client.post(f"/api/cases/{cid}/timeline", json=payload)


def test_manual_event_create_defaults_normalisation_and_validation(client, case):
    cid = case["id"]
    ev = upload_ok(client, cid, filename="diary.txt", data=b"timeline evidence", classification="document")
    ent = create_entity(client, cid, "Alice Smith", "person")

    r = _post_event(
        client, cid,
        title="  Meeting at the depot  ",
        description="Line one\nLine two",
        event_time="2024-06-01T12:00:00+02:00",
        event_time_end="2024-06-01T10:30:00Z",
        certainty="approximate",
        source_type="manual",
        source_label="  Analyst notes  ",
        evidence_ids=[ev["id"], ev["id"]],
        entity_ids=[ent["id"], ent["id"]],
        correlation_keys=["  Host-A/ ", "host-a", "User:Bob", "Host-A/"],
        notes="  Follow up tomorrow  ",
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert set(body) == {"case", "event"}
    event = body["event"]
    assert event["id"].startswith("TL-") and len(event["id"]) == 11
    assert event["title"] == "Meeting at the depot"
    assert event["description"] == "Line one\nLine two"
    assert event["event_time"] == "2024-06-01T10:00:00.000Z"
    assert event["event_time_end"] == "2024-06-01T10:30:00.000Z"
    assert event["certainty"] == "approximate"
    assert event["source_type"] == "manual"
    assert event["source_label"] == "Analyst notes"
    assert event["evidence_ids"] == [ev["id"]]
    assert event["entity_ids"] == [ent["id"]]
    assert event["correlation_keys"] == ["host-a", "user:bob"]
    assert event["notes"] == "Follow up tomorrow"
    assert event["origin"] == "manual"
    assert event["origin_ref"] is None and event["dedupe_key"] is None
    assert event["collection_at"].endswith("Z") and event["created_at"].endswith("Z")
    assert event["created_by"] == "Local Analyst"
    assert "updated_at" not in event
    assert body["case"]["timeline"][-1] == event
    assert get_case(client, cid)["timeline"][-1] == event
    ops = client.get("/api/audit", params={"case_id": cid, "q": "timeline.event_added"}).json()
    assert ops["total"] == 1
    op = ops["operations"][0]
    assert op["category"] == "timeline" and op["status"] == "success"
    assert op["target_type"] == "timeline_event" and op["target_id"] == event["id"]
    assert op["metadata"] == {"source_type": "manual", "evidence_ids": [ev["id"]]}

    # Defaults for a minimal event.
    minimal = add_manual_event(client, cid, title="Minimal", event_time="2024-06-01T00:00:00Z")
    assert minimal.status_code == 201, minimal.text
    me = minimal.json()["event"]
    assert me["description"] == "" and me["event_time_end"] is None
    assert me["certainty"] == "exact" and me["source_type"] == "manual"
    assert me["source_label"] == "Analyst entry" and me["evidence_ids"] == [] and me["entity_ids"] == []
    assert me["correlation_keys"] == [] and me["notes"] == ""

    # Schema and service validation errors leave the timeline unchanged.
    before = len(get_case(client, cid)["timeline"])
    cases = [
        ({"title": "Naive time", "event_time": "2024-06-01T10:00:00"}, "validation_error", "timezone"),
        ({"title": "Bad time", "event_time": "not-a-date"}, "validation_error", None),
        ({"title": "Missing time"}, "validation_error", None),
        ({"title": "", "event_time": "2024-06-01T10:00:00Z"}, "validation_error", None),
        ({"title": "Bad end", "event_time": "2024-06-01T10:00:00Z", "event_time_end": "2024-06-01T09:59:59Z"}, "validation_error", None),
        ({"title": "Bad end tz", "event_time": "2024-06-01T10:00:00Z", "event_time_end": "2024-06-01T10:05:00"}, "validation_error", None),
        ({"title": "Bad certainty", "event_time": "2024-06-01T10:00:00Z", "certainty": "wobbly"}, "validation_error", None),
        ({"title": "Bad source", "event_time": "2024-06-01T10:00:00Z", "source_type": "rumour"}, "validation_error", None),
        ({"title": "Unknown ev", "event_time": "2024-06-01T10:00:00Z", "evidence_ids": ["EV-NOPE"]}, "validation_error", "Unknown evidence reference"),
        ({"title": "Unknown ent", "event_time": "2024-06-01T10:00:00Z", "entity_ids": ["ENT-NOPE", "ENT-ALSO"]}, "validation_error", "Unknown entity reference"),
        ({"title": "Extra field", "event_time": "2024-06-01T10:00:00Z", "bogus": 1}, "validation_error", None),
    ]
    for payload, code, needle in cases:
        resp = _post_event(client, cid, **payload)
        assert resp.status_code == 422, (payload, resp.status_code, resp.text)
        assert resp.json()["error"]["code"] == code, (payload, resp.text)
        if needle:
            assert needle in resp.json()["detail"], (payload, resp.json()["detail"])

    # Whitespace-only titles are rejected by schema validation.
    blank = _post_event(client, cid, title="   ", event_time="2024-06-01T10:00:00Z")
    assert blank.status_code == 422
    assert blank.json()["error"]["code"] == "validation_error"
    assert "at least 1 character" in blank.json()["detail"].lower()
    assert len(get_case(client, cid)["timeline"]) == before
    assert client.post("/api/cases/CASE-2026-9999/timeline", json={"title": "X", "event_time": "2024-06-01T10:00:00Z"}).status_code == 404


def test_patch_event_updates_and_rejects_bad_timestamps(client, case):
    cid = case["id"]
    ev = upload_ok(client, cid, filename="patch-ev.txt", data=b"timeline patch evidence", classification="document")
    ent = create_entity(client, cid, "Bob Jones", "person")
    created = add_manual_event(
        client, cid, title="Initial title", event_time="2024-07-01T08:00:00Z",
        event_time_end="2024-07-01T09:00:00Z", description="Initial", certainty="uncertain",
    ).json()["event"]
    eid = created["id"]

    r = client.patch(f"/api/cases/{cid}/timeline/{eid}", json={
        "title": "  Revised title  ",
        "description": "Revised\nmultiline",
        "event_time": "2024-07-01T10:00:00+02:00",
        "event_time_end": "2024-07-01T08:45:00Z",
        "certainty": "exact",
        "source_type": "public",
        "source_label": "News report",
        "evidence_ids": [ev["id"], "EV-NOPE"] if False else [ev["id"]],
        "entity_ids": [ent["id"]],
        "correlation_keys": ["Alpha/", "ALPHA"],
        "notes": "  edited note ",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    event = next(e for e in body["timeline"] if e["id"] == eid)
    assert event["title"] == "Revised title"
    assert event["description"] == "Revised\nmultiline"
    assert event["event_time"] == "2024-07-01T08:00:00.000Z"
    assert event["event_time_end"] == "2024-07-01T08:45:00.000Z"
    assert event["certainty"] == "exact" and event["source_type"] == "public"
    assert event["source_label"] == "News report"
    assert event["evidence_ids"] == [ev["id"]] and event["entity_ids"] == [ent["id"]]
    assert event["correlation_keys"] == ["alpha"]
    assert event["notes"] == "edited note"
    assert event["created_at"] == created["created_at"]
    assert event["updated_at"].endswith("Z") and event["edited_by"] == "Local Analyst"
    ops = client.get("/api/audit", params={"case_id": cid, "q": "timeline.event_updated"}).json()
    assert ops["total"] == 1 and ops["operations"][0]["target_id"] == eid
    assert "title" in ops["operations"][0]["details"]

    # A naive event_time in a PATCH must be a clean 422, never a 500.
    naive = client.patch(f"/api/cases/{cid}/timeline/{eid}", json={"event_time": "2024-07-01T12:00:00"})
    assert naive.status_code == 422, naive.text
    assert naive.json()["error"]["code"] == "validation_error"
    # Naive event_time_end must also be a clean 422.
    naive_end = client.patch(f"/api/cases/{cid}/timeline/{eid}", json={"event_time_end": "2024-07-01T12:00:00"})
    assert naive_end.status_code == 422 and naive_end.json()["error"]["code"] == "validation_error"
    # Garbage timestamp and end before start are 422.
    assert client.patch(f"/api/cases/{cid}/timeline/{eid}", json={"event_time": "not-a-date"}).status_code == 422
    before_start = client.patch(f"/api/cases/{cid}/timeline/{eid}", json={"event_time_end": "2024-07-01T07:00:00Z"})
    assert before_start.status_code == 422 and before_start.json()["error"]["code"] == "validation_error"
    # Failed patches did not alter the event.
    unchanged = next(e for e in get_case(client, cid)["timeline"] if e["id"] == eid)
    assert unchanged["event_time"] == "2024-07-01T08:00:00.000Z"
    assert unchanged["event_time_end"] == "2024-07-01T08:45:00.000Z"
    assert unchanged["updated_at"] == event["updated_at"]

    # Other validation errors.
    for patch in (
        {"evidence_ids": ["EV-NOPE"]},
        {"entity_ids": ["ENT-NOPE"]},
        {"title": "   "},
        {"title": ""},
        {"certainty": "maybe"},
        {"source_type": "rumour"},
        {"unknown": True},
    ):
        bad = client.patch(f"/api/cases/{cid}/timeline/{eid}", json=patch)
        assert bad.status_code == 422, (patch, bad.status_code, bad.text)
        assert bad.json()["error"]["code"] == "validation_error"
    missing = client.patch(f"/api/cases/{cid}/timeline/TL-NOPE", json={"title": "Ghost"})
    assert missing.status_code == 404 and error_code(missing) == "not_found"

    # Clearing event_time_end and correlation_keys via PATCH.
    cleared = client.patch(f"/api/cases/{cid}/timeline/{eid}", json={"event_time_end": None, "correlation_keys": []})
    assert cleared.status_code == 200, cleared.text
    cleared_event = next(e for e in cleared.json()["timeline"] if e["id"] == eid)
    assert cleared_event["event_time_end"] is None
    assert cleared_event["correlation_keys"] == []
    # Empty PATCH is a no-op aside from the edit stamp.
    noop = client.patch(f"/api/cases/{cid}/timeline/{eid}", json={})
    assert noop.status_code == 200
    assert next(e for e in noop.json()["timeline"] if e["id"] == eid)["title"] == "Revised title"


def test_delete_manual_only_and_unknown(client, case):
    cid = case["id"]
    ev = upload_ok(client, cid, filename="del.txt", data=b"delete guard evidence", classification="document")
    auto_event = next(e for e in get_case(client, cid)["timeline"] if e["origin"] == "evidence")
    blocked = client.delete(f"/api/cases/{cid}/timeline/{auto_event['id']}")
    assert blocked.status_code == 422, blocked.text
    assert blocked.json()["error"]["code"] == "validation_error"
    assert "Only analyst-created timeline events can be deleted" in blocked.json()["detail"]
    assert any(e["id"] == auto_event["id"] for e in get_case(client, cid)["timeline"])

    manual = add_manual_event(client, cid, title="To be deleted", event_time="2024-08-01T00:00:00Z").json()["event"]
    ok = client.delete(f"/api/cases/{cid}/timeline/{manual['id']}")
    assert ok.status_code == 200, ok.text
    after = ok.json()
    assert after["id"] == cid and "event" not in after
    assert all(e["id"] != manual["id"] for e in after["timeline"])
    assert all(e["id"] == auto_event["id"] for e in after["timeline"] if e["origin"] == "evidence")
    assert "timeline_event_ids" in next(e for e in after["evidence"] if e["id"] == ev["id"])
    again = client.delete(f"/api/cases/{cid}/timeline/{manual['id']}")
    assert again.status_code == 404 and error_code(again) == "not_found"
    assert client.delete(f"/api/cases/{cid}/timeline/TL-NOPE").status_code == 404
    assert client.delete("/api/cases/CASE-2026-9999/timeline/TL-NOPE").status_code == 404
    ops = client.get("/api/audit", params={"case_id": cid, "q": "timeline.event_deleted"}).json()
    assert ops["total"] == 1 and ops["operations"][0]["status"] == "warning"


def test_correlate_window_source_filtering_shared_keys_and_caveat(client):
    cid = create_case(client, title="Correlation Case")["id"]
    # Fresh case starts with an empty timeline; correlation returns an empty caveated payload.
    empty = client.post(f"/api/cases/{cid}/timeline/correlate", json={}).json()
    assert empty["clusters"] == [] and empty["window_minutes"] == 15
    assert "does not establish causation" in empty["caveat"]

    events = {}
    for key, spec in {
        "a": {"title": "Manual A", "event_time": "2024-09-01T10:00:00Z", "source_type": "manual", "correlation_keys": ["Host-A/"]},
        "b": {"title": "System B", "event_time": "2024-09-01T10:05:00Z", "source_type": "system_log", "correlation_keys": ["host-a", "User:Bob"]},
        "c": {"title": "Manual C", "event_time": "2024-09-01T10:20:00Z", "source_type": "manual", "correlation_keys": ["HOST-A"]},
        "d": {"title": "Network D far", "event_time": "2024-09-01T11:00:00Z", "source_type": "network", "correlation_keys": ["host-a"]},
        "e": {"title": "Unrelated E", "event_time": "2024-09-01T10:03:00Z", "source_type": "network", "correlation_keys": ["other-key"]},
        "f": {"title": "No keys F", "event_time": "2024-09-01T10:04:00Z", "source_type": "other"},
    }.items():
        r = _post_event(client, cid, **spec)
        assert r.status_code == 201, r.text
        events[key] = r.json()["event"]

    res = client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 15}).json()
    assert res["window_minutes"] == 15 and res["event_count"] == 6
    assert len(res["clusters"]) == 1
    cluster = res["clusters"][0]
    assert cluster["id"].startswith("COR-")
    assert [e["title"] for e in cluster["events"]] == ["Manual A", "System B", "Manual C"]
    assert cluster["event_ids"] == [events["a"]["id"], events["b"]["id"], events["c"]["id"]]
    assert cluster["start"] == "2024-09-01T10:00:00.000Z" and cluster["end"] == "2024-09-01T10:20:00.000Z"
    assert cluster["span_minutes"] == 20.0
    assert cluster["sources"] == ["manual", "system_log"]
    # Only keys present on both sides of an edge count as shared; user:bob appears only on B.
    assert cluster["shared_keys"] == ["host-a"]
    assert "not proof of causation" in cluster["caveat"]
    assert "does not establish causation" in res["caveat"]
    for item in cluster["events"]:
        assert set(item) == {"id", "title", "event_time", "source_type", "source_label", "certainty", "evidence_ids"}

    # A same-source-only pair never clusters while different sources are required.
    solo1 = _post_event(client, cid, title="Manual solo 1", event_time="2024-09-01T12:00:00Z", source_type="manual", correlation_keys=["solo"]).json()["event"]
    solo2 = _post_event(client, cid, title="Manual solo 2", event_time="2024-09-01T12:05:00Z", source_type="manual", correlation_keys=["solo"]).json()["event"]
    kept = client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 15, "require_different_sources": True}).json()
    assert len(kept["clusters"]) == 1
    assert kept["clusters"][0]["shared_keys"] == ["host-a"]
    assert [e["title"] for e in kept["clusters"][0]["events"]] == ["Manual A", "System B", "Manual C"]
    # Allowing same-source edges brings in the solo pair as a second cluster.
    all_sources = client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 15, "require_different_sources": False}).json()
    assert len(all_sources["clusters"]) == 2
    assert all_sources["clusters"][0]["shared_keys"][0] == "host-a"
    assert [e["title"] for e in all_sources["clusters"][0]["events"]] == ["Manual A", "System B", "Manual C"]
    assert all_sources["clusters"][1]["event_ids"] == [solo1["id"], solo2["id"]]
    assert all_sources["clusters"][1]["shared_keys"] == ["solo"]

    # Narrow window: 2 minutes excludes every pair.
    narrow = client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 2}).json()
    assert narrow["clusters"] == []
    # 10 minute window keeps only the A-B pair (B-C is 15 minutes apart; A-C is same-source and 20 apart).
    pair = client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 10}).json()
    assert len(pair["clusters"]) == 1
    assert [e["title"] for e in pair["clusters"][0]["events"]] == ["Manual A", "System B"]
    assert pair["clusters"][0]["shared_keys"] == ["host-a"]

    # Schema validation for correlation parameters.
    assert client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 0}).status_code == 422
    assert client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 10081}).status_code == 422
    assert client.post(f"/api/cases/{cid}/timeline/correlate", json={"require_different_sources": "maybe"}).status_code == 422
    assert client.post(f"/api/cases/{cid}/timeline/correlate", json={"unknown": 1}).status_code == 422


def test_correlate_derived_evidence_and_entity_keys(client):
    cid = create_case(client, title="Derived Keys Case")["id"]
    ev = upload_ok(client, cid, filename="corr.txt", data=b"correlation evidence", classification="document")
    ent = create_entity(client, cid, "Carol Danvers", "person")
    acquisition = next(e for e in get_case(client, cid)["timeline"] if e["origin"] == "evidence")
    assert acquisition["source_type"] == "evidence"
    assert acquisition["evidence_ids"] == [ev["id"]]

    # Two manual events referencing the same evidence and entity but with different source types.
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    e1 = _post_event(client, cid, title="Evidence review", event_time=now, source_type="manual",
                     evidence_ids=[ev["id"]], entity_ids=[ent["id"]],
                     correlation_keys=[ev["sha256"], ev["original_filename"]]).json()["event"]
    e2 = _post_event(client, cid, title="Public mention", event_time=now, source_type="public",
                     entity_ids=[ent["id"]]).json()["event"]
    res = client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 15}).json()
    assert len(res["clusters"]) == 1, res
    cluster = res["clusters"][0]
    ids = set(cluster["event_ids"])
    # Acquisition (evidence) links to evidence review via evidence:{id} and shared SHA/filename keys;
    # evidence review links to public mention via entity:{id}.
    assert {e1["id"], e2["id"], acquisition["id"]} <= ids
    assert f"evidence:{ev['id']}" in cluster["shared_keys"]
    assert f"entity:{ent['id']}" in cluster["shared_keys"]
    assert ev["sha256"].casefold() in cluster["shared_keys"]
    assert "correlation evidence".replace(" ", "") != ""  # sanity
    # Event without any key remains isolated and never appears in a cluster.
    lone = _post_event(client, cid, title="Lone event", event_time=now, source_type="other").json()["event"]
    res2 = client.post(f"/api/cases/{cid}/timeline/correlate", json={"window_minutes": 15}).json()
    assert all(lone["id"] not in c["event_ids"] for c in res2["clusters"])


def test_timeline_list_and_export_json_csv_and_bad_format(client, case):
    cid = case["id"]
    ev = upload_ok(client, cid, filename="export.txt", data=b"export evidence", classification="document")
    ent = create_entity(client, cid, "Dan Reed", "person")
    late = _post_event(client, cid, title="Later, event", event_time="2023-02-01T10:00:00Z", source_type="network",
                       evidence_ids=[ev["id"]], entity_ids=[ent["id"]], correlation_keys=["Key1"],
                       description='Has "quotes", comma').json()["event"]
    early = _post_event(client, cid, title="Earlier event", event_time="2023-01-01T10:00:00Z", certainty="uncertain",
                        event_time_end="2023-01-01T11:00:00Z").json()["event"]

    listing = client.get(f"/api/cases/{cid}/timeline").json()
    assert listing["total"] == len(listing["events"])
    times = [e["event_time"] for e in listing["events"]]
    assert times == sorted(times)
    order = [e["id"] for e in listing["events"]]
    assert listing["events"][0]["id"] == early["id"]
    assert order.index(early["id"]) < order.index(late["id"])

    # JSON export.
    jr = client.get(f"/api/cases/{cid}/timeline/export")
    assert jr.status_code == 200
    assert jr.headers["content-type"].startswith("application/json")
    assert jr.headers["content-disposition"] == f'attachment; filename="{cid}_timeline.json"'
    exported = jr.json()
    assert set(exported) == {"exported_at", "legend", "events"}
    assert exported["exported_at"].endswith("Z")
    assert set(exported["legend"]["certainty"]) == {"exact", "approximate", "uncertain"}
    assert [e["id"] for e in exported["events"]] == [e["id"] for e in listing["events"]]
    assert exported["events"] == listing["events"]
    explicit = client.get(f"/api/cases/{cid}/timeline/export", params={"format": "json"}).json()
    assert explicit["events"] == listing["events"]

    # CSV export.
    cr = client.get(f"/api/cases/{cid}/timeline/export", params={"format": "csv"})
    assert cr.status_code == 200
    assert cr.headers["content-type"].startswith("text/csv")
    assert cr.headers["content-disposition"] == f'attachment; filename="{cid}_timeline.csv"'
    rows = list(csv.reader(io.StringIO(cr.text)))
    assert rows[0] == [
        "id", "event_time", "event_time_end", "certainty", "collection_at", "source_type",
        "source_label", "title", "description", "evidence_ids", "entity_ids", "correlation_keys",
    ]
    data_rows = rows[1:]
    assert [row[0] for row in data_rows] == [e["id"] for e in listing["events"]]
    early_row = next(r for r in data_rows if r[0] == early["id"])
    late_row = next(r for r in data_rows if r[0] == late["id"])
    assert early_row[1] == "2023-01-01T10:00:00.000Z" and early_row[2] == "2023-01-01T11:00:00.000Z"
    assert early_row[3] == "uncertain" and early_row[9] == "" and early_row[11] == "[]"
    assert late_row[7] == "Later, event" and late_row[8] == 'Has "quotes", comma'
    assert late_row[9] == ev["id"] and late_row[10] == ent["id"]
    assert json.loads(late_row[11]) == ["key1"]

    # Bad format / unknown case.
    bad = client.get(f"/api/cases/{cid}/timeline/export", params={"format": "xml"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
    assert client.get("/api/cases/CASE-2026-9999/timeline").status_code == 404
    assert client.get("/api/cases/CASE-2026-9999/timeline/export").status_code == 404


def test_timeline_import_unknown_run_and_limit_validation(client, case):
    cid = case["id"]
    missing = client.post(f"/api/cases/{cid}/forensics/runs/RUN-NOPE/timeline", json={"limit": 10})
    assert missing.status_code == 404 and error_code(missing) == "not_found"
    # limit schema range 1..500.
    for limit in (0, 501):
        bad = client.post(f"/api/cases/{cid}/forensics/runs/RUN-NOPE/timeline", json={"limit": limit})
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
    bad_type = client.post(f"/api/cases/{cid}/forensics/runs/RUN-NOPE/timeline", json={"limit": "many"})
    assert bad_type.status_code == 422
    assert client.post("/api/cases/CASE-2026-9999/forensics/runs/RUN-NOPE/timeline", json={"limit": 10}).status_code == 404
