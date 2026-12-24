"""Health, system info, dashboard aggregation and audit trail endpoints."""
from __future__ import annotations

import hashlib
import json

from tests.helpers import create_case, create_entity, error_code, upload_ok


def test_health_and_system_info(client, data_dir):
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["app"] == "DaLvEn SENTINEL"
    assert body["version"]
    assert body["case_count"] == 0
    assert body["time"].endswith("Z")
    # security headers set by middleware
    assert health.headers.get("x-content-type-options") == "nosniff"
    assert health.headers.get("x-frame-options") == "SAMEORIGIN"
    assert health.headers.get("referrer-policy") == "no-referrer"

    info = client.get("/api/system/info")
    assert info.status_code == 200
    data = info.json()
    assert data["app"] == "DaLvEn SENTINEL"
    assert set(data["platform"]) >= {"system", "release", "python"}
    caps = data["capabilities"]
    for key in ("ffmpeg", "ffprobe", "scapy", "pillow", "dnspython", "pdf_font", "arabic_pdf_font", "osint_enabled", "live_windows_events"):
        assert key in caps
    assert caps["scapy"] is True and caps["pillow"] is True and caps["dnspython"] is True
    assert caps["osint_enabled"] is True
    for key in ("max_upload_mb", "osint_timeout_s", "max_pcap_packets", "max_events_per_analysis"):
        assert key in data["limits"]
    workspace = data["workspace"]
    assert workspace["data_dir"] == str(data_dir)
    assert workspace["cases"] == 0
    assert workspace["evidence_items"] == 0
    assert workspace["storage_bytes"] >= 0
    assert workspace["disk_total_bytes"] > 0
    assert workspace["audit_operations"] >= 1  # boot entry recorded
    assert "no SQL" in data["storage_engine"]


def test_dashboard_totals_and_progress_from_actual_data(client, case):
    cid = case["id"]
    empty = client.get("/api/dashboard").json()
    assert empty["totals"]["cases"] == 1
    assert empty["totals"]["cases_open"] == 1
    assert empty["totals"]["evidence"] == 0
    assert empty["totals"]["entities"] == 0
    assert empty["progress"]["objectives_percent"] == 0
    assert empty["progress"]["evidence_integrity_percent"] == 0

    # Add objectives; achieve one of three.
    client.post(f"/api/cases/{cid}/objectives", json={"text": "Second objective"})
    obj1 = client.post(f"/api/cases/{cid}/objectives", json={"text": "First objective"}).json()["objectives"][0]
    client.patch(f"/api/cases/{cid}/objectives/{obj1['id']}", json={"status": "achieved"})

    # Evidence: two items, one tampered + verified -> mismatch.
    ev1_bytes = b"dashboard evidence one"
    ev2_bytes = b"dashboard evidence two"
    ev1 = upload_ok(client, cid, filename="one.txt", data=ev1_bytes, classification="document")
    ev2 = upload_ok(client, cid, filename="two.txt", data=ev2_bytes, classification="document")
    original = client.app.state.ctx.workspace.evidence_dir / cid / ev1["id"] / "original" / ev1["filename"]
    original.chmod(0o666)
    with open(original, "ab") as handle:
        handle.write(b"TAMPER")
    verify = client.post(f"/api/cases/{cid}/evidence/{ev1['id']}/verify").json()["result"]
    assert verify["match"] is False

    # analyse one evidence item (file analysis)
    run = client.post(f"/api/cases/{cid}/evidence/{ev2['id']}/analyze", json={"kind": "file"})
    assert run.status_code == 200 and run.json()["status"] == "completed"

    # Entities + relationship
    a = create_entity(client, cid, "Alice Example", "person", layers=["Social"])
    b = create_entity(client, cid, "Acme Corp", "organization", layers=["Social"])
    rel = client.post(f"/api/cases/{cid}/relationships", json={
        "source_id": a["id"], "target_id": b["id"], "label": "employed by",
        "relation_type": "confirmed", "source_description": "Employment record found in document",
        "evidence_ids": [ev2["id"]],
    })
    assert rel.status_code == 201

    # Manual finding + hypothesis + question
    finding = client.post(f"/api/cases/{cid}/findings", json={"title": "Timeline gap", "description": "No logs between 02:00 and 04:00", "finding_type": "observation", "confidence": 70})
    assert finding.status_code == 201
    hyp = client.post(f"/api/cases/{cid}/hypotheses", json={"title": "Logs were rotated", "confidence": 55, "confidence_justification": "Rotation schedule matches gap"}).json()["hypothesis"]
    unassessed = client.post(f"/api/cases/{cid}/hypotheses", json={"title": "Unassessed idea", "confidence": 0}).json()["hypothesis"]
    client.post(f"/api/cases/{cid}/questions", json={"text": "Where are the rotated logs?"})

    dash = client.get("/api/dashboard").json()
    totals = dash["totals"]
    assert totals["cases"] == 1 and totals["cases_open"] == 1
    assert totals["evidence"] == 2
    assert totals["evidence_verified"] == 1
    assert totals["evidence_mismatch"] == 1
    assert totals["evidence_analysed"] == 1
    assert totals["entities"] == 2
    assert totals["relationships"] == 1
    assert totals["relationships_confirmed"] == 1
    assert totals["relationships_potential"] == 0
    assert totals["timeline_events"] == 3  # two evidence-acquisition events + one file-mtime event from analysis
    assert totals["hypotheses"] == 2
    assert totals["questions_open"] == 1
    assert totals["questions_resolved"] == 0
    assert totals["objectives_total"] == 2
    assert totals["objectives_achieved"] == 1

    progress = dash["progress"]
    assert progress["objectives_percent"] == 50  # 1/2
    assert progress["evidence_integrity_percent"] == 50  # 1/2 verified
    assert progress["evidence_analysis_percent"] == 50  # 1/2 analysed
    assert progress["hypotheses_assessed_percent"] == 50  # 1/2 with confidence + justification

    assert dash["evidence_by_classification"] == {"document": 2}
    top_names = [e["name"] for e in dash["top_entities"]]
    assert top_names == ["Acme Corp", "Alice Example"]  # both degree 1, sorted by name
    assert dash["top_entities"][0]["degree"] == 1
    assert any(d["label"] == "employed by" and d["source_name"] == "Alice Example" and d["target_name"] == "Acme Corp" for d in dash["relationship_discoveries"])
    assert any(f["title"] == "Timeline gap" and f["origin"] == "analyst" for f in dash["recent_findings"])
    assert dash["recent_activity"]
    assert dash["scope_case_id"] is None

    # case-scoped dashboard
    scoped = client.get("/api/dashboard", params={"case_id": cid}).json()
    assert scoped["scope_case_id"] == cid
    assert scoped["scope_case_title"] == case["title"]
    assert scoped["totals"]["evidence"] == 2

    # second case with no data does not leak into scoped numbers
    other = create_case(client, title="Other case", status="closed")
    scoped_other = client.get("/api/dashboard", params={"case_id": other["id"]}).json()
    assert scoped_other["totals"]["evidence"] == 0
    assert scoped_other["totals"]["cases"] == 1
    assert scoped_other["totals"]["cases_open"] == 0
    all_dash = client.get("/api/dashboard").json()
    assert all_dash["totals"]["cases"] == 2
    assert all_dash["totals"]["cases_open"] == 1
    assert all_dash["totals"]["evidence"] == 2

    # unknown case scope -> 404 JSON
    missing = client.get("/api/dashboard", params={"case_id": "CASE-2026-9999"})
    assert missing.status_code == 404
    assert error_code(missing) == "not_found"


def test_audit_entries_and_filters(client, case):
    cid = case["id"]
    client.post(f"/api/cases/{cid}/notes", json={"text": "Audit me"})
    upload_ok(client, cid, filename="audit.txt", data=b"audit payload", classification="document")

    # all operations for this case (newest first)
    r = client.get("/api/audit", params={"case_id": cid})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] >= 3
    actions = [op["action"] for op in body["operations"]]
    assert "case.created" in actions
    assert "note.added" in actions
    assert "evidence.registered" in actions
    assert actions[0] == "evidence.registered"  # newest first
    for op in body["operations"]:
        assert op["case_id"] == cid
        assert op["timestamp"].endswith("Z")
        assert op["id"].startswith("AUD-")

    # category filter
    only_case = client.get("/api/audit", params={"case_id": cid, "category": "case"}).json()
    assert only_case["total"] >= 2
    assert {op["category"] for op in only_case["operations"]} == {"case"}

    # free-text filter
    q = client.get("/api/audit", params={"case_id": cid, "q": "evidence.registered"}).json()
    assert q["total"] == 1
    assert q["operations"][0]["action"] == "evidence.registered"

    # status filter: everything so far succeeded
    ok_ops = client.get("/api/audit", params={"case_id": cid, "status": "success"}).json()
    assert ok_ops["total"] == body["total"]
    none_ops = client.get("/api/audit", params={"case_id": cid, "status": "failure"}).json()
    assert none_ops["total"] == 0

    # pagination
    page = client.get("/api/audit", params={"case_id": cid, "limit": 1, "offset": 1}).json()
    assert page["total"] == body["total"]
    assert len(page["operations"]) == 1
    assert page["operations"][0]["id"] == body["operations"][1]["id"]

    # invalid limit -> 422 validation error
    bad = client.get("/api/audit", params={"limit": 0})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"

    # unknown case filter -> 404
    missing = client.get("/api/audit", params={"case_id": "CASE-2026-9999"})
    assert missing.status_code == 404
    assert error_code(missing) == "not_found"

    # export (all + case scoped)
    export = client.get("/api/audit/export", params={"case_id": cid})
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("application/json")
    assert "attachment" in export.headers["content-disposition"]
    exported = export.json()
    assert exported["case_id"] == cid
    assert exported["operation_count"] == body["total"]
    assert len(exported["operations"]) == body["total"]
    assert exported["errors"] == []
    assert exported["app"] == "DaLvEn SENTINEL"

    full_export = client.get("/api/audit/export")
    assert full_export.status_code == 200
    assert full_export.json()["case_id"] is None
    assert full_export.json()["operation_count"] >= exported["operation_count"]


def test_failed_operations_are_audited_with_failure_status(client, case):
    cid = case["id"]
    ev = upload_ok(client, cid, filename="tamper.txt", data=b"original content", classification="document")
    original = client.app.state.ctx.workspace.evidence_dir / cid / ev["id"] / "original" / ev["filename"]
    original.chmod(0o666)
    with open(original, "ab") as handle:
        handle.write(b"!")
    result = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/verify").json()["result"]
    assert result["match"] is False
    failures = client.get("/api/audit", params={"case_id": cid, "status": "failure"}).json()
    assert failures["total"] == 1
    op = failures["operations"][0]
    assert op["action"] == "evidence.verified"
    assert op["target_id"] == ev["id"]
    assert "MISMATCH" in op["details"]
