import os
from pathlib import Path

from mt5_bridge.admin_panel import create_admin_app

BASE = Path(__file__).parent
app = create_admin_app(
    config_dir=BASE / "config",
    state_dir=BASE / "state",
    log_dir=BASE / "logs",
)
app.secret_key = os.environ["BRIDGE_SECRET"]
