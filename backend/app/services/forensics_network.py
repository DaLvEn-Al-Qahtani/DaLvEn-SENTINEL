"""Network forensics: PCAP/PCAPNG session, DNS, HTTP and IP-relationship analysis using Scapy."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from ..config import Settings
from ..storage import Workspace
from ..utils import clean_text, new_id, now_iso, to_iso
from .evidence import find_evidence, register_analysis, working_path

HTTP_METHODS = (b"GET ", b"POST ", b"PUT ", b"DELETE ", b"HEAD ", b"OPTIONS ", b"PATCH ", b"CONNECT ", b"TRACE ")
DNS_TYPES = {1: "A", 2: "NS", 5: "CNAME", 6: "SOA", 12: "PTR", 15: "MX", 16: "TXT", 28: "AAAA", 33: "SRV", 65: "HTTPS", 255: "ANY", 41: "OPT"}


def _ts(epoch: float | None) -> str | None:
    if epoch is None:
        return None
    try:
        return datetime.fromtimestamp(float(epoch), timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (OverflowError, OSError, ValueError):
        return None


def analyze_network(ws: Workspace, settings: Settings, case_id: str, evidence_id: str) -> dict[str, Any]:
    case = ws.load_case(case_id)
    ev = find_evidence(case, evidence_id)
    path = working_path(ws, case, ev)
    run: dict[str, Any] = {"id": new_id("RUN"), "kind": "network", "evidence_id": evidence_id, "created_at": now_iso(), "created_by": "Local Analyst", "derived_files": []}

    def fail(message: str, code: str) -> dict[str, Any]:
        run.update({"status": "failed", "summary": message, "error": {"code": code, "message": message}, "result": {}})
        register_analysis(ws, case_id, run)
        return run

    try:
        from scapy.utils import PcapNgReader, PcapReader
        from scapy.layers.dns import DNS, DNSQR, DNSRR
        from scapy.layers.inet import ICMP, IP, TCP, UDP
        from scapy.layers.inet6 import IPv6
        from scapy.layers.l2 import ARP, Ether
        from scapy.packet import Raw
    except Exception as exc:  # pragma: no cover
        return fail(f"Scapy is not available: {exc}. Install backend requirements.", "scapy_unavailable")

    warnings: list[str] = []
    flow_map: dict[tuple[Any, ...], dict[str, Any]] = {}
    ip_map: dict[tuple[str, str], dict[str, Any]] = {}
    dns_records: list[dict[str, Any]] = []
    http_records: list[dict[str, Any]] = []
    proto_counts: Counter[str] = Counter()
    app_counts: Counter[str] = Counter()
    unique_ips: set[str] = set()
    total_packets = 0
    total_bytes = 0
    first_time: float | None = None
    last_time: float | None = None
    malformed = 0
    truncated = False
    max_packets = settings.max_pcap_packets

    try:
        magic = path.read_bytes()[:4] if path.stat().st_size >= 4 else b""
        reader = PcapNgReader(str(path)) if magic == b"\x0a\x0d\x0d\x0a" else PcapReader(str(path))
    except Exception as exc:
        return fail(f"Unable to open capture file as PCAP/PCAPNG: {exc}", "pcap_open_failed")

    try:
        with reader as packets:
            for pkt in packets:
                if total_packets >= max_packets:
                    truncated = True
                    warnings.append(f"Packet parsing stopped at the configured limit of {max_packets} packets; results cover only the first {max_packets} packets.")
                    break
                total_packets += 1
                try:
                    pkt_len = len(pkt)
                    pkt_time = float(getattr(pkt, "time", 0) or 0)
                    total_bytes += pkt_len
                    if pkt_time:
                        first_time = pkt_time if first_time is None else min(first_time, pkt_time)
                        last_time = pkt_time if last_time is None else max(last_time, pkt_time)

                    src = dst = None
                    sport = dport = None
                    transport = "OTHER"
                    app = None
                    ip_version = None
                    if IP in pkt:
                        src, dst, ip_version = pkt[IP].src, pkt[IP].dst, 4
                    elif IPv6 in pkt:
                        src, dst, ip_version = pkt[IPv6].src, pkt[IPv6].dst, 6
                    elif ARP in pkt:
                        arp = pkt[ARP]
                        src, dst, transport = str(arp.psrc), str(arp.pdst), "ARP"
                        ip_version = 4
                    else:
                        proto_counts["Non-IP"] += 1
                        continue

                    if TCP in pkt:
                        transport = "TCP"
                        sport, dport = int(pkt[TCP].sport), int(pkt[TCP].dport)
                        flags = str(pkt[TCP].flags)
                    elif UDP in pkt:
                        transport = "UDP"
                        sport, dport = int(pkt[UDP].sport), int(pkt[UDP].dport)
                        flags = None
                    elif ICMP in pkt:
                        transport, flags = "ICMP", None
                    else:
                        flags = None

                    raw_payload = bytes(pkt[Raw].load) if Raw in pkt else b""
                    if DNS in pkt:
                        app = "DNS"
                    elif TCP in pkt and (raw_payload.startswith(HTTP_METHODS) or raw_payload.startswith(b"HTTP/1.")):
                        app = "HTTP"
                    elif TCP in pkt and ((443 in (sport, dport)) or (len(raw_payload) > 5 and raw_payload[0] == 0x16 and raw_payload[1] == 0x03)):
                        app = "TLS"
                    elif TCP in pkt and (22 in (sport, dport)):
                        app = "SSH"
                    elif TCP in pkt:
                        app = "TCP"
                    elif UDP in pkt and (53 in (sport, dport)):
                        app = "DNS"
                    elif UDP in pkt:
                        app = "UDP"
                    elif ARP in pkt:
                        app = "ARP"
                    else:
                        app = transport

                    proto_counts[transport] += 1
                    app_counts[str(app)] += 1
                    if ip_version == 4 or (ip_version == 6 and not (ARP in pkt)):
                        unique_ips.add(src)
                        unique_ips.add(dst)

                    fkey = (src, dst, transport, sport, dport, app)
                    flow = flow_map.get(fkey)
                    if flow is None:
                        flow = {
                            "src": src, "dst": dst, "protocol": transport, "app_protocol": app, "src_port": sport, "dst_port": dport,
                            "packets": 0, "bytes": 0, "first_seen": _ts(pkt_time), "last_seen": _ts(pkt_time), "_first": pkt_time, "_last": pkt_time,
                        }
                        flow_map[fkey] = flow
                    flow["packets"] += 1
                    flow["bytes"] += pkt_len
                    flow["_first"] = min(flow["_first"], pkt_time)
                    flow["_last"] = max(flow["_last"], pkt_time)
                    flow["first_seen"] = _ts(flow["_first"])
                    flow["last_seen"] = _ts(flow["_last"])
                    if flags and transport == "TCP":
                        flow.setdefault("tcp_flags_seen", set()).add(flags)

                    ikey = tuple(sorted((src, dst)))
                    iprel = ip_map.get(ikey)
                    if iprel is None:
                        iprel = {"ip_a": ikey[0], "ip_b": ikey[1], "packets": 0, "bytes": 0, "protocols": set(), "app_protocols": set(), "ports": set(), "first_seen": _ts(pkt_time), "last_seen": _ts(pkt_time), "_first": pkt_time, "_last": pkt_time}
                        ip_map[ikey] = iprel
                    iprel["packets"] += 1
                    iprel["bytes"] += pkt_len
                    iprel["protocols"].add(transport)
                    if app:
                        iprel["app_protocols"].add(str(app))
                    for p in (sport, dport):
                        if p is not None:
                            iprel["ports"].add(int(p))
                    iprel["_first"] = min(iprel["_first"], pkt_time)
                    iprel["_last"] = max(iprel["_last"], pkt_time)
                    iprel["first_seen"] = _ts(iprel["_first"])
                    iprel["last_seen"] = _ts(iprel["_last"])

                    if DNS in pkt and len(dns_records) < 1500:
                        dns = pkt[DNS]
                        qname = None
                        qtype = None
                        try:
                            if dns.qd is not None:
                                qd = dns.qd
                                first_q = qd[0] if isinstance(qd, list) else qd
                                if isinstance(first_q, DNSQR):
                                    qname = clean_text(first_q.qname.decode("utf-8", errors="replace").rstrip("."), max_len=253).lower() if isinstance(first_q.qname, bytes) else clean_text(str(first_q.qname).rstrip("."), max_len=253).lower()
                                    qtype = DNS_TYPES.get(int(first_q.qtype), str(first_q.qtype)) if getattr(first_q, "qtype", None) is not None else None
                        except Exception:
                            pass
                        answers: list[dict[str, str]] = []
                        try:
                            if dns.ancount:
                                records = dns.an if isinstance(dns.an, list) else [dns.an]
                                for rr in records:
                                    if not isinstance(rr, DNSRR):
                                        continue
                                    rtype = DNS_TYPES.get(int(rr.type), str(rr.type))
                                    if rtype == "OPT":
                                        continue
                                    rdata = rr.rdata
                                    if isinstance(rdata, bytes):
                                        rdata = rdata.decode("utf-8", errors="replace")
                                    rrname = rr.rrname
                                    if isinstance(rrname, bytes):
                                        rrname = rrname.decode("utf-8", errors="replace")
                                    answers.append({"name": str(rrname).rstrip("."), "type": rtype, "data": str(rdata).rstrip(".")})
                        except Exception:
                            pass
                        if dns.qr == 0 or answers or (qname and dns.qr == 1):
                            dns_records.append({
                                "time": _ts(pkt_time), "client": src if dns.qr == 0 else dst, "server": dst if dns.qr == 0 else src,
                                "query": qname, "qtype": qtype, "is_response": bool(dns.qr), "rcode": int(dns.rcode) if dns.rcode is not None else None,
                                "answers": answers, "transaction_id": int(dns.id) if dns.id is not None else None,
                            })

                    if app == "HTTP" and raw_payload and len(http_records) < 500:
                        try:
                            head = raw_payload[:4096].decode("latin-1", errors="replace")
                            first_line = head.split("\r\n", 1)[0]
                            if first_line.startswith(("GET ", "POST ", "PUT ", "DELETE ", "HEAD ", "OPTIONS ", "PATCH ", "CONNECT ", "TRACE ")):
                                parts = first_line.split(" ")
                                headers: dict[str, str] = {}
                                for line in head.split("\r\n")[1:]:
                                    if ":" in line:
                                        k, v = line.split(":", 1)
                                        if k.lower() in {"host", "user-agent", "content-type", "content-length", "server", "referer", "authorization", "cookie"}:
                                            headers[k.lower()] = clean_text(v, max_len=300)
                                http_records.append({
                                    "time": _ts(pkt_time), "src": src, "dst": dst, "src_port": sport, "dst_port": dport,
                                    "method": parts[0] if parts else None, "target": clean_text(parts[1], max_len=500) if len(parts) > 1 else None,
                                    "version": parts[2] if len(parts) > 2 else None, "host": headers.get("host"),
                                    "user_agent": headers.get("user-agent"), "headers": headers,
                                })
                        except Exception:
                            pass
                except Exception:
                    malformed += 1
    except Exception as exc:
        return fail(f"Packet parsing failed: {exc}", "pcap_parse_failed")

    conversations: list[dict[str, Any]] = []
    for flow in flow_map.values():
        item = {k: v for k, v in flow.items() if not k.startswith("_")}
        if "tcp_flags_seen" in item:
            item["tcp_flags_seen"] = sorted(str(f) for f in item["tcp_flags_seen"])
        conversations.append(item)
    conversations.sort(key=lambda c: (-c["bytes"], -c["packets"]))
    conversation_total = len(conversations)

    ip_relationships: list[dict[str, Any]] = []
    for rel in ip_map.values():
        item = {k: (sorted(v) if isinstance(v, set) else v) for k, v in rel.items() if not k.startswith("_")}
        ip_relationships.append(item)
    ip_relationships.sort(key=lambda r: (-r["bytes"], -r["packets"]))
    ip_relationship_total = len(ip_relationships)

    if malformed:
        warnings.append(f"{malformed} packet(s) could not be decoded and were skipped.")
    if total_packets == 0:
        warnings.append("The capture contains no readable packets.")
    if len(dns_records) >= 1500:
        warnings.append("DNS record list reached the 1,500-entry display limit.")
    if conversation_total > 1000:
        warnings.append(f"{conversation_total} directional flows observed; the 1,000 largest are shown and imported to timelines.")
    if ip_relationship_total > 500:
        warnings.append(f"{ip_relationship_total} IP pairs observed; the 500 largest are shown.")

    time_range = {"start": _ts(first_time), "end": _ts(last_time)} if first_time is not None else None
    duration_seconds = round((last_time - first_time), 6) if first_time is not None and last_time is not None else None
    result = {
        "summary": {
            "total_packets": total_packets, "total_bytes": total_bytes, "time_range": time_range, "duration_seconds": duration_seconds,
            "unique_ip_count": len(unique_ips), "unique_ips": sorted(unique_ips)[:200], "flow_count": conversation_total,
            "displayed_flows": min(conversation_total, 1000), "ip_relationship_count": ip_relationship_total,
            "protocols": dict(proto_counts.most_common()), "app_protocols": dict(app_counts.most_common()),
            "dns_record_count": len(dns_records), "http_request_count": len(http_records), "malformed_packets": malformed, "truncated": truncated,
        },
        "conversations": conversations[:1000], "ip_relationships": ip_relationships[:500],
        "dns_records": dns_records, "http_requests": http_records, "warnings": warnings,
        "analysed_artifact": "working_copy (read-only); original capture preserved unmodified",
        "timeline_candidates": min(conversation_total, 1000),
        "parser": {"name": "Scapy PcapReader/PcapNgReader", "max_packets": max_packets},
    }
    proto_text = ", ".join(f"{k} {v}" for k, v in proto_counts.most_common(4)) or "no packets"
    summary = f"{total_packets} packets · {total_bytes} bytes · {len(unique_ips)} unique IP(s) · {conversation_total} flow(s) · {len(dns_records)} DNS record(s) · {len(http_records)} HTTP request(s) · {proto_text}"
    status = "completed" if total_packets > 0 else "partial"
    run.update({"status": status, "summary": summary, "result": result})
    register_analysis(ws, case_id, run)
    return run
