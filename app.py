import json
import os
from datetime import datetime
from pathlib import Path

from mt5_bridge.admin_panel import create_admin_app

BASE = Path(__file__).parent


def _refresh_demo_lock_date() -> None:
    lock_path = BASE / "state" / "daily_locks.json"
    try:
        lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not lock_data.get("demo"):
        return

    today = datetime.now().date()
    lock_data["lock_date"] = today.isoformat()
    for lock in lock_data.get("locks", {}).values():
        try:
            locked_at = datetime.fromisoformat(lock["locked_at"])
            lock["locked_at"] = locked_at.replace(
                year=today.year, month=today.month, day=today.day
            ).isoformat()
        except (KeyError, TypeError, ValueError):
            continue

    lock_path.write_text(json.dumps(lock_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


_refresh_demo_lock_date()

app = create_admin_app(
    config_dir=BASE / "config",
    state_dir=BASE / "state",
    log_dir=BASE / "logs",
    public_demo_mode=True,
)
app.secret_key = os.environ["BRIDGE_SECRET"]
