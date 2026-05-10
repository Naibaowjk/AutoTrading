# Phase 1 Urea Agent Vertical Slice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the first testable AutoTrading vertical slice where a futures order intent can pass from a minimal TradingAgents futures schema through deterministic risk checks into paper execution and local reports.

**Architecture:** The parent `autotrading` package owns runtime contracts, event journaling, paper execution, risk, reports, CLI, and Miniconda bootstrapping. The local `TradingAgents` submodule receives a minimal futures schema extension, then the parent package maps that schema into its own execution-safe `OrderIntent`. This phase intentionally avoids live CTP while preserving the adapter boundary needed for CTP in Phase 2.

**Tech Stack:** Python 3.11, Pydantic v2, Typer, PyYAML, pytest, local `TradingAgents` submodule, Miniconda scripts.

---

## File Structure

- `.gitignore`: ignore local runtime artifacts, credentials, caches, and `.superpowers/`.
- `pyproject.toml`: parent project package metadata, dependencies, pytest config, console script.
- `environment.yml`: Miniconda environment definition.
- `scripts/bootstrap-conda.sh`: create or update the `autotrading` conda environment.
- `scripts/autotrading`: run CLI commands through `conda run`.
- `autotrading/__init__.py`: package version.
- `autotrading/domain.py`: runtime enums and Pydantic domain models.
- `autotrading/events.py`: append-only normalized event model.
- `autotrading/journal.py`: JSONL event journal.
- `autotrading/broker/base.py`: execution adapter protocol.
- `autotrading/broker/paper.py`: paper broker implementation.
- `autotrading/risk.py`: hard risk gateway and risk decision model.
- `autotrading/agents/tradingagents_bridge.py`: mapping from TradingAgents futures schema into parent `OrderIntent`.
- `autotrading/reporting.py`: Markdown/JSON report generation.
- `autotrading/cli.py`: `doctor` and `paper-demo` CLI commands.
- `TradingAgents/tradingagents/futures_schemas.py`: minimal futures structured output models inside the submodule. This lives at the submodule package root so importing the schema does not trigger `tradingagents.agents.__init__` and its heavier LangChain dependencies.
- `tests/`: pytest suite for all Phase 1 behavior.

## Task 1: Repository and Parent Package Skeleton

**Files:**
- Create: `.gitignore`
- Create: `pyproject.toml`
- Create: `environment.yml`
- Create: `autotrading/__init__.py`
- Create: `tests/test_imports.py`

- [ ] **Step 1: Write the failing import/package test**

Create `tests/test_imports.py`:

```python
import importlib.metadata

import autotrading


def test_package_version_matches_metadata():
    assert autotrading.__version__ == importlib.metadata.version("autotrading")
```

- [ ] **Step 2: Run the test to verify it fails**

Run:

```bash
pytest tests/test_imports.py -q
```

Expected: FAIL because the parent package metadata or `autotrading` package does not exist yet.

- [ ] **Step 3: Add runtime artifact ignores**

Create `.gitignore`:

```gitignore
.DS_Store
__pycache__/
*.py[cod]
.pytest_cache/
.mypy_cache/
.ruff_cache/
.coverage
htmlcov/

.env
.env.*
!.env.example

.superpowers/
data/
reports/
logs/
run/
```

- [ ] **Step 4: Add project metadata**

Create `pyproject.toml`:

```toml
[build-system]
requires = ["setuptools>=69", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "autotrading"
version = "0.1.0"
description = "Agent-driven urea futures auto trading runtime"
requires-python = ">=3.11,<3.13"
dependencies = [
    "pydantic>=2.7,<3",
    "typer>=0.12,<1",
    "pyyaml>=6.0,<7",
    "rich>=13,<15",
]

[project.optional-dependencies]
dev = [
    "pytest>=8,<9",
]

[project.scripts]
autotrading = "autotrading.cli:app"

[tool.setuptools.packages.find]
include = ["autotrading*"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra --strict-markers"
markers = [
    "unit: fast isolated unit tests",
]
```

- [ ] **Step 5: Add Miniconda environment definition**

Create `environment.yml`:

```yaml
name: autotrading
channels:
  - conda-forge
dependencies:
  - python=3.11
  - pip
  - pip:
      - -e .[dev]
      - -e ./TradingAgents
```

- [ ] **Step 6: Add package init**

Create `autotrading/__init__.py`:

```python
"""AutoTrading parent runtime package."""

__version__ = "0.1.0"
```

- [ ] **Step 7: Run the import/package test**

Run:

```bash
python -m pip install -e .[dev]
pytest tests/test_imports.py -q
```

Expected: PASS.

- [ ] **Step 8: Commit**

Run:

```bash
git add .gitignore pyproject.toml environment.yml autotrading/__init__.py tests/test_imports.py .gitmodules TradingAgents
git commit -m "chore: add parent project skeleton"
```

## Task 2: Domain Models

**Files:**
- Create: `autotrading/domain.py`
- Create: `tests/test_domain_models.py`

- [ ] **Step 1: Write failing domain model tests**

Create `tests/test_domain_models.py`:

```python
from decimal import Decimal

import pytest
from pydantic import ValidationError

from autotrading.domain import (
    AccountSnapshot,
    Direction,
    FuturesInstrument,
    IntentAction,
    OffsetFlag,
    OrderIntent,
    OrderType,
    PositionSnapshot,
    RuntimeMode,
)


def test_order_intent_requires_positive_quantity():
    with pytest.raises(ValidationError):
        OrderIntent(
            instrument_id="UR609",
            action=IntentAction.OPEN_LONG,
            direction=Direction.LONG,
            offset=OffsetFlag.OPEN,
            quantity=0,
            order_type=OrderType.MARKET,
            reason="invalid zero quantity",
        )


def test_order_intent_serializes_decimal_price_as_string():
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=Decimal("1888"),
        reason="daily plan breakout",
    )

    dumped = intent.model_dump(mode="json")

    assert dumped["limit_price"] == "1888"
    assert dumped["action"] == "open_long"


def test_futures_instrument_defaults_to_zhengzhou_urea():
    instrument = FuturesInstrument.main_urea("UR609")

    assert instrument.exchange_id == "CZCE"
    assert instrument.product_id == "UR"
    assert instrument.instrument_id == "UR609"
    assert instrument.contract_multiplier == 20
    assert instrument.price_tick == Decimal("1")


def test_account_and_position_snapshots_support_long_short_state():
    account = AccountSnapshot(
        trading_day="2026-05-11",
        equity=Decimal("100000"),
        available=Decimal("80000"),
        margin_used=Decimal("20000"),
        daily_pnl=Decimal("-350"),
    )
    position = PositionSnapshot(
        instrument_id="UR609",
        long_qty=2,
        short_qty=1,
        long_available=1,
        short_available=1,
    )

    assert account.mode == RuntimeMode.PAPER
    assert position.net_qty == 1
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_domain_models.py -q
```

Expected: FAIL because `autotrading.domain` does not exist.

- [ ] **Step 3: Implement domain models**

Create `autotrading/domain.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class RuntimeMode(StrEnum):
    BACKTEST = "backtest"
    PAPER = "paper"
    CTP_SIM = "ctp_sim"
    LIVE = "live"


class Direction(StrEnum):
    LONG = "long"
    SHORT = "short"
    NONE = "none"


class OffsetFlag(StrEnum):
    OPEN = "open"
    CLOSE = "close"
    CLOSE_TODAY = "close_today"
    CLOSE_YESTERDAY = "close_yesterday"
    NONE = "none"


class IntentAction(StrEnum):
    OPEN_LONG = "open_long"
    OPEN_SHORT = "open_short"
    CLOSE_LONG = "close_long"
    CLOSE_SHORT = "close_short"
    REDUCE_LONG = "reduce_long"
    REDUCE_SHORT = "reduce_short"
    CANCEL_ORDER = "cancel_order"
    WAIT = "wait"
    EMERGENCY_STOP_RECOMMENDATION = "emergency_stop_recommendation"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(StrEnum):
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"


class Model(BaseModel):
    model_config = ConfigDict(
        use_enum_values=False,
        validate_assignment=True,
        json_encoders={Decimal: str},
    )


class FuturesInstrument(Model):
    instrument_id: str
    exchange_id: str = "CZCE"
    product_id: str = "UR"
    name: str = "Urea Futures"
    contract_multiplier: int = Field(gt=0)
    price_tick: Decimal = Field(gt=Decimal("0"))
    is_main_contract: bool = True

    @classmethod
    def main_urea(cls, instrument_id: str) -> "FuturesInstrument":
        return cls(
            instrument_id=instrument_id,
            exchange_id="CZCE",
            product_id="UR",
            name="ZCE Urea Main Contract",
            contract_multiplier=20,
            price_tick=Decimal("1"),
            is_main_contract=True,
        )


class AccountSnapshot(Model):
    trading_day: str
    equity: Decimal = Field(ge=Decimal("0"))
    available: Decimal = Field(ge=Decimal("0"))
    margin_used: Decimal = Field(ge=Decimal("0"))
    daily_pnl: Decimal = Decimal("0")
    mode: RuntimeMode = RuntimeMode.PAPER


class PositionSnapshot(Model):
    instrument_id: str
    long_qty: int = Field(default=0, ge=0)
    short_qty: int = Field(default=0, ge=0)
    long_available: int = Field(default=0, ge=0)
    short_available: int = Field(default=0, ge=0)
    long_avg_price: Decimal | None = None
    short_avg_price: Decimal | None = None

    @property
    def net_qty(self) -> int:
        return self.long_qty - self.short_qty


class OrderIntent(Model):
    intent_id: str = Field(default_factory=lambda: uuid4().hex)
    instrument_id: str
    action: IntentAction
    direction: Direction = Direction.NONE
    offset: OffsetFlag = OffsetFlag.NONE
    quantity: int = Field(ge=1)
    order_type: OrderType = OrderType.LIMIT
    limit_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = Field(min_length=1)
    source: str = "manual"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class OrderRecord(Model):
    order_id: str
    intent_id: str
    instrument_id: str
    action: IntentAction
    direction: Direction
    offset: OffsetFlag
    quantity: int = Field(ge=1)
    filled_quantity: int = Field(default=0, ge=0)
    order_type: OrderType
    limit_price: Decimal | None = None
    status: OrderStatus = OrderStatus.SUBMITTED
    reason: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TradeRecord(Model):
    trade_id: str
    order_id: str
    instrument_id: str
    direction: Direction
    offset: OffsetFlag
    quantity: int = Field(ge=1)
    price: Decimal = Field(gt=Decimal("0"))
    traded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
```

- [ ] **Step 4: Run domain tests**

Run:

```bash
pytest tests/test_domain_models.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add autotrading/domain.py tests/test_domain_models.py
git commit -m "feat: add futures domain models"
```

## Task 3: Event Model and JSONL Journal

**Files:**
- Create: `autotrading/events.py`
- Create: `autotrading/journal.py`
- Create: `tests/test_event_journal.py`

- [ ] **Step 1: Write failing journal tests**

Create `tests/test_event_journal.py`:

```python
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal


def test_journal_appends_and_reads_events(tmp_path):
    journal = JsonlEventJournal(tmp_path / "events.jsonl")
    event = Event(type=EventType.AGENT_DECISION, payload={"action": "wait"})

    journal.append(event)
    loaded = list(journal.read_all())

    assert loaded == [event]


def test_journal_filters_by_event_type(tmp_path):
    journal = JsonlEventJournal(tmp_path / "events.jsonl")
    journal.append(Event(type=EventType.MARKET, payload={"last_price": "1888"}))
    journal.append(Event(type=EventType.RISK_REJECTED, payload={"reason": "limit"}))

    rejected = list(journal.read_by_type(EventType.RISK_REJECTED))

    assert len(rejected) == 1
    assert rejected[0].payload["reason"] == "limit"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_event_journal.py -q
```

Expected: FAIL because `autotrading.events` and `autotrading.journal` do not exist.

- [ ] **Step 3: Implement event model**

Create `autotrading/events.py`:

```python
from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class EventType(StrEnum):
    MARKET = "market"
    ACCOUNT = "account"
    POSITION = "position"
    ORDER = "order"
    TRADE = "trade"
    AGENT_DECISION = "agent_decision"
    RISK_APPROVED = "risk_approved"
    RISK_REJECTED = "risk_rejected"
    REPORT_WRITTEN = "report_written"


class Event(BaseModel):
    event_id: str = Field(default_factory=lambda: uuid4().hex)
    type: EventType
    payload: dict[str, Any]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
```

- [ ] **Step 4: Implement JSONL journal**

Create `autotrading/journal.py`:

```python
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from autotrading.events import Event, EventType


class JsonlEventJournal:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def append(self, event: Event) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(event.model_dump_json() + "\n")

    def read_all(self) -> Iterator[Event]:
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped:
                    yield Event.model_validate(json.loads(stripped))

    def read_by_type(self, event_type: EventType) -> Iterator[Event]:
        for event in self.read_all():
            if event.type == event_type:
                yield event
```

- [ ] **Step 5: Run journal tests**

Run:

```bash
pytest tests/test_event_journal.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

Run:

```bash
git add autotrading/events.py autotrading/journal.py tests/test_event_journal.py
git commit -m "feat: add replayable event journal"
```

## Task 4: Hard Risk Gateway

**Files:**
- Create: `autotrading/risk.py`
- Create: `tests/test_risk_gateway.py`

- [ ] **Step 1: Write failing risk tests**

Create `tests/test_risk_gateway.py`:

```python
from decimal import Decimal

from autotrading.domain import AccountSnapshot, Direction, IntentAction, OffsetFlag, OrderIntent
from autotrading.risk import RiskGateway, RiskLimits


def make_open_long(quantity: int = 1) -> OrderIntent:
    return OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=quantity,
        reason="test open long",
    )


def test_live_mode_without_explicit_unlock_is_rejected():
    gateway = RiskGateway(
        limits=RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=1,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=1,
            live_unlocked=False,
            allowed_instruments={"UR609"},
        )
    )

    decision = gateway.evaluate(
        make_open_long(),
        account=AccountSnapshot(
            trading_day="2026-05-11",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("0"),
            daily_pnl=Decimal("0"),
        ),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        mode="live",
    )

    assert not decision.approved
    assert "live mode is locked" in decision.reasons


def test_order_over_max_long_qty_is_rejected():
    gateway = RiskGateway(
        limits=RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=1,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            live_unlocked=True,
            allowed_instruments={"UR609"},
        )
    )

    decision = gateway.evaluate(
        make_open_long(quantity=2),
        account=AccountSnapshot(
            trading_day="2026-05-11",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("0"),
            daily_pnl=Decimal("0"),
        ),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        mode="paper",
    )

    assert not decision.approved
    assert "max long quantity exceeded" in decision.reasons


def test_paper_order_within_limits_is_approved():
    gateway = RiskGateway(
        limits=RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=2,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            live_unlocked=False,
            allowed_instruments={"UR609"},
        )
    )

    decision = gateway.evaluate(
        make_open_long(quantity=1),
        account=AccountSnapshot(
            trading_day="2026-05-11",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("0"),
            daily_pnl=Decimal("0"),
        ),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        mode="paper",
    )

    assert decision.approved
    assert decision.reasons == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_risk_gateway.py -q
```

Expected: FAIL because `autotrading.risk` does not exist.

- [ ] **Step 3: Implement risk gateway**

Create `autotrading/risk.py`:

```python
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from autotrading.domain import AccountSnapshot, IntentAction, OrderIntent


class RiskLimits(BaseModel):
    max_daily_loss: Decimal = Field(gt=Decimal("0"))
    max_long_qty: int = Field(ge=0)
    max_short_qty: int = Field(ge=0)
    max_margin_used: Decimal = Field(ge=Decimal("0"))
    max_orders_per_day: int = Field(ge=0)
    live_unlocked: bool = False
    allowed_instruments: set[str] = Field(default_factory=set)
    kill_switch_active: bool = False


class RiskDecision(BaseModel):
    approved: bool
    reasons: list[str] = Field(default_factory=list)


class RiskGateway:
    def __init__(self, limits: RiskLimits):
        self.limits = limits

    def evaluate(
        self,
        intent: OrderIntent,
        *,
        account: AccountSnapshot,
        current_long_qty: int,
        current_short_qty: int,
        orders_today: int,
        mode: str,
    ) -> RiskDecision:
        reasons: list[str] = []

        if self.limits.kill_switch_active:
            reasons.append("kill switch is active")

        if mode == "live" and not self.limits.live_unlocked:
            reasons.append("live mode is locked")

        if intent.instrument_id not in self.limits.allowed_instruments:
            reasons.append("instrument is not allowed")

        if account.daily_pnl <= -self.limits.max_daily_loss:
            reasons.append("daily loss limit exceeded")

        if account.margin_used > self.limits.max_margin_used:
            reasons.append("max margin used exceeded")

        if orders_today >= self.limits.max_orders_per_day:
            reasons.append("max orders per day exceeded")

        if intent.action == IntentAction.OPEN_LONG:
            if current_long_qty + intent.quantity > self.limits.max_long_qty:
                reasons.append("max long quantity exceeded")
        elif intent.action == IntentAction.OPEN_SHORT:
            if current_short_qty + intent.quantity > self.limits.max_short_qty:
                reasons.append("max short quantity exceeded")

        return RiskDecision(approved=not reasons, reasons=reasons)
```

- [ ] **Step 4: Run risk tests**

Run:

```bash
pytest tests/test_risk_gateway.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

Run:

```bash
git add autotrading/risk.py tests/test_risk_gateway.py
git commit -m "feat: add hard risk gateway"
```

## Task 5: Paper Broker Adapter

**Files:**
- Create: `autotrading/broker/__init__.py`
- Create: `autotrading/broker/base.py`
- Create: `autotrading/broker/paper.py`
- Create: `tests/test_paper_broker.py`

- [ ] **Step 1: Write failing paper broker tests**

Create `tests/test_paper_broker.py`:

```python
from decimal import Decimal

from autotrading.broker.paper import PaperBrokerAdapter
from autotrading.domain import Direction, IntentAction, OffsetFlag, OrderIntent, OrderStatus, OrderType


def test_paper_broker_fills_market_order_immediately():
    broker = PaperBrokerAdapter(last_prices={"UR609": Decimal("1888")})
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.MARKET,
        reason="test fill",
    )

    order = broker.submit_order(intent)
    trades = broker.query_trades()

    assert order.status == OrderStatus.FILLED
    assert order.filled_quantity == 1
    assert len(trades) == 1
    assert trades[0].price == Decimal("1888")


def test_paper_broker_rejects_order_without_market_price():
    broker = PaperBrokerAdapter()
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.MARKET,
        reason="missing price",
    )

    order = broker.submit_order(intent)

    assert order.status == OrderStatus.REJECTED
    assert order.reason == "missing last price for paper fill"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_paper_broker.py -q
```

Expected: FAIL because broker modules do not exist.

- [ ] **Step 3: Implement broker protocol**

Create `autotrading/broker/__init__.py`:

```python
"""Broker adapter implementations."""
```

Create `autotrading/broker/base.py`:

```python
from __future__ import annotations

from typing import Protocol

from autotrading.domain import AccountSnapshot, OrderIntent, OrderRecord, PositionSnapshot, TradeRecord


class BrokerAdapter(Protocol):
    def connect(self) -> None: ...

    def disconnect(self) -> None: ...

    def query_account(self) -> AccountSnapshot: ...

    def query_positions(self) -> list[PositionSnapshot]: ...

    def query_orders(self) -> list[OrderRecord]: ...

    def query_trades(self) -> list[TradeRecord]: ...

    def submit_order(self, intent: OrderIntent) -> OrderRecord: ...

    def cancel_order(self, order_id: str) -> OrderRecord | None: ...
```

- [ ] **Step 4: Implement paper broker**

Create `autotrading/broker/paper.py`:

```python
from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from autotrading.domain import (
    AccountSnapshot,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    PositionSnapshot,
    TradeRecord,
)


class PaperBrokerAdapter:
    def __init__(self, last_prices: dict[str, Decimal] | None = None):
        self.last_prices = last_prices or {}
        self._orders: list[OrderRecord] = []
        self._trades: list[TradeRecord] = []
        self._connected = False

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def query_account(self) -> AccountSnapshot:
        return AccountSnapshot(
            trading_day="paper",
            equity=Decimal("100000"),
            available=Decimal("100000"),
            margin_used=Decimal("0"),
            daily_pnl=Decimal("0"),
        )

    def query_positions(self) -> list[PositionSnapshot]:
        return []

    def query_orders(self) -> list[OrderRecord]:
        return list(self._orders)

    def query_trades(self) -> list[TradeRecord]:
        return list(self._trades)

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        order = OrderRecord(
            order_id=uuid4().hex,
            intent_id=intent.intent_id,
            instrument_id=intent.instrument_id,
            action=intent.action,
            direction=intent.direction,
            offset=intent.offset,
            quantity=intent.quantity,
            order_type=intent.order_type,
            limit_price=intent.limit_price,
            reason=intent.reason,
        )

        fill_price = intent.limit_price or self.last_prices.get(intent.instrument_id)
        if fill_price is None:
            order.status = OrderStatus.REJECTED
            order.reason = "missing last price for paper fill"
            self._orders.append(order)
            return order

        order.status = OrderStatus.FILLED
        order.filled_quantity = intent.quantity
        trade = TradeRecord(
            trade_id=uuid4().hex,
            order_id=order.order_id,
            instrument_id=intent.instrument_id,
            direction=intent.direction,
            offset=intent.offset,
            quantity=intent.quantity,
            price=fill_price,
        )
        self._orders.append(order)
        self._trades.append(trade)
        return order

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        for order in self._orders:
            if order.order_id == order_id and order.status == OrderStatus.SUBMITTED:
                order.status = OrderStatus.CANCELED
                return order
        return None
```

- [ ] **Step 5: Run paper broker tests**

Run:

```bash
pytest tests/test_paper_broker.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

Run:

```bash
git add autotrading/broker tests/test_paper_broker.py
git commit -m "feat: add paper broker adapter"
```

## Task 6: TradingAgents Futures Schema Bridge

**Files:**
- Create: `TradingAgents/tradingagents/futures_schemas.py`
- Create: `autotrading/agents/__init__.py`
- Create: `autotrading/agents/tradingagents_bridge.py`
- Create: `tests/test_tradingagents_bridge.py`

- [ ] **Step 1: Write failing bridge tests**

Create `tests/test_tradingagents_bridge.py`:

```python
from decimal import Decimal

from autotrading.agents.tradingagents_bridge import convert_futures_intent
from autotrading.domain import Direction, IntentAction, OffsetFlag
from tradingagents.futures_schemas import FuturesAction, FuturesOrderIntent


def test_convert_tradingagents_futures_intent_to_runtime_intent():
    ta_intent = FuturesOrderIntent(
        instrument_id="UR609",
        action=FuturesAction.OPEN_LONG,
        quantity=1,
        limit_price=Decimal("1888"),
        stop_loss=Decimal("1860"),
        take_profit=Decimal("1920"),
        confidence=0.72,
        reason="breakout confirmed by daily plan",
    )

    runtime_intent = convert_futures_intent(ta_intent, source="daily_graph")

    assert runtime_intent.action == IntentAction.OPEN_LONG
    assert runtime_intent.direction == Direction.LONG
    assert runtime_intent.offset == OffsetFlag.OPEN
    assert runtime_intent.limit_price == Decimal("1888")
    assert runtime_intent.source == "daily_graph"
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_tradingagents_bridge.py -q
```

Expected: FAIL because futures schemas and bridge do not exist.

- [ ] **Step 3: Add minimal futures schemas inside TradingAgents**

Create `TradingAgents/tradingagents/futures_schemas.py`:

```python
from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field


class FuturesAction(StrEnum):
    OPEN_LONG = "open_long"
    OPEN_SHORT = "open_short"
    CLOSE_LONG = "close_long"
    CLOSE_SHORT = "close_short"
    REDUCE_LONG = "reduce_long"
    REDUCE_SHORT = "reduce_short"
    CANCEL_ORDER = "cancel_order"
    WAIT = "wait"
    EMERGENCY_STOP_RECOMMENDATION = "emergency_stop_recommendation"


class FuturesOrderIntent(BaseModel):
    instrument_id: str
    action: FuturesAction
    quantity: int = Field(ge=1)
    limit_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = Field(min_length=1)
```

- [ ] **Step 4: Add bridge package and converter**

Create `autotrading/agents/__init__.py`:

```python
"""Agent integration helpers."""
```

Create `autotrading/agents/tradingagents_bridge.py`:

```python
from __future__ import annotations

from autotrading.domain import Direction, IntentAction, OffsetFlag, OrderIntent, OrderType
from tradingagents.futures_schemas import FuturesAction, FuturesOrderIntent


_ACTION_MAP: dict[FuturesAction, tuple[IntentAction, Direction, OffsetFlag]] = {
    FuturesAction.OPEN_LONG: (IntentAction.OPEN_LONG, Direction.LONG, OffsetFlag.OPEN),
    FuturesAction.OPEN_SHORT: (IntentAction.OPEN_SHORT, Direction.SHORT, OffsetFlag.OPEN),
    FuturesAction.CLOSE_LONG: (IntentAction.CLOSE_LONG, Direction.SHORT, OffsetFlag.CLOSE),
    FuturesAction.CLOSE_SHORT: (IntentAction.CLOSE_SHORT, Direction.LONG, OffsetFlag.CLOSE),
    FuturesAction.REDUCE_LONG: (IntentAction.REDUCE_LONG, Direction.SHORT, OffsetFlag.CLOSE),
    FuturesAction.REDUCE_SHORT: (IntentAction.REDUCE_SHORT, Direction.LONG, OffsetFlag.CLOSE),
    FuturesAction.CANCEL_ORDER: (IntentAction.CANCEL_ORDER, Direction.NONE, OffsetFlag.NONE),
    FuturesAction.WAIT: (IntentAction.WAIT, Direction.NONE, OffsetFlag.NONE),
    FuturesAction.EMERGENCY_STOP_RECOMMENDATION: (
        IntentAction.EMERGENCY_STOP_RECOMMENDATION,
        Direction.NONE,
        OffsetFlag.NONE,
    ),
}


def convert_futures_intent(intent: FuturesOrderIntent, *, source: str) -> OrderIntent:
    action, direction, offset = _ACTION_MAP[intent.action]
    return OrderIntent(
        instrument_id=intent.instrument_id,
        action=action,
        direction=direction,
        offset=offset,
        quantity=intent.quantity,
        order_type=OrderType.LIMIT if intent.limit_price is not None else OrderType.MARKET,
        limit_price=intent.limit_price,
        stop_loss=intent.stop_loss,
        take_profit=intent.take_profit,
        confidence=intent.confidence,
        reason=intent.reason,
        source=source,
    )
```

- [ ] **Step 5: Run bridge tests**

Run:

```bash
pytest tests/test_tradingagents_bridge.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit submodule schema**

Run inside the submodule:

```bash
cd TradingAgents
git add tradingagents/futures_schemas.py
git commit -m "feat: add futures order intent schema"
cd ..
```

- [ ] **Step 7: Commit parent bridge and submodule pointer**

Run:

```bash
git add autotrading/agents tests/test_tradingagents_bridge.py TradingAgents
git commit -m "feat: bridge TradingAgents futures intents"
```

## Task 7: Reporting and CLI Paper Demo

**Files:**
- Create: `autotrading/reporting.py`
- Create: `autotrading/cli.py`
- Create: `tests/test_reporting_cli.py`

- [ ] **Step 1: Write failing report and CLI tests**

Create `tests/test_reporting_cli.py`:

```python
from pathlib import Path

from typer.testing import CliRunner

from autotrading.cli import app
from autotrading.events import Event, EventType
from autotrading.reporting import write_daily_report


def test_write_daily_report_creates_markdown_and_json(tmp_path):
    events = [Event(type=EventType.AGENT_DECISION, payload={"action": "open_long"})]

    outputs = write_daily_report(
        report_dir=tmp_path,
        trading_day="2026-05-11",
        instrument_id="UR609",
        mode="paper",
        events=events,
    )

    assert outputs.markdown_path.exists()
    assert outputs.json_path.exists()
    assert "UR609" in outputs.markdown_path.read_text(encoding="utf-8")


def test_paper_demo_cli_runs_and_writes_outputs(tmp_path):
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "paper-demo",
            "--output-dir",
            str(tmp_path),
            "--instrument-id",
            "UR609",
            "--price",
            "1888",
        ],
    )

    assert result.exit_code == 0
    assert "paper demo complete" in result.stdout
    assert (Path(tmp_path) / "events.jsonl").exists()
```

- [ ] **Step 2: Run tests to verify they fail**

Run:

```bash
pytest tests/test_reporting_cli.py -q
```

Expected: FAIL because reporting and CLI modules do not exist.

- [ ] **Step 3: Implement report writer**

Create `autotrading/reporting.py`:

```python
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from autotrading.events import Event


class ReportOutputs(BaseModel):
    markdown_path: Path
    json_path: Path


def write_daily_report(
    *,
    report_dir: str | Path,
    trading_day: str,
    instrument_id: str,
    mode: str,
    events: list[Event],
) -> ReportOutputs:
    report_path = Path(report_dir)
    report_path.mkdir(parents=True, exist_ok=True)
    stem = f"{trading_day}-{instrument_id}-{mode}"
    markdown_path = report_path / f"{stem}.md"
    json_path = report_path / f"{stem}.json"

    lines = [
        f"# AutoTrading Daily Report: {instrument_id}",
        "",
        f"- Trading day: {trading_day}",
        f"- Mode: {mode}",
        f"- Event count: {len(events)}",
        "",
        "## Events",
    ]
    for event in events:
        lines.append(f"- `{event.type.value}`: `{event.event_id}`")

    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "trading_day": trading_day,
                "instrument_id": instrument_id,
                "mode": mode,
                "events": [event.model_dump(mode="json") for event in events],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return ReportOutputs(markdown_path=markdown_path, json_path=json_path)
```

- [ ] **Step 4: Implement CLI**

Create `autotrading/cli.py`:

```python
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import typer

from autotrading.agents.tradingagents_bridge import convert_futures_intent
from autotrading.broker.paper import PaperBrokerAdapter
from autotrading.domain import AccountSnapshot
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.reporting import write_daily_report
from autotrading.risk import RiskGateway, RiskLimits
from tradingagents.futures_schemas import FuturesAction, FuturesOrderIntent

app = typer.Typer(help="AutoTrading CLI")


@app.command()
def doctor() -> None:
    typer.echo("autotrading environment ok")


@app.command("paper-demo")
def paper_demo(
    output_dir: Path = typer.Option(Path("run/paper-demo"), help="Output directory"),
    instrument_id: str = typer.Option("UR609", help="Urea futures contract"),
    price: Decimal = typer.Option(Decimal("1888"), help="Paper last price"),
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    journal = JsonlEventJournal(output_dir / "events.jsonl")

    ta_intent = FuturesOrderIntent(
        instrument_id=instrument_id,
        action=FuturesAction.OPEN_LONG,
        quantity=1,
        limit_price=price,
        confidence=0.5,
        reason="phase 1 paper demo intent",
    )
    intent = convert_futures_intent(ta_intent, source="paper_demo")
    decision_event = Event(type=EventType.AGENT_DECISION, payload=intent.model_dump(mode="json"))
    journal.append(decision_event)

    account = AccountSnapshot(
        trading_day="paper",
        equity=Decimal("100000"),
        available=Decimal("100000"),
        margin_used=Decimal("0"),
        daily_pnl=Decimal("0"),
    )
    risk = RiskGateway(
        RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=1,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            live_unlocked=False,
            allowed_instruments={instrument_id},
        )
    )
    risk_decision = risk.evaluate(
        intent,
        account=account,
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        mode="paper",
    )
    journal.append(
        Event(
            type=EventType.RISK_APPROVED if risk_decision.approved else EventType.RISK_REJECTED,
            payload=risk_decision.model_dump(mode="json"),
        )
    )
    if not risk_decision.approved:
        raise typer.Exit(code=2)

    broker = PaperBrokerAdapter(last_prices={instrument_id: price})
    order = broker.submit_order(intent)
    journal.append(Event(type=EventType.ORDER, payload=order.model_dump(mode="json")))
    for trade in broker.query_trades():
        journal.append(Event(type=EventType.TRADE, payload=trade.model_dump(mode="json")))

    events = list(journal.read_all())
    outputs = write_daily_report(
        report_dir=output_dir / "reports",
        trading_day="paper",
        instrument_id=instrument_id,
        mode="paper",
        events=events,
    )
    journal.append(
        Event(
            type=EventType.REPORT_WRITTEN,
            payload={
                "markdown_path": str(outputs.markdown_path),
                "json_path": str(outputs.json_path),
            },
        )
    )
    typer.echo(f"paper demo complete: {output_dir}")


if __name__ == "__main__":
    app()
```

- [ ] **Step 5: Run report and CLI tests**

Run:

```bash
pytest tests/test_reporting_cli.py -q
```

Expected: PASS.

- [ ] **Step 6: Commit**

Run:

```bash
git add autotrading/reporting.py autotrading/cli.py tests/test_reporting_cli.py
git commit -m "feat: add paper demo reporting cli"
```

## Task 8: Miniconda Run Scripts and Full Verification

**Files:**
- Create: `scripts/bootstrap-conda.sh`
- Create: `scripts/autotrading`

- [ ] **Step 1: Add bootstrap script**

Create `scripts/bootstrap-conda.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_NAME="${AUTOTRADING_CONDA_ENV:-autotrading}"

if ! command -v conda >/dev/null 2>&1; then
  echo "conda is required. Install Miniconda or ensure conda is on PATH." >&2
  exit 1
fi

if conda env list | awk '{print $1}' | grep -qx "$ENV_NAME"; then
  conda env update -n "$ENV_NAME" -f "$ROOT_DIR/environment.yml" --prune
else
  conda env create -n "$ENV_NAME" -f "$ROOT_DIR/environment.yml"
fi

echo "Conda environment ready: $ENV_NAME"
```

- [ ] **Step 2: Add CLI runner script**

Create `scripts/autotrading`:

```bash
#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_NAME="${AUTOTRADING_CONDA_ENV:-autotrading}"

cd "$ROOT_DIR"
exec conda run --no-capture-output -n "$ENV_NAME" python -m autotrading.cli "$@"
```

- [ ] **Step 3: Make scripts executable**

Run:

```bash
chmod +x scripts/bootstrap-conda.sh scripts/autotrading
```

- [ ] **Step 4: Run full test suite**

Run:

```bash
pytest -q
```

Expected: all tests PASS.

- [ ] **Step 5: Run CLI doctor**

Run:

```bash
python -m autotrading.cli doctor
```

Expected output includes:

```text
autotrading environment ok
```

- [ ] **Step 6: Run CLI paper demo**

Run:

```bash
python -m autotrading.cli paper-demo --output-dir run/paper-demo --instrument-id UR609 --price 1888
```

Expected output includes:

```text
paper demo complete
```

Expected files:

```text
run/paper-demo/events.jsonl
run/paper-demo/reports/paper-UR609-paper.md
run/paper-demo/reports/paper-UR609-paper.json
```

- [ ] **Step 7: Commit**

Run:

```bash
git add scripts/bootstrap-conda.sh scripts/autotrading
git commit -m "chore: add conda run scripts"
```

## Self-Review Checklist

- Spec coverage: Phase 1 covers parent environment, contracts, event journal, paper adapter, hard risk gateway, minimal TradingAgents futures schema bridge, and Markdown/JSON report stub. Live CTP, full futures analysts, standard backtest mechanics, and live unlock flow are explicitly later phases.
- Red-flag scan: plan contains no unresolved implementation gaps.
- Type consistency: `OrderIntent`, `FuturesOrderIntent`, `RiskGateway`, `PaperBrokerAdapter`, and report/CLI tests use the same field names across tasks.
