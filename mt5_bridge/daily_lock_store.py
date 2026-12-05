from __future__ import annotations

import json
import threading
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable


class DailyLockStoreError(RuntimeError):
    pass


class DailyLockStore:
    def __init__(
        self,
        path: Path,
        *,
        today: Callable[[], date] = date.today,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._path = path
        self._today = today
        self._now = now
        self._lock = threading.Lock()

    def locked_keys(self) -> set[str]:
        data = self._read()
        if data is None or data.get("lock_date") != self._today().isoformat():
            return set()
        locks = data.get("locks", {})
        if not isinstance(locks, dict):
            raise DailyLockStoreError("daily lock file has invalid locks shape")
        return set(locks.keys())

    def is_locked(self, key: str) -> bool:
        return key in self.locked_keys()

    def lock(self, key: str, *, reason: str, metadata: dict[str, Any] | None = None) -> None:
        if not key:
            raise DailyLockStoreError("daily lock key is required")
        with self._lock:
            data = self._read()
            today = self._today().isoformat()
            if data is None or data.get("lock_date") != today:
                data = {"version": 1, "lock_date": today, "locks": {}}

            locks = data.setdefault("locks", {})
            if not isinstance(locks, dict):
                raise DailyLockStoreError("daily lock file has invalid locks shape")

            locks[key] = {
                "reason": reason,
                "locked_at": self._now().isoformat(),
                **(metadata or {}),
            }
            self._write(data)

    def locked_items(self) -> dict[str, Any]:
        data = self._read()
        if data is None or data.get("lock_date") != self._today().isoformat():
            return {}
        locks = data.get("locks", {})
        if not isinstance(locks, dict):
            raise DailyLockStoreError("daily lock file has invalid locks shape")
        return locks

    def unlock(self, key: str) -> None:
        with self._lock:
            data = self._read()
            if data is None or data.get("lock_date") != self._today().isoformat():
                return
            locks = data.get("locks", {})
            if not isinstance(locks, dict):
                raise DailyLockStoreError("daily lock file has invalid locks shape")
            if key in locks:
                del locks[key]
                self._write(data)

    def _read(self) -> dict[str, Any] | None:
        if not self._path.exists():
            return None
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DailyLockStoreError(f"daily lock file cannot be read: {exc}") from exc
        if not isinstance(data, dict):
            raise DailyLockStoreError("daily lock file must contain a JSON object")
        return data

    def _write(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        try:
            tmp_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
            tmp_path.replace(self._path)
        except OSError as exc:
            raise DailyLockStoreError(f"daily lock file cannot be written: {exc}") from exc
