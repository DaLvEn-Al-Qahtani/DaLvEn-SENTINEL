"""Shared router dependencies."""
from __future__ import annotations

from fastapi import Request

from ..config import AppContext
from ..storage import Workspace


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def get_ws(request: Request) -> Workspace:
    return request.app.state.ctx.workspace
