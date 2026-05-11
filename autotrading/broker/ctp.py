from __future__ import annotations

from autotrading.config import CtpConfig
from autotrading.domain import AccountSnapshot, OrderIntent, OrderRecord, PositionSnapshot, TradeRecord


class CtpBrokerAdapter:
    def __init__(self, config: CtpConfig):
        self.config = config

    def connect(self) -> None:
        self._not_implemented()

    def disconnect(self) -> None:
        self._not_implemented()

    def query_account(self) -> AccountSnapshot:
        self._not_implemented()

    def query_positions(self) -> list[PositionSnapshot]:
        self._not_implemented()

    def query_orders(self) -> list[OrderRecord]:
        self._not_implemented()

    def query_trades(self) -> list[TradeRecord]:
        self._not_implemented()

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        self._not_implemented()

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        self._not_implemented()

    def _not_implemented(self) -> None:
        raise NotImplementedError("CTP runtime integration is not implemented in Phase 2")
