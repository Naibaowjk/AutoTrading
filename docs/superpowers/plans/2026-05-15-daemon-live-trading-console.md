# Daemon Live Trading Console Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a background SimNow auto-trading service with a persistent live trading console, real CTP order/cancel flow, historical records, PnL calendar, and daily review reports.

**Architecture:** Add a daemon layer around the existing SimNow runtime. The daemon owns CTP, TradingAgents, risk, execution, SQLite persistence, and the Web control API; the Web UI reads from the store and sends operator commands back into the daemon instead of holding trading state itself.

**Tech Stack:** Python 3.11, Typer, FastAPI, uvicorn, sqlite3 stdlib, pydantic v2, pytest, existing openctp adapter, existing TradingAgents submodule.

---

## Spec Reference

Implement [2026-05-15-daemon-live-trading-console-design.md](/Users/wengjiakang/Documents/project/AutoTrading/docs/superpowers/specs/2026-05-15-daemon-live-trading-console-design.md:1).

## File Structure

- Create `autotrading/store/__init__.py`: persistence package exports.
- Create `autotrading/store/schema.py`: SQLite migrations and schema versioning.
- Create `autotrading/store/repository.py`: typed read/write operations for events, account, positions, orders, trades, decisions, risk, reports, reviews, service status, and operator commands.
- Create `autotrading/store/position_lots.py`: local position lot ledger, unrealized PnL, holding duration, profit duration, max profit, drawdown.
- Create `autotrading/runtime/daemon.py`: long-running daemon app that wires config, broker, LLM runners, risk, store, journal, reports, and Web app.
- Create `autotrading/runtime/control.py`: operator command models for pause/resume/manual order/cancel/cancel-all and command result objects.
- Create `autotrading/runtime/daemon_manager.py`: PID file, background process start/stop/status/open/logs, macOS launchd install/uninstall.
- Modify `autotrading/runtime/orchestrator.py`: expose pause/resume state, manual order submission, cancel helpers, and persistence hooks.
- Modify `autotrading/domain.py`: add timestamps and message fields needed by open orders and lot metrics.
- Modify `autotrading/events.py`: add operator command and daemon lifecycle event types.
- Modify `autotrading/config.py`: add `database_path`, `pid_dir`, `daemon_log_dir`, `auto_open_web`, and `enable_trading_controls`.
- Modify `autotrading/web/app.py`: replace static status page with dashboard, API routes, and operator command routes.
- Modify `autotrading/cli.py`: add `daemon` Typer subcommands and make `web-serve` optionally read the store.
- Modify `autotrading/reporting.py`: generate daily review and richer trading report from store data.
- Modify `config/runtime.example.yml`: document new runtime defaults.
- Modify `README.md`: Chinese operating guide for daemon usage.
- Add tests listed below; every task has a focused pytest command.

## Implementation Tasks

### Task 1: Runtime Config Defaults

**Files:**
- Modify: `autotrading/config.py`
- Modify: `config/runtime.example.yml`
- Test: `tests/test_runtime_config.py`

- [ ] **Step 1: Write failing config test**

Add this test to `tests/test_runtime_config.py`:

```python
from autotrading.config import RuntimeConfig


def test_runtime_config_has_daemon_persistence_defaults() -> None:
    config = RuntimeConfig()

    assert config.web_host == "127.0.0.1"
    assert config.web_port == 8765
    assert config.database_path == "data/autotrading.db"
    assert config.pid_dir == "data/daemon"
    assert config.daemon_log_dir == "logs"
    assert config.auto_open_web is True
    assert config.enable_trading_controls is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_runtime_config.py::test_runtime_config_has_daemon_persistence_defaults -v`

Expected: FAIL with `AttributeError` or pydantic field validation error for `database_path`.

- [ ] **Step 3: Add fields to `RuntimeConfig`**

In `autotrading/config.py`, extend `RuntimeConfig`:

```python
class RuntimeConfig(BaseModel):
    timezone: str = Field(default="Asia/Shanghai", min_length=1)
    daily_research_time: str = Field(default="08:30", min_length=1)
    intraday_trigger_interval_seconds: int = Field(default=60, ge=1)
    web_host: str = Field(default="127.0.0.1", min_length=1)
    web_port: int = Field(default=8765, ge=1, le=65535)
    log_dir: str = Field(default="logs", min_length=1)
    run_dir: str = Field(default="run/live", min_length=1)
    database_path: str = Field(default="data/autotrading.db", min_length=1)
    pid_dir: str = Field(default="data/daemon", min_length=1)
    daemon_log_dir: str = Field(default="logs", min_length=1)
    auto_open_web: bool = True
    enable_trading_controls: bool = True
```

Update `config/runtime.example.yml` with matching keys:

```yaml
timezone: Asia/Shanghai
daily_research_time: "08:30"
intraday_trigger_interval_seconds: 60
web_host: 127.0.0.1
web_port: 8765
log_dir: logs
run_dir: run/live
database_path: data/autotrading.db
pid_dir: data/daemon
daemon_log_dir: logs
auto_open_web: true
enable_trading_controls: true
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_runtime_config.py::test_runtime_config_has_daemon_persistence_defaults -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/config.py config/runtime.example.yml tests/test_runtime_config.py
git commit -m "feat: add daemon runtime config"
```

### Task 2: SQLite Schema and Repository

**Files:**
- Create: `autotrading/store/__init__.py`
- Create: `autotrading/store/schema.py`
- Create: `autotrading/store/repository.py`
- Test: `tests/test_store_repository.py`

- [ ] **Step 1: Write failing repository tests**

Create `tests/test_store_repository.py`:

```python
from decimal import Decimal

from autotrading.domain import AccountSnapshot, OrderStatus, RuntimeMode
from autotrading.events import Event, EventType
from autotrading.store.repository import TradingStore


def test_store_initializes_schema_and_round_trips_core_events(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    event = Event(type=EventType.ACCOUNT, payload={"trading_day": "20260515"})

    store.append_event(event)
    store.save_account_snapshot(
        AccountSnapshot(
            trading_day="20260515",
            equity=Decimal("20500000"),
            available=Decimal("20400000"),
            margin_used=Decimal("100000"),
            daily_pnl=Decimal("1200"),
            mode=RuntimeMode.CTP_SIM,
        )
    )

    assert store.list_events(limit=5)[0].event_id == event.event_id
    latest = store.latest_account()
    assert latest is not None
    assert latest.equity == Decimal("20500000")
    assert latest.mode == RuntimeMode.CTP_SIM


def test_store_records_service_status_and_open_orders(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    store.upsert_service_status(
        service_name="daemon",
        status="running",
        web_url="http://localhost:8765",
        pid=123,
        last_error=None,
    )
    store.upsert_order(
        {
            "order_id": "order-1",
            "intent_id": "intent-1",
            "instrument_id": "UR609",
            "direction": "long",
            "offset": "open",
            "action": "open_long",
            "quantity": 1,
            "filled_quantity": 0,
            "order_type": "limit",
            "limit_price": "1909",
            "status": OrderStatus.SUBMITTED.value,
            "reason": "submitted",
            "created_at": "2026-05-15T09:30:00+08:00",
        }
    )

    status = store.get_service_status()
    assert status["status"] == "running"
    assert status["pid"] == 123
    assert [order["order_id"] for order in store.list_open_orders()] == ["order-1"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_store_repository.py -v`

Expected: FAIL with `ModuleNotFoundError: No module named 'autotrading.store'`.

- [ ] **Step 3: Create schema migrations**

Create `autotrading/store/schema.py`:

```python
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS schema_version (
        version INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS event_log (
        event_id TEXT PRIMARY KEY,
        type TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS service_status (
        service_name TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        web_url TEXT,
        pid INTEGER,
        last_error TEXT,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS account_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trading_day TEXT NOT NULL,
        equity TEXT NOT NULL,
        available TEXT NOT NULL,
        margin_used TEXT NOT NULL,
        daily_pnl TEXT NOT NULL,
        mode TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS position_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        instrument_id TEXT NOT NULL,
        long_qty INTEGER NOT NULL,
        short_qty INTEGER NOT NULL,
        long_available INTEGER NOT NULL,
        short_available INTEGER NOT NULL,
        long_avg_price TEXT,
        short_avg_price TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS orders (
        order_id TEXT PRIMARY KEY,
        intent_id TEXT NOT NULL,
        broker_order_ref TEXT,
        front_id INTEGER,
        session_id INTEGER,
        exchange_order_id TEXT,
        instrument_id TEXT NOT NULL,
        action TEXT NOT NULL,
        direction TEXT NOT NULL,
        offset TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        filled_quantity INTEGER NOT NULL,
        order_type TEXT NOT NULL,
        limit_price TEXT,
        status TEXT NOT NULL,
        reason TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS trades (
        trade_id TEXT PRIMARY KEY,
        order_id TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        direction TEXT NOT NULL,
        offset TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        price TEXT NOT NULL,
        traded_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trading_day TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        report_type TEXT NOT NULL,
        markdown_path TEXT NOT NULL,
        json_path TEXT,
        run_id TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS operator_commands (
        command_id TEXT PRIMARY KEY,
        command_type TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        status TEXT NOT NULL,
        result_json TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
]


def connect_database(path: str | Path) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    initialize_schema(connection)
    return connection


def initialize_schema(connection: sqlite3.Connection) -> None:
    with connection:
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)
        row = connection.execute("SELECT version FROM schema_version LIMIT 1").fetchone()
        if row is None:
            connection.execute("INSERT INTO schema_version(version) VALUES (?)", (SCHEMA_VERSION,))
```

- [ ] **Step 4: Create repository implementation**

Create `autotrading/store/repository.py`:

```python
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from autotrading.domain import AccountSnapshot, OrderStatus, RuntimeMode
from autotrading.events import Event
from autotrading.store.schema import connect_database


class TradingStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.connection = connect_database(self.path)

    def append_event(self, event: Event) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT OR REPLACE INTO event_log(event_id, type, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.type.value,
                    json.dumps(event.payload, ensure_ascii=False),
                    event.created_at.isoformat(),
                ),
            )

    def list_events(self, *, limit: int = 100) -> list[Event]:
        rows = self.connection.execute(
            """
            SELECT event_id, type, payload_json, created_at
            FROM event_log
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            Event(
                event_id=row["event_id"],
                type=row["type"],
                payload=json.loads(row["payload_json"]),
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def save_account_snapshot(self, account: AccountSnapshot) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO account_snapshots(
                    trading_day, equity, available, margin_used, daily_pnl, mode
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    account.trading_day,
                    str(account.equity),
                    str(account.available),
                    str(account.margin_used),
                    str(account.daily_pnl),
                    account.mode.value,
                ),
            )

    def latest_account(self) -> AccountSnapshot | None:
        row = self.connection.execute(
            """
            SELECT trading_day, equity, available, margin_used, daily_pnl, mode
            FROM account_snapshots
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None
        return AccountSnapshot(
            trading_day=row["trading_day"],
            equity=Decimal(row["equity"]),
            available=Decimal(row["available"]),
            margin_used=Decimal(row["margin_used"]),
            daily_pnl=Decimal(row["daily_pnl"]),
            mode=RuntimeMode(row["mode"]),
        )

    def upsert_service_status(
        self,
        *,
        service_name: str,
        status: str,
        web_url: str | None,
        pid: int | None,
        last_error: str | None,
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO service_status(service_name, status, web_url, pid, last_error, updated_at)
                VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(service_name) DO UPDATE SET
                    status=excluded.status,
                    web_url=excluded.web_url,
                    pid=excluded.pid,
                    last_error=excluded.last_error,
                    updated_at=CURRENT_TIMESTAMP
                """,
                (service_name, status, web_url, pid, last_error),
            )

    def get_service_status(self) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT service_name, status, web_url, pid, last_error, updated_at FROM service_status WHERE service_name = ?",
            ("daemon",),
        ).fetchone()
        return dict(row) if row is not None else {"service_name": "daemon", "status": "stopped"}

    def upsert_order(self, order: dict[str, Any]) -> None:
        values = {
            "order_id": order["order_id"],
            "intent_id": order["intent_id"],
            "broker_order_ref": order.get("broker_order_ref"),
            "front_id": order.get("front_id"),
            "session_id": order.get("session_id"),
            "exchange_order_id": order.get("exchange_order_id"),
            "instrument_id": order["instrument_id"],
            "action": order["action"],
            "direction": order["direction"],
            "offset": order["offset"],
            "quantity": int(order["quantity"]),
            "filled_quantity": int(order.get("filled_quantity", 0)),
            "order_type": order["order_type"],
            "limit_price": order.get("limit_price"),
            "status": order["status"],
            "reason": order["reason"],
            "created_at": order["created_at"],
        }
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO orders(
                    order_id, intent_id, broker_order_ref, front_id, session_id,
                    exchange_order_id, instrument_id, action, direction, offset,
                    quantity, filled_quantity, order_type, limit_price, status,
                    reason, created_at, updated_at
                )
                VALUES (
                    :order_id, :intent_id, :broker_order_ref, :front_id, :session_id,
                    :exchange_order_id, :instrument_id, :action, :direction, :offset,
                    :quantity, :filled_quantity, :order_type, :limit_price, :status,
                    :reason, :created_at, CURRENT_TIMESTAMP
                )
                ON CONFLICT(order_id) DO UPDATE SET
                    broker_order_ref=excluded.broker_order_ref,
                    front_id=excluded.front_id,
                    session_id=excluded.session_id,
                    exchange_order_id=excluded.exchange_order_id,
                    filled_quantity=excluded.filled_quantity,
                    status=excluded.status,
                    reason=excluded.reason,
                    updated_at=CURRENT_TIMESTAMP
                """,
                values,
            )

    def list_open_orders(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT *
            FROM orders
            WHERE status IN (?, ?, ?)
            ORDER BY created_at DESC
            """,
            (
                OrderStatus.SUBMITTED.value,
                OrderStatus.ACCEPTED.value,
                OrderStatus.PARTIALLY_FILLED.value,
            ),
        ).fetchall()
        return [dict(row) for row in rows]

    def create_operator_command(self, command_type: str, payload: dict[str, Any]) -> str:
        command_id = uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO operator_commands(command_id, command_type, payload_json, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (command_id, command_type, json.dumps(payload, ensure_ascii=False), "pending", now),
            )
        return command_id
```

Create `autotrading/store/__init__.py`:

```python
from autotrading.store.repository import TradingStore

__all__ = ["TradingStore"]
```

- [ ] **Step 5: Run repository tests**

Run: `pytest tests/test_store_repository.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/store tests/test_store_repository.py
git commit -m "feat: add trading sqlite store"
```

### Task 3: Position Lots and Live PnL Metrics

**Files:**
- Create: `autotrading/store/position_lots.py`
- Modify: `autotrading/store/schema.py`
- Modify: `autotrading/store/repository.py`
- Test: `tests/test_position_lots.py`

- [ ] **Step 1: Write failing lot metric tests**

Create `tests/test_position_lots.py`:

```python
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from autotrading.domain import Direction, OffsetFlag, TradeRecord
from autotrading.store.position_lots import PositionLotBook


def test_long_lot_tracks_pnl_holding_time_profit_duration_and_drawdown() -> None:
    opened_at = datetime(2026, 5, 15, 9, 30, tzinfo=timezone.utc)
    book = PositionLotBook(contract_multiplier=20)
    book.apply_trade(
        TradeRecord(
            trade_id="trade-open",
            order_id="order-open",
            instrument_id="UR609",
            direction=Direction.LONG,
            offset=OffsetFlag.OPEN,
            quantity=1,
            price=Decimal("1898"),
            traded_at=opened_at,
        )
    )

    first = book.mark_to_market(
        instrument_id="UR609",
        last_price=Decimal("1909"),
        marked_at=opened_at + timedelta(minutes=42),
    )[0]
    second = book.mark_to_market(
        instrument_id="UR609",
        last_price=Decimal("1905"),
        marked_at=opened_at + timedelta(minutes=45),
    )[0]

    assert first.unrealized_pnl == Decimal("220")
    assert first.holding_seconds == 2520
    assert first.profit_seconds == 2520
    assert second.max_unrealized_pnl == Decimal("220")
    assert second.drawdown_from_max == Decimal("-80")


def test_profit_duration_resets_when_lot_goes_flat_or_negative() -> None:
    opened_at = datetime(2026, 5, 15, 9, 30, tzinfo=timezone.utc)
    book = PositionLotBook(contract_multiplier=20)
    book.apply_trade(
        TradeRecord(
            trade_id="trade-open",
            order_id="order-open",
            instrument_id="UR609",
            direction=Direction.LONG,
            offset=OffsetFlag.OPEN,
            quantity=1,
            price=Decimal("1900"),
            traded_at=opened_at,
        )
    )

    book.mark_to_market("UR609", Decimal("1902"), opened_at + timedelta(minutes=5))
    reset = book.mark_to_market("UR609", Decimal("1899"), opened_at + timedelta(minutes=6))[0]

    assert reset.unrealized_pnl == Decimal("-20")
    assert reset.profit_seconds == 0
    assert reset.longest_profit_seconds == 300
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_position_lots.py -v`

Expected: FAIL with `ModuleNotFoundError` for `autotrading.store.position_lots`.

- [ ] **Step 3: Create lot book implementation**

Create `autotrading/store/position_lots.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from autotrading.domain import Direction, OffsetFlag, TradeRecord


@dataclass
class PositionLotMetric:
    lot_id: str
    instrument_id: str
    direction: Direction
    quantity: int
    open_price: Decimal
    last_price: Decimal
    unrealized_pnl: Decimal
    holding_seconds: int
    profit_seconds: int
    longest_profit_seconds: int
    max_unrealized_pnl: Decimal
    drawdown_from_max: Decimal


@dataclass
class _Lot:
    lot_id: str
    instrument_id: str
    direction: Direction
    quantity: int
    open_price: Decimal
    open_time: datetime
    first_profit_at: datetime | None = None
    longest_profit_seconds: int = 0
    max_unrealized_pnl: Decimal = Decimal("0")


class PositionLotBook:
    def __init__(self, *, contract_multiplier: int):
        self.contract_multiplier = Decimal(contract_multiplier)
        self._lots: list[_Lot] = []

    def apply_trade(self, trade: TradeRecord) -> None:
        if trade.offset == OffsetFlag.OPEN:
            self._lots.append(
                _Lot(
                    lot_id=trade.trade_id,
                    instrument_id=trade.instrument_id,
                    direction=trade.direction,
                    quantity=trade.quantity,
                    open_price=trade.price,
                    open_time=trade.traded_at,
                )
            )
            return
        self._close_quantity(trade)

    def mark_to_market(
        self,
        instrument_id: str,
        last_price: Decimal,
        marked_at: datetime,
    ) -> list[PositionLotMetric]:
        metrics: list[PositionLotMetric] = []
        for lot in self._lots:
            if lot.instrument_id != instrument_id:
                continue
            pnl = self._pnl(lot, last_price)
            if pnl > 0 and lot.first_profit_at is None:
                lot.first_profit_at = lot.open_time
            elif pnl <= 0:
                if lot.first_profit_at is not None:
                    lot.longest_profit_seconds = max(
                        lot.longest_profit_seconds,
                        int((marked_at - lot.first_profit_at).total_seconds()),
                    )
                lot.first_profit_at = None
            profit_seconds = int((marked_at - lot.first_profit_at).total_seconds()) if lot.first_profit_at else 0
            lot.longest_profit_seconds = max(lot.longest_profit_seconds, profit_seconds)
            lot.max_unrealized_pnl = max(lot.max_unrealized_pnl, pnl)
            metrics.append(
                PositionLotMetric(
                    lot_id=lot.lot_id,
                    instrument_id=lot.instrument_id,
                    direction=lot.direction,
                    quantity=lot.quantity,
                    open_price=lot.open_price,
                    last_price=last_price,
                    unrealized_pnl=pnl,
                    holding_seconds=int((marked_at - lot.open_time).total_seconds()),
                    profit_seconds=profit_seconds,
                    longest_profit_seconds=lot.longest_profit_seconds,
                    max_unrealized_pnl=lot.max_unrealized_pnl,
                    drawdown_from_max=pnl - lot.max_unrealized_pnl,
                )
            )
        return metrics

    def _pnl(self, lot: _Lot, last_price: Decimal) -> Decimal:
        if lot.direction == Direction.LONG:
            return (last_price - lot.open_price) * self.contract_multiplier * Decimal(lot.quantity)
        return (lot.open_price - last_price) * self.contract_multiplier * Decimal(lot.quantity)

    def _close_quantity(self, trade: TradeRecord) -> None:
        remaining = trade.quantity
        closing_direction = Direction.SHORT if trade.direction == Direction.SHORT else Direction.LONG
        for lot in list(self._lots):
            if remaining <= 0:
                break
            if lot.instrument_id != trade.instrument_id or lot.direction == closing_direction:
                continue
            closed = min(lot.quantity, remaining)
            lot.quantity -= closed
            remaining -= closed
            if lot.quantity == 0:
                self._lots.remove(lot)
```

- [ ] **Step 4: Extend schema for `position_lots` and `lot_metrics`**

In `autotrading/store/schema.py`, append two statements:

```python
"""
CREATE TABLE IF NOT EXISTS position_lots (
    lot_id TEXT PRIMARY KEY,
    instrument_id TEXT NOT NULL,
    direction TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    open_price TEXT NOT NULL,
    open_time TEXT NOT NULL,
    source_trade_id TEXT NOT NULL,
    status TEXT NOT NULL
)
""",
"""
CREATE TABLE IF NOT EXISTS lot_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lot_id TEXT NOT NULL,
    instrument_id TEXT NOT NULL,
    last_price TEXT NOT NULL,
    unrealized_pnl TEXT NOT NULL,
    holding_seconds INTEGER NOT NULL,
    profit_seconds INTEGER NOT NULL,
    longest_profit_seconds INTEGER NOT NULL,
    max_unrealized_pnl TEXT NOT NULL,
    drawdown_from_max TEXT NOT NULL,
    marked_at TEXT NOT NULL
)
""",
```

- [ ] **Step 5: Run lot tests**

Run: `pytest tests/test_position_lots.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/store/schema.py autotrading/store/position_lots.py tests/test_position_lots.py
git commit -m "feat: track position lots and live pnl"
```

### Task 4: Persist Runtime Events from Orchestrator

**Files:**
- Modify: `autotrading/runtime/orchestrator.py`
- Modify: `autotrading/events.py`
- Test: `tests/test_runtime_orchestrator.py`

- [ ] **Step 1: Write failing store persistence test**

Add to `tests/test_runtime_orchestrator.py`:

```python
from autotrading.store.repository import TradingStore


def test_orchestrator_persists_events_and_account_to_store(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    orchestrator = RuntimeOrchestrator(
        broker=FakeBroker(),
        daily_runner=fake_daily_runner,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=tmp_path / "events.jsonl",
        store=store,
    )
    account = AccountSnapshot(
        trading_day="20260515",
        equity=Decimal("100000"),
        available=Decimal("90000"),
        margin_used=Decimal("10000"),
        mode=RuntimeMode.CTP_SIM,
    )

    orchestrator.bootstrap(account=account, positions=[])
    orchestrator.run_daily_plan()

    assert store.latest_account() is not None
    assert [event.type for event in store.list_events(limit=3)] == [EventType.AGENT_DECISION]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_runtime_orchestrator.py::test_orchestrator_persists_events_and_account_to_store -v`

Expected: FAIL because `RuntimeOrchestrator.__init__` does not accept `store`.

- [ ] **Step 3: Add event types**

In `autotrading/events.py`, extend `EventType`:

```python
class EventType(StrEnum):
    MARKET = "market"
    MARKET_TICK = "market_tick"
    ACCOUNT = "account"
    POSITION = "position"
    CTP_CONNECTED = "ctp_connected"
    CTP_DISCONNECTED = "ctp_disconnected"
    CTP_RECONNECTED = "ctp_reconnected"
    ORDER = "order"
    ORDER_REJECTED = "order_rejected"
    TRADE = "trade"
    CANCEL_REJECTED = "cancel_rejected"
    AGENT_DECISION = "agent_decision"
    RISK_APPROVED = "risk_approved"
    RISK_REJECTED = "risk_rejected"
    RISK_COUNTER = "risk_counter"
    OPERATOR_COMMAND = "operator_command"
    DAEMON_STARTED = "daemon_started"
    DAEMON_STOPPED = "daemon_stopped"
    RUNTIME_ERROR = "runtime_error"
    REPORT_WRITTEN = "report_written"
```

- [ ] **Step 4: Add optional store to orchestrator**

In `autotrading/runtime/orchestrator.py`, add `store: Any | None = None` to `__init__`, set `self.store = store`, and add this helper:

```python
    def _append_event(self, event: Event) -> None:
        self.journal.append(event)
        if self.store is not None:
            self.store.append_event(event)
```

Replace direct `self.journal.append(...)` calls inside `RuntimeOrchestrator` with `self._append_event(...)`. In `bootstrap`, after `self.state.set_account(account)`, add:

```python
        if self.store is not None:
            self.store.save_account_snapshot(account)
```

- [ ] **Step 5: Run orchestrator tests**

Run: `pytest tests/test_runtime_orchestrator.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/events.py autotrading/runtime/orchestrator.py tests/test_runtime_orchestrator.py
git commit -m "feat: persist orchestrator events"
```

### Task 5: Operator Commands and Manual SimNow Order Flow

**Files:**
- Create: `autotrading/runtime/control.py`
- Modify: `autotrading/runtime/orchestrator.py`
- Test: `tests/test_runtime_control.py`

- [ ] **Step 1: Write failing control tests**

Create `tests/test_runtime_control.py`:

```python
from decimal import Decimal

from autotrading.domain import AccountSnapshot, Direction, IntentAction, OffsetFlag, OrderType, RuntimeMode
from autotrading.runtime.control import ManualOrderRequest, TradingControl
from autotrading.runtime.orchestrator import RuntimeOrchestrator
from autotrading.store.repository import TradingStore
from tests.test_runtime_orchestrator import FakeBroker, FakeRiskGateway, fake_daily_runner, fake_intraday_runner


def make_orchestrator(tmp_path) -> RuntimeOrchestrator:
    orchestrator = RuntimeOrchestrator(
        broker=FakeBroker(),
        daily_runner=fake_daily_runner,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=tmp_path / "events.jsonl",
        store=TradingStore(tmp_path / "autotrading.db"),
    )
    orchestrator.bootstrap(
        account=AccountSnapshot(
            trading_day="20260515",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
            mode=RuntimeMode.CTP_SIM,
        ),
        positions=[],
    )
    return orchestrator


def test_manual_order_requires_confirmation(tmp_path) -> None:
    control = TradingControl(make_orchestrator(tmp_path))
    request = ManualOrderRequest(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=Decimal("1909"),
        reason="operator test",
        confirm=False,
    )

    result = control.submit_manual_order(request)

    assert result.accepted is False
    assert "confirmation required" in result.message


def test_manual_order_submits_when_confirmed(tmp_path) -> None:
    control = TradingControl(make_orchestrator(tmp_path))
    request = ManualOrderRequest(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=Decimal("1909"),
        reason="operator test",
        confirm=True,
    )

    result = control.submit_manual_order(request)

    assert result.accepted is True
    assert result.order_id == "order-1"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_runtime_control.py -v`

Expected: FAIL with `ModuleNotFoundError` for `autotrading.runtime.control`.

- [ ] **Step 3: Create control models**

Create `autotrading/runtime/control.py`:

```python
from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from autotrading.domain import Direction, IntentAction, OffsetFlag, OrderIntent, OrderType


class ManualOrderRequest(BaseModel):
    instrument_id: str = Field(min_length=1)
    action: IntentAction
    direction: Direction
    offset: OffsetFlag
    quantity: int = Field(default=1, ge=1)
    order_type: OrderType = OrderType.LIMIT
    limit_price: Decimal | None = None
    reason: str = Field(min_length=1)
    confirm: bool = False


class CommandResult(BaseModel):
    accepted: bool
    message: str
    order_id: str | None = None


class TradingControl:
    def __init__(self, orchestrator):
        self.orchestrator = orchestrator

    def pause(self) -> CommandResult:
        self.orchestrator.auto_trading_enabled = False
        return CommandResult(accepted=True, message="auto trading paused")

    def resume(self) -> CommandResult:
        self.orchestrator.auto_trading_enabled = True
        return CommandResult(accepted=True, message="auto trading resumed")

    def submit_manual_order(self, request: ManualOrderRequest) -> CommandResult:
        if not request.confirm:
            return CommandResult(accepted=False, message="confirmation required")
        intent = OrderIntent(
            instrument_id=request.instrument_id,
            action=request.action,
            direction=request.direction,
            offset=request.offset,
            quantity=request.quantity,
            order_type=request.order_type,
            limit_price=request.limit_price,
            reason=request.reason,
            source="operator",
        )
        order = self.orchestrator.submit_intent(intent)
        if order is None:
            return CommandResult(accepted=False, message="risk rejected or no order submitted")
        return CommandResult(accepted=True, message="order submitted", order_id=order.order_id)

    def cancel_order(self, order_id: str) -> CommandResult:
        order = self.orchestrator.cancel_order(order_id)
        if order is None:
            return CommandResult(accepted=False, message="order not found")
        return CommandResult(accepted=True, message="cancel requested", order_id=order.order_id)
```

- [ ] **Step 4: Add orchestrator methods**

In `RuntimeOrchestrator.__init__`, add:

```python
        self.auto_trading_enabled = True
```

Add methods:

```python
    def submit_intent(self, runtime_intent: OrderIntent) -> OrderRecord | None:
        account = self._require_account()
        risk = self.risk_gateway.evaluate(
            runtime_intent,
            account=account,
            current_long_qty=self._position_for(runtime_intent.instrument_id).long_qty,
            current_short_qty=self._position_for(runtime_intent.instrument_id).short_qty,
            orders_today=self.orders_today,
            cancels_today=self.cancels_today,
            mode=account.mode.value,
            session_is_open=True,
        )
        self._append_event(
            Event(
                type=EventType.RISK_APPROVED if risk.approved else EventType.RISK_REJECTED,
                payload=risk.model_dump(mode="json"),
            )
        )
        if not risk.approved or runtime_intent.action == IntentAction.WAIT:
            return None
        record = self.broker.submit_order(runtime_intent)
        self.orders_today += 1
        self._append_event(Event(type=EventType.ORDER, payload=record.model_dump(mode="json")))
        if self.store is not None:
            self.store.upsert_order(record.model_dump(mode="json"))
        self.drain_broker_runtime_events()
        return record

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        order = self.broker.cancel_order(order_id)
        if order is not None:
            self.cancels_today += 1
            self._append_event(Event(type=EventType.ORDER, payload=order.model_dump(mode="json")))
            if self.store is not None:
                self.store.upsert_order(order.model_dump(mode="json"))
        return order
```

In `handle_tick`, before calling `submit_order`, replace the duplicated risk and submit block with:

```python
        if not self.auto_trading_enabled:
            return None
        return self.submit_intent(runtime_intent)
```

- [ ] **Step 5: Run control and orchestrator tests**

Run: `pytest tests/test_runtime_control.py tests/test_runtime_orchestrator.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/runtime/control.py autotrading/runtime/orchestrator.py tests/test_runtime_control.py tests/test_runtime_orchestrator.py
git commit -m "feat: add trading control commands"
```

### Task 6: Daemon App Foreground Runtime

**Files:**
- Create: `autotrading/runtime/daemon.py`
- Test: `tests/test_daemon_app.py`

- [ ] **Step 1: Write failing daemon foreground test**

Create `tests/test_daemon_app.py`:

```python
from autotrading.config import RuntimeConfig
from autotrading.runtime.daemon import DaemonApp
from autotrading.store.repository import TradingStore


def test_daemon_app_initializes_store_and_status(tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "autotrading.db"),
        pid_dir=str(tmp_path / "daemon"),
        run_dir=str(tmp_path / "run"),
        log_dir=str(tmp_path / "logs"),
        daemon_log_dir=str(tmp_path / "logs"),
    )

    app = DaemonApp(runtime=runtime, broker_factory=lambda: None, llm_factory=lambda: (None, None))
    app.initialize()

    store = TradingStore(runtime.database_path)
    status = store.get_service_status()
    assert status["status"] == "initializing"
    assert status["web_url"] == "http://127.0.0.1:8765"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_daemon_app.py::test_daemon_app_initializes_store_and_status -v`

Expected: FAIL with `ModuleNotFoundError` for `autotrading.runtime.daemon`.

- [ ] **Step 3: Create daemon skeleton**

Create `autotrading/runtime/daemon.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from autotrading.config import RuntimeConfig
from autotrading.events import Event, EventType
from autotrading.store.repository import TradingStore


@dataclass
class DaemonRuntimePaths:
    run_id: str
    run_dir: Path
    report_dir: Path
    journal_path: Path
    web_url: str


class DaemonApp:
    def __init__(
        self,
        *,
        runtime: RuntimeConfig,
        broker_factory: Callable[[], Any],
        llm_factory: Callable[[], tuple[Any, Any]],
    ):
        self.runtime = runtime
        self.broker_factory = broker_factory
        self.llm_factory = llm_factory
        self.store = TradingStore(runtime.database_path)
        self.paths = DaemonRuntimePaths(
            run_id="daemon",
            run_dir=Path(runtime.run_dir),
            report_dir=Path(runtime.run_dir) / "reports",
            journal_path=Path(runtime.run_dir) / "events.jsonl",
            web_url=f"http://{runtime.web_host}:{runtime.web_port}",
        )

    def initialize(self) -> None:
        self.paths.run_dir.mkdir(parents=True, exist_ok=True)
        self.paths.report_dir.mkdir(parents=True, exist_ok=True)
        self.store.upsert_service_status(
            service_name="daemon",
            status="initializing",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
        self.store.append_event(
            Event(
                type=EventType.DAEMON_STARTED,
                payload={"status": "initializing", "web_url": self.paths.web_url},
            )
        )

    def stop(self) -> None:
        self.store.upsert_service_status(
            service_name="daemon",
            status="stopped",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
        self.store.append_event(Event(type=EventType.DAEMON_STOPPED, payload={"status": "stopped"}))
```

- [ ] **Step 4: Run daemon app test**

Run: `pytest tests/test_daemon_app.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/runtime/daemon.py tests/test_daemon_app.py
git commit -m "feat: add daemon app skeleton"
```

### Task 7: Daemon Manager and CLI Commands

**Files:**
- Create: `autotrading/runtime/daemon_manager.py`
- Modify: `autotrading/cli.py`
- Test: `tests/test_daemon_cli.py`

- [ ] **Step 1: Write failing CLI tests**

Create `tests/test_daemon_cli.py`:

```python
from typer.testing import CliRunner

from autotrading.cli import app


def test_daemon_status_reports_stopped_with_temp_runtime(tmp_path) -> None:
    config_path = tmp_path / "runtime.yml"
    config_path.write_text(
        "\n".join(
            [
                "timezone: Asia/Shanghai",
                "daily_research_time: '08:30'",
                "intraday_trigger_interval_seconds: 60",
                "web_host: 127.0.0.1",
                "web_port: 8765",
                "log_dir: logs",
                "run_dir: run/live",
                f"database_path: {tmp_path / 'autotrading.db'}",
                f"pid_dir: {tmp_path / 'daemon'}",
                "daemon_log_dir: logs",
                "auto_open_web: false",
                "enable_trading_controls: true",
            ]
        ),
        encoding="utf-8",
    )

    result = CliRunner().invoke(app, ["daemon", "status", "--runtime-config", str(config_path)])

    assert result.exit_code == 0
    assert "stopped" in result.stdout
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_daemon_cli.py -v`

Expected: FAIL because the `daemon` Typer group does not exist.

- [ ] **Step 3: Create daemon manager**

Create `autotrading/runtime/daemon_manager.py`:

```python
from __future__ import annotations

import os
import signal
import subprocess
import sys
import webbrowser
from dataclasses import dataclass
from pathlib import Path

from autotrading.config import RuntimeConfig
from autotrading.store.repository import TradingStore


@dataclass
class DaemonStatus:
    status: str
    pid: int | None
    web_url: str
    last_error: str | None = None


class DaemonManager:
    def __init__(self, runtime: RuntimeConfig):
        self.runtime = runtime
        self.pid_dir = Path(runtime.pid_dir)
        self.pid_file = self.pid_dir / "autotrading.pid"
        self.web_url = f"http://{runtime.web_host}:{runtime.web_port}"
        self.store = TradingStore(runtime.database_path)

    def status(self) -> DaemonStatus:
        pid = self._read_pid()
        running = pid is not None and self._pid_running(pid)
        stored = self.store.get_service_status()
        return DaemonStatus(
            status="running" if running else "stopped",
            pid=pid if running else None,
            web_url=stored.get("web_url") or self.web_url,
            last_error=stored.get("last_error"),
        )

    def start(self, runtime_config_path: Path, *, no_open: bool = False) -> DaemonStatus:
        current = self.status()
        if current.status == "running":
            if not no_open:
                webbrowser.open(current.web_url)
            return current
        self.pid_dir.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "autotrading.cli",
                "daemon",
                "foreground",
                "--runtime-config",
                str(runtime_config_path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        if not no_open and self.runtime.auto_open_web:
            webbrowser.open(self.web_url)
        return self.status()

    def stop(self) -> DaemonStatus:
        pid = self._read_pid()
        if pid is not None and self._pid_running(pid):
            os.kill(pid, signal.SIGTERM)
        if self.pid_file.exists():
            self.pid_file.unlink()
        self.store.upsert_service_status(
            service_name="daemon",
            status="stopped",
            web_url=self.web_url,
            pid=None,
            last_error=None,
        )
        return self.status()

    def write_pid(self) -> None:
        self.pid_dir.mkdir(parents=True, exist_ok=True)
        self.pid_file.write_text(str(os.getpid()), encoding="utf-8")

    def _read_pid(self) -> int | None:
        if not self.pid_file.exists():
            return None
        text = self.pid_file.read_text(encoding="utf-8").strip()
        return int(text) if text.isdigit() else None

    def _pid_running(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except OSError:
            return False
        return True
```

- [ ] **Step 4: Add CLI Typer group**

In `autotrading/cli.py`, add after `ctp_app`:

```python
daemon_app = typer.Typer(help="Background daemon commands")
app.add_typer(daemon_app, name="daemon")
```

Add commands:

```python
@daemon_app.command("status")
def daemon_status(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    status = DaemonManager(runtime).status()
    typer.echo(f"status: {status.status}")
    typer.echo(f"pid: {status.pid or '-'}")
    typer.echo(f"web: {status.web_url}")
    if status.last_error:
        typer.echo(f"last_error: {status.last_error}")


@daemon_app.command("start")
def daemon_start(
    runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path"),
    no_open: bool = typer.Option(False, "--no-open", help="Do not open browser"),
) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    status = DaemonManager(runtime).start(runtime_config, no_open=no_open)
    typer.echo(f"status: {status.status}")
    typer.echo(f"web: {status.web_url}")


@daemon_app.command("stop")
def daemon_stop(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    status = DaemonManager(runtime).stop()
    typer.echo(f"status: {status.status}")
```

The remaining daemon commands are assigned to Task 15 so Task 7 stays limited to process status, background start, and stop.

- [ ] **Step 5: Run CLI test**

Run: `pytest tests/test_daemon_cli.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/runtime/daemon_manager.py autotrading/cli.py tests/test_daemon_cli.py
git commit -m "feat: add daemon cli status commands"
```

### Task 8: Web API Backed by Store

**Files:**
- Modify: `autotrading/web/app.py`
- Test: `tests/test_web_status.py`

- [ ] **Step 1: Write failing Web API test**

Add to `tests/test_web_status.py`:

```python
from decimal import Decimal

from autotrading.domain import AccountSnapshot, RuntimeMode
from autotrading.store.repository import TradingStore


def test_web_api_reads_latest_account_from_store(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    store.save_account_snapshot(
        AccountSnapshot(
            trading_day="20260515",
            equity=Decimal("20500000"),
            available=Decimal("20400000"),
            margin_used=Decimal("100000"),
            daily_pnl=Decimal("1200"),
            mode=RuntimeMode.CTP_SIM,
        )
    )
    app = create_status_app(RuntimeState(environment="simnow"), store=store)
    client = TestClient(app)

    response = client.get("/api/account/latest")

    assert response.status_code == 200
    assert response.json()["equity"] == "20500000"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_web_status.py::test_web_api_reads_latest_account_from_store -v`

Expected: FAIL because `create_status_app` does not accept `store`.

- [ ] **Step 3: Add store-aware API routes**

Modify `autotrading/web/app.py`:

```python
def create_status_app(state: RuntimeState, store: Any | None = None, control: Any | None = None) -> FastAPI:
    app = FastAPI(title="AutoTrading Status")

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/status")
    def api_status() -> dict[str, Any]:
        stored = store.get_service_status() if store is not None else {"status": "memory"}
        return {
            "environment": state.environment,
            "connected": state.connected,
            "auto_trading_enabled": getattr(control, "auto_trading_enabled", True),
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
```

Keep `/` returning HTML so existing `test_status_page_and_health_endpoint_render` still passes.

- [ ] **Step 4: Run Web tests**

Run: `pytest tests/test_web_status.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/web/app.py tests/test_web_status.py
git commit -m "feat: expose store backed web api"
```

### Task 9: Trading Operation API

**Files:**
- Modify: `autotrading/web/app.py`
- Modify: `autotrading/store/repository.py`
- Test: `tests/test_web_trading_controls.py`

- [ ] **Step 1: Write failing operation API tests**

Create `tests/test_web_trading_controls.py`:

```python
from autotrading.runtime.control import CommandResult
from autotrading.runtime.state import RuntimeState
from autotrading.store.repository import TradingStore
from autotrading.web.app import create_status_app
from fastapi.testclient import TestClient


class FakeControl:
    def __init__(self) -> None:
        self.paused = False

    def pause(self) -> CommandResult:
        self.paused = True
        return CommandResult(accepted=True, message="auto trading paused")


def test_pause_api_records_operator_command(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    control = FakeControl()
    client = TestClient(create_status_app(RuntimeState(environment="simnow"), store=store, control=control))

    response = client.post("/api/trading/pause")

    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert control.paused is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_web_trading_controls.py -v`

Expected: FAIL with 404 for `/api/trading/pause`.

- [ ] **Step 3: Add operation routes**

In `autotrading/web/app.py`, add:

```python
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
```

- [ ] **Step 4: Run operation API tests**

Run: `pytest tests/test_web_trading_controls.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/web/app.py autotrading/store/repository.py tests/test_web_trading_controls.py
git commit -m "feat: add web trading controls"
```

### Task 10: Dashboard HTML with Chinese Market Colors

**Files:**
- Modify: `autotrading/web/app.py`
- Test: `tests/test_web_dashboard.py`

- [ ] **Step 1: Write failing dashboard test**

Create `tests/test_web_dashboard.py`:

```python
from autotrading.runtime.state import RuntimeState
from autotrading.web.app import create_status_app
from fastapi.testclient import TestClient


def test_dashboard_contains_live_trading_sections_and_china_colors() -> None:
    client = TestClient(create_status_app(RuntimeState(environment="simnow")))

    response = client.get("/")

    assert response.status_code == 200
    assert "实时交易" in response.text
    assert "当前持仓" in response.text
    assert "当前委托" in response.text
    assert "PnL日历" in response.text
    assert "--up-color: #d92d20" in response.text
    assert "--down-color: #079455" in response.text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_web_dashboard.py -v`

Expected: FAIL because the existing page is a minimal status page.

- [ ] **Step 3: Replace dashboard template**

In `autotrading/web/app.py`, make `/` return an HTML document that includes:

```html
<style>
  :root {
    --up-color: #d92d20;
    --down-color: #079455;
    --warning-color: #dc6803;
    --muted-color: #667085;
    --border: #d0d5dd;
    --bg: #f8fafc;
    --panel: #ffffff;
    --text: #101828;
  }
</style>
```

Add visible sections with these headings:

```html
<nav>实时交易 | 账户持仓 | 委托成交 | PnL日历 | Agent决策 | 复盘报告 | 运行日志 | 配置风控</nav>
<section id="live-market"><h2>实时交易</h2></section>
<section id="positions"><h2>当前持仓</h2></section>
<section id="orders"><h2>当前委托</h2></section>
<section id="trades"><h2>成交记录</h2></section>
<section id="agent"><h2>Agent决策</h2></section>
```

Add a small polling script that calls `/api/status`, `/api/account/latest`, and `/api/orders/open` every three seconds. Keep the script defensive: if an API fails, render `数据暂不可用` in the affected panel.

- [ ] **Step 4: Run dashboard tests**

Run: `pytest tests/test_web_dashboard.py tests/test_web_status.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/web/app.py tests/test_web_dashboard.py
git commit -m "feat: add live trading dashboard"
```

### Task 11: Foreground Daemon Runs Web and SimNow Loop

**Files:**
- Modify: `autotrading/runtime/daemon.py`
- Modify: `autotrading/cli.py`
- Test: `tests/test_daemon_foreground.py`

- [ ] **Step 1: Write failing foreground CLI test**

Create `tests/test_daemon_foreground.py`:

```python
from autotrading.config import RuntimeConfig
from autotrading.runtime.daemon import DaemonApp


def test_daemon_app_can_run_one_fake_cycle(tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "autotrading.db"),
        pid_dir=str(tmp_path / "daemon"),
        run_dir=str(tmp_path / "run"),
        log_dir=str(tmp_path / "logs"),
        daemon_log_dir=str(tmp_path / "logs"),
    )
    app = DaemonApp(runtime=runtime, broker_factory=lambda: None, llm_factory=lambda: (None, None))

    app.run_once_for_test()

    assert app.store.get_service_status()["status"] == "running"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_daemon_foreground.py -v`

Expected: FAIL because `run_once_for_test` is missing.

- [ ] **Step 3: Add one-cycle daemon path**

In `autotrading/runtime/daemon.py`, add:

```python
    def run_once_for_test(self) -> None:
        self.initialize()
        self.store.upsert_service_status(
            service_name="daemon",
            status="running",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
```

Then add `run_forever` with a stop event:

```python
    def run_forever(self) -> None:
        import signal
        import time

        running = True

        def request_stop(signum, frame) -> None:
            nonlocal running
            running = False

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        self.initialize()
        self.store.upsert_service_status(
            service_name="daemon",
            status="running",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
        while running:
            time.sleep(1)
        self.stop()
```

This task only creates a controllable daemon loop. The CTP loop is attached in Task 12.

- [ ] **Step 4: Add `daemon foreground` CLI**

In `autotrading/cli.py`, add:

```python
@daemon_app.command("foreground")
def daemon_foreground(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon import DaemonApp
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    manager.write_pid()
    daemon = DaemonApp(runtime=runtime, broker_factory=lambda: None, llm_factory=lambda: (None, None))
    daemon.run_forever()
```

- [ ] **Step 5: Run foreground tests**

Run: `pytest tests/test_daemon_foreground.py tests/test_daemon_cli.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/runtime/daemon.py autotrading/cli.py tests/test_daemon_foreground.py
git commit -m "feat: run daemon foreground loop"
```

### Task 12: Attach Existing SimNow Runtime to DaemonApp

**Files:**
- Modify: `autotrading/runtime/daemon.py`
- Modify: `autotrading/cli.py`
- Test: `tests/test_daemon_simnow_wiring.py`

- [ ] **Step 1: Write failing wiring test**

Create `tests/test_daemon_simnow_wiring.py`:

```python
from decimal import Decimal

from autotrading.config import InstrumentConfig, RuntimeConfig
from autotrading.domain import AccountSnapshot, MarketTickSnapshot, RuntimeMode
from autotrading.runtime.daemon import DaemonApp


class FakeBroker:
    def __init__(self) -> None:
        self.connected = False

    def connect(self) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False

    def query_account(self) -> AccountSnapshot:
        return AccountSnapshot(
            trading_day="20260515",
            equity=Decimal("20500000"),
            available=Decimal("20500000"),
            margin_used=Decimal("0"),
            mode=RuntimeMode.CTP_SIM,
        )

    def query_positions(self) -> list:
        return []

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        self.instrument_ids = instrument_ids

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        return MarketTickSnapshot(
            instrument_id=instrument_id,
            trading_day="20260515",
            update_time="09:30:00",
            last_price=Decimal("1909"),
        )

    def drain_runtime_events(self) -> list:
        return []


def test_daemon_connects_broker_and_persists_account(tmp_path) -> None:
    broker = FakeBroker()
    runtime = RuntimeConfig(database_path=str(tmp_path / "db.sqlite"), run_dir=str(tmp_path / "run"))
    instrument = InstrumentConfig(
        profile="urea",
        exchange_id="CZCE",
        product_id="UR",
        instrument_id="UR609",
        contract_multiplier=20,
        price_tick=Decimal("1"),
    )
    daemon = DaemonApp(runtime=runtime, broker_factory=lambda: broker, llm_factory=lambda: (None, None))

    daemon.connect_broker(instrument=instrument)

    assert broker.connected is True
    assert daemon.store.latest_account() is not None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_daemon_simnow_wiring.py -v`

Expected: FAIL because `connect_broker` is missing.

- [ ] **Step 3: Add broker connection method**

In `DaemonApp`, add:

```python
    def connect_broker(self, *, instrument) -> None:
        broker = self.broker_factory()
        broker.connect()
        account = broker.query_account()
        positions = broker.query_positions()
        self.store.save_account_snapshot(account)
        for position in positions:
            self.store.save_position_snapshot(position)
        broker.subscribe_market_data([instrument.instrument_id])
        self.broker = broker
```

Add `save_position_snapshot` to `TradingStore`:

```python
    def save_position_snapshot(self, position) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO position_snapshots(
                    instrument_id, long_qty, short_qty, long_available, short_available,
                    long_avg_price, short_avg_price
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    position.instrument_id,
                    position.long_qty,
                    position.short_qty,
                    position.long_available,
                    position.short_available,
                    str(position.long_avg_price) if position.long_avg_price is not None else None,
                    str(position.short_avg_price) if position.short_avg_price is not None else None,
                ),
            )
```

- [ ] **Step 4: Wire real factories in `daemon foreground`**

In `autotrading/cli.py`, make `daemon_foreground` load:

```python
ctp = load_ctp_config(Path("config/ctp.yml"))
llm = load_llm_config(Path("config/llm.yml"))
instrument = load_instrument_config(Path("config/instruments/urea.yml"))
daemon = DaemonApp(
    runtime=runtime,
    broker_factory=lambda: _make_ctp_adapter(ctp),
    llm_factory=lambda: _create_llms(llm),
)
daemon.initialize()
daemon.connect_broker(instrument=instrument)
daemon.run_forever()
```

Keep default paths; later CLI options can override config locations.

- [ ] **Step 5: Run wiring tests**

Run: `pytest tests/test_daemon_simnow_wiring.py tests/test_store_repository.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/runtime/daemon.py autotrading/store/repository.py autotrading/cli.py tests/test_daemon_simnow_wiring.py
git commit -m "feat: wire simnow broker into daemon"
```

### Task 13: Reports, Reviews, and PnL Calendar

**Files:**
- Modify: `autotrading/reporting.py`
- Modify: `autotrading/store/repository.py`
- Modify: `autotrading/web/app.py`
- Test: `tests/test_daily_review.py`

- [ ] **Step 1: Write failing review test**

Create `tests/test_daily_review.py`:

```python
from autotrading.reporting import write_daily_review
from autotrading.store.repository import TradingStore


def test_daily_review_mentions_trades_agent_and_pnl(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    review = write_daily_review(
        store=store,
        report_dir=tmp_path / "reports",
        trading_day="20260515",
        instrument_id="UR609",
        run_id="run-test",
    )

    assert review.markdown_path.exists()
    text = review.markdown_path.read_text(encoding="utf-8")
    assert "每日复盘" in text
    assert "UR609" in text
    assert "账户和PnL" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_daily_review.py -v`

Expected: FAIL because `write_daily_review` is missing.

- [ ] **Step 3: Add review writer**

In `autotrading/reporting.py`, add:

```python
def write_daily_review(
    *,
    store: Any,
    report_dir: str | Path,
    trading_day: str,
    instrument_id: str,
    run_id: str | None = None,
) -> ReportOutputs:
    report_path = Path(report_dir)
    report_path.mkdir(parents=True, exist_ok=True)
    stem = f"{trading_day}-{instrument_id}-review"
    markdown_path = report_path / f"{stem}.md"
    json_path = report_path / f"{stem}.json"
    account = store.latest_account()
    open_orders = store.list_open_orders()
    lines = [
        f"# 每日复盘：{instrument_id}",
        "",
        f"- 交易日: {trading_day}",
        f"- Run ID: {run_id or 'unknown'}",
        "",
        "## 账户和PnL",
        "",
        _format_payload(account.model_dump(mode="json") if account is not None else None),
        "",
        "## 当前委托",
        "",
        _format_payload(open_orders),
        "",
        "## Agent和风控",
        "",
        "详见事件日志和分析报告。",
    ]
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "trading_day": trading_day,
                "instrument_id": instrument_id,
                "run_id": run_id,
                "account": account.model_dump(mode="json") if account is not None else None,
                "open_orders": open_orders,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return ReportOutputs(markdown_path=markdown_path, json_path=json_path)
```

- [ ] **Step 4: Add report API**

In `autotrading/web/app.py`, add:

```python
    @app.get("/api/reports")
    def api_reports() -> list[dict[str, Any]]:
        return store.list_reports() if store is not None else []
```

Add `list_reports` to `TradingStore`:

```python
    def list_reports(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM reports ORDER BY created_at DESC LIMIT 100"
        ).fetchall()
        return [dict(row) for row in rows]
```

- [ ] **Step 5: Run review tests**

Run: `pytest tests/test_daily_review.py tests/test_reporting_cli.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/reporting.py autotrading/store/repository.py autotrading/web/app.py tests/test_daily_review.py
git commit -m "feat: generate daily trading review"
```

### Task 14: History Ingestion from Existing Run Directories

**Files:**
- Create: `autotrading/store/ingest.py`
- Modify: `autotrading/cli.py`
- Test: `tests/test_history_ingest.py`

- [ ] **Step 1: Write failing ingest test**

Create `tests/test_history_ingest.py`:

```python
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.store.ingest import ingest_run_history
from autotrading.store.repository import TradingStore


def test_ingest_run_history_imports_events(tmp_path) -> None:
    run_dir = tmp_path / "run" / "live" / "case-1"
    journal = JsonlEventJournal(run_dir / "events.jsonl")
    journal.append(Event(type=EventType.MARKET_TICK, payload={"instrument_id": "UR609", "last_price": "1909"}))
    store = TradingStore(tmp_path / "autotrading.db")

    count = ingest_run_history(root=tmp_path / "run" / "live", store=store)

    assert count == 1
    assert store.list_events(limit=5)[0].type == EventType.MARKET_TICK
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_history_ingest.py -v`

Expected: FAIL because `autotrading.store.ingest` is missing.

- [ ] **Step 3: Create ingest implementation**

Create `autotrading/store/ingest.py`:

```python
from __future__ import annotations

from pathlib import Path

from autotrading.journal import JsonlEventJournal
from autotrading.store.repository import TradingStore


def ingest_run_history(*, root: str | Path, store: TradingStore) -> int:
    count = 0
    for journal_path in sorted(Path(root).glob("*/events.jsonl")):
        for event in JsonlEventJournal(journal_path).read_all():
            store.append_event(event)
            count += 1
    return count
```

Add CLI:

```python
@daemon_app.command("ingest-history")
def daemon_ingest_history(
    runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path"),
) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.store.ingest import ingest_run_history
    from autotrading.store.repository import TradingStore

    count = ingest_run_history(root=runtime.run_dir, store=TradingStore(runtime.database_path))
    typer.echo(f"ingested events: {count}")
```

- [ ] **Step 4: Run ingest tests**

Run: `pytest tests/test_history_ingest.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/store/ingest.py autotrading/cli.py tests/test_history_ingest.py
git commit -m "feat: ingest historical run events"
```

### Task 15: Launchd Install, Open, Logs, Restart

**Files:**
- Modify: `autotrading/runtime/daemon_manager.py`
- Modify: `autotrading/cli.py`
- Test: `tests/test_daemon_manager.py`

- [ ] **Step 1: Write failing manager tests**

Create `tests/test_daemon_manager.py`:

```python
from autotrading.config import RuntimeConfig
from autotrading.runtime.daemon_manager import DaemonManager


def test_launchd_plist_contains_foreground_command(tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "db.sqlite"),
        pid_dir=str(tmp_path / "daemon"),
        daemon_log_dir=str(tmp_path / "logs"),
    )
    manager = DaemonManager(runtime)

    plist = manager.render_launchd_plist(runtime_config_path=tmp_path / "runtime.yml")

    assert "com.autotrading.daemon" in plist
    assert "daemon" in plist
    assert "foreground" in plist
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_daemon_manager.py -v`

Expected: FAIL because `render_launchd_plist` is missing.

- [ ] **Step 3: Add manager helpers**

In `autotrading/runtime/daemon_manager.py`, add:

```python
    def open_web(self) -> None:
        webbrowser.open(self.status().web_url)

    def render_launchd_plist(self, *, runtime_config_path: Path) -> str:
        log_dir = Path(self.runtime.daemon_log_dir)
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.autotrading.daemon</string>
  <key>ProgramArguments</key>
  <array>
    <string>{sys.executable}</string>
    <string>-m</string>
    <string>autotrading.cli</string>
    <string>daemon</string>
    <string>foreground</string>
    <string>--runtime-config</string>
    <string>{runtime_config_path}</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{log_dir / "daemon.out.log"}</string>
  <key>StandardErrorPath</key><string>{log_dir / "daemon.err.log"}</string>
</dict>
</plist>
"""
```

- [ ] **Step 4: Add CLI commands**

Add these commands to `autotrading/cli.py`:

```python
@daemon_app.command("restart")
def daemon_restart(
    runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path"),
    no_open: bool = typer.Option(False, "--no-open", help="Do not open browser"),
) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    manager.stop()
    status = manager.start(runtime_config, no_open=no_open)
    typer.echo(f"status: {status.status}")
    typer.echo(f"web: {status.web_url}")


@daemon_app.command("open")
def daemon_open(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    manager.open_web()
    typer.echo(f"web: {manager.status().web_url}")


@daemon_app.command("logs")
def daemon_logs(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    log_path = Path(runtime.daemon_log_dir) / "daemon.out.log"
    typer.echo(f"log: {log_path}")
    if log_path.exists():
        typer.echo(log_path.read_text(encoding="utf-8")[-4000:])


@daemon_app.command("install")
def daemon_install(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    plist_dir = Path.home() / "Library" / "LaunchAgents"
    plist_dir.mkdir(parents=True, exist_ok=True)
    plist_path = plist_dir / "com.autotrading.daemon.plist"
    plist_path.write_text(manager.render_launchd_plist(runtime_config_path=runtime_config), encoding="utf-8")
    typer.echo(f"installed: {plist_path}")


@daemon_app.command("uninstall")
def daemon_uninstall() -> None:
    plist_path = Path.home() / "Library" / "LaunchAgents" / "com.autotrading.daemon.plist"
    if plist_path.exists():
        plist_path.unlink()
    typer.echo(f"removed: {plist_path}")
```

- [ ] **Step 5: Run manager tests**

Run: `pytest tests/test_daemon_manager.py tests/test_daemon_cli.py -v`

Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add autotrading/runtime/daemon_manager.py autotrading/cli.py tests/test_daemon_manager.py
git commit -m "feat: add daemon management commands"
```

### Task 16: README Operating Guide

**Files:**
- Modify: `README.md`
- Test: `tests/test_readme_daemon.py`

- [ ] **Step 1: Write failing README test**

Create `tests/test_readme_daemon.py`:

```python
from pathlib import Path


def test_readme_documents_daemon_workflow() -> None:
    text = Path("README.md").read_text(encoding="utf-8")

    assert "./scripts/autotrading daemon start" in text
    assert "./scripts/autotrading daemon status" in text
    assert "实时交易看板" in text
    assert "涨红跌绿" in text
    assert "SimNow" in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_readme_daemon.py -v`

Expected: FAIL until README includes daemon usage.

- [ ] **Step 3: Update Chinese README**

Add sections:

```markdown
## 常驻后台交易服务

启动：

```bash
./scripts/autotrading daemon start
```

查看状态：

```bash
./scripts/autotrading daemon status
```

打开网页：

```bash
./scripts/autotrading daemon open
```

前台排错：

```bash
./scripts/autotrading daemon foreground
```

网页默认地址是 `http://localhost:8765`。主屏是实时交易看板，会显示实时价格、当前委托、当前持仓、浮盈浮亏、持仓时长、盈利持续时长、最大浮盈和最大回撤。颜色按国内习惯：涨红跌绿。

第一阶段只面向 SimNow。SimNow 中允许真实报单、撤单和接收委托成交回报；真实柜台切换必须等报备完成后再改配置。
```

- [ ] **Step 4: Run README test**

Run: `pytest tests/test_readme_daemon.py -v`

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add README.md tests/test_readme_daemon.py
git commit -m "docs: document daemon trading workflow"
```

### Task 17: End-to-End Verification

**Files:**
- No source files unless a preceding test reveals a defect.

- [ ] **Step 1: Run fast unit suite**

Run: `pytest tests/test_runtime_config.py tests/test_store_repository.py tests/test_position_lots.py tests/test_runtime_orchestrator.py tests/test_runtime_control.py tests/test_web_status.py tests/test_web_trading_controls.py tests/test_web_dashboard.py tests/test_daemon_app.py tests/test_daemon_cli.py tests/test_daemon_manager.py tests/test_history_ingest.py tests/test_daily_review.py tests/test_readme_daemon.py -v`

Expected: PASS.

- [ ] **Step 2: Run full suite**

Run: `pytest -q`

Expected: PASS.

- [ ] **Step 3: Run daemon foreground smoke without CTP**

Run: `./scripts/autotrading daemon status`

Expected output includes:

```text
status:
web:
```

- [ ] **Step 4: Run SimNow manual verification only when config is present**

Run:

```bash
./scripts/autotrading ctp snapshot --config config/ctp.yml
```

Expected: command prints account and positions with realistic values. If SimNow is closed or network unavailable, record the exact CTP error in the final handoff and do not claim SimNow verification passed.

- [ ] **Step 5: Commit verification fixes if needed**

If verification changes source files, inspect the exact paths with `git status --short`, then commit the changed source and test files with:

```bash
git add autotrading tests README.md config
git commit -m "fix: stabilize daemon verification"
```

If only ignored runtime files changed under `data/`, `logs/`, or `run/`, do not commit them.

## Self-Review

- Spec coverage: daemon commands, persistent SQLite store, Web console, SimNow manual/automatic order flow, order cancel flow, current positions, current orders, PnL calendar base, daily review, historical ingestion, logs, and README are covered by Tasks 1-17.
- Scope control: real live broker switch, public network access, multi-user auth, and unrestricted manual trading are not included.
- Type consistency: `TradingStore`, `DaemonApp`, `DaemonManager`, `TradingControl`, `ManualOrderRequest`, and `CommandResult` are introduced before dependent tasks use them.
- Test strategy: each task starts with a failing test and ends with a focused pass command and a commit.
