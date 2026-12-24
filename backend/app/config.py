"""Runtime configuration and application context for DaLvEn SENTINEL."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .storage import Workspace

VERSION = "1.0.0"
APP_NAME = "DaLvEn SENTINEL"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, str(default)))
    except ValueError:
        return default


@dataclass
class Settings:
    data_dir: Path
    max_upload_mb: int = 1024
    osint_timeout: float = 12.0
    osint_enabled: bool = True
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None
    max_pcap_packets: int = 250_000
    max_events_per_analysis: int = 5_000


@dataclass
class AppContext:
    settings: Settings
    workspace: Workspace
    project_root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[2])

    @property
    def frontend_dist(self) -> Path:
        return self.project_root / "frontend" / "dist"


def build_context(data_dir: str | Path | None = None) -> AppContext:
    base = Path(data_dir) if data_dir else Path(os.environ.get("SENTINEL_DATA_DIR", Path(__file__).resolve().parents[2] / "data"))
    base = base.resolve()
    (base / "cases").mkdir(parents=True, exist_ok=True)
    (base / "evidence").mkdir(parents=True, exist_ok=True)
    ffmpeg = os.environ.get("SENTINEL_FFMPEG") or shutil.which("ffmpeg")
    ffprobe = os.environ.get("SENTINEL_FFPROBE") or shutil.which("ffprobe")
    settings = Settings(
        data_dir=base,
        max_upload_mb=_env_int("SENTINEL_MAX_UPLOAD_MB", 1024),
        osint_timeout=_env_float("SENTINEL_OSINT_TIMEOUT", 12.0),
        osint_enabled=os.environ.get("SENTINEL_OSINT_ENABLED", "1").lower() not in {"0", "false", "no"},
        ffmpeg_path=ffmpeg,
        ffprobe_path=ffprobe,
        max_pcap_packets=_env_int("SENTINEL_MAX_PCAP_PACKETS", 250_000),
    )
    return AppContext(settings=settings, workspace=Workspace(base))
