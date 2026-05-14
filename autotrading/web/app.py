from __future__ import annotations

from html import escape
from typing import Any

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from autotrading.runtime.state import RuntimeState


def create_status_app(state: RuntimeState, store: Any | None = None, control: Any | None = None) -> FastAPI:
    app = FastAPI(title="AutoTrading SimNow Status")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        stored = store.get_service_status() if store is not None else {"status": "memory"}
        orchestrator = getattr(control, "orchestrator", None)
        return {
            "environment": state.environment,
            "connected": state.connected,
            "auto_trading_enabled": getattr(orchestrator, "auto_trading_enabled", True),
            "service": stored,
            "last_error": state.last_error,
        }

    @app.get("/api/account/latest")
    def api_latest_account() -> dict[str, Any]:
        account = store.latest_account() if store is not None else state.account
        return account.model_dump(mode="json") if account is not None else {}

    @app.get("/api/orders/open")
    def api_open_orders() -> list[dict[str, Any]]:
        return store.list_open_orders() if store is not None else []

    @app.post("/api/trading/pause")
    def api_pause() -> dict[str, Any]:
        if control is None:
            return {"accepted": False, "message": "trading control unavailable"}
        if store is not None:
            store.create_operator_command("pause", {})
        return control.pause().model_dump(mode="json")

    @app.post("/api/trading/resume")
    def api_resume() -> dict[str, Any]:
        if control is None:
            return {"accepted": False, "message": "trading control unavailable"}
        if store is not None:
            store.create_operator_command("resume", {})
        return control.resume().model_dump(mode="json")

    @app.post("/api/orders/manual")
    def api_manual_order(payload: dict[str, Any]) -> dict[str, Any]:
        if control is None:
            return {"accepted": False, "message": "trading control unavailable"}
        if store is not None:
            store.create_operator_command("manual_order", payload)
        from autotrading.runtime.control import ManualOrderRequest

        return control.submit_manual_order(ManualOrderRequest.model_validate(payload)).model_dump(mode="json")

    @app.post("/api/orders/{order_id}/cancel")
    def api_cancel_order(order_id: str) -> dict[str, Any]:
        if control is None:
            return {"accepted": False, "message": "trading control unavailable"}
        if store is not None:
            store.create_operator_command("cancel_order", {"order_id": order_id})
        return control.cancel_order(order_id).model_dump(mode="json")

    @app.get("/", response_class=HTMLResponse)
    def homepage() -> str:
        account = state.account
        latest_error = state.last_error or ""
        account_line = "未加载账户"
        if account is not None:
            account_line = f"权益 {account.equity}，可用 {account.available}，保证金 {account.margin_used}"
        ticks = "".join(
            f"<tr><td>{escape(instrument)}</td><td>{tick.last_price}</td><td>{escape(tick.update_time)}</td></tr>"
            for instrument, tick in sorted(state.market_ticks.items())
        )
        if not ticks:
            ticks = "<tr><td colspan='3'>暂无行情</td></tr>"

        return f"""
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8">
    <title>AutoTrading SimNow 状态</title>
    <style>
      body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; margin: 32px; color: #1f2933; }}
      main {{ max-width: 980px; margin: 0 auto; }}
      h1 {{ font-size: 28px; margin-bottom: 8px; }}
      section {{ border-top: 1px solid #d8dee9; padding: 18px 0; }}
      table {{ width: 100%; border-collapse: collapse; }}
      th, td {{ text-align: left; border-bottom: 1px solid #e5e9f0; padding: 8px; }}
      .error {{ color: #b42318; }}
    </style>
  </head>
  <body>
    <main>
      <h1>AutoTrading SimNow 状态</h1>
      <section>
        <p>环境: {escape(state.environment)}</p>
        <p>连接: {"已连接" if state.connected else "未连接"}</p>
        <p>账户: {escape(account_line)}</p>
        <p class="error">{escape(latest_error)}</p>
      </section>
      <section>
        <h2>最新行情</h2>
        <table>
          <thead><tr><th>合约</th><th>最新价</th><th>时间</th></tr></thead>
          <tbody>{ticks}</tbody>
        </table>
      </section>
    </main>
  </body>
</html>
"""

    return app
