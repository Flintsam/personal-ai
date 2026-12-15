# State — personal-ai (Phase 2: Cloud brain)

## Done
- Phase 1 complete; all 5 parts verified; the laptop check passed on Windows.
  - Part 1 (`main`): GitHub CLI (`gh`), repo setup (`<project root>`), `.venv`, `.gitignore`, `P1_plan.md`.
  - Part 2 (`phase1-part2`): Directory skeleton, pinned `requirements.txt`, `shared/contract.md`.
  - Part 3 (`phase1-part3`): `specialists/dummy/config.json` and `specialists/dummy/server.py`.
  - Part 4 (`phase1-part4`): `specialists.json` and `base/launcher.py`.
  - Part 5 (`phase1-part5` + `phase1-fixes`): `tests/test_contract.py`, `tests/test_launcher.py`, `tests/check_on_laptop.py`.
- Phase 2, Part 1 (`phase2-part1`):
  - Renamed Phase 1 plan to `P1_plan.md` and added Phase 2 `plan.md`.
  - Replaced `<project root>` path references in `P1_plan.md` and `STATE.md`.
  - Verified `.venv` (`Python 3.12.10`).
  - Added optional `display_name` to `specialists/dummy/config.json`, `resolve_display_name` and `/status` (`/load`) `display_name` in `specialists/dummy/server.py`, `shared/contract.md`, and `tests/test_contract.py`.
  - Checked `py_compile` and module imports (pytest not run per workflow rules).

## Next
- Phase 2, Part 2 (`phase2-part2`, branched from `phase2-part1`): `shared/llm/` core client package, `requirements.txt`, `.gitignore`, `base/llm_config.json.example`.
- Phase 2, Part 3: Untrusted-data wrapper, `FakeLLM`, and offline `pytest` suite.
- Phase 2, Part 4: `tests/check_llm_live.py`, `docs/SETUP_OPENROUTER.md`, live model ids in `base/llm_config.json.example`.

## Known Issues
- (a) If `logs/running.json` is lost and a specialist also ignores `/shutdown`, the launcher cannot force-kill it.
- (b) Specialist `stdout`/`stderr` are discarded, so import-time crashes leave no trace.
