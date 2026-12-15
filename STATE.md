# State — personal-ai (Phase 2: Cloud brain)

## Done
- Phase 1 complete; all 5 parts verified; the laptop check passed on Windows.
  - Part 1 (`main`): GitHub CLI (`gh`), repo setup (`<project root>`), `.venv`, `.gitignore`, `P1_plan.md`.
  - Part 2 (`phase1-part2`): Directory skeleton, pinned `requirements.txt`, `shared/contract.md`.
  - Part 3 (`phase1-part3`): `specialists/dummy/config.json` and `specialists/dummy/server.py`.
  - Part 4 (`phase1-part4`): `specialists.json` and `base/launcher.py`.
  - Part 5 (`phase1-part5` + `phase1-fixes`): `tests/test_contract.py`, `tests/test_launcher.py`, `tests/check_on_laptop.py`.
- Phase 2 complete across 4 chained branches (awaiting review/merge):
  - Part 1 (`phase2-part1`): `P1_plan.md`, Phase 2 `plan.md`, `<project root>` path cleanup, `.venv` check, specialist `display_name`.
  - Part 2 (`phase2-part2`): `shared/llm/` core (`errors.py`, `config.py`, `budget.py`, `client.py`), `requirements.txt` (`keyring==25.7.0`), `.gitignore` (`llm_config.json`, `usage.json`), `base/llm_config.json.example`.
  - Part 3 (`phase2-part3`): `shared/llm/untrusted.py` (`wrap_untrusted`), `shared/llm/fake.py` (`FakeLLM`), and offline `pytest` suites (`tests/test_llm_client.py`, `tests/test_llm_budget.py`, `tests/test_llm_untrusted.py`).
  - Part 4 (`phase2-part4`): `tests/check_llm_live.py`, `docs/SETUP_OPENROUTER.md`, live `:free` model ids + `openrouter/free` in `base/llm_config.json.example`.

## Using `shared.llm`
- **`LLMClient`:** `client = LLMClient(load_config("base/llm_config.json"), "base/usage.json")`; call `client.complete(messages, max_tokens=...)` (raises typed `LLMError` subclasses on failure).
- **`safe_complete`:** Call `client.safe_complete(messages, max_tokens=...)` when callers should fall back to non-AI output instead of catching exceptions; returns `LLMResult(ok=False, error_kind=..., error_message=...)`.
- **`FakeLLM`:** Use `FakeLLM(["reply", "rate_limited", FakeLLM.fallback("ok")])` in offline tests to simulate replies, fallbacks, and error kinds without network calls.
- **`wrap_untrusted`:** Pass untrusted context items (`[{"type": "email", "text": "..."}]` or `[("email", "...")]`) to `wrap_untrusted(items)` to wrap them in per-call random-id `DATA` delimiters with neutralized internal markers.

## Next
- Shourya to review/merge `phase2-part1` -> `phase2-part4` into `main`, run `pytest`, and optionally follow `docs/SETUP_OPENROUTER.md` to run `tests/check_llm_live.py`.

## Known Issues
- (a) If `logs/running.json` is lost and a specialist also ignores `/shutdown`, the launcher cannot force-kill it.
- (b) Specialist `stdout`/`stderr` are discarded, so import-time crashes leave no trace.
