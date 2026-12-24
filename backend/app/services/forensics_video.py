"""Video forensics using local FFprobe / FFmpeg when available."""
from __future__ import annotations

import json
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..config import Settings
from ..storage import Workspace
from ..utils import human_size, new_id, now_iso, parse_dt, to_iso
from .evidence import add_derived_file, derived_dir, find_evidence, register_analysis, working_path
from .timeline import add_event

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run_tool(cmd: list[str], timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=NO_WINDOW)


def _safe_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _fps(value: str | None) -> float | None:
    if not value or value in {"0/0", "N/A"}:
        return None
    try:
        return round(float(Fraction(value)), 3)
    except Exception:
        return _safe_float(value)


def analyze_video(ws: Workspace, settings: Settings, case_id: str, evidence_id: str, *, extract_frames: bool = True, max_keyframes: int = 6) -> dict[str, Any]:
    case = ws.load_case(case_id)
    ev = find_evidence(case, evidence_id)
    path = working_path(ws, case, ev)
    run: dict[str, Any] = {"id": new_id("RUN"), "kind": "video", "evidence_id": evidence_id, "created_at": now_iso(), "created_by": "Local Analyst", "derived_files": []}

    def fail(message: str, code: str = "video_analysis_failed") -> dict[str, Any]:
        run.update({"status": "failed", "summary": message, "error": {"code": code, "message": message}, "result": {}})
        register_analysis(ws, case_id, run)
        return run

    if not settings.ffprobe_path:
        return fail("FFprobe is not available on this system. Install FFmpeg and ensure ffprobe is on PATH or set SENTINEL_FFPROBE.", "ffprobe_unavailable")
    try:
        probe = _run_tool([settings.ffprobe_path, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], timeout=120)
    except subprocess.TimeoutExpired:
        return fail("FFprobe timed out while reading the working copy.", "ffprobe_timeout")
    except OSError as exc:
        return fail(f"Unable to launch FFprobe: {exc}", "ffprobe_launch_failed")
    if probe.returncode != 0:
        return fail(f"FFprobe could not parse the file: {(probe.stderr or 'unknown error').strip()[:500]}", "ffprobe_parse_failed")
    try:
        data = json.loads(probe.stdout or "{}")
    except json.JSONDecodeError:
        return fail("FFprobe returned malformed JSON.", "ffprobe_bad_output")

    fmt = data.get("format") or {}
    streams = data.get("streams") or []
    video_streams = []
    audio_streams = []
    other_streams = []
    for s in streams:
        codec_type = s.get("codec_type", "other")
        entry = {
            "index": s.get("index"), "codec_type": codec_type, "codec_name": s.get("codec_name"),
            "codec_long_name": s.get("codec_long_name"), "profile": s.get("profile"),
            "duration": _safe_float(s.get("duration")), "bit_rate": _safe_float(s.get("bit_rate")),
            "tags": s.get("tags") or {},
        }
        if codec_type == "video":
            entry.update({
                "width": s.get("width"), "height": s.get("height"), "pix_fmt": s.get("pix_fmt"),
                "r_frame_rate": s.get("r_frame_rate"), "avg_frame_rate": s.get("avg_frame_rate"),
                "fps_avg": _fps(s.get("avg_frame_rate")), "fps_r": _fps(s.get("r_frame_rate")),
                "nb_frames": int(s["nb_frames"]) if str(s.get("nb_frames", "")).isdigit() else None,
                "display_aspect_ratio": s.get("display_aspect_ratio"), "sample_aspect_ratio": s.get("sample_aspect_ratio"),
                "rotation": (s.get("tags") or {}).get("rotate"),
            })
            video_streams.append(entry)
        elif codec_type == "audio":
            entry.update({"sample_rate": int(s["sample_rate"]) if str(s.get("sample_rate", "")).isdigit() else None, "channels": s.get("channels"), "channel_layout": s.get("channel_layout")})
            audio_streams.append(entry)
        else:
            other_streams.append(entry)

    duration = _safe_float(fmt.get("duration")) or next((v.get("duration") for v in video_streams if v.get("duration")), None)
    warnings: list[str] = []
    if not video_streams:
        warnings.append("No video stream was detected in the container.")
    if (fmt.get("format_name") or "").lower().find("mp4") >= 0 and (ev.get("original_filename", "").lower().endswith(".mov")):
        warnings.append("MP4-family container with a .mov extension: ISO Base Media files share this signature.")

    derived_entries: list[dict[str, Any]] = []
    frames_meta: list[dict[str, Any]] = []
    keyframes_meta: list[dict[str, Any]] = []
    out_dir = derived_dir(ws, case_id, evidence_id)
    ffmpeg_ok = bool(settings.ffmpeg_path)
    frame_errors: list[str] = []

    def extract_frame(timestamp: float, filename: str, kind: str, label: str) -> dict[str, Any] | None:
        if not ffmpeg_ok:
            return None
        target = out_dir / filename
        # Near the end of a clip the requested offset can fall after the last
        # decodable frame (duration includes the final frame's display time), so
        # retry once at an earlier timestamp instead of reporting a failed frame.
        attempts = [max(0.0, timestamp)]
        if timestamp > 0:
            attempts.append(max(0.0, timestamp - min(0.25, timestamp)))
        last_error = "no frame produced"
        for index, ts in enumerate(attempts):
            cmd = [settings.ffmpeg_path, "-hide_banner", "-loglevel", "error", "-ss", f"{ts:.3f}", "-i", str(path), "-frames:v", "1", "-q:v", "2", "-y", str(target)]
            try:
                proc = _run_tool(cmd, timeout=60)
            except Exception as exc:
                last_error = str(exc)
                break
            if proc.returncode == 0 and target.is_file() and target.stat().st_size > 0:
                timestamp = ts
                break
            last_error = (proc.stderr or "no frame produced").strip()[:200]
            if target.exists() and target.stat().st_size == 0:
                try:
                    target.unlink()
                except OSError:
                    pass
            if index == len(attempts) - 1:
                frame_errors.append(f"{label}: {last_error}")
                return None
        else:  # pragma: no cover - loop always breaks or returns
            return None
        if not target.is_file() or target.stat().st_size == 0:
            frame_errors.append(f"{label}: {last_error}")
            return None
        rel = f"derived/{filename}"
        add_derived_file(ws, case_id, evidence_id, rel, kind, f"{label} at {timestamp:.3f}s extracted to derived artifact; original untouched")
        item = {"path": rel, "filename": filename, "kind": kind, "label": label, "timestamp_seconds": round(timestamp, 3), "timestamp_iso": to_iso_seconds(timestamp), "size": target.stat().st_size}
        derived_entries.append(item)
        return item

    if extract_frames:
        if not ffmpeg_ok:
            warnings.append("FFmpeg is not available; frame extraction was skipped. Metadata analysis still completed.")
        elif video_streams:
            if duration and duration > 0:
                for idx, pct in enumerate((0.05, 0.35, 0.65, 0.95), start=1):
                    ts = duration * pct
                    item = extract_frame(ts, f"frame_{idx:02d}_{int(pct * 100)}pct.jpg", "video_frame", f"Frame at {int(pct * 100)}% of duration")
                    if item:
                        frames_meta.append(item)
            else:
                warnings.append("Duration is unavailable; percentage-based frame extraction was skipped.")
            if max_keyframes > 0:
                try:
                    kf = _run_tool([settings.ffprobe_path, "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries", "frame=pts_time,pict_type", "-of", "json", str(path)], timeout=90)
                    if kf.returncode == 0:
                        kf_data = json.loads(kf.stdout or "{}")
                        seen_times: set[float] = set()
                        for frame in kf_data.get("frames", []):
                            ts = _safe_float(frame.get("pts_time"))
                            if ts is None or any(abs(ts - x) < 0.05 for x in seen_times):
                                continue
                            seen_times.add(ts)
                            if len(keyframes_meta) >= max_keyframes:
                                break
                            idx = len(keyframes_meta) + 1
                            item = extract_frame(ts, f"keyframe_{idx:02d}.jpg", "video_keyframe", f"Keyframe {idx}")
                            if item:
                                item["pict_type"] = frame.get("pict_type")
                                keyframes_meta.append(item)
                        if not keyframes_meta and not frame_errors:
                            warnings.append("No keyframes could be extracted with the installed FFmpeg build.")
                    else:
                        warnings.append(f"Keyframe inspection failed: {(kf.stderr or 'unknown error').strip()[:200]}")
                except Exception as exc:
                    warnings.append(f"Keyframe inspection failed: {exc}")
    if frame_errors:
        warnings.append(f"{len(frame_errors)} frame extraction attempt(s) failed: {frame_errors[0]}")

    container_tags = fmt.get("tags") or {}
    creation_time = None
    for key in ("creation_time", "com.apple.quicktime.creationdate", "date"):
        raw = container_tags.get(key)
        if raw:
            try:
                creation_time = to_iso(parse_dt(raw, field_name=key))
                break
            except ValueError:
                continue

    result = {
        "tools": {"ffprobe": settings.ffprobe_path, "ffmpeg": settings.ffmpeg_path, "ffmpeg_available": ffmpeg_ok},
        "format": {
            "format_name": fmt.get("format_name"), "format_long_name": fmt.get("format_long_name"),
            "duration_seconds": duration, "duration_hms": format_hms(duration), "size_bytes": _safe_float(fmt.get("size")) or ev.get("size"),
            "bit_rate": _safe_float(fmt.get("bit_rate")), "probe_score": fmt.get("probe_score"), "tags": container_tags,
            "major_brand": container_tags.get("major_brand"), "encoder": container_tags.get("encoder"),
        },
        "video_streams": video_streams, "audio_streams": audio_streams, "other_streams": other_streams,
        "creation_time": creation_time,
        "frames": frames_meta, "keyframes": keyframes_meta,
        "derived_files": derived_entries, "frame_errors": frame_errors,
        "warnings": warnings, "stream_count": len(streams),
        "analysed_artifact": "working_copy (read-only); original preserved unmodified",
    }
    v0 = video_streams[0] if video_streams else {}
    run["result"] = result
    run["derived_files"] = derived_entries
    summary = f"{(fmt.get('format_long_name') or 'Video')} · {v0.get('codec_name') or 'no video stream'} · {v0.get('width') or '?'}×{v0.get('height') or '?'} · {v0.get('fps_avg') or '?'} fps · {format_hms(duration)} · {len(frames_meta)} frames / {len(keyframes_meta)} keyframes extracted"
    run.update({"status": "completed", "summary": summary})

    def mod(case_obj: dict[str, Any]) -> None:
        if creation_time:
            add_event(
                case_obj, title=f"Container creation_time: {ev['original_filename']}",
                description=f"Container metadata creation_time = {creation_time}. Container metadata can be edited or reset by software; treat as approximate.",
                event_time=creation_time, certainty="approximate", source_type="file",
                source_label="Container metadata (creation_time)",
                evidence_ids=[evidence_id], correlation_keys=[evidence_id.lower(), ev["sha256"], ev["original_filename"]],
                origin="forensics", origin_ref=evidence_id, dedupe_key=f"auto:video-creation:{evidence_id}",
            )

    if creation_time:
        ws.mutate_case(case_id, mod)
    register_analysis(ws, case_id, run)
    return run


def to_iso_seconds(seconds: float) -> str:
    from datetime import datetime, timedelta, timezone
    base = datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (base + timedelta(seconds=float(seconds))).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def format_hms(seconds: float | None) -> str:
    if seconds is None:
        return "unknown duration"
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}" if h else f"{m:02d}:{s:06.3f}"
