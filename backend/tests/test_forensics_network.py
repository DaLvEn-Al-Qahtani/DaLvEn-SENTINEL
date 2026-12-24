"""Network forensics: PCAP parsing via Scapy, DNS/HTTP/TLS/flow extraction and timeline import."""
from __future__ import annotations

import struct

import pytest
from scapy.layers.dns import DNS, DNSQR, DNSRR
from scapy.layers.inet import ICMP, IP, TCP, UDP
from scapy.layers.l2 import Ether
from scapy.packet import Raw
from scapy.utils import wrpcap

from tests.helpers import error_code, get_case, upload_ok

CLIENT = "192.168.1.10"
DNS_SERVER = "8.8.8.8"
WEB_SERVER = "93.184.216.34"
T0 = 1_700_000_000.0
MAC_A = "02:00:00:00:00:01"
MAC_B = "02:00:00:00:00:02"


def _pcap_bytes(tmp_path) -> bytes:
    http_get = (
        b"GET /index.html?x=1 HTTP/1.1\r\n"
        b"Host: example.com\r\n"
        b"User-Agent: SentinelTest/1.0\r\n"
        b"Accept: */*\r\n\r\n"
    )
    packets = []

    def add(pkt, offset):
        pkt.time = T0 + offset
        packets.append(pkt)

    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=CLIENT, dst=DNS_SERVER) / UDP(sport=53000, dport=53)
        / DNS(id=0x1234, rd=1, qd=DNSQR(qname="example.com", qtype="A")),
        0.0,
    )
    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=DNS_SERVER, dst=CLIENT) / UDP(sport=53, dport=53000)
        / DNS(
            id=0x1234, qr=1, aa=1, rd=1, ra=1,
            qd=DNSQR(qname="example.com", qtype="A"),
            an=DNSRR(rrname="example.com", type="A", ttl=300, rdata=WEB_SERVER),
            ancount=1,
        ),
        0.05,
    )
    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=CLIENT, dst=WEB_SERVER) / TCP(sport=51000, dport=80, flags="S", seq=1),
        1.0,
    )
    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=CLIENT, dst=WEB_SERVER) / TCP(sport=51000, dport=80, flags="PA", seq=2, ack=1)
        / Raw(load=http_get),
        1.01,
    )
    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=WEB_SERVER, dst=CLIENT) / TCP(sport=80, dport=51000, flags="PA", seq=1, ack=400)
        / Raw(load=b"HTTP/1.1 200 OK\r\nServer: nginx\r\nContent-Length: 2\r\n\r\nOK"),
        1.1,
    )
    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=CLIENT, dst=WEB_SERVER) / TCP(sport=52000, dport=443, flags="PA", seq=10)
        / Raw(load=b"\x16\x03\x01\x00\x05hello"),
        2.0,
    )
    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=CLIENT, dst=WEB_SERVER) / TCP(sport=52000, dport=443, flags="PA", seq=19)
        / Raw(load=b"\x17\x03\x03\x00\x04data"),
        2.5,
    )
    add(
        Ether(src=MAC_A, dst=MAC_B) / IP(src=CLIENT, dst=DNS_SERVER) / ICMP(type=8, code=0, id=1, seq=1),
        3.0,
    )
    path = tmp_path / "capture.pcap"
    wrpcap(str(path), packets)
    return path.read_bytes()


def _upload_pcap(client, cid, data):
    return upload_ok(client, cid, filename="capture.pcap", data=data, classification="network_capture")


def _analyze(client, cid, eid):
    return client.post(f"/api/cases/{cid}/evidence/{eid}/analyze", json={"kind": "network"})


def test_pcap_analysis_extracts_dns_http_tls_flows_and_relationships(client, case, tmp_path):
    cid = case["id"]
    raw = _pcap_bytes(tmp_path)
    ev = _upload_pcap(client, cid, raw)
    r = _analyze(client, cid, ev["id"])
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["id"].startswith("RUN-")
    assert run["kind"] == "network" and run["evidence_id"] == ev["id"]
    assert run["status"] == "completed"
    assert run["derived_files"] == []
    assert "8 packets" in run["summary"] and "2 DNS record(s)" in run["summary"] and "1 HTTP request(s)" in run["summary"]

    res = run["result"]
    summary = res["summary"]
    assert summary["total_packets"] == 8
    assert summary["total_bytes"] == len(raw) - 24 - 16 * 8  # global header + 8 record headers excluded
    assert summary["unique_ip_count"] == 3
    assert summary["unique_ips"] == sorted([CLIENT, DNS_SERVER, WEB_SERVER])
    assert summary["flow_count"] == 7
    assert summary["displayed_flows"] == 7
    assert summary["ip_relationship_count"] == 2
    assert summary["protocols"] == {"TCP": 5, "UDP": 2, "ICMP": 1}
    assert summary["app_protocols"] == {"DNS": 2, "HTTP": 2, "TLS": 2, "TCP": 1, "ICMP": 1}
    assert summary["dns_record_count"] == 2
    assert summary["http_request_count"] == 1
    assert summary["malformed_packets"] == 0
    assert summary["truncated"] is False
    assert summary["duration_seconds"] == pytest.approx(3.0, abs=1e-6)
    tr = summary["time_range"]
    assert tr["start"].startswith("2023-11-14T22:13:20.") and tr["end"].startswith("2023-11-14T22:13:23.")
    assert res["timeline_candidates"] == 7
    assert res["parser"]["name"].startswith("Scapy")
    assert res["parser"]["max_packets"] == 250_000
    assert res["warnings"] == []
    assert res["analysed_artifact"].startswith("working_copy")
    assert "original capture preserved" in res["analysed_artifact"]

    # Conversations are directional flows sorted by bytes descending.
    convs = res["conversations"]
    assert len(convs) == 7
    assert [c["bytes"] for c in convs] == sorted([c["bytes"] for c in convs], reverse=True)
    tls_flow = next(c for c in convs if c["app_protocol"] == "TLS" and c["src"] == CLIENT)
    assert tls_flow["dst"] == WEB_SERVER and tls_flow["protocol"] == "TCP"
    assert tls_flow["src_port"] == 52000 and tls_flow["dst_port"] == 443
    assert tls_flow["packets"] == 2 and tls_flow["bytes"] > 0
    assert tls_flow["first_seen"] == "2023-11-14T22:13:22.000000Z"
    assert tls_flow["last_seen"] == "2023-11-14T22:13:22.500000Z"
    assert "PA" in tls_flow["tcp_flags_seen"]
    http_flow = next(c for c in convs if c["app_protocol"] == "HTTP" and c["src_port"] == 51000)
    assert http_flow["dst_port"] == 80 and http_flow["packets"] == 1
    dns_query_flow = next(c for c in convs if c["app_protocol"] == "DNS" and c["src"] == CLIENT)
    assert dns_query_flow["protocol"] == "UDP" and dns_query_flow["src_port"] == 53000 and dns_query_flow["dst_port"] == 53
    icmp_flow = next(c for c in convs if c["protocol"] == "ICMP")
    assert icmp_flow["src"] == CLIENT and icmp_flow["dst"] == DNS_SERVER
    assert icmp_flow["src_port"] is None and icmp_flow["dst_port"] is None

    # DNS query + response pairing.
    dns_records = res["dns_records"]
    assert len(dns_records) == 2
    query = next(d for d in dns_records if d["is_response"] is False)
    answer = next(d for d in dns_records if d["is_response"] is True)
    assert query["client"] == CLIENT and query["server"] == DNS_SERVER
    assert query["query"] == "example.com" and query["qtype"] == "A"
    assert query["answers"] == [] and query["transaction_id"] == 0x1234
    assert query["time"] == "2023-11-14T22:13:20.000000Z"
    assert answer["client"] == CLIENT and answer["server"] == DNS_SERVER
    assert answer["query"] == "example.com" and answer["qtype"] == "A"
    assert answer["rcode"] == 0
    assert answer["answers"] == [{"name": "example.com", "type": "A", "data": WEB_SERVER}]
    assert answer["transaction_id"] == 0x1234

    # HTTP request extraction.
    http = res["http_requests"]
    assert len(http) == 1
    h = http[0]
    assert h["method"] == "GET"
    assert h["target"] == "/index.html?x=1"
    assert h["version"] == "HTTP/1.1"
    assert h["host"] == "example.com"
    assert h["user_agent"] == "SentinelTest/1.0"
    assert h["src"] == CLIENT and h["dst"] == WEB_SERVER
    assert h["src_port"] == 51000 and h["dst_port"] == 80
    # Only a privacy-conscious whitelist of headers is retained.
    assert h["headers"] == {"host": "example.com", "user-agent": "SentinelTest/1.0"}
    assert h["time"] == "2023-11-14T22:13:21.010000Z"

    # IP relationships (unordered pairs) aggregate all traffic between hosts.
    rels = {(r["ip_a"], r["ip_b"]): r for r in res["ip_relationships"]}
    assert set(rels) == {tuple(sorted((CLIENT, DNS_SERVER))), tuple(sorted((CLIENT, WEB_SERVER)))}
    dns_rel = rels[tuple(sorted((CLIENT, DNS_SERVER)))]
    assert dns_rel["packets"] == 3  # DNS query + response + ICMP
    assert set(dns_rel["protocols"]) == {"UDP", "ICMP"}
    assert set(dns_rel["app_protocols"]) == {"DNS", "ICMP"}
    assert set(dns_rel["ports"]) == {53, 53000}
    assert dns_rel["first_seen"] == "2023-11-14T22:13:20.000000Z"
    assert dns_rel["last_seen"] == "2023-11-14T22:13:23.000000Z"
    web_rel = rels[tuple(sorted((CLIENT, WEB_SERVER)))]
    assert web_rel["packets"] == 5
    assert set(web_rel["protocols"]) == {"TCP"}
    assert set(web_rel["app_protocols"]) == {"HTTP", "TLS", "TCP"}
    assert {80, 443, 51000, 52000}.issubset(set(web_rel["ports"]))
    # relationships sorted by bytes desc: the web pair has more bytes
    assert res["ip_relationships"][0]["ip_b"] in {CLIENT, WEB_SERVER}
    assert (res["ip_relationships"][0]["ip_a"], res["ip_relationships"][0]["ip_b"]) == tuple(sorted((CLIENT, WEB_SERVER)))

    # Analysis registered on the evidence/case.
    body = get_case(client, cid)
    ev_now = body["evidence"][0]
    assert ev_now["analysis_status"] == "analyzed"
    assert ev_now["analyses"][-1]["kind"] == "network"
    assert body["forensics_runs"][-1]["id"] == run["id"]
    listed = client.get(f"/api/cases/{cid}/forensics/runs", params={"kind": "network"}).json()
    assert listed["total"] == 1 and listed["runs"][0]["id"] == run["id"]


def test_network_timeline_import_is_idempotent_and_honours_limit(client, case, tmp_path):
    cid = case["id"]
    raw = _pcap_bytes(tmp_path)
    ev = _upload_pcap(client, cid, raw)
    run = _analyze(client, cid, ev["id"]).json()
    run_id = run["id"]

    def do_import(limit=100):
        return client.post(f"/api/cases/{cid}/forensics/runs/{run_id}/timeline", json={"limit": limit})

    before = len(get_case(client, cid)["timeline"])
    # limit is respected
    first = do_import(limit=2)
    assert first.status_code == 200, first.text
    body1 = first.json()
    assert body1["added"] == 2 and body1["skipped"] == 0
    assert len(body1["event_ids"]) == 2 and body1["run_id"] == run_id
    assert len(body1["case"]["timeline"]) == before + 2
    assert [e["id"] for e in body1["case"]["timeline"][-2:]] == body1["event_ids"]

    # remaining flows are added; already imported ones are skipped (dedupe_key)
    second = do_import(limit=100).json()
    assert second["added"] == 5 and second["skipped"] == 2
    assert len(second["event_ids"]) == 5
    total_events = len(second["case"]["timeline"])
    assert total_events == before + 7

    # full re-import is a no-op
    third = do_import(limit=500).json()
    assert third["added"] == 0 and third["skipped"] == 7
    assert third["event_ids"] == []
    assert len(third["case"]["timeline"]) == total_events

    imported = [e for e in third["case"]["timeline"] if e["origin_ref"] == run_id]
    assert len(imported) == 7
    for e in imported:
        assert e["origin"] == "forensics"
        assert e["source_type"] == "network"
        assert e["certainty"] == "exact"
        assert e["evidence_ids"] == [ev["id"]]
        assert e["collection_at"] == run["created_at"]
        assert e["title"].startswith("Network flow: ")
        assert "Conversation observed in PCAP evidence" in e["description"]
        assert e["source_label"] == "PCAP conversation · capture.pcap"
        assert e["dedupe_key"].startswith(f"run:{run_id}:flow:")
        assert e["origin_ref"] == run_id

    tls_event = next(e for e in imported if "(TLS)" in e["title"])
    assert tls_event["title"] == f"Network flow: {CLIENT}:52000 → {WEB_SERVER}:443 (TLS)"
    assert tls_event["event_time"] == "2023-11-14T22:13:22.000Z"
    assert tls_event["event_time_end"] == "2023-11-14T22:13:22.500Z"
    assert tls_event["correlation_keys"] == [CLIENT, WEB_SERVER, "52000", "443"]
    assert "2 packet(s)" in tls_event["description"]

    single_event = next(e for e in imported if "(ICMP)" in e["title"])
    assert single_event["event_time_end"] is None
    assert single_event["correlation_keys"] == [CLIENT, DNS_SERVER]

    # Forensics timeline import is audited.
    ops = client.get("/api/audit", params={"case_id": cid, "q": "timeline.forensics_imported"}).json()
    assert ops["total"] == 3
    assert ops["operations"][0]["metadata"]["added"] == 0
    assert ops["operations"][0]["metadata"]["limit"] == 500

    # Unknown run -> 404; invalid limit -> 422; non-importable kind -> 422 on post-import path.
    missing = client.post(f"/api/cases/{cid}/forensics/runs/RUN-NOPE/timeline", json={"limit": 10})
    assert missing.status_code == 404 and error_code(missing) == "not_found"
    assert client.post(f"/api/cases/{cid}/forensics/runs/{run_id}/timeline", json={"limit": 0}).status_code == 422
    assert client.post(f"/api/cases/{cid}/forensics/runs/{run_id}/timeline", json={"limit": 501}).status_code == 422

    # A file run cannot be imported into the timeline (system/network only).
    txt = upload_ok(client, cid, filename="note.txt", data=b"import me not", classification="document")
    file_run = client.post(f"/api/cases/{cid}/evidence/{txt['id']}/analyze", json={"kind": "file"}).json()
    bad = client.post(f"/api/cases/{cid}/forensics/runs/{file_run['id']}/timeline", json={"limit": 10})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"


def test_corrupt_and_empty_pcap_runs(client, case, tmp_path):
    cid = case["id"]
    # Corrupt content can't even be opened as a capture.
    corrupt = upload_ok(client, cid, filename="corrupt.pcap", data=b"this is not a pcap file at all" * 10, classification="network_capture")
    r = _analyze(client, cid, corrupt["id"])
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "failed"
    assert run["error"]["code"] == "pcap_open_failed"
    assert "Unable to open capture file" in run["error"]["message"]
    assert run["result"] == {}
    body = get_case(client, cid)
    stored = next(x for x in body["forensics_runs"] if x["id"] == run["id"])
    assert stored["status"] == "failed"
    ev_now = next(e for e in body["evidence"] if e["id"] == corrupt["id"])
    assert ev_now["analyses"][-1]["status"] == "failed"
    assert ev_now.get("analysis_status") != "analyzed"
    failures = client.get("/api/audit", params={"case_id": cid, "status": "failure"}).json()
    assert any(o["action"] == "forensics.network" and o["target_id"] == corrupt["id"] for o in failures["operations"])

    # A valid PCAP header with zero packets completes partially with a warning.
    header_only = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)
    empty = upload_ok(client, cid, filename="empty.pcap", data=header_only, classification="network_capture")
    r2 = _analyze(client, cid, empty["id"])
    assert r2.status_code == 200, r2.text
    run2 = r2.json()
    assert run2["status"] == "partial"
    assert run2.get("error") is None
    res2 = run2["result"]
    assert res2["summary"]["total_packets"] == 0
    assert res2["summary"]["total_bytes"] == 0
    assert res2["summary"]["flow_count"] == 0
    assert res2["summary"]["time_range"] is None and res2["summary"]["duration_seconds"] is None
    assert res2["conversations"] == [] and res2["dns_records"] == [] and res2["http_requests"] == []
    assert any("no readable packets" in w for w in res2["warnings"])
    assert "0 packets" in run2["summary"]
    body2 = get_case(client, cid)
    ev_empty = next(e for e in body2["evidence"] if e["id"] == empty["id"])
    assert ev_empty["analysis_status"] == "analyzed"  # partial counts as analysed
    assert ev_empty["analyses"][-1]["status"] == "partial"
