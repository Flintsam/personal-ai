# State — personal-ai (Phase 1: Foundation)

## Done
- Part 1 (`main`): Installed GitHub CLI (`gh`), authenticated as `Flintsam`, initialized `C:\dev\personal-ai` on branch `main` with repo-local GitHub noreply email, created `.venv`, added `.gitignore`, created public GitHub repo `personal-ai`, and pushed `plan.md` and `STATE.md`.
- Part 2 (`phase1-part2`): Created directory skeleton (`base/`, `specialists/dummy/`, `shared/`, `tests/`, `logs/`, `specialists/dummy/memory/`, `specialists/dummy/knowledge/`), pinned and installed `requirements.txt` into `.venv`, and authored `shared/contract.md`.
- Part 3 (`phase1-part3`): Implemented `specialists/dummy/config.json` (port `8701`) and `specialists/dummy/server.py` per `shared/contract.md` with `DUMMY_LOAD_DELAY_S`, `DUMMY_NEVER_READY`, and `DUMMY_IGNORE_SHUTDOWN` test hooks.

## Next
- Part 4 (`phase1-part4`): Implement `specialists.json` and `base/launcher.py` (`start`, `stop`, `switch`, `stop_all`, `status`).

## Known Issues
- `phase1-part2` has not been merged into `main` yet (`phase1-part3` was branched from `phase1-part2` per user instruction).
