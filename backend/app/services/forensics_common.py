"""Shared forensic helpers: file signatures, MIME hints, entropy, EXIF and image hashing."""
from __future__ import annotations

import json
import math
import mimetypes
from collections import Counter
from pathlib import Path
from typing import Any

# (format name, description, signature mime, compatible extensions, offset, magic bytes)
SIGNATURES: list[tuple[str, str, str, set[str], int, bytes]] = [
    ("jpeg", "JPEG image", "image/jpeg", {"jpg", "jpeg", "jpe", "jfif"}, 0, b"\xff\xd8\xff"),
    ("png", "PNG image", "image/png", {"png"}, 0, b"\x89PNG\r\n\x1a\n"),
    ("gif", "GIF image", "image/gif", {"gif"}, 0, b"GIF87a"),
    ("gif", "GIF image", "image/gif", {"gif"}, 0, b"GIF89a"),
    ("bmp", "Windows bitmap", "image/bmp", {"bmp", "dib"}, 0, b"BM"),
    ("tiff_le", "TIFF image (little-endian)", "image/tiff", {"tif", "tiff"}, 0, b"II*\x00"),
    ("tiff_be", "TIFF image (big-endian)", "image/tiff", {"tif", "tiff"}, 0, b"MM\x00*"),
    ("png", "PNG image", "image/png", {"png"}, 0, b"\x89PNG\r\n\x1a\n"),
    ("pdf", "PDF document", "application/pdf", {"pdf"}, 0, b"%PDF-"),
    ("zip", "ZIP archive / OOXML container", "application/zip", {"zip", "docx", "xlsx", "pptx", "odt", "ods", "odp", "jar", "apk", "epub"}, 0, b"PK\x03\x04"),
    ("zip", "ZIP archive (empty)", "application/zip", {"zip"}, 0, b"PK\x05\x06"),
    ("rar", "RAR archive", "application/vnd.rar", {"rar"}, 0, b"Rar!\x1a\x07"),
    ("7z", "7-Zip archive", "application/x-7z-compressed", {"7z"}, 0, b"7z\xbc\xaf\x27\x1c"),
    ("gzip", "GZIP compressed stream", "application/gzip", {"gz", "tgz", "gzip"}, 0, b"\x1f\x8b"),
    ("pcap", "Classic packet capture (little-endian)", "application/vnd.tcpdump.pcap", {"pcap", "cap"}, 0, b"\xd4\xc3\xb2\xa1"),
    ("pcap", "Classic packet capture (big-endian)", "application/vnd.tcpdump.pcap", {"pcap", "cap"}, 0, b"\xa1\xb2\xc3\xd4"),
    ("pcap", "Classic packet capture (nanosecond)", "application/vnd.tcpdump.pcap", {"pcap", "cap"}, 0, b"\x4d\x3c\xb2\xa1"),
    ("pcapng", "PCAP Next Generation capture", "application/x-pcapng", {"pcapng", "pcap", "cap"}, 0, b"\x0a\x0d\x0d\x0a"),
    ("elf", "ELF executable / shared object", "application/x-elf", {"elf", "so", "bin", "o"}, 0, b"\x7fELF"),
    ("evtx", "Windows Event Log (EVTX)", "application/x-evtx", {"evtx"}, 0, b"ElfFile\x00"),
    ("regf", "Windows Registry hive", "application/x-windows-registry", {"hiv", "regf", "dat"}, 0, b"regf"),
    ("sqlite", "SQLite database (identified only; not used by SENTINEL storage)", "application/vnd.sqlite3", {"db", "sqlite", "sqlite3"}, 0, b"SQLite format 3\x00"),
    ("ole", "OLE compound document (legacy Office)", "application/x-ole-storage", {"doc", "xls", "ppt", "msi", "msg"}, 0, b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),
    ("iso9660", "ISO-9660 disc image", "application/x-iso9660-image", {"iso"}, 0x8001, b"CD001"),
    ("ogg", "Ogg container", "application/ogg", {"ogg", "oga", "ogv", "opus"}, 0, b"OggS"),
    ("flac", "FLAC audio", "audio/flac", {"flac"}, 0, b"fLaC"),
    ("wav", "WAV audio", "audio/wav", {"wav"}, 0, b"RIFF"),
    ("avi", "AVI video", "video/x-msvideo", {"avi"}, 0, b"RIFF"),
    ("mkv", "Matroska / WebM container", "video/x-matroska", {"mkv", "webm", "mka"}, 0, b"\x1a\x45\xdf\xa3"),
    ("mp3", "MP3 audio (ID3)", "audio/mpeg", {"mp3"}, 0, b"ID3"),
    ("pe", "Windows PE executable (MZ)", "application/vnd.microsoft.portable-executable", {"exe", "dll", "sys", "scr", "com"}, 0, b"MZ"),
]

TEXT_EXTENSIONS = {"txt", "log", "csv", "tsv", "json", "xml", "html", "htm", "md", "yaml", "yml", "ini", "cfg", "conf", "reg", "py", "js", "ts", "tsx", "jsx", "css", "ps1", "bat", "sh", "sql", "rtf", "eml", "mht"}


def shannon_entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    length = len(data)
    return round(-sum((count / length) * math.log2(count / length) for count in counts.values()), 4)


def _looks_like_text(head: bytes) -> tuple[bool, str]:
    if not head:
        return False, ""
    if head.startswith(b"\xff\xfe") or head.startswith(b"\xfe\xff"):
        try:
            head.decode("utf-16")
            return True, "utf-16"
        except UnicodeDecodeError:
            return False, ""
    if b"\x00" in head[:4096]:
        return False, ""
    for encoding in ("utf-8-sig", "utf-8", "cp1256", "cp1252"):
        try:
            text = head.decode(encoding)
        except UnicodeDecodeError:
            continue
        printable = sum(1 for ch in text if ch.isprintable() or ch in "\r\n\t")
        if text and printable / len(text) > 0.92:
            return True, encoding
    return False, ""


def identify_bytes(head: bytes, filename: str) -> dict[str, Any]:
    ext = (Path(filename).suffix.lstrip(".") or "").lower()
    guessed_mime = mimetypes.guess_type(filename)[0]
    fmt: str | None = None
    description = "Unrecognised binary data"
    sig_mime: str | None = None
    compatible: set[str] | None = None
    matched_offset: int | None = None
    matched_hex: str | None = None

    # Container signatures that need more than a fixed prefix.
    if len(head) >= 12 and head[:4] == b"RIFF":
        if head[8:12] == b"WEBP":
            fmt, description, sig_mime, compatible = "webp", "WebP image", "image/webp", {"webp"}
        elif head[8:12] == b"WAVE":
            fmt, description, sig_mime, compatible = "wav", "WAV audio", "audio/wav", {"wav"}
        elif head[8:12] == b"AVI ":
            fmt, description, sig_mime, compatible = "avi", "AVI video", "video/x-msvideo", {"avi"}
        matched_offset, matched_hex = 0, head[:12].hex()
    elif len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12]
        fmt, description, sig_mime = "mp4", "ISO Base Media (MP4 / QuickTime family)", "video/mp4"
        compatible = {"mp4", "m4v", "m4a", "mov", "3gp", "f4v"}
        if brand in {b"qt  "}:
            description, sig_mime = "QuickTime movie", "video/quicktime"
        matched_offset, matched_hex = 4, head[:12].hex()
    elif len(head) >= 3 and head[:3] == b"\xff\xd8\xff":
        fmt, description, sig_mime, compatible = "jpeg", "JPEG image", "image/jpeg", {"jpg", "jpeg", "jpe", "jfif"}
        matched_offset, matched_hex = 0, head[:3].hex()
    elif len(head) >= 2 and head[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa"}:
        fmt, description, sig_mime, compatible = "mp3", "MPEG audio (frame sync)", "audio/mpeg", {"mp3"}
        matched_offset, matched_hex = 0, head[:2].hex()
    elif len(head) >= 6 and head.startswith(b"Rar!"):
        fmt, description, sig_mime, compatible = "rar", "RAR archive", "application/vnd.rar", {"rar"}
        matched_offset, matched_hex = 0, head[:7].hex()
    else:
        for sig_fmt, sig_desc, sig_media, sig_exts, offset, magic in SIGNATURES:
            if offset == 0x8001:
                if len(head) > offset + len(magic) and head[offset:offset + len(magic)] == magic:
                    fmt, description, sig_mime, compatible, matched_offset, matched_hex = sig_fmt, sig_desc, sig_media, sig_exts, offset, magic.hex()
                    break
            elif head.startswith(magic):
                fmt, description, sig_mime, compatible, matched_offset, matched_hex = sig_fmt, sig_desc, sig_media, sig_exts, offset, magic.hex()
                break

    if fmt is None:
        text_ok, encoding = _looks_like_text(head)
        if text_ok:
            sample = head.decode(encoding, errors="replace").lstrip("\ufeff \t\r\n").lower()
            if sample.startswith("windows registry editor version") or sample.startswith("regedit4"):
                fmt, description, sig_mime, compatible = "reg_text", "Windows Registry Editor (.reg) text export", "application/x-windows-reg-export", {"reg"}
            elif sample.startswith("<!doctype html") or sample.startswith("<html"):
                fmt, description, sig_mime, compatible = "html", "HTML document (text heuristic)", "text/html", {"html", "htm"}
            elif sample.startswith("<?xml"):
                fmt, description, sig_mime, compatible = "xml", "XML document (text heuristic)", "application/xml", {"xml", "xsl", "svg", "xhtml"}
            elif sample[:1] in "[{":
                try:
                    json.loads(head.decode(encoding, errors="ignore"))
                    is_json = True
                except Exception:
                    is_json = sample[:1] == "{" and '":' in sample
                if is_json:
                    fmt, description, sig_mime, compatible = "json", "JSON text (text heuristic)", "application/json", {"json", "geojson", "har"}
            if fmt is None:
                fmt, description, sig_mime, compatible = "text", "Plain text (text heuristic)", "text/plain", TEXT_EXTENSIONS
            matched_offset, matched_hex = None, None

    if fmt and compatible is not None:
        if ext in compatible:
            ext_match: bool | None = True
        elif guessed_mime and sig_mime and guessed_mime == sig_mime:
            ext_match = True
        elif fmt == "text" and ext in TEXT_EXTENSIONS:
            ext_match = True
        elif ext == "":
            ext_match = None
        else:
            ext_match = False
    else:
        ext_match = None

    try:
        size = len(head)
        ascii_preview = "".join(chr(b) if 32 <= b < 127 else "." for b in head[:32])
    except Exception:
        ascii_preview = ""
    return {
        "format": fmt or "unknown",
        "description": description,
        "signature_mime": sig_mime,
        "guessed_mime": guessed_mime,
        "effective_mime": sig_mime or guessed_mime or "application/octet-stream",
        "extension": ext or None,
        "extension_match": ext_match,
        "signature_offset": matched_offset,
        "signature_hex": matched_hex,
        "header_hex": head[:32].hex(),
        "header_ascii": ascii_preview,
        "note": None if ext_match is not False else "Extension does not match the detected file signature — inspect before trusting the file type.",
    }


def to_serializable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return "0x" + value[:64].hex()
    if isinstance(value, dict):
        return {str(k): to_serializable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_serializable(v) for v in value]
    try:
        numerator = getattr(value, "numerator", None)
        denominator = getattr(value, "denominator", None)
        if numerator is not None and denominator:
            return round(float(numerator) / float(denominator), 6)
        return str(value)
    except Exception:
        return str(value)


def _gps_to_decimal(values: Any, ref: str) -> float | None:
    try:
        d, m, s = [float(v) for v in values]
        dec = d + m / 60.0 + s / 3600.0
        if str(ref).upper() in {"S", "W"}:
            dec = -dec
        return round(dec, 7)
    except Exception:
        return None


def extract_image_info(path: Path) -> dict[str, Any]:
    """Inspect an image working copy using Pillow. Never writes to the source."""
    info: dict[str, Any] = {
        "pillow_available": False, "integrity": {"status": "not_checked"}, "properties": {},
        "exif": {}, "gps": None, "perceptual_hashes": {}, "exif_present": False,
    }
    try:
        from PIL import Image, ExifTags
    except Exception as exc:  # pragma: no cover - Pillow is a declared dependency
        info["error"] = f"Pillow unavailable: {exc}"
        return info
    info["pillow_available"] = True
    try:
        Image.MAX_IMAGE_PIXELS = 200_000_000
        with Image.open(path) as im:
            im.verify()
        info["integrity"] = {"status": "ok", "details": "Pillow verify() passed: container parsed without structural errors."}
    except Exception as exc:
        info["integrity"] = {"status": "error", "details": f"Pillow verification failed: {exc}"}
    try:
        with Image.open(path) as im:
            im.load()
            properties: dict[str, Any] = {
                "format": im.format, "mode": im.mode, "width": im.width, "height": im.height,
                "megapixels": round((im.width * im.height) / 1_000_000, 2),
                "frames": getattr(im, "n_frames", 1), "is_animated": bool(getattr(im, "is_animated", False)),
            }
            dpi = im.info.get("dpi")
            if dpi:
                properties["dpi"] = [round(float(x), 2) for x in dpi] if isinstance(dpi, (tuple, list)) else dpi
            for key in ("progressive", "progression", "icc_profile", "transparency"):
                if key in im.info:
                    if key == "icc_profile":
                        properties["icc_profile_bytes"] = len(im.info[key])
                    else:
                        properties[key] = str(im.info[key])[:120]
            info["properties"] = properties

            exif_out: dict[str, Any] = {}
            gps_out: dict[str, Any] | None = None
            raw_exif = im.getexif()
            if raw_exif:
                info["exif_present"] = True
                for tag_id, value in raw_exif.items():
                    tag = str(ExifTags.TAGS.get(tag_id, tag_id))
                    if tag == "GPSInfo":
                        continue
                    if tag == "ExifOffset":
                        continue
                    exif_out[tag] = to_serializable(value)
                try:
                    for tag_id, value in raw_exif.get_ifd(0x8769).items():
                        tag = str(ExifTags.GPSTAGS.get(tag_id, ExifTags.TAGS.get(tag_id, tag_id)))
                        exif_out[f"Exif.{tag}"] = to_serializable(value)
                except Exception:
                    pass
                try:
                    gps_ifd = raw_exif.get_ifd(0x8825)
                    if gps_ifd:
                        gps_named = {str(ExifTags.GPSTAGS.get(k, k)): to_serializable(v) for k, v in gps_ifd.items()}
                        lat = _gps_to_decimal(gps_ifd.get(2), gps_ifd.get(1, "N")) if 2 in gps_ifd else None
                        lon = _gps_to_decimal(gps_ifd.get(4), gps_ifd.get(3, "E")) if 4 in gps_ifd else None
                        gps_out = {"raw": gps_named, "latitude": lat, "longitude": lon}
                        if lat is not None:
                            exif_out["GPSLatitude"] = lat
                        if lon is not None:
                            exif_out["GPSLongitude"] = lon
                except Exception:
                    pass
            info["exif"] = exif_out
            info["gps"] = gps_out

            # Perceptual hashes: 64-bit average hash (aHash) and difference hash (dHash).
            gray = im.convert("L")
            small = gray.resize((9, 8))
            pixels = list(small.getdata())
            rows = [pixels[i * 9:(i + 1) * 9] for i in range(8)]
            d_bits = 0
            for row in rows:
                for i in range(8):
                    d_bits = (d_bits << 1) | (1 if row[i] > row[i + 1] else 0)
            small8 = gray.resize((8, 8))
            p8 = list(small8.getdata())
            avg = sum(p8) / 64.0
            a_bits = 0
            for px in p8:
                a_bits = (a_bits << 1) | (1 if px >= avg else 0)
            info["perceptual_hashes"] = {
                "ahash": f"{a_bits:016x}",
                "dhash": f"{d_bits:016x}",
                "method": "64-bit aHash (8x8) and dHash (9x8 gradient). Hamming distance indicates visual similarity only.",
            }
    except Exception as exc:
        info["error"] = f"Unable to decode image properties: {exc}"
    return info


def hamming_hex(a: str, b: str) -> int | None:
    try:
        return bin(int(a, 16) ^ int(b, 16)).count("1")
    except Exception:
        return None
