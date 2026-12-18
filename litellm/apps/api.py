"""FastAPI server for LiteLLM Lab: JSON API plus static single-page UI."""

from __future__ import annotations

import os
from importlib.metadata import PackageNotFoundError, version
from typing import Any

from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import WEB_DIR, env_status, read_raw_config
from .gateway import gateway

app = FastAPI(title="LiteLLM Lab", version="1.0.0")


def _litellm_version() -> str:
    try:
        return version("litellm")
    except PackageNotFoundError:
        return "unknown"


def _client_id(x_client_id: str | None) -> str:
    value = (x_client_id or "anonymous").strip()
    return value[:80] or "anonymous"


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "env": env_status(),
        "litellm_version": _litellm_version(),
        "config_loaded_at": gateway.config_loaded_at,
    }


@app.get("/api/models")
async def models() -> dict[str, Any]:
    return gateway.models_payload()


@app.get("/api/config")
async def get_config() -> dict[str, Any]:
    with gateway.lock:
        return {"raw": read_raw_config(), "loaded_at": gateway.config_loaded_at}


@app.put("/api/config")
async def put_config(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Body must be JSON with a raw field."}, status_code=400)
    raw = body.get("raw") if isinstance(body, dict) else None
    if not isinstance(raw, str) or not raw.strip():
        return JSONResponse({"detail": "raw config text is required."}, status_code=400)
    try:
        payload = gateway.write_config(raw)
    except Exception as exc:  # YAML syntax or validation error
        return JSONResponse({"detail": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "models": payload})


@app.post("/api/config/reload")
async def reload_config() -> JSONResponse:
    try:
        payload = gateway.reload_from_disk()
    except Exception as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "models": payload})


@app.post("/api/chat")
async def chat(request: Request, x_client_id: str | None = Header(default=None)) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"detail": "Body must be valid JSON."}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"detail": "JSON object required."}, status_code=400)
    prompt = str(body.get("prompt") or "").strip()
    if not prompt:
        return JSONResponse({"detail": "prompt is required."}, status_code=400)
    trace, status_code = await gateway.handle(body, _client_id(x_client_id))
    headers = {}
    if status_code == 429:
        retry_after = (trace.get("rate_limit") or {}).get("reset_seconds", 60)
        headers["Retry-After"] = str(max(1, int(retry_after)))
    return JSONResponse(trace, status_code=status_code, headers=headers)


@app.get("/api/metrics")
async def metrics() -> dict[str, Any]:
    return gateway.store.snapshot()


@app.get("/api/trace/{request_id}")
async def trace_detail(request_id: str) -> JSONResponse:
    trace = gateway.store.get(request_id)
    if trace is None:
        return JSONResponse({"detail": "Trace not found."}, status_code=404)
    return JSONResponse(trace)


@app.get("/api/rate-limit")
async def rate_limit(x_client_id: str | None = Header(default=None)) -> dict[str, Any]:
    return gateway.rate_snapshot(_client_id(x_client_id))


@app.post("/api/rate-limit/reset")
async def rate_limit_reset(x_client_id: str | None = Header(default=None)) -> dict[str, Any]:
    client = _client_id(x_client_id)
    gateway.reset_rate_window(client)
    return {"ok": True, "rate_limit": gateway.rate_snapshot(client)}


@app.post("/api/reset")
async def reset() -> dict[str, Any]:
    gateway.reset_state()
    return {"ok": True}


app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")
