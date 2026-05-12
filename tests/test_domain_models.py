from decimal import Decimal

import pytest
from pydantic import ValidationError

from autotrading.domain import (
    AccountSnapshot,
    Direction,
    FuturesInstrument,
    IntentAction,
    MarketTickSnapshot,
    OffsetFlag,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    OrderType,
    PositionSnapshot,
    RuntimeMode,
)
from autotrading.events import EventType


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
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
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
