from decimal import Decimal

from autotrading.domain import AccountSnapshot, OrderStatus, RuntimeMode
from autotrading.events import Event, EventType
from autotrading.store.repository import TradingStore
from autotrading.store.schema import SCHEMA_VERSION, connect_database


def test_connect_database_initializes_schema(tmp_path) -> None:
    connection = connect_database(tmp_path / "autotrading.db")

    rows = connection.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
        AND name IN ('schema_version', 'event_log')
        """
    ).fetchall()

    assert {row["name"] for row in rows} == {"schema_version", "event_log"}
    version = connection.execute("SELECT version FROM schema_version").fetchone()
    assert version["version"] == SCHEMA_VERSION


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


def test_append_event_keeps_original_payload_for_duplicate_event_id(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    event = Event(type=EventType.ACCOUNT, payload={"trading_day": "20260515"})
    duplicate = Event(
        event_id=event.event_id,
        type=EventType.ACCOUNT,
        payload={"trading_day": "20260516"},
    )

    store.append_event(event)
    store.append_event(duplicate)

    events = store.list_events(limit=5)
    assert len(events) == 1
    assert events[0].payload == {"trading_day": "20260515"}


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


def test_upsert_order_preserves_original_created_at_on_status_updates(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    order = {
        "order_id": "order-1",
        "intent_id": "intent-1",
        "instrument_id": "UR609",
        "direction": "long",
        "offset": "open",
        "action": "open_long",
        "quantity": 2,
        "filled_quantity": 0,
        "order_type": "limit",
        "limit_price": "1909",
        "status": OrderStatus.SUBMITTED.value,
        "reason": "submitted",
        "created_at": "2026-05-15T09:30:00+08:00",
    }

    store.upsert_order(order)
    store.upsert_order(
        {
            **order,
            "status": OrderStatus.ACCEPTED.value,
            "reason": "accepted",
        }
    )
    store.upsert_order(
        {
            **order,
            "filled_quantity": 1,
            "status": OrderStatus.PARTIALLY_FILLED.value,
            "reason": "partial fill",
            "created_at": "2026-05-15T09:45:00+08:00",
        }
    )

    [open_order] = store.list_open_orders()
    assert open_order["created_at"] == "2026-05-15T09:30:00+08:00"
    assert open_order["filled_quantity"] == 1
    assert open_order["status"] == OrderStatus.PARTIALLY_FILLED.value
