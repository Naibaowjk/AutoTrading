from decimal import Decimal

from tradingagents.futures_schemas import (
    FuturesAction,
    FuturesDailyPlan,
    FuturesOrderIntent,
    FuturesTriggerCondition,
)


def test_futures_daily_plan_supports_intraday_triggers() -> None:
    plan = FuturesDailyPlan(
        instrument_id="UR609",
        bias="neutral_to_long",
        thesis="观察基差与盘面共振",
        max_exposure_hands=1,
        key_levels=[Decimal("1880"), Decimal("1910")],
        invalidation_conditions=["跌破 1880 且现货走弱"],
        triggers=[
            FuturesTriggerCondition(
                name="break_above_1910",
                expression="last_price >= 1910",
                rationale="突破关键压力位",
            )
        ],
    )

    assert plan.triggers[0].name == "break_above_1910"
    assert plan.max_exposure_hands == 1


def test_order_intent_accepts_wait_and_trade_actions() -> None:
    wait_intent = FuturesOrderIntent(
        instrument_id="UR609",
        action=FuturesAction.WAIT,
        quantity=1,
        confidence=0.2,
        reason="数据不足",
    )
    long_intent = FuturesOrderIntent(
        instrument_id="UR609",
        action=FuturesAction.OPEN_LONG,
        quantity=1,
        limit_price=Decimal("1909"),
        confidence=0.7,
        reason="多 Agent 汇总结论",
    )

    assert wait_intent.action == FuturesAction.WAIT
    assert long_intent.limit_price == Decimal("1909")
