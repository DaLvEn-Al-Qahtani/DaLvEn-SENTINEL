"""Link analysis: entities, relationships, layers, potential-match decisions."""
from __future__ import annotations

from app.services import osint
from tests.helpers import create_entity, error_code, get_case, upload_ok


def _entities(client, cid, *names_and_types):
    out = []
    for item in names_and_types:
        name, type_ = item if isinstance(item, tuple) else (item, "person")
        out.append(create_entity(client, cid, name, type_))
    return out


def test_entity_crud_validation_bidirectional_evidence_and_graph(client, case):
    cid = case["id"]
    ev1 = upload_ok(client, cid, filename="one.txt", data=b"entity evidence one", classification="document")
    ev2 = upload_ok(client, cid, filename="two.txt", data=b"entity evidence two", classification="document")

    payload = {
        "type": "person", "name": "  Alice Smith  ",
        "aliases": ["Al", "Al", "Ali", " "],
        "description": "Primary suspect\nLine two",
        "identifiers": [
            {"label": "Email", "value": " Alice@Example.com "},
            {"label": "email", "value": "alice@example.com"},
            {"label": "Phone", "value": "+1 (555) 010-9999"},
        ],
        "attributes": {"dob": "1990-01-01", "nested": {"a": [1, 2]}},
        "layers": ["Social", "Social", "  "],
        "evidence_ids": [ev1["id"], ev1["id"]],
        "notes": "Observed near the depot.",
    }
    r = client.post(f"/api/cases/{cid}/entities", json=payload)
    assert r.status_code == 201, r.text
    body = r.json()
    assert set(body) == {"case", "entity"}
    entity = body["entity"]
    assert entity["id"].startswith("ENT-")
    assert entity["type"] == "person"
    assert entity["name"] == "Alice Smith"
    assert entity["aliases"] == ["Al", "Ali"]
    assert entity["description"] == "Primary suspect\nLine two"
    assert entity["identifiers"] == [
        {"label": "Email", "value": "Alice@Example.com"},
        {"label": "Phone", "value": "+1 (555) 010-9999"},
    ]  # duplicate email identifier collapsed case-insensitively
    assert entity["attributes"] == {"dob": "1990-01-01", "nested": {"a": [1, 2]}}
    assert entity["layers"] == ["Social"]
    assert entity["evidence_ids"] == [ev1["id"]]
    assert entity["source_intel_id"] is None
    assert entity["notes"] == "Observed near the depot."
    assert entity["verified"] is False
    assert entity["created_at"].endswith("Z") and entity["updated_at"] == entity["created_at"]

    case_body = body["case"]
    assert "Social" in case_body["layers"]
    assert {"General", "Communications", "Infrastructure", "Social", "Custody"} <= set(case_body["layers"])
    ev1_now = next(e for e in case_body["evidence"] if e["id"] == ev1["id"])
    assert ev1_now["linked_entity_ids"] == [entity["id"]]
    ev2_now = next(e for e in case_body["evidence"] if e["id"] == ev2["id"])
    assert ev2_now["linked_entity_ids"] == []
    assert get_case(client, cid)["entities"] == [entity]
    ops = client.get("/api/audit", params={"case_id": cid, "q": "entity.created"}).json()
    assert ops["total"] == 1
    assert ops["operations"][0]["target_type"] == "entity" and ops["operations"][0]["target_id"] == entity["id"]
    assert ops["operations"][0]["metadata"] == {"type": "person", "source_intel_id": None}

    # Validation errors.
    bad_type = client.post(f"/api/cases/{cid}/entities", json={"type": "alien", "name": "X"})
    assert bad_type.status_code == 422
    unknown_ev = client.post(f"/api/cases/{cid}/entities", json={"type": "person", "name": "X", "evidence_ids": ["EV-NOPE"]})
    assert unknown_ev.status_code == 422 and unknown_ev.json()["error"]["code"] == "validation_error"
    assert "Unknown evidence reference" in unknown_ev.json()["detail"]
    unknown_intel = client.post(f"/api/cases/{cid}/entities", json={"type": "person", "name": "X", "source_intel_id": "INT-NOPE"})
    assert unknown_intel.status_code == 422 and unknown_intel.json()["error"]["code"] == "validation_error"
    assert client.post(f"/api/cases/{cid}/entities", json={"type": "person", "name": "X", "extra_field": 1}).status_code == 422

    # PATCH entity: fields, layers added to case, and evidence linkage moved from ev1 to ev2.
    patched = client.patch(f"/api/cases/{cid}/entities/{entity['id']}", json={
        "name": "Alice B. Smith",
        "aliases": ["AB"],
        "description": "Updated description",
        "identifiers": [{"label": "Email", "value": "alice@example.com"}],
        "attributes": {"dob": "1991-02-03"},
        "notes": "Updated note",
        "layers": ["Finance", "Finance"],
        "evidence_ids": [ev2["id"]],
    })
    assert patched.status_code == 200, patched.text
    pcase = patched.json()
    ent = next(e for e in pcase["entities"] if e["id"] == entity["id"])
    assert ent["name"] == "Alice B. Smith" and ent["aliases"] == ["AB"]
    assert ent["description"] == "Updated description" and ent["notes"] == "Updated note"
    assert ent["identifiers"] == [{"label": "Email", "value": "alice@example.com"}]
    assert ent["attributes"] == {"dob": "1991-02-03"}
    assert ent["layers"] == ["Finance"]
    assert ent["evidence_ids"] == [ev2["id"]]
    assert ent["updated_at"].endswith("Z")
    assert "Finance" in pcase["layers"]
    ev_by_id = {e["id"]: e for e in pcase["evidence"]}
    assert ev_by_id[ev1["id"]]["linked_entity_ids"] == []
    assert ev_by_id[ev2["id"]]["linked_entity_ids"] == [entity["id"]]
    ops = client.get("/api/audit", params={"case_id": cid, "q": "entity.updated"}).json()
    assert ops["total"] == 1

    # Empty PATCH is allowed; invalid references rejected; unknown entity 404.
    noop = client.patch(f"/api/cases/{cid}/entities/{entity['id']}", json={})
    assert noop.status_code == 200
    bad_ev = client.patch(f"/api/cases/{cid}/entities/{entity['id']}", json={"evidence_ids": ["EV-NOPE"]})
    assert bad_ev.status_code == 422 and bad_ev.json()["error"]["code"] == "validation_error"
    missing = client.patch(f"/api/cases/{cid}/entities/ENT-NOPE", json={"name": "Ghost"})
    assert missing.status_code == 404 and error_code(missing) == "not_found"
    assert client.patch(f"/api/cases/{cid}/entities/{entity['id']}", json={"type": "bogus"}).status_code == 422

    # Graph payload.
    other = create_entity(client, cid, "Acme Corp", "organization")
    graph = client.get(f"/api/cases/{cid}/graph").json()
    assert graph["case_id"] == cid
    assert {n["id"] for n in graph["nodes"]} == {entity["id"], other["id"]}
    assert all(n["degree"] == 0 for n in graph["nodes"])
    assert set(graph["isolated_node_ids"]) == {entity["id"], other["id"]}
    assert graph["edges"] == []
    assert "Finance" in graph["layers"] and "General" in graph["layers"]
    assert graph["potential_matches"] == []
    assert set(graph["legend"]["relation_types"]) == {"confirmed", "potential", "suspected"}
    assert "caveat" in graph["legend"]


def test_relationship_crud_validation_and_layers(client, case):
    cid = case["id"]
    e1, e2, e3 = _entities(client, cid, "Alice", "Bob", "Carol")
    ev = upload_ok(client, cid, filename="rel.txt", data=b"relationship evidence", classification="document")

    payload = {
        "source_id": e1["id"], "target_id": e2["id"], "label": "  employed by  ",
        "relation_type": "confirmed", "strength": 4, "layer": "Employment",
        "source_description": "Signed employment contract found in evidence",
        "evidence_ids": [ev["id"]], "notes": "Verified with HR",
    }
    r = client.post(f"/api/cases/{cid}/relationships", json=payload)
    assert r.status_code == 201, r.text
    body = r.json()
    assert set(body) == {"case", "relationship"}
    rel = body["relationship"]
    assert rel["id"].startswith("REL-")
    assert rel["source_id"] == e1["id"] and rel["target_id"] == e2["id"]
    assert rel["label"] == "employed by" and rel["relation_type"] == "confirmed"
    assert rel["strength"] == 4 and rel["layer"] == "Employment"
    assert rel["source_description"] == "Signed employment contract found in evidence"
    assert rel["evidence_ids"] == [ev["id"]] and rel["notes"] == "Verified with HR"
    assert rel["source_intel_id"] is None
    assert rel["created_at"].endswith("Z") and rel["updated_at"] == rel["created_at"]
    assert "Employment" in body["case"]["layers"]
    ops = client.get("/api/audit", params={"case_id": cid, "q": "relationship.created"}).json()
    assert ops["total"] == 1 and ops["operations"][0]["target_id"] == rel["id"]

    # Schema-level and service-level validation.
    def create(**overrides):
        data = dict(payload)
        data.update(overrides)
        return client.post(f"/api/cases/{cid}/relationships", json=data)

    same = create(target_id=e1["id"])
    assert same.status_code == 422 and same.json()["error"]["code"] == "validation_error"
    assert "different entities" in same.json()["detail"]
    missing_source = create(source_id="ENT-NOPE")
    assert missing_source.status_code == 404 and error_code(missing_source) == "not_found"
    missing_target = create(target_id="ENT-NOPE")
    assert missing_target.status_code == 404
    unknown_ev = create(evidence_ids=["EV-NOPE"])
    assert unknown_ev.status_code == 422 and "Unknown evidence reference" in unknown_ev.json()["detail"]
    unknown_intel = create(source_intel_id="INT-NOPE")
    assert unknown_intel.status_code == 422 and unknown_intel.json()["error"]["code"] == "validation_error"
    assert create(label="") .status_code == 422
    assert create(label="x" * 161).status_code == 422
    assert create(source_description="no").status_code == 422  # min_length 3
    assert create(strength=0).status_code == 422
    assert create(strength=6).status_code == 422
    assert create(relation_type="friends").status_code == 422
    assert create(layer="") .status_code == 422
    assert len(get_case(client, cid)["relationships"]) == 1

    # Update relationship.
    upd = client.patch(f"/api/cases/{cid}/relationships/{rel['id']}", json={
        "label": "formally employed by", "relation_type": "suspected", "strength": 2,
        "layer": "NewLayer", "source_description": "Payroll records suggest employment",
        "evidence_ids": [], "notes": "Needs corroboration",
    })
    assert upd.status_code == 200, upd.text
    ucase = upd.json()
    urel = next(x for x in ucase["relationships"] if x["id"] == rel["id"])
    assert urel["label"] == "formally employed by" and urel["relation_type"] == "suspected"
    assert urel["strength"] == 2 and urel["layer"] == "NewLayer"
    assert urel["source_description"] == "Payroll records suggest employment"
    assert urel["evidence_ids"] == [] and urel["notes"] == "Needs corroboration"
    assert "NewLayer" in ucase["layers"]
    assert client.patch(f"/api/cases/{cid}/relationships/REL-NOPE", json={"label": "x"}).status_code == 404
    assert client.patch(f"/api/cases/{cid}/relationships/{rel['id']}", json={"evidence_ids": ["EV-NOPE"]}).status_code == 422
    assert client.patch(f"/api/cases/{cid}/relationships/{rel['id']}", json={"strength": 9}).status_code == 422
    assert client.patch(f"/api/cases/{cid}/relationships/{rel['id']}", json={"relation_type": "nope"}).status_code == 422
    assert client.patch(f"/api/cases/{cid}/relationships/{rel['id']}", json={"unknown": 1}).status_code == 422

    # Layers endpoint.
    layer = client.post(f"/api/cases/{cid}/layers", json={"name": "  Timeline  "})
    assert layer.status_code == 201, layer.text
    assert "Timeline" in layer.json()["layers"]
    dup = client.post(f"/api/cases/{cid}/layers", json={"name": "Timeline"})
    assert dup.status_code == 422 and dup.json()["error"]["code"] == "validation_error"
    assert "already exists" in dup.json()["detail"]
    assert client.post(f"/api/cases/{cid}/layers", json={"name": ""}).status_code == 422
    assert client.post(f"/api/cases/{cid}/layers", json={"name": "x" * 61}).status_code == 422
    # Fill up to 30 layers; 31st is rejected.
    current = client.get(f"/api/cases/{cid}").json()["layers"]
    assert len(current) <= 30
    for i in range(len(current), 30):
        resp = client.post(f"/api/cases/{cid}/layers", json={"name": f"Layer {i:02d}"})
        assert resp.status_code == 201, resp.text
    at_cap = client.get(f"/api/cases/{cid}").json()["layers"]
    assert len(at_cap) == 30
    over = client.post(f"/api/cases/{cid}/layers", json={"name": "One too many"})
    assert over.status_code == 422 and "more than 30 layers" in over.json()["detail"]

    # Graph payload degrees and isolated nodes.
    rel2 = client.post(f"/api/cases/{cid}/relationships", json={
        "source_id": e2["id"], "target_id": e3["id"], "label": "reports to",
        "relation_type": "potential", "strength": 3, "layer": "General",
        "source_description": "Org chart mentions reporting line",
    }).json()["relationship"]
    graph = client.get(f"/api/cases/{cid}/graph").json()
    degrees = {n["id"]: n["degree"] for n in graph["nodes"]}
    assert degrees == {e1["id"]: 1, e2["id"]: 2, e3["id"]: 1}
    assert graph["isolated_node_ids"] == []
    assert {edge["id"] for edge in graph["edges"]} == {rel["id"], rel2["id"]}
    assert all(edge["source_id"] != edge["target_id"] for edge in graph["edges"])

    # Delete relationship.
    deleted = client.delete(f"/api/cases/{cid}/relationships/{rel['id']}")
    assert deleted.status_code == 200
    assert [x["id"] for x in deleted.json()["relationships"]] == [rel2["id"]]
    assert client.delete(f"/api/cases/{cid}/relationships/{rel['id']}").status_code == 404
    assert client.delete(f"/api/cases/{cid}/relationships/REL-NOPE").status_code == 404
    ops = client.get("/api/audit", params={"case_id": cid, "q": "relationship.deleted"}).json()
    assert ops["total"] == 1 and ops["operations"][0]["status"] == "warning"


def test_potential_matches_basis_decisions_and_no_auto_merge(client, case):
    cid = case["id"]
    alice = create_entity(client, cid, "Alice Smith", "person", identifiers=[{"label": "Email", "value": "alice@example.com"}])
    alice2 = create_entity(client, cid, "  alice   smith ", "person", identifiers=[
        {"label": "email", "value": "ALICE@example.com"},
        {"label": "Phone", "value": "+1 555 0100"},
    ])
    alicia = create_entity(client, cid, "Alicia Smith", "person", identifiers=[{"label": "Phone", "value": "1-555-0100"}])
    bob = create_entity(client, cid, "Bob Jones", "person")
    org = create_entity(client, cid, "Alice Smith", "organization")
    dave = create_entity(client, cid, "Dave Smith", "person")  # similar but below threshold? check below

    matches = client.get(f"/api/cases/{cid}/matches").json()
    assert matches["decisions"] == []
    cands = matches["candidates"]
    by_pair = {frozenset((c["entity_a"]["id"], c["entity_b"]["id"])): c for c in cands}

    # Shared identifier + exact normalised name -> highest score, both bases present.
    pair_12 = by_pair[frozenset((alice["id"], alice2["id"]))]
    assert pair_12["id"].startswith("PM-")
    assert {b["kind"] for b in pair_12["basis"]} == {"shared_identifier", "exact_name"}
    assert pair_12["score"] == 94.0
    assert pair_12["status"] == "unverified" and pair_12["decision"] is None
    assert "Potential match only" in pair_12["caveat"]
    assert pair_12["entity_a"]["type"] == "person" and pair_12["entity_b"]["type"] == "person"

    # Similar names -> similar_name basis, score <= 86.
    pair_alicia = next(c for c in cands if {c["entity_a"]["id"], c["entity_b"]["id"]} == {alice["id"], alicia["id"]})
    assert [b["kind"] for b in pair_alicia["basis"]] == ["similar_name"]
    assert 55.0 <= pair_alicia["score"] <= 86.0
    assert "Name similarity" in pair_alicia["basis"][0]["detail"]
    # Alicia shares a normalised phone identifier with alice2 -> shared_identifier + similar_name.
    pair_alicia2 = next(c for c in cands if {c["entity_a"]["id"], c["entity_b"]["id"]} == {alice2["id"], alicia["id"]})
    assert "shared_identifier" in {b["kind"] for b in pair_alicia2["basis"]}
    assert pair_alicia2["score"] >= 90

    # Dissimilar person, and identical name with a different entity type, are not candidates.
    assert frozenset((alice["id"], bob["id"])) not in by_pair
    assert frozenset((alice["id"], org["id"])) not in by_pair
    assert all(org["id"] not in {c["entity_a"]["id"], c["entity_b"]["id"]} for c in cands if "Alice" in c["entity_a"]["name"] + c["entity_b"]["name"])
    # Dave Smith vs Alice Smith: ratio = 0.8 exactly (below 0.86) and token overlap 0.5 -> not a candidate.
    assert frozenset((alice["id"], dave["id"])) not in by_pair
    # Candidates are sorted by descending score.
    assert [c["score"] for c in cands] == sorted([c["score"] for c in cands], reverse=True)
    # Graph payload embeds the same candidates.
    assert client.get(f"/api/cases/{cid}/graph").json()["potential_matches"] == cands

    # Reject the alice/alice2 candidate with justification.
    rej = client.post(f"/api/cases/{cid}/matches/decide", json={
        "entity_a": alice["id"], "entity_b": alice2["id"], "decision": "rejected",
        "justification": "Different people who recycled an email address",
    })
    assert rej.status_code == 200, rej.text
    rbody = rej.json()
    dec = rbody["decision"]
    assert dec["id"].startswith("PM-") and len(dec["id"]) == 13
    assert dec["id"] == pair_12["id"]
    assert dec["entity_a"] == min(alice["id"], alice2["id"]) and dec["entity_b"] == max(alice["id"], alice2["id"])
    assert dec["decision"] == "rejected"
    assert dec["justification"] == "Different people who recycled an email address"
    assert dec["decided_at"].endswith("Z") and dec["decided_by"] == "Local Analyst"
    assert frozenset((alice["id"], alice2["id"])) not in {
        frozenset((c["entity_a"]["id"], c["entity_b"]["id"])) for c in rbody["candidates"]
    }
    assert rbody["case"]["match_decisions"] == [dec]
    after_rej = client.get(f"/api/cases/{cid}/matches").json()
    assert after_rej["decisions"] == [dec]
    assert frozenset((alice["id"], alice2["id"])) not in {
        frozenset((c["entity_a"]["id"], c["entity_b"]["id"])) for c in after_rej["candidates"]
    }
    ops = client.get("/api/audit", params={"case_id": cid, "q": "match.decided"}).json()
    assert ops["total"] == 1
    assert ops["operations"][0]["status"] == "success"
    assert ops["operations"][0]["target_id"] == dec["id"]
    assert ops["operations"][0]["metadata"]["decision"] == "rejected"

    # Re-deciding the same pair replaces the prior decision (still one row, same id).
    ver = client.post(f"/api/cases/{cid}/matches/decide", json={
        "entity_a": alice2["id"], "entity_b": alice["id"], "decision": "verified",
        "justification": "Confirmed shared mailbox via provider records",
    })
    assert ver.status_code == 200
    vbody = ver.json()
    assert vbody["decision"]["id"] == dec["id"]
    assert vbody["decision"]["decision"] == "verified"
    assert len(vbody["case"]["match_decisions"]) == 1
    # Verified candidates remain visible flagged as verified, and entities are NEVER merged.
    assert len(vbody["case"]["entities"]) == 6
    verified_candidate = next(
        c for c in vbody["candidates"]
        if frozenset((c["entity_a"]["id"], c["entity_b"]["id"])) == frozenset((alice["id"], alice2["id"]))
    )
    assert verified_candidate["status"] == "verified"
    assert verified_candidate["decision"]["decision"] == "verified"
    assert verified_candidate["decision"]["justification"] == "Confirmed shared mailbox via provider records"
    assert {e["id"] for e in vbody["case"]["entities"]} >= {alice["id"], alice2["id"]}
    ops = client.get("/api/audit", params={"case_id": cid, "q": "match.decided"}).json()
    assert ops["total"] == 2 and ops["operations"][0]["metadata"]["decision"] == "verified"

    # A confirmed relationship between a pair removes it from pending candidates entirely.
    rel = client.post(f"/api/cases/{cid}/relationships", json={
        "source_id": alice["id"], "target_id": alicia["id"], "label": "sister of",
        "relation_type": "confirmed", "source_description": "Family records confirm relationship",
    })
    assert rel.status_code == 201
    final = client.get(f"/api/cases/{cid}/matches").json()
    pairs = {frozenset((c["entity_a"]["id"], c["entity_b"]["id"])) for c in final["candidates"]}
    assert frozenset((alice["id"], alicia["id"])) not in pairs
    assert frozenset((alice["id"], alice2["id"])) in pairs  # verified candidate still listed, not merged

    # Validation of decisions.
    assert client.post(f"/api/cases/{cid}/matches/decide", json={
        "entity_a": alice["id"], "entity_b": alice["id"], "decision": "rejected", "justification": "same",
    }).status_code == 422
    assert client.post(f"/api/cases/{cid}/matches/decide", json={
        "entity_a": alice["id"], "entity_b": bob["id"], "decision": "maybe", "justification": "hmm",
    }).status_code == 422
    assert client.post(f"/api/cases/{cid}/matches/decide", json={
        "entity_a": alice["id"], "entity_b": bob["id"], "decision": "rejected", "justification": "x",
    }).status_code == 422  # justification min_length 2
    missing = client.post(f"/api/cases/{cid}/matches/decide", json={
        "entity_a": alice["id"], "entity_b": "ENT-NOPE", "decision": "rejected", "justification": "valid reason",
    })
    assert missing.status_code == 404 and error_code(missing) == "not_found"


def test_promote_intel_and_delete_entity_cascades(client, case, monkeypatch):
    cid = case["id"]
    dns = lambda target, timeout: (osint._source_result(
        provider="DNS records", source_url="https://example.test/dns", collected_at=osint.now_iso(),
        status="success", reliability="high", data={"a": ["93.184.216.34"]}, summary="dns ok", confidence=90,
        duration_ms=1,
    ), [{"type": "domain", "value": "example.com", "label": "DNS name"}])
    whois = lambda target, timeout: (osint._source_result(
        provider="WHOIS (RDAP)", source_url="https://example.test/whois", collected_at=osint.now_iso(),
        status="not_found", reliability="high", data={}, summary="no record", confidence=50, duration_ms=1,
    ), [])
    monkeypatch.setattr(osint, "_dns_provider", dns)
    monkeypatch.setattr(osint, "_whois_provider", whois)
    intel = client.post(f"/api/cases/{cid}/osint/lookup", json={"module": "domain", "target": "example.com"}).json()
    assert intel["promoted_entity_ids"] == []

    ev = upload_ok(client, cid, filename="cascade.txt", data=b"cascade evidence", classification="document")
    other = create_entity(client, cid, "Other Person", "person")

    # Promote from intel.
    promoted_resp = client.post(f"/api/cases/{cid}/entities", json={
        "type": "domain", "name": "example.com", "source_intel_id": intel["id"], "evidence_ids": [ev["id"]],
    })
    assert promoted_resp.status_code == 201, promoted_resp.text
    entity = promoted_resp.json()["entity"]
    case_body = promoted_resp.json()["case"]
    intel_now = next(r for r in case_body["intelligence"] if r["id"] == intel["id"])
    assert intel_now["promoted_entity_ids"] == [entity["id"]]

    # Attach the entity to a timeline event, geo feature, relationship, and match decision.
    tl = client.post(f"/api/cases/{cid}/timeline", json={
        "title": "Seen with domain", "event_time": "2024-01-01T00:00:00Z", "entity_ids": [entity["id"], other["id"]],
    })
    assert tl.status_code == 201, tl.text
    tl_event_id = tl.json()["event"]["id"]
    geo = client.post(f"/api/cases/{cid}/geoint/features", json={
        "name": "Depot", "latitude": 51.5, "longitude": -0.12, "entity_ids": [entity["id"]],
    })
    assert geo.status_code == 201, geo.text
    geo_id = geo.json()["feature"]["id"]
    rel = client.post(f"/api/cases/{cid}/relationships", json={
        "source_id": entity["id"], "target_id": other["id"], "label": "resolves to",
        "relation_type": "potential", "source_description": "DNS mapping observed in intel",
    })
    assert rel.status_code == 201, rel.text
    rel_id = rel.json()["relationship"]["id"]

    deleted = client.delete(f"/api/cases/{cid}/entities/{entity['id']}")
    assert deleted.status_code == 200, deleted.text
    dcase = deleted.json()
    assert entity["id"] not in {e["id"] for e in dcase["entities"]}
    assert dcase["relationships"] == []
    assert dcase["match_decisions"] == []
    tl_event = next(e for e in dcase["timeline"] if e["id"] == tl_event_id)
    assert tl_event["entity_ids"] == [other["id"]]
    geo_feature = next(g for g in dcase["geo_features"] if g["id"] == geo_id)
    assert geo_feature["entity_ids"] == []
    ev_now = next(e for e in dcase["evidence"] if e["id"] == ev["id"])
    assert ev_now["linked_entity_ids"] == []
    intel_after = next(r for r in dcase["intelligence"] if r["id"] == intel["id"])
    assert intel_after["promoted_entity_ids"] == []

    ops = client.get("/api/audit", params={"case_id": cid, "q": "entity.deleted"}).json()
    assert ops["total"] == 1
    assert ops["operations"][0]["status"] == "warning"
    assert "1 relationship(s) removed" in ops["operations"][0]["details"]
    assert client.delete(f"/api/cases/{cid}/entities/ENT-NOPE").status_code == 404
    assert client.delete(f"/api/cases/{cid}/entities/{entity['id']}").status_code == 404
