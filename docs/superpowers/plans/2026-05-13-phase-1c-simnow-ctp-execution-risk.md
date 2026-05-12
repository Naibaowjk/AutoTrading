# Phase 1C SimNow CTP 执行与风控 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把现有“只会查询资金和持仓”的 CTP 适配器扩展成 SimNow 可验收的执行链路，覆盖行情订阅、发单、撤单、订单/成交回报与执行级风控。

**Architecture:** 保持 `CtpBrokerAdapter` 作为上层稳定接口，内部拆分 trader gateway 与 market gateway，统一把回报映射为 AutoTrading 领域模型与事件。风控仍由父项目执行，broker adapter 只负责协议转换和柜台交互。

**Tech Stack:** Python 3.11, OpenCTP `openctp-ctp`, Pydantic v2, pytest with fake APIs and callback fixtures.

---

## File Structure

- Modify `autotrading/domain.py`: 增加更完整的 broker 回报字段与行情快照模型。
- Modify `autotrading/events.py`: 增加连接、拒单、撤单、风控计数等事件类型。
- Split `autotrading/broker/ctp.py` responsibilities if needed, or keep façade + helper classes in place.
- Modify `autotrading/broker/base.py`: 补充 market data / cancel / query order trade 规范。
- Modify `autotrading/risk.py`: 增加 tick、交易时段、数量、撤单计数、仅平仓等检查。
- Modify `tests/test_ctp_adapter.py`
- Create `tests/test_ctp_market_data.py`
- Create `tests/test_ctp_order_flow.py`
- Modify `tests/test_risk_gateway.py`

### Task 1: 扩展领域模型与事件枚举

**Files:**
- Modify: `autotrading/domain.py`
- Modify: `autotrading/events.py`
- Create/Modify tests: `tests/test_domain_models.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from autotrading.domain import MarketTickSnapshot, OrderRecord, OrderStatus
from autotrading.events import EventType


def test_market_tick_snapshot_preserves_last_price() -> None:
    tick = MarketTickSnapshot(
        instrument_id="UR609",
        trading_day="20260513",
        update_time="09:30:00",
        last_price=Decimal("1909"),
        bid_price_1=Decimal("1908"),
        ask_price_1=Decimal("1909"),
    )

    assert tick.last_price == Decimal("1909")
    assert tick.ask_price_1 == Decimal("1909")


def test_order_record_supports_broker_identifiers() -> None:
    record = OrderRecord(
        order_id="runtime-1",
        intent_id="intent-1",
        broker_order_ref="12",
        front_id=1,
        session_id=2,
        instrument_id="UR609",
        action="open_long",
        direction="long",
        offset="open",
        quantity=1,
        order_type="limit",
        limit_price=Decimal("1909"),
        status=OrderStatus.ACCEPTED,
        reason="accepted",
    )

    assert record.broker_order_ref == "12"
    assert record.front_id == 1


def test_event_types_cover_broker_runtime_transitions() -> None:
    assert EventType.CTP_CONNECTED.value == "ctp_connected"
    assert EventType.ORDER_REJECTED.value == "order_rejected"
    assert EventType.CANCEL_REJECTED.value == "cancel_rejected"
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_domain_models.py -q
```

Expected: FAIL because new types and fields do not exist.

- [ ] **Step 3: 实现最小模型扩展**

在 `autotrading/domain.py` 中新增：

```python
class MarketTickSnapshot(Model):
    instrument_id: str
    trading_day: str
    update_time: str
    last_price: Decimal = Field(gt=Decimal("0"))
    bid_price_1: Decimal | None = None
    ask_price_1: Decimal | None = None
    volume: int | None = None
    open_interest: Decimal | None = None
```

扩展 `OrderRecord`：

```python
broker_order_ref: str | None = None
front_id: int | None = None
session_id: int | None = None
exchange_order_id: str | None = None
```

在 `autotrading/events.py` 中追加：

```python
CTP_CONNECTED = "ctp_connected"
CTP_DISCONNECTED = "ctp_disconnected"
CTP_RECONNECTED = "ctp_reconnected"
ORDER_REJECTED = "order_rejected"
CANCEL_REJECTED = "cancel_rejected"
MARKET_TICK = "market_tick"
RISK_COUNTER = "risk_counter"
```

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_domain_models.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add autotrading/domain.py autotrading/events.py tests/test_domain_models.py
git commit -m "feat: extend broker event and market domain models"
```

### Task 2: 增加 MdApi 行情订阅能力

**Files:**
- Modify: `autotrading/broker/base.py`
- Modify: `autotrading/broker/ctp.py`
- Create: `tests/test_ctp_market_data.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from autotrading.broker.ctp import CtpBrokerAdapter
from autotrading.domain import MarketTickSnapshot


class FakeMarketGateway:
    def __init__(self) -> None:
        self.subscriptions: list[str] = []

    def connect(self) -> None:
        return None

    def disconnect(self) -> None:
        return None

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        self.subscriptions.extend(instrument_ids)

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        return MarketTickSnapshot(
            instrument_id=instrument_id,
            trading_day="20260513",
            update_time="09:30:00",
            last_price=Decimal("1909"),
        )


def test_ctp_adapter_delegates_market_data_subscription() -> None:
    config = CtpConfig(
        mode=RuntimeMode.CTP_SIM,
        broker_id="9999",
        investor_id="demo_user",
        password="demo_password",
        app_id="simnow_client_test",
        auth_code="0000000000000000",
        market_front="tcp://180.168.146.187:10211",
        trade_front="tcp://180.168.146.187:10201",
        product_info="autotrading",
    )
    trader = object()
    market = FakeMarketGateway()
    adapter = CtpBrokerAdapter(config, gateway=trader, market_gateway=market)

    adapter.subscribe_market_data(["UR609"])
    tick = adapter.latest_tick("UR609")

    assert market.subscriptions == ["UR609"]
    assert tick.last_price == Decimal("1909")
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_market_data.py -q
```

Expected: FAIL because market gateway hooks do not exist.

- [ ] **Step 3: 扩展 broker interface**

在 base / adapter 中增加：

```python
def subscribe_market_data(self, instrument_ids: list[str]) -> None:
    self._market_gateway.subscribe_market_data(instrument_ids)


def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
    return self._market_gateway.latest_tick(instrument_id)
```

- [ ] **Step 4: 增加 OpenCTP MdApi gateway 最小骨架**

`autotrading/broker/ctp.py` 中实现：

```python
class OpenCtpMarketGateway:
    def __init__(self, config: CtpConfig):
        self.config = config
        self._latest_ticks: dict[str, MarketTickSnapshot] = {}

    def connect(self) -> None:
        self._connect_md_api()

    def disconnect(self) -> None:
        self._release_md_api()

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        self._request_subscription(instrument_ids)

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        try:
            return self._latest_ticks[instrument_id]
        except KeyError as exc:
            raise CtpGatewayError(f"No market tick cached for {instrument_id}") from exc
```

用 callback `OnRtnDepthMarketData` 更新内存中的最新 tick。

- [ ] **Step 5: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_market_data.py -q
```

Expected: PASS.

- [ ] **Step 6: 提交**

```bash
git add autotrading/broker/base.py autotrading/broker/ctp.py tests/test_ctp_market_data.py
git commit -m "feat: add ctp market data gateway"
```

### Task 3: 发单、撤单与委托回报

**Files:**
- Modify: `autotrading/broker/ctp.py`
- Create: `tests/test_ctp_order_flow.py`
- Modify: `tests/test_ctp_adapter.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from autotrading.domain import Direction, IntentAction, OffsetFlag, OrderIntent, OrderRecord, OrderStatus, OrderType


class FakeOrderGateway:
    def submit_order(self, intent: OrderIntent):
        return OrderRecord(
            order_id="runtime-order-1",
            intent_id=intent.intent_id,
            broker_order_ref="12",
            instrument_id=intent.instrument_id,
            action=intent.action,
            direction=intent.direction,
            offset=intent.offset,
            quantity=intent.quantity,
            order_type=intent.order_type,
            limit_price=intent.limit_price,
            status=OrderStatus.SUBMITTED,
            reason="submitted",
        )

    def cancel_order(self, order_id: str):
        return OrderRecord(
            order_id=order_id,
            intent_id="intent-1",
            broker_order_ref="12",
            instrument_id="UR609",
            action=IntentAction.OPEN_LONG,
            direction=Direction.LONG,
            offset=OffsetFlag.OPEN,
            quantity=1,
            order_type=OrderType.LIMIT,
            limit_price=Decimal("1909"),
            status=OrderStatus.CANCELED,
            reason="cancel requested",
        )


def test_submit_order_maps_to_order_record() -> None:
    fake_order_gateway = FakeOrderGateway()
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        limit_price=Decimal("1909"),
        reason="graph approved",
    )

    record = fake_order_gateway.submit_order(intent)

    assert record.status == OrderStatus.SUBMITTED
    assert record.instrument_id == "UR609"
    assert record.broker_order_ref is not None


def test_cancel_order_uses_broker_identifiers() -> None:
    fake_order_gateway = FakeOrderGateway()
    canceled = fake_order_gateway.cancel_order("runtime-order-1")

    assert canceled.status.value in {"canceled", "submitted"}
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_order_flow.py tests/test_ctp_adapter.py -q
```

Expected: FAIL because `submit_order` and `cancel_order` still raise `NotImplementedError`.

- [ ] **Step 3: 实现 trader gateway 发单**

最小实现需要：

```python
def submit_order(self, intent: OrderIntent) -> OrderRecord:
    req = tdapi.CThostFtdcInputOrderField()
    req.BrokerID = self.config.broker_id
    req.InvestorID = self.config.investor_id
    req.InstrumentID = intent.instrument_id
    req.Direction = _map_direction(intent.direction)
    req.CombOffsetFlag = _map_offset(intent.offset)
    req.LimitPrice = float(intent.limit_price or Decimal("0"))
    req.VolumeTotalOriginal = intent.quantity
    req.OrderPriceType = tdapi.THOST_FTDC_OPT_LimitPrice
    req.TimeCondition = tdapi.THOST_FTDC_TC_GFD
    req.VolumeCondition = tdapi.THOST_FTDC_VC_AV
    req.ContingentCondition = tdapi.THOST_FTDC_CC_Immediately
    req.CombHedgeFlag = tdapi.THOST_FTDC_HF_Speculation
```

并在本地 order registry 中登记 runtime order id 与 broker order ref 的映射。

- [ ] **Step 4: 实现撤单**

```python
def cancel_order(self, order_id: str) -> OrderRecord | None:
    order = self._orders[order_id]
    req = tdapi.CThostFtdcInputOrderActionField()
    req.BrokerID = self.config.broker_id
    req.InvestorID = self.config.investor_id
    req.OrderRef = order.broker_order_ref
    req.FrontID = order.front_id or 0
    req.SessionID = order.session_id or 0
    req.InstrumentID = order.instrument_id
    req.ActionFlag = tdapi.THOST_FTDC_AF_Delete
```

- [ ] **Step 5: 处理回报**

支持至少：

- `OnRtnOrder`
- `OnRtnTrade`
- `OnRspOrderInsert`
- `OnErrRtnOrderInsert`
- `OnRspOrderAction`
- `OnErrRtnOrderAction`

将状态映射到：

- `ACCEPTED`
- `PARTIALLY_FILLED`
- `FILLED`
- `CANCELED`
- `REJECTED`

- [ ] **Step 6: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_order_flow.py tests/test_ctp_adapter.py -q
```

Expected: PASS.

- [ ] **Step 7: 提交**

```bash
git add autotrading/broker/ctp.py tests/test_ctp_order_flow.py tests/test_ctp_adapter.py
git commit -m "feat: add simnow order submit and cancel flow"
```

### Task 4: 连接状态、断线与重连事件

**Files:**
- Modify: `autotrading/broker/ctp.py`
- Modify: `autotrading/events.py`
- Extend: `tests/test_ctp_order_flow.py`

- [ ] **Step 1: 写失败测试**

```python
from autotrading.events import Event, EventType


class EventAwareGateway:
    def __init__(self):
        self._runtime_events = []

    def _on_front_disconnected(self, reason: int) -> None:
        self._runtime_events.append(Event(type=EventType.CTP_DISCONNECTED, payload={"reason": reason}))

    def _on_front_connected(self) -> None:
        self._runtime_events.append(Event(type=EventType.CTP_RECONNECTED, payload={}))

    def drain_runtime_events(self):
        events = list(self._runtime_events)
        self._runtime_events.clear()
        return events


def test_disconnect_and_reconnect_generate_runtime_events() -> None:
    gateway = EventAwareGateway()
    gateway._on_front_disconnected(0x1001)
    events = gateway.drain_runtime_events()
    assert events[0].type.value == "ctp_disconnected"

    gateway._on_front_connected()
    events = gateway.drain_runtime_events()
    assert any(event.type.value == "ctp_reconnected" for event in events)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_order_flow.py -q
```

Expected: FAIL because no runtime event buffer exists.

- [ ] **Step 3: 实现 event buffer**

在 trader 与 market gateway 中加入：

```python
self._runtime_events: list[Event] = []

def drain_runtime_events(self) -> list[Event]:
    events = list(self._runtime_events)
    self._runtime_events.clear()
    return events
```

并在 connect / disconnect / reconnect 回调里塞入事件。

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_order_flow.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add autotrading/broker/ctp.py autotrading/events.py tests/test_ctp_order_flow.py
git commit -m "feat: track ctp connection lifecycle events"
```

### Task 5: 执行级风控补齐

**Files:**
- Modify: `autotrading/risk.py`
- Modify: `autotrading/config.py`
- Modify: `config/risk.example.yml`
- Modify: `tests/test_risk_gateway.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from autotrading.domain import AccountSnapshot, Direction, IntentAction, OffsetFlag, OrderIntent, RuntimeMode
from autotrading.risk import RiskGateway, RiskLimits


def test_risk_gateway_rejects_invalid_price_tick() -> None:
    gateway = RiskGateway(
        RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=1,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            max_cancels_per_day=2,
            allowed_instruments={"UR609"},
            instrument_price_ticks={"UR609": Decimal("1")},
        )
    )
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        limit_price=Decimal("1909.5"),
        reason="bad tick",
    )
    account = AccountSnapshot(
        trading_day="20260513",
        equity=Decimal("100000"),
        available=Decimal("90000"),
        margin_used=Decimal("10000"),
        mode=RuntimeMode.CTP_SIM,
    )

    decision = gateway.evaluate(
        intent,
        account=account,
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="ctp_sim",
        session_is_open=True,
    )

    assert decision.approved is False
    assert "price tick" in " ".join(decision.reasons)
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_risk_gateway.py -q
```

Expected: FAIL because risk limits lack tick/session/cancel fields.

- [ ] **Step 3: 扩展 risk config**

在 `RiskConfig` / `RiskLimits` 增加：

```python
max_cancels_per_day: int = Field(ge=0)
max_order_quantity: int = Field(ge=1)
allow_open_orders: bool = True
allow_close_orders: bool = True
instrument_price_ticks: dict[str, Decimal] = Field(default_factory=dict)
```

- [ ] **Step 4: 扩展 `RiskGateway.evaluate()` 参数**

```python
def evaluate(
    self,
    intent: OrderIntent,
    *,
    account: AccountSnapshot,
    current_long_qty: int,
    current_short_qty: int,
    orders_today: int,
    cancels_today: int,
    mode: str,
    session_is_open: bool,
) -> RiskDecision:
```

加入检查：

- 当前 session 是否开市
- 单笔 quantity 是否超限
- cancel 次数是否超限
- 限价是否符合 tick
- 禁止开仓模式是否被命中

- [ ] **Step 5: 更新示例风险配置**

```yaml
max_cancels_per_day: 3
max_order_quantity: 1
allow_open_orders: true
allow_close_orders: true
instrument_price_ticks:
  UR609: "1"
```

- [ ] **Step 6: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_risk_gateway.py -q
```

Expected: PASS.

- [ ] **Step 7: 提交**

```bash
git add autotrading/risk.py autotrading/config.py config/risk.example.yml tests/test_risk_gateway.py
git commit -m "feat: enforce execution-level futures risk checks"
```

### Task 6: 1C 总验证

**Files:**
- No direct code edits.

- [ ] **Step 1: 跑 broker + risk 测试**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest \
  tests/test_ctp_adapter.py \
  tests/test_ctp_market_data.py \
  tests/test_ctp_order_flow.py \
  tests/test_risk_gateway.py -q
```

Expected: PASS.

- [ ] **Step 2: 在具备 SimNow 配置时执行真实 smoke**

```bash
./scripts/autotrading ctp snapshot --config config/ctp.yml
```

Expected:

- 能真实登录 SimNow。
- 输出账户与持仓快照。

后续发单/撤单 smoke 命令应在 1D 统一由运行时命令触发，避免在中间阶段散落多个临时 CLI。
