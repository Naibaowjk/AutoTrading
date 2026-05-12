from decimal import Decimal

from autotrading.agents.tradingagents_bridge import convert_execution_decision, convert_futures_intent
from autotrading.domain import Direction, IntentAction, OffsetFlag
from tradingagents.futures_schemas import (
    FuturesAction,
    FuturesExecutionDecision,
    FuturesOrderIntent,
    FuturesRiskReview,
)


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


def test_bridge_converts_execution_decision_order_intent():
    decision = FuturesExecutionDecision(
        summary="执行做多",
        order_intent=FuturesOrderIntent(
            instrument_id="UR609",
            action=FuturesAction.OPEN_LONG,
            quantity=1,
            limit_price=Decimal("1910"),
            confidence=0.71,
            reason="触发位突破",
        ),
        risk_review=FuturesRiskReview(
            approved_for_execution=True,
            concerns=[],
            constraints=["单笔 1 手"],
        ),
    )

    intent = convert_execution_decision(decision, source="intraday_graph")

    assert intent.action == IntentAction.OPEN_LONG
    assert intent.limit_price == Decimal("1910")
