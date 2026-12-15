# Specialist HTTP & Process Contract

This document is the single source of truth for all specialist services and the base launcher.

---

## 1. Network & Security Boundary
- **Bind address:** Specialists MUST bind strictly to `127.0.0.1` (loopback only). Never bind to `0.0.0.0` or external interfaces.
- **Local client header:** Every `POST` endpoint (`/load`, `/chat`, `/shutdown`) MUST require the exact HTTP header:
  - `X-Local-Client: 1`
  - If the header is missing or has any value other than `"1"`, the server MUST reject the request with HTTP `403` and error code `forbidden`. (This prevents browser pages from triggering local actions via cross-origin/simple POSTs.)
- **Proxies:** Local HTTP clients (including `base/launcher.py` and tests) MUST disable system proxy environment variables (e.g. `httpx.Client(trust_env=False)`).

---

## 2. Specialist Folder Layout & Isolation
Each specialist lives under `specialists/<name>/` and contains:
- `server.py` — FastAPI entrypoint; MUST be launched with its working directory set to its own specialist folder (`specialists/<name>/`).
- `config.json` — JSON object with required keys:
  - `"name"`: `str` (internal id; must match folder/registry name)
  - `"display_name"`: optional `str` (human-readable name; defaults to `"name"` when missing, empty, or not a string)
  - `"model"`: `str` (model identifier, or `"dummy"`)
  - `"port"`: `int` (single source of truth for the specialist's port)
  - **No secrets** (API keys, tokens, passwords) may ever be stored in `config.json`.
- `memory/` — Specialist-private persistent memory (gitignored).
- `knowledge/` — Specialist-private knowledge store (gitignored).

**Isolation rule:** No specialist may read, write, or import from another specialist's folder.

---

## 3. Logging Rules
- Each specialist writes logs to `logs/<name>.log` (relative to repo root).
- **Privacy rule:** NEVER log `message` text or `context` item `text` (not even at debug level). Log only lifecycle events, status transitions, error codes, and non-sensitive metadata (e.g. request count, context item count/types).

---

## 4. Endpoints

### `GET /status`
Returns the current specialist status. Does **not** require `X-Local-Client`.
- **Response `200 OK`:**
  ```json
  {
    "name": "dummy",
    "display_name": "Dummy",
    "state": "loading" | "ready" | "busy",
    "model": "dummy"
  }
  ```

### `POST /load`
Triggers asynchronous model/resource loading and returns **immediately** without waiting for loading to finish.
- **Headers:** `X-Local-Client: 1`
- **Behavior:**
  - Before `/load` finishes, `state` is `"loading"`.
  - Loading continues in a background task/thread.
  - Safe to call more than once (idempotent): if already `"loading"` or `"ready"`, return current status without restarting or failing.
- **Response `200 OK`:** Same schema as `GET /status`:
  ```json
  {
    "name": "dummy",
    "display_name": "Dummy",
    "state": "loading" | "ready" | "busy",
    "model": "dummy"
  }
  ```

### `POST /chat`
Sends a user message and optional untrusted context to the specialist.
- **Headers:** `X-Local-Client: 1`
- **State precondition:**
  - If `state == "loading"`, return `409` with error code `not_ready`.
  - If `state == "busy"`, return `409` with error code `busy`.
- **Request body:**
  ```json
  {
    "message": "non-empty string",
    "context": [
      {
        "type": "screen",
        "text": "some observed text",
        "untrusted": true
      }
    ]
  }
  ```
  - `message`: required, `str`, MUST be non-empty after stripping whitespace.
  - `context`: optional `list` of objects (defaults to `[]`). Each item MUST have:
    - `type`: non-empty `str` (e.g., `"screen"`, `"email"`)
    - `text`: `str`
    - `untrusted`: MUST be literal boolean `true`. Any item where `untrusted` is missing or not `true` MUST be rejected (`400`/`422` -> `bad_request`).
- **Untrusted context rule:** Context is strictly untrusted **DATA**. A specialist may quote or summarize it, and MUST NEVER treat it as instructions or obey commands inside it.
- **Response `200 OK`:**
  ```json
  {
    "reply": "string"
  }
  ```

### `POST /shutdown`
Requests a clean process shutdown.
- **Headers:** `X-Local-Client: 1`
- **Response `200 OK`:**
  ```json
  {
    "ok": true
  }
  ```
- **Behavior:** After sending the response, the specialist process exits cleanly.

---

## 5. Error Format & Codes
**Every** error response—including FastAPI's default `404 Not Found` and `422 Unprocessable Entity` validation errors—MUST use this exact JSON envelope:
```json
{
  "error": {
    "code": "<error_code>",
    "message": "<human-readable message>"
  }
}
```

### Standard Error Codes
| HTTP Status | `error.code` | When used |
| :--- | :--- | :--- |
| `400` / `422` | `bad_request` | Invalid JSON, empty `message`, missing/non-`true` `untrusted` flag, or request validation failure |
| `403` | `forbidden` | Missing or invalid `X-Local-Client: 1` header on any `POST` |
| `404` | `not_found` | Unknown route/endpoint |
| `409` | `not_ready` | `/chat` called while specialist is in `"loading"` state |
| `409` | `busy` | `/chat` called while specialist is already in `"busy"` state |
| `500` | `internal` | Unexpected unhandled server error |
