"""Traceable audit and error logging."""
from __future__ import annotations

import traceback
from typing import Any

from .storage import Workspace
from .utils import new_id, now_iso, truncate


def log_operation(
    ws: Workspace,
    category: str,
    action: str,
    *,
    case_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    status: str = "success",
    details: str = "",
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entry = {
        "id": new_id("AUD"),
        "timestamp": now_iso(),
        "case_id": case_id,
        "category": category,
        "action": action,
        "target_type": target_type,
        "target_id": target_id,
        "status": status,
        "details": truncate(details, 1200),
        "metadata": truncate(metadata or {}, 500),
    }
    try:
        ws.append_operation(entry)
    except Exception:  # audit failure must not crash the analytical operation
        pass
    return entry


def log_error(
    ws: Workspace,
    *,
    case_id: str | None = None,
    operation: str = "",
    error: BaseException | str,
    path: str = "",
    include_traceback: bool = False,
) -> dict[str, Any]:
    entry = {
        "id": new_id("ERR"),
        "timestamp": now_iso(),
        "case_id": case_id,
        "operation": operation,
        "path": path,
        "message": truncate(str(error), 1500),
        "traceback": truncate(traceback.format_exc(), 4000) if include_traceback else None,
    }
    try:
        ws.append_error(entry)
    except Exception:
        pass
    return entry
