"""Case management, notes, objectives, questions and error contracts."""
from __future__ import annotations

from datetime import datetime, timezone

from tests.helpers import create_case, error_code, get_case


def test_case_crud_and_status_transitions(client):
    case = create_case(client, title="Operation Alpha", description="First line\nSecond line", priority="high", objectives=["Identify suspect", "identify suspect", "Map network"])
    cid = case["id"]
    year = datetime.now(timezone.utc).year
    assert cid == f"CASE-{year}-0001"
    assert case["status"] == "open"
    assert case["priority"] == "high"
    assert case["closed_at"] is None
    # objectives are de-duplicated case-insensitively
    assert [o["text"] for o in case["objectives"]] == ["Identify suspect", "Map network"]
    assert all(o["status"] == "open" for o in case["objectives"])
    assert "General" in case["layers"]

    # list returns summaries with counts
    listing = client.get("/api/cases").json()
    assert listing["total"] == 1
    summary = listing["cases"][0]
    assert summary["id"] == cid
    assert summary["counts"]["objectives_total"] == 2
    assert summary["counts"]["objectives_achieved"] == 0
    assert summary["counts"]["evidence"] == 0
    assert "evidence" not in summary  # summaries do not embed full evidence lists

    # get + summary endpoint
    fetched = get_case(client, cid)
    assert fetched["title"] == "Operation Alpha"
    s = client.get(f"/api/cases/{cid}/summary").json()
    assert s["id"] == cid and s["counts"]["notes"] == 0

    # patch metadata
    patched = client.patch(f"/api/cases/{cid}", json={"title": "Operation Beta", "priority": "critical", "description": "Updated"})
    assert patched.status_code == 200
    body = patched.json()
    assert body["title"] == "Operation Beta"
    assert body["priority"] == "critical"
    assert body["description"] == "Updated"
    assert body["closed_at"] is None

    # status transitions: active -> on_hold -> closed sets closed_at -> reopened clears it
    active = client.patch(f"/api/cases/{cid}", json={"status": "active"}).json()
    assert active["status"] == "active" and active["closed_at"] is None
    hold = client.patch(f"/api/cases/{cid}", json={"status": "on_hold"}).json()
    assert hold["status"] == "on_hold" and hold["closed_at"] is None

    closed = client.patch(f"/api/cases/{cid}", json={"status": "closed", "closure_summary": "Wrapped up"}).json()
    assert closed["status"] == "closed"
    assert closed["closed_at"] is not None
    closed_at = closed["closed_at"]
    assert closed["closure_summary"] == "Wrapped up"
    # closing again does not change closed_at
    closed_again = client.patch(f"/api/cases/{cid}", json={"status": "closed"}).json()
    assert closed_again["closed_at"] == closed_at
    # reopening clears closed_at
    reopened = client.patch(f"/api/cases/{cid}", json={"status": "active"}).json()
    assert reopened["status"] == "active" and reopened["closed_at"] is None

    # empty patch is a no-op returning the case
    noop = client.patch(f"/api/cases/{cid}", json={})
    assert noop.status_code == 200 and noop.json()["title"] == "Operation Beta"

    # unknown field rejected by strict schema
    bad = client.patch(f"/api/cases/{cid}", json={"unknown_field": 1})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    assert bad.json()["error"]["fields"]


def test_creating_case_with_closed_status_sets_closed_at(client):
    case = create_case(client, status="closed")
    assert case["status"] == "closed"
    assert case["closed_at"] is not None


def test_case_id_sequence_increments(client):
    ids = [create_case(client, title=f"Case {i}")["id"] for i in range(3)]
    year = datetime.now(timezone.utc).year
    assert ids == [f"CASE-{year}-0001", f"CASE-{year}-0002", f"CASE-{year}-0003"]


def test_case_id_never_reuses_existing_file(client, data_dir):
    first = create_case(client, title="First case")["id"]
    # Simulate a stale/missing meta counter while the case document still exists.
    meta_path = data_dir / "meta.json"
    meta = meta_path.read_text(encoding="utf-8").replace('"case_counter": 1', '"case_counter": 0')
    assert '"case_counter": 0' in meta
    meta_path.write_text(meta, encoding="utf-8")
    second = create_case(client, title="Second case")["id"]
    assert second != first
    assert second.endswith("-0002")


def test_notes_add_and_delete(client, case):
    cid = case["id"]
    r = client.post(f"/api/cases/{cid}/notes", json={"text": "  Analyst note about suspect  ", "author": "A. Tester"})
    assert r.status_code == 201
    body = r.json()
    assert len(body["notes"]) == 1
    note = body["notes"][0]
    assert note["text"] == "Analyst note about suspect"
    assert note["author"] == "A. Tester"
    assert note["id"].startswith("NOTE-")

    # second note
    r2 = client.post(f"/api/cases/{cid}/notes", json={"text": "Second note"})
    assert r2.status_code == 201
    notes = r2.json()["notes"]
    assert len(notes) == 2 and notes[1]["author"] == "Local Analyst"

    # delete existing
    deleted = client.delete(f"/api/cases/{cid}/notes/{note['id']}")
    assert deleted.status_code == 200
    assert [n["id"] for n in deleted.json()["notes"]] == [notes[1]["id"]]

    # delete missing note -> 404 JSON
    missing = client.delete(f"/api/cases/{cid}/notes/NOTE-NOPE")
    assert missing.status_code == 404
    assert error_code(missing) == "not_found"

    # invalid note payloads
    assert client.post(f"/api/cases/{cid}/notes", json={"text": ""}).status_code == 422
    assert client.post(f"/api/cases/{cid}/notes", json={"text": "   "}).status_code == 422
    assert client.post(f"/api/cases/{cid}/notes", json={}).status_code == 422


def test_objectives_add_and_update(client, case):
    cid = case["id"]
    added = client.post(f"/api/cases/{cid}/objectives", json={"text": "Collect CCTV footage"})
    assert added.status_code == 201
    case_body = added.json()
    objective = case_body["objectives"][-1]
    assert objective["text"] == "Collect CCTV footage" and objective["status"] == "open"

    updated = client.patch(f"/api/cases/{cid}/objectives/{objective['id']}", json={"status": "achieved", "text": "Collect all CCTV footage"})
    assert updated.status_code == 200
    obj = next(o for o in updated.json()["objectives"] if o["id"] == objective["id"])
    assert obj["status"] == "achieved"
    assert obj["text"] == "Collect all CCTV footage"
    assert obj["updated_at"]

    assert client.patch(f"/api/cases/{cid}/objectives/OBJ-NOPE", json={"status": "achieved"}).status_code == 404
    assert client.patch(f"/api/cases/{cid}/objectives/{objective['id']}", json={"status": "bogus"}).status_code == 422
    assert client.post(f"/api/cases/{cid}/objectives", json={"text": "x"}).status_code == 422


def test_questions_add_update_and_hypothesis_link(client, case):
    cid = case["id"]
    created = client.post(f"/api/cases/{cid}/hypotheses", json={"title": "Suspect used shared infrastructure", "confidence": 40, "confidence_justification": "Two domains resolve to the same IP"}).json()["hypothesis"]

    r = client.post(f"/api/cases/{cid}/questions", json={"text": "Who registered the domain?", "hypothesis_id": created["id"]})
    assert r.status_code == 201
    question = r.json()["questions"][-1]
    assert question["status"] == "open" and question["hypothesis_id"] == created["id"]
    assert question["resolved_at"] is None

    # linking to a non-existent hypothesis is rejected
    bad_link = client.post(f"/api/cases/{cid}/questions", json={"text": "Orphan question?", "hypothesis_id": "HYP-NOPE"})
    assert bad_link.status_code == 422
    assert error_code(bad_link) == "validation_error"

    resolved = client.patch(f"/api/cases/{cid}/questions/{question['id']}", json={"status": "resolved", "resolution": "WHOIS shows a privacy proxy"})
    assert resolved.status_code == 200
    q = resolved.json()["questions"][-1]
    assert q["status"] == "resolved"
    assert q["resolution"] == "WHOIS shows a privacy proxy"
    assert q["resolved_at"] is not None

    # reopening clears resolved_at
    reopened = client.patch(f"/api/cases/{cid}/questions/{question['id']}", json={"status": "open"}).json()
    q2 = reopened["questions"][-1]
    assert q2["status"] == "open" and q2["resolved_at"] is None

    assert client.patch(f"/api/cases/{cid}/questions/Q-NOPE", json={"status": "resolved"}).status_code == 404
    assert client.patch(f"/api/cases/{cid}/questions/{question['id']}", json={"status": "unknown"}).status_code == 422


def test_missing_case_returns_404_json(client):
    for case_id in ("CASE-2026-9999", "not-a-case-id", ".."):
        r = client.get(f"/api/cases/{case_id}")
        assert r.status_code == 404, (case_id, r.status_code, r.text)
        body = r.json()
        assert body["error"]["code"] == "not_found"
        assert isinstance(body["detail"], str) and body["detail"]

    # Mutating endpoints on a missing or malformed case id must also be clean 404s (not 500).
    writes = [
        ("patch", "/api/cases/CASE-2026-9999", {"json": {"title": "Nope"}}),
        ("patch", "/api/cases/CASE-2026-9999", {"json": {"status": "closed"}}),
        ("patch", "/api/cases/not-a-case-id", {"json": {"title": "Nope"}}),
        ("post", "/api/cases/CASE-2026-9999/notes", {"json": {"text": "note"}}),
        ("post", "/api/cases/not-a-case-id/notes", {"json": {"text": "note"}}),
        ("delete", "/api/cases/not-a-case-id/notes/NOTE-1", {}),
        ("post", "/api/cases/not-a-case-id/objectives", {"json": {"text": "Objective"}}),
        ("patch", "/api/cases/not-a-case-id/objectives/OBJ-1", {"json": {"status": "achieved"}}),
        ("post", "/api/cases/not-a-case-id/questions", {"json": {"text": "Question?"}}),
        ("patch", "/api/cases/not-a-case-id/questions/Q-1", {"json": {"status": "resolved"}}),
        ("get", "/api/cases/not-a-case-id/evidence", {}),
        ("get", "/api/cases/not-a-case-id/manifest", {}),
        ("get", "/api/cases/not-a-case-id/summary", {}),
        ("post", "/api/cases/not-a-case-id/timeline", {"json": {"title": "e", "event_time": "2026-01-01T00:00:00Z"}}),
        ("post", "/api/cases/not-a-case-id/findings", {"json": {"title": "Finding", "description": "Description"}}),
        ("post", "/api/cases/not-a-case-id/hypotheses", {"json": {"title": "Hypothesis"}}),
        ("post", "/api/cases/not-a-case-id/entities", {"json": {"type": "person", "name": "Xavier"}}),
        ("post", "/api/cases/not-a-case-id/geo/features", {"json": {"name": "Place", "latitude": 1, "longitude": 2}}),
        ("post", "/api/cases/not-a-case-id/geoint/features", {"json": {"name": "Place", "latitude": 1, "longitude": 2}}),
        ("get", "/api/cases/not-a-case-id/fusion", {}),
        ("post", "/api/cases/not-a-case-id/fusion/run", {"json": {}}),
        ("put", "/api/cases/not-a-case-id/reports/draft", {"json": {"executive_summary": "x"}}),
        ("get", "/api/cases/not-a-case-id/reports/preview", {}),
        ("get", "/api/cases/not-a-case-id/geoint", {}),
        ("get", "/api/cases/not-a-case-id/osint", {}),
    ]
    for method, url, kwargs in writes:
        r = getattr(client, method)(url, **kwargs)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        body = r.json()
        assert body["error"]["code"] == "not_found", (method, url, body)
        assert isinstance(body["detail"], str) and body["detail"]


def test_validation_errors_return_422_with_fields(client):
    # Missing required field
    r = client.post("/api/cases", json={"description": "no title"})
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "validation_error"
    fields = body["error"]["fields"]
    assert isinstance(fields, list) and fields
    assert fields[0]["field"] == "title"
    assert isinstance(fields[0]["message"], str) and fields[0]["message"]
    assert body["error"]["message"] == body["detail"]

    # Invalid enum + out-of-range values reported together
    r2 = client.post("/api/cases", json={"title": "X", "priority": "urgent"})
    assert r2.status_code == 422
    b2 = r2.json()
    assert b2["error"]["code"] == "validation_error"
    fields2 = {f["field"]: f["message"] for f in b2["error"]["fields"]}
    assert "title" in fields2 and "priority" in fields2

    # Malformed JSON body
    r3 = client.post("/api/cases", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r3.status_code == 422
    assert r3.json()["error"]["code"] == "validation_error"
    assert r3.json()["error"]["fields"]

    # Unknown API endpoint returns JSON 404
    r4 = client.get("/api/does-not-exist")
    assert r4.status_code == 404
    assert r4.json()["error"]["code"] == "not_found"
    assert "/api/does-not-exist" in r4.json()["detail"]
