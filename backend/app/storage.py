"""Local-first JSON workspace storage.

Every structured record lives in a JSON document under the data directory.
Writes are atomic (temp file + os.replace) and serialised by a re-entrant lock.
No SQL database of any kind is used.
"""
from __future__ import annotations

import json
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")
CASE_ID_RE = re.compile(r"^CASE-\d{4}-\d{4,}$")


class StorageError(Exception):
    """Raised when workspace data cannot be read or written safely."""


def _read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Unable to read {path.name}: {exc}") from exc


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, default=str)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


class Workspace:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.cases_dir = self.data_dir / "cases"
        self.evidence_dir = self.data_dir / "evidence"
        self.audit_path = self.data_dir / "audit.json"
        self.meta_path = self.data_dir / "meta.json"
        self.cases_dir.mkdir(parents=True, exist_ok=True)
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        if not self.meta_path.exists():
            self._write_meta({"version": 1, "case_counter": 0, "created_at": _now()})
        if not self.audit_path.exists():
            _write_json_atomic(self.audit_path, {"operations": [], "errors": []})

    # ---- meta -----------------------------------------------------------
    def _write_meta(self, meta: dict[str, Any]) -> None:
        _write_json_atomic(self.meta_path, meta)

    def next_case_id(self) -> str:
        with self.lock:
            meta = _read_json(self.meta_path, {"version": 1, "case_counter": 0}) or {}
            counter = int(meta.get("case_counter", 0)) + 1
            year = datetime.now(timezone.utc).year
            candidate = f"CASE-{year}-{counter:04d}"
            # Defensive: never reuse an existing case file / identifier.
            while (self.cases_dir / f"{candidate}.json").exists():
                counter += 1
                candidate = f"CASE-{year}-{counter:04d}"
            meta["case_counter"] = counter
            meta["version"] = 1
            meta.setdefault("created_at", _now())
            self._write_meta(meta)
            return candidate

    # ---- cases ----------------------------------------------------------
    def _case_path(self, case_id: str) -> Path:
        if not CASE_ID_RE.match(case_id or ""):
            raise StorageError("Invalid case identifier")
        return self.cases_dir / f"{case_id}.json"

    def case_exists(self, case_id: str) -> bool:
        try:
            return self._case_path(case_id).exists()
        except StorageError:
            return False

    def load_case(self, case_id: str) -> dict[str, Any]:
        try:
            path = self._case_path(case_id)
        except StorageError as exc:
            # A malformed identifier can never match a stored case; treat it as "not found"
            # so API callers receive a clean 404 instead of a storage failure.
            raise KeyError(case_id) from exc
        with self.lock:
            data = _read_json(path, None)
        if data is None:
            raise KeyError(case_id)
        return data

    def save_case(self, case: dict[str, Any]) -> None:
        with self.lock:
            _write_json_atomic(self._case_path(case["id"]), case)

    def create_case(self, case: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self._case_path(case["id"]).exists():
                raise StorageError(f"Case {case['id']} already exists; refusing to overwrite")
            self.save_case(case)
        return case

    def mutate_case(self, case_id: str, modifier: Callable[[dict[str, Any]], T]) -> tuple[dict[str, Any], T]:
        """Load, modify and atomically save a case while holding the workspace lock."""
        with self.lock:
            case = self.load_case(case_id)
            result = modifier(case)
            case["updated_at"] = _now()
            self.save_case(case)
            return case, result

    def list_cases(self, summaries: bool = False) -> list[dict[str, Any]]:
        with self.lock:
            cases: list[dict[str, Any]] = []
            for path in sorted(self.cases_dir.glob("CASE-*.json")):
                try:
                    data = _read_json(path, None)
                except StorageError:
                    continue
                if isinstance(data, dict) and data.get("id"):
                    if summaries:
                        cases.append(_summarise_case(data))
                    else:
                        cases.append(data)
            cases.sort(key=lambda c: (c.get("updated_at") or "", c.get("id") or ""), reverse=True)
            return cases

    # ---- audit ----------------------------------------------------------
    def _audit_unlocked(self, modifier: Callable[[dict[str, Any]], T]) -> T:
        audit = _read_json(self.audit_path, {"operations": [], "errors": []}) or {"operations": [], "errors": []}
        audit.setdefault("operations", [])
        audit.setdefault("errors", [])
        result = modifier(audit)
        # Keep the local log bounded but generous; exports preserve everything currently retained.
        audit["operations"] = audit["operations"][-20000:]
        audit["errors"] = audit["errors"][-2000:]
        _write_json_atomic(self.audit_path, audit)
        return result

    def append_operation(self, operation: dict[str, Any]) -> None:
        def mod(audit: dict[str, Any]) -> None:
            audit["operations"].append(operation)
        with self.lock:
            self._audit_unlocked(mod)

    def append_error(self, error: dict[str, Any]) -> None:
        def mod(audit: dict[str, Any]) -> None:
            audit["errors"].append(error)
        with self.lock:
            self._audit_unlocked(mod)

    def read_audit(self) -> dict[str, Any]:
        with self.lock:
            return _read_json(self.audit_path, {"operations": [], "errors": []}) or {"operations": [], "errors": []}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _summarise_case(case: dict[str, Any]) -> dict[str, Any]:
    evidence = case.get("evidence", [])
    objectives = case.get("objectives", [])
    entities = case.get("entities", [])
    return {
        "id": case["id"],
        "title": case.get("title", ""),
        "description": case.get("description", ""),
        "status": case.get("status", "open"),
        "priority": case.get("priority", "medium"),
        "created_at": case.get("created_at"),
        "updated_at": case.get("updated_at"),
        "closed_at": case.get("closed_at"),
        "analyst": case.get("analyst", "Local Analyst"),
        "counts": {
            "evidence": len(evidence),
            "evidence_verified": sum(1 for e in evidence if e.get("integrity_status") == "verified"),
            "entities": len(entities),
            "relationships": len(case.get("relationships", [])),
            "intelligence": len(case.get("intelligence", [])),
            "timeline_events": len(case.get("timeline", [])),
            "hypotheses": len(case.get("hypotheses", [])),
            "questions_open": sum(1 for q in case.get("questions", []) if q.get("status") == "open"),
            "objectives_total": len(objectives),
            "objectives_achieved": sum(1 for o in objectives if o.get("status") == "achieved"),
            "notes": len(case.get("notes", [])),
        },
    }
