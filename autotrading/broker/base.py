from __future__ import annotations

from typing import Protocol

from autotrading.domain import (
    AccountSnapshot,
    MarketTickSnapshot,
    OrderIntent,
    OrderRecord,
    PositionSnapshot,
    TradeRecord,
)


class BrokerAdapter(Protocol):
    def connect(self) -> None: ...

    def disconnect(self) -> None: ...

    def query_account(self) -> AccountSnapshot: ...

    def query_positions(self) -> list[PositionSnapshot]: ...

    def query_orders(self) -> list[OrderRecord]: ...

    def query_trades(self) -> list[TradeRecord]: ...

    def subscribe_market_data(self, instrument_ids: list[str]) -> None: ...

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot: ...

    def submit_order(self, intent: OrderIntent) -> OrderRecord: ...

    def cancel_order(self, order_id: str) -> OrderRecord | None: ...
