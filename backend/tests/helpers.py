"""Small helpers shared by test modules (not test code itself)."""
from __future__ import annotations

import hashlib
import json
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_case(client, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"title": "Synthetic Test Case", "description": "Created by automated tests"}
    payload.update(overrides)
    response = client.post("/api/cases", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def upload_evidence(client, case_id: str, filename: str = "sample.bin", data: bytes = b"sentinel test bytes", **form: Any):
    files = {"file": (filename, data, form.pop("content_type", "application/octet-stream"))}
    payload: dict[str, str] = {}
    for key, value in form.items():
        if isinstance(value, (list, dict, bool)):
            payload[key] = json.dumps(value)
        elif value is not None:
            payload[key] = str(value)
    return client.post(f"/api/cases/{case_id}/evidence", files=files, data=payload)


def upload_ok(client, case_id: str, filename: str = "sample.bin", data: bytes = b"sentinel test bytes", **form: Any) -> dict[str, Any]:
    response = upload_evidence(client, case_id, filename=filename, data=data, **form)
    assert response.status_code == 201, response.text
    return response.json()


def create_entity(client, case_id: str, name: str, type_: str = "person", **fields: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"type": type_, "name": name}
    payload.update(fields)
    response = client.post(f"/api/cases/{case_id}/entities", json=payload)
    assert response.status_code == 201, response.text
    return response.json()["entity"]


def get_case(client, case_id: str) -> dict[str, Any]:
    response = client.get(f"/api/cases/{case_id}")
    assert response.status_code == 200, response.text
    return response.json()


def add_manual_event(client, case_id: str, title: str = "Manual event", event_time: str = "2026-01-10T10:00:00Z", **fields: Any):
    payload: dict[str, Any] = {"title": title, "event_time": event_time}
    payload.update(fields)
    return client.post(f"/api/cases/{case_id}/timeline", json=payload)


def error_code(response) -> str:
    body = response.json()
    return body.get("error", {}).get("code")
