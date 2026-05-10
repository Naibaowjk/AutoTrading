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
