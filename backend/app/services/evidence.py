"""Evidence Vault: original preservation, working copies, hashing, custody and access logs."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
from pathlib import Path
from typing import Any, BinaryIO

from ..audit import log_error, log_operation
from ..errors import AnalysisError, NotFoundError, SentinelError, ValidationError
from ..schemas import EvidencePatch
from ..storage import Workspace
from ..utils import clean_multiline, clean_text, dt_to_iso_optional, human_size, new_id, now_iso, safe_filename, sha256_file, sha256_text, to_iso, parse_dt, unique_clean
from .timeline import add_event

ALLOWED_CLASSES = {"image", "video", "audio", "document", "archive", "network_capture", "system_log", "executable", "other"}
READ_CHUNK = 1024 * 1024


def find_evidence(case: dict[str, Any], evidence_id: str) -> dict[str, Any]:
    for ev in case.get("evidence", []):
        if ev["id"] == evidence_id:
            return ev
    raise NotFoundError(f"Evidence {evidence_id} not found")


def evidence_root(ws: Workspace, case_id: str, evidence_id: str) -> Path:
    """Resolve the storage directory for a registered evidence item safely."""
    return (ws.evidence_dir / case_id / evidence_id).resolve()


def _ensure_within(base: Path, target: Path) -> Path:
    base_res = base.resolve()
    target_res = target.resolve()
    try:
        target_res.relative_to(base_res)
    except ValueError as exc:
        raise ValidationError("Unsafe storage path") from exc
    return target_res


def original_path(ws: Workspace, case: dict[str, Any], evidence: dict[str, Any]) -> Path:
    root = evidence_root(ws, case["id"], evidence["id"])
    path = _ensure_within(root, root / evidence["storage"]["original"])
    if not path.is_file():
        raise AnalysisError("Stored original evidence file is missing", code="original_missing")
    return path


def working_path(ws: Workspace, case: dict[str, Any], evidence: dict[str, Any]) -> Path:
    root = evidence_root(ws, case["id"], evidence["id"])
    path = _ensure_within(root, root / evidence["storage"]["working"])
    if not path.is_file():
        raise AnalysisError("Working copy is missing; original evidence remains preserved", code="working_missing")
    return path


def derived_dir(ws: Workspace, case_id: str, evidence_id: str) -> Path:
    path = evidence_root(ws, case_id, evidence_id) / "derived"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_derived(ws: Workspace, case_id: str, evidence_id: str, relative: str) -> Path:
    root = evidence_root(ws, case_id, evidence_id) / "derived"
    candidate = _ensure_within(root, (root / relative))
    if not candidate.is_file():
        raise NotFoundError("Derived artifact not found")
    return candidate


def _set_readonly(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IREAD)
    except OSError:
        pass


def _set_writable(path: Path) -> None:
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def _cleanup_new_dir(path: Path) -> None:
    if not path.exists():
        return
    for child in path.rglob("*"):
        if child.is_file():
            _set_writable(child)
    shutil.rmtree(path, ignore_errors=True)


def register_evidence(
    ws: Workspace,
    *,
    case_id: str,
    fileobj: BinaryIO,
    filename: str,
    max_upload_mb: int,
    description: str = "",
    source: str = "",
    acquired_from: str = "",
    acquired_by: str = "Local Analyst",
    acquired_at: str | None = None,
    classification: str = "other",
    tags: list[str] | None = None,
    notes: str = "",
    linked_entity_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Acquire a file into the vault.

    Original bytes are streamed to disk and hashed. A separate working copy is then
    produced and re-hashed. Both are set read-only. Analyses only ever read the
    working copy; derived artifacts are written under ``derived/``.
    """
    try:
        case = ws.load_case(case_id)
    except KeyError:
        raise NotFoundError(f"Case {case_id} was not found") from None
    if classification not in ALLOWED_CLASSES:
        raise ValidationError(f"Unsupported evidence classification: {classification}")
    registered_at = now_iso()
    acquired_iso = dt_to_iso_optional(acquired_at, "acquired_at") if acquired_at else registered_at
    if acquired_iso is None:
        acquired_iso = registered_at
    if parse_dt(acquired_iso) > parse_dt(now_iso()):
        # Future acquisition timestamps are usually data-entry errors and undermine timeline integrity.
        raise ValidationError("Acquisition time cannot be in the future")
    entity_ids_clean = unique_clean(linked_entity_ids or [], max_len=80, limit=200)
    known_entities = {e["id"] for e in case.get("entities", [])}
    unknown = [i for i in entity_ids_clean if i not in known_entities]
    if unknown:
        raise ValidationError(f"Unknown linked entity reference(s): {', '.join(unknown[:5])}")

    evidence_id = new_id("EV", 10)
    ev_dir = evidence_root(ws, case_id, evidence_id)
    original_dir = ev_dir / "original"
    working_dir = ev_dir / "working"
    (ev_dir / "derived").mkdir(parents=True, exist_ok=True)
    original_dir.mkdir(parents=True, exist_ok=True)
    working_dir.mkdir(parents=True, exist_ok=True)
    stored_name = safe_filename(filename, fallback="evidence.bin")
    original_tmp = original_dir / f".{stored_name}.part"
    original_final = original_dir / stored_name
    working_tmp = working_dir / f".{stored_name}.part"
    working_final = working_dir / stored_name
    max_bytes = max_upload_mb * 1024 * 1024

    sha256 = hashlib.sha256()
    sha1 = hashlib.sha1()
    md5 = hashlib.md5()
    size = 0
    try:
        with open(original_tmp, "wb") as out:
            while True:
                chunk = fileobj.read(READ_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise ValidationError(f"File exceeds the configured {max_upload_mb} MB upload limit")
                sha256.update(chunk)
                sha1.update(chunk)
                md5.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
        if size == 0:
            raise ValidationError("Empty files cannot be registered as evidence")
        os.replace(original_tmp, original_final)
        # Working copy is created from the preserved original; the original is never analysed directly.
        with open(original_final, "rb") as src, open(working_tmp, "wb") as dst:
            shutil.copyfileobj(src, dst, length=READ_CHUNK)
            dst.flush()
            os.fsync(dst.fileno())
        os.replace(working_tmp, working_final)
        # Preserve the original's modified/accessed times on the working copy so media
        # and file analyses observe the same filesystem timestamps on a copy.
        try:
            shutil.copystat(original_final, working_final)
        except OSError:
            pass
        working_hash = sha256_file(working_final)
        if working_hash != sha256.hexdigest():
            raise AnalysisError("Working copy integrity check failed; registration aborted", code="copy_verification_failed")
        _set_readonly(original_final)
        _set_readonly(working_final)
        stat_info = os.stat(original_final)
    except SentinelError:
        _cleanup_new_dir(ev_dir)
        raise
    except OSError as exc:
        _cleanup_new_dir(ev_dir)
        log_error(ws, case_id=case_id, operation="evidence.register", error=exc, include_traceback=True)
        raise AnalysisError(f"Unable to store evidence file: {exc}", code="storage_error") from exc

    original_sha = sha256.hexdigest()
    evidence: dict[str, Any] = {}
    duplicate_of: list[str] = []
    from datetime import datetime, timezone

    def _ts(value: float) -> str:
        return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    filesystem_timestamps = {
        "modified": _ts(stat_info.st_mtime),
        "accessed": _ts(stat_info.st_atime),
        "created": _ts(getattr(stat_info, "st_birthtime", stat_info.st_ctime)),
        "ctime": _ts(stat_info.st_ctime),
        "captured_from": "original file filesystem metadata at acquisition",
    }

    def mod(case: dict[str, Any]) -> None:
        nonlocal duplicate_of
        duplicate_of = [e["id"] for e in case.get("evidence", []) if e.get("sha256") == original_sha]
        now = now_iso()
        record = {
            "id": evidence_id,
            "case_id": case_id,
            "filename": stored_name,
            "original_filename": clean_text(filename, max_len=240) or stored_name,
            "size": size,
            "size_human": human_size(size),
            "sha256": original_sha,
            "sha1": sha1.hexdigest(),
            "md5": md5.hexdigest(),
            "storage": {"original": f"original/{stored_name}", "working": f"working/{stored_name}"},
            "classification": classification,
            "description": clean_multiline(description, max_len=4000),
            "source": clean_text(source, max_len=300),
            "acquired_from": clean_text(acquired_from, max_len=500),
            "acquired_by": clean_text(acquired_by, max_len=120) or "Local Analyst",
            "acquired_at": acquired_iso,
            "registered_at": registered_at,
            "collected_at": registered_at,
            "filesystem_timestamps": filesystem_timestamps,
            "tags": unique_clean(tags or [], max_len=60, limit=50),
            "notes": clean_multiline(notes, max_len=4000),
            "integrity_status": "verified",
            "verified_at": now,
            "duplicate_of": duplicate_of,
            "linked_entity_ids": entity_ids_clean,
            "analyses": [],
            "derived_files": [],
            "timeline_event_ids": [],
            "custody": [
                {
                    "id": new_id("COC"),
                    "timestamp": now,
                    "action": "acquired_and_preserved",
                    "actor": clean_text(acquired_by, max_len=120) or "Local Analyst",
                    "details": f"Original acquired ({human_size(size)}), SHA-256 {original_sha}. Working copy created and hash-matched. Original set read-only.",
                    "sha256": original_sha,
                }
            ],
            "access_log": [
                {"timestamp": now, "action": "registered", "actor": "Local Analyst", "details": "Evidence registered in vault"}
            ],
        }
        case.setdefault("evidence", []).append(record)
        evidence.update(record)
        for ent in case.get("entities", []):
            if ent["id"] in entity_ids_clean:
                linked = ent.setdefault("evidence_ids", [])
                if evidence_id not in linked:
                    linked.append(evidence_id)
        event = add_event(
            case,
            title=f"Evidence acquired: {record['original_filename']}",
            description=f"Evidence {evidence_id} acquired from {record['acquired_from'] or 'unspecified source'}. {record['description']}".strip(),
            event_time=acquired_iso,
            certainty="exact",
            source_type="evidence",
            source_label=f"Acquisition record · {record['acquired_by']}",
            evidence_ids=[evidence_id],
            entity_ids=entity_ids_clean,
            correlation_keys=[evidence_id.lower(), original_sha, record["original_filename"]],
            origin="evidence",
            origin_ref=evidence_id,
            dedupe_key=f"evidence-acquired:{evidence_id}",
            collection_at=registered_at,
        )
        if event:
            record["timeline_event_ids"].append(event["id"])

    ws.mutate_case(case_id, mod)
    log_operation(
        ws, "evidence", "evidence.registered", case_id=case_id, target_type="evidence", target_id=evidence_id,
        details=f"Evidence registered: {stored_name} ({human_size(size)}) SHA-256 {original_sha}" + (f"; duplicate of {', '.join(duplicate_of)}" if duplicate_of else ""),
        metadata={"sha256": original_sha, "size": size, "classification": classification, "duplicate_of": duplicate_of},
    )
    return evidence


def patch_evidence(ws: Workspace, case_id: str, evidence_id: str, payload: EvidencePatch) -> dict[str, Any]:
    changes = payload.model_dump(exclude_unset=True)

    def mod(case: dict[str, Any]) -> None:
        ev = find_evidence(case, evidence_id)
        known_entities = {e["id"] for e in case.get("entities", [])}
        if "linked_entity_ids" in changes and changes["linked_entity_ids"] is not None:
            linked = unique_clean(changes["linked_entity_ids"], max_len=80, limit=200)
            unknown = [i for i in linked if i not in known_entities]
            if unknown:
                raise ValidationError(f"Unknown linked entity reference(s): {', '.join(unknown[:5])}")
            old = set(ev.get("linked_entity_ids", []))
            new = set(linked)
            for ent in case.get("entities", []):
                ids = set(ent.get("evidence_ids", []))
                if ent["id"] in new:
                    ids.add(evidence_id)
                if ent["id"] in old and ent["id"] not in new:
                    ids.discard(evidence_id)
                ent["evidence_ids"] = sorted(ids)
            ev["linked_entity_ids"] = linked
        if "tags" in changes and changes["tags"] is not None:
            ev["tags"] = unique_clean(changes["tags"], max_len=60, limit=50)
        if "description" in changes and changes["description"] is not None:
            ev["description"] = clean_multiline(changes["description"], max_len=4000)
        if "notes" in changes and changes["notes"] is not None:
            ev["notes"] = clean_multiline(changes["notes"], max_len=4000)
        if "classification" in changes and changes["classification"] is not None:
            if changes["classification"] not in ALLOWED_CLASSES:
                raise ValidationError("Unsupported evidence classification")
            ev["classification"] = changes["classification"]
        ev["updated_at"] = now_iso()

    case, _ = ws.mutate_case(case_id, mod)
    log_operation(ws, "evidence", "evidence.updated", case_id=case_id, target_type="evidence", target_id=evidence_id, details=f"Evidence metadata updated: {', '.join(sorted(changes))}")
    return case


def verify_evidence(ws: Workspace, case_id: str, evidence_id: str) -> dict[str, Any]:
    case = ws.load_case(case_id)
    ev = find_evidence(case, evidence_id)
    path = original_path(ws, case, ev)
    actual = sha256_file(path)
    expected = ev["sha256"]
    match = actual == expected
    verified_at = now_iso()
    result = {"evidence_id": evidence_id, "expected_sha256": expected, "actual_sha256": actual, "match": match, "verified_at": verified_at}

    def mod(case: dict[str, Any]) -> None:
        item = find_evidence(case, evidence_id)
        item["integrity_status"] = "verified" if match else "mismatch"
        item["verified_at"] = verified_at
        item.setdefault("custody", []).append({
            "id": new_id("COC"), "timestamp": verified_at, "action": "integrity_verified" if match else "integrity_mismatch",
            "actor": "Local Analyst", "sha256": actual,
            "details": "Recalculated SHA-256 of preserved original." + (" Hash matches registered value." if match else " HASH MISMATCH — original may have been altered or corrupted."),
        })
        item.setdefault("access_log", []).append({"timestamp": verified_at, "action": "integrity_verification", "actor": "Local Analyst", "details": "Original read for SHA-256 verification"})

    ws.mutate_case(case_id, mod)
    log_operation(ws, "evidence", "evidence.verified", case_id=case_id, target_type="evidence", target_id=evidence_id, status="success" if match else "failure", details=("Integrity verified" if match else "INTEGRITY MISMATCH detected") + f": {actual}")
    return result


def verify_all(ws: Workspace, case_id: str) -> list[dict[str, Any]]:
    case = ws.load_case(case_id)
    results = []
    for ev in case.get("evidence", []):
        try:
            results.append(verify_evidence(ws, case_id, ev["id"]))
        except Exception as exc:  # keep verifying other items, report the failure truthfully
            log_error(ws, case_id=case_id, operation="evidence.verify_all", error=exc)
            results.append({"evidence_id": ev["id"], "expected_sha256": ev.get("sha256"), "actual_sha256": None, "match": False, "error": str(exc), "verified_at": now_iso()})
    return results


def record_access(ws: Workspace, case_id: str, evidence_id: str, action: str, details: str) -> None:
    timestamp = now_iso()

    def mod(case: dict[str, Any]) -> None:
        ev = find_evidence(case, evidence_id)
        ev.setdefault("access_log", []).append({"timestamp": timestamp, "action": action, "actor": "Local Analyst", "details": details})

    ws.mutate_case(case_id, mod)
    log_operation(ws, "evidence", f"evidence.{action}", case_id=case_id, target_type="evidence", target_id=evidence_id, details=details)


def add_derived_file(ws: Workspace, case_id: str, evidence_id: str, rel_path: str, kind: str, description: str) -> None:
    def mod(case: dict[str, Any]) -> None:
        ev = find_evidence(case, evidence_id)
        ev.setdefault("derived_files", []).append({"path": rel_path.replace("\\", "/"), "kind": kind, "description": description, "created_at": now_iso()})

    ws.mutate_case(case_id, mod)


def register_analysis(
    ws: Workspace,
    case_id: str,
    run: dict[str, Any],
) -> dict[str, Any]:
    """Persist a forensic analysis run and update the evidence access history."""
    def mod(case: dict[str, Any]) -> None:
        ev = find_evidence(case, run["evidence_id"])
        ev.setdefault("analyses", []).append({
            "run_id": run["id"], "kind": run["kind"], "status": run["status"], "summary": run.get("summary", ""),
            "created_at": run["created_at"],
        })
        if run["status"] in {"completed", "partial"}:
            ev["analysis_status"] = "analyzed"
        ev["last_analyzed_at"] = run["created_at"]
        ev.setdefault("access_log", []).append({
            "timestamp": run["created_at"], "action": f"analysis:{run['kind']}", "actor": "Local Analyst",
            "details": f"Read-only analysis of working copy ({run['id']}); original not modified. {run.get('summary', '')}".strip(),
        })
        ev.setdefault("custody", []).append({
            "id": new_id("COC"), "timestamp": run["created_at"], "action": "analyzed_working_copy", "actor": "Local Analyst",
            "details": f"{run['kind']} analysis {run['id']} performed on working copy. Original preserved unmodified.",
        })
        case.setdefault("forensics_runs", []).append(run)

    ws.mutate_case(case_id, mod)
    log_operation(
        ws, "forensics", f"forensics.{run['kind']}", case_id=case_id, target_type="evidence", target_id=run["evidence_id"],
        status="success" if run["status"] in {"completed", "partial"} else ("failure" if run["status"] == "failed" else "warning"),
        details=f"{run['kind']} analysis {run['id']}: {run.get('summary', '')}", metadata={"run_id": run["id"]},
    )
    return run


def manifest(case: dict[str, Any]) -> dict[str, Any]:
    body = {
        "manifest_version": 1,
        "generated_at": now_iso(),
        "case": {"id": case["id"], "title": case["title"], "status": case["status"]},
        "hash_algorithm": "SHA-256",
        "evidence": [
            {
                "id": ev["id"], "filename": ev.get("original_filename"), "stored_filename": ev.get("filename"),
                "size": ev.get("size"), "sha256": ev.get("sha256"), "sha1": ev.get("sha1"), "md5": ev.get("md5"),
                "classification": ev.get("classification"), "acquired_at": ev.get("acquired_at"),
                "registered_at": ev.get("registered_at"), "acquired_by": ev.get("acquired_by"),
                "source": ev.get("source"), "acquired_from": ev.get("acquired_from"),
                "integrity_status": ev.get("integrity_status"), "verified_at": ev.get("verified_at"),
                "duplicate_of": ev.get("duplicate_of", []), "linked_entity_ids": ev.get("linked_entity_ids", []),
                "custody": ev.get("custody", []),
            }
            for ev in case.get("evidence", [])
        ],
    }
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    body["manifest_sha256"] = sha256_text(canonical)
    return body
