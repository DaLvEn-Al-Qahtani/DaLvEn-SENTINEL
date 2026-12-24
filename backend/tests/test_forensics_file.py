"""File and image forensics: signature identification, EXIF, perceptual comparison, auto events."""
from __future__ import annotations

import io

import pytest
from PIL import Image

from tests.helpers import error_code, get_case, upload_ok


def _png_bytes(color=(120, 40, 200), size=(64, 48), exif=None, **save_kwargs) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color)
    img.save(buf, format="PNG", exif=exif, **save_kwargs)
    return buf.getvalue()


def _jpeg_bytes(color=(200, 80, 40), size=(64, 48), exif=None) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color)
    kwargs = {"quality": 90}
    if exif is not None:
        kwargs["exif"] = exif
    img.save(buf, format="JPEG", **kwargs)
    return buf.getvalue()


def _exif(make="SentinelCam", model="SC-1", taken="2023:05:10 14:30:00", gps=True):
    exif = Image.Exif()
    exif[271] = make
    exif[272] = model
    if taken:
        exif[0x8769] = {36867: taken, 36868: taken}
    if gps:
        exif[0x8825] = {1: "N", 2: (51.0, 30.0, 0.0), 3: "W", 4: (0.0, 7.0, 0.0)}
    return exif


def _analyze(client, cid, eid, kind="file", **extra):
    return client.post(f"/api/cases/{cid}/evidence/{eid}/analyze", json={"kind": kind, **extra})


def test_file_analysis_detects_signature_mismatch_and_registers_run(client, case):
    cid = case["id"]
    # Windows executable bytes disguised with a .jpg extension.
    fake_jpg = b"MZ" + b"\x90" * 200
    ev = upload_ok(client, cid, filename="invoice.jpg", data=fake_jpg, classification="document")
    r = _analyze(client, cid, ev["id"], kind="file")
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["id"].startswith("RUN-")
    assert run["kind"] == "file" and run["evidence_id"] == ev["id"]
    assert run["status"] == "completed"
    assert "extension/signature mismatch" in run["summary"]
    res = run["result"]
    assert res["hashes"]["sha256"] == ev["sha256"]
    assert res["hashes"]["size"] == len(fake_jpg)
    assert res["hash_matches_registered_original"] is True
    ident = res["identification"]
    assert ident["format"] == "pe"
    assert ident["extension_match"] is False
    assert "Extension does not match" in ident["note"]
    assert ident["description"]
    assert res["duplicate_of"] == []
    assert res["analysed_artifact"].startswith("working_copy")
    assert res["entropy_sample_bytes"] == len(fake_jpg)
    assert 0 <= res["entropy_bits_per_byte_sample"] <= 8
    assert res["media_metadata"] is None
    assert any("Extension does not match" in w for w in res["warnings"])
    assert "modified" in res["timestamps"]
    assert res["timestamps"]["acquired_at"] == ev["acquired_at"]
    assert "working_copy_modified" in res["timestamps"]
    assert isinstance(res["timestamps"]["working_copy_preserved_mtime"], bool)

    # Run is stored on the case, listed and retrievable.
    body = get_case(client, cid)
    assert body["forensics_runs"][-1]["id"] == run["id"]
    ev_now = body["evidence"][0]
    assert ev_now["analysis_status"] == "analyzed"
    assert ev_now["analyses"][-1]["run_id"] == run["id"]
    assert ev_now["analyses"][-1]["kind"] == "file"
    assert any(a["action"] == "analysis:file" for a in ev_now["access_log"])
    assert any(c["action"] == "analyzed_working_copy" for c in ev_now["custody"])

    listing = client.get(f"/api/cases/{cid}/forensics/runs", params={"kind": "file", "evidence_id": ev["id"]}).json()
    assert listing["total"] == 1 and listing["runs"][0]["id"] == run["id"]
    assert client.get(f"/api/cases/{cid}/forensics/runs", params={"kind": "video"}).json()["total"] == 0
    got = client.get(f"/api/cases/{cid}/forensics/runs/{run['id']}")
    assert got.status_code == 200 and got.json()["result"]["identification"]["format"] == "pe"
    missing = client.get(f"/api/cases/{cid}/forensics/runs/RUN-NOPE")
    assert missing.status_code == 404 and error_code(missing) == "not_found"

    # A filesystem-mtime timeline event is created once, as an approximate indicator.
    body = get_case(client, cid)
    mtime_events = [e for e in body["timeline"] if e["origin"] == "forensics" and e["title"].startswith("Filesystem modified time")]
    assert len(mtime_events) == 1
    mt = mtime_events[0]
    assert mt["certainty"] == "approximate"
    assert mt["source_type"] == "file"
    assert mt["evidence_ids"] == [ev["id"]]
    assert mt["origin_ref"] == ev["id"]
    assert ev["id"].lower() in mt["correlation_keys"]
    assert ev["sha256"] in mt["correlation_keys"]
    assert "invoice.jpg" in mt["title"]

    # Re-analysing does not duplicate the auto event (dedupe_key) but does add a new run.
    r2 = _analyze(client, cid, ev["id"], kind="file")
    assert r2.status_code == 200 and r2.json()["id"] != run["id"]
    body = get_case(client, cid)
    assert len([e for e in body["timeline"] if e["origin"] == "forensics"]) == 1
    assert len(body["forensics_runs"]) == 2
    # The audit trail captured the analysis run with success status.
    audit = client.get("/api/audit", params={"case_id": cid, "q": "forensics.file"}).json()
    assert audit["total"] == 2
    assert audit["operations"][0]["category"] == "forensics"


def test_file_analysis_duplicates_entropy_and_unknown_format(client, case):
    cid = case["id"]
    data = b"duplicate forensic payload " * 50
    ev_a = upload_ok(client, cid, filename="a.txt", data=data, classification="document")
    ev_b = upload_ok(client, cid, filename="b.txt", data=data, classification="document")
    run_b = _analyze(client, cid, ev_b["id"]).json()
    assert run_b["result"]["duplicate_of"] == [ev_a["id"]]
    assert any("Exact duplicate content detected" in w for w in run_b["result"]["warnings"])
    assert "duplicate of" in run_b["summary"]
    assert run_b["result"]["identification"]["extension_match"] is not False  # .txt not a magic-based signature

    # Low-entropy / unknown signature file.
    zeros = b"\x00" * 4096
    ev_zero = upload_ok(client, cid, filename="zeroes.dat", data=zeros, classification="other")
    run_zero = _analyze(client, cid, ev_zero["id"]).json()
    assert run_zero["result"]["entropy_bits_per_byte_sample"] == 0.0
    assert run_zero["result"]["entropy_sample_bytes"] == len(zeros)
    assert run_zero["result"]["identification"]["format"] == "unknown"
    assert any("No known file signature" in w for w in run_zero["result"]["warnings"])

    # Recognised formats: PDF and ZIP headers.
    pdf = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n"
    ev_pdf = upload_ok(client, cid, filename="report.pdf", data=pdf, classification="document")
    run_pdf = _analyze(client, cid, ev_pdf["id"]).json()
    assert run_pdf["result"]["identification"]["format"] == "pdf"
    assert run_pdf["result"]["identification"]["extension_match"] is True
    assert run_pdf["result"]["entropy_bits_per_byte_sample"] > 0
    zip_bytes = b"PK\x03\x04" + b"\x00" * 30
    ev_zip = upload_ok(client, cid, filename="archive.zip", data=zip_bytes, classification="archive")
    run_zip = _analyze(client, cid, ev_zip["id"]).json()
    assert run_zip["result"]["identification"]["format"] in {"zip", "docx", "xlsx", "pptx"}


def test_jpeg_and_png_image_analysis_with_exif_gps_and_auto_events(client, case):
    cid = case["id"]
    jpeg = _jpeg_bytes(exif=_exif(taken="2023:05:10 14:30:00"))
    png = _png_bytes(exif=_exif(make="OtherCam", model="OC-2", taken="2022:01:02 03:04:05"))

    ev_jpeg = upload_ok(client, cid, filename="photo.jpg", data=jpeg, classification="image", content_type="image/jpeg")
    ev_png = upload_ok(client, cid, filename="diagram.png", data=png, classification="image", content_type="image/png")

    r_jpeg = _analyze(client, cid, ev_jpeg["id"], kind="image")
    assert r_jpeg.status_code == 200, r_jpeg.text
    run = r_jpeg.json()
    assert run["kind"] == "image" and run["status"] == "completed"
    assert "JPEG" in run["summary"] and "64×48" in run["summary"]
    assert "EXIF present" in run["summary"]
    res = run["result"]
    props = res["info"]["properties"]
    assert props["format"] == "JPEG" and props["mode"] == "RGB"
    assert props["width"] == 64 and props["height"] == 48
    assert props["megapixels"] == 0.0 and props["frames"] == 1 and props["is_animated"] is False
    assert props["dpi"] == [72.0, 72.0]
    assert res["info"]["integrity"]["status"] == "ok"
    assert res["info"]["exif_present"] is True
    assert res["exif"]["Make"] == "SentinelCam"
    assert res["exif"]["Model"] == "SC-1"
    assert res["exif"]["Exif.DateTimeOriginal"] == "2023:05:10 14:30:00"
    assert res["gps"]["latitude"] == pytest.approx(51.5)
    assert res["gps"]["longitude"] == pytest.approx(-0.1166667, abs=1e-6)
    assert res["exif"]["GPSLatitude"] == pytest.approx(51.5)
    ph = res["perceptual_hashes"]
    assert len(ph["ahash"]) == 16 and len(ph["dhash"]) == 16
    assert ph["method"]
    assert res["comparisons"] == []
    assert res["hash_matches_registered_original"] is True
    assert not any("No EXIF" in w for w in res["warnings"])

    # Second image analysis compares against the first image run.
    r_png = _analyze(client, cid, ev_png["id"], kind="image").json()
    assert "PNG" in r_png["summary"] and "EXIF present" in r_png["summary"]
    assert r_png["result"]["info"]["properties"]["format"] == "PNG"
    comps = r_png["result"]["comparisons"]
    assert len(comps) == 1
    assert comps[0]["evidence_id"] == ev_jpeg["id"]
    assert comps[0]["sha256_match"] is False
    assert comps[0]["assessment"] in {"near_identical_perceptual", "similar_perceptual", "different_perceptual"}
    assert comps[0]["run_id"] == run["id"]

    # EXIF timestamp events are uncertain (camera-supplied, timezone unknown).
    body = get_case(client, cid)
    exif_events = [e for e in body["timeline"] if e["title"].startswith("EXIF timestamp:")]
    assert {e["evidence_ids"][0] for e in exif_events} == {ev_jpeg["id"], ev_png["id"]}
    ev_j = next(e for e in exif_events if e["evidence_ids"] == [ev_jpeg["id"]])
    assert ev_j["certainty"] == "uncertain"
    assert ev_j["event_time"] == "2023-05-10T14:30:00.000Z"
    assert ev_j["source_type"] == "file"
    assert "DateTimeOriginal" in ev_j["description"]
    assert ev_j["origin"] == "forensics" and ev_j["origin_ref"] == ev_jpeg["id"]
    # mtime events exist too, one per item
    assert len([e for e in body["timeline"] if e["title"].startswith("Filesystem modified time:")]) == 2


def test_file_analysis_of_image_extracts_media_metadata(client, case):
    cid = case["id"]
    jpeg = _jpeg_bytes(exif=_exif(taken="2021:12:31 23:59:58", gps=False))
    ev = upload_ok(client, cid, filename="camera.jpg", data=jpeg, classification="image", content_type="image/jpeg")
    run = _analyze(client, cid, ev["id"], kind="file").json()
    assert run["kind"] == "file" and run["status"] == "completed"
    media = run["result"]["media_metadata"]
    assert media["properties"]["format"] == "JPEG"
    assert media["exif"]["Exif.DateTimeOriginal"] == "2021:12:31 23:59:58"
    assert media["gps"] is None
    events = [e for e in get_case(client, cid)["timeline"] if e["title"].startswith("EXIF timestamp:")]
    assert len(events) == 1 and events[0]["certainty"] == "uncertain"
    assert events[0]["event_time"] == "2021-12-31T23:59:58.000Z"


def test_image_without_exif_warns(client, case):
    cid = case["id"]
    png = _png_bytes()
    ev = upload_ok(client, cid, filename="plain.png", data=png, classification="image", content_type="image/png")
    run = _analyze(client, cid, ev["id"], kind="image").json()
    assert run["result"]["info"]["exif_present"] is False
    assert run["result"]["exif"] == {}
    assert any("No EXIF metadata block" in w for w in run["result"]["warnings"])
    assert "EXIF absent" in run["summary"]
    assert not [e for e in get_case(client, cid)["timeline"] if e["title"].startswith("EXIF timestamp:")]


def test_image_analysis_and_compare_reject_non_images_and_same_item(client, case):
    cid = case["id"]
    text = upload_ok(client, cid, filename="notes.txt", data=b"definitely not an image", classification="document")
    r = _analyze(client, cid, text["id"], kind="image")
    assert r.status_code == 422
    body = r.json()
    assert body["error"]["code"] == "analysis_error"
    assert body["detail"]
    # No run was registered for the failed decode.
    assert client.get(f"/api/cases/{cid}/forensics/runs", params={"kind": "image"}).json()["total"] == 0
    assert client.get(f"/api/cases/{cid}/evidence/{text['id']}").json().get("analysis_status") != "analyzed"

    img = upload_ok(client, cid, filename="real.png", data=_png_bytes(), classification="image", content_type="image/png")
    cmp_bad = client.post(f"/api/cases/{cid}/forensics/image-compare", json={"a": img["id"], "b": text["id"]})
    assert cmp_bad.status_code == 422
    assert cmp_bad.json()["error"]["code"] == "analysis_error"

    same = client.post(f"/api/cases/{cid}/forensics/image-compare", json={"a": img["id"], "b": img["id"]})
    assert same.status_code == 422
    assert same.json()["error"]["code"] == "validation_error"

    missing = client.post(f"/api/cases/{cid}/forensics/image-compare", json={"a": img["id"], "b": "EV-NOPE"})
    assert missing.status_code == 404

    bad_kind = _analyze(client, cid, img["id"], kind="nonsense")
    assert bad_kind.status_code == 422 and bad_kind.json()["error"]["code"] == "validation_error"

    # Image kind mismatch: PNG bytes named .jpg still decodes but warns about extension mismatch.
    fake_name = upload_ok(client, cid, filename="renamed.jpg", data=_png_bytes(), classification="image")
    mismatch = _analyze(client, cid, fake_name["id"], kind="image").json()
    assert mismatch["result"]["info"]["properties"]["format"] == "PNG"
    assert any("Extension does not match" in w for w in mismatch["result"]["warnings"])


def test_image_compare_assessments(client, case):
    cid = case["id"]
    base_png = _png_bytes(color=(120, 40, 200))
    # Same pixels, different container bytes (different compression) -> not identical bytes, identical perception.
    resaved = _png_bytes(color=(120, 40, 200), compress_level=1)

    # A patterned image so the checkerboard is perceptually different.
    buf = io.BytesIO()
    checker = Image.new("RGB", (64, 48), (0, 0, 0))
    px = checker.load()
    for x in range(64):
        for y in range(48):
            if (x // 4 + y // 4) % 2 == 0:
                px[x, y] = (255, 255, 255)
    checker.save(buf, format="PNG")
    different_png = buf.getvalue()

    ev_a = upload_ok(client, cid, filename="a.png", data=base_png, classification="image")
    ev_same = upload_ok(client, cid, filename="a-copy.png", data=base_png, classification="image")
    ev_resaved = upload_ok(client, cid, filename="a-resaved.png", data=resaved, classification="image")
    ev_diff = upload_ok(client, cid, filename="checker.png", data=different_png, classification="image")

    # Identical bytes.
    r = client.post(f"/api/cases/{cid}/forensics/image-compare", json={"a": ev_a["id"], "b": ev_same["id"]})
    assert r.status_code == 200, r.text
    run = r.json()
    assert run["kind"] == "image_compare" and run["status"] == "completed"
    assert "identical bytes" in run["summary"]
    res = run["result"]
    assert res["assessment"] == "identical_bytes"
    assert res["sha256_match"] is True
    assert res["perceptual"]["available"] is True
    assert res["perceptual"]["mean_hamming_distance"] == 0
    assert res["perceptual"]["similarity_percent"] == 100.0
    assert res["metadata_differences"] == []
    assert res["property_differences"] == []
    assert res["evidence_a"]["id"] == ev_a["id"] and res["evidence_b"]["id"] == ev_same["id"]
    assert "common origin" in res["caveat"]
    assert "Perceptual hashes" in res["perceptual"]["caveat"]

    # Same pixels, different bytes / container metadata -> near identical perceptual.
    r2 = client.post(f"/api/cases/{cid}/forensics/image-compare", json={"a": ev_a["id"], "b": ev_resaved["id"]}).json()
    res2 = r2["result"]
    assert res2["sha256_match"] is False
    assert res2["perceptual"]["mean_hamming_distance"] == 0
    assert res2["assessment"] == "near_identical_perceptual"
    assert r2["summary"] == "Image comparison: near identical perceptual"

    # Visually different image.
    r3 = client.post(f"/api/cases/{cid}/forensics/image-compare", json={"a": ev_a["id"], "b": ev_diff["id"]}).json()
    res3 = r3["result"]
    assert res3["assessment"] == "different_perceptual"
    assert res3["perceptual"]["mean_hamming_distance"] > 12
    assert res3["property_differences"] == []  # same dimensions, format and mode

    # EXIF metadata difference is reported explicitly.
    ev_exif = upload_ok(client, cid, filename="exif.png", data=_png_bytes(color=(120, 40, 200), exif=_exif(gps=False)), classification="image")
    r4 = client.post(f"/api/cases/{cid}/forensics/image-compare", json={"a": ev_a["id"], "b": ev_exif["id"]}).json()
    diff_fields = {d["field"]: d for d in r4["result"]["metadata_differences"]}
    assert diff_fields["Make"]["a"] is None and diff_fields["Make"]["b"] == "SentinelCam"
    assert r4["result"]["assessment"] == "near_identical_perceptual"  # pixel content unchanged

    # Runs were registered for the compare operations.
    runs = client.get(f"/api/cases/{cid}/forensics/runs", params={"kind": "image_compare"}).json()
    assert runs["total"] == 4
    assert all(x["evidence_id"] == ev_a["id"] for x in runs["runs"])
