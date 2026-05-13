from decimal import Decimal

from autotrading.domain import AccountSnapshot, MarketTickSnapshot, PositionSnapshot, RuntimeMode
from autotrading.runtime.state import RuntimeState
from autotrading.runtime.triggers import evaluate_trigger_expression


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
    state.set_positions([PositionSnapshot(instrument_id="UR609", long_qty=1, long_available=1)])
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


def test_trigger_expression_matches_latest_price() -> None:
    tick = MarketTickSnapshot(
        instrument_id="UR609",
        trading_day="20260513",
        update_time="09:31:00",
        last_price=Decimal("1910"),
    )

    assert evaluate_trigger_expression("last_price >= 1910", tick=tick) is True
    assert evaluate_trigger_expression("last_price < 1900", tick=tick) is False
