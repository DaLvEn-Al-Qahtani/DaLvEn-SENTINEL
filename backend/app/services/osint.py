"""OSINT collection against public sources.

Every provider result records its source, collection timestamp, verification status,
confidence and reliability. Network errors are reported as errors; this module never
fabricates or upgrades a result that was not actually retrieved.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import socket
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import httpx

from ..audit import log_error, log_operation
from ..config import Settings
from ..errors import SentinelError, ValidationError
from ..schemas import OSINTLookup, OSINTReview
from ..storage import Workspace
from ..utils import clean_multiline, clean_text, new_id, normalize_identifier, now_iso, parse_dt, unique_clean
from .timeline import add_event, normalize_key

USER_AGENT = "DaLvEn-SENTINEL/1.0 (local forensic workstation; authorized OSINT lookup)"
DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
EMAIL_LOCAL_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}$")
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,38}$")


# ---------------------------------------------------------------------------
# Input validation / normalisation
# ---------------------------------------------------------------------------

def _normalize_domain(raw: str) -> str:
    value = clean_text(raw, max_len=300).lower().rstrip(".")
    if value.startswith(("http://", "https://")):
        value = urlsplit(value).hostname or ""
    if not value or any(ch in value for ch in " /\\@?#:*[]"):
        raise ValidationError("Enter a valid domain name, for example example.com")
    try:
        ascii_domain = value.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ValidationError("Domain name cannot be converted to valid IDNA form")
    if len(ascii_domain) > 253 or "." not in ascii_domain:
        raise ValidationError("Domain must contain at least one dot and be at most 253 characters")
    labels = ascii_domain.split(".")
    if any(not DOMAIN_LABEL_RE.match(label) for label in labels):
        raise ValidationError("Domain contains invalid label syntax")
    if labels[-1].isdigit():
        raise ValidationError("Top-level domain cannot be entirely numeric")
    if ascii_domain in {"localhost.localdomain"} or ascii_domain.endswith(".local") or ascii_domain.endswith(".internal"):
        raise ValidationError("Local and internal hostnames are not valid public OSINT targets")
    return ascii_domain


def _normalize_ip(raw: str) -> str:
    try:
        ip = ipaddress.ip_address(clean_text(raw, max_len=100))
    except ValueError:
        raise ValidationError("Enter a valid IPv4 or IPv6 address")
    if not ip.is_global or ip.is_multicast:
        raise ValidationError("Only globally routable public IP addresses are accepted for OSINT lookups")
    return str(ip)


def _normalize_email(raw: str) -> str:
    value = clean_text(raw, max_len=300)
    if value.lower().startswith("mailto:"):
        value = value[7:]
    if value.count("@") != 1:
        raise ValidationError("Enter a valid email address")
    local, domain = value.rsplit("@", 1)
    if not local or not EMAIL_LOCAL_RE.match(local) or local.startswith(".") or local.endswith(".") or ".." in local:
        raise ValidationError("Email local part contains invalid syntax")
    return f"{local}@{_normalize_domain(domain)}"


def _normalize_username(raw: str) -> str:
    value = clean_text(raw, max_len=80).lstrip("@")
    if not USERNAME_RE.match(value):
        raise ValidationError("Username must be 1–39 characters: letters, digits, underscore, dot or hyphen, starting with a letter or digit")
    return value


def _validate_public_url(raw: str) -> tuple[str, str, int]:
    value = clean_text(raw, max_len=2000)
    if not value:
        raise ValidationError("Enter a URL beginning with http:// or https://")
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise ValidationError(f"Malformed URL: {exc}") from exc
    if parts.scheme.lower() not in {"http", "https"}:
        raise ValidationError("Only http:// and https:// URLs can be analysed")
    if parts.username or parts.password:
        raise ValidationError("URLs containing embedded credentials are not accepted")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise ValidationError("URL has no hostname")
    try:
        port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    except ValueError:
        raise ValidationError("URL contains an invalid port")
    if port not in {80, 443, 8080, 8443}:
        raise ValidationError("For safety, URL analysis is restricted to ports 80, 443, 8080 and 8443")
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith((".local", ".internal", ".localhost")):
        raise ValidationError("Local and private hosts cannot be fetched")
    return value, host, port


def normalize_target(module: str, raw: str) -> str:
    target = clean_text(raw, max_len=500)
    if module in {"domain", "certificates"}:
        return _normalize_domain(target)
    if module == "ip":
        return _normalize_ip(target)
    if module == "email":
        return _normalize_email(target)
    if module == "username":
        return _normalize_username(target)
    if module == "url":
        validate_url_target(target)
        return target
    raise ValidationError(f"Unsupported OSINT module: {module}")


def validate_url_target(url: str) -> None:
    value, host, _ = _validate_public_url(url)
    _ensure_public_host(host)


def _resolve_host_ips(host: str, port: int = 443) -> list[str]:
    """Resolve all addresses for SSRF checks; raises ValidationError on failure."""
    try:
        ipaddress.ip_address(host)
        return [host]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValidationError(f"Host '{host}' could not be resolved: {exc}") from exc
    return sorted({info[4][0] for info in infos})


def _ensure_public_host(host: str, port: int = 443, allow_private: bool = False) -> list[str]:
    addresses = _resolve_host_ips(host, port)
    if not addresses:
        raise ValidationError(f"Host '{host}' did not resolve to any address")
    for addr in addresses:
        ip = ipaddress.ip_address(addr.split("%")[0])
        if not allow_private and not ip.is_global:
            raise ValidationError(f"Refusing to fetch '{host}': it resolves to non-public address {addr}")
    return addresses


# ---------------------------------------------------------------------------
# Result builders
# ---------------------------------------------------------------------------

RELIABILITY_NOTES = {
    "high": "Authoritative registry, DNS, RDAP, certificate transparency or first-party public API response.",
    "medium": "Third-party public API or direct HTTP observation; useful but requires corroboration.",
    "low": "Heuristic or weak indicator; never sufficient on its own.",
}


def _source_result(
    *, provider: str, source_url: str | None, collected_at: str, status: str, reliability: str,
    data: Any = None, summary: str = "", confidence: int | None = None, verification_status: str = "unverified",
    error: str | None = None, caveat: str | None = None, duration_ms: int = 0,
) -> dict[str, Any]:
    return {
        "provider": provider,
        "source_url": source_url,
        "collected_at": collected_at,
        "status": status,  # success | not_found | error | skipped
        "verification_status": verification_status if status in {"success", "not_found"} else "not_verified",
        "confidence": confidence if status in {"success", "not_found"} else None,
        "reliability": reliability,
        "reliability_note": RELIABILITY_NOTES.get(reliability, ""),
        "summary": summary,
        "data": data,
        "error": error,
        "caveat": caveat,
        "duration_ms": duration_ms,
    }


def _http(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(timeout, connect=min(6.0, timeout)), follow_redirects=True, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"})


def _exc_text(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "Request timed out"
    if isinstance(exc, httpx.ConnectError):
        return f"Connection failed: {exc}"
    return f"{exc.__class__.__name__}: {exc}"


# ---------------------------------------------------------------------------
# DNS
# ---------------------------------------------------------------------------

def _resolver(timeout: float):
    import dns.resolver
    resolver = dns.resolver.Resolver(configure=True)
    resolver.timeout = min(5.0, timeout)
    resolver.lifetime = max(4.0, min(timeout, 10.0))
    return resolver


def _dns_records(domain: str, timeout: float) -> tuple[dict[str, list[Any]], dict[str, str], bool]:
    """Return (records, errors, nxdomain)."""
    import dns.exception
    import dns.resolver

    resolver = _resolver(timeout)
    records: dict[str, list[Any]] = {}
    errors: dict[str, str] = {}
    nxdomain = False
    for rtype in ("A", "AAAA", "MX", "NS", "TXT", "CNAME", "SOA"):
        try:
            answer = resolver.resolve(domain, rtype, raise_on_no_answer=False)
            values: list[Any] = []
            if answer.rrset is not None:
                for rdata in answer:
                    if rtype in {"A", "AAAA"}:
                        values.append(rdata.to_text())
                    elif rtype == "MX":
                        values.append({"preference": int(rdata.preference), "exchange": rdata.exchange.to_text().rstrip(".").lower()})
                    elif rtype in {"NS", "CNAME"}:
                        values.append(rdata.target.to_text().rstrip(".").lower() if hasattr(rdata, "target") else rdata.to_text().rstrip(".").lower())
                    elif rtype == "TXT":
                        try:
                            values.append(b"".join(rdata.strings).decode("utf-8", errors="replace"))
                        except Exception:
                            values.append(rdata.to_text().strip('"'))
                    elif rtype == "SOA":
                        values.append({"mname": rdata.mname.to_text().rstrip("."), "rname": rdata.rname.to_text().rstrip("."), "serial": int(rdata.serial), "refresh": int(rdata.refresh), "retry": int(rdata.retry), "expire": int(rdata.expire), "minimum": int(rdata.minimum)})
            if values:
                records[rtype] = values
        except dns.resolver.NXDOMAIN:
            nxdomain = True
            break
        except dns.resolver.NoAnswer:
            continue
        except dns.resolver.NoNameservers as exc:
            errors[rtype] = "No nameservers available to answer the query"
        except dns.exception.Timeout:
            errors[rtype] = "DNS query timed out"
        except dns.exception.DNSException as exc:
            errors[rtype] = f"{exc.__class__.__name__}: {exc}"
        except Exception as exc:
            errors[rtype] = str(exc)
    return records, errors, nxdomain


def _dns_provider(domain: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    indicators: list[dict[str, str]] = []
    try:
        records, errors, nxdomain = _dns_records(domain, timeout)
    except Exception as exc:
        return _source_result(provider="DNS records", source_url=f"dns://system-resolver/{domain}", collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="DNS resolution failed", duration_ms=int((time.perf_counter() - started) * 1000)), []
    parts = [f"{k}: {len(v)}" for k, v in records.items()]
    if nxdomain:
        return _source_result(provider="DNS records", source_url=f"dns://system-resolver/{domain}", collected_at=collected, status="not_found", reliability="high", data={"records": {}, "errors": errors, "nxdomain": True}, summary="NXDOMAIN — the domain does not exist according to the configured resolver", confidence=80, duration_ms=int((time.perf_counter() - started) * 1000)), []
    if not records and errors:
        return _source_result(provider="DNS records", source_url=f"dns://system-resolver/{domain}", collected_at=collected, status="error", reliability="high", data={"records": {}, "errors": errors}, error="; ".join(f"{k}: {v}" for k, v in errors.items()), summary="No DNS answer could be retrieved", duration_ms=int((time.perf_counter() - started) * 1000)), []
    for addr in records.get("A", []) + records.get("AAAA", []):
        indicators.append({"type": "ip_address", "value": str(addr), "label": "DNS A/AAAA record"})
    for name in records.get("NS", []):
        indicators.append({"type": "domain", "value": str(name).lower(), "label": "DNS NS record"})
    for item in records.get("CNAME", []):
        indicators.append({"type": "domain", "value": str(item).lower(), "label": "DNS CNAME target"})
    for item in records.get("MX", []):
        indicators.append({"type": "domain", "value": str(item["exchange"]).lower(), "label": "DNS MX exchange"})
    for txt in records.get("TXT", []):
        for token in re.findall(r"(?:https?://)?(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,24}", txt):
            token = token.lower().rstrip(".")
            if token != domain:
                indicators.append({"type": "domain", "value": token, "label": "Domain referenced in DNS TXT record"})
        for mail in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}", txt):
            indicators.append({"type": "email", "value": mail.lower(), "label": "Email referenced in DNS TXT record"})
    summary = "DNS records retrieved — " + (", ".join(parts) if parts else "no records")
    if errors:
        summary += f" ({len(errors)} query error(s))"
    status = "success" if records else "not_found"
    return _source_result(provider="DNS records", source_url=f"dns://system-resolver/{domain}", collected_at=collected, status=status, reliability="high", data={"records": records, "errors": errors, "nxdomain": False}, summary=summary, confidence=92 if records else 60, caveat=("Some record types failed: " + "; ".join(f"{k}: {v}" for k, v in errors.items())) if errors else None, duration_ms=int((time.perf_counter() - started) * 1000)), indicators


# ---------------------------------------------------------------------------
# WHOIS (raw TCP/43)
# ---------------------------------------------------------------------------

def _whois_query(server: str, query: str, timeout: float) -> str:
    if not re.fullmatch(r"[A-Za-z0-9.-]+", server) or server.startswith(("-", ".")):
        raise ValueError("Invalid WHOIS server hostname")
    sock = socket.create_connection((server, 43), timeout=timeout)
    try:
        sock.settimeout(timeout)
        sock.sendall((query + "\r\n").encode("ascii", errors="ignore"))
        chunks: list[bytes] = []
        total = 0
        while total < 262144:
            data = sock.recv(8192)
            if not data:
                break
            chunks.append(data)
            total += len(data)
        return b"".join(chunks).decode("utf-8", errors="replace")
    finally:
        sock.close()


def _whois_server_for(tld: str, timeout: float) -> str | None:
    if tld in {"com", "net"}:
        return "whois.verisign-grs.com"
    iana = _whois_query("whois.iana.org", tld, timeout)
    match = re.search(r"(?im)^whois:\s*(\S+)", iana)
    return match.group(1).strip().lower() if match else None


def _parse_whois(text: str) -> dict[str, Any]:
    fields: dict[str, list[str]] = {}
    for line in text.splitlines():
        if ":" not in line or line.lstrip().startswith(("%", "#", ">>>")):
            continue
        key, _, value = line.partition(":")
        key = re.sub(r"\s+", " ", key.strip().lower())
        value = value.strip()
        if key and value and len(fields.get(key, [])) < 25:
            fields.setdefault(key, []).append(value)
    keys_of_interest = {
        "registrar": "registrar", "registrar whois server": "whois_server", "registrant organization": "registrant_organization",
        "registrant name": "registrant_name", "registrant country": "registrant_country", "registrant email": "registrant_email",
        "creation date": "created", "created": "created", "created on": "created", "registry expiry date": "expires", "expiration date": "expires",
        "registrar registration expiration date": "expires", "expires on": "expires", "updated date": "updated", "last updated": "updated",
        "last modified": "updated", "name server": "name_servers", "nserver": "name_servers",
        "domain status": "status", "status": "status", "dnssec": "dnssec", "registrant": "registrant_name",
    }
    parsed: dict[str, Any] = {}
    for key, label in keys_of_interest.items():
        if key not in fields:
            continue
        if label in {"name_servers", "status"}:
            parsed.setdefault(label, [])
            for v in fields[key]:
                if v not in parsed[label]:
                    parsed[label].append(v[:200])
        elif label not in parsed:
            parsed[label] = fields[key][0][:300]
    if isinstance(parsed.get("name_servers"), list):
        parsed["name_servers"] = sorted({ns.split()[0].lower().rstrip(".") for ns in parsed["name_servers"] if ns.strip()})[:20]
    return parsed


def _whois_provider(domain: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    tld = domain.rsplit(".", 1)[-1]
    indicators: list[dict[str, str]] = []
    source_url = f"whois://whois.iana.org/{domain}"
    try:
        server = _whois_server_for(tld, timeout)
        if not server:
            return _source_result(provider="WHOIS", source_url=source_url, collected_at=collected, status="error", reliability="high", error=f"No WHOIS referral server is published by IANA for .{tld}", summary="WHOIS server not found", duration_ms=int((time.perf_counter() - started) * 1000)), []
        source_url = f"whois://{server}/{domain}"
        text = _whois_query(server, domain, timeout)
        lower = text.lower()
        not_found_markers = ("no match for", "not found", "no data found", "no entries found", "domain not found", "no object found", "status: free")
        combined = text
        referral = None
        for pattern in (r"(?im)^Registrar WHOIS Server:\s*(\S+)", r"(?im)^whois:\s*(\S+)", r"(?im)^ReferralServer:\s*whois://(\S+)"):
            m = re.search(pattern, combined)
            if m:
                referral = m.group(1).strip().lower()
                break
        if referral and referral != server and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", referral):
            try:
                referred_text = _whois_query(referral, domain, timeout)
                if referred_text.strip():
                    combined = referred_text
                    source_url = f"whois://{referral}/{domain}"
            except Exception:
                pass  # registry response is still valid; note below
        lower = combined.lower()
        if any(marker in lower for marker in not_found_markers) and not re.search(r"(?im)^\s*(registrar|creation date|created):", combined):
            return _source_result(provider="WHOIS", source_url=source_url, collected_at=collected, status="not_found", reliability="high", data={"raw_excerpt": combined[:1500]}, summary="No registration record found (registry returned no match)", confidence=80, duration_ms=int((time.perf_counter() - started) * 1000)), []
        parsed = _parse_whois(combined)
        if not parsed:
            return _source_result(provider="WHOIS", source_url=source_url, collected_at=collected, status="error", reliability="high", data={"raw_excerpt": combined[:1500]}, error="WHOIS response did not contain recognised fields", summary="WHOIS response could not be parsed", duration_ms=int((time.perf_counter() - started) * 1000)), []
        parsed["raw_excerpt"] = combined[:4000]
        if parsed.get("registrar"):
            indicators.append({"type": "organization", "value": str(parsed["registrar"]), "label": "WHOIS registrar"})
        for ns in parsed.get("name_servers") or []:
            indicators.append({"type": "domain", "value": ns, "label": "WHOIS name server"})
        for mail in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}", combined)[:10]:
            indicators.append({"type": "email", "value": mail.lower(), "label": "WHOIS contact email (may be redacted)"})
        summary_bits = [f"{k}: {parsed[k]}" for k in ("registrar", "created", "expires", "updated") if parsed.get(k)]
        if parsed.get("name_servers"):
            summary_bits.append(f"{len(parsed['name_servers'])} name server(s)")
        return _source_result(provider="WHOIS", source_url=source_url, collected_at=collected, status="success", reliability="high", data=parsed, summary="WHOIS — " + (" · ".join(summary_bits) if summary_bits else "registration fields retrieved"), confidence=85, caveat="WHOIS registrant details are frequently redacted for privacy; absence of data is not evidence of concealment.", duration_ms=int((time.perf_counter() - started) * 1000)), indicators
    except Exception as exc:
        return _source_result(provider="WHOIS", source_url=source_url, collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="WHOIS query failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


# ---------------------------------------------------------------------------
# Certificates (crt.sh)
# ---------------------------------------------------------------------------

def _certificates_provider(domain: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    url = f"https://crt.sh/?q=%25.{quote(domain)}&output=json"
    indicators: list[dict[str, str]] = []
    try:
        with _http(max(timeout, 20.0)) as client:
            resp = client.get(url)
        duration = int((time.perf_counter() - started) * 1000)
        if resp.status_code in {404}:
            return _source_result(provider="Certificate Transparency (crt.sh)", source_url=url, collected_at=collected, status="not_found", reliability="high", summary="No certificate records returned by crt.sh", confidence=60, duration_ms=duration), []
        if resp.status_code != 200:
            return _source_result(provider="Certificate Transparency (crt.sh)", source_url=url, collected_at=collected, status="error", reliability="high", error=f"crt.sh returned HTTP {resp.status_code}", summary=f"crt.sh query failed (HTTP {resp.status_code})", duration_ms=duration), []
        try:
            raw = resp.json()
        except Exception as exc:
            return _source_result(provider="Certificate Transparency (crt.sh)", source_url=url, collected_at=collected, status="error", reliability="high", error=f"crt.sh returned non-JSON content: {exc}", summary="crt.sh response could not be parsed", duration_ms=duration), []
        if not isinstance(raw, list) or not raw:
            return _source_result(provider="Certificate Transparency (crt.sh)", source_url=url, collected_at=collected, status="not_found", reliability="high", data={"certificates": []}, summary="crt.sh returned no certificates for this domain", confidence=60, duration_ms=duration), []
        certs: list[dict[str, Any]] = []
        names: set[str] = set()
        for entry in raw[:400]:
            if not isinstance(entry, dict):
                continue
            cn = str(entry.get("common_name") or "")
            nv = [n.strip().lower().lstrip("*.") for n in str(entry.get("name_value") or "").splitlines() if n.strip()]
            for n in nv:
                if n:
                    names.add(n)
            certs.append({
                "id": entry.get("id"), "common_name": cn, "name_value": sorted(set(nv)), "issuer_name": entry.get("issuer_name"),
                "not_before": entry.get("not_before"), "not_after": entry.get("not_after"), "serial_number": entry.get("serial_number"),
                "entry_timestamp": entry.get("entry_timestamp"), "result_count": len(raw),
            })
        certs.sort(key=lambda c: str(c.get("not_before") or ""), reverse=True)
        certs = certs[:50]
        for name in sorted(names)[:100]:
            if name and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", name):
                indicators.append({"type": "domain", "value": name, "label": "Name in certificate transparency log"})
        issuers = sorted({str(c["issuer_name"]) for c in certs if c.get("issuer_name")})
        return _source_result(provider="Certificate Transparency (crt.sh)", source_url=url, collected_at=collected, status="success", reliability="high", data={"total_entries": len(raw), "certificates": certs, "unique_names": sorted(names)[:200], "issuers": issuers[:20]}, summary=f"{len(raw)} log entr{'y' if len(raw) == 1 else 'ies'} · {len(names)} unique name(s) · {len(issuers)} issuer(s); latest 50 shown", confidence=85, caveat="Certificate Transparency names show certificates logged for a domain; they do not prove current ownership or active use.", duration_ms=duration), indicators
    except Exception as exc:
        return _source_result(provider="Certificate Transparency (crt.sh)", source_url=url, collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="crt.sh query failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


# ---------------------------------------------------------------------------
# IP providers
# ---------------------------------------------------------------------------

def _reverse_dns_provider(ip: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    import dns.exception
    import dns.resolver
    started = time.perf_counter()
    collected = now_iso()
    indicators: list[dict[str, str]] = []
    try:
        resolver = _resolver(timeout)
        try:
            answer = resolver.resolve_address(ip)
            names = [rdata.to_text().rstrip(".").lower() for rdata in answer]
            ptr = ipaddress.ip_address(ip).reverse_pointer
        except dns.resolver.NXDOMAIN:
            return _source_result(provider="Reverse DNS (PTR)", source_url=f"dns://system-resolver/{ipaddress.ip_address(ip).reverse_pointer}", collected_at=collected, status="not_found", reliability="high", data={"ptr_names": []}, summary="No PTR record found", confidence=70, duration_ms=int((time.perf_counter() - started) * 1000)), []
        except dns.resolver.NoAnswer:
            return _source_result(provider="Reverse DNS (PTR)", source_url=f"dns://system-resolver/{ipaddress.ip_address(ip).reverse_pointer}", collected_at=collected, status="not_found", reliability="high", data={"ptr_names": []}, summary="No PTR record found", confidence=70, duration_ms=int((time.perf_counter() - started) * 1000)), []
        for name in names:
            if re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", name):
                indicators.append({"type": "domain", "value": name, "label": "Reverse DNS PTR name"})
        return _source_result(provider="Reverse DNS (PTR)", source_url=f"dns://system-resolver/{ptr}", collected_at=collected, status="success", reliability="high", data={"ptr_names": names}, summary="PTR — " + ", ".join(names), confidence=85, caveat="PTR records are controlled by the IP holder and may not reflect current use.", duration_ms=int((time.perf_counter() - started) * 1000)), indicators
    except Exception as exc:
        return _source_result(provider="Reverse DNS (PTR)", source_url=f"dns://system-resolver/{ip}", collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="Reverse DNS query failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


def _rdap_ip_provider(ip: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    url = f"https://rdap.org/ip/{quote(ip)}"
    indicators: list[dict[str, str]] = []
    try:
        with _http(timeout) as client:
            resp = client.get(url)
        duration = int((time.perf_counter() - started) * 1000)
        final_url = str(resp.url)
        if resp.status_code == 404:
            return _source_result(provider="RDAP (IP registration)", source_url=final_url, collected_at=collected, status="not_found", reliability="high", summary="No RDAP registration object found", confidence=65, duration_ms=duration), []
        if resp.status_code != 200:
            return _source_result(provider="RDAP (IP registration)", source_url=final_url, collected_at=collected, status="error", reliability="high", error=f"RDAP service returned HTTP {resp.status_code}", summary=f"RDAP lookup failed (HTTP {resp.status_code})", duration_ms=duration), []
        raw = resp.json()
        entities = []
        for ent in (raw.get("entities") or [])[:20]:
            if not isinstance(ent, dict):
                continue
            names: list[str] = []
            for item in (ent.get("vcardArray") or [None, []])[1] if isinstance(ent.get("vcardArray"), list) and len(ent.get("vcardArray")) > 1 else []:
                if isinstance(item, list) and len(item) >= 4 and item[0] in {"fn", "org"}:
                    val = item[3]
                    names.append(" ".join(str(x) for x in val) if isinstance(val, list) else str(val))
            entities.append({"handle": ent.get("handle"), "roles": ent.get("roles") or [], "names": names[:4]})
            for name in names[:2]:
                clean = clean_text(name, max_len=200)
                if len(clean) >= 2:
                    indicators.append({"type": "organization", "value": clean, "label": "RDAP entity name"})
        data = {
            "handle": raw.get("handle"), "name": raw.get("name"), "type": raw.get("type"), "country": raw.get("country"),
            "start_address": raw.get("startAddress"), "end_address": raw.get("endAddress"), "ip_version": raw.get("ipVersion"),
            "parent_handle": raw.get("parentHandle"), "status": raw.get("status") or [], "entities": entities,
            "events": [{"action": e.get("eventAction"), "date": e.get("eventDate")} for e in (raw.get("events") or [])[:20] if isinstance(e, dict)],
            "remarks": [r.get("description") for r in (raw.get("remarks") or [])[:5] if isinstance(r, dict)],
            "rdap_conformance": raw.get("rdapConformance") or [],
        }
        for event in data["events"]:
            if isinstance(event.get("date"), str):
                try:
                    event["date"] = parse_dt(event["date"], field_name="RDAP event date").isoformat().replace("+00:00", "Z")
                except ValueError:
                    pass
        bits = [b for b in [data.get("name"), data.get("handle"), data.get("country"), data.get("start_address") and f"{data.get('start_address')} – {data.get('end_address')}"] if b]
        return _source_result(provider="RDAP (IP registration)", source_url=final_url, collected_at=collected, status="success", reliability="high", data=data, summary="RDAP — " + " · ".join(bits), confidence=90, duration_ms=duration), indicators
    except Exception as exc:
        return _source_result(provider="RDAP (IP registration)", source_url=url, collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="RDAP lookup failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


def _ip_geo_provider(ip: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    url = f"https://ipwho.is/{quote(ip)}"
    indicators: list[dict[str, str]] = []
    try:
        with _http(timeout) as client:
            resp = client.get(url)
        duration = int((time.perf_counter() - started) * 1000)
        if resp.status_code != 200:
            return _source_result(provider="IP geolocation & ASN (ipwho.is)", source_url=url, collected_at=collected, status="error", reliability="medium", error=f"ipwho.is returned HTTP {resp.status_code}", summary=f"Geolocation lookup failed (HTTP {resp.status_code})", duration_ms=duration), []
        raw = resp.json()
        if not raw.get("success", False):
            return _source_result(provider="IP geolocation & ASN (ipwho.is)", source_url=url, collected_at=collected, status="not_found", reliability="medium", data={"message": raw.get("message")}, summary=f"ipwho.is: {raw.get('message') or 'no result'}", confidence=40, duration_ms=duration), []
        conn = raw.get("connection") or {}
        tz = raw.get("timezone") or {}
        data = {
            "ip": raw.get("ip"), "type": raw.get("type"), "continent": raw.get("continent"), "country": raw.get("country"),
            "country_code": raw.get("country_code"), "region": raw.get("region"), "city": raw.get("city"),
            "latitude": raw.get("latitude"), "longitude": raw.get("longitude"), "postal": raw.get("postal"),
            "asn": conn.get("asn"), "asn_org": conn.get("org"), "isp": conn.get("isp"), "connection_domain": conn.get("domain"),
            "timezone": tz.get("id"), "utc_offset": tz.get("utc"),
        }
        for value, label in [(conn.get("org"), "ASN organisation"), (conn.get("isp"), "ISP")]:
            if value:
                indicators.append({"type": "organization", "value": clean_text(str(value), max_len=200), "label": label})
        if conn.get("domain"):
            indicators.append({"type": "domain", "value": str(conn["domain"]).lower(), "label": "ISP / connection domain"})
        summary = f"Geolocation — {', '.join(str(x) for x in [data.get('city'), data.get('region'), data.get('country')] if x) or 'unknown'} · ASN {data.get('asn') or 'n/a'} ({data.get('asn_org') or data.get('isp') or 'unknown organisation'})"
        if data.get("latitude") is None or data.get("longitude") is None:
            summary = "Geolocation returned no coordinates · " + summary
        return _source_result(provider="IP geolocation & ASN (ipwho.is)", source_url=url, collected_at=collected, status="success", reliability="medium", data=data, summary=summary, confidence=65, caveat="IP geolocation is approximate (city/region level) and can reflect VPNs, proxies or NAT. It must never be treated as a person's actual location.", duration_ms=duration), indicators
    except Exception as exc:
        return _source_result(provider="IP geolocation & ASN (ipwho.is)", source_url=url, collected_at=collected, status="error", reliability="medium", error=_exc_text(exc), summary="Geolocation lookup failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


# ---------------------------------------------------------------------------
# Email, username, URL providers
# ---------------------------------------------------------------------------

def _mx_provider(email: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    import dns.exception
    import dns.resolver
    started = time.perf_counter()
    collected = now_iso()
    domain = email.rsplit("@", 1)[1]
    url = f"dns://system-resolver/MX/{domain}"
    indicators: list[dict[str, str]] = []
    try:
        resolver = _resolver(timeout)
        try:
            answer = resolver.resolve(domain, "MX")
            records = sorted([{"preference": int(r.preference), "exchange": r.exchange.to_text().rstrip(".").lower()} for r in answer], key=lambda x: x["preference"])
        except dns.resolver.NXDOMAIN:
            return _source_result(provider="Mail exchanger (MX) records", source_url=url, collected_at=collected, status="not_found", reliability="high", data={"domain": domain, "mx_records": []}, summary=f"Domain {domain} does not exist (NXDOMAIN)", confidence=85, duration_ms=int((time.perf_counter() - started) * 1000)), []
        except dns.resolver.NoAnswer:
            return _source_result(provider="Mail exchanger (MX) records", source_url=url, collected_at=collected, status="not_found", reliability="high", data={"domain": domain, "mx_records": []}, summary=f"No MX records published for {domain}", confidence=75, caveat="Absence of MX records does not by itself prove the email address is invalid; check the domain's A/AAAA fallback if needed.", duration_ms=int((time.perf_counter() - started) * 1000)), []
        for rec in records:
            indicators.append({"type": "domain", "value": rec["exchange"], "label": "Email domain MX exchange"})
        return _source_result(provider="Mail exchanger (MX) records", source_url=url, collected_at=collected, status="success", reliability="high", data={"domain": domain, "mx_records": records}, summary="MX — " + ", ".join(f"{r['exchange']} ({r['preference']})" for r in records), confidence=88, caveat="MX records show where the domain accepts mail; they do not prove that a specific mailbox exists.", duration_ms=int((time.perf_counter() - started) * 1000)), indicators
    except Exception as exc:
        return _source_result(provider="Mail exchanger (MX) records", source_url=url, collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="MX lookup failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


def _gravatar_provider(email: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    digest = hashlib.md5(email.strip().lower().encode("utf-8")).hexdigest()
    url = f"https://www.gravatar.com/avatar/{digest}?d=404"
    try:
        with _http(timeout) as client:
            resp = client.get(url)
        duration = int((time.perf_counter() - started) * 1000)
        if resp.status_code == 404:
            return _source_result(provider="Gravatar avatar indicator", source_url=f"https://gravatar.com/{digest}", collected_at=collected, status="not_found", reliability="low", data={"md5_hash": digest, "avatar_found": False, "http_status": 404}, summary="No Gravatar avatar associated with this email hash", confidence=35, caveat="Many people have no Gravatar; absence is weak evidence only.", duration_ms=duration), []
        if resp.status_code == 200:
            return _source_result(provider="Gravatar avatar indicator", source_url=f"https://gravatar.com/{digest}", collected_at=collected, status="success", reliability="low", data={"md5_hash": digest, "avatar_found": True, "http_status": 200, "content_type": resp.headers.get("content-type"), "content_length": len(resp.content)}, summary="Gravatar avatar found for this email hash (weak account-existence indicator)", confidence=45, caveat="A Gravatar match only shows an avatar exists for the hash; it does not confirm who owns the email address.", duration_ms=duration), []
        return _source_result(provider="Gravatar avatar indicator", source_url=f"https://gravatar.com/{digest}", collected_at=collected, status="error", reliability="low", error=f"Gravatar returned HTTP {resp.status_code}", summary=f"Gravatar check failed (HTTP {resp.status_code})", duration_ms=duration), []
    except Exception as exc:
        return _source_result(provider="Gravatar avatar indicator", source_url=f"https://www.gravatar.com/avatar/{digest}?d=404", collected_at=collected, status="error", reliability="low", error=_exc_text(exc), summary="Gravatar check failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


def _github_provider(username: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    url = f"https://api.github.com/users/{quote(username)}"
    indicators: list[dict[str, str]] = []
    try:
        with _http(timeout) as client:
            resp = client.get(url, headers={"Accept": "application/vnd.github+json"})
        duration = int((time.perf_counter() - started) * 1000)
        if resp.status_code == 404:
            return _source_result(provider="GitHub public user API", source_url=url, collected_at=collected, status="not_found", reliability="high", data={"exists": False}, summary=f"No GitHub user named '{username}' was returned at collection time", confidence=75, duration_ms=duration), []
        if resp.status_code == 403 or resp.status_code == 429:
            return _source_result(provider="GitHub public user API", source_url=url, collected_at=collected, status="error", reliability="high", error=f"GitHub API rate limit or access restriction (HTTP {resp.status_code})", summary=f"GitHub lookup blocked (HTTP {resp.status_code})", duration_ms=duration), []
        if resp.status_code != 200:
            return _source_result(provider="GitHub public user API", source_url=url, collected_at=collected, status="error", reliability="high", error=f"GitHub API returned HTTP {resp.status_code}", summary=f"GitHub lookup failed (HTTP {resp.status_code})", duration_ms=duration), []
        raw = resp.json()
        data = {k: raw.get(k) for k in ("login", "id", "name", "company", "blog", "location", "bio", "public_repos", "public_gists", "followers", "following", "created_at", "updated_at", "html_url", "avatar_url")}
        indicators.append({"type": "url", "value": data.get("html_url") or f"https://github.com/{username}", "label": "GitHub profile"})
        if data.get("blog") and str(data["blog"]).startswith(("http://", "https://")):
            indicators.append({"type": "url", "value": str(data["blog"]), "label": "Website listed on GitHub profile"})
        return _source_result(provider="GitHub public user API", source_url=url, collected_at=collected, status="success", reliability="high", data=data, summary=f"GitHub profile found: {data.get('login')} ({data.get('name') or 'no display name'}) · {data.get('public_repos', 0)} public repos", confidence=80, caveat="A GitHub account exists for this username. This does not establish that the account belongs to any particular person.", duration_ms=duration), indicators
    except Exception as exc:
        return _source_result(provider="GitHub public user API", source_url=url, collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="GitHub lookup failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


def _gitlab_provider(username: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    url = f"https://gitlab.com/api/v4/users?username={quote(username)}"
    indicators: list[dict[str, str]] = []
    try:
        with _http(timeout) as client:
            resp = client.get(url)
        duration = int((time.perf_counter() - started) * 1000)
        if resp.status_code != 200:
            return _source_result(provider="GitLab public users API", source_url=url, collected_at=collected, status="error", reliability="high", error=f"GitLab API returned HTTP {resp.status_code}", summary=f"GitLab lookup failed (HTTP {resp.status_code})", duration_ms=duration), []
        raw = resp.json()
        if not isinstance(raw, list) or not raw:
            return _source_result(provider="GitLab public users API", source_url=url, collected_at=collected, status="not_found", reliability="high", data={"exists": False}, summary=f"No GitLab user named '{username}' was returned at collection time", confidence=70, duration_ms=duration), []
        users = [{k: item.get(k) for k in ("id", "username", "name", "state", "created_at", "bio", "location", "public_email", "website_url", "web_url", "avatar_url")} for item in raw[:5] if isinstance(item, dict)]
        exact = [u for u in users if str(u.get("username", "")).lower() == username.lower()]
        chosen = exact[0] if exact else users[0]
        indicators.append({"type": "url", "value": chosen.get("web_url") or f"https://gitlab.com/{username}", "label": "GitLab profile"})
        return _source_result(provider="GitLab public users API", source_url=url, collected_at=collected, status="success", reliability="high", data={"matches": users, "exact_username_match": bool(exact)}, summary=f"GitLab profile found: {chosen.get('username')} ({chosen.get('name') or 'no display name'})", confidence=78 if exact else 55, caveat="Username similarity is not identity proof; review the profile and corroborate independently.", duration_ms=duration), indicators
    except Exception as exc:
        return _source_result(provider="GitLab public users API", source_url=url, collected_at=collected, status="error", reliability="high", error=_exc_text(exc), summary="GitLab lookup failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


def _keybase_provider(username: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    url = f"https://keybase.io/_/api/1.0/user/lookup.json?usernames={quote(username)}&fields=basics,profile,proofs_summary"
    indicators: list[dict[str, str]] = []
    try:
        with _http(timeout) as client:
            resp = client.get(url)
        duration = int((time.perf_counter() - started) * 1000)
        if resp.status_code != 200:
            return _source_result(provider="Keybase public lookup API", source_url=url, collected_at=collected, status="error", reliability="high", error=f"Keybase API returned HTTP {resp.status_code}", summary=f"Keybase lookup failed (HTTP {resp.status_code})", duration_ms=duration), []
        raw = resp.json()
        them = raw.get("them")
        if isinstance(them, list):
            them = next((t for t in them if isinstance(t, dict)), None)
        if not isinstance(them, dict) or not them:
            return _source_result(provider="Keybase public lookup API", source_url=url, collected_at=collected, status="not_found", reliability="medium", data={"exists": False}, summary=f"No Keybase user named '{username}' was returned at collection time", confidence=65, duration_ms=duration), []
        profile = them.get("profile") or {}
        basics = them.get("basics") or {}
        full_name = profile.get("full_name")
        bio = profile.get("bio")
        location = profile.get("location")
        proofs = ((them.get("proofs_summary") or {}).get("all") or [])[:20]
        proof_urls = [p.get("service_url") for p in proofs if isinstance(p, dict) and p.get("service_url")]
        indicators.append({"type": "url", "value": f"https://keybase.io/{username}", "label": "Keybase profile"})
        for proof_url in proof_urls:
            indicators.append({"type": "url", "value": str(proof_url), "label": "Proof linked from Keybase profile"})
        data = {"username": basics.get("username") or username, "full_name": full_name, "bio": bio, "location": location, "proofs": [{"platform": p.get("proof_type"), "username": p.get("nametag"), "url": p.get("service_url"), "state": p.get("state")} for p in proofs if isinstance(p, dict)], "profile_url": f"https://keybase.io/{username}"}
        return _source_result(provider="Keybase public lookup API", source_url=url, collected_at=collected, status="success", reliability="medium", data=data, summary=f"Keybase profile found: {data['username']} ({full_name or 'no display name'}) · {len(proofs)} linked proof(s)", confidence=75, caveat="Linked proofs indicate control of accounts at collection time; they do not prove real-world identity.", duration_ms=duration), indicators
    except Exception as exc:
        return _source_result(provider="Keybase public lookup API", source_url=url, collected_at=collected, status="error", reliability="medium", error=_exc_text(exc), summary="Keybase lookup failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


def _url_fetch_provider(url: str, timeout: float) -> tuple[dict[str, Any], list[dict[str, str]]]:
    started = time.perf_counter()
    collected = now_iso()
    indicators: list[dict[str, str]] = []
    chain: list[dict[str, Any]] = []
    current = url
    max_bytes = 524_288
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=min(6.0, timeout)), follow_redirects=False, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,application/json,text/plain,*/*"}) as client:
            for hop in range(6):
                value, host, port = _validate_public_url(current)
                _ensure_public_host(host, port)
                with client.stream("GET", value) as resp:
                    status = resp.status_code
                    headers = resp.headers
                    chain.append({"url": value, "status_code": status, "location": headers.get("location")})
                    if status in {301, 302, 303, 307, 308} and headers.get("location"):
                        current = urljoin(value, headers["location"])
                        if hop == 5:
                            raise ValidationError("Too many redirects (more than 5)")
                        continue
                    body = bytearray()
                    for chunk in resp.iter_bytes():
                        body.extend(chunk)
                        if len(body) >= max_bytes:
                            break
                    sample = bytes(body[:max_bytes])
                    text_sample = sample.decode(resp.encoding or "utf-8", errors="replace") if (headers.get("content-type", "").lower().startswith(("text/", "application/json", "application/xml")) or b"<html" in sample[:2048].lower()) else ""
                    title_match = re.search(r"<title[^>]*>(.*?)</title>", text_sample, re.IGNORECASE | re.DOTALL)
                    title = clean_text(re.sub(r"<[^>]+>", " ", title_match.group(1)), max_len=300) if title_match else None
                    meta_match = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)["\']', text_sample, re.IGNORECASE)
                    description = clean_text(meta_match.group(1), max_len=500) if meta_match else None
                    keep_headers = {k.lower(): clean_text(v, max_len=500) for k, v in headers.items() if k.lower() in {"server", "content-type", "content-length", "last-modified", "etag", "location", "x-powered-by", "via", "cache-control", "strict-transport-security", "content-security-policy"}}
                    u = urlsplit(value)
                    host_clean = (u.hostname or "").lower()
                    indicators.append({"type": "url", "value": value, "label": "Final URL"})
                    if host_clean and not re.fullmatch(r"[\d.:]+", host_clean):
                        indicators.append({"type": "domain", "value": host_clean, "label": "Hostname of final URL"})
                    for name in re.findall(r"https?://[^\s\"'<>]+", text_sample)[:20]:
                        if len(name) < 300:
                            indicators.append({"type": "url", "value": name, "label": "URL referenced in page sample"})
                    data = {
                        "requested_url": url, "final_url": value, "status_code": status, "reason": resp.reason_phrase,
                        "redirect_chain": chain, "headers": keep_headers, "title": title, "meta_description": description,
                        "content_type": headers.get("content-type"), "sample_bytes_read": len(sample), "sample_truncated": len(sample) >= max_bytes,
                        "sample_sha256": hashlib.sha256(sample).hexdigest(), "sample_text_captured": bool(text_sample),
                        "http_version": resp.http_version,
                    }
                    summary = f"HTTP {status} {resp.reason_phrase or ''} · {headers.get('content-type') or 'no content-type'} · {len(sample)} sample bytes" + (f" · title: {title}" if title else "") + (f" · {len(chain) - 1} redirect(s)" if len(chain) > 1 else "")
                    return _source_result(provider="Direct public HTTP request", source_url=value, collected_at=collected, status="success", reliability="medium", data=data, summary=summary, confidence=70, caveat="HTTP response is a point-in-time observation from this workstation. Page content is untrusted and was not executed; only headers, title and a hashed sample were retained.", duration_ms=int((time.perf_counter() - started) * 1000)), indicators
        raise ValidationError("Request did not produce a response")
    except SentinelError:
        raise
    except ValidationError:
        raise
    except Exception as exc:
        return _source_result(provider="Direct public HTTP request", source_url=url, collected_at=collected, status="error", reliability="medium", error=_exc_text(exc), summary="URL fetch failed", duration_ms=int((time.perf_counter() - started) * 1000)), []


# ---------------------------------------------------------------------------
# Aggregation / persistence
# ---------------------------------------------------------------------------

def _dedupe_indicators(items: list[dict[str, str]]) -> list[dict[str, str]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for item in items:
        kind = clean_text(item.get("type"), max_len=40)
        value = clean_text(item.get("value"), max_len=500)
        if not kind or not value:
            continue
        key = (kind, normalize_identifier(value))
        if key not in out:
            out[key] = {"type": kind, "value": value, "labels": [], "providers": []}
        label = clean_text(item.get("label"), max_len=120)
        provider = clean_text(item.get("provider"), max_len=120)
        if label and label not in out[key]["labels"]:
            out[key]["labels"].append(label)
        if provider and provider not in out[key]["providers"]:
            out[key]["providers"].append(provider)
    return [{"type": v["type"], "value": v["value"], "label": "; ".join(v["labels"]), "providers": v["providers"]} for v in out.values()][:200]


def run_lookup(ws: Workspace, settings: Settings, case_id: str, payload: OSINTLookup) -> dict[str, Any]:
    try:
        ws.load_case(case_id)
    except KeyError:
        raise SentinelError(f"Case {case_id} was not found", 404, "not_found") from None
    target = normalize_target(payload.module, payload.target)
    if payload.module == "url":
        validate_url_target(target)
    if not settings.osint_enabled:
        raise SentinelError("OSINT network collection is disabled by configuration (SENTINEL_OSINT_ENABLED=0)", 503, "osint_disabled")

    timeout = float(settings.osint_timeout)
    collected = now_iso()
    results, indicators, caveats = _collect(ws, payload.module, target, timeout)
    ok = [r for r in results if r["status"] in {"success", "not_found"}]
    errs = [r for r in results if r["status"] == "error"]
    if not ok:
        overall = "failed"
    elif errs:
        overall = "partial"
    else:
        overall = "completed"
    successes = [r for r in results if r["status"] == "success"]
    not_found = [r for r in results if r["status"] == "not_found"]
    if overall == "failed":
        summary = f"All {len(results)} provider(s) failed for {payload.module} lookup of {target}"
    else:
        summary = f"{payload.module.capitalize()} lookup for {target}: {len(successes)} source(s) returned data, {len(not_found)} returned no record" + (f", {len(errs)} failed" if errs else "")
    record: dict[str, Any] = {
        "id": new_id("INT", 10), "case_id": case_id, "module": payload.module, "target": target, "raw_target": clean_text(payload.target, max_len=500),
        "collected_at": collected, "status": overall, "summary": summary,
        "providers": results, "indicators": indicators, "caveats": unique_clean(caveats, max_len=600, limit=20),
        "analyst_review": {"verification_status": "unverified", "note": "", "reviewed_at": None, "reviewed_by": None},
        "promoted_entity_ids": [], "timeline_event_ids": [],
        "source_count": len(results), "success_count": len(successes), "error_count": len(errs),
    }

    def mod(case: dict[str, Any]) -> None:
        case.setdefault("intelligence", []).append(record)
        keys = [normalize_key(target)] + [normalize_key(i["value"]) for i in indicators[:40]]
        event = add_event(
            case, title=f"OSINT collection: {payload.module} · {target}"[:240], description=summary,
            event_time=collected, certainty="exact", source_type="osint", source_label=f"OSINT collection · {payload.module} module",
            correlation_keys=keys, origin="osint", origin_ref=record["id"], dedupe_key=f"osint:{record['id']}", collection_at=collected,
        )
        if event:
            record["timeline_event_ids"].append(event["id"])

    ws.mutate_case(case_id, mod)
    log_operation(ws, "osint", "osint.lookup", case_id=case_id, target_type="intelligence", target_id=record["id"],
                  status="success" if overall == "completed" else ("warning" if overall == "partial" else "failure"),
                  details=summary, metadata={"module": payload.module, "target": target, "status": overall, "sources": [{"provider": r["provider"], "status": r["status"]} for r in results]})
    return record


def _collect(ws: Workspace, module: str, target: str, timeout: float) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """Execute providers in order and associate returned indicators with their provider."""
    results: list[dict[str, Any]] = []
    tagged: list[dict[str, str]] = []
    caveats: list[str] = []

    def add(pair: tuple[dict[str, Any], list[dict[str, str]]]) -> None:
        res, inds = pair
        results.append(res)
        for item in inds:
            tagged.append({**item, "provider": res["provider"]})
        if res.get("caveat"):
            caveats.append(f"{res['provider']}: {res['caveat']}")

    try:
        if module == "domain":
            add(_dns_provider(target, timeout)); add(_whois_provider(target, timeout))
        elif module == "ip":
            add(_reverse_dns_provider(target, timeout)); add(_rdap_ip_provider(target, timeout)); add(_ip_geo_provider(target, timeout))
            caveats.append("IP geolocation is approximate and must never be used to infer a person's actual location.")
        elif module == "email":
            normalized = target.lower()
            add(_mx_provider(normalized, timeout)); add(_gravatar_provider(normalized, timeout))
            caveats.append("Email syntax and MX records do not prove that a specific mailbox exists or is monitored.")
        elif module == "username":
            for fn in (_github_provider, _gitlab_provider, _keybase_provider):
                add(fn(target, timeout))
            caveats.append("The same username on different platforms does not prove a common owner. Accounts remain separate potential matches until verified.")
        elif module == "url":
            add(_url_fetch_provider(target, timeout))
            host = (urlsplit(target).hostname or "").lower()
            if host and not re.fullmatch(r"[\d.:]+", host):
                res, inds = _dns_provider(host, timeout)
                res["provider"] = "URL hostname DNS records"
                res["source_url"] = f"dns://system-resolver/{host}"
                add((res, inds))
            caveats.append("URL content can change or be geo-fenced; findings reflect only the collection moment.")
        elif module == "certificates":
            add(_certificates_provider(target, timeout))
            caveats.append("Certificate Transparency entries show logged certificates, not necessarily active or owned infrastructure.")
        else:
            raise ValidationError(f"Unsupported OSINT module: {module}")
    except SentinelError:
        raise
    except Exception as exc:
        log_error(ws, operation="osint.collect", error=exc, include_traceback=True)
        results.append(_source_result(provider="OSINT orchestrator", source_url=None, collected_at=now_iso(), status="error", reliability="low", error=_exc_text(exc), summary="Unexpected collector failure"))
    return results, _dedupe_indicators(tagged), caveats


def review_intel(ws: Workspace, case_id: str, record_id: str, payload: OSINTReview) -> dict[str, Any]:
    def mod(case: dict[str, Any]) -> None:
        record = next((r for r in case.get("intelligence", []) if r["id"] == record_id), None)
        if record is None:
            raise SentinelError(f"Intelligence record {record_id} not found", 404, "not_found")
        record["analyst_review"] = {
            "verification_status": payload.verification_status, "note": clean_multiline(payload.note, max_len=2000),
            "reviewed_at": now_iso(), "reviewed_by": "Local Analyst",
        }

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "osint", "osint.reviewed", case_id=case_id, target_type="intelligence", target_id=record_id, details=f"Intelligence record review: {payload.verification_status}" + (f" — {clean_text(payload.note, max_len=200)}" if payload.note else ""))
    return case
