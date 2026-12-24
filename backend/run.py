"""Launcher for DaLvEn SENTINEL.

Usage:
    python run.py [--host 127.0.0.1] [--port 8000] [--no-browser]

The server binds to localhost by default. All data is stored in ../data relative
to this file (override with SENTINEL_DATA_DIR).
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main() -> None:
    parser = argparse.ArgumentParser(description="DaLvEn SENTINEL local server")
    parser.add_argument("--host", default=os.environ.get("SENTINEL_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("SENTINEL_PORT", "8000")))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--reload", action="store_true", help="Developer auto-reload (not recommended for evidence work)")
    args = parser.parse_args()

    import uvicorn

    if not args.no_browser and not args.reload:
        url = f"http://{'localhost' if args.host in {'127.0.0.1', '0.0.0.0'} else args.host}:{args.port}/"

        def _open() -> None:
            time.sleep(1.2)
            try:
                webbrowser.open(url)
            except Exception:
                pass

        threading.Thread(target=_open, daemon=True).start()

    if args.reload:
        uvicorn.run("app.main:app", host=args.host, port=args.port, reload=True, app_dir=str(BACKEND_DIR), log_level="info")
    else:
        from app.main import app

        uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
