# State — personal-ai (Phase 2: Cloud brain)

## Done
- Phase 1 complete; all 5 parts verified; the laptop check passed on Windows.
  - Part 1 (`main`): GitHub CLI (`gh`), repo setup (`<project root>`), `.venv`, `.gitignore`, `P1_plan.md`.
  - Part 2 (`phase1-part2`): Directory skeleton, pinned `requirements.txt`, `shared/contract.md`.
  - Part 3 (`phase1-part3`): `specialists/dummy/config.json` and `specialists/dummy/server.py`.
  - Part 4 (`phase1-part4`): `specialists.json` and `base/launcher.py`.
  - Part 5 (`phase1-part5` + `phase1-fixes`): `tests/test_contract.py`, `tests/test_launcher.py`, `tests/check_on_laptop.py`.
- Phase 2, Part 1 (`phase2-part1`):
  - Renamed Phase 1 plan to `P1_plan.md`, added `plan.md`, replaced `<project root>` references, verified `.venv`, added specialist `display_name`.
- Phase 2, Part 2 (`phase2-part2`, branched from `phase2-part1`):
  - Added `shared/__init__.py` and `shared/llm/` (`__init__.py`, `errors.py`, `config.py`, `budget.py`, `client.py`).
  - Added `keyring==25.7.0` to `requirements.txt` and `llm_config.json`, `usage.json` to `.gitignore`.
  - Added `base/llm_config.json.example` with `"openrouter/free"` placeholder model list (live `:free` ids deferred to Part 4).
  - Verified with `py_compile` and `import shared.llm` (`pytest` not run per rules; `pip install` not run for optional `keyring`).

## Next
- Phase 2, Part 3 (`phase2-part3`, branched from `phase2-part2`): `shared/llm/untrusted.py`, `shared/llm/fake.py`, and offline `pytest` suite (`tests/test_llm_client.py`, `tests/test_llm_budget.py`, `tests/test_llm_untrusted.py`).
- Phase 2, Part 4 (`phase2-part4`, branched from `phase2-part3`): `tests/check_llm_live.py`, `docs/SETUP_OPENROUTER.md`, live `:free` model ids in `base/llm_config.json.example`.

## Known Issues
- (a) If `logs/running.json` is lost and a specialist also ignores `/shutdown`, the launcher cannot force-kill it.
- (b) Specialist `stdout`/`stderr` are discarded, so import-time crashes leave no trace.
