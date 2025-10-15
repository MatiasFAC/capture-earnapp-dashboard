"""Simple API to trigger dashboard captures."""

from __future__ import annotations

import base64
import os
from pathlib import Path
from threading import Lock

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import APIKeyHeader

from capture_dashboard import CaptureResult, run_capture


DEFAULT_API_KEY = "changeme"
API_KEY_NAME = "X-API-Key"


def _get_expected_api_key() -> str:
    return os.getenv("API_KEY", DEFAULT_API_KEY)


def _verify_api_key(api_key_header: str = Depends(APIKeyHeader(name=API_KEY_NAME, auto_error=False))) -> str:
    expected = _get_expected_api_key()
    if expected and api_key_header != expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )
    return api_key_header


app = FastAPI(title="Capture Dashboard API", version="1.0.0")
_capture_lock = Lock()


def _to_base64(path: Path) -> str:
    with path.open("rb") as file:
        return base64.b64encode(file.read()).decode("ascii")


@app.post("/capture", dependencies=[Depends(_verify_api_key)])
def capture(head: bool = False) -> dict[str, str]:
    if not _capture_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Capture in progress, try again later.",
        )
    try:
        result: CaptureResult = run_capture(head_mode=head, verbose=False)
    finally:
        _capture_lock.release()
    return {
        "balance": result.balance,
        "fileb64": _to_base64(result.file),
    }
