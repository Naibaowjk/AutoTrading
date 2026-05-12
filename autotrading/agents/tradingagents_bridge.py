from __future__ import annotations

from autotrading.domain import Direction, IntentAction, OffsetFlag, OrderIntent, OrderType
from tradingagents.futures_schemas import FuturesAction, FuturesExecutionDecision, FuturesOrderIntent


_ACTION_MAP: dict[FuturesAction, tuple[IntentAction, Direction, OffsetFlag]] = {
    FuturesAction.OPEN_LONG: (IntentAction.OPEN_LONG, Direction.LONG, OffsetFlag.OPEN),
    FuturesAction.OPEN_SHORT: (IntentAction.OPEN_SHORT, Direction.SHORT, OffsetFlag.OPEN),
    FuturesAction.CLOSE_LONG: (IntentAction.CLOSE_LONG, Direction.SHORT, OffsetFlag.CLOSE),
    FuturesAction.CLOSE_SHORT: (IntentAction.CLOSE_SHORT, Direction.LONG, OffsetFlag.CLOSE),
    FuturesAction.REDUCE_LONG: (IntentAction.REDUCE_LONG, Direction.SHORT, OffsetFlag.CLOSE),
    FuturesAction.REDUCE_SHORT: (IntentAction.REDUCE_SHORT, Direction.LONG, OffsetFlag.CLOSE),
    FuturesAction.CANCEL_ORDER: (IntentAction.CANCEL_ORDER, Direction.NONE, OffsetFlag.NONE),
    FuturesAction.WAIT: (IntentAction.WAIT, Direction.NONE, OffsetFlag.NONE),
    FuturesAction.EMERGENCY_STOP_RECOMMENDATION: (
        IntentAction.EMERGENCY_STOP_RECOMMENDATION,
        Direction.NONE,
        OffsetFlag.NONE,
    ),
}


def convert_futures_intent(intent: FuturesOrderIntent, *, source: str) -> OrderIntent:
    action, direction, offset = _ACTION_MAP[intent.action]
    return OrderIntent(
        instrument_id=intent.instrument_id,
        action=action,
        direction=direction,
        offset=offset,
        quantity=intent.quantity,
        order_type=OrderType.LIMIT if intent.limit_price is not None else OrderType.MARKET,
        limit_price=intent.limit_price,
        stop_loss=intent.stop_loss,
        take_profit=intent.take_profit,
        confidence=intent.confidence,
        reason=intent.reason,
        source=source,
    )


def convert_execution_decision(
    decision: FuturesExecutionDecision,
    *,
    source: str,
) -> OrderIntent:
    return convert_futures_intent(decision.order_intent, source=source)
