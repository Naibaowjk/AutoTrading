from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from autotrading.agents.tradingagents_bridge import convert_execution_decision
from autotrading.domain import (
    AccountSnapshot,
    IntentAction,
    MarketTickSnapshot,
    OrderIntent,
    OrderRecord,
    PositionSnapshot,
)
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.runtime.state import RuntimeState
from autotrading.runtime.triggers import evaluate_trigger_expression


class RuntimeOrchestrator:
    def __init__(
        self,
        *,
        broker: Any,
        daily_runner: Callable[..., Any],
        intraday_runner: Callable[..., Any],
        risk_gateway: Any,
        event_journal_path: str | Path,
        store: Any | None = None,
    ):
        self.broker = broker
        self.daily_runner = daily_runner
        self.intraday_runner = intraday_runner
        self.risk_gateway = risk_gateway
        self.state = RuntimeState(environment="simnow")
        self.journal = JsonlEventJournal(event_journal_path)
        self.store = store
        self.orders_today = 0
        self.cancels_today = 0
        self.auto_trading_enabled = True

    def bootstrap(
        self,
        *,
        account: AccountSnapshot,
        positions: list[PositionSnapshot] | None = None,
    ) -> None:
        self.state.set_account(account)
        self.state.set_positions(positions or [])
        if self.store is not None:
            self.store.save_account_snapshot(account)

    def run_daily_plan(self) -> Any:
        decision = self.daily_runner(
            account=self.state.account,
            positions=list(self.state.positions.values()),
        )
        self.state.latest_daily_plan = decision.daily_plan
        self._append_event(Event(type=EventType.AGENT_DECISION, payload=_payload(decision)))
        return decision

    def drain_broker_runtime_events(self) -> list[Event]:
        drain = getattr(self.broker, "drain_runtime_events", None)
        if drain is None:
            return []
        events = list(drain())
        for event in events:
            self._append_event(event)
        return events

    def handle_tick(self, tick: MarketTickSnapshot) -> OrderRecord | None:
        self.state.set_tick(tick)
        self._append_event(Event(type=EventType.MARKET_TICK, payload=tick.model_dump(mode="json")))

        if self.state.latest_daily_plan is None:
            return None

        trigger = first_matching_trigger(self.state.latest_daily_plan, tick)
        if trigger is None:
            return None

        account = self._require_account()
        decision = self.intraday_runner(
            tick=tick,
            trigger=trigger,
            account=account,
            positions=list(self.state.positions.values()),
            daily_plan=self.state.latest_daily_plan,
        )
        self.state.latest_decision = decision
        self._append_event(Event(type=EventType.AGENT_DECISION, payload=_payload(decision)))

        if not decision.risk_review.approved_for_execution:
            self._append_event(
                Event(
                    type=EventType.RISK_REJECTED,
                    payload={"reasons": decision.risk_review.concerns},
                )
            )
            return None

        if not self.auto_trading_enabled:
            return None

        runtime_intent = convert_execution_decision(decision, source="intraday_graph")
        return self.submit_intent(runtime_intent)

    def submit_intent(self, runtime_intent: OrderIntent) -> OrderRecord | None:
        account = self._require_account()
        risk = self.risk_gateway.evaluate(
            runtime_intent,
            account=account,
            current_long_qty=self._position_for(runtime_intent.instrument_id).long_qty,
            current_short_qty=self._position_for(runtime_intent.instrument_id).short_qty,
            orders_today=self.orders_today,
            cancels_today=self.cancels_today,
            mode=account.mode.value,
            session_is_open=True,
        )
        self._append_event(
            Event(
                type=EventType.RISK_APPROVED if risk.approved else EventType.RISK_REJECTED,
                payload=risk.model_dump(mode="json"),
            )
        )
        if not risk.approved or runtime_intent.action == IntentAction.WAIT:
            return None

        record = self.broker.submit_order(runtime_intent)
        self.orders_today += 1
        self._append_event(Event(type=EventType.ORDER, payload=record.model_dump(mode="json")))
        if self.store is not None:
            self.store.upsert_order(record.model_dump(mode="json"))
        self.drain_broker_runtime_events()
        return record

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        order = self.broker.cancel_order(order_id)
        if order is not None:
            self.cancels_today += 1
            self._append_event(Event(type=EventType.ORDER, payload=order.model_dump(mode="json")))
            if self.store is not None:
                self.store.upsert_order(order.model_dump(mode="json"))
        return order

    def _append_event(self, event: Event) -> None:
        self.journal.append(event)
        if self.store is not None:
            self.store.append_event(event)

    def _require_account(self) -> AccountSnapshot:
        if self.state.account is None:
            raise RuntimeError("Runtime account snapshot is not initialized")
        return self.state.account

    def _position_for(self, instrument_id: str) -> PositionSnapshot:
        return self.state.positions.get(instrument_id, PositionSnapshot(instrument_id=instrument_id))


def first_matching_trigger(daily_plan: Any, tick: MarketTickSnapshot) -> Any | None:
    for trigger in getattr(daily_plan, "triggers", []):
        try:
            matched = evaluate_trigger_expression(trigger.expression, tick=tick)
        except ValueError:
            continue
        if matched:
            return trigger
    return None


def _payload(value: Any) -> dict[str, Any]:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return value
    return {"value": repr(value)}
