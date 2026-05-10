from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from autotrading.domain import AccountSnapshot, IntentAction, OrderIntent


class RiskLimits(BaseModel):
    max_daily_loss: Decimal = Field(gt=Decimal("0"))
    max_long_qty: int = Field(ge=0)
    max_short_qty: int = Field(ge=0)
    max_margin_used: Decimal = Field(ge=Decimal("0"))
    max_orders_per_day: int = Field(ge=0)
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
        mode: str,
    ) -> RiskDecision:
        reasons: list[str] = []

        if self.limits.kill_switch_active:
            reasons.append("kill switch is active")

        if mode == "live" and not self.limits.live_unlocked:
            reasons.append("live mode is locked")

        if intent.instrument_id not in self.limits.allowed_instruments:
            reasons.append("instrument is not allowed")

        if account.daily_pnl <= -self.limits.max_daily_loss:
            reasons.append("daily loss limit exceeded")

        if account.margin_used > self.limits.max_margin_used:
            reasons.append("max margin used exceeded")

        if orders_today >= self.limits.max_orders_per_day:
            reasons.append("max orders per day exceeded")

        if intent.action == IntentAction.OPEN_LONG:
            if current_long_qty + intent.quantity > self.limits.max_long_qty:
                reasons.append("max long quantity exceeded")
        elif intent.action == IntentAction.OPEN_SHORT:
            if current_short_qty + intent.quantity > self.limits.max_short_qty:
                reasons.append("max short quantity exceeded")

        return RiskDecision(approved=not reasons, reasons=reasons)
