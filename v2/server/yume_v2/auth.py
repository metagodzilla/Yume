"""API key check. Accepts the same headers as the old Yume server."""

from __future__ import annotations

import hmac
import os

from fastapi import HTTPException, Request

from yume_v2.config import api_key


def outbound_headers() -> dict[str, str]:
    """Headers for a client of this API. Keys stay in the header values and are not logged."""
    headers: dict[str, str] = {}
    app_key = api_key()
    if app_key:
        headers["X-Api-Key"] = app_key
    gateway = os.environ.get("SALAD_GATEWAY_KEY", "").strip()
    if gateway:
        headers["Salad-Api-Key"] = gateway
    return headers


def presented_key(request: Request) -> str:
    header = request.headers.get("authorization", "")
    bearer = header[7:].strip() if header.lower().startswith("bearer ") else ""
    return (request.headers.get("x-api-key") or request.headers.get("salad-api-key") or bearer).strip()


def require_key(request: Request) -> None:
    expected = api_key()
    if not expected:
        raise HTTPException(status_code=500, detail="The container has no YUME_API_KEY set.")
    provided = presented_key(request)
    if not provided or len(provided) != len(expected) or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail="Invalid API key.")
