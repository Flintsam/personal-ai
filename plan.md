# Phase 2 Plan — Cloud brain (shared OpenRouter client)

Each part is implemented on its own branch (`phase2-part1`, `phase2-part2`, ...), verified with `py_compile` / import checks only (no `pytest`, `tests/check_on_laptop.py`, or `tests/check_llm_live.py` run by the agent), and merged to `main` only after Shourya's sign-off.

---

## Part 1 — Housekeeping and `display_name`

- **Goal:** Clean up old absolute path references, verify/repair `.venv` after the folder move, and add an optional human-readable `display_name` field to specialist `config.json` and `/status` (and `/load`) responses while keeping `name` as the internal id.
- **Files touched:**
  - `P1_plan.md`
  - `STATE.md`
  - `shared/contract.md`
  - `specialists/dummy/config.json`
  - `specialists/dummy/server.py`
  - `tests/test_contract.py`
  - `plan.md`
- **Acceptance criteria:**
  - Every old hardcoded Windows project path mention in `P1_plan.md` and `STATE.md` is replaced with `<project root>`, with `git grep -n "dev\\personal-ai"` returning no matches.
  - `.venv\Scripts\python.exe --version` succeeds (or `.venv` is recreated and `requirements.txt` reinstalled if broken).
  - `specialists/dummy/config.json` has `"display_name": "Dummy"`.
  - `specialists/dummy/server.py` defines `resolve_display_name(config: dict) -> str` (defaulting to `"name"` when `"display_name"` is missing, empty, or not a string) and includes `"display_name"` next to `"name"` in `/status` (and `/load`).
  - `shared/contract.md` documents `display_name` in config keys and `/status` / `/load` response examples.
  - `tests/test_contract.py` updates only the affected assertions and adds a small test for `resolve_display_name` (present, missing, empty, non-string).
- **Rough size:** Small (~40–60 lines changed across existing files, plus venv check).

---

## Part 2 — LLM core in `shared/llm/`

- **Goal:** Implement the shared OpenRouter client package (`shared/llm/`) with typed errors, config loading, env/keyring API key lookup, UTC-day atomic request budget tracking, retry/backoff, and privacy-safe logging.
- **Files touched:**
  - `shared/__init__.py` (if missing)
  - `shared/llm/__init__.py` (new)
  - `shared/llm/errors.py` (new)
  - `shared/llm/config.py` (new)
  - `shared/llm/budget.py` (new)
  - `shared/llm/client.py` (new)
  - `base/llm_config.json.example` (new)
  - `requirements.txt` (edit: add `keyring==25.7.0`)
  - `.gitignore` (edit: add `llm_config.json` and `usage.json`)
- **Acceptance criteria:**
  - `errors.py` defines `LLMError` and subclasses `ConfigError`, `MissingKeyError`, `AuthError`, `CreditsError`, `RateLimitError`, `ServerError`, `LLMTimeout`, `LLMUnavailable`, `BadReplyError`, `BudgetExceeded`, each with its `kind` string.
  - `config.py` loads `llm_config.json` (raising clear `ConfigError` on missing/invalid config) with all required fields (`daily_request_budget` default 20, no secrets, no hard-coded model ids) and resolves the API key from `api_key_env` or optional lazy `keyring.get_password`, raising `MissingKeyError` before any network call if absent.
  - `budget.py` implements thread-safe `DailyBudget(path, limit, now=...)` with UTC day rollover, atomic write (`os.replace`), resilient handling of missing/corrupt `usage.json`, and `remaining()`, `check()`, `record()`.
  - `client.py` implements `LLMResult` and `LLMClient` with `complete()` (raises typed errors) and `safe_complete()` (never raises; returns `LLMResult(ok=False, ...)`).
  - HTTP behavior: `POST {base_url}/chat/completions` with `models` (up to `max_models_per_request`), `trust_env=True`, 401/403 -> `AuthError`, 402 -> `CreditsError`, 429/5xx -> retry up to `max_retries` with exponential backoff + jitter (honoring `Retry-After` capped at `backoff_max_s`), timeouts -> `LLMTimeout`, connect/DNS errors -> `LLMUnavailable`, invalid/error-200 replies -> `BadReplyError`.
  - Budget is checked before every HTTP attempt (including retries) and recorded for every attempt that reaches the server (including HTTP responses and read timeouts, excluding pure connect failures).
  - Logger `"llm"` logs only metadata (model used, HTTP status, latency, token counts, retry number) with no handlers configured and never logs prompts, replies, headers, or keys.
  - `python -m py_compile` and `python -c "import shared.llm"` succeed.
- **Rough size:** Medium (~350–450 lines across 5 new Python modules + config/gitignore/requirements).

---

## Part 3 — Untrusted-data wrapper, `FakeLLM`, and pytest tests

- **Goal:** Add prompt-injection boundary wrapping for untrusted context items, an in-memory `FakeLLM` test double, and comprehensive offline `pytest` suites using `httpx.MockTransport`.
- **Files touched:**
  - `shared/llm/untrusted.py` (new)
  - `shared/llm/fake.py` (new)
  - `shared/llm/__init__.py` (edit: export new helpers)
  - `tests/test_llm_client.py` (new)
  - `tests/test_llm_budget.py` (new)
  - `tests/test_llm_untrusted.py` (new)
- **Acceptance criteria:**
  - `wrap_untrusted(items, max_chars_per_item=4000) -> str` returns `""` for empty lists; otherwise prefixes a fixed DATA-never-instructions warning and wraps each item in per-call random-id delimiters (`<<<DATA type=... id=...>>> ... <<<END DATA id=...>>>`) with neutralized internal delimiters, sanitized `type`, and truncated text.
  - `FakeLLM` matches `LLMClient`'s `complete`/`safe_complete` interface, consumes scripted outcomes in order (repeating the last), supports all failure kinds and fallback success, and records call counts with no network use.
  - `tests/test_llm_client.py` covers `MockTransport` scenarios (success, fallback, 401/403, 402, 429 retry + exhausted, 5xx exhausted, timeout, connect error, malformed JSON, missing `choices`, HTTP 200 error object, `Retry-After` cap, `safe_complete`, missing key, key/prompt/reply absence from exceptions and `caplog` logs) and `FakeLLM` failure kinds.
  - `tests/test_llm_budget.py` covers per-attempt counting (including retries), `BudgetExceeded` refusal without HTTP call, UTC day rollover, corrupt file recovery, and atomic write leaving no temp file.
  - `tests/test_llm_untrusted.py` covers delimiters, per-call random ids, forged end-marker neutralization, truncation, and `type` sanitization.
  - All new files pass `py_compile` and import checks.
- **Rough size:** Medium (~300–400 lines across 2 modules and 3 test files).

---

## Part 4 — Live check, setup doc, and final state

- **Goal:** Provide a user-runnable live verification script (`tests/check_llm_live.py`), beginner-friendly OpenRouter setup documentation, real `:free` model ids (or `openrouter/free` fallback) in `base/llm_config.json.example`, and an updated `STATE.md`.
- **Files touched:**
  - `tests/check_llm_live.py` (new)
  - `docs/SETUP_OPENROUTER.md` (new)
  - `base/llm_config.json.example` (edit)
  - `STATE.md` (edit)
- **Acceptance criteria:**
  - `base/llm_config.json.example` contains 3 current `:free` text chat model ids (with large context) plus `openrouter/free` last, or only `openrouter/free` if live model lookup is unavailable.
  - `docs/SETUP_OPENROUTER.md` explains account creation, per-component API key creation, persistent Windows `setx` env var setup (and optional `keyring`), copying/editing `base/llm_config.json`, OpenRouter `:free` limits (20/min, 50/day per account, UTC midnight reset, failed attempts count, negative balance blocks free requests), never committing keys, and running `python tests/check_llm_live.py`.
  - `tests/check_llm_live.py` reads `base/llm_config.json`, uses a temporary usage file, makes at most 3 real requests (normal tiny request, invalid-first-model fallback check, budget count check + zero-network `BudgetExceeded` check), never prints keys/prompts/replies/usernames/full paths, handles missing key/config cleanly without traceback, and writes `report.txt`.
  - `STATE.md` marks Phase 2 done, documents how to use `LLMClient`, `safe_complete`, `FakeLLM`, and `wrap_untrusted`, and leaves Known Issues unchanged.
- **Rough size:** Small-Medium (~150–200 lines across script, doc, example config, and state).
