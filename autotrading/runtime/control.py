from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from autotrading.domain import Direction, IntentAction, OffsetFlag, OrderIntent, OrderType


class ManualOrderRequest(BaseModel):
    instrument_id: str = Field(min_length=1)
    action: IntentAction
    direction: Direction
    offset: OffsetFlag
    quantity: int = Field(default=1, ge=1)
    order_type: OrderType = OrderType.LIMIT
    limit_price: Decimal | None = None
    reason: str = Field(min_length=1)
    confirm: bool = False


class CommandResult(BaseModel):
    accepted: bool
    message: str
    order_id: str | None = None


class TradingControl:
    def __init__(self, orchestrator):
        self.orchestrator = orchestrator

    def pause(self) -> CommandResult:
        self.orchestrator.auto_trading_enabled = False
        return CommandResult(accepted=True, message="auto trading paused")

    def resume(self) -> CommandResult:
        self.orchestrator.auto_trading_enabled = True
        return CommandResult(accepted=True, message="auto trading resumed")

    def submit_manual_order(self, request: ManualOrderRequest) -> CommandResult:
        if not request.confirm:
            return CommandResult(accepted=False, message="confirmation required")
        intent = OrderIntent(
            instrument_id=request.instrument_id,
            action=request.action,
            direction=request.direction,
            offset=request.offset,
            quantity=request.quantity,
            order_type=request.order_type,
            limit_price=request.limit_price,
            reason=request.reason,
            source="operator",
        )
        order = self.orchestrator.submit_intent(intent)
        if order is None:
            return CommandResult(accepted=False, message="risk rejected or no order submitted")
        return CommandResult(accepted=True, message="order submitted", order_id=order.order_id)

    def cancel_order(self, order_id: str) -> CommandResult:
        order = self.orchestrator.cancel_order(order_id)
        if order is None:
            return CommandResult(accepted=False, message="order not found")
        return CommandResult(accepted=True, message="cancel requested", order_id=order.order_id)
