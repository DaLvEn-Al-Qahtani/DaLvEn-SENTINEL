"""Shared helpers: timestamps, identifiers, sanitising, indicator extraction."""
from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ISO_FORMAT_HINT = "Use an ISO-8601 timestamp with timezone, e.g. 2026-12-24T10:30:00Z"

IPV4_RE = re.compile(r"(?<![\d.])(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}(?![\d.])")
DOMAIN_RE = re.compile(r"\b(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+(?:[a-zA-Z]{2,24})\b")
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,24}\b")
HASH256_RE = re.compile(r"\b[a-fA-F0-9]{64}\b")
URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def new_id(prefix: str, length: int = 8) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:length].upper()}"


def parse_dt(value: Any, *, field_name: str = "timestamp", require_tz: bool = True) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and value.strip():
        raw = value.strip()
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid {field_name}: {ISO_FORMAT_HINT}") from exc
    else:
        raise ValueError(f"Invalid {field_name}: {ISO_FORMAT_HINT}")
    if dt.tzinfo is None:
        if require_tz:
            raise ValueError(f"{field_name} must include a timezone offset. {ISO_FORMAT_HINT}")
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def dt_to_iso_optional(value: Any, field_name: str = "timestamp") -> str | None:
    if value in (None, ""):
        return None
    return to_iso(parse_dt(value, field_name=field_name))


def clean_text(value: str | None, *, max_len: int = 4000) -> str:
    if value is None:
        return ""
    return " ".join(str(value).replace("\x00", "").split()).strip()[:max_len]


def clean_multiline(value: str | None, *, max_len: int = 20000) -> str:
    if value is None:
        return ""
    return str(value).replace("\x00", "").replace("\r\n", "\n").strip()[:max_len]


def unique_clean(items: Iterable[str] | None, *, max_len: int = 200, limit: int = 100) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items or []:
        text = clean_text(str(item), max_len=max_len)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            out.append(text)
        if len(out) >= limit:
            break
    return out


_WINDOWS_RESERVED = {"con", "prn", "aux", "nul", "clock$"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}


def safe_filename(name: str, fallback: str = "evidence.bin") -> str:
    raw = os.path.basename((name or "").replace("\\", "/")).strip()
    raw = re.sub(r"[^A-Za-z0-9._\- ()\[\]]+", "_", raw)
    raw = raw.strip(" .")[:160] or fallback
    stem, dot, ext = raw.rpartition(".")
    if not dot:
        stem, ext = raw, ""
    if stem.lower() in _WINDOWS_RESERVED:
        stem = f"_{stem}"
    ext = ext[:12]
    result = f"{stem}.{ext}" if ext else stem
    return result or fallback


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_identifier(value: str) -> str:
    v = (value or "").strip().casefold()
    if not v:
        return ""
    if re.fullmatch(r"[\d\s()+.\-]+", v):
        return re.sub(r"\D", "", v)
    if v.startswith("http://") or v.startswith("https://"):
        v = re.sub(r"^https?://", "", v)
        v = re.sub(r"^www\.", "", v)
        return v.rstrip("/")
    return re.sub(r"\s+", " ", v)


def normalize_name(value: str) -> str:
    v = (value or "").casefold()
    v = re.sub(r"[^\w\s\u0600-\u06FF]", " ", v)
    return re.sub(r"\s+", " ", v).strip()


def extract_indicators(*texts: Any) -> list[dict[str, str]]:
    """Extract defensible indicator strings from arbitrary text/JSON values."""
    chunks: list[str] = []

    def walk(value: Any, depth: int = 0) -> None:
        if depth > 6 or value is None:
            return
        if isinstance(value, str):
            chunks.append(value)
        elif isinstance(value, dict):
            for k, v in value.items():
                chunks.append(str(k))
                walk(v, depth + 1)
        elif isinstance(value, (list, tuple)):
            for v in value[:500]:
                walk(v, depth + 1)
        else:
            chunks.append(str(value))

    for text in texts:
        walk(text)
    blob = "\n".join(chunks)
    found: dict[tuple[str, str], dict[str, str]] = {}

    def add(kind: str, value: str) -> None:
        value = value.strip().rstrip(".,;:)]}")
        if not value:
            return
        key = (kind, value.casefold())
        found.setdefault(key, {"type": kind, "value": value})

    for match in URL_RE.findall(blob):
        add("url", match)
    for match in EMAIL_RE.findall(blob):
        add("email", match.casefold())
    for match in HASH256_RE.findall(blob):
        add("sha256", match.lower())
    for match in IPV4_RE.findall(blob):
        add("ip_address", match)
    for match in DOMAIN_RE.findall(blob):
        low = match.casefold()
        if EMAIL_RE.search("x@" + low) and "@" in blob and f"@{low}" in blob.casefold():
            continue
        # skip things that look like file names with common extensions
        if low.rsplit(".", 1)[-1] in {"exe", "dll", "jpg", "jpeg", "png", "gif", "mp4", "mov", "pdf", "txt", "json", "csv", "log", "zip", "rar", "docx", "xlsx"}:
            continue
        add("domain", low)
        if len(found) > 300:
            break
    return list(found.values())


def entity_type_from_indicator(kind: str, default: str = "digital_evidence") -> str:
    return {
        "domain": "domain",
        "ip_address": "ip_address",
        "email": "email",
        "url": "url",
        "username": "username",
        "phone": "phone",
        "social_account": "social_account",
        "person": "person",
        "organization": "organization",
    }.get(kind, default)


def truncate(value: Any, limit: int = 500) -> Any:
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + "…"
    if isinstance(value, list):
        return [truncate(v, limit) for v in value[:200]]
    if isinstance(value, dict):
        return {str(k): truncate(v, limit) for k, v in list(value.items())[:200]}
    return value


def human_size(size: int | float | None) -> str:
    n = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"
