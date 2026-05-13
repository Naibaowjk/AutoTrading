from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from autotrading.domain import AccountSnapshot, IntentAction, OffsetFlag, OrderIntent


class RiskLimits(BaseModel):
    max_daily_loss: Decimal = Field(gt=Decimal("0"))
    max_long_qty: int = Field(ge=0)
    max_short_qty: int = Field(ge=0)
    max_margin_used: Decimal = Field(ge=Decimal("0"))
    max_orders_per_day: int = Field(ge=0)
    max_cancels_per_day: int = Field(default=0, ge=0)
    max_order_quantity: int = Field(default=1, ge=1)
    allow_open_orders: bool = True
    allow_close_orders: bool = True
    instrument_price_ticks: dict[str, Decimal] = Field(default_factory=dict)
    live_unlocked: bool = False
    allowed_instruments: set[str] = Field(default_factory=set)
    kill_switch_active: bool = False


class RiskDecision(BaseModel):
    approved: bool
    reasons: list[str] = Field(default_factory=list)


class RiskGateway:
    def __init__(self, limits: RiskLimits):
        self.limits = limits

    def evaluate(
        self,
        intent: OrderIntent,
        *,
        account: AccountSnapshot,
        current_long_qty: int,
        current_short_qty: int,
        orders_today: int,
        cancels_today: int,
        mode: str,
        session_is_open: bool,
    ) -> RiskDecision:
        reasons: list[str] = []

        if self.limits.kill_switch_active:
            reasons.append("kill switch is active")

        if mode == "live" and not self.limits.live_unlocked:
            reasons.append("live mode is locked")

        if not session_is_open:
            reasons.append("trading session is closed")

        if intent.instrument_id not in self.limits.allowed_instruments:
            reasons.append("instrument is not allowed")

        if account.daily_pnl <= -self.limits.max_daily_loss:
            reasons.append("daily loss limit exceeded")

        if account.margin_used > self.limits.max_margin_used:
            reasons.append("max margin used exceeded")

        if orders_today >= self.limits.max_orders_per_day:
            reasons.append("max orders per day exceeded")

        if intent.action == IntentAction.CANCEL_ORDER and cancels_today >= self.limits.max_cancels_per_day:
            reasons.append("max cancels per day exceeded")

        if intent.quantity > self.limits.max_order_quantity:
            reasons.append("max order quantity exceeded")

        if _is_open_intent(intent) and not self.limits.allow_open_orders:
            reasons.append("open orders are disabled")

        if _is_close_intent(intent) and not self.limits.allow_close_orders:
            reasons.append("close orders are disabled")

        price_tick = self.limits.instrument_price_ticks.get(intent.instrument_id)
        if intent.limit_price is not None and price_tick is not None and price_tick > Decimal("0"):
            if intent.limit_price % price_tick != Decimal("0"):
                reasons.append("limit price does not match price tick")

        if intent.action == IntentAction.OPEN_LONG:
            if current_long_qty + intent.quantity > self.limits.max_long_qty:
                reasons.append("max long quantity exceeded")
        elif intent.action == IntentAction.OPEN_SHORT:
            if current_short_qty + intent.quantity > self.limits.max_short_qty:
                reasons.append("max short quantity exceeded")

        return RiskDecision(approved=not reasons, reasons=reasons)


def _is_open_intent(intent: OrderIntent) -> bool:
    return intent.action in {IntentAction.OPEN_LONG, IntentAction.OPEN_SHORT} or intent.offset == OffsetFlag.OPEN


def _is_close_intent(intent: OrderIntent) -> bool:
    return intent.action in {
        IntentAction.CLOSE_LONG,
        IntentAction.CLOSE_SHORT,
        IntentAction.REDUCE_LONG,
        IntentAction.REDUCE_SHORT,
    } or intent.offset in {OffsetFlag.CLOSE, OffsetFlag.CLOSE_TODAY, OffsetFlag.CLOSE_YESTERDAY}
