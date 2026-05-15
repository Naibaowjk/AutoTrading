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

    @app.get("/api/reports")
    def api_reports() -> list[dict[str, Any]]:
        return store.list_reports() if store is not None else []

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
        environment = "SimNow" if state.environment.lower() in {"simnow", "ctp_sim"} else state.environment

        return f"""
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>AutoTrading {escape(environment)} 实时交易</title>
    <style>
      :root {{
        --up-color: #d92d20;
        --down-color: #079455;
        --warning-color: #dc6803;
        --muted-color: #667085;
        --border: #d0d5dd;
        --bg: #f8fafc;
        --panel: #ffffff;
        --text: #101828;
      }}
      * {{ box-sizing: border-box; }}
      body {{
        margin: 0;
        background: var(--bg);
        color: var(--text);
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      }}
      header {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        padding: 16px 22px;
        border-bottom: 1px solid var(--border);
        background: var(--panel);
      }}
      h1 {{ margin: 0; font-size: 20px; font-weight: 700; }}
      nav {{
        display: flex;
        gap: 14px;
        padding: 10px 22px;
        border-bottom: 1px solid var(--border);
        background: var(--panel);
        color: var(--muted-color);
        overflow-x: auto;
        white-space: nowrap;
      }}
      main {{
        display: grid;
        grid-template-columns: minmax(0, 1.5fr) minmax(320px, 0.9fr);
        gap: 14px;
        padding: 14px;
      }}
      section {{
        background: var(--panel);
        border: 1px solid var(--border);
        border-radius: 8px;
        padding: 14px;
        min-width: 0;
      }}
      h2 {{ margin: 0 0 12px; font-size: 16px; }}
      .grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }}
      .metric {{ border: 1px solid var(--border); border-radius: 8px; padding: 10px; min-height: 72px; }}
      .label {{ color: var(--muted-color); font-size: 12px; }}
      .value {{ margin-top: 6px; font-size: 18px; font-weight: 700; }}
      .up {{ color: var(--up-color); }}
      .down {{ color: var(--down-color); }}
      .warn {{ color: var(--warning-color); }}
      table {{ width: 100%; border-collapse: collapse; }}
      th, td {{ text-align: left; border-bottom: 1px solid #eaecf0; padding: 9px 6px; font-size: 13px; }}
      .span-2 {{ grid-column: span 2; }}
      .stack {{ display: grid; gap: 14px; }}
      @media (max-width: 900px) {{
        main {{ grid-template-columns: 1fr; }}
        .grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
        .span-2 {{ grid-column: span 1; }}
      }}
    </style>
  </head>
  <body>
    <header>
      <h1>AutoTrading {escape(environment)} 实时交易</h1>
      <div id="service-status" class="label">连接中</div>
    </header>
    <nav>实时交易 | 账户持仓 | 委托成交 | PnL日历 | Agent决策 | 复盘报告 | 运行日志 | 配置风控</nav>
    <main>
      <div class="stack">
        <section id="live-market">
          <h2>实时交易</h2>
          <div class="grid">
            <div class="metric"><div class="label">最新价</div><div id="last-price" class="value">-</div></div>
            <div class="metric"><div class="label">涨跌</div><div id="price-change" class="value">-</div></div>
            <div class="metric"><div class="label">自动交易</div><div id="auto-trading" class="value">-</div></div>
            <div class="metric"><div class="label">更新时间</div><div id="updated-at" class="value">-</div></div>
          </div>
        </section>
        <section id="positions">
          <h2>当前持仓</h2>
          <table>
            <thead><tr><th>合约</th><th>方向</th><th>手数</th><th>开仓价</th><th>浮盈浮亏</th><th>持仓时长</th><th>盈利持续</th></tr></thead>
            <tbody id="position-rows"><tr><td colspan="7">暂无持仓</td></tr></tbody>
          </table>
        </section>
        <section id="orders">
          <h2>当前委托</h2>
          <table>
            <thead><tr><th>时间</th><th>合约</th><th>方向</th><th>开平</th><th>价格</th><th>手数</th><th>状态</th></tr></thead>
            <tbody id="order-rows"><tr><td colspan="7">暂无委托</td></tr></tbody>
          </table>
        </section>
      </div>
      <div class="stack">
        <section id="account">
          <h2>账户持仓</h2>
          <div class="grid">
            <div class="metric span-2"><div class="label">动态权益</div><div id="equity" class="value">-</div></div>
            <div class="metric span-2"><div class="label">可用资金</div><div id="available" class="value">-</div></div>
            <div class="metric span-2"><div class="label">保证金</div><div id="margin" class="value">-</div></div>
            <div class="metric span-2"><div class="label">当日盈亏</div><div id="daily-pnl" class="value">-</div></div>
          </div>
        </section>
        <section id="pnl-calendar">
          <h2>PnL日历</h2>
          <div id="pnl-calendar-body" class="label">暂无数据</div>
        </section>
        <section id="agent">
          <h2>Agent决策</h2>
          <div id="agent-body" class="label">等待决策</div>
        </section>
        <section id="trades">
          <h2>成交记录</h2>
          <div id="trades-body" class="label">暂无成交</div>
        </section>
      </div>
    </main>
    <script>
      const text = (id, value) => {{ document.getElementById(id).textContent = value ?? "-"; }};
      async function loadJson(url) {{
        const response = await fetch(url);
        if (!response.ok) throw new Error(url);
        return await response.json();
      }}
      function colorPnl(id, raw) {{
        const node = document.getElementById(id);
        node.textContent = raw ?? "-";
        node.classList.remove("up", "down");
        const value = Number(raw);
        if (Number.isFinite(value) && value > 0) node.classList.add("up");
        if (Number.isFinite(value) && value < 0) node.classList.add("down");
      }}
      async function refresh() {{
        try {{
          const status = await loadJson("/api/status");
          text("service-status", `${{status.environment}} | ${{status.service.status}}`);
          text("auto-trading", status.auto_trading_enabled ? "运行中" : "暂停");
        }} catch (error) {{
          text("service-status", "数据暂不可用");
        }}
        try {{
          const account = await loadJson("/api/account/latest");
          text("equity", account.equity);
          text("available", account.available);
          text("margin", account.margin_used);
          colorPnl("daily-pnl", account.daily_pnl);
        }} catch (error) {{
          text("equity", "数据暂不可用");
        }}
        try {{
          const orders = await loadJson("/api/orders/open");
          const rows = orders.map(order => `<tr><td>${{order.created_at || "-"}}</td><td>${{order.instrument_id}}</td><td>${{order.direction}}</td><td>${{order.offset}}</td><td>${{order.limit_price || "-"}}</td><td>${{order.quantity}}</td><td>${{order.status}}</td></tr>`);
          document.getElementById("order-rows").innerHTML = rows.length ? rows.join("") : "<tr><td colspan='7'>暂无委托</td></tr>";
        }} catch (error) {{
          document.getElementById("order-rows").innerHTML = "<tr><td colspan='7'>数据暂不可用</td></tr>";
        }}
      }}
      refresh();
      setInterval(refresh, 3000);
    </script>
  </body>
</html>
"""

    return app
