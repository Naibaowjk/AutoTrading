from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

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
    assert first.profit_seconds == 0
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
    assert reset.longest_profit_seconds == 0


def test_profit_duration_restarts_from_new_positive_mark_after_reset() -> None:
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
    book.mark_to_market("UR609", Decimal("1899"), opened_at + timedelta(minutes=6))
    restarted = book.mark_to_market("UR609", Decimal("1901"), opened_at + timedelta(minutes=7))[0]

    assert restarted.unrealized_pnl == Decimal("20")
    assert restarted.profit_seconds == 0


def test_short_lot_tracks_pnl_and_closes_with_long_direction() -> None:
    opened_at = datetime(2026, 5, 15, 9, 30, tzinfo=timezone.utc)
    book = PositionLotBook(contract_multiplier=20)
    book.apply_trade(
        TradeRecord(
            trade_id="trade-open",
            order_id="order-open",
            instrument_id="UR609",
            direction=Direction.SHORT,
            offset=OffsetFlag.OPEN,
            quantity=1,
            price=Decimal("1900"),
            traded_at=opened_at,
        )
    )

    metric = book.mark_to_market("UR609", Decimal("1890"), opened_at + timedelta(minutes=5))[0]
    book.apply_trade(
        TradeRecord(
            trade_id="trade-close",
            order_id="order-close",
            instrument_id="UR609",
            direction=Direction.LONG,
            offset=OffsetFlag.CLOSE,
            quantity=1,
            price=Decimal("1890"),
            traded_at=opened_at + timedelta(minutes=6),
        )
    )

    assert metric.unrealized_pnl == Decimal("200")
    assert book.mark_to_market("UR609", Decimal("1890"), opened_at + timedelta(minutes=7)) == []


def test_partial_close_scales_max_pnl_for_remaining_quantity() -> None:
    opened_at = datetime(2026, 5, 15, 9, 30, tzinfo=timezone.utc)
    book = PositionLotBook(contract_multiplier=20)
    book.apply_trade(
        TradeRecord(
            trade_id="trade-open",
            order_id="order-open",
            instrument_id="UR609",
            direction=Direction.LONG,
            offset=OffsetFlag.OPEN,
            quantity=2,
            price=Decimal("1900"),
            traded_at=opened_at,
        )
    )

    book.mark_to_market("UR609", Decimal("1910"), opened_at + timedelta(minutes=5))
    book.apply_trade(
        TradeRecord(
            trade_id="trade-close",
            order_id="order-close",
            instrument_id="UR609",
            direction=Direction.SHORT,
            offset=OffsetFlag.CLOSE,
            quantity=1,
            price=Decimal("1910"),
            traded_at=opened_at + timedelta(minutes=6),
        )
    )
    metric = book.mark_to_market("UR609", Decimal("1910"), opened_at + timedelta(minutes=7))[0]

    assert metric.quantity == 1
    assert metric.unrealized_pnl == Decimal("200")
    assert metric.max_unrealized_pnl == Decimal("200")
    assert metric.drawdown_from_max == Decimal("0")


def test_close_with_invalid_direction_raises_value_error() -> None:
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

    with pytest.raises(ValueError, match="close direction"):
        book.apply_trade(
            TradeRecord(
                trade_id="trade-close",
                order_id="order-close",
                instrument_id="UR609",
                direction=Direction.NONE,
                offset=OffsetFlag.CLOSE,
                quantity=1,
                price=Decimal("1900"),
                traded_at=opened_at + timedelta(minutes=1),
            )
        )

    [remaining] = book.mark_to_market("UR609", Decimal("1900"), opened_at + timedelta(minutes=2))
    assert remaining.quantity == 1


def test_unmatched_close_quantity_raises_value_error_without_mutating_lots() -> None:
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

    with pytest.raises(ValueError, match="unmatched close quantity"):
        book.apply_trade(
            TradeRecord(
                trade_id="trade-close",
                order_id="order-close",
                instrument_id="UR609",
                direction=Direction.SHORT,
                offset=OffsetFlag.CLOSE,
                quantity=2,
                price=Decimal("1900"),
                traded_at=opened_at + timedelta(minutes=1),
            )
        )

    [remaining] = book.mark_to_market("UR609", Decimal("1900"), opened_at + timedelta(minutes=2))
    assert remaining.quantity == 1


def test_none_offset_raises_value_error_without_mutating_lots() -> None:
    opened_at = datetime(2026, 5, 15, 9, 30, tzinfo=timezone.utc)
    book = PositionLotBook(contract_multiplier=20)
    book.apply_trade(
        TradeRecord(
            trade_id="trade-open",
            order_id="order-open",
            instrument_id="UR609",
            direction=Direction.SHORT,
            offset=OffsetFlag.OPEN,
            quantity=1,
            price=Decimal("1900"),
            traded_at=opened_at,
        )
    )

    with pytest.raises(ValueError, match="unsupported offset"):
        book.apply_trade(
            TradeRecord(
                trade_id="trade-none",
                order_id="order-none",
                instrument_id="UR609",
                direction=Direction.LONG,
                offset=OffsetFlag.NONE,
                quantity=1,
                price=Decimal("1899"),
                traded_at=opened_at + timedelta(minutes=1),
            )
        )

    [remaining] = book.mark_to_market("UR609", Decimal("1899"), opened_at + timedelta(minutes=2))
    assert remaining.quantity == 1
    assert remaining.direction == Direction.SHORT


def test_open_with_none_direction_raises_value_error() -> None:
    opened_at = datetime(2026, 5, 15, 9, 30, tzinfo=timezone.utc)
    book = PositionLotBook(contract_multiplier=20)

    with pytest.raises(ValueError, match="open direction"):
        book.apply_trade(
            TradeRecord(
                trade_id="trade-open",
                order_id="order-open",
                instrument_id="UR609",
                direction=Direction.NONE,
                offset=OffsetFlag.OPEN,
                quantity=1,
                price=Decimal("1900"),
                traded_at=opened_at,
            )
        )

    assert book.mark_to_market("UR609", Decimal("1900"), opened_at + timedelta(minutes=1)) == []
