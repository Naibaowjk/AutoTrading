from decimal import Decimal

from autotrading.domain import AccountSnapshot, Direction, IntentAction, OffsetFlag, OrderIntent, RuntimeMode
from autotrading.risk import RiskGateway, RiskLimits


def make_open_long(quantity: int = 1, limit_price: Decimal | None = None) -> OrderIntent:
    return OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=quantity,
        limit_price=limit_price,
        reason="test open long",
    )


def make_cancel() -> OrderIntent:
    return OrderIntent(
        instrument_id="UR609",
        action=IntentAction.CANCEL_ORDER,
        direction=Direction.NONE,
        offset=OffsetFlag.NONE,
        quantity=1,
        reason="test cancel",
    )


def make_account() -> AccountSnapshot:
    return AccountSnapshot(
        trading_day="2026-05-13",
        equity=Decimal("100000"),
        available=Decimal("90000"),
        margin_used=Decimal("0"),
        daily_pnl=Decimal("0"),
        mode=RuntimeMode.CTP_SIM,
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
        account=make_account(),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="live",
        session_is_open=True,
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
        account=make_account(),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="paper",
        session_is_open=True,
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
        account=make_account(),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="paper",
        session_is_open=True,
    )

    assert decision.approved
    assert decision.reasons == []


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

    decision = gateway.evaluate(
        make_open_long(limit_price=Decimal("1909.5")),
        account=make_account(),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="ctp_sim",
        session_is_open=True,
    )

    assert decision.approved is False
    assert "price tick" in " ".join(decision.reasons)


def test_risk_gateway_rejects_when_session_is_closed() -> None:
    gateway = RiskGateway(
        RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=1,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            allowed_instruments={"UR609"},
        )
    )

    decision = gateway.evaluate(
        make_open_long(),
        account=make_account(),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="ctp_sim",
        session_is_open=False,
    )

    assert decision.approved is False
    assert "trading session is closed" in decision.reasons


def test_risk_gateway_rejects_when_cancel_limit_is_exceeded() -> None:
    gateway = RiskGateway(
        RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=1,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            max_cancels_per_day=2,
            allowed_instruments={"UR609"},
        )
    )

    decision = gateway.evaluate(
        make_cancel(),
        account=make_account(),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=2,
        mode="ctp_sim",
        session_is_open=True,
    )

    assert decision.approved is False
    assert "max cancels per day exceeded" in decision.reasons


def test_risk_gateway_rejects_open_orders_when_disabled() -> None:
    gateway = RiskGateway(
        RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=1,
            max_short_qty=1,
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            allow_open_orders=False,
            allowed_instruments={"UR609"},
        )
    )

    decision = gateway.evaluate(
        make_open_long(),
        account=make_account(),
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="ctp_sim",
        session_is_open=True,
    )

    assert decision.approved is False
    assert "open orders are disabled" in decision.reasons
