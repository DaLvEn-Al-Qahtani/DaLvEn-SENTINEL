"""DaLvEn SENTINEL — FastAPI application entry point.

Local-first intelligence investigation and digital forensics platform.
All structured data is stored as JSON documents on the local workstation.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .audit import log_error, log_operation
from .config import APP_NAME, VERSION, AppContext, build_context
from .errors import SentinelError
from .routers import analysis, cases, evidence, forensics, geoint, graph, osint, reports, system, timeline
from .storage import StorageError

logger = logging.getLogger("sentinel")

DEV_ORIGINS = [
    "http://localhost:5173", "http://127.0.0.1:5173",
    "http://localhost:4173", "http://127.0.0.1:4173",
]


def _validation_message(exc: RequestValidationError) -> tuple[str, list[dict[str, Any]]]:
    fields: list[dict[str, Any]] = []
    for err in exc.errors()[:8]:
        loc = [str(part) for part in err.get("loc", []) if part not in {"body", "query", "path", "header"}]
        field = ".".join(loc) or "request"
        msg = str(err.get("msg", "invalid value"))
        fields.append({"field": field, "message": msg})
    if not fields:
        return "The request could not be validated", fields
    first = fields[0]
    extra = f" (+{len(fields) - 1} more)" if len(fields) > 1 else ""
    return f"{first['field']}: {first['message']}{extra}", fields


def create_app(data_dir: str | Path | None = None, ctx: AppContext | None = None) -> FastAPI:
    context = ctx or build_context(data_dir)
    ws = context.workspace

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield

    app = FastAPI(
        title=f"{APP_NAME} API",
        version=VERSION,
        description="Local-first intelligence investigation & digital forensics platform. JSON-only storage; no SQL.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.ctx = context

    app.add_middleware(
        CORSMiddleware,
        allow_origins=DEV_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "X-Report-Id", "X-Report-SHA256"],
    )

    # ---- exception handlers ------------------------------------------------
    @app.exception_handler(SentinelError)
    async def sentinel_error_handler(request: Request, exc: SentinelError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        message, fields = _validation_message(exc)
        return JSONResponse(
            status_code=422,
            content={"detail": message, "error": {"code": "validation_error", "message": message, "fields": fields}},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
        if exc.status_code == 404 and detail in {"Not Found", "Not found"}:
            detail = "Resource not found"
        code = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 405: "method_not_allowed", 413: "too_large", 415: "unsupported_media_type"}.get(exc.status_code, "http_error")
        return JSONResponse(status_code=exc.status_code, content={"detail": detail, "error": {"code": code, "message": detail}})

    @app.exception_handler(StorageError)
    async def storage_error_handler(request: Request, exc: StorageError) -> JSONResponse:
        entry = log_error(ws, operation=f"{request.method} {request.url.path}", error=exc, path=request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": f"Workspace storage error. The failure was recorded in the error log ({entry['id']}).", "error": {"code": "storage_error", "message": "Workspace storage failure", "ref": entry["id"]}},
        )

    @app.exception_handler(KeyError)
    async def key_error_handler(request: Request, exc: KeyError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "The requested case or record was not found", "error": {"code": "not_found", "message": "Resource not found"}})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        entry = log_error(ws, operation=f"{request.method} {request.url.path}", error=exc, path=request.url.path, include_traceback=True)
        return JSONResponse(
            status_code=500,
            content={"detail": f"An unexpected server error occurred. It was recorded in the workspace error log ({entry['id']}).", "error": {"code": "internal_error", "message": "Unexpected server error", "ref": entry["id"]}},
        )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return response

    # ---- API routers ---------------------------------------------------------
    api_prefix = "/api"
    for module in (cases, evidence, forensics, graph, timeline, osint, analysis, geoint, reports, system):
        app.include_router(module.router, prefix=api_prefix)

    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    async def api_not_found(rest: str) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": f"API endpoint '/api/{rest}' does not exist", "error": {"code": "not_found", "message": "API endpoint not found"}})

    # ---- frontend (built production bundle) -----------------------------------
    dist = context.frontend_dist
    index_file = dist / "index.html"
    if index_file.is_file():
        assets_dir = dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/", include_in_schema=False)
        async def serve_index() -> HTMLResponse:
            return HTMLResponse(index_file.read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> Any:
            candidate = (dist / full_path).resolve()
            try:
                candidate.relative_to(dist.resolve())
            except ValueError:
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            if candidate.is_file() and candidate.name != "index.html":
                from fastapi.responses import FileResponse

                return FileResponse(candidate)
            return HTMLResponse(index_file.read_text(encoding="utf-8"), headers={"Cache-Control": "no-cache"})
    else:
        @app.get("/", include_in_schema=False)
        async def frontend_placeholder() -> HTMLResponse:
            return HTMLResponse(
                "<!doctype html><html><head><meta charset='utf-8'><title>DaLvEn SENTINEL</title></head>"
                "<body style='font-family:Segoe UI,Arial,sans-serif;background:#0f1114;color:#d7dbe0;padding:40px;line-height:1.6'>"
                "<h1 style='font-weight:600'>DaLvEn SENTINEL — API is running</h1>"
                "<p>The frontend production bundle was not found at <code>frontend/dist</code>.</p>"
                "<p>Build it with <code>npm.cmd install</code> then <code>npm.cmd run build</code> inside <code>frontend/</code>, then reload this page. "
                "For development run <code>npm.cmd run dev</code> and open <code>http://localhost:5173</code>.</p>"
                "<p>API documentation: <a style='color:#c9a0a0' href='/api/docs'>/api/docs</a> · Health: <a style='color:#c9a0a0' href='/api/health'>/api/health</a></p>"
                "</body></html>"
            )

    if not getattr(app.state, "_boot_logged", False):
        app.state._boot_logged = True
        try:
            log_operation(ws, "system", "system.started", details=f"{APP_NAME} {VERSION} started (JSON workspace at {ws.data_dir})")
        except Exception:  # pragma: no cover
            pass

    return app


app = create_app()
