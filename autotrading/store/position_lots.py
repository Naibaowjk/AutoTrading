from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from autotrading.domain import Direction, OffsetFlag, TradeRecord


@dataclass
class PositionLotMetric:
    lot_id: str
    instrument_id: str
    direction: Direction
    quantity: int
    open_price: Decimal
    last_price: Decimal
    unrealized_pnl: Decimal
    holding_seconds: int
    profit_seconds: int
    longest_profit_seconds: int
    max_unrealized_pnl: Decimal
    drawdown_from_max: Decimal


@dataclass
class _Lot:
    lot_id: str
    instrument_id: str
    direction: Direction
    quantity: int
    open_price: Decimal
    open_time: datetime
    first_profit_at: datetime | None = None
    longest_profit_seconds: int = 0
    max_unrealized_pnl: Decimal = Decimal("0")


class PositionLotBook:
    def __init__(self, *, contract_multiplier: int):
        self.contract_multiplier = Decimal(contract_multiplier)
        self._lots: list[_Lot] = []

    def apply_trade(self, trade: TradeRecord) -> None:
        if trade.offset == OffsetFlag.OPEN:
            if trade.direction not in {Direction.LONG, Direction.SHORT}:
                raise ValueError(f"unsupported open direction: {trade.direction}")
            self._lots.append(
                _Lot(
                    lot_id=trade.trade_id,
                    instrument_id=trade.instrument_id,
                    direction=trade.direction,
                    quantity=trade.quantity,
                    open_price=trade.price,
                    open_time=trade.traded_at,
                )
            )
            return

        if trade.offset not in {OffsetFlag.CLOSE, OffsetFlag.CLOSE_TODAY, OffsetFlag.CLOSE_YESTERDAY}:
            raise ValueError(f"unsupported offset for position lot: {trade.offset}")

        self._close_quantity(trade)

    def mark_to_market(
        self,
        instrument_id: str,
        last_price: Decimal,
        marked_at: datetime,
    ) -> list[PositionLotMetric]:
        metrics: list[PositionLotMetric] = []
        for lot in self._lots:
            if lot.instrument_id != instrument_id:
                continue

            pnl = self._pnl(lot, last_price)
            if pnl > 0 and lot.first_profit_at is None:
                lot.first_profit_at = marked_at
            elif pnl <= 0:
                lot.first_profit_at = None

            profit_seconds = (
                int((marked_at - lot.first_profit_at).total_seconds())
                if lot.first_profit_at
                else 0
            )
            lot.longest_profit_seconds = max(lot.longest_profit_seconds, profit_seconds)
            lot.max_unrealized_pnl = max(lot.max_unrealized_pnl, pnl)
            metrics.append(
                PositionLotMetric(
                    lot_id=lot.lot_id,
                    instrument_id=lot.instrument_id,
                    direction=lot.direction,
                    quantity=lot.quantity,
                    open_price=lot.open_price,
                    last_price=last_price,
                    unrealized_pnl=pnl,
                    holding_seconds=int((marked_at - lot.open_time).total_seconds()),
                    profit_seconds=profit_seconds,
                    longest_profit_seconds=lot.longest_profit_seconds,
                    max_unrealized_pnl=lot.max_unrealized_pnl,
                    drawdown_from_max=pnl - lot.max_unrealized_pnl,
                )
            )
        return metrics

    def _pnl(self, lot: _Lot, last_price: Decimal) -> Decimal:
        if lot.direction == Direction.LONG:
            return (last_price - lot.open_price) * self.contract_multiplier * Decimal(lot.quantity)
        if lot.direction == Direction.SHORT:
            return (lot.open_price - last_price) * self.contract_multiplier * Decimal(lot.quantity)
        raise ValueError(f"unsupported lot direction: {lot.direction}")

    def _close_quantity(self, trade: TradeRecord) -> None:
        closed_lot_direction = self._closed_lot_direction(trade)
        matching_lots = [
            lot
            for lot in self._lots
            if lot.instrument_id == trade.instrument_id and lot.direction == closed_lot_direction
        ]
        available_quantity = sum(lot.quantity for lot in matching_lots)
        if available_quantity < trade.quantity:
            raise ValueError(
                f"unmatched close quantity for {trade.instrument_id}: "
                f"requested {trade.quantity}, available {available_quantity}"
            )

        remaining = trade.quantity
        for lot in matching_lots:
            if remaining <= 0:
                break

            previous_quantity = lot.quantity
            closed = min(previous_quantity, remaining)
            remaining -= closed
            lot.quantity = previous_quantity - closed
            if lot.quantity == 0:
                self._lots.remove(lot)
            else:
                lot.max_unrealized_pnl *= Decimal(lot.quantity) / Decimal(previous_quantity)

    def _closed_lot_direction(self, trade: TradeRecord) -> Direction:
        if trade.direction == Direction.SHORT:
            return Direction.LONG
        if trade.direction == Direction.LONG:
            return Direction.SHORT
        raise ValueError(f"unsupported close direction: {trade.direction}")
