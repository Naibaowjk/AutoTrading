from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_serializer


class RuntimeMode(StrEnum):
    BACKTEST = "backtest"
    PAPER = "paper"
    CTP_SIM = "ctp_sim"
    LIVE = "live"


class Direction(StrEnum):
    LONG = "long"
    SHORT = "short"
    NONE = "none"


class OffsetFlag(StrEnum):
    OPEN = "open"
    CLOSE = "close"
    CLOSE_TODAY = "close_today"
    CLOSE_YESTERDAY = "close_yesterday"
    NONE = "none"


class IntentAction(StrEnum):
    OPEN_LONG = "open_long"
    OPEN_SHORT = "open_short"
    CLOSE_LONG = "close_long"
    CLOSE_SHORT = "close_short"
    REDUCE_LONG = "reduce_long"
    REDUCE_SHORT = "reduce_short"
    CANCEL_ORDER = "cancel_order"
    WAIT = "wait"
    EMERGENCY_STOP_RECOMMENDATION = "emergency_stop_recommendation"


class OrderType(StrEnum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(StrEnum):
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELED = "canceled"
    REJECTED = "rejected"


class Model(BaseModel):
    model_config = ConfigDict(
        use_enum_values=False,
        validate_assignment=True,
    )

    @field_serializer("*", when_used="json")
    def serialize_decimal(self, value: Any) -> Any:
        if isinstance(value, Decimal):
            return str(value)
        return value


class FuturesInstrument(Model):
    instrument_id: str
    exchange_id: str = "CZCE"
    product_id: str = "UR"
    name: str = "Urea Futures"
    contract_multiplier: int = Field(gt=0)
    price_tick: Decimal = Field(gt=Decimal("0"))
    is_main_contract: bool = True

    @classmethod
    def main_urea(cls, instrument_id: str) -> "FuturesInstrument":
        return cls(
            instrument_id=instrument_id,
            exchange_id="CZCE",
            product_id="UR",
            name="ZCE Urea Main Contract",
            contract_multiplier=20,
            price_tick=Decimal("1"),
            is_main_contract=True,
        )


class AccountSnapshot(Model):
    trading_day: str
    equity: Decimal = Field(ge=Decimal("0"))
    available: Decimal = Field(ge=Decimal("0"))
    margin_used: Decimal = Field(ge=Decimal("0"))
    daily_pnl: Decimal = Decimal("0")
    mode: RuntimeMode = RuntimeMode.PAPER


class PositionSnapshot(Model):
    instrument_id: str
    long_qty: int = Field(default=0, ge=0)
    short_qty: int = Field(default=0, ge=0)
    long_available: int = Field(default=0, ge=0)
    short_available: int = Field(default=0, ge=0)
    long_avg_price: Decimal | None = None
    short_avg_price: Decimal | None = None

    @property
    def net_qty(self) -> int:
        return self.long_qty - self.short_qty


class MarketTickSnapshot(Model):
    instrument_id: str
    trading_day: str
    update_time: str
    last_price: Decimal = Field(gt=Decimal("0"))
    bid_price_1: Decimal | None = None
    ask_price_1: Decimal | None = None
    volume: int | None = None
    open_interest: Decimal | None = None


class OrderIntent(Model):
    intent_id: str = Field(default_factory=lambda: uuid4().hex)
    instrument_id: str
    action: IntentAction
    direction: Direction = Direction.NONE
    offset: OffsetFlag = OffsetFlag.NONE
    quantity: int = Field(ge=1)
    order_type: OrderType = OrderType.LIMIT
    limit_price: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reason: str = Field(min_length=1)
    source: str = "manual"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class OrderRecord(Model):
    order_id: str
    intent_id: str
    broker_order_ref: str | None = None
    front_id: int | None = None
    session_id: int | None = None
    exchange_order_id: str | None = None
    instrument_id: str
    action: IntentAction
    direction: Direction
    offset: OffsetFlag
    quantity: int = Field(ge=1)
    filled_quantity: int = Field(default=0, ge=0)
    order_type: OrderType
    limit_price: Decimal | None = None
    status: OrderStatus = OrderStatus.SUBMITTED
    reason: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TradeRecord(Model):
    trade_id: str
    order_id: str
    instrument_id: str
    direction: Direction
    offset: OffsetFlag
    quantity: int = Field(ge=1)
    price: Decimal = Field(gt=Decimal("0"))
    traded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
