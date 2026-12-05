"""Persistent robot status store for the admin dashboard.

Writes to state/status.json so the admin panel can read and display
real-time robot health without direct process communication.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable


ORDER_STATUSES = {"live_order_sent", "live_position_closed"}
BLOCKED_STATUSES = {
    "blocked_daily_lock",
    "blocked_daily_loss_limit",
    "blocked_duplicate_position",
    "blocked_existing_position_cross_mode",
    "blocked_existing_position_not_profitable",
    "blocked_high_spread",
    "blocked_max_positions",
    "blocked_outside_hours",
}
DRY_RUN_STATUSES = {"dry_run", "close_profitable_position"}


class StatusStore:
    """Thread-safe JSON file store for robot runtime status."""

    def __init__(
        self,
        path: Path,
        *,
        now: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._path = path
        self._now = now
        self._lock = threading.Lock()

    def read(self) -> dict[str, Any]:
        """Read current status from file. Returns empty defaults if not found."""
        if not self._path.exists():
            return {
                "server_started_at": None,
                "dry_run": None,
                "last_signal_at": None,
                "last_signal_symbol": None,
                "last_signal_mt5_symbol": None,
                "last_signal_timeframe": None,
                "last_signal_side": None,
                "last_signal_status": None,
                "signals_today": 0,
                "orders_today": 0,
                "blocked_today": 0,
                "dry_runs_today": 0,
                "daily_pnl": None,
                "realized_pnl": None,
                "floating_pnl": None,
                "realized_pnl_offset": 0.0,
                "counter_date": None,
                "recent_signals": [],
            }
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return self.read.__wrapped__(self)  # type: ignore[attr-defined]
            return data
        except (OSError, json.JSONDecodeError):
            return {
                "server_started_at": None,
                "dry_run": None,
                "last_signal_at": None,
                "signals_today": 0,
                "orders_today": 0,
                "blocked_today": 0,
                "dry_runs_today": 0,
                "daily_pnl": None,
                "realized_pnl": None,
                "floating_pnl": None,
                "realized_pnl_offset": 0.0,
                "counter_date": None,
                "recent_signals": [],
            }

    def record_server_start(self, *, dry_run: bool) -> None:
        """Record that the webhook server has started."""
        with self._lock:
            data = self.read()
            now = self._now()
            data["server_started_at"] = now.isoformat()
            data["dry_run"] = dry_run
            today = now.strftime("%Y-%m-%d")
            if data.get("counter_date") != today:
                data["counter_date"] = today
                data["signals_today"] = 0
                data["orders_today"] = 0
                data["blocked_today"] = 0
                data["dry_runs_today"] = 0
                data["realized_pnl_offset"] = 0.0
            self._write(data)

    def record_signal(
        self,
        *,
        symbol: str,
        mt5_symbol: str,
        timeframe: str,
        side: str,
        status: str,
        is_dry_run: bool,
    ) -> None:
        """Record a processed signal and update counters."""
        with self._lock:
            data = self.read()
            now = self._now()
            today = now.strftime("%Y-%m-%d")

            # Reset counters if day has changed
            if data.get("counter_date") != today:
                data["counter_date"] = today
                data["signals_today"] = 0
                data["orders_today"] = 0
                data["blocked_today"] = 0
                data["dry_runs_today"] = 0
                data["realized_pnl_offset"] = 0.0

            # Update last signal info
            data["last_signal_at"] = now.isoformat()
            data["last_signal_symbol"] = symbol
            data["last_signal_mt5_symbol"] = mt5_symbol
            data["last_signal_timeframe"] = timeframe
            data["last_signal_side"] = side
            data["last_signal_status"] = status

            recent_signals = data.get("recent_signals", [])
            recent_signals.insert(0, {
                "at": now.isoformat(),
                "symbol": symbol,
                "mt5_symbol": mt5_symbol,
                "timeframe": timeframe,
                "side": side,
                "status": status,
                "is_dry_run": is_dry_run,
            })
            data["recent_signals"] = recent_signals[:10]

            # Increment counters
            data["signals_today"] = data.get("signals_today", 0) + 1
            if status in ORDER_STATUSES:
                data["orders_today"] = data.get("orders_today", 0) + 1
            if status in BLOCKED_STATUSES:
                data["blocked_today"] = data.get("blocked_today", 0) + 1
            if status in DRY_RUN_STATUSES:
                data["dry_runs_today"] = data.get("dry_runs_today", 0) + 1

            self._write(data)

    def update_daily_pnl(self, pnl: float, *, realized: float | None = None, floating: float | None = None) -> None:
        """K/Z toplamını status.json'a yazar. realized ve floating ayrı ayrı da kaydedilir."""
        with self._lock:
            data = self.read()
            real_offset = data.get("realized_pnl_offset", 0.0) or 0.0
            
            if realized is not None:
                adj_realized = realized - real_offset
                data["realized_pnl"] = round(adj_realized, 2)
            else:
                adj_realized = (data.get("realized_pnl", 0.0) or 0.0)
                
            if floating is not None:
                data["floating_pnl"] = round(floating, 2)
            else:
                floating = (data.get("floating_pnl", 0.0) or 0.0)
                
            data["daily_pnl"] = round(adj_realized + floating, 2)
            self._write(data)

    def reset_status_counters(self) -> None:
        """Sıfırlama işlemi: Sinyal, işlem, engellenen ve test sayaçlarını sıfırlar.
        Gerçekleşmiş kâr/zararı (realized_pnl) sıfırlamak için mevcut kâr değerini offset olarak kaydeder.
        """
        with self._lock:
            data = self.read()
            data["signals_today"] = 0
            data["orders_today"] = 0
            data["blocked_today"] = 0
            data["dry_runs_today"] = 0
            
            current_raw_realized = data.get("realized_pnl", 0.0) or 0.0
            data["realized_pnl_offset"] = data.get("realized_pnl_offset", 0.0) + current_raw_realized
            
            data["realized_pnl"] = 0.0
            floating = data.get("floating_pnl", 0.0) or 0.0
            data["daily_pnl"] = round(0.0 + floating, 2)
            self._write(data)

    def _write(self, data: dict[str, Any]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._path.with_suffix(self._path.suffix + ".tmp")
        try:
            tmp_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            tmp_path.replace(self._path)
        except OSError:
            pass
