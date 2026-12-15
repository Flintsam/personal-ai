# State — personal-ai (Phase 1: Foundation)

## Done
- Phase 1 complete; all 5 parts verified; the laptop check passed on Windows.
  - Part 1 (`main`): GitHub CLI (`gh`), repo setup (`C:\dev\personal-ai`), `.venv`, `.gitignore`, `plan.md`.
  - Part 2 (`phase1-part2`): Directory skeleton, pinned `requirements.txt`, `shared/contract.md`.
  - Part 3 (`phase1-part3`): `specialists/dummy/config.json` and `specialists/dummy/server.py`.
  - Part 4 (`phase1-part4`): `specialists.json` and `base/launcher.py`.
  - Part 5 (`phase1-part5` + `phase1-fixes`): `tests/test_contract.py`, `tests/test_launcher.py`, `tests/check_on_laptop.py`.

## Next
- Phase 2 not started.

## Known Issues
- (a) If `logs/running.json` is lost and a specialist also ignores `/shutdown`, the launcher cannot force-kill it.
- (b) Specialist `stdout`/`stderr` are discarded, so import-time crashes leave no trace.
