"""Video forensics using locally generated MP4 files (skipped gracefully without FFmpeg)."""
from __future__ import annotations

import shutil
import subprocess

import pytest

from tests.helpers import error_code, get_case, upload_ok


@pytest.fixture(scope="session")
def sample_mp4(tmp_path_factory) -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg is not installed on this machine")
    out = tmp_path_factory.mktemp("video") / "sample.mp4"
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=duration=1.2:size=160x120:rate=10",
        "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-g", "4",
        "-metadata", "creation_time=2024-03-15T12:00:00Z",
        str(out),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"ffmpeg could not generate a test video: {exc}")
    if proc.returncode != 0 or not out.is_file() or out.stat().st_size == 0:
        pytest.skip(f"ffmpeg failed to generate a test video: {proc.stderr[:200]}")
    return out.read_bytes()


def _video_upload(client, cid, data: bytes, filename: str = "clip.mp4"):
    return upload_ok(client, cid, filename=filename, data=data, classification="video", content_type="video/mp4")


def test_video_analysis_extracts_metadata_frames_and_keyframes(client, case, sample_mp4):
    cid = case["id"]
    ev = _video_upload(client, cid, sample_mp4)
    r = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/analyze", json={"kind": "video", "extract_frames": True, "max_keyframes": 2})
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["kind"] == "video" and run["evidence_id"] == ev["id"]
    assert run["status"] == "completed", run.get("error")
    assert run["id"].startswith("RUN-")
    res = run["result"]

    tools = res["tools"]
    assert tools["ffprobe"] and tools["ffmpeg"] and tools["ffmpeg_available"] is True
    fmt = res["format"]
    assert "mp4" in fmt["format_name"]
    assert fmt["duration_seconds"] == pytest.approx(1.2, abs=0.35)
    assert "00:01" in fmt["duration_hms"] or fmt["duration_hms"].startswith("0:01")
    assert fmt["size_bytes"] == len(sample_mp4)
    assert fmt["bit_rate"] and fmt["bit_rate"] > 0
    assert res["stream_count"] >= 1
    assert res["analysed_artifact"].startswith("working_copy")

    vstreams = res["video_streams"]
    assert len(vstreams) == 1
    v = vstreams[0]
    assert v["codec_name"] == "mpeg4"
    assert v["width"] == 160 and v["height"] == 120
    assert v["fps_avg"] == pytest.approx(10.0, abs=0.5)
    assert v["codec_type"] == "video"
    assert v["nb_frames"] == 12 or v["nb_frames"] is None
    assert res["audio_streams"] == []

    # Frames from fixed percentages + keyframes; all registered as derived artifacts.
    assert 3 <= len(res["frames"]) <= 4
    assert len(res["keyframes"]) == 2
    assert res["frame_errors"] == []
    assert res["derived_files"] == res["frames"] + res["keyframes"]
    assert len(run["derived_files"]) == len(res["derived_files"])
    for item in res["derived_files"]:
        assert item["path"].startswith("derived/") and item["path"].endswith(".jpg")
        assert item["size"] > 0
        assert item["kind"] in {"video_frame", "video_keyframe"}
        assert item["timestamp_iso"].endswith("Z")
        assert item["timestamp_seconds"] >= 0
    frame_ticks = [f["timestamp_seconds"] for f in res["frames"]]
    assert frame_ticks == sorted(frame_ticks)
    assert all("pict_type" in k for k in res["keyframes"])
    assert "frames" in run["summary"] and "keyframes extracted" in run["summary"]

    # The original working copy is untouched, derived frames exist on disk and download via API.
    ws = client.app.state.ctx.workspace
    derived_root = ws.evidence_dir / cid / ev["id"] / "derived"
    for item in res["derived_files"]:
        assert (derived_root / item["filename"]).is_file()
    first = res["derived_files"][0]
    dl = client.get(f"/api/cases/{cid}/evidence/{ev['id']}/derived/{first['filename']}")
    assert dl.status_code == 200, dl.text
    assert dl.content[:2] == b"\xff\xd8"  # JPEG SOI
    assert len(dl.content) == first["size"]

    body = get_case(client, cid)
    ev_now = body["evidence"][0]
    assert ev_now["analysis_status"] == "analyzed"
    assert {d["path"] for d in ev_now["derived_files"]} == {d["path"] for d in res["derived_files"]}
    assert any(c["action"] == "analyzed_working_copy" for c in ev_now["custody"])
    assert any(a["action"] == "analysis:video" for a in ev_now["access_log"])
    assert body["forensics_runs"][-1]["id"] == run["id"]

    # Container creation_time becomes an approximate auto timeline event when present.
    if res["creation_time"]:
        assert res["creation_time"].endswith("Z")
        events = [e for e in body["timeline"] if e["title"].startswith("Container creation_time:")]
        assert len(events) == 1
        assert events[0]["certainty"] == "approximate"
        assert events[0]["event_time"] == res["creation_time"]
        assert events[0]["source_type"] == "file"
        assert events[0]["evidence_ids"] == [ev["id"]]
        assert events[0]["origin"] == "forensics"


def test_video_analysis_without_frame_extraction_and_second_run(client, case, sample_mp4):
    cid = case["id"]
    ev = _video_upload(client, cid, sample_mp4, filename="second.mp4")
    # Dedicated /video route, no frame extraction.
    r = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/video", json={"extract_frames": False, "max_keyframes": 0})
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["status"] == "completed"
    res = run["result"]
    assert res["frames"] == [] and res["keyframes"] == [] and res["derived_files"] == []
    assert res["video_streams"][0]["width"] == 160
    body = get_case(client, cid)
    ev_now = body["evidence"][0]
    assert ev_now["derived_files"] == []
    assert "0 frames / 0 keyframes extracted" in run["summary"]

    # Route with max_keyframes only (extract_frames false) also skips everything.
    r2 = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/analyze", json={"kind": "video", "extract_frames": False, "max_keyframes": 1})
    assert r2.status_code == 200 and r2.json()["id"] != run["id"]
    assert r2.json()["result"]["keyframes"] == []
    # Invalid payloads rejected by schema.
    assert client.post(f"/api/cases/{cid}/evidence/{ev['id']}/video", json={"max_keyframes": 99}).status_code == 422
    assert client.post(f"/api/cases/{cid}/evidence/{ev['id']}/analyze", json={"kind": "video", "max_keyframes": -1}).status_code == 422


def test_video_analysis_missing_ffprobe_and_invalid_file(client, case, sample_mp4):
    cid = case["id"]
    settings = client.app.state.ctx.settings
    ev = _video_upload(client, cid, sample_mp4)

    # A text file is not a valid media container -> failed run with parse error, still recorded.
    text_ev = upload_ok(client, cid, filename="notvideo.mp4", data=b"this is definitely not an mp4 container" * 4, classification="video")
    bad = client.post(f"/api/cases/{cid}/evidence/{text_ev['id']}/analyze", json={"kind": "video", "extract_frames": False})
    assert bad.status_code == 200, bad.text
    bad_run = bad.json()
    assert bad_run["status"] == "failed"
    assert bad_run["error"]["code"] == "ffprobe_parse_failed"
    assert bad_run["error"]["message"]
    assert bad_run["result"] == {}
    body = get_case(client, cid)
    assert any(x["id"] == bad_run["id"] for x in body["forensics_runs"])
    failed_ev = next(e for e in body["evidence"] if e["id"] == text_ev["id"])
    assert failed_ev["analyses"][-1]["status"] == "failed"
    assert failed_ev.get("analysis_status") != "analyzed"  # only completed/partial count as analysed
    failures = client.get("/api/audit", params={"case_id": cid, "status": "failure"}).json()
    assert any(o["action"] == "forensics.video" and o["target_id"] == text_ev["id"] for o in failures["operations"])

    # Simulate FFprobe not installed.
    original = settings.ffprobe_path
    settings.ffprobe_path = None
    try:
        r = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/analyze", json={"kind": "video"})
        assert r.status_code == 200, r.text
        run = r.json()
        assert run["status"] == "failed"
        assert run["error"]["code"] == "ffprobe_unavailable"
        assert "FFprobe" in run["error"]["message"]
        assert run["result"] == {}
        assert "FFprobe is not available" in run["summary"]
    finally:
        settings.ffprobe_path = original

    # Missing evidence still yields a clean 404.
    missing = client.post(f"/api/cases/{cid}/evidence/EV-NOPE/analyze", json={"kind": "video"})
    assert missing.status_code == 404 and error_code(missing) == "not_found"


def test_video_ffmpeg_absent_still_completes_metadata(client, case, sample_mp4):
    cid = case["id"]
    settings = client.app.state.ctx.settings
    ev = _video_upload(client, cid, sample_mp4)
    original = settings.ffmpeg_path
    settings.ffmpeg_path = None
    try:
        r = client.post(f"/api/cases/{cid}/evidence/{ev['id']}/analyze", json={"kind": "video", "extract_frames": True, "max_keyframes": 2})
        assert r.status_code == 200, r.text
        run = r.json()
        assert run["status"] == "completed"
        res = run["result"]
        assert res["tools"]["ffmpeg_available"] is False
        assert res["frames"] == [] and res["keyframes"] == [] and res["derived_files"] == []
        assert any("FFmpeg is not available" in w for w in res["warnings"])
        assert res["video_streams"][0]["width"] == 160
    finally:
        settings.ffmpeg_path = original
