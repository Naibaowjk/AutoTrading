from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from autotrading.domain import AccountSnapshot, MarketTickSnapshot, PositionSnapshot


@dataclass
class RuntimeState:
    environment: str
    account: AccountSnapshot | None = None
    positions: dict[str, PositionSnapshot] = field(default_factory=dict)
    market_ticks: dict[str, MarketTickSnapshot] = field(default_factory=dict)
    latest_daily_plan: Any | None = None
    latest_decision: Any | None = None
    connected: bool = False
    last_error: str | None = None

    def set_account(self, account: AccountSnapshot) -> None:
        self.account = account

    def set_positions(self, positions: list[PositionSnapshot]) -> None:
        self.positions = {item.instrument_id: item for item in positions}

    def set_tick(self, tick: MarketTickSnapshot) -> None:
        self.market_ticks[tick.instrument_id] = tick
