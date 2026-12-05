from __future__ import annotations

import argparse
import base64
import copy
import functools
import json
import os
import socket
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
load_dotenv()



class ResultStatus:

    def __init__(self, is_success: bool, message: str = ""):

        self.is_success = is_success

        self.messages = [message] if message else []



    def set_status(self, is_success: bool) -> None:

        if not is_success:

            self.is_success = False



    def add_message(self, msg: str) -> None:

        self.messages.append(msg)



from flask import Flask, Response, redirect, render_template_string, request, session, url_for


from mt5_bridge.status_store import StatusStore

from mt5_bridge.daily_lock_store import DailyLockStore





STATUS_LABELS: dict[str, str] = {

    "live_order_sent": "Islem gonderildi",

    "live_position_closed": "Pozisyon kapatildi",

    "dry_run": "Test modu (DRY-RUN)",

    "blocked_duplicate_position": "Engellendi (acik pozisyon)",

    "blocked_daily_lock": "Engellendi (gunluk kilit)",

    "blocked_high_spread": "Engellendi (yuksek spread)",

    "blocked_existing_position_not_profitable": "Engellendi (karli degil)",

    "blocked_existing_position_cross_mode": "Engellendi (Kesisim + kapanis yuzdesi acik pozisyon)",

    "close_profitable_position": "Karli pozisyon kapatildi",

    "error_daily_loss_limit": "Gunluk zarar limiti asildi",

    "rejected_value_error": "Hata (Gecersiz Sinyal)",

    "rejected_system_error": "Hata (Sistem / MT5 Baglantisi)",

}





ALLOWED_TIMEFRAMES = ("1m", "30m", "1h", "2h", "3h", "4h", "6h", "1d")

STANDARD_RISK_TIMEFRAMES = ("30m", "1h")

HIGH_RISK_TIMEFRAMES = ("2h", "3h", "4h", "6h", "1d")

SYMBOL_UI_TIMEFRAMES = STANDARD_RISK_TIMEFRAMES + HIGH_RISK_TIMEFRAMES

ALLOWED_VOLUME_MODES = {"balance_margin_percent", "fixed_lot", "risk_by_stop_distance", "risk_by_price_percent"}

ALLOWED_TRIGGER_MODES = ("touch", "close", "cross_close_percent")

ALLOWED_REFERENCE_LINES = {

    "cci_based_ma": "CCI tabanli ortalama",

    "hma": "HMA",

    "upper_bollinger_band": "Ust Bollinger bandi",

    "lower_bollinger_band": "Alt Bollinger bandi",

}





def _auth_enabled() -> bool:
    """Returns True when ADMIN_USER env var is set to a non-empty value."""
    return bool(os.environ.get("ADMIN_USER", "").strip())


def _check_auth(username: str, password: str) -> bool:
    """Validate credentials against ADMIN_USER / ADMIN_PASSWORD env vars.
    Auth is only active when ADMIN_USER is explicitly set to a non-empty value.
    If ADMIN_USER is absent or empty, all requests are allowed (local-only mode)."""
    required_user = os.environ.get("ADMIN_USER", "")
    required_pass = os.environ.get("ADMIN_PASSWORD", "")
    if not required_user:
        return True
    return username == required_user and password == required_pass


def _login_page_html(error: str = "", *, show_demo_button: bool = False) -> str:
    """Render a beautiful, branded HTML login page."""
    error_block = (
        f'<div class="login-error">{error}</div>' if error else ""
    )
    demo_button = (
        '<a class="demo-btn" href="/admin/status">Demo Girişi (Salt okunur) →</a>'
        if show_demo_button else ""
    )
    return f"""
<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Giriş — MT5 Robot Kontrol Paneli</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;900&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      background: linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0f172a 100%);
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }}
    .login-card {{
      background: rgba(255,255,255,0.04);
      border: 1px solid rgba(255,255,255,0.1);
      border-radius: 20px;
      padding: 48px 40px 40px;
      width: 100%;
      max-width: 420px;
      backdrop-filter: blur(12px);
      box-shadow: 0 25px 50px rgba(0,0,0,0.5), 0 0 0 1px rgba(255,255,255,0.05);
    }}
    .login-logo {{
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 32px;
    }}
    .logo-icon {{
      width: 44px;
      height: 44px;
      border-radius: 12px;
      background: linear-gradient(135deg, #1769e0, #0ea5e9);
      display: flex;
      align-items: center;
      justify-content: center;
      font-size: 22px;
      box-shadow: 0 4px 12px rgba(23,105,224,0.4);
    }}
    .logo-text {{
      color: #f1f5f9;
      font-size: 18px;
      font-weight: 800;
      line-height: 1.2;
    }}
    .logo-sub {{
      color: #64748b;
      font-size: 12px;
      font-weight: 500;
      margin-top: 2px;
    }}
    h2 {{
      color: #f1f5f9;
      font-size: 24px;
      font-weight: 900;
      margin-bottom: 8px;
    }}
    .subtitle {{
      color: #64748b;
      font-size: 14px;
      margin-bottom: 28px;
    }}
    .field-group {{
      display: flex;
      flex-direction: column;
      gap: 16px;
      margin-bottom: 24px;
    }}
    .field-label {{
      display: block;
      color: #94a3b8;
      font-size: 13px;
      font-weight: 600;
      margin-bottom: 7px;
      letter-spacing: 0.3px;
    }}
    .field-input {{
      width: 100%;
      background: rgba(255,255,255,0.07);
      border: 1px solid rgba(255,255,255,0.12);
      border-radius: 10px;
      padding: 13px 16px;
      color: #f1f5f9;
      font-size: 15px;
      font-family: inherit;
      transition: border-color 0.2s, box-shadow 0.2s, background 0.2s;
      outline: none;
    }}
    .field-input::placeholder {{ color: #475569; }}
    .field-input:focus {{
      border-color: #1769e0;
      background: rgba(23,105,224,0.08);
      box-shadow: 0 0 0 3px rgba(23,105,224,0.2);
    }}
    .login-btn {{
      width: 100%;
      padding: 14px;
      border: none;
      border-radius: 10px;
      background: linear-gradient(135deg, #1769e0, #1557c0);
      color: #fff;
      font-size: 15px;
      font-weight: 700;
      font-family: inherit;
      cursor: pointer;
      transition: transform 0.15s, box-shadow 0.2s, background 0.2s;
      box-shadow: 0 4px 14px rgba(23,105,224,0.35);
      letter-spacing: 0.3px;
    }}
    .login-btn:hover {{
      background: linear-gradient(135deg, #1557c0, #1248a8);
      box-shadow: 0 6px 20px rgba(23,105,224,0.5);
    }}
    .login-btn:active {{ transform: scale(0.98); }}
    .demo-btn {{
      display: block;
      margin-top: 12px;
      padding: 14px;
      border: 1px solid rgba(34,197,94,0.5);
      border-radius: 10px;
      color: #86efac;
      font-size: 15px;
      font-weight: 700;
      text-align: center;
      text-decoration: none;
      transition: background 0.2s, border-color 0.2s;
    }}
    .demo-btn:hover {{ background: rgba(34,197,94,0.1); border-color: #22c55e; }}
    .login-error {{
      background: rgba(185,28,28,0.15);
      border: 1px solid rgba(239,68,68,0.3);
      border-radius: 10px;
      color: #fca5a5;
      font-size: 14px;
      font-weight: 600;
      padding: 12px 16px;
      margin-bottom: 20px;
      display: flex;
      align-items: center;
      gap: 8px;
    }}
    .login-error::before {{ content: '⚠'; font-size: 15px; }}
    .footer-note {{
      text-align: center;
      color: #334155;
      font-size: 12px;
      margin-top: 28px;
    }}
    @media (max-width: 480px) {{
      .login-card {{ padding: 32px 24px; border-radius: 16px; }}
    }}
  </style>
</head>
<body>
  <div class="login-card">
    <div class="login-logo">
      <div class="logo-icon">📈</div>
      <div>
        <div class="logo-text">MT5 Robot</div>
        <div class="logo-sub">Kontrol Paneli</div>
      </div>
    </div>
    <h2>Giriş Yap</h2>
    <p class="subtitle">Devam etmek için hesap bilgilerinizi girin.</p>
    {error_block}
    <form method="post" action="/login" autocomplete="on">
      <div class="field-group">
        <div>
          <label class="field-label" for="username">Kullanıcı Adı</label>
          <input class="field-input" type="text" id="username" name="username"
                 placeholder="Kullanıcı adınız" autocomplete="username" required autofocus>
        </div>
        <div>
          <label class="field-label" for="password">Şifre</label>
          <input class="field-input" type="password" id="password" name="password"
                 placeholder="••••••••" autocomplete="current-password" required>
        </div>
      </div>
      <button class="login-btn" type="submit">Giriş Yap →</button>
    </form>
    {demo_button}
    <p class="footer-note">MT5 TradingView Bridge · Güvenli Erişim</p>
  </div>
</body>
</html>
"""


def create_admin_app(
    config_dir: Path | str = Path("config"),
    state_dir: Path | str = Path("state"),
    log_dir: Path | str = Path("logs"),
    log_file: str = "bridge.log",
    public_demo_mode: bool = False,
) -> Flask:
    app = Flask(__name__)
    app.config["CONFIG_DIR"] = Path(config_dir)
    app.config["STATE_DIR"] = Path(state_dir)
    app.config["LOG_DIR"] = Path(log_dir)
    app.config["LOG_FILE"] = log_file
    app.config["PUBLIC_DEMO_MODE"] = public_demo_mode
    # Secret key for signing session cookies — uses BRIDGE_SECRET from env or a safe fallback
    app.secret_key = os.environ.get("BRIDGE_SECRET", "mt5-bridge-fallback-secret-key")

    @app.before_request
    def enforce_auth() -> Response | None:
        """Redirect unauthenticated requests to the custom HTML login page.
        When ADMIN_USER is not configured, every request is allowed immediately.
        Supports Basic Auth for testing/API client compatibility."""
        # The isolated hosted demo is fully browsable without an account, but
        # accepts no writes. This prevents interview viewers from landing on a
        # login page while keeping demo configuration and state immutable.
        if app.config["PUBLIC_DEMO_MODE"]:
            if request.method in {"GET", "HEAD", "OPTIONS"}:
                return None
            return Response(
                "Demo salt okunur modda. Değişiklik yapılamaz.",
                403,
                {"Content-Type": "text/plain; charset=utf-8"},
            )

        # If auth is not configured at all, bypass everything
        if not _auth_enabled():
            return None
        if app.config["PUBLIC_DEMO_MODE"] and request.path in {
            "/admin/status",
            "/admin/logs",
            "/admin/api/status_html",
            "/admin/api/logs_text",
        }:
            return None
        # Always allow the login/logout routes themselves
        if request.endpoint in ("login_page", "logout", "favicon"):
            return None
        
        # Check for Authorization header (Basic Auth, used by tests / API clients)
        auth_header = request.headers.get("Authorization", "")
        if auth_header:
            if auth_header.startswith("Basic "):
                try:
                    decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
                    username, _, password = decoded.partition(":")
                    if _check_auth(username, password):
                        return None
                except Exception:
                    pass
            # If Authorization header was provided but invalid, return 401
            return Response(
                "Yetkisiz erişim. Geçersiz kimlik bilgileri.",
                401,
                {"WWW-Authenticate": 'Basic realm="MT5 Admin Panel"'},
            )

        # Check session
        if session.get("logged_in") is True:
            return None

        # Return 401 if it's a test client or expects non-HTML content
        accept = request.headers.get("Accept", "")
        if app.testing or app.config.get("TESTING") or ("text/html" not in accept and "*/*" not in accept):
            return Response(
                "Yetkisiz erişim. Giriş yapmalısınız.",
                401,
                {"WWW-Authenticate": 'Basic realm="MT5 Admin Panel"'},
            )

        # Not authenticated — send to login page
        return redirect(url_for("login_page"))

    @app.route("/login", methods=["GET", "POST"])
    def login_page():
        """Custom HTML login page — replaces the browser Basic Auth popup."""
        # The hosted demo starts in the dashboard and never displays login.
        if app.config["PUBLIC_DEMO_MODE"]:
            return redirect(url_for("status_page"))
        # If auth is disabled, go straight to status
        if not _auth_enabled():
            return redirect(url_for("status_page"))
        # Already logged in
        if session.get("logged_in") is True:
            return redirect(url_for("status_page"))
        error = ""
        if request.method == "POST":
            username = request.form.get("username", "")
            password = request.form.get("password", "")
            if _check_auth(username, password):
                session["logged_in"] = True
                session.permanent = False
                return redirect(url_for("status_page"))
            error = "Kullanıcı adı veya şifre hatalı. Lütfen tekrar deneyin."
        return _login_page_html(
            error=error,
            show_demo_button=app.config["PUBLIC_DEMO_MODE"],
        )

    @app.get("/logout")
    def logout():
        """Clear session and redirect to login page."""
        session.clear()
        if app.config["PUBLIC_DEMO_MODE"]:
            return redirect(url_for("status_page"))
        return redirect(url_for("login_page"))



    @app.get("/")

    def root():

        return redirect(url_for("status_page"))



    @app.get("/admin")

    def admin_root():

        return redirect(url_for("status_page"))



    @app.get("/favicon.ico")

    def favicon():

        return "", 204



    @app.get("/admin/status")

    def status_page():

        status_path = Path(app.config["STATE_DIR"]) / "status.json"

        store = StatusStore(status_path)

        status = store.read()

        

        strategy_path = _config_path("strategy")

        try:

            strategy = load_json_file(strategy_path)

        except Exception:

            strategy = {}

        dry_run = strategy.get("default", {}).get("dry_run", True)



        locks_path = Path(app.config["STATE_DIR"]) / "daily_locks.json"

        locks_store = DailyLockStore(locks_path)

        locks = locks_store.locked_items()



        return _render_page(

            active="status",

            title="Robot Durumu",

            content=_status_content(
                status,
                dry_run=dry_run,
                locks=locks,
                read_only=not session.get("logged_in", False),
            ),

        )



    @app.get("/admin/api/status_html")

    def api_status_html():

        status_path = Path(app.config["STATE_DIR"]) / "status.json"

        store = StatusStore(status_path)

        status = store.read()

        

        strategy_path = _config_path("strategy")

        try:

            strategy = load_json_file(strategy_path)

        except Exception:

            strategy = {}

        dry_run = strategy.get("default", {}).get("dry_run", True)



        locks_path = Path(app.config["STATE_DIR"]) / "daily_locks.json"

        locks_store = DailyLockStore(locks_path)

        locks = locks_store.locked_items()



        return _status_content(
            status,
            dry_run=dry_run,
            locks=locks,
            read_only=not session.get("logged_in", False),
        )





    @app.post("/admin/toggle-dry-run")

    def toggle_dry_run():

        strategy_path = _config_path("strategy")

        try:

            strategy = load_json_file(strategy_path)

        except Exception:

            strategy = {"default": {}}

        

        default = strategy.setdefault("default", {})

        current = default.get("dry_run", True)

        default["dry_run"] = not current

        

        save_json_with_backup(strategy_path, strategy)

        return redirect(url_for("status_page"))



    @app.post("/admin/clear-daily-locks")

    def clear_daily_locks():

        locks_path = Path(app.config["STATE_DIR"]) / "daily_locks.json"

        if locks_path.exists():

            try:

                locks_path.unlink()

            except Exception:

                pass

        return redirect(url_for("status_page"))



    @app.post("/admin/clear-daily-lock")

    def clear_daily_lock():

        key = request.form.get("key")

        if key:

            locks_path = Path(app.config["STATE_DIR"]) / "daily_locks.json"

            store = DailyLockStore(locks_path)

            try:

                store.unlock(key)

            except Exception:

                pass

        return redirect(url_for("status_page"))



    @app.post("/admin/reset-today")

    def reset_today_stats():

        status_path = Path(app.config["STATE_DIR"]) / "status.json"

        store = StatusStore(status_path)

        store.reset_status_counters()

        return redirect(url_for("status_page"))



    @app.route("/admin/risk", methods=["GET", "POST"])

    def risk_page():

        config_path = _config_path("risk")

        risk = load_json_file(config_path)

        message = None

        error = None



        if request.method == "POST":

            risk_candidate = copy.deepcopy(risk)

            result = _apply_risk_form(risk_candidate, request.form)

            if result.is_success:

                save_result = save_json_with_backup(config_path, risk_candidate)

                if save_result.is_success:

                    risk = risk_candidate

                    message = "Risk ayarlari kaydedildi. Robot yeni ayarlari sonraki sinyalde kullanir."

                else:

                    error = "; ".join(save_result.messages)

            else:

                error = "; ".join(result.messages)



        return _render_page(

            active="risk",

            title="Risk Ayarlari",

            message=message,

            error=error,

            content=_risk_content(risk),

        )



    @app.route("/admin/symbols", methods=["GET", "POST"])

    def symbols_page():

        config_path = _config_path("symbols")

        symbols = load_json_file(config_path)

        message = None

        error = None



        if request.method == "POST":

            symbols_candidate = copy.deepcopy(symbols)

            result = _apply_symbols_form(symbols_candidate, request.form)

            if result.is_success:

                save_result = save_json_with_backup(config_path, symbols_candidate)

                if save_result.is_success:

                    symbols = symbols_candidate

                    message = "Sembol ayarlari kaydedildi."

                else:

                    error = "; ".join(save_result.messages)

            else:

                error = "; ".join(result.messages)



        return _render_page(

            active="symbols",

            title="Semboller",

            message=message,

            error=error,

            content=_symbols_content(symbols),

        )



    @app.route("/admin/strategy", methods=["GET", "POST"])

    def strategy_page():

        config_path = _config_path("strategy")

        strategy = load_json_file(config_path)

        message = None

        error = None



        if request.method == "POST":

            strategy_candidate = copy.deepcopy(strategy)

            result = _apply_strategy_form(strategy_candidate, request.form)

            if result.is_success:

                save_result = save_json_with_backup(config_path, strategy_candidate)

                if save_result.is_success:

                    strategy = strategy_candidate

                    message = "Strateji ayarlari kaydedildi."

                else:

                    error = "; ".join(save_result.messages)

            else:

                error = "; ".join(result.messages)



        return _render_page(

            active="strategy",

            title="Strateji",

            message=message,

            error=error,

            content=_strategy_content(strategy),

        )



    @app.get("/admin/logs")

    def logs_page():

        limit = request.args.get("limit", "200")

        try:

            limit_val = int(limit)

        except ValueError:

            limit_val = 200

        

        log_path = Path(app.config["LOG_DIR"]) / app.config["LOG_FILE"]

        log_content = _read_last_lines(log_path, limit_val)

        

        return _render_page(

            active="logs",

            title="Log Kayitlari",

            content=_logs_content(log_content, limit_val, str(log_path.absolute())),

        )



    @app.route("/admin/mt5", methods=["GET", "POST"])

    def mt5_page():

        env_path = Path(".env")

        message = None

        error = None



        if request.method == "POST":

            login = request.form.get("mt5_login", "").strip()

            password = request.form.get("mt5_password", "").strip()

            server = request.form.get("mt5_server", "").strip()

            terminal_path = request.form.get("mt5_terminal_path", "").strip()

            telegram_bot_token = request.form.get("telegram_bot_token", "").strip()

            telegram_chat_id = request.form.get("telegram_chat_id", "").strip()



            existing_values = load_env_values(env_path)

            if not password:

                password = existing_values.get("MT5_PASSWORD", "").strip()



            if not login or not password or not server:

                error = "Login, şifre ve sunucu alanları boş bırakılamaz."

            else:

                try:

                    int(login)

                    updates = {

                        "MT5_LOGIN": login,

                        "MT5_PASSWORD": password,

                        "MT5_SERVER": server,

                        "MT5_TERMINAL_PATH": terminal_path,

                        "TELEGRAM_BOT_TOKEN": telegram_bot_token,

                        "TELEGRAM_CHAT_ID": telegram_chat_id,

                    }

                    save_env_values(env_path, updates)

                    message = "MT5 ve Telegram ayarları başarıyla kaydedildi. Değişiklikler otomatik olarak yüklenecektir."

                except ValueError:

                    error = "MT5 Login (Hesap numarası) geçerli bir tam sayı olmalıdır."



        env_values = load_env_values(env_path)

        return _render_page(

            active="mt5",

            title="MT5 Ayarları",

            message=message,

            error=error,

            content=_mt5_content(env_values),

        )



    @app.get("/admin/api/logs_text")

    def api_logs_text():

        limit = request.args.get("limit", "200")

        try:

            limit_val = int(limit)

        except ValueError:

            limit_val = 200

        

        log_path = Path(app.config["LOG_DIR"]) / app.config["LOG_FILE"]

        return _read_last_lines(log_path, limit_val), 200, {"Content-Type": "text/plain; charset=utf-8"}



    def _config_path(name: str) -> Path:

        return Path(app.config["CONFIG_DIR"]) / f"{name}.json"



    return app





def load_env_values(env_path: Path) -> dict[str, str]:

    values = {}

    if env_path.exists():

        try:

            content = env_path.read_text(encoding="utf-8")

            for line in content.splitlines():

                line_stripped = line.strip()

                if line_stripped.startswith("#") or not line_stripped or "=" not in line:

                    continue

                key, val = line.split("=", 1)

                values[key.strip()] = val.strip()

        except Exception:

            pass

    return values





def save_env_values(env_path: Path, updates: dict[str, str]) -> None:

    content = ""

    if env_path.exists():

        content = env_path.read_text(encoding="utf-8")

    

    lines = content.splitlines()

    updated_keys = set()

    new_lines = []

    

    for line in lines:

        stripped = line.strip()

        if stripped.startswith("#") or not stripped or "=" not in line:

            new_lines.append(line)

            continue

        key, val = line.split("=", 1)

        key_stripped = key.strip()

        if key_stripped in updates:

            new_lines.append(f"{key_stripped}={updates[key_stripped]}")

            updated_keys.add(key_stripped)

        else:

            new_lines.append(line)

            

    for key, val in updates.items():

        if key not in updated_keys:

            new_lines.append(f"{key}={val}")

            

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")





def load_json_file(path: Path) -> dict[str, Any]:

    with Path(path).open("r", encoding="utf-8") as handle:

        data = json.load(handle)

    if not isinstance(data, dict):

        raise ValueError(f"{path} must contain a JSON object")

    return data





def save_json_with_backup(

    path: Path | str,

    config: dict[str, Any],

    *,

    timestamp: str | None = None,

) -> ResultStatus:

    target = Path(path)

    if not isinstance(config, dict):

        return ResultStatus(False, "Config must be a JSON object.")



    try:

        target.parent.mkdir(parents=True, exist_ok=True)

        if target.exists():

            backup_dir = target.parent / "backups"

            backup_dir.mkdir(exist_ok=True)

            stamp = timestamp or datetime.now().strftime("%Y%m%d-%H%M%S")

            backup_path = backup_dir / f"{target.stem}.{stamp}{target.suffix}"

            backup_path.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")



        temp_path = target.with_suffix(f"{target.suffix}.tmp")

        temp_path.write_text(

            json.dumps(config, indent=2, sort_keys=False) + "\n",

            encoding="utf-8",

        )

        temp_path.replace(target)

    except Exception as exc:

        return ResultStatus(False, f"Failed to save {target}: {exc}")



    return ResultStatus(True, f"Saved {target}.")





def validate_risk_config(name: str, config: dict[str, Any] | None) -> ResultStatus:

    result = _ensure_object(config, "risk config")

    if not result.is_success:

        return result

    assert config is not None



    default = config.get("default")

    if not isinstance(default, dict):

        return ResultStatus(False, "risk.default must be an object.")



    _validate_risk_block(result, "default", default, require_exit_mode=True)

    timeframes = config.get("timeframes", {})

    if timeframes is not None and not isinstance(timeframes, dict):

        result.add_message("risk.timeframes must be an object.")

        result.set_status(False)

    elif isinstance(timeframes, dict):

        for timeframe, settings in timeframes.items():

            if timeframe not in ALLOWED_TIMEFRAMES:

                result.set_status(False)

                result.add_message(f"Unsupported timeframe override: {timeframe}.")

                continue

            if not isinstance(settings, dict):

                result.set_status(False)

                result.add_message(f"timeframes.{timeframe} must be an object.")

                continue

            _validate_risk_block(result, f"timeframes.{timeframe}", settings, require_exit_mode=False)

    return result





def validate_symbols_config(name: str, config: dict[str, Any] | None) -> ResultStatus:

    result = _ensure_object(config, "symbols config")

    if not result.is_success:

        return result

    assert config is not None



    for symbol, settings in config.items():

        if not isinstance(symbol, str) or not symbol.strip():

            result.set_status(False)

            result.add_message("Sembol anahtarları boş olmayan metinler olmalıdır.")

            continue

        if not isinstance(settings, dict):

            result.set_status(False)

            result.add_message(f"{symbol} ayarları bir nesne (object) olmalıdır.")

            continue

        enabled = settings.get("enabled", True)

        if not isinstance(enabled, bool):

            result.set_status(False)

            result.add_message(f"{symbol}.enabled alanı true veya false olmalıdır.")

            continue

        if enabled:

            mt5_symbol = settings.get("mt5_symbol")

            if not isinstance(mt5_symbol, str) or not mt5_symbol.strip():

                result.set_status(False)

                result.add_message(f"Sembol aktif edildiğinde {symbol}.mt5_symbol alanı zorunludur.")

    return result





def validate_strategy_config(name: str, config: dict[str, Any] | None) -> ResultStatus:

    result = _ensure_object(config, "strategy config")

    if not result.is_success:

        return result

    assert config is not None



    default = config.get("default")

    if not isinstance(default, dict):

        return ResultStatus(False, "strategy.default must be an object.")



    timeframes = default.get("enabled_timeframes")

    if not isinstance(timeframes, list) or not timeframes:

        result.set_status(False)

        result.add_message("strategy.default.enabled_timeframes must be a non-empty list.")

    else:

        for timeframe in timeframes:

            if timeframe not in ALLOWED_TIMEFRAMES:

                result.set_status(False)

                result.add_message(f"Unsupported timeframe: {timeframe}.")



    allow_long = default.get("allow_long", True)

    allow_short = default.get("allow_short", True)

    if not isinstance(allow_long, bool) or not isinstance(allow_short, bool):

        result.set_status(False)

        result.add_message("allow_long and allow_short must be true or false.")

    elif not allow_long and not allow_short:

        result.set_status(False)

        result.add_message("Long veya Short tarafindan en az biri acik olmali.")



    telegram_notify_blocked = default.get("telegram_notify_blocked", True)

    if not isinstance(telegram_notify_blocked, bool):

        result.set_status(False)

        result.add_message("telegram_notify_blocked must be a boolean.")



    for key in ["entry_trigger_mode", "exit_trigger_mode"]:

        if default.get(key) not in ALLOWED_TRIGGER_MODES:

            result.set_status(False)

            result.add_message(f"{key} must be touch, close, or cross_close_percent.")



    _validate_non_negative_number(result, default, "strategy.default", "touch_tolerance", required=True)



    references = default.get("reference_lines")

    if not isinstance(references, list) or not references:

        result.set_status(False)

        result.add_message("Referans çizgileri listesi boş olamaz. En az bir çizgi seçmelisiniz.")

    else:

        for reference in references:

            if reference not in ALLOWED_REFERENCE_LINES:

                result.set_status(False)

                result.add_message(f"Unsupported reference line: {reference}.")

    return result





def _apply_symbol_risk_overrides(config: dict[str, Any], form: Any) -> ResultStatus:

    """Apply the current grouped symbol override UI.



    The previous single `_default` UI is intentionally not written anymore;

    legacy `_default` values are still read by the resolver and by the page

    prefill logic for compatibility.

    """



    def parse_override_float(raw_value: Any, label: str, symbol: str) -> float:

        result = _parse_percent(raw_value, f"{symbol} {label}")

        if not result.is_success:

            raise ValueError(result.messages[0])

        return float(result.messages[0])



    def parse_optional_spread(raw_value: Any, symbol: str) -> float | None:

        raw_text = str(raw_value or "").strip()

        if not raw_text:

            return None

        try:

            spread = float(raw_text)

        except (TypeError, ValueError) as exc:

            raise ValueError(f"{symbol} maksimum spread degeri sifirdan buyuk sayi olmali.") from exc

        if spread <= 0:

            raise ValueError(f"{symbol} maksimum spread degeri sifirdan buyuk sayi olmali.")

        return spread



    def build_override(prefix: str, safe: str, symbol: str) -> dict[str, Any]:

        override = {

            "stop_percent": parse_override_float(form.get(f"symbol_{prefix}_stop_percent_{safe}"), "Stop", symbol),

            "stop_price_percent": parse_override_float(form.get(f"symbol_{prefix}_stop_price_percent_{safe}"), "SL Fiyat Hareketi", symbol),

            "take_profit_price_percent": parse_override_float(

                form.get(f"symbol_{prefix}_take_profit_price_percent_{safe}"),

                "TP Fiyat Hareketi",

                symbol,

            ),

        }

        spread = parse_optional_spread(form.get(f"symbol_{prefix}_max_spread_points_{safe}"), symbol)

        if spread is not None:

            override["max_spread_points"] = spread

        return override



    for raw_symbol in form.getlist("symbol_override_symbols[]"):

        symbol = str(raw_symbol).strip().upper()

        if not symbol or symbol in {"DEFAULT", "TIMEFRAMES", "NOTES"}:

            continue



        safe = _field_key(symbol)

        existing = config.get(symbol)

        symbol_settings = existing if isinstance(existing, dict) else {}



        if form.get(f"symbol_override_enabled_{safe}") != "on":

            if symbol_settings:

                symbol_settings.pop("_default", None)

                for timeframe in SYMBOL_UI_TIMEFRAMES:

                    symbol_settings.pop(timeframe, None)

                if symbol_settings:

                    config[symbol] = symbol_settings

                else:

                    config.pop(symbol, None)

            continue



        try:

            standard_override = build_override("standard", safe, symbol)

            high_override = build_override("high", safe, symbol)

        except ValueError as exc:

            return ResultStatus(False, str(exc))



        symbol_settings.pop("_default", None)

        for timeframe in STANDARD_RISK_TIMEFRAMES:

            symbol_settings[timeframe] = dict(standard_override)

        for timeframe in HIGH_RISK_TIMEFRAMES:

            symbol_settings[timeframe] = dict(high_override)

        config[symbol] = symbol_settings



    return ResultStatus(True)





def _apply_risk_form(config: dict[str, Any], form: Any) -> ResultStatus:

    current_default = config.get("default", {}) if isinstance(config.get("default"), dict) else {}

    current_high = _first_high_risk_settings(config.get("timeframes", {}) if isinstance(config.get("timeframes"), dict) else {})

    def field_value(name: str, fallback: Any) -> Any:

        value = form.get(name)

        return fallback if value is None or str(value).strip() == "" else value

    def parse_positive_number(value: Any, label: str) -> ResultStatus:

        try:

            parsed = float(value)

        except (TypeError, ValueError):

            return ResultStatus(False, f"{label} sayi olmali.")

        if parsed <= 0:

            return ResultStatus(False, f"{label} sifirdan buyuk olmali.")

        return ResultStatus(True, str(parsed))



    default_stop = _parse_percent(form.get("default_stop_percent"), "30m ve 1h Stop")

    default_take = _parse_percent(form.get("default_take_profit_percent"), "30m ve 1h Kar Al")

    high_stop = _parse_percent(form.get("high_stop_percent"), "Yuksek periyot Stop")

    high_take = _parse_percent(form.get("high_take_profit_percent"), "Yuksek periyot Kar Al")

    default_margin = _parse_percent(field_value("default_balance_percent_for_margin", current_default.get("balance_percent_for_margin", 5)), "30m ve 1h Teminat")

    high_margin = _parse_percent(field_value("high_balance_percent_for_margin", current_high.get("balance_percent_for_margin", 10)), "Yuksek periyot Teminat")

    default_stop_distance = parse_positive_number(field_value("default_stop_distance_points", current_default.get("stop_distance_points", 100)), "30m ve 1h Stop Mesafesi")

    default_take_r = parse_positive_number(field_value("default_take_profit_r_multiple", current_default.get("take_profit_r_multiple", 2)), "30m ve 1h TP R")

    high_stop_distance = parse_positive_number(field_value("high_stop_distance_points", current_high.get("stop_distance_points", 200)), "Yuksek periyot Stop Mesafesi")

    high_take_r = parse_positive_number(field_value("high_take_profit_r_multiple", current_high.get("take_profit_r_multiple", 2)), "Yuksek periyot TP R")

    default_stop_price = _parse_percent(field_value("default_stop_price_percent", current_default.get("stop_price_percent", 1)), "30m ve 1h SL Fiyat Hareketi")

    default_take_price = _parse_percent(field_value("default_take_profit_price_percent", current_default.get("take_profit_price_percent", 0.3)), "30m ve 1h TP Fiyat Hareketi")

    high_stop_price = _parse_percent(field_value("high_stop_price_percent", current_high.get("stop_price_percent", 1)), "Yuksek periyot SL Fiyat Hareketi")

    high_take_price = _parse_percent(field_value("high_take_profit_price_percent", current_high.get("take_profit_price_percent", 0.6)), "Yuksek periyot TP Fiyat Hareketi")

    parsed_items = [

        default_stop,

        default_take,

        high_stop,

        high_take,

        default_margin,

        high_margin,

        default_stop_distance,

        default_take_r,

        high_stop_distance,

        high_take_r,

        default_stop_price,

        default_take_price,

        high_stop_price,

        high_take_price,

    ]

    errors = [item.messages[0] for item in parsed_items if not item.is_success]

    if errors:

        return ResultStatus(False, "; ".join(errors))



    values = [float(item.messages[0]) for item in [default_stop, default_take, high_stop, high_take]]

    if values[1] <= values[0] or values[3] <= values[2]:

        return ResultStatus(False, "Kar Al yuzdesi Stop yuzdesinden buyuk olmali.")



    volume_mode = "risk_by_price_percent"
    if volume_mode not in ALLOWED_VOLUME_MODES:

        return ResultStatus(False, "Gecersiz hacim modu.")



    try:

        fixed_lot = float(current_default.get("fixed_lot", 0.01))
        if fixed_lot <= 0:

            raise ValueError()

    except (TypeError, ValueError):

        return ResultStatus(False, "Sabit Lot sifirdan buyuk pozitif bir sayi olmali.")



    default_settings = config.setdefault("default", {})

    default_settings["stop_percent"] = values[0]

    default_settings["take_profit_percent"] = values[1]

    default_settings["volume_mode"] = volume_mode

    default_settings["fixed_lot"] = fixed_lot

    default_settings["balance_percent_for_margin"] = float(default_margin.messages[0])

    default_settings["stop_distance_points"] = float(default_stop_distance.messages[0])

    default_settings["take_profit_r_multiple"] = float(default_take_r.messages[0])

    default_settings["stop_price_percent"] = float(default_stop_price.messages[0])

    default_settings["take_profit_price_percent"] = float(default_take_price.messages[0])



    timeframes = config.setdefault("timeframes", {})

    for timeframe in HIGH_RISK_TIMEFRAMES:

        settings = timeframes.setdefault(timeframe, {})

        settings["stop_percent"] = values[2]

        settings["take_profit_percent"] = values[3]

        settings["balance_percent_for_margin"] = float(high_margin.messages[0])

        settings["stop_distance_points"] = float(high_stop_distance.messages[0])

        settings["take_profit_r_multiple"] = float(high_take_r.messages[0])

        settings["stop_price_percent"] = float(high_stop_price.messages[0])

        settings["take_profit_price_percent"] = float(high_take_price.messages[0])



    symbol_result = _apply_symbol_risk_overrides(config, form)

    if not symbol_result.is_success:

        return symbol_result



    return validate_risk_config("risk", config)





def _apply_symbols_form(config: dict[str, Any], form: Any) -> ResultStatus:

    config.clear()

    submitted_symbols = form.getlist("symbols[]")

    for symbol in submitted_symbols:

        symbol = symbol.strip()

        if not symbol:

            continue

        safe = _field_key(symbol)

        enabled = form.get(f"enabled_{safe}") == "on"

        mt5_symbol = str(form.get(f"mt5_symbol_{safe}", "")).strip()

        demo_value = str(form.get(f"demo_mt5_symbol_{safe}", "")).strip()

        

        settings = {

            "enabled": enabled,

            "mt5_symbol": mt5_symbol

        }

        if demo_value:

            settings["demo_mt5_symbol"] = demo_value

            

        config[symbol] = settings

        

    return validate_symbols_config("symbols", config)





def _apply_strategy_form(config: dict[str, Any], form: Any) -> ResultStatus:

    default = config.setdefault("default", {})

    default["enabled_timeframes"] = [tf for tf in form.getlist("enabled_timeframes") if tf in ALLOWED_TIMEFRAMES]

    default["allow_long"] = form.get("allow_long") == "on"

    default["allow_short"] = form.get("allow_short") == "on"

    default["telegram_notify_blocked"] = form.get("telegram_notify_blocked") == "on"

    mode = form.get("trigger_mode")
    if mode in ALLOWED_TRIGGER_MODES:
        default["entry_trigger_mode"] = mode
        default["exit_trigger_mode"] = mode
    else:
        default["entry_trigger_mode"] = _safe_choice(form.get("entry_trigger_mode"), ALLOWED_TRIGGER_MODES, "touch")
        default["exit_trigger_mode"] = _safe_choice(form.get("exit_trigger_mode"), ALLOWED_TRIGGER_MODES, "close")

    default["touch_tolerance"] = _parse_float(form.get("touch_tolerance"), default=1.736)

    default["reference_lines"] = [

        ref for ref in form.getlist("reference_lines") if ref in ALLOWED_REFERENCE_LINES

    ]

    # ── Güvenlik limitleri ────────────────────────────────────────────────────

    # Trading hours: checkbox işaretli ise ve iki saat de girilmişse birleştirilir, yoksa null yapılır

    if form.get("trading_hours_enabled") == "on":

        t_start = (form.get("trading_hours_start") or "").strip()

        t_end = (form.get("trading_hours_end") or "").strip()

        if t_start and t_end:

            default["trading_hours"] = f"{t_start}-{t_end}"

        else:

            default["trading_hours"] = None

    else:

        default["trading_hours"] = None

    # Max open positions

    raw_max_pos = (form.get("max_open_positions") or "").strip()

    default["max_open_positions"] = int(raw_max_pos) if raw_max_pos.isdigit() else None

    # Max daily loss

    raw_loss = (form.get("max_daily_loss_amount") or "").strip()

    default["max_daily_loss_amount"] = float(raw_loss) if raw_loss else None

    # Max spread (stored in risk config conceptually, also exposed in strategy for UI)

    raw_spread = (form.get("max_spread_points") or "").strip()

    default["max_spread_points"] = int(raw_spread) if raw_spread.isdigit() else None

    return validate_strategy_config("strategy", config)





def _render_page(*, active: str, title: str, content: str, message: str | None = None, error: str | None = None) -> str:

    return render_template_string(

        BASE_TEMPLATE,

        active=active,

        title=title,

        content=content,

        message=message,

        error=error,

    )





def _risk_content(config: dict[str, Any]) -> str:

    default = config.get("default", {})

    timeframes = config.get("timeframes", {})

    high = _first_high_risk_settings(timeframes)

    

    from flask import current_app

    symbols_path = Path(current_app.config["CONFIG_DIR"]) / "symbols.json"

    symbols_data = load_json_file(symbols_path) if symbols_path.exists() else {}

    

    symbol_rows = []

    for symbol in sorted(symbols_data):

        settings = symbols_data[symbol]

        if not isinstance(settings, dict) or not settings.get("enabled", True):

            continue

            

        safe = _field_key(symbol)

        symbol_block = config.get(symbol, {})

        

        # Check if custom overrides are active (explicit keys or legacy _default)

        has_override = any(k in symbol_block for k in ["_default", "30m", "1h", "2h", "3h", "4h", "6h", "1d"])

        

        # Helper to resolve settings values

        def get_val(tf_keys, param, global_default):

            for tf in tf_keys:

                if tf in symbol_block and param in symbol_block[tf]:

                    return symbol_block[tf][param]

            if "_default" in symbol_block and param in symbol_block["_default"]:

                return symbol_block["_default"][param]

            return global_default

            

        # Group 1 values

        g1_stop = get_val(["30m", "1h"], "stop_percent", default.get("stop_percent", 5.0))

        g1_sl_price = get_val(["30m", "1h"], "stop_price_percent", default.get("stop_price_percent", 1.5))

        g1_tp_price = get_val(["30m", "1h"], "take_profit_price_percent", default.get("take_profit_price_percent", 0.5))

        g1_spread = get_val(["30m", "1h"], "max_spread_points", default.get("max_spread_points", 120))

        

        # Group 2 values

        g2_stop = get_val(["2h", "3h", "4h", "6h", "1d"], "stop_percent", high.get("stop_percent", 10.0))

        g2_sl_price = get_val(["2h", "3h", "4h", "6h", "1d"], "stop_price_percent", high.get("stop_price_percent", 1.5))

        g2_tp_price = get_val(["2h", "3h", "4h", "6h", "1d"], "take_profit_price_percent", high.get("take_profit_price_percent", 0.5))

        g2_spread = get_val(["2h", "3h", "4h", "6h", "1d"], "max_spread_points", high.get("max_spread_points", 120))

        

        symbol_rows.append({

            "symbol": symbol,

            "safe": safe,

            "has_override": has_override,

            "g1_stop_percent": g1_stop,

            "g1_stop_price_percent": g1_sl_price,

            "g1_take_profit_price_percent": g1_tp_price,

            "g1_max_spread_points": g1_spread,

            "g2_stop_percent": g2_stop,

            "g2_stop_price_percent": g2_sl_price,

            "g2_take_profit_price_percent": g2_tp_price,

            "g2_max_spread_points": g2_spread,

        })



    return render_template_string(

        """

        <style>

        .symbol-risk-segments {

          margin-top: 12px;

          border-top: 1px dashed var(--border);

          padding-top: 12px;

        }

        .segment-tabs {

          display: inline-flex;

          background: #eef2f7;

          border-radius: 6px;

          padding: 2px;

          margin-bottom: 12px;

        }

        .segment-btn {

          border: 0;

          background: none;

          padding: 6px 12px;

          font-size: 12px;

          font-weight: 700;

          color: var(--muted);

          border-radius: 4px;

          cursor: pointer;

          transition: all 0.15s ease;

        }

        .segment-btn:hover { color: var(--text); }

        .segment-btn.active {

          background: #fff;

          color: var(--accent);

          box-shadow: 0 1px 3px rgba(0,0,0,0.1);

        }

        .segment-pane { margin-bottom: 4px; }

        .segment-pane-title {

          font-size: 11px;

          text-transform: uppercase;

          font-weight: 900;

          color: var(--muted);

          margin-bottom: 8px;

        }

        .symbol-risk-table {

          display: grid;

          grid-template-columns: 1fr;

          gap: 16px;

          margin-top: 16px;

        }

        .symbol-risk-row {

          background: var(--surface);

          border: 1px solid var(--border);

          border-radius: 10px;

          padding: 20px;

          box-shadow: 0 1px 3px rgba(0,0,0,0.05);

        }

        .symbol-risk-header {

          display: flex;

          justify-content: space-between;

          align-items: center;

          margin-bottom: 16px;

        }

        .symbol-risk-name {

          font-size: 16px;

          font-weight: 800;

          color: var(--text);

        }

        .symbol-risk-badge {

          display: inline-block;

          padding: 4px 8px;

          border-radius: 6px;

          font-size: 11.5px;

          font-weight: 800;

          background: #f1f5f9;

          color: #64748b;

        }

        .symbol-risk-badge.active {

          background: #ecfdf5;

          color: #059669;

        }

        </style>



        <form method="post" class="panel-grid">

          <section class="panel" style="grid-column: 1 / -1;">

            <h2>Hacim ve Lot Ayarları</h2>

            <p class="hint">İşlemlere girerken kullanılacak hacim (lot) belirleme yöntemi.</p>

            

            <input type="hidden" name="volume_mode" value="risk_by_price_percent">
            <div class="field">
              <span class="label-wrapper">
                <span>Aktif Risk Modeli</span>
              </span>
              <div style="min-height: 42px; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: #0b0f19; color: var(--text); font-weight: 800; display: flex; align-items: center;">
                SL/TP Fiyat Mesafesine Gore Risk
              </div>
            </div>
          </section>



          <section class="panel">

            <h2>Standart periyotlar</h2>

            <p class="hint">30m ve 1h sinyalleri icin kullanilir.</p>

            {{ number_field("default_stop_percent", "30m ve 1h Stop (%)", default.get("stop_percent", 5))|safe }}

            {{ number_field("default_take_profit_percent", "30m ve 1h Kar Al (%)", default.get("take_profit_percent", 10))|safe }}

            {{ number_field("default_stop_price_percent", "30m ve 1h SL Fiyat Hareketi (%)", default.get("stop_price_percent", 1), "0.01", "100")|safe }}

            {{ number_field("default_take_profit_price_percent", "30m ve 1h TP Fiyat Hareketi (%)", default.get("take_profit_price_percent", 0.3), "0.01", "100")|safe }}

            {{ number_field("default_balance_percent_for_margin", "30m ve 1h SL olursa bakiyenin yuzde kaci risk edilsin", default.get("balance_percent_for_margin", 5))|safe }}
          </section>

          

          <section class="panel">

            <h2>Yuksek periyotlar</h2>

            <p class="hint">2h / 4h / 6h / 1g sinyalleri icin kullanilir.</p>

            {{ number_field("high_stop_percent", "2h / 4h / 6h / 1g Stop (%)", high.get("stop_percent", 10))|safe }}

            {{ number_field("high_take_profit_percent", "2h / 4h / 6h / 1g Kar Al (%)", high.get("take_profit_percent", 20))|safe }}

            {{ number_field("high_stop_price_percent", "2h / 3h / 4h / 6h / 1g SL Fiyat Hareketi (%)", high.get("stop_price_percent", 1), "0.01", "100")|safe }}

            {{ number_field("high_take_profit_price_percent", "2h / 3h / 4h / 6h / 1g TP Fiyat Hareketi (%)", high.get("take_profit_price_percent", 0.6), "0.01", "100")|safe }}

            {{ number_field("high_balance_percent_for_margin", "2h / 3h / 4h / 6h / 1g SL olursa bakiyenin yuzde kaci risk edilsin", high.get("balance_percent_for_margin", 10))|safe }}
          </section>



          <!-- Sembol Bazli Ozel Ayarlar -->

          <section class="panel" style="grid-column: 1 / -1; margin-top: 20px;">

            <h2>Sembol Bazli Ozel Ayarlar</h2>

            <p class="hint">İstediğiniz sembol için genel ayarları ezebilirsiniz.</p>

            

            <input type="text" id="symbolRiskSearch" onkeyup="filterSymbolRisk()" placeholder="Sembol ara..." style="margin-bottom: 16px; max-width: 300px;">

            

            <div class="symbol-risk-table-head" style="display:none;"></div>

            <div class="symbol-risk-table">

              {% for row in symbol_rows %}

                <div class="symbol-risk-row" data-symbol="{{ row.symbol }}">

                  <div class="symbol-risk-header">

                    <span class="symbol-risk-name">{{ row.symbol }}</span>

                    <div>

                      {% if row.has_override %}

                        <span class="symbol-risk-badge active">Ozel</span>

                      {% else %}

                        <span class="symbol-risk-badge">Genel</span>

                      {% endif %}

                    </div>

                  </div>

                  

                  <input type="hidden" name="symbol_override_symbols[]" value="{{ row.symbol }}">

                  

                  <label style="display: flex; align-items: center; gap: 8px; margin-bottom: 12px;">

                    <input type="checkbox" name="symbol_override_enabled_{{ row.safe }}" class="override-enable-toggle" data-safe="{{ row.safe }}" {% if row.has_override %}checked{% endif %} onchange="toggleOverridePanel('{{ row.safe }}')">

                    <span>Ozel ayar kullan</span>

                  </label>

                  

                  <div id="override-panel-{{ row.safe }}" class="symbol-risk-segments" style="{% if not row.has_override %}display: none;{% endif %}">

                    <div class="segment-tabs">

                      <button type="button" class="segment-btn active" id="btn-g1-{{ row.safe }}" onclick="switchRiskSegment('{{ row.safe }}', 'g1')">30m / 1h</button>

                      <button type="button" class="segment-btn" id="btn-g2-{{ row.safe }}" onclick="switchRiskSegment('{{ row.safe }}', 'g2')">2h+</button>

                    </div>

                    

                    <!-- Group 1 Pane -->

                    <div id="pane-g1-{{ row.safe }}" class="segment-pane">

                      <div class="segment-pane-title">30m / 1h Ayarlari</div>

                      <div class="override-grid">

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">Stop (%)</label>

                          <input type="number" step="0.01" name="symbol_standard_stop_percent_{{ row.safe }}" value="{{ row.g1_stop_percent }}">

                        </div>

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">SL fiyat (%)</label>

                          <input type="number" step="0.01" name="symbol_standard_stop_price_percent_{{ row.safe }}" value="{{ row.g1_stop_price_percent }}">

                        </div>

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">TP fiyat (%)</label>

                          <input type="number" step="0.01" name="symbol_standard_take_profit_price_percent_{{ row.safe }}" value="{{ row.g1_take_profit_price_percent }}">

                        </div>

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">Max spread</label>

                          <input type="number" step="1" name="symbol_standard_max_spread_points_{{ row.safe }}" value="{{ row.g1_max_spread_points }}">

                        </div>

                      </div>

                    </div>

                    

                    <!-- Group 2 Pane -->

                    <div id="pane-g2-{{ row.safe }}" class="segment-pane" style="display: none;">

                      <div class="segment-pane-title">2h+ Ayarlari</div>

                      <div class="override-grid">

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">Stop (%)</label>

                          <input type="number" step="0.01" name="symbol_high_stop_percent_{{ row.safe }}" value="{{ row.g2_stop_percent }}">

                        </div>

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">SL fiyat (%)</label>

                          <input type="number" step="0.01" name="symbol_high_stop_price_percent_{{ row.safe }}" value="{{ row.g2_stop_price_percent }}">

                        </div>

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">TP fiyat (%)</label>

                          <input type="number" step="0.01" name="symbol_high_take_profit_price_percent_{{ row.safe }}" value="{{ row.g2_take_profit_price_percent }}">

                        </div>

                        <div>

                          <label style="font-size: 12px; margin: 4px 0 2px;">Max spread</label>

                          <input type="number" step="1" name="symbol_high_max_spread_points_{{ row.safe }}" value="{{ row.g2_max_spread_points }}">

                        </div>

                      </div>

                    </div>

                    

                  </div>

                </div>

              {% endfor %}

            </div>

          </section>

          

          <button class="primary" type="submit" style="grid-column: 1 / -1;">Risk ayarlarini kaydet</button>

        </form>



        <script>

          function filterSymbolRisk() {

            const input = document.getElementById('symbolRiskSearch');

            const filter = input.value.toUpperCase();

            const rows = document.querySelectorAll('.symbol-risk-row');

            rows.forEach(row => {

              const sym = row.getAttribute('data-symbol') || '';

              if (sym.toUpperCase().indexOf(filter) > -1) {

                row.style.display = "";

              } else {

                row.style.display = "none";

              }

            });

          }



          function toggleOverridePanel(safeSymbol) {

            const toggle = document.querySelector(`input[name="symbol_override_enabled_${safeSymbol}"]`);

            const panel = document.getElementById(`override-panel-${safeSymbol}`);

            if (toggle && panel) {

              panel.style.display = toggle.checked ? 'block' : 'none';

            }

          }



          function switchRiskSegment(safeSymbol, segment) {

            const btnG1 = document.getElementById(`btn-g1-${safeSymbol}`);

            const btnG2 = document.getElementById(`btn-g2-${safeSymbol}`);

            const paneG1 = document.getElementById(`pane-g1-${safeSymbol}`);

            const paneG2 = document.getElementById(`pane-g2-${safeSymbol}`);

            

            if (segment === 'g1') {

              btnG1.classList.add('active');

              btnG2.classList.remove('active');

              paneG1.style.display = 'block';

              paneG2.style.display = 'none';

            } else {

              btnG1.classList.remove('active');

              btnG2.classList.add('active');

              paneG1.style.display = 'none';

              paneG2.style.display = 'block';

            }

          }

        </script>

        """,

        default=default,

        high=high,

        symbol_rows=symbol_rows,

        number_field=_number_field,

        select_field=_select_field,

    )





def _mt5_content(env_values: dict[str, str]) -> str:

    return render_template_string(

        r"""

        <form method="post" class="panel-grid">

          <section class="panel" style="grid-column: 1 / -1;">

            <h2>MetaTrader 5 Hesap Ayarları</h2>

            

            <div class="field">

              <label>MT5 Login (Hesap Numarası)</label>

              <input type="text" name="mt5_login" value="{{ values.get('MT5_LOGIN', '') }}" placeholder="Örn: 108435147" required>

              <p class="hint" style="font-weight: normal; margin-top: 4px;">MetaTrader 5 hesabınızın benzersiz numarasını girin.</p>

            </div>

            

            <div class="field">

              <label>MT5 Şifresi</label>

              <input type="password" name="mt5_password" value="" placeholder="••••••••">

              <p class="hint" style="font-weight: normal; margin-top: 4px;">Mevcut şifreyi korumak için boş bırakın.</p>

            </div>

            

            <div class="field">

              <label>MT5 Sunucusu (Server)</label>

              <input type="text" name="mt5_server" value="{{ values.get('MT5_SERVER', 'MetaQuotes-Demo') }}" placeholder="Örn: MetaQuotes-Demo" required>

              <p class="hint" style="font-weight: normal; margin-top: 4px;">Aracı kurumunuzun veya demo sağlayıcınızın sunucu adını girin.</p>

            </div>

            

            <div class="field">

              <label>MT5 Terminal Yolu (Executable Path)</label>

              <input type="text" name="mt5_terminal_path" value="{{ values.get('MT5_TERMINAL_PATH', '') }}" placeholder="Örn: C:\Program Files\MetaTrader 5\terminal64.exe">

              <p class="hint" style="font-weight: normal; margin-top: 4px;">MT5 terminalinin bilgisayarınızdaki tam yolunu girin. Boş bırakılırsa varsayılan konum aranır.</p>

            </div>

          </section>



          <section class="panel" style="grid-column: 1 / -1;">

            <h2>Telegram Bot Ayarları</h2>

            <p class="hint">İşlem açılınca, kapanınca veya bir hata oluşunca robot bu bot üzerinden size bildirim gönderir. Bildirimleri kapatmak için her iki alanı boş bırakın.</p>



            <div class="field">

              <label>Bot Token</label>

              <input type="text" name="telegram_bot_token" value="{{ values.get('TELEGRAM_BOT_TOKEN', '') }}" placeholder="Örn: 1234567890:AAGbVaRw8w..." autocomplete="off">

              <p class="hint" style="font-weight: normal; margin-top: 4px;">Telegram'da @BotFather ile oluşturduğunuz botun token bilgisi. Boş bırakırsanız bildirimler gönderilmez.</p>

            </div>



            <div class="field">

              <label>Chat ID</label>

              <input type="text" name="telegram_chat_id" value="{{ values.get('TELEGRAM_CHAT_ID', '') }}" placeholder="Örn: 1509240915" autocomplete="off">

              <p class="hint" style="font-weight: normal; margin-top: 4px;">Bildirimlerin gönderileceği Telegram kişi veya grup kimliği. @userinfobot ile öğrenebilirsiniz.</p>

            </div>

          </section>

          

          <button class="primary" type="submit">MT5 ve Telegram ayarlarını kaydet</button>

        </form>

        """,

        values=env_values,

    )





def _symbols_content(symbols: dict[str, Any]) -> str:

    rows = []

    for symbol in sorted(symbols):

        settings = symbols[symbol]

        if not isinstance(settings, dict):

            continue

        safe = _field_key(symbol)

        rows.append(

            {

                "symbol": symbol,

                "safe": safe,

                "enabled": bool(settings.get("enabled", True)),

                "mt5_symbol": settings.get("mt5_symbol", ""),

                "demo_mt5_symbol": settings.get("demo_mt5_symbol", ""),

            }

        )

    return render_template_string(

        """

        <form method="post">

          <div class="toolbar-note">Sembol adlari, canli ve demo MT5 karsiliklari bu ekrandan duzenlenebilir. Yeni sembol ekleyebilir veya listeden sembol silebilirsiniz.</div>

          <div class="panel" style="margin: 18px 0;">
            <h2>Yeni sembol</h2>
            <div style="display: grid; grid-template-columns: minmax(160px, 1fr) minmax(160px, 1fr) minmax(160px, 1fr) auto; gap: 12px; align-items: end;">
              <label class="field">Sembol
                <input id="new-symbol" type="text" placeholder="Orn: GOLD">
              </label>
              <label class="field">Canli MT5 sembolu
                <input id="new-mt5-symbol" type="text" placeholder="Orn: GOLD#">
              </label>
              <label class="field">Demo MT5 sembolu
                <input id="new-demo-mt5-symbol" type="text" placeholder="Orn: GOLD">
              </label>
              <button class="primary" type="button" id="add-symbol-button" style="min-width: 140px;">Sembol ekle</button>
            </div>
          </div>

          <div class="symbol-table">

            <div class="symbol-head">Sembol</div>

            <div class="symbol-head">Aktif</div>

            <div class="symbol-head">Canli MT5 sembolu</div>

            <div class="symbol-head">Demo MT5 sembolu</div>

            <div class="symbol-head">Sil</div>

            {% for row in rows %}

              <div class="symbol-name" data-symbol-row="{{ row.safe }}">
                {{ row.symbol }}
                <input type="hidden" name="symbols[]" value="{{ row.symbol }}">
              </div>

              <label class="switch" data-symbol-row="{{ row.safe }}"><input type="checkbox" name="enabled_{{ row.safe }}" {% if row.enabled %}checked{% endif %}><span>Islem acilsin</span></label>

              <input data-symbol-row="{{ row.safe }}" name="mt5_symbol_{{ row.safe }}" value="{{ row.mt5_symbol }}" placeholder="Orn: GOLD#">

              <input data-symbol-row="{{ row.safe }}" name="demo_mt5_symbol_{{ row.safe }}" value="{{ row.demo_mt5_symbol }}" placeholder="Orn: GOLD">

              <button data-symbol-row="{{ row.safe }}" class="symbol-delete" type="button">Sil</button>

            {% endfor %}

          </div>

          <button class="primary" type="submit">Sembol ayarlarini kaydet</button>

          <script>
            (function () {
              function fieldKey(symbol) {
                return symbol.replace(/[^0-9A-Za-z]/g, "_");
              }

              function hasSymbol(symbol) {
                return Array.from(document.querySelectorAll('input[name="symbols[]"]'))
                  .some(function (input) { return input.value.toUpperCase() === symbol.toUpperCase(); });
              }

              function removeSymbolRow(safe) {
                document.querySelectorAll('[data-symbol-row="' + safe + '"]').forEach(function (el) {
                  el.remove();
                });
              }

              function addRow(symbol, mt5Symbol, demoMt5Symbol) {
                var safe = fieldKey(symbol);
                var table = document.querySelector(".symbol-table");

                var nameCell = document.createElement("div");
                nameCell.className = "symbol-name";
                nameCell.dataset.symbolRow = safe;
                nameCell.appendChild(document.createTextNode(symbol));
                var hidden = document.createElement("input");
                hidden.type = "hidden";
                hidden.name = "symbols[]";
                hidden.value = symbol;
                nameCell.appendChild(hidden);

                var activeLabel = document.createElement("label");
                activeLabel.className = "switch";
                activeLabel.dataset.symbolRow = safe;
                var checkbox = document.createElement("input");
                checkbox.type = "checkbox";
                checkbox.name = "enabled_" + safe;
                checkbox.checked = true;
                var span = document.createElement("span");
                span.textContent = "Islem acilsin";
                activeLabel.appendChild(checkbox);
                activeLabel.appendChild(span);

                var mt5Input = document.createElement("input");
                mt5Input.dataset.symbolRow = safe;
                mt5Input.name = "mt5_symbol_" + safe;
                mt5Input.value = mt5Symbol;
                mt5Input.placeholder = "Orn: GOLD#";

                var demoInput = document.createElement("input");
                demoInput.dataset.symbolRow = safe;
                demoInput.name = "demo_mt5_symbol_" + safe;
                demoInput.value = demoMt5Symbol;
                demoInput.placeholder = "Orn: GOLD";

                var deleteButton = document.createElement("button");
                deleteButton.dataset.symbolRow = safe;
                deleteButton.className = "symbol-delete";
                deleteButton.type = "button";
                deleteButton.textContent = "Sil";

                table.appendChild(nameCell);
                table.appendChild(activeLabel);
                table.appendChild(mt5Input);
                table.appendChild(demoInput);
                table.appendChild(deleteButton);
              }

              document.getElementById("add-symbol-button").addEventListener("click", function () {
                var symbolInput = document.getElementById("new-symbol");
                var mt5Input = document.getElementById("new-mt5-symbol");
                var demoInput = document.getElementById("new-demo-mt5-symbol");
                var symbol = symbolInput.value.trim().toUpperCase();
                if (!symbol || hasSymbol(symbol)) {
                  return;
                }
                addRow(symbol, mt5Input.value.trim(), demoInput.value.trim());
                symbolInput.value = "";
                mt5Input.value = "";
                demoInput.value = "";
              });

              document.querySelector(".symbol-table").addEventListener("click", function (event) {
                if (event.target.classList.contains("symbol-delete")) {
                  removeSymbolRow(event.target.dataset.symbolRow);
                }
              });
            })();
          </script>

        </form>

        """,

        rows=rows,

    )





def _strategy_content(config: dict[str, Any]) -> str:

    default = config.get("default", {})

    enabled = set(default.get("enabled_timeframes", []))

    references = set(default.get("reference_lines", []))

    

    trading_hours = default.get("trading_hours") or ""

    trading_hours_start = ""

    trading_hours_end = ""

    if trading_hours and "-" in trading_hours:

        parts = trading_hours.split("-")

        if len(parts) == 2:

            trading_hours_start = parts[0].strip()

            trading_hours_end = parts[1].strip()



    return render_template_string(

        """

        <form method="post" class="panel-grid">

          <section class="panel">

            <h2>Periyotlar</h2>

            <p class="hint">Kapali periyottan gelen sinyal isleme alinmaz.</p>

            <div class="check-grid">

              {% for timeframe in timeframes %}

                <label><input type="checkbox" name="enabled_timeframes" value="{{ timeframe }}" {% if timeframe in enabled %}checked{% endif %}> {{ timeframe }}</label>

              {% endfor %}

            </div>

          </section>

          <section class="panel">

            <h2>Yon</h2>

            <label><input type="checkbox" name="allow_long" {% if default.get("allow_long", True) %}checked{% endif %}> Long islemler acik</label>

            <label><input type="checkbox" name="allow_short" {% if default.get("allow_short", True) %}checked{% endif %}> Short islemler acik</label>

          </section>

          <section class="panel">

            <h2>Bildirimler</h2>

            <label><input type="checkbox" name="telegram_notify_blocked" {% if default.get("telegram_notify_blocked", True) %}checked{% endif %}> Engellenen sinyal bildirimlerini Telegram'a gönder</label>

          </section>

          <section class="panel">

            <h2>Sinyal modu</h2>

            {{ select_field("trigger_mode", "Sinyal modu", default.get("entry_trigger_mode", "touch"), trigger_modes, tooltip="Sinyal Modu: Giriş (yeni işlem açma) ve Çıkış (mevcut işlemi kapatma) kararlarının çalışma şeklini belirler. Temas: Çizgiler temas ettiğinde anında işlem yapar; Kapanış: Mum kapandığında işlem yapar; Kesişim + Kapanış Yüzdesi: Kesişim sonrasındaki mum kapanışında yüzde oranına bakarak işlem yapar.")|safe }}

            {{ number_field("touch_tolerance", "Temas toleransi", default.get("touch_tolerance", 1.736), step="0.001", tooltip="Temas Toleransi: Yesil CCI cizgisinin referans cizgisine ne kadar yaklasirsa temas sayilacagini belirler (sadece 'touch' modunda gecerlidir).")|safe }}

            <p class="hint">Kesisim + Yuzde Kapanis yuzde esigi TradingView indikator ayarindan degistirilir.</p>

          </section>

          <section class="panel">

            <h2>Referans cizgileri</h2>

            <p class="hint">Yesil CCI cizgisi bu cizgilere temas ederse sinyal sayilir.</p>

            {% for key, label in reference_lines.items() %}

              <label><input type="checkbox" name="reference_lines" value="{{ key }}" {% if key in references %}checked{% endif %}> {{ label }}</label>

            {% endfor %}

          </section>

          <section class="panel">

            <h2>Guvenlik limitleri</h2>

            <p class="hint">Asagidaki limitler null birakildigi surece devre disıdir. 0 girmek 0 olarak alınır; devre disi bırakmak için alanı boş bırakın.</p>

            <label style="display: flex; align-items: center; gap: 8px; margin-bottom: 16px;">

              <input type="checkbox" name="trading_hours_enabled" style="width: auto; min-height: auto;" {% if trading_hours %}checked{% endif %}>

              <span>Islem saat limitini aktif et</span>

            </label>

            <label class="field" id="field-trading_hours_start">

              <span class="label-wrapper">Islem baslangic saati (HH:MM)</span>

              <input type="text" name="trading_hours_start" value="{{ trading_hours_start }}" placeholder="09:00">

            </label>

            <label class="field" id="field-trading_hours_end">

              <span class="label-wrapper">Islem bitis saati (HH:MM)</span>

              <input type="text" name="trading_hours_end" value="{{ trading_hours_end }}" placeholder="18:00">

            </label>

            {{ optional_number_field("max_open_positions", "Maksimum acik pozisyon sayisi", default.get("max_open_positions", ""), step="1", max_val="100", tooltip="Tum sembollerdeki toplam acik pozisyon bu sayiya ulasinca yeni islem acilmaz. Bos birakın = devre disi.")|safe }}

            {{ optional_number_field("max_daily_loss_amount", "Maksimum gunluk zarar (USD)", default.get("max_daily_loss_amount", ""), step="1", max_val="", tooltip="O gunun kapanan islemlerinden olusan zarar bu miktara ulasinca yeni islem acilmaz. Bos birakın = devre disi.")|safe }}

            {{ optional_number_field("max_spread_points", "Maksimum spread (puan)", default.get("max_spread_points", ""), step="1", max_val="", tooltip="Anlik spread bu noktayi asarsa islem acilmaz. Risk config'deki deger kullanılır. Bos birakın = devre disi.")|safe }}

          </section>

          <button class="primary" type="submit">Strateji ayarlarini kaydet</button>

        </form>

        """,

        default=default,

        enabled=enabled,

        references=references,

        trading_hours=trading_hours,

        trading_hours_start=trading_hours_start,

        trading_hours_end=trading_hours_end,

        timeframes=ALLOWED_TIMEFRAMES,

        trigger_modes=ALLOWED_TRIGGER_MODES,

        reference_lines=ALLOWED_REFERENCE_LINES,

        number_field=_number_field,

        optional_number_field=_optional_number_field,

        select_field=_select_field,

    )





def _number_field(name: str, label: str, value: Any, step: str = "0.01", max_val: str = "100", tooltip: str | None = None) -> str:

    return render_template_string(

        """

        <label class="field" id="field-{{ name }}">

          <span class="label-wrapper">

            <span>{{ label }}</span>

            {% if tooltip %}

              <span class="tooltip-icon" data-tooltip="{{ tooltip }}">i</span>

            {% endif %}

          </span>

          <input type="number" min="0" {% if max_val %}max="{{ max_val }}"{% endif %} step="{{ step }}" name="{{ name }}" value="{{ value }}">

        </label>

        """,

        name=name,

        label=label,

        value=value,

        step=step,

        max_val=max_val,

        tooltip=tooltip,

    )



def _optional_number_field(

    name: str, label: str, value: Any, step: str = "1", max_val: str = "", tooltip: str | None = None

) -> str:

    """Like _number_field but value may be None/empty — renders blank to mean 'disabled'."""

    display_value = "" if (value is None or value == "") else value

    return render_template_string(

        """

        <label class="field" id="field-{{ name }}">

          <span class="label-wrapper">

            <span>{{ label }}</span>

            {% if tooltip %}

              <span class="tooltip-icon" data-tooltip="{{ tooltip }}">i</span>

            {% endif %}

          </span>

          <input type="number" min="0" {% if max_val %}max="{{ max_val }}"{% endif %} step="{{ step }}" name="{{ name }}" value="{{ display_value }}" placeholder="devre disi">

        </label>

        """,

        name=name,

        label=label,

        display_value=display_value,

        step=step,

        max_val=max_val,

        tooltip=tooltip,

    )





def _select_field(name: str, label: str, value: Any, choices: tuple[str, ...], tooltip: str | None = None) -> str:

    choice_labels = {

        "touch": "Temas (Touch)",

        "close": "Kapanis (Close)",

        "cross_close_percent": "Kesisim + Yuzde Kapanis",

        "balance_margin_percent": "Bakiye Yuzdesi (Margin %)",

        "fixed_lot": "Sabit Lot (Fixed Lot)",

        "risk_by_price_percent": "Fiyat Yüzdesine Göre Risk (Price %)",

        "risk_by_stop_distance": "Stop Puanına Göre Risk (Points)"

    }

    return render_template_string(

        """

        <label class="field" id="field-{{ name }}">

          <span class="label-wrapper">

            <span>{{ label }}</span>

            {% if tooltip %}

              <span class="tooltip-icon" data-tooltip="{{ tooltip }}">i</span>

            {% endif %}

          </span>

          <select name="{{ name }}">

            {% for choice in choices %}

              <option value="{{ choice }}" {% if choice == value %}selected{% endif %}>

                {{ choice_labels.get(choice, choice) }}

              </option>

            {% endfor %}

          </select>

        </label>

        """,

        name=name,

        label=label,

        value=value,

        choices=choices,

        tooltip=tooltip,

        choice_labels=choice_labels,

    )





def _first_high_risk_settings(timeframes: dict[str, Any]) -> dict[str, Any]:

    for timeframe in HIGH_RISK_TIMEFRAMES:

        settings = timeframes.get(timeframe)

        if isinstance(settings, dict) and settings:

            return settings

    return {

        "stop_percent": 10,

        "take_profit_percent": 20,

        "stop_distance_points": 200,

        "take_profit_r_multiple": 2,

        "stop_price_percent": 1,

        "take_profit_price_percent": 0.6,

        "balance_percent_for_margin": 10,

    }





def _validate_risk_block(

    result: ResultStatus,

    label: str,

    settings: dict[str, Any],

    *,

    require_exit_mode: bool,

) -> None:



    if "volume_mode" in settings and settings["volume_mode"] not in ALLOWED_VOLUME_MODES:

        result.set_status(False)

        result.add_message(f"{label}.volume_mode desteklenmiyor.")



    _validate_positive_percent(result, settings, label, "balance_percent_for_margin", required=require_exit_mode)

    _validate_positive_number(result, settings, label, "fixed_lot", required=require_exit_mode)

    _validate_positive_number(result, settings, label, "stop_distance_points", required=require_exit_mode)

    _validate_positive_number(result, settings, label, "take_profit_r_multiple", required=require_exit_mode)

    _validate_positive_percent(result, settings, label, "stop_price_percent", required=require_exit_mode)

    _validate_positive_percent(result, settings, label, "take_profit_price_percent", required=require_exit_mode)

    stop = _validate_positive_percent(result, settings, label, "stop_percent", required=True)

    take = _validate_positive_percent(result, settings, label, "take_profit_percent", required=True)

    if stop is not None and take is not None and take <= stop:

        result.set_status(False)

        result.add_message(f"{label}.take_profit_percent (Kar Al) değeri stop_percent (Stop) değerinden büyük olmalıdır.")





def _ensure_object(config: dict[str, Any] | None, label: str) -> ResultStatus:

    if not isinstance(config, dict):

        return ResultStatus(False, f"{label} bir nesne (object) olmalıdır.")

    return ResultStatus(True)





def _validate_positive_percent(

    result: ResultStatus,

    settings: dict[str, Any],

    label: str,

    key: str,

    *,

    required: bool,

) -> float | None:

    value = _validate_positive_number(result, settings, label, key, required=required)

    if value is not None and value > 100:

        result.set_status(False)

        result.add_message(f"{label}.{key} en fazla 100 olabilir.")

    return value





def _validate_positive_number(

    result: ResultStatus,

    settings: dict[str, Any],

    label: str,

    key: str,

    *,

    required: bool,

) -> float | None:

    if key not in settings:

        if required:

            result.set_status(False)

            result.add_message(f"{label}.{key} alanı zorunludur.")

        return None

    try:

        value = float(settings[key])

    except (TypeError, ValueError):

        result.set_status(False)

        result.add_message(f"{label}.{key} alanı sayısal bir değer olmalıdır.")

        return None

    if value <= 0:

        result.set_status(False)

        result.add_message(f"{label}.{key} sıfırdan büyük olmalıdır.")

    return value





def _validate_non_negative_number(

    result: ResultStatus,

    settings: dict[str, Any],

    label: str,

    key: str,

    *,

    required: bool,

) -> float | None:

    if key not in settings:

        if required:

            result.set_status(False)

            result.add_message(f"{label}.{key} alanı zorunludur.")

        return None

    try:

        value = float(settings[key])

    except (TypeError, ValueError):

        result.set_status(False)

        result.add_message(f"{label}.{key} alanı sayısal bir değer olmalıdır.")

        return None

    if value < 0:

        result.set_status(False)

        result.add_message(f"{label}.{key} sıfır veya sıfırdan büyük olmalıdır.")

    return value





def _parse_percent(value: Any, label: str) -> ResultStatus:

    try:

        parsed = float(value)

    except (TypeError, ValueError):

        return ResultStatus(False, f"{label} sayi olmali.")

    if parsed <= 0 or parsed > 100:

        return ResultStatus(False, f"{label} 0 ile 100 arasinda olmali.")

    return ResultStatus(True, str(parsed))





def _parse_float(value: Any, default: float) -> float:

    try:

        return float(value)

    except (TypeError, ValueError):

        return default



def _parse_int(value: Any, default: int) -> int:

    try:

        return int(float(value))

    except (TypeError, ValueError):

        return default





def _safe_choice(value: Any, choices: tuple[str, ...], default: str) -> str:

    return str(value) if value in choices else default





def _field_key(symbol: str) -> str:

    return "".join(ch if ch.isalnum() else "_" for ch in symbol)





def _status_content(
    status: dict[str, Any],
    dry_run: bool,
    locks: dict[str, Any] = None,
    *,
    read_only: bool = False,
) -> str:

    started = status.get("server_started_at")

    last_at = status.get("last_signal_at")

    last_symbol = status.get("last_signal_symbol")

    last_mt5 = status.get("last_signal_mt5_symbol")

    last_tf = status.get("last_signal_timeframe")

    last_side = status.get("last_signal_side")

    last_status = status.get("last_signal_status")

    signals = status.get("signals_today", 0)

    orders = status.get("orders_today", 0)

    blocked = status.get("blocked_today", 0)

    dry_runs = status.get("dry_runs_today", 0)

    daily_pnl = status.get("daily_pnl", None)

    realized_pnl = status.get("realized_pnl", None)

    floating_pnl = status.get("floating_pnl", None)



    def _fmt_pnl(val):

        if val is None:

            return "—", "var(--muted)"

        sign = "+" if val >= 0 else ""

        return f"{sign}{val:.2f} $", ("var(--success)" if val >= 0 else "var(--danger)")



    pnl_text,      pnl_color      = _fmt_pnl(daily_pnl)

    realized_text, realized_color = _fmt_pnl(realized_pnl)

    floating_text, floating_color = _fmt_pnl(floating_pnl)

    recent_signals_raw = status.get("recent_signals", [])



    formatted_signals = []

    for sig in recent_signals_raw:

        time_str = sig.get("at", "").replace("T", " ")[:19] if sig.get("at") else ""

        sym = f"{sig.get('symbol')} / {sig.get('mt5_symbol')}"

        side = sig.get("side", "")

        tf = sig.get("timeframe", "")

        res = STATUS_LABELS.get(sig.get("status", ""), sig.get("status", ""))

        is_dry = sig.get("is_dry_run")

        if is_dry is None:

            is_dry = (sig.get("status") == "dry_run")

        mode_str = "Test" if is_dry else "Canli"

        formatted_signals.append({"time": time_str, "symbol": sym, "side": side, "tf": tf, "result": res, "mode": mode_str})



    if started:

        server_class = "status-ok"

        server_text = f"Aktif — {started}"

    else:

        server_class = "status-unknown"

        server_text = "Bilgi yok"



    if dry_run is True:

        mode_text = "Test modu (DRY-RUN)"

        mode_class = "status-warn"

    elif dry_run is False:

        mode_text = "Canli islem"

        mode_class = "status-ok"

    else:

        mode_text = "Bilgi yok"

        mode_class = "status-unknown"



    if last_at:

        signal_text = f"{last_symbol} / {last_mt5} — {last_side} — {last_tf}"

        signal_time = last_at

        signal_result = STATUS_LABELS.get(last_status or "", last_status or "")

    else:

        signal_text = "Henuz sinyal gelmedi"

        signal_time = ""

        signal_result = ""



    return render_template_string(

        """

        <div id="status-content-container">

        <div class="intro" style="margin-bottom: 16px; border-color: #7c5c16; color: #fbbf24;">
          <strong>DEMO VERİSİ</strong> · Ekrandaki durum ve sinyal kayıtları sunum amaçlı örnek verilerdir; canlı işlem kaydı değildir.
        </div>

        <div class="status-grid">

          <section class="status-card">

            <h2>Sunucu</h2>

            <div class="status-indicator {{ server_class }}">{{ server_text }}</div>

          </section>

          <section class="status-card">

            <h2>Islem Modu</h2>

            <div class="status-indicator {{ mode_class }}">{{ mode_text }}</div>

            {% if not read_only %}<form action="{{ url_for('toggle_dry_run') }}" method="post" style="margin-top: 10px;">

              {% if dry_run %}

              <button class="primary" type="submit" style="background: var(--danger); color: #fff; border: none;">Canli Moda Gec</button>

              {% else %}

              <button class="primary" type="submit" style="background: #f59e0b; color: #fff; border: none;">Test Moduna Don</button>

              {% endif %}

            </form>{% endif %}

          </section>

          <section class="status-card">

            <h2>Gunluk Kilitler</h2>

            <p class="hint" style="margin-top: 10px;">Bugunku kilitlenen sembolleri (kar alma sonrasi) tekrar isleme acabilirsiniz.</p>

            

            {% if locks %}

              <div class="locks-list" style="margin-top: 15px; display: flex; flex-direction: column; gap: 8px;">

                {% for lock_key, lock_info in locks.items() %}

                  <div class="lock-item" style="display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: rgba(255, 255, 255, 0.05); border: 1px dashed var(--border); border-radius: 6px;">

                    <div>

                      <span class="lock-name" style="font-weight: bold; color: var(--text);">{{ lock_key }}</span>

                      <div class="hint" style="font-size: 11px; margin-top: 2px;">

                        Sebep: {{ lock_info.reason }} | Saat: {{ lock_info.locked_at.replace('T', ' ')[:19] }}

                        {% if lock_info.ticket %} | Bilet: #{{ lock_info.ticket }}{% endif %}

                      </div>

                    </div>

                    {% if not read_only %}<form action="{{ url_for('clear_daily_lock') }}" method="post" style="margin: 0;">

                      <input type="hidden" name="key" value="{{ lock_key }}">

                      <button type="submit" style="background: none; border: 1px solid var(--danger); color: var(--danger); padding: 4px 8px; border-radius: 4px; cursor: pointer; font-size: 11px; font-weight: bold; transition: all 0.2s;">Kilidi Kaldir</button>

                    </form>{% endif %}

                  </div>

                {% endfor %}

              </div>

              {% if not read_only %}<form action="{{ url_for('clear_daily_locks') }}" method="post" style="margin-top: 15px; border-top: 1px solid var(--border); padding-top: 10px;">

                <button class="primary" type="submit" style="background: var(--danger); border: none; font-size: 12px; padding: 6px 12px; width: 100%;">Tüm Kilitleri Temizle</button>

              </form>{% endif %}

            {% else %}

              <div class="hint" style="margin-top: 15px; text-align: center; padding: 10px; background: rgba(255, 255, 255, 0.02); border-radius: 6px;">Aktif günlük kilit bulunmuyor.</div>

            {% endif %}

          </section>

          <section class="status-card">

            <h2>Son Sinyal</h2>

            <div class="status-indicator">{{ signal_text }}</div>

            {% if signal_time %}<div class="hint">{{ signal_time }}</div>{% endif %}

            {% if signal_result %}<div class="hint">Sonuc: {{ signal_result }}</div>{% endif %}

          </section>

          <section class="status-card">

            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px;">

              <h2 style="margin: 0;">Bugunun Ozeti</h2>

              {% if not read_only %}<form action="{{ url_for('reset_today_stats') }}" method="post" onsubmit="return confirm('Bugunun ozetini (sinyaller, islemler ve gerceklesen K/Z) sifirlamak istediğinizden emin misiniz?');" style="margin: 0;">

                <button type="submit" style="background: none; border: 1px solid var(--danger); color: var(--danger); padding: 4px 8px; border-radius: 4px; cursor: pointer; font-size: 12px; font-weight: bold;">Sifirla</button>

              </form>{% endif %}

            </div>

            <div class="counter-grid">

              <div class="counter"><span class="counter-value">{{ signals }}</span><span class="counter-label">Sinyal</span></div>

              <div class="counter"><span class="counter-value">{{ orders }}</span><span class="counter-label">Islem</span></div>

              <div class="counter"><span class="counter-value">{{ blocked }}</span><span class="counter-label">Engellenen</span></div>

              <div class="counter"><span class="counter-value">{{ dry_runs }}</span><span class="counter-label">Test</span></div>

            </div>

          </section>

        </div>



        {% if recent_signals %}

        <section class="status-card" style="margin-top: 16px;">

          <h2>Sinyal Gecmisi (Son 10)</h2>

          <div style="overflow-x: auto;">

            <table style="width: 100%; border-collapse: collapse; text-align: left; font-size: 14px;">

              <thead>

                <tr style="border-bottom: 2px solid var(--border); color: var(--muted);">

                  <th style="padding: 8px;">Zaman</th>

                  <th style="padding: 8px;">Sembol</th>

                  <th style="padding: 8px;">Yon</th>

                  <th style="padding: 8px;">Periyot</th>

                  <th style="padding: 8px;">Mod</th>

                  <th style="padding: 8px;">Sonuc</th>

                </tr>

              </thead>

              <tbody>

                {% for sig in recent_signals %}

                <tr style="border-bottom: 1px solid var(--border);">

                  <td style="padding: 8px; white-space: nowrap;">{{ sig.time }}</td>

                  <td style="padding: 8px; font-weight: bold;">{{ sig.symbol }}</td>

                  <td style="padding: 8px;">

                    {% if sig.side == 'LONG' %}

                      <span style="color: var(--success); font-weight: bold;">LONG</span>

                    {% else %}

                      <span style="color: var(--danger); font-weight: bold;">SHORT</span>

                    {% endif %}

                  </td>

                  <td style="padding: 8px;">{{ sig.tf }}</td>

                  <td style="padding: 8px;">

                    {% if sig.mode == 'Test' %}

                      <span style="color: #d97706; font-weight: bold;">Test</span>

                    {% else %}

                      <span style="color: var(--danger); font-weight: bold;">Canli</span>

                    {% endif %}

                  </td>

                  <td style="padding: 8px;">{{ sig.result }}</td>

                </tr>

                {% endfor %}

              </tbody>

            </table>

          </div>

        </section>

        {% endif %}

        </div>

        """,

        server_class=server_class,

        server_text=server_text,

        mode_class=mode_class,

        mode_text=mode_text,

        signal_text=signal_text,

        signal_time=signal_time,

        signal_result=signal_result,

        signals=signals,

        orders=orders,

        blocked=blocked,

        dry_runs=dry_runs,
        read_only=read_only,

        pnl_text=pnl_text,

        pnl_color=pnl_color,

        realized_text=realized_text,

        realized_color=realized_color,

        floating_text=floating_text,

        floating_color=floating_color,

        dry_run=dry_run,

        recent_signals=formatted_signals,

        locks=locks,

    )





def _read_last_lines(file_path: Path, max_lines: int = 200) -> str:

    if not file_path.exists():

        return "Log dosyasi henuz olusturulmadi."

    try:

        with file_path.open("r", encoding="utf-8", errors="replace") as f:

            lines = f.readlines()

            return "".join(lines[-max_lines:])

    except Exception as exc:

        return f"Log dosyasi okunurken hata olustu: {exc}"





def _logs_content(log_content: str, limit: int, file_path_str: str) -> str:

    return render_template_string(

        """

        <div class="intro" style="margin-bottom: 16px; border-color: #7c5c16; color: #fbbf24;">
          <strong>DEMO VERİSİ</strong> · Bu log kayıtları sunum amaçlı örnektir; canlı bağlantıdan üretilmemiştir.
        </div>

        <div class="intro">

          <strong>Log Dosyası Yolu:</strong> <code>{{ file_path_str }}</code>

        </div>

        

        <div class="panel" style="margin-top: 16px;">

          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; gap: 12px; flex-wrap: wrap;">

            <div style="display: flex; align-items: center; gap: 8px;">

              <label style="margin: 0; font-weight: bold; white-space: nowrap;">Satır Limiti:</label>

              <select id="log-limit" style="width: 100px; min-height: 32px; padding: 4px;" onchange="updateLogs()">

                <option value="100" {% if limit == 100 %}selected{% endif %}>100</option>

                <option value="200" {% if limit == 200 %}selected{% endif %}>200</option>

                <option value="500" {% if limit == 500 %}selected{% endif %}>500</option>

                <option value="1000" {% if limit == 1000 %}selected{% endif %}>1000</option>

              </select>

            </div>

            

            <div style="display: flex; align-items: center; gap: 12px; flex-grow: 1; justify-content: flex-end;">

              <input type="text" id="log-search" placeholder="Loglarda ara..." style="max-width: 250px; min-height: 32px; padding: 4px 8px; margin: 0;" oninput="filterLogs()">

              <label style="margin: 0; font-weight: bold; display: flex; align-items: center; cursor: pointer;">

                <input type="checkbox" id="log-auto-refresh" checked style="margin-right: 4px;"> Otomatik Yenile (5s)

              </label>

              <button class="primary" style="margin: 0; padding: 6px 12px; min-width: auto;" onclick="updateLogs()">Yenile</button>

            </div>

          </div>

          

          <div id="log-terminal-container" style="background: #111b27; border: 1px solid #1a293b; border-radius: 8px; padding: 12px; box-shadow: inset 0 2px 8px rgba(0,0,0,0.8);">

            <div id="log-terminal" style="font-family: 'Courier New', Courier, monospace; font-size: 13px; line-height: 1.5; color: #e2e8f0; height: 500px; overflow-y: auto; white-space: pre-wrap; word-break: break-all;"></div>

          </div>

        </div>



        <textarea id="raw-log-data" style="display:none;">{{ log_content }}</textarea>



        <script>

          let currentLogText = document.getElementById("raw-log-data").value;

          

          function escapeHtml(text) {

            return text

              .replace(/&/g, "&amp;")

              .replace(/</g, "&lt;")

              .replace(/>/g, "&gt;")

              .replace(/"/g, "&quot;")

              .replace(/'/g, "&#039;");

          }

          

          function renderColoredLogs(text, filterTerm = "") {

            const terminal = document.getElementById("log-terminal");

            if (!terminal) return;

            

            const lines = text.split('\\n');

            let html = "";

            let matchedLinesCount = 0;

            

            const searchLower = filterTerm.toLowerCase();

            

            for (let i = 0; i < lines.length; i++) {

              const line = lines[i];

              if (!line && i === lines.length - 1) continue;

              

              if (searchLower && !line.toLowerCase().includes(searchLower)) {

                continue;

              }

              

              matchedLinesCount++;

              

              let cssClass = "log-line-normal";

              if (line.includes("[INFO]")) {

                cssClass = "log-line-info";

              } else if (line.includes("[WARNING]")) {

                cssClass = "log-line-warn";

              } else if (line.includes("[ERROR]") || line.includes("[CRITICAL]")) {

                cssClass = "log-line-error";

              }

              

              html += `<div class="${cssClass}" style="margin-bottom: 2px;">${escapeHtml(line)}</div>`;

            }

            

            if (matchedLinesCount === 0) {

              html = '<div style="color: #94a3b8; font-style: italic; text-align: center; padding-top: 20px;">Eşleşen log kaydı bulunamadı.</div>';

            }

            

            const isAtBottom = terminal.scrollHeight - terminal.clientHeight - terminal.scrollTop < 40;

            terminal.innerHTML = html;

            if (isAtBottom || filterTerm === "") {

              terminal.scrollTop = terminal.scrollHeight;

            }

          }

          

          function filterLogs() {

            const filterTerm = document.getElementById("log-search").value;

            renderColoredLogs(currentLogText, filterTerm);

          }

          

          function updateLogs() {

            const limit = document.getElementById("log-limit").value;

            const url = "{{ url_for('api_logs_text') }}?limit=" + limit;

            

            fetch(url)

              .then(r => r.text())

              .then(text => {

                currentLogText = text;

                filterLogs();

              })

              .catch(err => console.error("Log fetch failed:", err));

          }

          

          // Initial render

          renderColoredLogs(currentLogText);

          

          // Autorefresh interval

          setInterval(function() {

            const autoRefresh = document.getElementById("log-auto-refresh");

            if (autoRefresh && autoRefresh.checked) {

              updateLogs();

            }

          }, 5000);

        </script>

        

        <style>

          .log-line-info { color: #86efac; }

          .log-line-warn { color: #fde047; }

          .log-line-error { color: #fca5a5; }

          .log-line-normal { color: #e2e8f0; }

          

          #log-terminal::-webkit-scrollbar {

            width: 8px;

          }

          #log-terminal::-webkit-scrollbar-track {

            background: #0f172a;

            border-radius: 4px;

          }

          #log-terminal::-webkit-scrollbar-thumb {

            background: #334155;

            border-radius: 4px;

          }

          #log-terminal::-webkit-scrollbar-thumb:hover {

            background: #475569;

          }

        </style>

        """,

        log_content=log_content,

        limit=limit,

        file_path_str=file_path_str,

    )





def is_port_in_use(host: str, port: int) -> bool:

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:

        try:

            s.bind((host, port))

            return False

        except OSError:

            return True





def main() -> None:

    parser = argparse.ArgumentParser(description="Run the local MT5 bridge admin panel.")

    parser.add_argument("--host", default=os.getenv("BRIDGE_ADMIN_HOST", "127.0.0.1"))

    parser.add_argument("--port", type=int, default=int(os.getenv("BRIDGE_ADMIN_PORT", "8000")))

    parser.add_argument(

        "--config-dir",

        default=os.getenv("BRIDGE_ADMIN_CONFIG_DIR", "config"),

        help="Directory containing risk.json, symbols.json and strategy.json.",

    )

    parser.add_argument(

        "--state-dir",

        default=os.getenv("BRIDGE_ADMIN_STATE_DIR", "state"),

        help="Directory containing status.json.",

    )

    parser.add_argument(

        "--log-dir",

        default=os.getenv("BRIDGE_ADMIN_LOG_DIR", "logs"),

        help="Directory containing bridge.log.",

    )

    parser.add_argument(

        "--log-file",

        default=os.getenv("BRIDGE_ADMIN_LOG_FILE", "bridge.log"),

        help="Log file name.",

    )

    args = parser.parse_args()



    if is_port_in_use(args.host, args.port):

        print(f"[CRITICAL] Port {args.port} is already in use. The admin panel might already be running. Exiting...", file=sys.stderr)

        sys.exit(1)



    app = create_admin_app(

        config_dir=Path(args.config_dir),

        state_dir=Path(args.state_dir),

        log_dir=Path(args.log_dir),

        log_file=args.log_file,

    )

    app.run(host=args.host, port=args.port)





BASE_TEMPLATE = """
<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ title }} — MT5 Robot Kontrol Paneli</title>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #0b0f19;
      --surface: #131a26;
      --surface-hover: #1b2535;
      --text: #f1f5f9;
      --muted: #94a3b8;
      --border: rgba(255, 255, 255, 0.08);
      --border-focus: #1769e0;
      --accent: #1769e0;
      --accent-hover: #1557c0;
      --danger: #ef4444;
      --success: #10b981;
      --warning-bg: rgba(245, 158, 11, 0.1);
      --warning-border: rgba(245, 158, 11, 0.3);
      --warning-text: #f59e0b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      font-size: 15px;
      line-height: 1.45;
    }
    header {
      background: rgba(19, 26, 38, 0.8);
      backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
      padding: 16px 24px;
      position: sticky;
      top: 0;
      z-index: 10;
      box-shadow: 0 4px 30px rgba(0, 0, 0, 0.3);
    }
    .shell { max-width: 1120px; margin: 0 auto; padding: 24px; }
    .topbar { display: flex; align-items: center; justify-content: space-between; gap: 16px; max-width: 1120px; margin: 0 auto; }
    h1 {
      margin: 0;
      font-size: 20px;
      font-weight: 900;
      background: linear-gradient(135deg, #f1f5f9, #94a3b8);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      display: flex;
      align-items: center;
      gap: 10px;
    }
    h1::before {
      content: '📈';
      -webkit-text-fill-color: initial;
    }
    nav { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    nav a {
      color: var(--muted);
      text-decoration: none;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 16px;
      background: rgba(255, 255, 255, 0.02);
      font-weight: 600;
      font-size: 14px;
      transition: all 0.2s ease;
    }
    nav a:hover {
      color: var(--text);
      background: rgba(255, 255, 255, 0.06);
      border-color: rgba(255, 255, 255, 0.15);
    }
    nav a.active {
      color: #fff;
      border-color: var(--accent);
      background: var(--accent);
      box-shadow: 0 4px 12px rgba(23, 105, 224, 0.3);
    }
    .logout-btn {
      margin-left: 8px;
      background: rgba(239, 68, 68, 0.1) !important;
      color: #fca5a5 !important;
      border-color: rgba(239, 68, 68, 0.2) !important;
    }
    .logout-btn:hover {
      background: rgba(239, 68, 68, 0.2) !important;
      border-color: rgba(239, 68, 68, 0.4) !important;
      color: #fff !important;
    }
    .notice, .error {
      border-radius: 10px;
      padding: 14px 18px;
      margin-bottom: 24px;
      font-weight: 600;
      box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15);
    }
    .notice { background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.3); }
    .error { background: rgba(239, 68, 68, 0.15); color: #fca5a5; border: 1px solid rgba(239, 68, 68, 0.3); }
    .intro {
      background: rgba(23, 105, 224, 0.08);
      border: 1px solid rgba(23, 105, 224, 0.2);
      border-radius: 12px;
      padding: 16px 20px;
      margin-bottom: 24px;
      color: #93c5fd;
      font-weight: 500;
      font-size: 14px;
    }
    .panel-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; }
    .panel, .warning, .toolbar-note {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 24px;
      box-shadow: 0 8px 32px rgba(0, 0, 0, 0.2);
      transition: all 0.2s ease;
    }
    .panel:hover {
      border-color: rgba(255, 255, 255, 0.15);
      box-shadow: 0 12px 40px rgba(0, 0, 0, 0.3);
    }
    .panel h2 { margin: 0 0 10px; font-size: 18px; font-weight: 800; color: #f8fafc; }
    .hint { margin: 0 0 18px; color: var(--muted); font-size: 13.5px; }
    .field { display: grid; gap: 6px; margin: 16px 0; font-weight: 700; }
    .label-wrapper { display: flex; align-items: center; gap: 6px; position: relative; }
    .tooltip-icon {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 16px;
      height: 16px;
      background: rgba(255, 255, 255, 0.15);
      color: #fff;
      border-radius: 50%;
      font-size: 11px;
      font-weight: bold;
      cursor: help;
      position: relative;
    }
    .tooltip-icon::after {
      content: attr(data-tooltip);
      position: absolute;
      bottom: 125%;
      left: 50%;
      transform: translateX(-50%);
      background: #1e293b;
      color: #f1f5f9;
      padding: 8px 12px;
      border-radius: 8px;
      font-size: 12px;
      font-weight: normal;
      width: 250px;
      white-space: normal;
      box-shadow: 0 10px 25px rgba(0,0,0,0.5);
      border: 1px solid rgba(255,255,255,0.1);
      opacity: 0;
      visibility: hidden;
      transition: opacity 0.2s, visibility 0.2s;
      z-index: 100;
    }
    .tooltip-icon:hover::after {
      opacity: 1;
      visibility: visible;
    }
    input, select {
      width: 100%;
      min-height: 44px;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 14px;
      color: var(--text);
      background: #0b0f19;
      font: inherit;
      transition: all 0.2s ease;
      outline: none;
    }
    input:focus, select:focus {
      border-color: var(--accent);
      box-shadow: 0 0 0 3px rgba(23, 105, 224, 0.25);
      background: #05070b;
    }
    select option {
      background: #131a26;
      color: #f1f5f9;
    }
    label { display: block; margin: 12px 0; font-weight: 700; color: #e2e8f0; }
    label input[type="checkbox"] { width: auto; min-height: auto; margin-right: 8px; }
    .warning {
      grid-column: 1 / -1;
      background: var(--warning-bg);
      border-color: var(--warning-border);
      color: var(--warning-text);
      font-weight: 700;
    }
    .primary {
      grid-column: 1 / -1;
      width: fit-content;
      min-width: 220px;
      border: 0;
      border-radius: 10px;
      background: linear-gradient(135deg, #1769e0, #1557c0);
      color: #fff;
      padding: 12px 24px;
      font-weight: 700;
      cursor: pointer;
      transition: all 0.2s ease;
      box-shadow: 0 4px 14px rgba(23, 105, 224, 0.3);
    }
    .primary:hover {
      background: linear-gradient(135deg, #1557c0, #1248a8);
      box-shadow: 0 6px 20px rgba(23, 105, 224, 0.45);
      transform: translateY(-1px);
    }
    .primary:active {
      transform: translateY(1px);
    }
    .symbol-table {
      display: grid;
      grid-template-columns: minmax(100px, .8fr) 110px minmax(150px, 1fr) minmax(150px, 1fr) 76px;
      gap: 12px;
      align-items: center;
      margin: 20px 0;
    }
    .symbol-head {
      color: var(--muted);
      font-size: 12px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.5px;
    }
    .symbol-name {
      font-weight: 700;
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 14px;
      color: #f1f5f9;
    }
    .switch { margin: 0; }
    .symbol-delete {
      min-height: 40px;
      border: 1px solid rgba(239, 68, 68, 0.35);
      border-radius: 8px;
      background: rgba(239, 68, 68, 0.1);
      color: #fca5a5;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
    }
    .symbol-delete:hover { background: rgba(239, 68, 68, 0.18); color: #fff; }
    .check-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px 14px; }
    .status-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; }
    .status-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 20px;
    }
    .status-card h2 { margin: 0 0 12px; font-size: 14px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }
    .status-indicator { font-size: 20px; font-weight: 800; padding: 4px 0; }
    .status-ok { color: var(--success); }
    .status-warn { color: var(--warning-text); }
    .status-unknown { color: var(--muted); }
    .counter-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; text-align: center; }
    .override-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; }
    .counter { background: rgba(0, 0, 0, 0.15); border: 1px solid var(--border); border-radius: 10px; padding: 14px 8px; }
    .counter-value { display: block; font-size: 28px; font-weight: 800; color: var(--accent); }
    .counter-label { display: block; font-size: 11px; color: var(--muted); margin-top: 6px; text-transform: uppercase; letter-spacing: 0.5px; }
    @media (max-width: 760px) {
      .topbar { align-items: flex-start; flex-direction: column; gap: 12px; }
      .panel-grid { grid-template-columns: 1fr; }
      .symbol-table { grid-template-columns: 1fr; gap: 8px; }
      .symbol-head { display: none; }
      .primary { width: 100%; }
      .status-grid { grid-template-columns: 1fr; }
      .counter-grid { grid-template-columns: repeat(2, 1fr); }
      .override-grid { grid-template-columns: repeat(2, 1fr); gap: 10px 8px; }
      .check-grid { grid-template-columns: 1fr; }
      nav { width: 100%; display: flex; flex-wrap: wrap; gap: 6px; }
      nav a { flex: 1 1 calc(50% - 6px); text-align: center; padding: 10px 4px; font-size: 13px; }
    }
  </style>
</head>
<body>
  <header>
    <div class="topbar">
      <h1>MT5 Robot Kontrol Paneli</h1>
      <nav aria-label="Ana menü">
        <a class="{{ 'active' if active == 'status' else '' }}" href="{{ url_for('status_page') }}">Robot Durumu</a>
        <a class="{{ 'active' if active == 'risk' else '' }}" href="{{ url_for('risk_page') }}">Risk Ayarlari</a>
        <a class="{{ 'active' if active == 'symbols' else '' }}" href="{{ url_for('symbols_page') }}">Semboller</a>
        <a class="{{ 'active' if active == 'strategy' else '' }}" href="{{ url_for('strategy_page') }}">Strateji</a>
        <a class="{{ 'active' if active == 'logs' else '' }}" href="{{ url_for('logs_page') }}">Log Kayitlari</a>
        <a class="{{ 'active' if active == 'mt5' else '' }}" href="{{ url_for('mt5_page') }}">MT5 Ayarları</a>
        {% if session.get('logged_in') %}
        <a href="{{ url_for('logout') }}" class="logout-btn">🔒 Güvenli Çıkış</a>
        {% endif %}
      </nav>
    </div>
  </header>
  <main class="shell">
    {% if message %}<div class="notice">{{ message }}</div>{% endif %}
    {% if error %}<div class="error">{{ error }}</div>{% endif %}
    {{ content|safe }}
    {% if active == 'status' %}
    <script>
      setInterval(function() {
        fetch("{{ url_for('api_status_html') }}")
          .then(r => r.text())
          .then(html => {
            const container = document.getElementById("status-content-container");
            if (container) {
              container.outerHTML = html;
            }
          })
          .catch(err => console.error("Auto-refresh failed:", err));
      }, 5000);
    </script>
    {% endif %}
    {% if active == 'risk' %}
    <script>
      document.addEventListener("DOMContentLoaded", function() {
        const volumeModeSelect = document.querySelector('select[name="volume_mode"]');
        const fixedLotField = document.getElementById('field-fixed_lot');
        const defaultMarginField = document.getElementById('field-default_balance_percent_for_margin');
        const highMarginField = document.getElementById('field-high_balance_percent_for_margin');

        if (volumeModeSelect) {
          function toggleVolumeFields() {
            const val = volumeModeSelect.value;
            if (val === 'fixed_lot') {
              if (fixedLotField) fixedLotField.style.display = 'grid';
              if (defaultMarginField) defaultMarginField.style.display = 'none';
              if (highMarginField) highMarginField.style.display = 'none';
            } else {
              if (fixedLotField) fixedLotField.style.display = 'none';
              if (defaultMarginField) defaultMarginField.style.display = 'grid';
              if (highMarginField) highMarginField.style.display = 'grid';
            }
          }
          volumeModeSelect.addEventListener('change', toggleVolumeFields);
          toggleVolumeFields();
        }
      });
    </script>
    {% endif %}
    {% if active == 'strategy' %}
    <script>
      document.addEventListener("DOMContentLoaded", function() {
        const entryModeSelect = document.querySelector('select[name="trigger_mode"]');
        const touchToleranceField = document.getElementById('field-touch_tolerance');

        if (entryModeSelect && touchToleranceField) {
          function toggleTouchTolerance() {
            if (entryModeSelect.value === 'touch' || entryModeSelect.value === 'close') {
              touchToleranceField.style.display = 'grid';
            } else {
              touchToleranceField.style.display = 'none';
            }
          }
          entryModeSelect.addEventListener('change', toggleTouchTolerance);
          toggleTouchTolerance(); // Run on load
        }
      });
    </script>
    {% endif %}
  </main>
</body>
</html>
"""


if __name__ == "__main__":
    main()
