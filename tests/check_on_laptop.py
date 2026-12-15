"""Manual laptop verification script for process, memory, and port release."""

from __future__ import annotations

import platform
import sys
import time
from pathlib import Path

import psutil

# Why: running "python tests/check_on_laptop.py" puts tests/ (not the repo root) on
# sys.path, so "import base" would fail. Adding the repo root makes both that and
# "python -m tests.check_on_laptop" work.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from base import launcher  # noqa: E402  (must come after the sys.path line above)

REPORT_PATH = Path(__file__).resolve().parents[1] / "report.txt"


def _collect_tree_pids_and_rss_mb(root_pid: int) -> tuple[list[int], float]:
    """Return all live PIDs in the process tree and their combined RSS memory in MB."""
    try:
        root = psutil.Process(root_pid)
    except psutil.NoSuchProcess:
        return [], 0.0

    procs = [root, *root.children(recursive=True)]
    pids: list[int] = []
    rss_bytes = 0
    for proc in procs:
        try:
            if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                pids.append(proc.pid)
                rss_bytes += proc.memory_info().rss
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return pids, rss_bytes / (1024 * 1024)


def _count_alive(pids: list[int]) -> int:
    """Count how many previously recorded PIDs are still running."""
    alive = 0
    for pid in pids:
        try:
            proc = psutil.Process(pid)
            if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                alive += 1
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return alive


def run_check() -> int:
    """Verify clean stop and force-kill resource release and write report.txt without PII/paths."""
    lines: list[str] = [
        "Personal AI - Phase 1 Laptop Check",
        f"OS: {platform.system()} {platform.release()}",
        f"Timestamp (UTC): {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        "",
    ]
    all_passed = True

    try:
        launcher.stop_all()

        # 1. Normal start -> inspect process tree & memory -> stop -> verify release.
        started = launcher.start("dummy", env_overrides={"DUMMY_LOAD_DELAY_S": "0.05"})
        pid = int(started["pid"])
        port = int(started["port"])
        pids_while_running, rss_mb = _collect_tree_pids_and_rss_mb(pid)
        lines.append(f"[normal] started dummy port={port} tree_pids={len(pids_while_running)} rss_mb={rss_mb:.2f}")

        stop_res = launcher.stop("dummy")
        alive_after_stop = _count_alive(pids_while_running)
        port_free = launcher._is_port_free(port)
        normal_ok = stop_res["stopped"] and alive_after_stop == 0 and port_free
        all_passed = all_passed and normal_ok
        lines.append(
            f"[normal] stopped={stop_res['stopped']} forced={stop_res['forced']} "
            f"alive_after_stop={alive_after_stop} port_free={port_free} -> {'PASS' if normal_ok else 'FAIL'}"
        )

        # 2. Force-kill check using DUMMY_IGNORE_SHUTDOWN.
        started_fk = launcher.start(
            "dummy",
            env_overrides={"DUMMY_LOAD_DELAY_S": "0.05", "DUMMY_IGNORE_SHUTDOWN": "1"},
        )
        fk_pid = int(started_fk["pid"])
        fk_pids, fk_rss_mb = _collect_tree_pids_and_rss_mb(fk_pid)
        lines.append(f"[force_kill] started dummy port={port} tree_pids={len(fk_pids)} rss_mb={fk_rss_mb:.2f}")

        fk_res = launcher.stop("dummy")
        fk_alive = _count_alive(fk_pids)
        fk_port_free = launcher._is_port_free(port)
        fk_ok = fk_res["stopped"] and fk_res["forced"] and fk_alive == 0 and fk_port_free
        all_passed = all_passed and fk_ok
        lines.append(
            f"[force_kill] stopped={fk_res['stopped']} forced={fk_res['forced']} "
            f"alive_after_stop={fk_alive} port_free={fk_port_free} -> {'PASS' if fk_ok else 'FAIL'}"
        )
    except Exception as exc:
        all_passed = False
        lines.append(f"[error] {type(exc).__name__}: {exc}")
    finally:
        try:
            launcher.stop_all()
        except Exception:
            pass

    lines.append("")
    lines.append(f"OVERALL: {'PASS' if all_passed else 'FAIL'}")
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(run_check())
