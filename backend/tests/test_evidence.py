"""Evidence vault: acquisition, hashes, read-only preservation, custody, verification, manifest."""
from __future__ import annotations

import hashlib
import json
import os
import stat

from app.services import evidence as evidence_service
from tests.helpers import create_entity, error_code, get_case, sha256_bytes, upload_evidence, upload_ok


def _vault_paths(client, case_id: str, ev: dict) -> dict:
    ws = client.app.state.ctx.workspace
    root = ws.evidence_dir / case_id / ev["id"]
    return {
        "root": root,
        "original": root / "original" / ev["filename"],
        "working": root / "working" / ev["filename"],
        "derived": root / "derived",
    }


def _assert_readonly(path):
    assert path.is_file()
    assert (os.stat(path).st_mode & stat.S_IWRITE) == 0, f"{path} should be read-only"


def test_upload_hashes_copies_readonly_and_timeline_event(client, case):
    cid = case["id"]
    payload = b"SENTINEL evidence payload \x00\x01\x02\xff" * 100
    ev = upload_ok(
        client, cid, filename="C:\\fakepath\\photo evidence.bin", data=payload,
        description="Acquired test artifact", source="unit test", acquired_from="Lab workstation",
        acquired_by="Tester", acquired_at="2024-05-01T12:00:00Z", classification="other",
        tags="alpha, beta, alpha", notes="handled with gloves",
    )
    assert ev["id"].startswith("EV-")
    assert ev["case_id"] == cid
    # the client-supplied path is reduced to a safe basename
    assert ev["original_filename"] == "photo evidence.bin"
    assert ev["filename"] == "photo evidence.bin"
    assert ".." not in ev["storage"]["original"]
    assert ev["storage"]["original"] == "original/photo evidence.bin"
    assert ev["size"] == len(payload)
    assert ev["sha256"] == hashlib.sha256(payload).hexdigest() == sha256_bytes(payload)
    assert ev["sha1"] == hashlib.sha1(payload).hexdigest()
    assert ev["md5"] == hashlib.md5(payload).hexdigest()
    assert ev["integrity_status"] == "verified"
    assert ev["acquired_at"] == "2024-05-01T12:00:00.000Z"
    assert ev["registered_at"].endswith("Z")
    assert ev["collected_at"] == ev["registered_at"]
    assert ev["tags"] == ["alpha", "beta"]
    assert ev["description"] == "Acquired test artifact"
    assert ev["duplicate_of"] == []
    assert ev["filesystem_timestamps"]["modified"].endswith("Z")
    assert ev["classification"] == "other"

    paths = _vault_paths(client, cid, ev)
    assert paths["original"].read_bytes() == payload
    assert paths["working"].read_bytes() == payload
    assert paths["derived"].is_dir()
    _assert_readonly(paths["original"])
    _assert_readonly(paths["working"])

    # working copy hash equals original hash
    assert evidence_service.sha256_file(paths["working"]) == ev["sha256"]

    # custody + access log
    assert len(ev["custody"]) == 1
    assert ev["custody"][0]["action"] == "acquired_and_preserved"
    assert ev["custody"][0]["sha256"] == ev["sha256"]
    assert ev["custody"][0]["actor"] == "Tester"
    assert ev["access_log"][0]["action"] == "registered"

    # an evidence-acquisition timeline event was created automatically
    case_body = get_case(client, cid)
    assert len(case_body["timeline"]) == 1
    tl = case_body["timeline"][0]
    assert tl["origin"] == "evidence" and tl["origin_ref"] == ev["id"]
    assert tl["certainty"] == "exact" and tl["source_type"] == "evidence"
    assert tl["evidence_ids"] == [ev["id"]]
    assert tl["event_time"] == "2024-05-01T12:00:00.000Z"
    assert ev["id"].lower() in tl["correlation_keys"]
    assert ev["sha256"] in tl["correlation_keys"]
    assert ev["timeline_event_ids"] == [tl["id"]]
    assert "photo evidence.bin" in tl["title"]

    # list + get
    listing = client.get(f"/api/cases/{cid}/evidence").json()
    assert listing["total"] == 1 and listing["evidence"][0]["id"] == ev["id"]
    got = client.get(f"/api/cases/{cid}/evidence/{ev['id']}").json()
    assert got["sha256"] == ev["sha256"]


def test_duplicate_detection(client, case):
    cid = case["id"]
    data = b"identical duplicate bytes"
    first = upload_ok(client, cid, filename="a.txt", data=data, classification="document")
    second = upload_ok(client, cid, filename="b.txt", data=data, classification="document")
    third = upload_ok(client, cid, filename="c.txt", data=b"different bytes", classification="document")
    assert first["duplicate_of"] == []
    assert second["duplicate_of"] == [first["id"]]
    assert third["duplicate_of"] == []
    # Both duplicates remain separate vault items with separate storage directories.
    assert first["id"] != second["id"]
    assert _vault_paths(client, cid, first)["original"].is_file()
    assert _vault_paths(client, cid, second)["original"].is_file()
    # Registered audit metadata records duplicate_of
    ops = client.get("/api/audit", params={"case_id": cid, "category": "evidence"}).json()["operations"]
    dup_op = next(o for o in ops if o["target_id"] == second["id"])
    assert dup_op["metadata"]["duplicate_of"] == [first["id"]]


def test_download_returns_exact_bytes_and_logs_access(client, case):
    cid = case["id"]
    data = bytes(range(256)) * 50
    ev = upload_ok(client, cid, filename="binary sample.BIN", data=data, classification="other")

    r = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/download")
    assert r.status_code == 200
    assert r.content == data
    assert "attachment" in r.headers["content-disposition"]
    assert "binary sample.BIN" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-store"

    inline = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/download", params={"inline": "true"})
    assert inline.status_code == 200 and inline.content == data
    assert inline.headers["content-disposition"].startswith("inline")

    custody = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/custody").json()
    actions = [a["action"] for a in custody["access_log"]]
    assert "registered" in actions
    assert "original_downloaded" in actions
    assert "original_previewed" in actions
    assert custody["sha256"] == ev["sha256"]
    assert custody["integrity_status"] == "verified"
    # downloads are audited
    op_actions = [o["action"] for o in client.get("/api/audit", params={"case_id": cid, "category": "evidence"}).json()["operations"]]
    assert "evidence.original_downloaded" in op_actions
    assert "evidence.original_previewed" in op_actions


def test_derived_artifact_traversal_and_unregistered_are_rejected(client, case):
    cid = case["id"]
    ev = upload_ok(client, cid, filename="secret.txt", data=b"TOP SECRET ORIGINAL", classification="document")
    paths = _vault_paths(client, cid, ev)

    # A file that exists under derived/ but is not registered in the evidence record -> 404.
    (paths["derived"] / "extra.txt").write_bytes(b"unregistered derived artifact")
    r = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/derived/extra.txt")
    assert r.status_code == 404
    assert error_code(r) == "not_found"
    assert b"unregistered" not in r.content

    # Path traversal attempts out of derived/ must be rejected and never leak the original.
    traversal_attempts = [
        f"..%2F..%2Foriginal%2F{ev['filename']}",
        f"..%5C..%5Coriginal%5C{ev['filename']}",
        f"%2e%2e%2f..%2foriginal%2f{ev['filename']}",
    ]
    for attempt in traversal_attempts:
        resp = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/derived/{attempt}")
        assert resp.status_code in {404, 422}, (attempt, resp.status_code, resp.text)
        assert b"TOP SECRET ORIGINAL" not in resp.content
        if resp.status_code == 422:
            assert error_code(resp) == "validation_error"

    # Service-level guarantees.
    try:
        evidence_service.resolve_derived(client.app.state.ctx.workspace, cid, ev["id"], "../original/secret.txt")
        raise AssertionError("traversal should have raised")
    except Exception as exc:  # ValidationError
        assert exc.__class__.__name__ == "ValidationError"

    # Register the derived file, then it becomes downloadable and is logged.
    evidence_service.add_derived_file(client.app.state.ctx.workspace, cid, ev["id"], "derived/extra.txt", "test_artifact", "Unit test derived file")
    ok = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/derived/extra.txt")
    assert ok.status_code == 200
    assert ok.content == b"unregistered derived artifact"
    custody = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/custody").json()
    assert any(a["action"] == "derived_accessed" for a in custody["access_log"])
    assert any(d["path"] == "derived/extra.txt" for d in custody["derived_files"])

    # Missing derived artifact -> 404
    missing = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/derived/nope.txt")
    assert missing.status_code == 404


def test_verify_passes_then_detects_tampering(client, case):
    cid = case["id"]
    data = b"original preserved bytes"
    ev = upload_ok(client, cid, filename="evidence.txt", data=data, classification="document")
    paths = _vault_paths(client, cid, ev)

    ok = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/verify")
    assert ok.status_code == 200
    result = ok.json()["result"]
    assert result["match"] is True
    assert result["expected_sha256"] == result["actual_sha256"] == ev["sha256"]
    assert ok.json()["case"]["evidence"][0]["integrity_status"] == "verified"

    # Tamper with the preserved original (make writable, append bytes).
    paths["original"].chmod(stat.S_IWRITE | stat.S_IREAD)
    with open(paths["original"], "ab") as handle:
        handle.write(b"TAMPERED")
    try:
        tampered = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/verify")
        assert tampered.status_code == 200
        res = tampered.json()["result"]
        assert res["match"] is False
        assert res["expected_sha256"] == ev["sha256"]
        assert res["actual_sha256"] != ev["sha256"]
        assert res["actual_sha256"] == sha256_bytes(data + b"TAMPERED")
        case_body = tampered.json()["case"]
        item = case_body["evidence"][0]
        assert item["integrity_status"] == "mismatch"
        assert item["custody"][-1]["action"] == "integrity_mismatch"
        assert item["custody"][-1]["sha256"] == res["actual_sha256"]
        assert item["access_log"][-1]["action"] == "integrity_verification"
        # failure audit entry recorded
        failures = client.get("/api/audit", params={"case_id": cid, "status": "failure"}).json()
        assert failures["total"] == 1
        assert failures["operations"][0]["action"] == "evidence.verified"
    finally:
        paths["original"].chmod(stat.S_IWRITE | stat.S_IREAD)


def test_verify_all_reports_each_item(client, case):
    cid = case["id"]
    good = upload_ok(client, cid, filename="good.txt", data=b"good bytes", classification="document")
    bad = upload_ok(client, cid, filename="bad.txt", data=b"bad bytes", classification="document")
    bad_original = _vault_paths(client, cid, bad)["original"]
    bad_original.chmod(stat.S_IWRITE | stat.S_IREAD)
    with open(bad_original, "ab") as handle:
        handle.write(b"X")
    try:
        r = client.post(f"/api/cases/{cid}/evidence/verify-all")
        assert r.status_code == 200
        results = {item["evidence_id"]: item for item in r.json()["results"]}
        assert results[good["id"]]["match"] is True
        assert results[bad["id"]]["match"] is False
        statuses = {e["id"]: e["integrity_status"] for e in r.json()["case"]["evidence"]}
        assert statuses == {good["id"]: "verified", bad["id"]: "mismatch"}
    finally:
        bad_original.chmod(stat.S_IWRITE | stat.S_IREAD)


def test_original_missing_gives_analysis_error(client, case):
    cid = case["id"]
    ev = upload_ok(client, cid, filename="gone.txt", data=b"will vanish", classification="document")
    original = _vault_paths(client, cid, ev)["original"]
    original.chmod(stat.S_IWRITE | stat.S_IREAD)
    original.unlink()
    r = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/verify")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "original_missing"
    dl = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/download")
    assert dl.status_code == 422
    assert dl.json()["error"]["code"] == "original_missing"


def test_patch_metadata_and_linked_entities_bidirectional(client, case):
    cid = case["id"]
    alice = create_entity(client, cid, "Alice", "person")
    bob = create_entity(client, cid, "Bob", "person")
    ev = upload_ok(client, cid, filename="link.txt", data=b"linked evidence", classification="document", linked_entity_ids=[alice["id"]], tags=["initial"])

    assert ev["linked_entity_ids"] == [alice["id"]]
    case_body = get_case(client, cid)
    alice_now = next(e for e in case_body["entities"] if e["id"] == alice["id"])
    assert alice_now["evidence_ids"] == [ev["id"]]

    # patch: change description, notes, tags, classification and swap linked entities
    r = client.patch(f"/api/cases/{cid}/evidence/{ev['id']}", json={
        "description": "Updated description", "notes": "Updated note", "tags": ["beta", "beta", "gamma"],
        "classification": "archive", "linked_entity_ids": [bob["id"]],
    })
    assert r.status_code == 200
    updated = next(e for e in r.json()["evidence"] if e["id"] == ev["id"])
    assert updated["description"] == "Updated description"
    assert updated["notes"] == "Updated note"
    assert updated["tags"] == ["beta", "gamma"]
    assert updated["classification"] == "archive"
    assert updated["linked_entity_ids"] == [bob["id"]]
    assert updated.get("updated_at")

    entities = {e["id"]: e for e in r.json()["entities"]}
    assert entities[alice["id"]]["evidence_ids"] == []
    assert entities[bob["id"]]["evidence_ids"] == [ev["id"]]

    # unknown entity reference rejected; no partial update persisted
    bad = client.patch(f"/api/cases/{cid}/evidence/{ev['id']}", json={"description": "should not stick", "linked_entity_ids": ["ENT-NOPE"]})
    assert bad.status_code == 422
    assert error_code(bad) == "validation_error"
    current = client.get(f"/api/cases/{cid}/evidence/{ev['id']}").json()
    assert current["description"] == "Updated description"

    # missing evidence -> 404; invalid classification -> 422
    assert client.patch(f"/api/cases/{cid}/evidence/EV-NOPE", json={"description": "x"}).status_code == 404
    assert client.patch(f"/api/cases/{cid}/evidence/{ev['id']}", json={"classification": "not-a-class"}).status_code == 422

    # creating an entity that references existing evidence keeps both sides in sync
    carol = create_entity(client, cid, "Carol", "person", evidence_ids=[ev["id"]])
    current_case = get_case(client, cid)
    ev_now = next(e for e in current_case["evidence"] if e["id"] == ev["id"])
    assert carol["id"] in ev_now["linked_entity_ids"]
    assert ev["id"] in carol["evidence_ids"]


def test_manifest_sha256_and_download(client, case):
    cid = case["id"]
    ev1 = upload_ok(client, cid, filename="one.txt", data=b"manifest one", classification="document")
    ev2 = upload_ok(client, cid, filename="two.txt", data=b"manifest two", classification="document")

    r = client.get(f"/api/cases/{cid}/manifest")
    assert r.status_code == 200
    manifest = r.json()
    assert manifest["manifest_version"] == 1
    assert manifest["hash_algorithm"] == "SHA-256"
    assert manifest["case"] == {"id": cid, "title": case["title"], "status": case["status"]}
    assert [e["id"] for e in manifest["evidence"]] == [ev1["id"], ev2["id"]]
    assert manifest["evidence"][0]["sha256"] == ev1["sha256"]
    assert manifest["evidence"][0]["custody"] == ev1["custody"]
    assert manifest["evidence"][0]["acquired_by"] == "Local Analyst"

    # Recompute manifest_sha256 exactly as documented: SHA-256 of canonical JSON without the digest field.
    digest = manifest.pop("manifest_sha256")
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert digest == sha256_bytes(canonical.encode("utf-8"))

    dl = client.get(f"/api/cases/{cid}/manifest", params={"download": "true"})
    assert dl.status_code == 200
    assert "attachment" in dl.headers["content-disposition"]
    assert f"{cid}_evidence_manifest.json" in dl.headers["content-disposition"]
    dl_body = dl.json()
    dl_digest = dl_body.pop("manifest_sha256")
    assert dl_digest == sha256_bytes(json.dumps(dl_body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    # manifest generation audited
    ops = client.get("/api/audit", params={"case_id": cid, "q": "manifest.generated"}).json()
    assert ops["total"] >= 2


def test_empty_and_invalid_uploads_rejected(client, case, data_dir):
    cid = case["id"]
    before = client.get(f"/api/cases/{cid}/evidence").json()["total"]

    def vault_entries():
        root = data_dir / "evidence"
        if not root.exists():
            return []
        return [p for p in root.rglob("*") if p.name.startswith("EV-")]

    dirs_before = vault_entries()

    empty = upload_evidence(client, cid, filename="empty.txt", data=b"", classification="document")
    assert empty.status_code == 422
    assert error_code(empty) == "validation_error"
    assert "Empty" in empty.json()["detail"]

    bad_class = upload_evidence(client, cid, filename="x.txt", data=b"abc", classification="bogus")
    assert bad_class.status_code == 422
    assert error_code(bad_class) == "validation_error"

    future = upload_evidence(client, cid, filename="x.txt", data=b"abc", classification="document", acquired_at="2099-01-01T00:00:00Z")
    assert future.status_code == 422
    assert "future" in future.json()["detail"].lower()

    naive = upload_evidence(client, cid, filename="x.txt", data=b"abc", classification="document", acquired_at="2024-01-01T10:00:00")
    assert naive.status_code == 422
    assert "timezone" in naive.json()["detail"].lower()

    bad_time = upload_evidence(client, cid, filename="x.txt", data=b"abc", classification="document", acquired_at="not-a-date")
    assert bad_time.status_code == 422

    unknown_entity = upload_evidence(client, cid, filename="x.txt", data=b"abc", classification="document", linked_entity_ids=["ENT-NOPE"])
    assert unknown_entity.status_code == 422
    assert "Unknown linked entity" in unknown_entity.json()["detail"]

    # Nothing was registered and no partial vault directories are left behind.
    assert client.get(f"/api/cases/{cid}/evidence").json()["total"] == before
    assert vault_entries() == dirs_before == []

    # datetime-local input is accepted and normalised to UTC
    local = upload_evidence(client, cid, filename="local.txt", data=b"local time", classification="document", acquired_at="2024-01-01T10:00")
    assert local.status_code == 201, local.text
    assert local.json()["acquired_at"].endswith("Z")

    # auto classification from extension
    auto = upload_evidence(client, cid, filename="picture.png", data=b"not really a png", classification="auto")
    assert auto.status_code == 201
    assert auto.json()["classification"] == "image"


def test_unknown_evidence_returns_404(client, case):
    cid = case["id"]
    for method, url, kwargs in [
        ("get", f"/api/cases/{cid}/evidence/EV-NOPE", {}),
        ("patch", f"/api/cases/{cid}/evidence/EV-NOPE", {"json": {"notes": "x"}}),
        ("post", f"/api/cases/{cid}/evidence/EV-NOPE/verify", {}),
        ("get", f"/api/cases/{cid}/evidence/EV-NOPE/download", {}),
        ("get", f"/api/cases/{cid}/evidence/EV-NOPE/custody", {}),
        ("get", f"/api/cases/{cid}/evidence/EV-NOPE/derived/x.txt", {}),
        ("post", f"/api/cases/{cid}/evidence/EV-NOPE/analyze", {"json": {"kind": "file"}}),
    ]:
        r = getattr(client, method)(url, **kwargs)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        assert error_code(r) == "not_found"
