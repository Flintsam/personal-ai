"""UTC daily request budget persisted atomically per component."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from shared.llm.errors import BudgetExceeded


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DailyBudget:
    """Thread-safe UTC daily request counter backed by an atomic usage.json file."""

    def __init__(
        self,
        path: str | Path,
        limit: int,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self._path = Path(path)
        self._limit = max(0, int(limit))
        self._now = now or _utc_now
        self._lock = threading.Lock()

    @property
    def limit(self) -> int:
        return self._limit

    def _today_utc(self) -> str:
        dt = self._now()
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc)
        return dt.strftime("%Y-%m-%d")

    def _read_count_for(self, day: str) -> int:
        # Missing or corrupt usage files reset to 0 rather than blocking startup.
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError):
            return 0
        if not isinstance(data, dict) or data.get("day") != day:
            return 0
        count = data.get("count")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            return 0
        return count

    def _write_state(self, day: str, count: int) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"day": day, "count": count})
        # Write to a temp file in the same directory so os.replace is atomic on Windows/POSIX.
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._path.parent,
                prefix=f".{self._path.name}.",
                suffix=".tmp",
                delete=False,
            ) as fh:
                tmp_path = fh.name
                fh.write(payload)
                fh.flush()
            os.replace(tmp_path, self._path)
            tmp_path = None
        finally:
            if tmp_path is not None:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def used(self) -> int:
        """Return how many attempts have been recorded for the current UTC day."""
        with self._lock:
            return self._read_count_for(self._today_utc())

    def remaining(self) -> int:
        """Return remaining requests allowed for the current UTC day."""
        with self._lock:
            count = self._read_count_for(self._today_utc())
            return max(0, self._limit - count)

    def check(self) -> None:
        """Raise BudgetExceeded if the UTC daily request limit has been reached."""
        with self._lock:
            day = self._today_utc()
            count = self._read_count_for(day)
            if count >= self._limit:
                raise BudgetExceeded(
                    f"Daily request budget exhausted ({count}/{self._limit} for {day} UTC)"
                )

    def record(self) -> int:
        """Increment and persist today's UTC request count; returns the new count."""
        with self._lock:
            day = self._today_utc()
            new_count = self._read_count_for(day) + 1
            self._write_state(day, new_count)
            return new_count
