# Phase 1D 运行闭环、报告与网页状态页 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将配置、TradingAgents、SimNow 和风控整合为真实可运行的自动交易闭环，并补齐每日运行日志、交易报告、分析报告和可访问网页状态页。

**Architecture:** 在父项目新增 runtime 层，由 `RuntimeOrchestrator` 统一调度每日研究图、分钟级触发图、风控和 broker 执行。事件日志是事实源，报告和网页状态都从运行状态与事件流派生。网页采用轻量 FastAPI，只做本地运维与核验入口。

**Tech Stack:** Python 3.11, Typer, FastAPI, Uvicorn, Pydantic v2, existing logger/reporting modules, pytest.

---

## File Structure

- Create `autotrading/runtime/state.py`: 运行时状态对象。
- Create `autotrading/runtime/triggers.py`: 盘中触发判定。
- Create `autotrading/runtime/orchestrator.py`: 核心闭环编排。
- Create `autotrading/web/app.py`: 本地状态页和 `/healthz`。
- Modify `autotrading/reporting.py`: 从演示报告升级成真实交易/分析报告。
- Modify `autotrading/cli.py`: 新增 `run-simnow` 与 `web-serve` 入口。
- Modify `pyproject.toml` / `environment.yml`: 增加 FastAPI/Uvicorn。
- Create `tests/test_runtime_state.py`
- Create `tests/test_runtime_orchestrator.py`
- Create `tests/test_web_status.py`
- Modify `tests/test_reporting_cli.py`
- Modify `tests/test_daily_analysis_cli.py`

### Task 1: 建立运行时状态容器

**Files:**
- Create: `autotrading/runtime/state.py`
- Create: `tests/test_runtime_state.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from autotrading.domain import AccountSnapshot, MarketTickSnapshot, PositionSnapshot, RuntimeMode
from autotrading.runtime.state import RuntimeState


def test_runtime_state_updates_market_account_and_positions() -> None:
    state = RuntimeState(environment="simnow")
    state.set_account(
        AccountSnapshot(
            trading_day="20260513",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
            mode=RuntimeMode.CTP_SIM,
        )
    )
    state.set_positions(
        [PositionSnapshot(instrument_id="UR609", long_qty=1, long_available=1)]
    )
    state.set_tick(
        MarketTickSnapshot(
            instrument_id="UR609",
            trading_day="20260513",
            update_time="09:30:00",
            last_price=Decimal("1909"),
        )
    )

    assert state.account is not None
    assert state.positions["UR609"].long_qty == 1
    assert state.market_ticks["UR609"].last_price == Decimal("1909")
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_state.py -q
```

Expected: FAIL because `RuntimeState` does not exist.

- [ ] **Step 3: 实现最小状态容器**

```python
from dataclasses import dataclass, field


@dataclass
class RuntimeState:
    environment: str
    account: AccountSnapshot | None = None
    positions: dict[str, PositionSnapshot] = field(default_factory=dict)
    market_ticks: dict[str, MarketTickSnapshot] = field(default_factory=dict)
    latest_daily_plan: object | None = None
    latest_decision: object | None = None
    connected: bool = False
    last_error: str | None = None

    def set_account(self, account: AccountSnapshot) -> None:
        self.account = account

    def set_positions(self, positions: list[PositionSnapshot]) -> None:
        self.positions = {item.instrument_id: item for item in positions}

    def set_tick(self, tick: MarketTickSnapshot) -> None:
        self.market_ticks[tick.instrument_id] = tick
```

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_state.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add autotrading/runtime/state.py tests/test_runtime_state.py
git commit -m "feat: add runtime state container"
```

### Task 2: 建立盘中触发判定

**Files:**
- Create: `autotrading/runtime/triggers.py`
- Extend: `tests/test_runtime_state.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from autotrading.domain import MarketTickSnapshot
from autotrading.runtime.triggers import evaluate_trigger_expression


def test_trigger_expression_matches_latest_price() -> None:
    tick = MarketTickSnapshot(
        instrument_id="UR609",
        trading_day="20260513",
        update_time="09:31:00",
        last_price=Decimal("1910"),
    )

    assert evaluate_trigger_expression("last_price >= 1910", tick=tick) is True
    assert evaluate_trigger_expression("last_price < 1900", tick=tick) is False
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_state.py -q
```

Expected: FAIL because trigger evaluator does not exist.

- [ ] **Step 3: 实现最小安全 evaluator**

仅支持首版需要的比较表达式，不做通用 `eval`：

```python
def evaluate_trigger_expression(expression: str, *, tick: MarketTickSnapshot) -> bool:
    lhs, operator, rhs = expression.split()
    if lhs != "last_price":
        raise ValueError(f"Unsupported trigger lhs: {lhs}")
    target = Decimal(rhs)
    if operator == ">=":
        return tick.last_price >= target
    if operator == "<=":
        return tick.last_price <= target
    if operator == ">":
        return tick.last_price > target
    if operator == "<":
        return tick.last_price < target
    raise ValueError(f"Unsupported trigger operator: {operator}")
```

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_state.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add autotrading/runtime/triggers.py tests/test_runtime_state.py
git commit -m "feat: add intraday trigger evaluation"
```

### Task 3: 编排每日图 -> 盘中图 -> 风控 -> broker 执行

**Files:**
- Create: `autotrading/runtime/orchestrator.py`
- Create: `tests/test_runtime_orchestrator.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from autotrading.domain import (
    AccountSnapshot,
    Direction,
    IntentAction,
    MarketTickSnapshot,
    OffsetFlag,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    OrderType,
    RuntimeMode,
)
from autotrading.risk import RiskDecision
from autotrading.runtime.orchestrator import RuntimeOrchestrator
from tradingagents.futures.daily_graph import FuturesDailyDecision
from tradingagents.futures_schemas import (
    FuturesAction,
    FuturesDailyPlan,
    FuturesExecutionDecision,
    FuturesOrderIntent,
    FuturesRiskReview,
    FuturesTriggerCondition,
)


def fake_daily_runner(**kwargs):
    return FuturesDailyDecision(
        instrument_id="UR609",
        trading_day="2026-05-13",
        daily_plan=FuturesDailyPlan(
            instrument_id="UR609",
            bias="neutral_to_long",
            thesis="基差支撑，等待盘中突破",
            max_exposure_hands=1,
            key_levels=[Decimal("1910")],
            invalidation_conditions=["跌破 1880"],
            triggers=[
                FuturesTriggerCondition(
                    name="break_above_1910",
                    expression="last_price >= 1910",
                    rationale="突破关键价位",
                )
            ],
        ),
        agent_notes=["daily_ready"],
    )


def fake_intraday_runner(**kwargs):
    return FuturesExecutionDecision(
        summary="突破关键位，允许试单",
        order_intent=FuturesOrderIntent(
            instrument_id="UR609",
            action=FuturesAction.OPEN_LONG,
            quantity=1,
            limit_price=Decimal("1910"),
            confidence=0.71,
            reason="触发位突破",
        ),
        risk_review=FuturesRiskReview(
            approved_for_execution=True,
            concerns=[],
            constraints=["单笔 1 手"],
        ),
    )


class FakeRiskGateway:
    def evaluate(self, *args, **kwargs):
        return RiskDecision(approved=True, reasons=[])


class FakeBroker:
    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        return OrderRecord(
            order_id="order-1",
            intent_id=intent.intent_id,
            instrument_id=intent.instrument_id,
            action=IntentAction.OPEN_LONG,
            direction=Direction.LONG,
            offset=OffsetFlag.OPEN,
            quantity=1,
            order_type=OrderType.LIMIT,
            limit_price=Decimal("1910"),
            status=OrderStatus.SUBMITTED,
            reason="submitted",
        )


def test_orchestrator_runs_daily_plan_and_executes_intraday_decision(tmp_path):
    orchestrator = RuntimeOrchestrator(
        broker=FakeBroker(),
        daily_runner=fake_daily_runner,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=tmp_path / "events.jsonl",
    )
    orchestrator.bootstrap(
        account=AccountSnapshot(
            trading_day="20260513",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
            mode=RuntimeMode.CTP_SIM,
        )
    )
    orchestrator.run_daily_plan()
    record = orchestrator.handle_tick(
        MarketTickSnapshot(
            instrument_id="UR609",
            trading_day="20260513",
            update_time="09:31:00",
            last_price=Decimal("1910"),
        )
    )

    assert orchestrator.state.latest_daily_plan is not None
    assert record is not None
    assert record.status in {OrderStatus.SUBMITTED, OrderStatus.ACCEPTED}
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_orchestrator.py -q
```

Expected: FAIL because orchestrator does not exist.

- [ ] **Step 3: 实现 orchestrator 骨架**

```python
class RuntimeOrchestrator:
    def __init__(self, *, broker, daily_runner, intraday_runner, risk_gateway, event_journal_path: Path):
        self.broker = broker
        self.daily_runner = daily_runner
        self.intraday_runner = intraday_runner
        self.risk_gateway = risk_gateway
        self.state = RuntimeState(environment="simnow")
        self.journal = JsonlEventJournal(event_journal_path)
        self.orders_today = 0
        self.cancels_today = 0

    def bootstrap(self, *, account: AccountSnapshot, positions: list[PositionSnapshot] | None = None) -> None:
        self.state.set_account(account)
        self.state.set_positions(positions or [])

    def run_daily_plan(self):
        decision = self.daily_runner(
            account=self.state.account,
            positions=list(self.state.positions.values()),
        )
        self.state.latest_daily_plan = decision.daily_plan
        self.journal.append(Event(type=EventType.AGENT_DECISION, payload=decision.model_dump(mode="json")))
        return decision

    def handle_tick(self, tick: MarketTickSnapshot):
        self.state.set_tick(tick)
        if not self.state.latest_daily_plan:
            return None
        trigger = first_matching_trigger(self.state.latest_daily_plan, tick)
        if trigger is None:
            return None
        decision = self.intraday_runner(
            tick=tick,
            trigger=trigger,
            account=self.state.account,
            positions=list(self.state.positions.values()),
            daily_plan=self.state.latest_daily_plan,
        )
        self.state.latest_decision = decision
        runtime_intent = convert_execution_decision(decision, source="intraday_graph")
        risk = self.risk_gateway.evaluate(
            runtime_intent,
            account=self.state.account,
            current_long_qty=self.state.positions.get(tick.instrument_id, PositionSnapshot(instrument_id=tick.instrument_id)).long_qty,
            current_short_qty=self.state.positions.get(tick.instrument_id, PositionSnapshot(instrument_id=tick.instrument_id)).short_qty,
            orders_today=self.orders_today,
            cancels_today=self.cancels_today,
            mode=self.state.account.mode.value,
            session_is_open=True,
        )
        if not risk.approved:
            self.journal.append(Event(type=EventType.RISK_REJECTED, payload=risk.model_dump(mode="json")))
            return None
        record = self.broker.submit_order(runtime_intent)
        self.orders_today += 1
        self.journal.append(Event(type=EventType.ORDER, payload=record.model_dump(mode="json")))
        return record
```

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_orchestrator.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add autotrading/runtime/orchestrator.py tests/test_runtime_orchestrator.py
git commit -m "feat: orchestrate futures decision to execution loop"
```

### Task 4: 报告生成升级

**Files:**
- Modify: `autotrading/reporting.py`
- Modify: `tests/test_reporting_cli.py`

- [ ] **Step 1: 写失败测试**

```python
def test_trading_report_mentions_simnow_orders_and_agent_runs(tmp_path, events):
    outputs = write_daily_report(
        report_dir=tmp_path,
        trading_day="2026-05-13",
        instrument_id="UR609",
        mode="ctp_sim",
        events=events,
        run_id="simnow-test",
    )
    text = outputs.markdown_path.read_text(encoding="utf-8")

    assert "SimNow 自动交易日报" in text
    assert "Agent 决策" in text
    assert "拒单记录" in text
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py -q
```

Expected: FAIL because the current report still presents itself as paper demo.

- [ ] **Step 3: 更新日报模板**

把 `write_daily_report()` 中的标题和段落升级为真实运行语义：

```python
lines = [
    f"# SimNow 自动交易日报：{instrument_id}",
    "",
    f"- 交易日: {trading_day}",
    f"- 运行模式: {mode}",
    f"- Run ID: {run_id or 'unknown'}",
    "",
    "## Agent 决策",
    _format_payload(summary.get("agent_intent")),
    "",
    "## 风控结果",
    _format_payload(summary.get("risk_event")),
    "",
    "## 订单与成交",
    _format_payload(summary.get("order")),
    _format_payload(summary.get("trade")),
    "## 拒单记录",
    _format_payload(summary.get("reject")),
]
```

- [ ] **Step 4: 分析报告保留多 Agent 结构**

`write_analysis_report()` 必须记录：

- DailyPlan
- Agent notes
- 图类型
- 决策摘要

- [ ] **Step 5: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py tests/test_daily_analysis_cli.py -q
```

Expected: PASS.

- [ ] **Step 6: 提交**

```bash
git add autotrading/reporting.py tests/test_reporting_cli.py tests/test_daily_analysis_cli.py
git commit -m "feat: generate simnow trading and analysis reports"
```

### Task 5: 新增本地网页状态页

**Files:**
- Modify: `pyproject.toml`
- Modify: `environment.yml`
- Create: `autotrading/web/app.py`
- Create: `tests/test_web_status.py`

- [ ] **Step 1: 增加依赖**

`pyproject.toml`：

```toml
"fastapi>=0.115,<1",
"uvicorn>=0.30,<1",
```

`environment.yml` 保持通过 `-e .[dev,ctp]` 拉取。

- [ ] **Step 2: 写失败测试**

```python
from fastapi.testclient import TestClient

from autotrading.runtime.state import RuntimeState
from autotrading.web.app import create_status_app


def test_status_page_and_health_endpoint_render() -> None:
    app = create_status_app(RuntimeState(environment="simnow"))
    client = TestClient(app)

    health = client.get("/healthz")
    home = client.get("/")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert home.status_code == 200
    assert "SimNow" in home.text
```

- [ ] **Step 3: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_web_status.py -q
```

Expected: FAIL because FastAPI app does not exist.

- [ ] **Step 4: 实现轻量 status app**

```python
def create_status_app(state: RuntimeState) -> FastAPI:
    app = FastAPI()

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    def homepage() -> str:
        return f"""
        <html>
          <head><title>AutoTrading Status</title></head>
          <body>
            <h1>AutoTrading SimNow 状态</h1>
            <p>环境: {state.environment}</p>
          </body>
        </html>
        """

    return app
```

- [ ] **Step 5: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_web_status.py -q
```

Expected: PASS.

- [ ] **Step 6: 提交**

```bash
git add pyproject.toml environment.yml autotrading/web/app.py tests/test_web_status.py
git commit -m "feat: add local simnow runtime status web app"
```

### Task 6: CLI 运行入口

**Files:**
- Modify: `autotrading/cli.py`
- Modify: `tests/test_reporting_cli.py`

- [ ] **Step 1: 写失败测试**

```python
def test_run_simnow_command_exists(runner):
    result = runner.invoke(app, ["run-simnow", "--help"])
    assert result.exit_code == 0
    assert "runtime-config" in result.stdout


def test_web_serve_command_exists(runner):
    result = runner.invoke(app, ["web-serve", "--help"])
    assert result.exit_code == 0
    assert "host" in result.stdout
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py -q
```

Expected: FAIL because commands do not exist.

- [ ] **Step 3: 增加命令签名**

```python
@app.command("run-simnow")
def run_simnow(
    runtime_config: Path = typer.Option(Path("config/runtime.yml")),
    llm_config: Path = typer.Option(Path("config/llm.yml")),
    ctp_config: Path = typer.Option(Path("config/ctp.yml")),
    risk_config: Path = typer.Option(Path("config/risk.yml")),
    instrument_config: Path = typer.Option(Path("config/instruments/urea.yml")),
) -> None:
    typer.echo(f"runtime_config={runtime_config}")
    typer.echo(f"llm_config={llm_config}")
    typer.echo(f"ctp_config={ctp_config}")
    typer.echo(f"risk_config={risk_config}")
    typer.echo(f"instrument_config={instrument_config}")


@app.command("web-serve")
def web_serve(
    host: str = typer.Option("127.0.0.1"),
    port: int = typer.Option(8765),
) -> None:
    typer.echo(f"web_host={host}")
    typer.echo(f"web_port={port}")
```

- [ ] **Step 4: 接入 orchestrator 和 web server**

`run_simnow`：

- 加载所有配置
- 建立 broker
- 查询账户 / 持仓
- 建立 orchestrator
- 跑 daily graph
- 订阅 market data
- 启动盘中事件 loop

`web_serve`：

- 加载状态文件或共享 runtime state
- 启动 Uvicorn

- [ ] **Step 5: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py -q
```

Expected: PASS.

- [ ] **Step 6: 提交**

```bash
git add autotrading/cli.py tests/test_reporting_cli.py
git commit -m "feat: expose simnow runtime and web cli commands"
```

### Task 7: 1D 端到端验证

**Files:**
- No direct code edits.

- [ ] **Step 1: 跑完整测试**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest -q
```

Expected: PASS.

- [ ] **Step 2: 在有真实配置的机器上启动网页**

```bash
./scripts/autotrading web-serve --host 127.0.0.1 --port 8765
```

Expected:

- 进程启动。
- 浏览器可打开 `http://127.0.0.1:8765/`。
- `/healthz` 返回 200。

- [ ] **Step 3: 在有真实 SimNow 配置的机器上跑闭环**

```bash
./scripts/autotrading run-simnow \
  --runtime-config config/runtime.yml \
  --llm-config config/llm.yml \
  --ctp-config config/ctp.yml \
  --risk-config config/risk.yml \
  --instrument-config config/instruments/urea.yml
```

Expected:

- 真实读取 key 和配置。
- 真实连接 SimNow。
- 真实执行每日研究图。
- 真实进入盘中触发 loop。
- 生成日志、日报和分析报告。

- [ ] **Step 4: 记录验收产物位置**

最终输出中必须给出：

- `logs/`
- `run/`
- 每日日报 Markdown 路径
- 每日分析报告 Markdown 路径
- 本地网页 URL
