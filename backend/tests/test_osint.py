"""OSINT module: target validation/SSRF guards, mocked providers, aggregation, review workflow."""
from __future__ import annotations

import socket

import pytest

from app.errors import ValidationError
from app.services import osint
from tests.helpers import create_case, error_code, get_case


def _provider(name, status="success", data=None, summary=None, confidence=80, reliability="high",
              error=None, caveat=None, indicators=None, exception=None):
    def fn(target, timeout):
        fn.calls.append((target, timeout))
        if exception is not None:
            raise exception
        result = osint._source_result(
            provider=name, source_url=f"https://example.test/{name}", collected_at=osint.now_iso(),
            status=status, reliability=reliability, data=data, summary=summary or f"{name} summary",
            confidence=confidence, error=error, caveat=caveat, duration_ms=7,
        )
        return result, list(indicators or [])

    fn.calls = []
    return fn


def _lookup(client, cid, module, target):
    return client.post(f"/api/cases/{cid}/osint/lookup", json={"module": module, "target": target})


def test_osint_disabled_returns_503_and_missing_resources_404(client, case):
    cid = case["id"]
    settings = client.app.state.ctx.settings
    settings.osint_enabled = False
    try:
        r = _lookup(client, cid, "domain", "example.com")
        assert r.status_code == 503
        body = r.json()
        assert body["error"]["code"] == "osint_disabled"
        assert "disabled by configuration" in body["detail"]
        # Client-side validation still runs first and reports 422 for bad targets.
        bad = _lookup(client, cid, "domain", "not a domain")
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
    finally:
        settings.osint_enabled = True
    assert get_case(client, cid)["intelligence"] == []

    missing_case = _lookup(client, "CASE-2026-9999", "domain", "example.com")
    assert missing_case.status_code == 404 and error_code(missing_case) == "not_found"
    assert client.get("/api/cases/CASE-2026-9999/osint").status_code == 404
    assert client.get(f"/api/cases/{cid}/osint/INT-NOPE").status_code == 404
    review_missing = client.post(f"/api/cases/{cid}/osint/INT-NOPE/review", json={"verification_status": "unverified"})
    assert review_missing.status_code == 404 and error_code(review_missing) == "not_found"

    # Schema-level validation of the module enum and missing fields.
    bad_module = _lookup(client, cid, "telepathy", "example.com")
    assert bad_module.status_code == 422 and bad_module.json()["error"]["code"] == "validation_error"
    missing_target = client.post(f"/api/cases/{cid}/osint/lookup", json={"module": "domain"})
    assert missing_target.status_code == 422


def test_osint_target_validation_and_ssrf_guards(client, case, monkeypatch):
    cid = case["id"]
    invalid = [
        ("domain", ""), ("domain", "nodot"), ("domain", "http://"), ("domain", "space domain.com"),
        ("domain", "user@example.com"), ("domain", "example.123"),
        ("domain", "localhost.localdomain"), ("domain", "printer.local"), ("domain", "svc.internal"),
        ("domain", "a..b.com"), ("domain", "-bad.com"), ("domain", "bad-.com"), ("domain", "a" * 64 + ".com"), ("domain", "a." * 127 + "com"),
        ("domain", "example.com/path"), ("domain", "exa_mple.com"),
        ("ip", ""), ("ip", "not-an-ip"), ("ip", "127.0.0.1"), ("ip", "10.0.0.1"), ("ip", "192.168.1.10"),
        ("ip", "172.16.0.1"), ("ip", "169.254.169.254"), ("ip", "::1"), ("ip", "fc00::1"), ("ip", "fe80::1"),
        ("ip", "0.0.0.0"), ("ip", "224.0.0.1"), ("ip", "999.1.1.1"),
        ("email", "plainaddress"), ("email", "a@b"), ("email", "@example.com"), ("email", "user@@example.com"),
        ("email", "user@localhost"), ("email", "user name@example.com"), ("email", "user@example.com@evil.com"),
        ("email", "..user@example.com"), ("email", "user.@example.com"), ("email", "user@[127.0.0.1]"),
        ("email", ".@example.com"), ("email", "a" * 65 + "@example.com"),
        ("username", ""), ("username", "@"), ("username", "bad name"), ("username", "a" * 40),
        ("username", "-leading"), ("username", ".leading"), ("username", "user/name"), ("username", "user@name"),
        ("username", "üser"), ("username", "a" * 39 + "_"), ("username", "with\ttab"),
        ("url", ""), ("url", "example.com"), ("url", "ftp://example.com/"), ("url", "javascript:alert(1)"),
        ("url", "file:///etc/passwd"), ("url", "//example.com"), ("url", "http://"),
        ("url", "http://localhost/"), ("url", "http://127.0.0.1/"), ("url", "http://[::1]/"),
        ("url", "http://169.254.169.254/latest/meta-data/"), ("url", "http://10.0.0.1/"),
        ("url", "http://192.168.1.1/"), ("url", "http://172.16.5.5/"), ("url", "http://0.0.0.0/"),
        ("url", "http://printer.local/"), ("url", "http://api.internal/"), ("url", "http://box.localhost/"),
        ("url", "http://user:pass@example.com/"), ("url", "http://example.com:22/"),
        ("url", "http://example.com:6379/"), ("url", "http://example.com:99999/"),
        ("certificates", ""), ("certificates", "localhost"),
    ]
    for module, target in invalid:
        r = _lookup(client, cid, module, target)
        assert r.status_code == 422, (module, target, r.status_code, r.text)
        body = r.json()
        assert body["error"]["code"] == "validation_error", (module, target, body)
        assert isinstance(body["detail"], str) and body["detail"], (module, target)

    # SSRF: a hostname resolving to a non-public address is refused before any fetch.
    osint_module = osint
    service = osint

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "rebind.example":
            addr = "127.0.0.1"
        elif host == "metadata.example":
            addr = "169.254.169.254"
        else:
            addr = "93.184.216.34"
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, port or 443))]

    with monkeypatch.context() as patch:
        patch.setattr(osint_module.socket, "getaddrinfo", fake_getaddrinfo)
        for host in ("rebind.example", "metadata.example"):
            r = _lookup(client, cid, "url", f"http://{host}/admin")
            assert r.status_code == 422, r.text
            assert r.json()["error"]["code"] == "validation_error"
            assert "resolves to non-public address" in r.json()["detail"]
    # Validation helpers accept public IP literals and allowed ports without network access.
    value, host, port = service._validate_public_url("http://8.8.8.8:8080/x")
    assert (value, host, port) == ("http://8.8.8.8:8080/x", "8.8.8.8", 8080)
    assert service._ensure_public_host("8.8.8.8", 8080) == ["8.8.8.8"]
    with pytest.raises(ValidationError):
        service._ensure_public_host("10.1.2.3")
    with pytest.raises(ValidationError):
        service._normalize_ip("192.168.0.1")

    # Nothing was collected or persisted for any rejected request.
    assert get_case(client, cid)["intelligence"] == []
    assert client.get(f"/api/cases/{cid}/osint").json()["total"] == 0


def test_domain_lookup_with_mocked_providers_full_record(client, case, monkeypatch):
    cid = case["id"]
    dns = _provider(
        "DNS records", status="success", confidence=90, reliability="high", data={"a": ["93.184.216.34"]},
        summary="DNS — 2 record type(s) resolved", caveat="DNS answers are point-in-time and can be geo-balanced.",
        indicators=[
            {"type": "domain", "value": "www.example.com", "label": "DNS A record"},
            {"type": "ip", "value": "93.184.216.34", "label": "DNS A record"},
            {"type": "domain", "value": "WWW.Example.com", "label": "CNAME target"},
        ],
    )
    whois = _provider(
        "WHOIS (RDAP)", status="not_found", confidence=60, reliability="high", data={"raw": None},
        summary="RDAP — no record returned", error=None,
        indicators=[{"type": "domain", "value": "www.example.com", "label": "WHOIS name server"},
                    {"type": "domain", "value": "ns1.example.com", "label": "WHOIS name server"}],
    )
    monkeypatch.setattr(osint, "_dns_provider", dns)
    monkeypatch.setattr(osint, "_whois_provider", whois)

    r = _lookup(client, cid, "domain", "  Example.COM.  ")
    assert r.status_code == 201, r.text
    record = r.json()
    assert record["id"].startswith("INT-") and len(record["id"]) == 14
    assert record["case_id"] == cid and record["module"] == "domain"
    assert record["target"] == "example.com"
    assert record["raw_target"] == "Example.COM."
    assert record["collected_at"].endswith("Z")
    assert record["status"] == "completed"
    assert record["summary"] == "Domain lookup for example.com: 1 source(s) returned data, 1 returned no record"
    assert record["source_count"] == 2 and record["success_count"] == 1 and record["error_count"] == 0
    assert record["promoted_entity_ids"] == []
    assert dns.calls == [("example.com", 12.0)]
    assert whois.calls == [("example.com", 12.0)]

    providers = record["providers"]
    assert [p["provider"] for p in providers] == ["DNS records", "WHOIS (RDAP)"]
    required_keys = {
        "provider", "source_url", "collected_at", "status", "verification_status", "confidence",
        "reliability", "reliability_note", "summary", "data", "error", "caveat", "duration_ms",
    }
    for p in providers:
        assert required_keys <= set(p)
        assert p["collected_at"].endswith("Z")
        assert p["verification_status"] == "unverified"
        assert p["reliability_note"]
        assert p["error"] is None
        assert isinstance(p["duration_ms"], int)
    assert providers[0]["status"] == "success" and providers[0]["confidence"] == 90
    assert providers[0]["reliability"] == "high" and providers[0]["source_url"].endswith("/DNS records")
    assert providers[0]["caveat"].startswith("DNS answers")
    assert providers[1]["status"] == "not_found" and providers[1]["confidence"] == 60

    # Indicators are normalised + de-duplicated across providers with combined labels/providers.
    indicators = record["indicators"]
    assert [i["value"] for i in indicators] == ["www.example.com", "93.184.216.34", "ns1.example.com"]
    first = indicators[0]
    assert set(first) == {"type", "value", "label", "providers"}
    assert first["type"] == "domain"
    assert first["label"] == "DNS A record; CNAME target; WHOIS name server"
    assert first["providers"] == ["DNS records", "WHOIS (RDAP)"]
    assert indicators[1]["providers"] == ["DNS records"]
    assert indicators[1]["type"] == "ip"
    assert indicators[2]["providers"] == ["WHOIS (RDAP)"]

    # Provider caveats are carried up with their provider name.
    assert record["caveats"] == ["DNS records: DNS answers are point-in-time and can be geo-balanced."]

    # Analyst review starts unverified with no note.
    assert record["analyst_review"] == {"verification_status": "unverified", "note": "", "reviewed_at": None, "reviewed_by": None}

    # An OSINT timeline event is created and linked back from the record.
    case_body = get_case(client, cid)
    assert len(case_body["intelligence"]) == 1
    assert case_body["intelligence"][0]["id"] == record["id"]
    osint_events = [e for e in case_body["timeline"] if e["origin"] == "osint"]
    assert len(osint_events) == 1
    ev = osint_events[0]
    assert record["timeline_event_ids"] == [ev["id"]]
    assert ev["origin_ref"] == record["id"]
    assert ev["dedupe_key"] == f"osint:{record['id']}"
    assert ev["source_type"] == "osint" and ev["certainty"] == "exact"
    assert ev["event_time"] == record["collected_at"]
    assert ev["collection_at"] == record["collected_at"]
    assert ev["source_label"] == "OSINT collection · domain module"
    assert ev["title"] == "OSINT collection: domain · example.com"
    assert ev["description"] == record["summary"]
    assert {"example.com", "www.example.com", "93.184.216.34", "ns1.example.com"} <= set(ev["correlation_keys"])

    # Listing is newest-first and the record is retrievable by id.
    second_lookup = _lookup(client, cid, "domain", "second.example")
    assert second_lookup.status_code == 201
    listing = client.get(f"/api/cases/{cid}/osint").json()
    assert listing["total"] == 2
    assert [r["id"] for r in listing["records"]] == [second_lookup.json()["id"], record["id"]]
    assert client.get(f"/api/cases/{cid}/osint/{record['id']}").json()["target"] == "example.com"

    # Lookup is audited with provider summary metadata.
    ops = client.get("/api/audit", params={"case_id": cid, "q": "osint.lookup"}).json()
    assert ops["total"] == 2
    op = ops["operations"][-1]
    assert op["category"] == "osint" and op["status"] == "success"
    assert op["target_type"] == "intelligence" and op["target_id"] == record["id"]
    assert op["metadata"]["module"] == "domain" and op["metadata"]["target"] == "example.com"
    assert op["metadata"]["sources"] == [
        {"provider": "DNS records", "status": "success"},
        {"provider": "WHOIS (RDAP)", "status": "not_found"},
    ]


def test_overall_status_partial_failed_and_not_found_only(client, case, monkeypatch):
    cid = case["id"]
    # username module has three providers: exercise partial -> failed -> completed(not_found).
    gh = _provider("GitHub", status="success", confidence=80, indicators=[{"type": "url", "value": "https://github.com/analyst", "label": "GitHub profile"}])
    gl = _provider("GitLab", status="error", reliability="high", summary="GitLab lookup failed", error="GitLab API returned HTTP 502")
    kb = _provider("Keybase", status="not_found", confidence=65, reliability="medium", summary="No Keybase user")
    monkeypatch.setattr(osint, "_github_provider", gh)
    monkeypatch.setattr(osint, "_gitlab_provider", gl)
    monkeypatch.setattr(osint, "_keybase_provider", kb)

    r = _lookup(client, cid, "username", "@analyst")
    assert r.status_code == 201, r.text
    partial = r.json()
    assert partial["target"] == "analyst"
    assert partial["status"] == "partial"
    assert partial["success_count"] == 1 and partial["error_count"] == 1 and partial["source_count"] == 3
    assert partial["summary"] == "Username lookup for analyst: 1 source(s) returned data, 1 returned no record, 1 failed"
    err_provider = next(p for p in partial["providers"] if p["provider"] == "GitLab")
    assert err_provider["status"] == "error"
    assert err_provider["verification_status"] == "not_verified"
    assert err_provider["confidence"] is None
    assert err_provider["error"] == "GitLab API returned HTTP 502"
    assert err_provider["reliability_note"]
    assert any("The same username on different platforms does not prove a common owner" in c for c in partial["caveats"])
    ops = client.get("/api/audit", params={"case_id": cid, "q": "osint.lookup"}).json()
    assert ops["operations"][0]["status"] == "warning"

    # All providers error -> failed.
    fail_a = _provider("A", status="error", error="boom A")
    fail_b = _provider("B", status="error", error="boom B")
    fail_c = _provider("C", status="error", error="boom C")
    monkeypatch.setattr(osint, "_github_provider", fail_a)
    monkeypatch.setattr(osint, "_gitlab_provider", fail_b)
    monkeypatch.setattr(osint, "_keybase_provider", fail_c)
    r_failed = _lookup(client, cid, "username", "ghost")
    assert r_failed.status_code == 201
    failed = r_failed.json()
    assert failed["status"] == "failed"
    assert failed["success_count"] == 0 and failed["error_count"] == 3 and failed["source_count"] == 3
    assert failed["summary"] == "All 3 provider(s) failed for username lookup of ghost"
    assert all(p["status"] == "error" and p["verification_status"] == "not_verified" and p["confidence"] is None for p in failed["providers"])
    assert failed["indicators"] == []
    assert failed["timeline_event_ids"], "even failed lookups are recorded on the timeline"
    ops = client.get("/api/audit", params={"case_id": cid, "q": "osint.lookup"}).json()
    assert ops["operations"][0]["status"] == "failure"
    failures = client.get("/api/audit", params={"case_id": cid, "status": "failure"}).json()
    assert failures["total"] == 1
    assert failures["operations"][0]["action"] == "osint.lookup"

    # Only not_found results -> completed with zero successes.
    mx = _provider("MX", status="not_found", confidence=75, caveat="Absence of MX records does not prove the address is invalid.")
    grav = _provider("Gravatar", status="not_found", confidence=35, caveat="Many people have no Gravatar; absence is weak evidence only.")
    monkeypatch.setattr(osint, "_mx_provider", mx)
    monkeypatch.setattr(osint, "_gravatar_provider", grav)
    r_nf = _lookup(client, cid, "email", "Mailto:Nobody@Example.COM")
    assert r_nf.status_code == 201
    nf = r_nf.json()
    assert nf["target"] == "Nobody@example.com"
    assert nf["status"] == "completed"
    assert nf["success_count"] == 0 and nf["error_count"] == 0 and nf["source_count"] == 2
    assert nf["summary"] == "Email lookup for Nobody@example.com: 0 source(s) returned data, 2 returned no record"
    assert mx.calls == [("nobody@example.com", 12.0)]
    assert grav.calls == [("nobody@example.com", 12.0)]
    assert any("Email syntax and MX records do not prove" in c for c in nf["caveats"])
    assert any(c.startswith("MX:") for c in nf["caveats"])
    assert len(nf["caveats"]) == len(set(nf["caveats"]))

    # A provider raising an unexpected exception is caught by the orchestrator -> failed record, no 500.
    exploding = _provider("Exploding", exception=RuntimeError("provider crashed"))
    monkeypatch.setattr(osint, "_certificates_provider", exploding)
    r_exc = _lookup(client, cid, "certificates", "example.org")
    assert r_exc.status_code == 201, r_exc.text
    exc_record = r_exc.json()
    assert exc_record["status"] == "failed"
    assert exc_record["providers"][0]["provider"] == "OSINT orchestrator"
    assert exc_record["providers"][0]["status"] == "error"
    assert "provider crashed" in exc_record["providers"][0]["error"]
    # The orchestrator failure is also in the error log.
    all_audit = client.get("/api/audit").json()
    assert any("provider crashed" in (e.get("message") or "") for e in all_audit["errors"])


def test_module_provider_dispatch_and_target_normalisation(client, case, monkeypatch):
    cid = case["id"]

    # --- IP module: reverse DNS + RDAP + IP geo ---
    calls = {}
    for name, fn_name in [("RDNS", "_reverse_dns_provider"), ("RDAP", "_rdap_ip_provider"), ("GEO", "_ip_geo_provider")]:
        fake = _provider(name, indicators=[{"type": "ip", "value": "8.8.8.8", "label": name}])
        calls[name] = fake
        monkeypatch.setattr(osint, fn_name, fake)
    r = _lookup(client, cid, "ip", " 8.8.8.8 ")
    assert r.status_code == 201
    rec = r.json()
    assert rec["module"] == "ip" and rec["target"] == "8.8.8.8" and rec["status"] == "completed"
    assert [p["provider"] for p in rec["providers"]] == ["RDNS", "RDAP", "GEO"]
    assert calls["RDNS"].calls == [("8.8.8.8", 12.0)]
    assert calls["RDAP"].calls == [("8.8.8.8", 12.0)]
    assert calls["GEO"].calls == [("8.8.8.8", 12.0)]
    assert any("IP geolocation is approximate and must never be used to infer a person's actual location." == c for c in rec["caveats"])
    # IPv6 is normalised to compressed form.
    r6 = _lookup(client, cid, "ip", "2001:4860:4860:0:0:0:0:8888")
    assert r6.status_code == 201 and r6.json()["target"] == "2001:4860:4860::8888"

    # --- URL module: URL fetch + hostname DNS (with provider renamed) ---
    url_fetch = _provider("Direct public HTTP request", indicators=[{"type": "url", "value": "http://public.example/page", "label": "Final URL"}])
    dns = _provider("DNS records", indicators=[{"type": "ip", "value": "93.184.216.34", "label": "DNS A record"}])
    monkeypatch.setattr(osint, "_url_fetch_provider", url_fetch)
    monkeypatch.setattr(osint, "_dns_provider", dns)
    # Make the hostname resolve to a public IP without real DNS traffic.
    monkeypatch.setattr(osint.socket, "getaddrinfo", lambda host, port, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port or 443))])
    r_url = _lookup(client, cid, "url", "  http://Public.Example/page  ")
    assert r_url.status_code == 201, r_url.text
    urec = r_url.json()
    assert urec["module"] == "url" and urec["target"] == "http://Public.Example/page"
    assert urec["status"] == "completed"
    assert [p["provider"] for p in urec["providers"]] == ["Direct public HTTP request", "URL hostname DNS records"]
    second_provider = urec["providers"][1]
    assert second_provider["source_url"] == "dns://system-resolver/public.example"
    assert second_provider["status"] == "success"
    assert url_fetch.calls == [("http://Public.Example/page", 12.0)]
    assert dns.calls == [("public.example", 12.0)]
    assert any("URL content can change or be geo-fenced" in c for c in urec["caveats"])

    # URL with an IP literal does not add a hostname DNS provider.
    ip_url_fetch = _provider("Direct public HTTP request", indicators=[{"type": "url", "value": "http://8.8.8.8/", "label": "Final URL"}])
    monkeypatch.setattr(osint, "_url_fetch_provider", ip_url_fetch)
    dns.calls.clear()
    r_ipurl = _lookup(client, cid, "url", "http://8.8.8.8/")
    assert r_ipurl.status_code == 201
    assert [p["provider"] for p in r_ipurl.json()["providers"]] == ["Direct public HTTP request"]
    assert dns.calls == []

    # --- Email module: MX + Gravatar with lowercased email ---
    mx = _provider("MX", indicators=[{"type": "domain", "value": "mx.example.com", "label": "MX"}])
    grav = _provider("Gravatar", status="not_found")
    monkeypatch.setattr(osint, "_mx_provider", mx)
    monkeypatch.setattr(osint, "_gravatar_provider", grav)
    # Note: gravatar has status not_found with confidence -> status remains completed.
    r_email = _lookup(client, cid, "email", "mailto:Analyst@Example.COM")
    assert r_email.status_code == 201, r_email.text
    erec = r_email.json()
    assert erec["target"] == "Analyst@example.com"
    assert mx.calls == [("analyst@example.com", 12.0)]
    assert grav.calls == [("analyst@example.com", 12.0)]
    assert [p["provider"] for p in erec["providers"]] == ["MX", "Gravatar"]

    # --- Username module: GitHub + GitLab + Keybase, leading @ stripped ---
    gh = _provider("GitHub", indicators=[{"type": "url", "value": "https://github.com/Analyst_1", "label": "GitHub"}])
    gl = _provider("GitLab", status="not_found")
    kb = _provider("Keybase", status="not_found")
    monkeypatch.setattr(osint, "_github_provider", gh)
    monkeypatch.setattr(osint, "_gitlab_provider", gl)
    monkeypatch.setattr(osint, "_keybase_provider", kb)
    r_user = _lookup(client, cid, "username", "@Analyst_1")
    assert r_user.status_code == 201, r_user.text
    urec2 = r_user.json()
    assert urec2["target"] == "Analyst_1"
    for fake in (gh, gl, kb):
        assert fake.calls == [("Analyst_1", 12.0)]
    assert [p["provider"] for p in urec2["providers"]] == ["GitHub", "GitLab", "Keybase"]
    assert urec2["status"] == "completed"

    # --- Certificates module: CT provider with normalised domain ---
    ct = _provider("crt.sh", indicators=[{"type": "domain", "value": "*.example.org", "label": "CT certificate name"}])
    monkeypatch.setattr(osint, "_certificates_provider", ct)
    r_ct = _lookup(client, cid, "certificates", "https://Example.ORG/path")
    assert r_ct.status_code == 201, r_ct.text
    ctrec = r_ct.json()
    assert ctrec["module"] == "certificates" and ctrec["target"] == "example.org"
    assert ct.calls == [("example.org", 12.0)]
    assert any("Certificate Transparency entries show logged certificates" in c for c in ctrec["caveats"])

    # --- Domain normalisation: IDNA unicode input ---
    dns2 = _provider("DNS records")
    whois2 = _provider("WHOIS (RDAP)", status="not_found")
    monkeypatch.setattr(osint, "_dns_provider", dns2)
    monkeypatch.setattr(osint, "_whois_provider", whois2)
    r_idna = _lookup(client, cid, "domain", "Bücher.Example")
    assert r_idna.status_code == 201, r_idna.text
    assert r_idna.json()["target"] == "xn--bcher-kva.example"
    assert dns2.calls == [("xn--bcher-kva.example", 12.0)]

    # osint_timeout setting is passed through.
    settings = client.app.state.ctx.settings
    settings.osint_timeout = 4.5
    try:
        r_to = _lookup(client, cid, "domain", "timeout.example")
        assert r_to.status_code == 201
        assert dns2.calls[-1] == ("timeout.example", 4.5)
    finally:
        settings.osint_timeout = 12.0


def test_review_workflow_note_requirement_and_audit(client, case, monkeypatch):
    cid = case["id"]
    dns = _provider("DNS records", status="success", indicators=[{"type": "ip", "value": "93.184.216.34", "label": "DNS A record"}])
    whois = _provider("WHOIS (RDAP)", status="not_found")
    monkeypatch.setattr(osint, "_dns_provider", dns)
    monkeypatch.setattr(osint, "_whois_provider", whois)
    record = _lookup(client, cid, "domain", "review.example").json()
    rid = record["id"]

    # analyst_verified / disputed require a substantive note.
    for status in ("analyst_verified", "disputed"):
        for note in ("", "   ", "no", " ab "):
            bad = client.post(f"/api/cases/{cid}/osint/{rid}/review", json={"verification_status": status, "note": note})
            assert bad.status_code == 422, (status, note, bad.status_code, bad.text)
            assert bad.json()["error"]["code"] == "validation_error"
    # unknown review status rejected
    bad_status = client.post(f"/api/cases/{cid}/osint/{rid}/review", json={"verification_status": "trusted", "note": "x"})
    assert bad_status.status_code == 422

    # Record unchanged after failed validation attempts.
    unchanged = client.get(f"/api/cases/{cid}/osint/{rid}").json()
    assert unchanged["analyst_review"]["verification_status"] == "unverified"
    assert unchanged["analyst_review"]["reviewed_at"] is None

    # "unverified" can be set with an empty note (e.g. resetting a review).
    reset = client.post(f"/api/cases/{cid}/osint/{rid}/review", json={"verification_status": "unverified", "note": ""})
    assert reset.status_code == 200, reset.text
    reset_body = reset.json()
    assert reset_body["record"]["id"] == rid
    assert reset_body["record"]["analyst_review"]["verification_status"] == "unverified"
    assert reset_body["record"]["analyst_review"]["reviewed_at"] is not None
    assert reset_body["case"]["intelligence"][0]["analyst_review"]["verification_status"] == "unverified"

    # Analyst verification with justification updates the persisted record.
    verified = client.post(f"/api/cases/{cid}/osint/{rid}/review", json={
        "verification_status": "analyst_verified",
        "note": "  Corroborated against the registrar invoice in evidence EV-1.  ",
    })
    assert verified.status_code == 200, verified.text
    vbody = verified.json()
    review = vbody["record"]["analyst_review"]
    assert review["verification_status"] == "analyst_verified"
    assert review["note"] == "Corroborated against the registrar invoice in evidence EV-1."
    assert review["reviewed_by"] == "Local Analyst"
    assert review["reviewed_at"].endswith("Z")
    assert vbody["case"]["intelligence"][0]["analyst_review"] == review
    assert client.get(f"/api/cases/{cid}/osint/{rid}").json()["analyst_review"] == review

    # Disputed with a note is allowed and overwrites the previous review.
    disputed = client.post(f"/api/cases/{cid}/osint/{rid}/review", json={
        "verification_status": "disputed",
        "note": "Registrant details conflict with the WHOIS record",
    })
    assert disputed.status_code == 200
    d_review = disputed.json()["record"]["analyst_review"]
    assert d_review["verification_status"] == "disputed"
    assert d_review["note"].startswith("Registrant details conflict")
    assert d_review["reviewed_by"] == "Local Analyst"

    ops = client.get("/api/audit", params={"case_id": cid, "q": "osint.reviewed"}).json()
    assert ops["total"] == 3
    latest = ops["operations"][0]
    assert latest["category"] == "osint" and latest["status"] == "success"
    assert latest["target_type"] == "intelligence" and latest["target_id"] == rid
    assert "disputed" in latest["details"]
    assert "OSINT collection" not in latest["details"]
    # Validating a review must not mutate the original collection event.
    assert len(get_case(client, cid)["timeline"]) >= 1


@pytest.mark.network
def test_real_network_domain_lookup(client, case):
    """Optional real-network check (excluded by default via pytest.ini addopts)."""
    cid = case["id"]
    r = _lookup(client, cid, "domain", "example.com")
    assert r.status_code == 201, r.text
    record = r.json()
    assert record["id"].startswith("INT-")
    assert len(record["providers"]) == 2
