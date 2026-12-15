# Phase 1 (Foundation) Implementation Plan — `personal-ai`

**Target workspace:** `C:\dev\personal-ai`  
**Environment:** Windows laptop (Python 3.12.10, Git 2.55.0)  
**Workflow rules:**
- Implement one approved part at a time.
- Part 1 initializes `main`; Parts 2–5 each run on branch `phase1-partN` branched from `main` after the prior part is approved and merged.
- Only syntax and import checks are run during implementation (`pytest` and `tests/check_on_laptop.py` are not run automatically).
- Every part ends by updating `STATE.md`, committing, pushing, reporting the branch name, and stopping for approval.
- Never commit `.env` files, keys, secrets, or personal data (including personal email addresses).

---

## Part 1: System Setup, Git/GitHub Initialization, and `.gitignore`
- **Goal:** Install the missing GitHub CLI, create the isolated project directory `C:\dev\personal-ai`, authenticate with GitHub, initialize the `main` branch with a repo-local GitHub noreply email, create `.venv`, create the public `personal-ai` GitHub repository, and push the initial commit containing `.gitignore` (followed by `plan.md` and initial `STATE.md`).
- **Files touched:**
  - `C:\dev\personal-ai\.gitignore` (new)
  - `C:\dev\personal-ai\plan.md` (new — copy of this approved plan)
  - `C:\dev\personal-ai\STATE.md` (new — initial phase state)
  - `C:\dev\personal-ai\.venv\` (local virtual environment, gitignored)
- **Actions:**
  1. Install GitHub CLI (`GitHub.cli`) using `winget` (after explicit confirmation).
  2. Create `C:\dev\personal-ai`.
  3. Run `gh auth login --web` and guide you through the browser sign-in flow.
  4. Run `git init -b main` inside `C:\dev\personal-ai` and configure repo-local `user.name` and `user.email` using your GitHub noreply address (`<id>+<username>@users.noreply.github.com`).
  5. Create Python virtual environment `.venv` (`python -m venv .venv`).
  6. Create `.gitignore` with: `.env`, `.venv/`, `venv/`, `__pycache__/`, `.pytest_cache/`, `logs/`, `report.txt`, `specialists/*/memory/`, `specialists/*/knowledge/`.
  7. Create the public GitHub repository `personal-ai` via `gh repo create`, push the first commit containing `.gitignore`, then commit and push `plan.md` and initial `STATE.md`.
- **Acceptance criteria:**
  - `gh --version` and `gh auth status` succeed.
  - `C:\dev\personal-ai\.git` exists on branch `main` with repo-local noreply `user.email`.
  - `.venv` exists locally.
  - Public GitHub repo `personal-ai` exists, its URL is shared, and its initial commit on `main` contains `.gitignore`.
- **Rough size:** Small (setup commands + 3 small markdown/ignore files, ~60 lines total).

---

## Part 2: Directory Skeleton, Pinned Dependencies, and `shared/contract.md`
- **Goal:** Create the repository layout (`base/`, `specialists/dummy/`, `shared/`, `tests/`, `logs/`), pin exact dependency versions in `requirements.txt` and install them into `.venv`, and author `shared/contract.md` as the single source of truth for the specialist HTTP protocol, error envelope, local security boundary, folder isolation, and logging rules.
- **Branch:** `phase1-part2` (from `main`)
- **Files touched:**
  - `requirements.txt` (new — exact `==` pins for `fastapi`, `uvicorn`, `pydantic`, `httpx`, `psutil`, `pytest`)
  - `shared/contract.md` (new)
  - `base/__init__.py` (new)
  - `specialists/__init__.py` (new)
  - `specialists/dummy/__init__.py` (new)
  - Local runtime/gitignored directories created on disk: `logs/`, `specialists/dummy/memory/`, `specialists/dummy/knowledge/`
  - `STATE.md` (updated)
- **Acceptance criteria:**
  - `requirements.txt` contains exact `==` version pins for `fastapi`, `uvicorn`, `pydantic`, `httpx`, `psutil`, and `pytest`, installed cleanly inside `.venv`.
  - `shared/contract.md` completely and unambiguously specifies:
    - `GET /status` -> `{"name": str, "state": "loading"|"ready"|"busy", "model": str}`
    - `POST /load` -> returns current status immediately, loads in background, idempotent (safe to call twice), `"loading"` until finished
    - `POST /chat` -> `{"message": non-empty str, "context": [{"type": str, "text": str, "untrusted": true}]}` (context optional) -> `{"reply": str}`; context treated strictly as untrusted data; items where `untrusted` is not `true` rejected
    - `POST /shutdown` -> `{"ok": true}`, then process exits
    - Unified error format `{"error": {"code": str, "message": str}}` across all errors (including FastAPI 404 and 422 validation errors) with codes `bad_request` (400/422), `forbidden` (403), `not_found` (404), `not_ready` (409), `busy` (409), `internal` (500)
    - `X-Local-Client: 1` header required on every `POST` (else 403 `forbidden`)
    - `127.0.0.1`-only binding
    - Specialist folder layout (`server.py`, `config.json` with `name`/`model`/`port`, `memory/`, `knowledge/`), running from own folder with no cross-specialist folder reads
    - Logging to `logs/<name>.log` with zero message or context text logged, and no secrets in `config.json`
- **Rough size:** Small–Medium (~180–240 lines across `requirements.txt`, `shared/contract.md`, and package files).

---

## Part 3: Dummy Specialist (`specialists/dummy`)
- **Goal:** Implement the `dummy` FastAPI specialist adhering strictly to `shared/contract.md` on port `8701` with fake replies, no AI model, deterministic test environment variables, and compliant logging.
- **Branch:** `phase1-part3` (from `main`)
- **Files touched:**
  - `specialists/dummy/config.json` (new — `name: "dummy"`, `model: "dummy"`, `port: 8701`)
  - `specialists/dummy/server.py` (new)
  - `STATE.md` (updated)
- **Acceptance criteria:**
  - Small plain functions, no framework beyond FastAPI, with comments explaining *why*.
  - `server.py` reads `config.json` from its own working folder and binds `127.0.0.1` on the configured port (`8701`).
  - Implements `GET /status`, `POST /load`, `POST /chat`, `POST /shutdown`, `X-Local-Client: 1` enforcement on all `POST` endpoints, and uniform `{"error": {"code", "message"}}` responses for 400/422 (`bad_request`), 403 (`forbidden`), 404 (`not_found`), 409 (`not_ready` / `busy`), and 500 (`internal`).
  - Rejects `POST /chat` with empty/whitespace `message` or any `context` item where `untrusted` is not `true`; quotes/acknowledges context safely without treating it as instructions.
  - Supports test env vars: `DUMMY_LOAD_DELAY_S`, `DUMMY_NEVER_READY`, `DUMMY_IGNORE_SHUTDOWN`.
  - Logs lifecycle/request metadata to `logs/dummy.log` without ever logging `message` or `context` text.
  - Passes Python syntax and import checks (`python -m py_compile` and module import check).
- **Rough size:** Medium (~180–240 lines).

---

## Part 4: Specialist Registry and Process Launcher (`specialists.json` & `base/launcher.py`)
- **Goal:** Build the AI-free specialist registry and cross-platform (Windows + Linux) process launcher supporting `start`, `stop`, `switch`, `stop_all`, and `status`, with safe process-tree cleanup and `logs/running.json` tracking.
- **Branch:** `phase1-part4` (from `main`)
- **Files touched:**
  - `specialists.json` (new — folder and timeouts per specialist; port comes only from each specialist's `config.json`)
  - `base/launcher.py` (new — library functions + CLI)
  - `STATE.md` (updated)
- **Acceptance criteria:**
  - Plain functions with *why*-comments; HTTP requests via `httpx` disable system proxies (`trust_env=False`).
  - `start`: refuses, with a clear error, if any other registered specialist is running (only `switch` replaces it); checks port availability first (failing clearly if in use, without `SO_REUSEADDR` on Windows); spawns specialist with `sys.executable` from the specialist's own folder; creates `logs/`, `memory/`, and `knowledge/` at runtime if missing; records PID and `psutil` process create time in `logs/running.json`; waits for `/status` with matching `name`, sends `POST /load` (`X-Local-Client: 1`), and waits for `"ready"`; kills process tree and reports clearly on timeout or early exit.
  - `stop`: checks PID + create time in `logs/running.json` (never kills a PID whose create time differs); sends `POST /shutdown`, waits up to timeout, then force-kills the entire process tree via `psutil` (handling Windows `.venv` `python.exe` wrapper -> child `python.exe`); returns only after the port is confirmed free.
  - `switch`: runs `stop_all`, then `start` on target; aborts without starting if any running specialist fails to stop.
  - `stop_all` and `status`: work cleanly from both Python API and CLI invocations across separate processes, and do not rely only on `logs/running.json` — also check each registered specialist's port; if it answers `/status` with that name, treat it as running and (`stop_all`) stop it via `/shutdown`, reporting failure if it cannot be stopped.
  - Resilience: a missing or corrupt `logs/running.json` must not crash the launcher; `logs/`, `memory/`, and `knowledge/` are created at runtime if missing.
  - Passes Python syntax and import checks.
- **Rough size:** Medium–Large (~250–350 lines).

---

## Part 5: Automated Test Suite (`tests/`) and Laptop Resource Check (`tests/check_on_laptop.py`)
- **Goal:** Implement the `pytest` verification suite covering the HTTP contract, launcher lifecycle, and edge/failure modes, plus `tests/check_on_laptop.py` for end-to-end laptop process/memory/port release verification (written without executing `pytest` or the laptop check).
- **Branch:** `phase1-part5` (from `main`)
- **Files touched:**
  - `tests/__init__.py` (new, if needed)
  - `tests/test_contract.py` (new)
  - `tests/test_launcher.py` (new)
  - `tests/check_on_laptop.py` (new)
  - `STATE.md` (updated)
- **Acceptance criteria:**
  - `pytest` tests cover: full HTTP contract compliance, `start`/`stop`/`switch`/`stop_all`, `start` refusing when another registered specialist is running, port-based `/status` discovery & `/shutdown` in `status`/`stop_all` (even without `running.json`), missing/corrupt `running.json` resilience, runtime creation of `logs/`/`memory/`/`knowledge/`, port-already-in-use failure, `DUMMY_NEVER_READY` timeout + cleanup, `DUMMY_IGNORE_SHUTDOWN` force-kill fallback, and stale `logs/running.json` (mismatched create time is not killed).
  - `tests/check_on_laptop.py` uses `psutil` to verify processes, memory, and port are released after `stop` and after force-kill (`DUMMY_IGNORE_SHUTDOWN`), and writes `report.txt` containing no usernames or full filesystem paths.
  - Only Python syntax and import checks are run (`pytest` and `tests/check_on_laptop.py` are not run until instructed).
- **Rough size:** Medium–Large (~300–420 lines).
