"""System log forensics: JSON/CSV/XML/.reg/text parsing, live capture and timeline import."""
from __future__ import annotations

import json
import os
import subprocess
import types

import pytest

from app.errors import AnalysisError
from app.services import forensics_system
from tests.helpers import error_code, get_case, upload_ok


def _analyze(client, cid, ev_id):
    return client.post(f"/api/cases/{cid}/evidence/{ev_id}/analyze", json={"kind": "system"})


def _upload(client, cid, filename, content, *, classification="system_log"):
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    return upload_ok(client, cid, filename=filename, data=data, classification=classification)


def test_json_events_timestamps_certainty_and_summary(client, case):
    cid = case["id"]
    events = [
        {"Timestamp": "2024-01-15T10:00:01", "EventID": 1001, "Provider": "App", "Level": "Warning",
         "Message": "naive local time", "Computer": "HOST1", "RecordId": 1, "Custom": "kept"},
        {"Timestamp": "2024-01-15T12:00:00+02:00", "EventID": "1002", "Provider": "App", "Level": "Error",
         "EventData": {"user": "bob"}},
        {"Timestamp": "2024-01-15T10:05:00.123456789Z", "EventID": 1003, "Provider": "App", "Level": "Info",
         "Message": "long fraction"},
        {"Timestamp": "2024/01/15 10:01:00", "EventID": 1004, "Provider": "App", "Level": "Debug",
         "Message": "slash date"},
        {"Timestamp": "/Date(1705313100000)/", "EventID": 1005, "Provider": "System", "Level": "Critical",
         "Message": "dotnet date"},
        {"Timestamp": "not-a-date", "EventID": 1006, "Provider": "Other", "Level": "Fatal",
         "Message": "untimed event"},
        {"Timestamp": "2024-01-15 10:00:00,5", "EventID": 1007, "Provider": "App", "Level": "Warning",
         "Message": "comma fraction"},
    ]
    ev = _upload(client, cid, "events.json", json.dumps({"events": events}))
    r = _analyze(client, cid, ev["id"])
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["kind"] == "system" and run["status"] == "completed"
    assert run["id"].startswith("RUN-") and run["evidence_id"] == ev["id"]
    res = run["result"]
    assert res["log_format"] == "JSON event log"
    assert res["parser"]["name"]
    assert res["warnings"] == []
    assert res["timeline_candidates"] == 6

    out = res["events"]
    assert [e["event_id"] for e in out] == ["1002", "1007", "1001", "1004", "1005", "1003", "1006"]
    by_id = {e["event_id"]: e for e in out}

    # Naive timestamps are kept (assumed UTC for ordering) but never marked exact.
    naive = by_id["1001"]
    assert naive["timestamp"] == "2024-01-15T10:00:01.000Z"
    assert naive["timestamp_certainty"] == "uncertain"
    assert naive["timestamp_certainty"] != "exact"
    assert naive["timestamp_raw"] == "2024-01-15T10:00:01"
    assert naive["level"] == "Warning" and naive["provider"] == "App"
    assert naive["message"] == "naive local time"
    assert naive["computer"] == "HOST1" and naive["record_id"] == "1" and naive["event_id"] == "1001"
    assert naive["extra"] == {"Custom": "kept"}
    assert naive["data"] is None

    aware = by_id["1002"]
    assert aware["timestamp"] == "2024-01-15T10:00:00.000Z"
    assert aware["timestamp_certainty"] == "exact"
    assert aware["message"] == "user=bob"  # derived from EventData dict when Message is absent
    assert aware["data"] == {"user": "bob"}
    assert aware["provider"] == "App" and aware["level"] == "Error"

    assert by_id["1003"]["timestamp"] == "2024-01-15T10:05:00.123Z"
    assert by_id["1003"]["timestamp_certainty"] == "exact"
    assert by_id["1004"]["timestamp"] == "2024-01-15T10:01:00.000Z"
    assert by_id["1004"]["timestamp_certainty"] == "uncertain"
    assert by_id["1005"]["timestamp"] == "2024-01-15T10:05:00.000Z"
    assert by_id["1005"]["timestamp_certainty"] == "exact"
    assert by_id["1007"]["timestamp"] == "2024-01-15T10:00:00.500Z"
    assert by_id["1007"]["timestamp_certainty"] == "uncertain"

    untimed = by_id["1006"]
    assert untimed["timestamp"] is None
    assert untimed["timestamp_certainty"] == "unparsed"
    assert untimed["message"] == "untimed event"
    assert out[-1]["event_id"] == "1006"  # untimed records sorted last

    summary = res["summary"]
    assert summary["total_records"] == 7
    assert summary["parsed_events"] == 7
    assert summary["events_with_timestamps"] == 6
    assert summary["events_without_timestamps"] == 1
    assert summary["time_range"] == {"start": "2024-01-15T10:00:00.000Z", "end": "2024-01-15T10:05:00.123Z"}
    assert summary["levels"]["Warning"] == 2 and summary["levels"]["Error"] == 1
    assert dict((p["provider"], p["count"]) for p in summary["top_providers"]) == {"App": 5, "System": 1, "Other": 1}
    assert dict((x["event_id"], x["count"]) for x in summary["top_event_ids"])["1001"] == 1
    assert summary["truncated"] is False
    assert "JSON event log: 7 event(s)" in run["summary"]
    assert "1 without parsed timestamp" in run["summary"]

    body = get_case(client, cid)
    ev_now = body["evidence"][0]
    assert ev_now["analysis_status"] == "analyzed"
    assert ev_now["analyses"][-1]["kind"] == "system"
    assert body["forensics_runs"][-1]["id"] == run["id"]
    # only the acquisition event exists until the analyst explicitly imports events
    assert len([e for e in body["timeline"] if e["origin"] == "forensics"]) == 0


def test_json_single_object_and_invalid_json_failures(client, case):
    cid = case["id"]
    # A single JSON object is treated as a one-event log.
    single = _upload(client, cid, "single.json", json.dumps({
        "TimeCreated": "2024-02-02T02:02:02Z", "Id": 42, "Source": "Single", "Message": "one event",
    }))
    run = _analyze(client, cid, single["id"]).json()
    assert run["status"] == "completed"
    assert len(run["result"]["events"]) == 1
    ev = run["result"]["events"][0]
    assert ev["event_id"] == "42" and ev["provider"] == "Single" and ev["timestamp_certainty"] == "exact"
    assert ev["message"] == "one event"

    # Malformed JSON and unsupported JSON shapes produce a failed run, not a crash.
    for idx, (name, content) in enumerate([
        ("malformed.json", "{not valid json"),
        ("scalar.json", "42"),
        ("string.json", json.dumps("just a string")),
    ]):
        ev = _upload(client, cid, name, content)
        r = _analyze(client, cid, ev["id"])
        assert r.status_code == 200, r.text
        failed = r.json()
        assert failed["status"] == "failed", (name, failed)
        assert failed["error"]["code"] == "system_parse_error"
        assert failed["result"] == {}
        assert failed["summary"]
    body = get_case(client, cid)
    failed_runs = [r for r in body["forensics_runs"] if r["status"] == "failed"]
    assert len(failed_runs) == 3
    failures = client.get("/api/audit", params={"case_id": cid, "status": "failure"}).json()
    assert failures["total"] >= 3
    assert all(o["action"] == "forensics.system" for o in failures["operations"])


def test_csv_tsv_and_semicolon_logs(client, case):
    cid = case["id"]
    csv_text = (
        "timestamp,EventID,Provider,Level,Message,Computer\n"
        "2024-03-01T09:00:00Z,100,svc,INFO,Started,HOST-A\n"
        "2024-03-01 09:01:00,101,svc,ERROR,Stopped,HOST-A\n"
    )
    ev_csv = _upload(client, cid, "app.csv", csv_text)
    run = _analyze(client, cid, ev_csv["id"]).json()
    assert run["status"] == "completed"
    res = run["result"]
    assert res["log_format"] == "CSV event log"
    assert [e["event_id"] for e in res["events"]] == ["100", "101"]
    assert res["events"][0]["timestamp_certainty"] == "exact"
    assert res["events"][1]["timestamp_certainty"] == "uncertain"
    assert res["events"][1]["message"] == "Stopped"
    assert res["summary"]["levels"] == {"INFO": 1, "ERROR": 1}

    # Semicolon-delimited CSV is auto-detected.
    semi = "timestamp;EventID;Provider;Level;Message\n2024-03-01T10:00:00Z;200;sec;WARNING;semi colon\n"
    ev_semi = _upload(client, cid, "semi.csv", semi)
    run2 = _analyze(client, cid, ev_semi["id"]).json()
    assert run2["status"] == "completed"
    ev2 = run2["result"]["events"][0]
    assert ev2["event_id"] == "200" and ev2["provider"] == "sec" and ev2["message"] == "semi colon"
    assert run2["result"]["warnings"] == []

    # Tab-separated files parse with header columns.
    tsv = "timestamp\tEventID\tProvider\tLevel\tMessage\n2024-03-01T11:00:00Z\t300\ttsvprov\tINFO\ttabbed\n"
    ev_tsv = _upload(client, cid, "app.tsv", tsv)
    run3 = _analyze(client, cid, ev_tsv["id"]).json()
    assert run3["status"] == "completed"
    assert run3["result"]["events"][0]["event_id"] == "300"
    assert run3["result"]["events"][0]["provider"] == "tsvprov"

    # A CSV with no usable header fails cleanly.
    empty = _upload(client, cid, "empty.csv", "   \n")
    run4 = _analyze(client, cid, empty["id"]).json()
    assert run4["status"] == "failed"
    assert run4["error"]["code"] == "system_parse_error"


def test_xml_event_log_parsing_and_unsafe_xml_rejected(client, case):
    cid = case["id"]
    xml_text = """<?xml version="1.0" encoding="utf-8"?>
<Events>
  <Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
    <System>
      <Provider Name="Microsoft-Windows-Security-Auditing" />
      <EventID>4624</EventID>
      <Level>0</Level>
      <TimeCreated SystemTime="2024-02-01T08:00:00Z" />
      <EventRecordID>77</EventRecordID>
      <Computer>WIN-SERVER</Computer>
    </System>
    <EventData>
      <Data Name="TargetUserName">alice</Data>
      <Data Name="IpAddress">10.0.0.5</Data>
    </EventData>
  </Event>
  <Event xmlns="http://schemas.microsoft.com/win/2004/08/events/event">
    <System>
      <Provider Name="Service Control Manager" />
      <EventID>7036</EventID>
      <Level>4</Level>
      <TimeCreated SystemTime="2024-02-01T08:01:00" />
      <Computer>WIN-SERVER</Computer>
    </System>
  </Event>
</Events>
"""
    ev = _upload(client, cid, "events.xml", xml_text)
    r = _analyze(client, cid, ev["id"])
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "completed"
    res = run["result"]
    assert res["log_format"] == "XML event log"
    assert len(res["events"]) == 2
    first, second = res["events"]
    assert first["event_id"] == "4624"
    assert first["provider"] == "Microsoft-Windows-Security-Auditing"
    assert first["level"] == "0"
    assert first["computer"] == "WIN-SERVER"
    assert first["record_id"] == "77"
    assert first["timestamp"] == "2024-02-01T08:00:00.000Z"
    assert first["timestamp_certainty"] == "exact"
    assert first["data"] == [
        {"name": "TargetUserName", "value": "alice"},
        {"name": "IpAddress", "value": "10.0.0.5"},
    ]
    assert "TargetUserName" in first["message"] and "alice" in first["message"]
    assert first["extra"] == {}

    assert second["event_id"] == "7036"
    assert second["provider"] == "Service Control Manager"
    assert second["timestamp"] == "2024-02-01T08:01:00.000Z"
    assert second["timestamp_certainty"] == "uncertain"
    assert second["data"] is None

    # XXE / DTD entity declarations are rejected by defusedxml.
    xxe = '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><Events><Event><System><EventID>&xxe;</EventID></System></Event></Events>'
    ev_xxe = _upload(client, cid, "xxe.xml", xxe)
    r_xxe = _analyze(client, cid, ev_xxe["id"]).json()
    assert r_xxe["status"] == "failed"
    assert r_xxe["error"]["code"] == "system_parse_error"
    assert "Invalid or unsafe XML" in r_xxe["error"]["message"]

    broken = _upload(client, cid, "broken.xml", "<Events><Event><System>")
    r_broken = _analyze(client, cid, broken["id"]).json()
    assert r_broken["status"] == "failed"
    assert r_broken["error"]["code"] == "system_parse_error"


def test_registry_export_parsing_and_binary_hive_rejection(client, case):
    cid = case["id"]
    reg_text = (
        "Windows Registry Editor Version 5.00\r\n"
        "\r\n"
        "; comment line\r\n"
        "[HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run]\r\n"
        "\"Updater\"=\"C:\\\\Users\\\\Public\\\\updater.exe\"\r\n"
        "\"Flag\"=dword:00000001\r\n"
        "\r\n"
        "[HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\EvilSvc]\r\n"
        "\"ImagePath\"=hex(2):43,00,3a,00,5c,00,78,00,2e,00,65,00,78,00,65,00,00,00\r\n"
        "\r\n"
        "[HKEY_CURRENT_USER\\Software\\Benign\\Settings]\r\n"
        "\"Theme\"=\"dark\"\r\n"
        "\r\n"
    )
    ev = _upload(client, cid, "export.reg", reg_text)
    r = _analyze(client, cid, ev["id"])
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "completed"
    assert "Registry export" in run["summary"] and "notable key(s)" in run["summary"]
    res = run["result"]
    assert res["log_format"] == "Registry export (.reg)"
    assert res["events"] == []
    assert res["summary"]["key_count"] == 3
    assert res["summary"]["value_count"] == 4
    reg = res["registry"]
    assert reg["kind"] == "registry_export"
    assert reg["key_count"] == 3 and reg["value_count"] == 4
    assert len(reg["keys"]) == 3
    assert reg["keys"][0] == "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run"
    types_by_name = {v["name"]: v for v in reg["sample_values"]}
    assert types_by_name["Updater"]["type"] == "REG_SZ"
    assert "updater.exe" in types_by_name["Updater"]["data_preview"]
    assert types_by_name["Flag"]["type"] == "REG_DWORD" and types_by_name["Flag"]["data_preview"] == "00000001"
    assert types_by_name["ImagePath"]["type"] in {"REG_EXPAND_SZ/REG_SZ(hex)", "REG_2"}
    assert types_by_name["Theme"]["type"] == "REG_SZ"
    notable = {item["key"] for item in reg["interesting_keys"]}
    assert "HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" in notable
    assert "HKEY_LOCAL_MACHINE\\SYSTEM\\CurrentControlSet\\Services\\EvilSvc" in notable
    assert "HKEY_CURRENT_USER\\Software\\Benign\\Settings" not in notable
    assert reg["analysis_note"]
    ev_after = get_case(client, cid)["evidence"][0]
    assert ev_after["analysis_status"] == "analyzed"
    assert any(a["action"] == "analysis:system" for a in ev_after["access_log"])

    # Empty registry export is partial with a friendly warning (no events extracted).
    empty = _upload(client, cid, "empty.reg", "Windows Registry Editor Version 5.00\r\n\r\n")
    run_empty = _analyze(client, cid, empty["id"]).json()
    assert run_empty["status"] == "partial"
    assert run_empty["result"]["registry"]["key_count"] == 0
    assert "Registry export: 0 key(s)" in run_empty["summary"]
    assert run_empty["result"]["events"] == []

    # Importing a .reg run into the timeline adds nothing (it has no events).
    imp = client.post(f"/api/cases/{cid}/forensics/runs/{run['id']}/timeline", json={"limit": 50}).json()
    assert imp["added"] == 0 and imp["skipped"] == 0 and imp["event_ids"] == []

    # Raw binary registry hive (regf) is explicitly unsupported.
    hive = _upload(client, cid, "NTUSER.DAT", b"regf" + b"\x00" * 256, classification="system_log")
    run_hive = _analyze(client, cid, hive["id"]).json()
    assert run_hive["status"] == "failed"
    assert run_hive["error"]["code"] == "reg_hive_binary_unsupported"
    assert "Raw registry hive" in run_hive["error"]["message"]
    assert run_hive["result"] == {}


def test_text_log_levels_naive_and_aware_timestamps(client, case):
    cid = case["id"]
    text = "\n".join([
        "2024-03-01 10:00:00 ERROR Something failed",
        "[2024-03-01T10:00:05.123Z] WARNING Disk almost full",
        "2024-03-01T10:00:10+0200 INFO Started service",
        "a stray line with no timestamp",
        "",
    ])
    ev = _upload(client, cid, "application.log", text, classification="system_log")
    run = _analyze(client, cid, ev["id"]).json()
    assert run["status"] == "completed"
    res = run["result"]
    assert res["log_format"] == "Timestamped text/application log"
    assert any("1 text line(s) had no leading ISO-like timestamp" in w for w in res["warnings"])
    events = res["events"]
    assert len(events) == 3
    # Sorted by instant: the +0200 line is 08:00:10Z and comes first.
    assert [e["timestamp"] for e in events] == [
        "2024-03-01T08:00:10.000Z",
        "2024-03-01T10:00:00.000Z",
        "2024-03-01T10:00:05.123Z",
    ]
    assert [e["level"] for e in events] == ["INFO", "ERROR", "WARNING"]
    assert [e["message"] for e in events] == ["Started service", "Something failed", "Disk almost full"]
    assert all(e["provider"] == "text log" for e in events)
    assert [e["timestamp_certainty"] for e in events] == ["exact", "uncertain", "exact"]
    assert events[1]["timestamp_certainty"] != "exact"  # naive log timestamp stays uncertain
    assert res["summary"]["total_records"] == 3
    assert res["summary"]["levels"] == {"INFO": 1, "ERROR": 1, "WARNING": 1}

    # A file with no parsable lines is partial and warns.
    ev2 = _upload(client, cid, "garbage.log", "no timestamps\nanywhere here\n")
    run2 = _analyze(client, cid, ev2["id"]).json()
    assert run2["status"] == "partial"
    assert run2["result"]["events"] == []
    assert any("No structured events" in w for w in run2["result"]["warnings"])


def test_system_timeline_import_idempotency_and_event_cap(client, case):
    cid = case["id"]
    events = [
        {"Timestamp": "2024-04-01T12:00:00Z", "EventID": 1, "Provider": "Prov", "Message": "first aware event", "Computer": "BOX"},
        {"Timestamp": "2024-04-01T12:05:00", "EventID": 2, "Provider": "Prov", "Message": "second naive event", "Computer": "BOX"},
        {"EventID": 3, "Provider": "Prov", "Message": "third untimed event"},
    ]
    ev = _upload(client, cid, "events.json", json.dumps(events))
    run = _analyze(client, cid, ev["id"]).json()
    run_id = run["id"]
    assert run["status"] == "completed"

    before = len(get_case(client, cid)["timeline"])
    imp = client.post(f"/api/cases/{cid}/forensics/runs/{run_id}/timeline", json={"limit": 100})
    assert imp.status_code == 200, imp.text
    body = imp.json()
    assert body["added"] == 2 and body["skipped"] == 1
    assert body["run_id"] == run_id and len(body["event_ids"]) == 2
    assert len(body["case"]["timeline"]) == before + 2

    imported = [e for e in body["case"]["timeline"] if e["origin_ref"] == run_id]
    assert len(imported) == 2
    aware = next(e for e in imported if "first aware event" in e["title"])
    naive = next(e for e in imported if "second naive event" in e["title"])
    assert aware["certainty"] == "exact"
    assert naive["certainty"] == "uncertain"
    for e in imported:
        assert e["origin"] == "forensics"
        assert e["source_type"] == "system_log"
        assert e["evidence_ids"] == [ev["id"]]
        assert e["collection_at"] == run["created_at"]
        assert e["dedupe_key"].startswith(f"run:{run_id}:event:")
        assert "Prov" in e["description"] and "BOX" in e["description"] and "Event ID" in e["description"]
        assert "Imported from parsed system log evidence" in e["notes"]
        assert e["source_label"].startswith("Prov · events.json")
        assert e["title"]
    assert aware["title"] == "first aware event"
    assert aware["event_time"] == "2024-04-01T12:00:00.000Z"
    assert naive["event_time"] == "2024-04-01T12:05:00.000Z"

    # Re-import is idempotent: the untimed record is still skipped, timed ones deduped.
    again = client.post(f"/api/cases/{cid}/forensics/runs/{run_id}/timeline", json={"limit": 100}).json()
    assert again["added"] == 0 and again["skipped"] == 3
    assert len(again["case"]["timeline"]) == before + 2

    # Cap on stored events (max_events_per_analysis configurable) marks results truncated.
    settings = client.app.state.ctx.settings
    settings.max_events_per_analysis = 2
    try:
        events5 = [{"Timestamp": f"2024-04-0{i + 1}T00:00:00Z", "EventID": i, "Message": f"event {i}"} for i in range(1, 6)]
        ev_cap = _upload(client, cid, "five.json", json.dumps(events5))
        run_cap = _analyze(client, cid, ev_cap["id"]).json()
        assert run_cap["status"] == "completed"
        assert len(run_cap["result"]["events"]) == 2
        assert run_cap["result"]["summary"]["total_records"] == 5
        assert run_cap["result"]["summary"]["parsed_events"] == 2
        assert run_cap["result"]["summary"]["truncated"] is True
        assert any("capped at 2" in w for w in run_cap["result"]["warnings"])
    finally:
        settings.max_events_per_analysis = 5_000


def test_process_snapshot_json_analysis(client, case):
    cid = case["id"]
    snapshot = {
        "collected_at": "2024-05-05T05:05:05Z",
        "source": "Synthetic snapshot",
        "processes": [
            {"pid": 1, "ppid": 0, "name": "init", "exe": "/sbin/init", "username": "root",
             "cmdline": ["/sbin/init"], "create_time": "2024-05-05T05:00:00Z", "memory_rss_mb": 1.5,
             "status": "running", "ignored_field": "should be dropped"},
            "not-a-dict",
        ],
    }
    ev = _upload(client, cid, "snapshot.json", json.dumps(snapshot))
    run = _analyze(client, cid, ev["id"]).json()
    assert run["status"] == "completed"
    assert "Process snapshot: 1 process(es) recorded" in run["summary"]
    res = run["result"]
    assert res["kind"] == "process_snapshot"
    assert res["log_format"] == "Process snapshot"
    assert res["collected_at"] == "2024-05-05T05:05:05Z"
    assert res["summary"] == {"process_count": 1}
    assert res["events"] == []
    proc = res["processes"][0]
    assert proc["pid"] == 1 and proc["name"] == "init" and proc["cmdline"] == ["/sbin/init"]
    assert proc["memory_rss_mb"] == 1.5
    assert "ignored_field" not in proc
    assert len(res["processes"]) == 1
    assert res["parser"]["name"]


def test_live_process_capture_registers_evidence_then_analyzes(client, case, data_dir):
    cid = case["id"]
    r = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "processes"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mode"] == "processes"
    ev = body["evidence"]
    run = body["run"]
    assert body["evidence_id"] == ev["id"]
    assert ev["classification"] == "system_log"
    assert ev["filename"].startswith("live-processes-") and ev["filename"].endswith(".json")
    assert "live-acquisition" in ev["tags"] and "processes" in ev["tags"]
    assert ev["integrity_status"] == "verified"
    assert ev["acquired_by"] == "Local Analyst"
    assert ev["acquired_from"] == "Local host (this workstation)"
    assert ev["source"] == "Local host · Process table"
    assert ev["size"] > 0

    # Evidence was persisted as a read-only working copy under the case vault.
    original = data_dir / "evidence" / cid / ev["id"] / "original" / ev["filename"]
    assert original.is_file()
    stored_payload = json.loads(original.read_text(encoding="utf-8"))
    assert stored_payload["source"].startswith("Local host process table")
    assert stored_payload["collected_at"]
    assert isinstance(stored_payload["processes"], list) and stored_payload["processes"]

    assert run["kind"] == "system" and run["status"] == "completed"
    assert run["evidence_id"] == ev["id"]
    res = run["result"]
    assert res["kind"] == "process_snapshot"
    assert res["collected_at"] == stored_payload["collected_at"]
    assert res["summary"]["process_count"] == len(res["processes"])
    assert any(p["pid"] == os.getpid() for p in res["processes"]), "current Python process should be visible in the snapshot"
    assert any(p["name"] for p in res["processes"])
    for p in res["processes"][:5]:
        assert set(p) <= {"pid", "ppid", "name", "exe", "username", "cmdline", "create_time", "memory_rss_mb", "status"}
        assert p["pid"] is not None and "name" in p
    assert any(p["name"] for p in res["processes"])

    case_body = get_case(client, cid)
    ev_now = next(e for e in case_body["evidence"] if e["id"] == ev["id"])
    assert ev_now["analysis_status"] == "analyzed"
    assert any(a["action"] == "analysis:system" for a in ev_now["access_log"])
    assert any(x["id"] == run["id"] for x in case_body["forensics_runs"])
    # Creation of the snapshot evidence is on the timeline and audited.
    assert any(e["origin"] == "evidence" and e["origin_ref"] == ev["id"] for e in case_body["timeline"])
    ops = client.get("/api/audit", params={"case_id": cid, "q": "evidence.registered"}).json()
    assert ops["total"] == 1

    # Invalid mode is rejected by the schema.
    bad = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "filesystem"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"
    bad2 = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "events", "log_name": "Bogus"})
    assert bad2.status_code == 422


def test_live_events_platform_guard_and_error_mapping(client, case, monkeypatch):
    cid = case["id"]

    # Guard: non-Windows platforms get a clean 422 validation error.
    monkeypatch.setattr(forensics_system, "os", types.SimpleNamespace(name="posix"))
    guarded = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "events", "log_name": "System"})
    assert guarded.status_code == 422
    assert guarded.json()["error"]["code"] == "validation_error"
    assert "only available on Windows" in guarded.json()["detail"]
    assert len(get_case(client, cid)["evidence"]) == 0
    monkeypatch.undo()

    if os.name != "nt":
        pytest.skip("Windows-specific live event collection tests")

    # Empty Windows log -> clean 422 analysis_error.
    monkeypatch.setattr(forensics_system, "_powershell_events", lambda args, max_events: [])
    empty = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "events", "log_name": "Application", "max_events": 5})
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "live_collection_empty"
    assert "Application log returned no events" in empty.json()["detail"]
    assert len(get_case(client, cid)["evidence"]) == 0
    monkeypatch.undo()

    # Query failure -> clean evtx_query_failed error.
    def failing_query(args, max_events):
        raise AnalysisError("Windows event query failed: access denied", code="evtx_query_failed")

    monkeypatch.setattr(forensics_system, "_powershell_events", failing_query)
    failed = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "events", "log_name": "Security"})
    assert failed.status_code == 422
    assert failed.json()["error"]["code"] == "evtx_query_failed"
    assert len(get_case(client, cid)["evidence"]) == 0
    monkeypatch.undo()

    # Timeout -> live_collection_timeout.
    def timeout_query(args, max_events):
        raise subprocess.TimeoutExpired(cmd="powershell", timeout=90)

    monkeypatch.setattr(forensics_system, "_powershell_events", timeout_query)
    timed_out = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "events", "log_name": "System"})
    assert timed_out.status_code == 422
    assert timed_out.json()["error"]["code"] == "live_collection_timeout"
    monkeypatch.undo()

    # Successful (simulated) collection preserves evidence then analyzes it.
    raw_events = [
        {"TimeCreated": "2024-06-01T10:00:00.123Z", "Id": 7036, "ProviderName": "Service Control Manager",
         "LevelDisplayName": "Information", "Message": "The service entered the running state.",
         "RecordId": 999, "MachineName": "WIN-TEST"},
        {"TimeCreated": "2024-06-01T10:01:00.000Z", "Id": 7031, "ProviderName": "Service Control Manager",
         "LevelDisplayName": "Error", "Message": "The service terminated unexpectedly.",
         "RecordId": 1000, "MachineName": "WIN-TEST"},
    ]
    captured_args = {}

    def fake_query(args, max_events):
        captured_args["args"] = args
        captured_args["max_events"] = max_events
        return raw_events

    monkeypatch.setattr(forensics_system, "_powershell_events", fake_query)
    ok = client.post(f"/api/cases/{cid}/forensics/live-system", json={"mode": "events", "log_name": "System", "max_events": 2})
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert captured_args == {"args": ["-LogName", "'System'"], "max_events": 2}
    ev = body["evidence"]
    assert ev["classification"] == "system_log"
    assert ev["filename"].startswith("live-events-system-") and ev["filename"].endswith(".json")
    assert {"live-acquisition", "events"} <= set(ev["tags"])
    assert "Windows Event Log" in ev["source"]
    run = body["run"]
    assert run["kind"] == "system" and run["status"] == "completed"
    assert len(run["result"]["events"]) == 2
    assert run["result"]["events"][0]["event_id"] == "7036"
    assert run["result"]["events"][0]["level"] == "Information"
    assert run["result"]["events"][0]["timestamp_certainty"] == "exact"
    assert run["result"]["events"][0]["computer"] == "WIN-TEST"
    assert run["result"]["events"][1]["level"] == "Error"
    assert run["result"]["events"][1]["message"] == "The service terminated unexpectedly."
    case_body = get_case(client, cid)
    assert any(e["id"] == ev["id"] for e in case_body["evidence"])
    assert any(e["origin_ref"] == ev["id"] for e in case_body["timeline"])
    # The stored live snapshot is the normalised source (not the LLM response).
    ws = client.app.state.ctx.workspace
    stored = json.loads((ws.evidence_dir / cid / ev["id"] / "original" / ev["filename"]).read_text(encoding="utf-8"))
    assert stored["source"].startswith("Local Windows System event log")
    assert len(stored["events"]) == 2
    monkeypatch.undo()
