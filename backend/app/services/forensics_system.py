"""System forensics: exported/live Windows event logs, application logs, .reg analysis, process snapshots."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import subprocess
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import Settings
from ..errors import AnalysisError, ValidationError
from ..storage import Workspace
from ..utils import clean_text, new_id, now_iso, to_iso
from .evidence import find_evidence, register_analysis, register_evidence, working_path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MAX_TEXT_BYTES = 60 * 1024 * 1024
LOG_TS_RE = re.compile(r"^\[?(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,9})?(?:Z|[+-]\d{2}:?\d{2})?)\]?\s*(?P<rest>.*)$")
LEVEL_RE = re.compile(r"\b(CRITICAL|FATAL|ERROR|WARN(?:ING)?|INFO(?:RMATION)?|DEBUG|TRACE)\b", re.IGNORECASE)
REG_INTEREST = re.compile(r"(\\currentversion\\run(once)?(\\|$)|\\currentversion\\policies\\explorer\\run(\\|$)|\\winlogon(\\|$)|\\image file execution options\\|\\currentversion\\uninstall\\|\\services\\|\\typedpaths\\|\\mountpoints2\\|\\usbstor\\|\\currentversion\\explorer\\runmru)", re.IGNORECASE)


def _decode_text(raw: bytes, warnings: list[str]) -> str:
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    if raw[1:2] == b"\x00" and len(raw) > 8:
        return raw.decode("utf-16-le", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        warnings.append("Text was not valid UTF-8; decoded as Windows-1256/1252 fallback.")
        try:
            return raw.decode("cp1256")
        except UnicodeDecodeError:
            return raw.decode("cp1252", errors="replace")


def _parse_dt_flexible(value: Any) -> tuple[str | None, str]:
    """Return (iso_utc, certainty). Certainty is uncertain when the source lacks a timezone."""
    if value is None or value == "":
        return None, "uncertain"
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:
            ts /= 1000.0
        try:
            return to_iso(datetime.fromtimestamp(ts, timezone.utc)), "exact"
        except (OverflowError, OSError, ValueError):
            return None, "uncertain"
    raw = str(value).strip()
    match = re.fullmatch(r"\\?/Date\((-?\d+)(?:[+-]\d{4})?\)\\?/", raw)
    if match:
        try:
            return to_iso(datetime.fromtimestamp(int(match.group(1)) / 1000.0, timezone.utc)), "exact"
        except (OverflowError, OSError, ValueError):
            return None, "uncertain"
    normalized = raw.replace("/", "-") if re.match(r"^\d{4}/\d{2}/\d{2}", raw) else raw
    normalized = normalized.replace(",", ".", 1) if re.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2},\d", normalized) else normalized
    # Python 3.11 fromisoformat accepts up to 6 fractional digits and +HHMM offsets.
    normalized = re.sub(r"(\.\d{6})\d+", r"\1", normalized)
    normalized = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", normalized)
    try:
        dt = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
    except ValueError:
        return None, "uncertain"
    if dt.tzinfo is None:
        return to_iso(dt.replace(tzinfo=timezone.utc)), "uncertain"
    return to_iso(dt), "exact"


def _ci_get(obj: dict[str, Any], *names: str) -> Any:
    lower = {str(k).lower(): v for k, v in obj.items()}
    for name in names:
        if name.lower() in lower:
            return lower[name.lower()]
    return None


def _normalize_event(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    ts_raw = _ci_get(raw, "TimeCreated", "timestamp", "@timestamp", "time", "date", "datetime", "EventTime", "SystemTime")
    ts_iso, certainty = _parse_dt_flexible(ts_raw)
    event_id = _ci_get(raw, "Id", "EventID", "event_id", "id")
    provider = _ci_get(raw, "ProviderName", "Provider", "Source", "source", "provider")
    level = _ci_get(raw, "LevelDisplayName", "Level", "level", "severity")
    message = _ci_get(raw, "Message", "message", "Description", "description", "msg", "Summary")
    record_id = _ci_get(raw, "RecordId", "RecordID", "record_id")
    computer = _ci_get(raw, "MachineName", "Computer", "ComputerName", "host", "hostname")
    data = _ci_get(raw, "EventData", "Data", "data", "properties", "Properties")
    if isinstance(data, dict):
        data_out: Any = data
    elif isinstance(data, list):
        data_out = data[:50]
    elif data is not None:
        data_out = clean_text(str(data), max_len=2000)
    else:
        data_out = None
    if message is None and data_out is not None:
        if isinstance(data_out, dict):
            message = "; ".join(f"{k}={v}" for k, v in list(data_out.items())[:20])
        elif isinstance(data_out, list):
            message = "; ".join(str(x) for x in data_out[:20])
        else:
            message = str(data_out)
    # Preserve any additional scalar fields, excluding bulky duplicates.
    known_lower = {k.lower() for k in ("TimeCreated", "timestamp", "@timestamp", "time", "date", "datetime", "EventTime", "SystemTime", "Id", "EventID", "event_id", "id", "ProviderName", "Provider", "Source", "source", "provider", "LevelDisplayName", "Level", "level", "severity", "Message", "message", "Description", "description", "msg", "Summary", "RecordId", "RecordID", "record_id", "MachineName", "Computer", "ComputerName", "host", "hostname", "EventData", "Data", "data", "properties", "Properties")}
    extra = {str(k): v for k, v in raw.items() if str(k).lower() not in known_lower and isinstance(v, (str, int, float, bool))}
    return {
        "timestamp": ts_iso,
        "timestamp_raw": str(ts_raw) if ts_raw is not None else None,
        "timestamp_certainty": certainty if ts_iso else "unparsed",
        "event_id": str(event_id) if event_id is not None else None,
        "provider": clean_text(str(provider), max_len=200) if provider is not None else None,
        "level": clean_text(str(level), max_len=60) if level is not None else None,
        "message": clean_text(str(message), max_len=2000) if message is not None else "",
        "record_id": str(record_id) if record_id is not None else None,
        "computer": clean_text(str(computer), max_len=200) if computer is not None else None,
        "data": data_out,
        "extra": extra,
    }


def _parse_json_events(text: str, warnings: list[str]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AnalysisError(f"Invalid JSON log file: {exc}", code="system_parse_error") from exc
    if isinstance(data, dict) and isinstance(data.get("processes"), list):
        return [], data
    if isinstance(data, dict):
        for key in ("events", "Events", "records", "Records", "items"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    if not isinstance(data, list):
        raise AnalysisError("JSON log must contain an array of events or an 'events' array", code="system_parse_error")
    events = []
    for item in data:
        ev = _normalize_event(item)
        if ev is not None:
            events.append(ev)
    return events, None


def _parse_csv_events(text: str, warnings: list[str]) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise AnalysisError("CSV log has no header row", code="system_parse_error")
    if len(reader.fieldnames) == 1 and ";" in (reader.fieldnames[0] or ""):
        reader = csv.DictReader(io.StringIO(text), delimiter=";")
    events = []
    for idx, row in enumerate(reader):
        ev = _normalize_event(dict(row))
        if ev is not None:
            events.append(ev)
        if idx > 20000:
            warnings.append("CSV parsing stopped after 20,000 rows.")
            break
    return events


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _parse_xml_events(text: str, warnings: list[str]) -> list[dict[str, Any]]:
    try:
        from defusedxml import ElementTree as DET
        root = DET.fromstring(text)
    except Exception as exc:
        raise AnalysisError(f"Invalid or unsafe XML log: {exc}", code="system_parse_error") from exc
    raw_events: list[dict[str, Any]] = []
    nodes = [el for el in root.iter() if _local(el.tag) == "Event"]
    for node in nodes:
        raw: dict[str, Any] = {}
        data_pairs: list[dict[str, str]] = []
        user_text: list[str] = []
        for child in node:
            name = _local(child.tag)
            if name == "System":
                for sub in child:
                    sname = _local(sub.tag)
                    if sname == "TimeCreated":
                        raw["TimeCreated"] = sub.attrib.get("SystemTime")
                    elif sname == "EventID":
                        raw["EventID"] = (sub.text or "").strip() or sub.attrib.get("Qualifiers")
                    elif sname == "Provider":
                        raw["ProviderName"] = sub.attrib.get("Name")
                    elif sname == "Level":
                        raw["Level"] = (sub.text or "").strip()
                    elif sname == "Computer":
                        raw["Computer"] = (sub.text or "").strip()
                    elif sname in {"RecordID", "EventRecordID"}:
                        raw["RecordId"] = (sub.text or "").strip()
                    elif sname == "Channel":
                        raw["Channel"] = (sub.text or "").strip()
            elif name == "EventData":
                for d in child:
                    dname = _local(d.tag)
                    if dname == "Data":
                        key = d.attrib.get("Name") or f"Data{len(data_pairs) + 1}"
                        data_pairs.append({"name": key, "value": (d.text or "").strip()})
                    else:
                        data_pairs.append({"name": dname, "value": (d.text or "").strip()})
            elif name == "UserData":
                for sub in child.iter():
                    if sub.text and sub.text.strip():
                        user_text.append(f"{_local(sub.tag)}={(sub.text or '').strip()}")
        if data_pairs:
            raw["EventData"] = data_pairs
        if user_text:
            raw["UserData"] = "; ".join(user_text[:30])
        raw_events.append(raw)
    events = [ev for ev in (_normalize_event(r) for r in raw_events) if ev is not None]
    return events


def _parse_text_log(text: str, warnings: list[str]) -> list[dict[str, Any]]:
    events = []
    unparsed = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        match = LOG_TS_RE.match(line.strip())
        if not match:
            unparsed += 1
            continue
        raw_ts = match.group("ts")
        ts_iso, certainty = _parse_dt_flexible(raw_ts)
        rest = match.group("rest")
        level_match = LEVEL_RE.search(rest[:120])
        level = level_match.group(1).upper() if level_match else "INFO"
        message = rest
        if level_match:
            message = (rest[:level_match.start()] + rest[level_match.end():]).strip(" -:|\t")
        events.append({
            "timestamp": ts_iso, "timestamp_raw": raw_ts, "timestamp_certainty": certainty if ts_iso else "unparsed",
            "event_id": None, "provider": "text log", "level": level, "message": clean_text(message, max_len=2000),
            "record_id": None, "computer": None, "data": None, "extra": {},
        })
    if unparsed:
        warnings.append(f"{unparsed} text line(s) had no leading ISO-like timestamp and were not converted to events.")
    return events


def _parse_reg(text: str, warnings: list[str]) -> dict[str, Any]:
    keys: list[str] = []
    current: str | None = None
    value_count = 0
    sample_values: list[dict[str, Any]] = []
    interesting: dict[str, list[dict[str, Any]]] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";") or stripped in {"Windows Registry Editor Version 5.00", "REGEDIT4"}:
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            current = stripped[1:-1]
            keys.append(current)
            continue
        if current is None or "=" not in stripped:
            continue
        name_part, _, data_part = stripped.partition("=")
        name = name_part.strip().strip('"') or "(Default)"
        data_part = data_part.strip()
        if data_part.startswith('"') and data_part.endswith('"'):
            value_type, data = "REG_SZ", data_part[1:-1].replace('\\"', '"')
        elif data_part.lower().startswith("dword:"):
            value_type, data = "REG_DWORD", data_part[6:]
        elif data_part.lower().startswith("hex(2):") or data_part.lower().startswith("hex(1):"):
            value_type, data = "REG_EXPAND_SZ/REG_SZ(hex)", data_part.split(":", 1)[1].strip()
        elif data_part.lower().startswith("hex:"):
            value_type, data = "REG_BINARY", data_part[4:].strip()
        elif data_part.lower().startswith("hex("):
            value_type, data = "REG_" + data_part[4:data_part.find(")")], data_part.split(":", 1)[-1].strip()
        else:
            value_type, data = "UNKNOWN", data_part
        value = {"name": name, "type": value_type, "data_preview": clean_text(data.replace("\\", "\\"), max_len=300)}
        value_count += 1
        if len(sample_values) < 200:
            sample_values.append({"key": current, **value})
        if REG_INTEREST.search(current):
            bucket = interesting.setdefault(current, [])
            if len(bucket) < 50:
                bucket.append(value)
    if len(keys) > 500:
        warnings.append(f"Registry export contains {len(keys)} keys; only the first 500 key paths are listed.")
    return {
        "kind": "registry_export", "key_count": len(keys), "value_count": value_count,
        "keys": keys[:500], "sample_values": sample_values,
        "interesting_keys": [{"key": k, "values": v} for k, v in list(interesting.items())[:100]],
        "analysis_note": "Static parsing of a .reg text export. Autorun / service / USB-related keys are highlighted as items for review, not as malicious findings.",
    }


def _summarize_events(events: list[dict[str, Any]], total_recognized: int, truncated: bool) -> dict[str, Any]:
    timed = [e for e in events if e.get("timestamp")]
    levels = Counter((e.get("level") or "unknown") for e in events)
    providers = Counter((e.get("provider") or "unknown") for e in events)
    ids = Counter((e.get("event_id") or "n/a") for e in events)
    return {
        "total_records": total_recognized,
        "parsed_events": len(events),
        "events_with_timestamps": len(timed),
        "events_without_timestamps": len(events) - len(timed),
        "time_range": {"start": timed[0]["timestamp"], "end": timed[-1]["timestamp"]} if timed else None,
        "levels": dict(levels.most_common(20)),
        "top_providers": [{"provider": k, "count": v} for k, v in providers.most_common(10)],
        "top_event_ids": [{"event_id": k, "count": v} for k, v in ids.most_common(10)],
        "truncated": truncated,
    }


def _powershell_events(args: list[str], max_events: int) -> list[dict[str, Any]]:
    """Run a read-only PowerShell Get-WinEvent projection and return raw objects."""
    select = f"Select-Object -First {int(max_events)} | ForEach-Object {{ [pscustomobject]@{{ TimeCreated = $(if ($_.TimeCreated) {{ $_.TimeCreated.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffZ') }} else {{ $null }}); Id = $_.Id; ProviderName = $_.ProviderName; LevelDisplayName = $_.LevelDisplayName; Message = $_.Message; RecordId = $_.RecordId; MachineName = $_.MachineName }} }} | ConvertTo-Json -Depth 3"
    script = f"$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; Get-WinEvent {' '.join(args)} -ErrorAction Stop | {select}"
    proc = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90, creationflags=NO_WINDOW)
    if proc.returncode != 0:
        raise AnalysisError(f"Windows event query failed: {(proc.stderr or proc.stdout or 'unknown error').strip()[:600]}", code="evtx_query_failed")
    text = (proc.stdout or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AnalysisError(f"Windows event query returned malformed JSON: {exc}", code="evtx_query_failed") from exc
    if isinstance(data, dict):
        data = [data]
    return data if isinstance(data, list) else []


def _analyze_evtx(path: Path, max_events: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if os.name != "nt":
        raise AnalysisError("EVTX parsing via PowerShell Get-WinEvent is only available on Windows. Export the log to JSON/XML/CSV instead.", code="evtx_unsupported_platform")
    escaped = str(path).replace("'", "''")
    raw = _powershell_events(["-Path", f"'{escaped}'"], max_events)
    events = [ev for ev in (_normalize_event(r) for r in raw) if ev is not None]
    return events, {"parser": "Windows PowerShell Get-WinEvent (read-only)", "max_events": max_events}


def analyze_system(ws: Workspace, settings: Settings, case_id: str, evidence_id: str) -> dict[str, Any]:
    case = ws.load_case(case_id)
    ev = find_evidence(case, evidence_id)
    path = working_path(ws, case, ev)
    run: dict[str, Any] = {"id": new_id("RUN"), "kind": "system", "evidence_id": evidence_id, "created_at": now_iso(), "created_by": "Local Analyst", "derived_files": []}

    def fail(message: str, code: str) -> dict[str, Any]:
        run.update({"status": "failed", "summary": message, "error": {"code": code, "message": message}, "result": {}})
        register_analysis(ws, case_id, run)
        return run

    warnings: list[str] = []
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return fail(f"Unable to read working copy: {exc}", "read_error")
    truncated = len(raw) > MAX_TEXT_BYTES
    if truncated:
        raw = raw[:MAX_TEXT_BYTES]
        warnings.append(f"Input was truncated to {MAX_TEXT_BYTES // (1024 * 1024)} MB for local parsing.")
    filename = (ev.get("original_filename") or "").lower()
    max_events = settings.max_events_per_analysis
    parser_info: dict[str, Any] = {}
    try:
        if raw.startswith(b"ElfFile\x00") or filename.endswith(".evtx"):
            events, parser_info = _analyze_evtx(path, max_events)
            total_recognized = len(events)
            log_format = "Windows Event Log (EVTX)"
            if not events:
                warnings.append("No events were returned from the EVTX file. The log may be empty, corrupt, or access may be denied.")
        elif raw.startswith(b"regf"):
            return fail("Raw registry hive (regf) binary parsing is not supported. Export the key as a .reg text file with regedit and analyse that export.", "reg_hive_binary_unsupported")
        else:
            text = _decode_text(raw, warnings)
            stripped = text.lstrip("\ufeff \t\r\n")
            if filename.endswith(".reg") or stripped.startswith("Windows Registry Editor Version") or stripped.startswith("REGEDIT4"):
                registry = _parse_reg(text, warnings)
                log_format = "Registry export (.reg)"
                result = {"log_format": log_format, "events": [], "summary": {"total_records": registry["key_count"], "parsed_events": 0, "key_count": registry["key_count"], "value_count": registry["value_count"]}, "registry": registry, "parser": {"name": "SENTINEL static .reg parser"}, "warnings": warnings}
                run.update({"status": "completed" if registry["key_count"] else "partial", "summary": f"Registry export: {registry['key_count']} key(s), {registry['value_count']} value(s), {len(registry['interesting_keys'])} notable key(s) for review", "result": result})
                register_analysis(ws, case_id, run)
                return run
            if filename.endswith(".json") or stripped.startswith("{") or stripped.startswith("["):
                events, snapshot = _parse_json_events(stripped, warnings)
                log_format = "JSON event log"
                if snapshot is not None:
                    processes = []
                    for p in snapshot.get("processes", [])[:5000]:
                        if isinstance(p, dict):
                            processes.append({k: p.get(k) for k in ("pid", "ppid", "name", "exe", "username", "cmdline", "create_time", "memory_rss_mb", "status") if k in p})
                    collected_at = snapshot.get("collected_at")
                    result = {"log_format": "Process snapshot", "kind": "process_snapshot", "collected_at": collected_at, "processes": processes, "summary": {"process_count": len(processes)}, "events": [], "parser": {"name": "SENTINEL process snapshot parser"}, "warnings": warnings}
                    run.update({"status": "completed", "summary": f"Process snapshot: {len(processes)} process(es) recorded", "result": result})
                    register_analysis(ws, case_id, run)
                    return run
                total_recognized = len(events)
            elif filename.endswith(".xml") or stripped.startswith("<"):
                events = _parse_xml_events(stripped, warnings)
                total_recognized = len(events)
                log_format = "XML event log"
            elif filename.endswith(".csv") or filename.endswith(".tsv"):
                if filename.endswith(".tsv"):
                    reader = csv.DictReader(io.StringIO(stripped), delimiter="\t")
                    events = [e for e in (_normalize_event(dict(row)) for row in reader) if e is not None]
                else:
                    events = _parse_csv_events(stripped, warnings)
                total_recognized = len(events)
                log_format = "CSV event log"
            else:
                events = _parse_text_log(stripped, warnings)
                total_recognized = len(events)
                log_format = "Timestamped text/application log"
    except AnalysisError as exc:
        return fail(exc.message, exc.code)
    except Exception as exc:
        return fail(f"Unexpected system log parsing error: {exc}", "system_parse_error")

    if len(events) > max_events:
        warnings.append(f"Parsed {len(events)} events; stored details are capped at {max_events}.")
        events = events[:max_events]
    # Sort timed events chronologically, keep untimed records at the end.
    events.sort(key=lambda e: (e.get("timestamp") or "9999", e.get("record_id") or ""))
    summary = _summarize_events(events, total_recognized, len(events) < total_recognized)
    parser_info.setdefault("name", parser_info.get("parser", f"SENTINEL {log_format} parser"))
    status = "completed" if events else "partial"
    summary_line = f"{log_format}: {summary['parsed_events']} event(s)"
    if summary.get("time_range"):
        summary_line += f" · {summary['time_range']['start']} → {summary['time_range']['end']}"
    if summary["events_without_timestamps"]:
        summary_line += f" · {summary['events_without_timestamps']} without parsed timestamp"
    if not events:
        warnings.append("No structured events could be extracted. Check the file format or export logs as JSON/XML/CSV with timestamps.")
    result = {"log_format": log_format, "events": events, "summary": summary, "parser": parser_info, "warnings": warnings, "timeline_candidates": summary["events_with_timestamps"]}
    run.update({"status": status, "summary": summary_line, "result": result})
    register_analysis(ws, case_id, run)
    return run


def capture_live_system(ws: Workspace, settings: Settings, case_id: str, *, mode: str = "events", log_name: str = "System", max_events: int = 40) -> dict[str, Any]:
    """Acquire a read-only local snapshot, preserve it as evidence, then analyse the preserved JSON."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if mode == "events":
        if os.name != "nt":
            raise ValidationError("Live Windows event collection is only available on Windows")
        try:
            raw = _powershell_events(["-LogName", f"'{log_name}'"], max_events)
        except subprocess.TimeoutExpired as exc:
            raise AnalysisError("Live Windows event query timed out", code="live_collection_timeout") from exc
        if not raw:
            raise AnalysisError(f"The {log_name} log returned no events", code="live_collection_empty")
        payload = {"collected_at": now_iso(), "source": f"Local Windows {log_name} event log (read-only Get-WinEvent)", "events": raw}
        filename = f"live-events-{log_name.lower()}-{stamp}.json"
        description = f"Live, read-only snapshot of the local Windows '{log_name}' event log, limited to the latest {max_events} records at collection time."
        source = f"Local host · Windows Event Log · {log_name}"
    elif mode == "processes":
        import psutil
        procs = []
        for proc in psutil.process_iter(["pid", "ppid", "name", "exe", "username", "cmdline", "create_time", "memory_info", "status"]):
            try:
                info = proc.info
                mem = info.get("memory_info")
                create = info.get("create_time")
                procs.append({
                    "pid": info.get("pid"), "ppid": info.get("ppid"), "name": info.get("name"), "exe": info.get("exe"),
                    "username": info.get("username"), "cmdline": info.get("cmdline"), "status": info.get("status"),
                    "create_time": datetime.fromtimestamp(create, timezone.utc).isoformat().replace("+00:00", "Z") if create else None,
                    "memory_rss_mb": round(mem.rss / (1024 * 1024), 2) if mem else None,
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        procs.sort(key=lambda p: (p.get("name") or "", p.get("pid") or 0))
        payload = {"collected_at": now_iso(), "source": "Local host process table (psutil, read-only snapshot)", "processes": procs}
        filename = f"live-processes-{stamp}.json"
        description = "Point-in-time, read-only snapshot of processes visible to the current local user. Processes running under other accounts may be absent."
        source = "Local host · Process table"
    else:
        raise ValidationError("mode must be 'events' or 'processes'")

    content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    evidence = register_evidence(
        ws, case_id=case_id, fileobj=io.BytesIO(content), filename=filename, max_upload_mb=settings.max_upload_mb,
        description=description, source=source, acquired_from="Local host (this workstation)", acquired_by="Local Analyst",
        acquired_at=payload["collected_at"], classification="system_log", tags=["live-acquisition", mode], notes="Snapshot automatically preserved as evidence before analysis.",
    )
    run = analyze_system(ws, settings, case_id, evidence["id"])
    return {"mode": mode, "evidence_id": evidence["id"], "evidence": evidence, "run": run}
