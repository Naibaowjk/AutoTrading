from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

from autotrading.domain import (
    AccountSnapshot,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    PositionSnapshot,
    TradeRecord,
)


class PaperBrokerAdapter:
    def __init__(self, last_prices: dict[str, Decimal] | None = None):
        self.last_prices = last_prices or {}
        self._orders: list[OrderRecord] = []
        self._trades: list[TradeRecord] = []
        self._connected = False

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def query_account(self) -> AccountSnapshot:
        return AccountSnapshot(
            trading_day="paper",
            equity=Decimal("100000"),
            available=Decimal("100000"),
            margin_used=Decimal("0"),
            daily_pnl=Decimal("0"),
        )

    def query_positions(self) -> list[PositionSnapshot]:
        return []

    def query_orders(self) -> list[OrderRecord]:
        return list(self._orders)

    def query_trades(self) -> list[TradeRecord]:
        return list(self._trades)

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        order = OrderRecord(
            order_id=uuid4().hex,
            intent_id=intent.intent_id,
            instrument_id=intent.instrument_id,
            action=intent.action,
            direction=intent.direction,
            offset=intent.offset,
            quantity=intent.quantity,
            order_type=intent.order_type,
            limit_price=intent.limit_price,
            reason=intent.reason,
        )

        fill_price = intent.limit_price or self.last_prices.get(intent.instrument_id)
        if fill_price is None:
            order.status = OrderStatus.REJECTED
            order.reason = "missing last price for paper fill"
            self._orders.append(order)
            return order

        order.status = OrderStatus.FILLED
        order.filled_quantity = intent.quantity
        trade = TradeRecord(
            trade_id=uuid4().hex,
            order_id=order.order_id,
            instrument_id=intent.instrument_id,
            direction=intent.direction,
            offset=intent.offset,
            quantity=intent.quantity,
            price=fill_price,
        )
        self._orders.append(order)
        self._trades.append(trade)
        return order

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        for order in self._orders:
            if order.order_id == order_id and order.status == OrderStatus.SUBMITTED:
                order.status = OrderStatus.CANCELED
                return order
        return None
