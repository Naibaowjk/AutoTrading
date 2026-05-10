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
