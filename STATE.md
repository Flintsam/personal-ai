# State — personal-ai (Phase 1: Foundation)

## Done
- Part 1 (`main`): Installed GitHub CLI (`gh`), authenticated as `Flintsam`, initialized `C:\dev\personal-ai` on branch `main` with repo-local GitHub noreply email, created `.venv`, added `.gitignore`, created public GitHub repo `personal-ai`, and pushed `plan.md` and `STATE.md`.
- Part 2 (`phase1-part2`): Created directory skeleton (`base/`, `specialists/dummy/`, `shared/`, `tests/`, `logs/`, `specialists/dummy/memory/`, `specialists/dummy/knowledge/`), pinned and installed `requirements.txt` into `.venv`, and authored `shared/contract.md`.
- Part 3 (`phase1-part3`): Implemented `specialists/dummy/config.json` (port `8701`) and `specialists/dummy/server.py` per `shared/contract.md`, and updated `plan.md` Parts 4 & 5.
- Part 4 (`phase1-part4`): Implemented `specialists.json` and `base/launcher.py` (`start`, `stop`, `switch`, `stop_all`, `status`) with cross-platform port checks, `psutil` process-tree cleanup, PID + `create_time` validation in `logs/running.json`, port-based `/status` discovery, single-specialist enforcement on `start`, and missing/corrupt `running.json` resilience.
- Part 5 (`phase1-part5`): Wrote `tests/test_contract.py`, `tests/test_launcher.py`, and `tests/check_on_laptop.py` (syntax/import verified only; `pytest` and laptop check not run).

## Next
- Await user instruction to run `pytest` / `"run laptop check"` and merge branches into `main`.

## Known Issues
- Branches `phase1-part2` through `phase1-part5` have not been merged into `main` yet (per user instruction).
