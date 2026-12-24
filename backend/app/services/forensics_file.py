"""File and image forensics. All reads target the read-only working copy."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from ..errors import AnalysisError, NotFoundError, ValidationError
from ..storage import Workspace
from ..utils import human_size, new_id, now_iso, sha256_file
from .evidence import find_evidence, original_path, register_analysis, working_path
from .forensics_common import extract_image_info, hamming_hex, identify_bytes, shannon_entropy, to_serializable
from .timeline import add_event


def _hash_working_copy(path: Path) -> dict[str, Any]:
    sha256 = hashlib.sha256()
    sha1 = hashlib.sha1()
    md5 = hashlib.md5()
    size = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            sha256.update(chunk)
            sha1.update(chunk)
            md5.update(chunk)
    return {"sha256": sha256.hexdigest(), "sha1": sha1.hexdigest(), "md5": md5.hexdigest(), "size": size}


def _exif_datetime(exif: dict[str, Any]) -> tuple[str | None, str | None]:
    for key in ("Exif.DateTimeOriginal", "DateTimeOriginal", "Exif.DateTimeDigitized", "DateTimeDigitized", "DateTime"):
        value = exif.get(key)
        if isinstance(value, str) and len(value.strip()) >= 19:
            raw = value.strip()[:19]
            try:
                from datetime import datetime, timezone
                dt = datetime.strptime(raw, "%Y:%m:%d %H:%M:%S").replace(tzinfo=timezone.utc)
                return dt.isoformat().replace("+00:00", "Z"), key
            except ValueError:
                continue
    return None, None


def _add_auto_events(ws: Workspace, case_id: str, evidence_id: str, result: dict[str, Any]) -> None:
    def mod(case: dict[str, Any]) -> None:
        ev = find_evidence(case, evidence_id)
        base_keys = [evidence_id.lower(), ev["sha256"], ev["original_filename"]]
        ts = result.get("timestamps", {})
        if ts.get("modified"):
            add_event(
                case, title=f"Filesystem modified time: {ev['original_filename']}",
                description="Filesystem modification timestamp recorded at acquisition. Filesystem clocks and metadata can be altered; treat as an approximate indicator.",
                event_time=ts["modified"], certainty="approximate", source_type="file",
                source_label="Filesystem metadata (mtime) · registered acquisition",
                evidence_ids=[evidence_id], correlation_keys=base_keys,
                origin="forensics", origin_ref=evidence_id, dedupe_key=f"auto:file-mtime:{evidence_id}",
            )
        media = result.get("media_metadata") or {}
        exif_time, exif_key = _exif_datetime(media.get("exif") or {})
        if exif_time:
            add_event(
                case, title=f"EXIF timestamp: {ev['original_filename']}",
                description=f"Camera-supplied {exif_key} = {exif_time}. EXIF timezone is not recorded (treated as UTC for ordering) and EXIF fields can be edited; certainty is therefore uncertain.",
                event_time=exif_time, certainty="uncertain", source_type="file",
                source_label=f"EXIF {exif_key} (camera-supplied)",
                evidence_ids=[evidence_id], correlation_keys=base_keys,
                origin="forensics", origin_ref=evidence_id, dedupe_key=f"auto:exif-time:{evidence_id}",
            )

    ws.mutate_case(case_id, mod)


def _base_result(ws: Workspace, case: dict[str, Any], ev: dict[str, Any], path: Path) -> dict[str, Any]:
    with open(path, "rb") as handle:
        head = handle.read(131072)
        entropy_sample = head[:1_048_576]
    hashes = _hash_working_copy(path)
    identification = identify_bytes(head, ev["original_filename"])
    timestamps = dict(ev.get("filesystem_timestamps") or {})
    timestamps.setdefault("modified", "unknown")
    timestamps["acquired_at"] = ev.get("acquired_at")
    timestamps["registered_at"] = ev.get("registered_at")
    try:
        wstat = os.stat(path)
        from datetime import datetime, timezone
        working_mtime = datetime.fromtimestamp(wstat.st_mtime, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        timestamps["working_copy_modified"] = working_mtime
        timestamps["working_copy_preserved_mtime"] = working_mtime == timestamps.get("modified")
    except OSError:
        pass
    duplicates = sorted(e["id"] for e in case.get("evidence", []) if e.get("sha256") == hashes["sha256"] and e["id"] != ev["id"])
    warnings: list[str] = []
    if identification.get("extension_match") is False:
        warnings.append(identification["note"])
    if identification["format"] == "unknown":
        warnings.append("No known file signature matched the header.")
    if hashes["sha256"] != ev["sha256"]:
        warnings.append("Working copy hash differs from the registered original hash. Do not rely on this analysis.")
    if duplicates:
        warnings.append(f"Exact duplicate content detected in evidence: {', '.join(duplicates)}")
    effective = identification.get("effective_mime") or ""
    media_metadata: dict[str, Any] | None = None
    if effective.startswith("image/"):
        media_metadata = extract_image_info(path)
        if media_metadata.get("integrity", {}).get("status") == "error":
            warnings.append(media_metadata["integrity"]["details"])
    return {
        "hashes": hashes,
        "hash_matches_registered_original": hashes["sha256"] == ev["sha256"],
        "identification": identification,
        "timestamps": timestamps,
        "entropy_bits_per_byte_sample": shannon_entropy(entropy_sample),
        "entropy_sample_bytes": len(entropy_sample),
        "duplicate_of": duplicates,
        "media_metadata": media_metadata,
        "warnings": warnings,
        "analysed_artifact": "working_copy (read-only); original preserved unmodified",
    }


def _run_header(kind: str, evidence_id: str) -> dict[str, Any]:
    return {"id": new_id("RUN"), "kind": kind, "evidence_id": evidence_id, "created_at": now_iso(), "created_by": "Local Analyst"}


def analyze_file(ws: Workspace, case_id: str, evidence_id: str) -> dict[str, Any]:
    case = ws.load_case(case_id)
    ev = find_evidence(case, evidence_id)
    path = working_path(ws, case, ev)
    result = _base_result(ws, case, ev, path)
    ident = result["identification"]
    summary_bits = [ident["description"], human_size(result["hashes"]["size"])]
    if ident.get("extension_match") is False:
        summary_bits.append("extension/signature mismatch")
    if result["duplicate_of"]:
        summary_bits.append(f"duplicate of {', '.join(result['duplicate_of'])}")
    run = _run_header("file", evidence_id)
    run.update({"status": "completed", "summary": " · ".join(summary_bits), "result": result, "derived_files": []})
    register_analysis(ws, case_id, run)
    _add_auto_events(ws, case_id, evidence_id, result)
    return run


def _perceptual_comparison(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    ah = hamming_hex(a.get("ahash", ""), b.get("ahash", ""))
    dh = hamming_hex(a.get("dhash", ""), b.get("dhash", ""))
    if ah is None or dh is None:
        return {"available": False, "assessment": "unavailable"}
    avg = (ah + dh) / 2.0
    similarity = round((1.0 - avg / 64.0) * 100.0, 2)
    if avg <= 4:
        assessment = "near_identical_perceptual"
    elif avg <= 12:
        assessment = "similar_perceptual"
    else:
        assessment = "different_perceptual"
    return {
        "available": True, "ahash_distance": ah, "dhash_distance": dh, "mean_hamming_distance": round(avg, 2),
        "similarity_percent": similarity, "assessment": assessment,
        "caveat": "Perceptual hashes are similarity indicators, not proof of common origin. Resized, cropped or edited images may differ.",
    }


def analyze_image(ws: Workspace, case_id: str, evidence_id: str) -> dict[str, Any]:
    case = ws.load_case(case_id)
    ev = find_evidence(case, evidence_id)
    path = working_path(ws, case, ev)
    info = extract_image_info(path)
    if not info.get("pillow_available") or not info.get("properties"):
        raise AnalysisError(info.get("error") or "The working copy could not be decoded as an image")
    base = _base_result(ws, case, ev, path)
    hashes = base["hashes"]
    image_hashes = info.get("perceptual_hashes") or {}

    comparisons: list[dict[str, Any]] = []
    for other_run in reversed(case.get("forensics_runs", [])):
        if other_run.get("kind") != "image" or other_run.get("evidence_id") == evidence_id or other_run.get("status") != "completed":
            continue
        other_res = other_run.get("result", {})
        other_info = other_res.get("info") or other_res.get("media_metadata") or {}
        other_ph = other_info.get("perceptual_hashes") or {}
        if not other_ph:
            continue
        if any(c["evidence_id"] == other_run["evidence_id"] for c in comparisons):
            continue
        other_ev = next((e for e in case.get("evidence", []) if e["id"] == other_run["evidence_id"]), None)
        comp = _perceptual_comparison(image_hashes, other_ph)
        comp.update({
            "evidence_id": other_run["evidence_id"],
            "filename": other_ev.get("original_filename") if other_ev else other_run["evidence_id"],
            "sha256_match": hashes["sha256"] == other_res.get("hashes", {}).get("sha256"),
            "run_id": other_run["id"],
        })
        comparisons.append(comp)

    warnings = list(base.get("warnings") or [])
    if not info.get("exif_present"):
        warnings.append("No EXIF metadata block was found in this image.")
    result = {
        "hashes": hashes, "hash_matches_registered_original": base["hash_matches_registered_original"],
        "info": info, "exif": info.get("exif", {}), "gps": info.get("gps"),
        "perceptual_hashes": image_hashes, "comparisons": comparisons,
        "duplicate_of": base["duplicate_of"], "warnings": warnings,
        "timestamps": base["timestamps"], "analysed_artifact": base["analysed_artifact"],
    }
    run = _run_header("image", evidence_id)
    props = info.get("properties", {})
    summary = f"{props.get('format', 'Image')} {props.get('width')}×{props.get('height')} · {human_size(hashes['size'])} · EXIF {'present' if info.get('exif_present') else 'absent'} · {len(comparisons)} prior image(s) compared"
    run.update({"status": "completed", "summary": summary, "result": result, "derived_files": []})
    register_analysis(ws, case_id, run)
    _add_auto_events(ws, case_id, evidence_id, {"timestamps": base["timestamps"], "media_metadata": {"exif": info.get("exif", {})}})
    return run


def compare_images(ws: Workspace, case_id: str, a_id: str, b_id: str) -> dict[str, Any]:
    if a_id == b_id:
        raise ValidationError("Select two different evidence items to compare")
    case = ws.load_case(case_id)
    ev_a = find_evidence(case, a_id)
    ev_b = find_evidence(case, b_id)
    path_a = working_path(ws, case, ev_a)
    path_b = working_path(ws, case, ev_b)
    info_a = extract_image_info(path_a)
    info_b = extract_image_info(path_b)
    if not info_a.get("properties") or not info_b.get("properties"):
        raise AnalysisError("Both evidence items must be decodable images")
    base_a = _base_result(ws, case, ev_a, path_a)
    hashes_a, hashes_b = base_a["hashes"], _hash_working_copy(path_b)
    ph_a, ph_b = info_a.get("perceptual_hashes") or {}, info_b.get("perceptual_hashes") or {}
    perceptual = _perceptual_comparison(ph_a, ph_b)
    exif_a, exif_b = info_a.get("exif") or {}, info_b.get("exif") or {}
    keys = ["Make", "Model", "Software", "DateTime", "Exif.DateTimeOriginal", "Exif.DateTimeDigitized", "Exif.ExifImageWidth", "Exif.ExifImageHeight", "Exif.LensModel", "Artist", "Copyright"]
    metadata_diff = []
    for key in keys:
        va, vb = exif_a.get(key), exif_b.get(key)
        if va != vb:
            metadata_diff.append({"field": key, "a": va, "b": vb})
    props_a, props_b = info_a.get("properties", {}), info_b.get("properties", {})
    property_diff = [
        {"field": k, "a": props_a.get(k), "b": props_b.get(k)}
        for k in ("format", "mode", "width", "height", "frames")
        if props_a.get(k) != props_b.get(k)
    ]
    sha_match = hashes_a["sha256"] == hashes_b["sha256"]
    if sha_match:
        assessment = "identical_bytes"
    elif perceptual.get("available") and perceptual["mean_hamming_distance"] <= 4:
        assessment = "near_identical_perceptual"
    elif perceptual.get("available") and perceptual["mean_hamming_distance"] <= 12:
        assessment = "similar_perceptual"
    else:
        assessment = "different_perceptual"
    run = _run_header("image_compare", a_id)
    compare = {
        "evidence_a": {"id": a_id, "filename": ev_a["original_filename"], "sha256": hashes_a["sha256"], "perceptual_hashes": ph_a, "properties": props_a},
        "evidence_b": {"id": b_id, "filename": ev_b["original_filename"], "sha256": hashes_b["sha256"], "perceptual_hashes": ph_b, "properties": props_b},
        "sha256_match": sha_match, "perceptual": perceptual, "metadata_differences": metadata_diff, "property_differences": property_diff,
        "assessment": assessment,
        "caveat": "Matching metadata or perceptual similarity does not prove common origin; metadata can be copied or edited.",
    }
    run.update({"status": "completed", "summary": f"Image comparison: {assessment.replace('_', ' ')}", "result": compare, "derived_files": []})
    register_analysis(ws, case_id, run)
    return run
