"""Dummy specialist HTTP server implementing shared/contract.md."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

BASE_DIR = Path(__file__).resolve().parent
REPO_ROOT = BASE_DIR.parents[1]


def load_config() -> dict:
    """Load specialist config.json from this specialist's own folder."""
    config_path = BASE_DIR / "config.json"
    with config_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def setup_logger(name: str) -> logging.Logger:
    """Configure file logging under logs/<name>.log without propagating sensitive text."""
    logs_dir = REPO_ROOT / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"specialist.{name}")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.FileHandler(logs_dir / f"{name}.log", encoding="utf-8")
        formatter = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def _env_flag(key: str) -> bool:
    """Parse boolean-like test environment flags consistently."""
    return os.environ.get(key, "").strip().lower() in {"1", "true", "yes"}


def _env_float(key: str, default: float) -> float:
    """Parse float environment variables safely, falling back on invalid values."""
    raw = os.environ.get(key)
    if raw is None:
        return default
    try:
        return max(0.0, float(raw))
    except ValueError:
        return default


CONFIG = load_config()
LOGGER = setup_logger(CONFIG["name"])

# Protect state transitions across background loading and concurrent /chat requests.
_state_lock = threading.Lock()
_state: Literal["loading", "ready", "busy"] = "loading"
_load_started = False


class ContractError(Exception):
    """Domain error mapped directly to the shared/contract.md error envelope."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


class ContextItem(BaseModel):
    """Untrusted external data block passed alongside a user message."""

    type: str
    text: str
    # StrictBool rejects truthy strings/ints like "true" or 1; only JSON true is valid.
    untrusted: StrictBool

    @field_validator("type")
    @classmethod
    def _non_empty_type(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("context type must be non-empty")
        return value

    @field_validator("untrusted")
    @classmethod
    def _must_be_untrusted(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("context items must have untrusted=true")
        return value


class ChatRequest(BaseModel):
    """Validated /chat payload."""

    message: str
    context: list[ContextItem] = Field(default_factory=list)

    @field_validator("message")
    @classmethod
    def _non_empty_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("message must be non-empty")
        return value


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    """Build the single standard error envelope defined by shared/contract.md."""
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def resolve_display_name(config: dict) -> str:
    """Return human-readable display_name, falling back to internal name."""
    display_name = config.get("display_name")
    if isinstance(display_name, str) and display_name.strip():
        return display_name.strip()
    return config["name"]


def current_status() -> dict[str, str]:
    """Return a snapshot of the specialist's contract status fields."""
    with _state_lock:
        state = _state
    return {
        "name": CONFIG["name"],
        "display_name": resolve_display_name(CONFIG),
        "state": state,
        "model": CONFIG["model"],
    }


def _run_background_load() -> None:
    """Simulate asynchronous model loading in a background thread."""
    global _state
    delay_s = _env_float("DUMMY_LOAD_DELAY_S", 0.05)
    if delay_s > 0:
        time.sleep(delay_s)

    if _env_flag("DUMMY_NEVER_READY"):
        LOGGER.info("load_stalled reason=DUMMY_NEVER_READY")
        return

    with _state_lock:
        if _state == "loading":
            _state = "ready"
    LOGGER.info("state_transition state=ready")


def _schedule_exit() -> None:
    """Exit the process shortly after /shutdown flushes its HTTP response."""
    LOGGER.info("process_exiting")
    os._exit(0)


app = FastAPI(title=f"specialist-{CONFIG['name']}")


@app.middleware("http")
async def require_local_client_on_post(request: Request, call_next):
    """Reject any POST missing X-Local-Client: 1 before body parsing to block browser CSRF."""
    if request.method == "POST" and request.headers.get("X-Local-Client") != "1":
        LOGGER.warning("rejected_post path=%s code=forbidden", request.url.path)
        return error_response(403, "forbidden", "Missing or invalid X-Local-Client header")
    return await call_next(request)


@app.exception_handler(ContractError)
async def handle_contract_error(_request: Request, exc: ContractError) -> JSONResponse:
    LOGGER.warning("contract_error status=%s code=%s", exc.status_code, exc.code)
    return error_response(exc.status_code, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    LOGGER.warning("validation_error count=%s", len(exc.errors()))
    return error_response(422, "bad_request", "Invalid request payload")


@app.exception_handler(StarletteHTTPException)
async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    code_by_status = {
        400: "bad_request",
        403: "forbidden",
        404: "not_found",
        422: "bad_request",
    }
    code = code_by_status.get(exc.status_code, "internal" if exc.status_code >= 500 else "bad_request")
    message = str(exc.detail) if exc.detail else "HTTP error"
    LOGGER.warning("http_error status=%s code=%s", exc.status_code, code)
    return error_response(exc.status_code, code, message)


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
    LOGGER.exception("unhandled_exception")
    return error_response(500, "internal", "Internal server error")


@app.get("/status")
def get_status() -> dict[str, str]:
    """Return current specialist name, state, and model."""
    return current_status()


@app.post("/load")
def post_load() -> dict[str, str]:
    """Start background loading once and return current status immediately."""
    global _load_started
    start_worker = False
    with _state_lock:
        if not _load_started:
            _load_started = True
            start_worker = True
    if start_worker:
        LOGGER.info("load_started")
        threading.Thread(target=_run_background_load, daemon=True).start()
    return current_status()


@app.post("/chat")
def post_chat(payload: ChatRequest) -> dict[str, str]:
    """Respond with a deterministic dummy reply without logging message or context text."""
    global _state
    with _state_lock:
        if _state == "loading":
            raise ContractError(409, "not_ready", "Specialist is still loading")
        if _state == "busy":
            raise ContractError(409, "busy", "Specialist is busy")
        _state = "busy"

    try:
        ctx_types = [item.type for item in payload.context]
        # Log only structural metadata; never log message or context text.
        LOGGER.info("chat_handled context_count=%s context_types=%s", len(payload.context), ctx_types)
        reply = f"[dummy] ok (chars={len(payload.message)}, context={len(payload.context)})"
        return {"reply": reply}
    finally:
        with _state_lock:
            if _state == "busy":
                _state = "ready"


@app.post("/shutdown")
def post_shutdown() -> dict[str, bool]:
    """Acknowledge shutdown and exit unless DUMMY_IGNORE_SHUTDOWN is enabled for testing."""
    if _env_flag("DUMMY_IGNORE_SHUTDOWN"):
        LOGGER.warning("shutdown_ignored reason=DUMMY_IGNORE_SHUTDOWN")
        return {"ok": True}

    LOGGER.info("shutdown_requested")
    # Small delay lets Uvicorn flush the JSON response before terminating the process.
    threading.Timer(0.05, _schedule_exit).start()
    return {"ok": True}


if __name__ == "__main__":
    LOGGER.info("server_starting port=%s", CONFIG["port"])
    # Bind strictly to 127.0.0.1 so only local processes can connect.
    uvicorn.run(app, host="127.0.0.1", port=int(CONFIG["port"]), log_config=None)
