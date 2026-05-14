from decimal import Decimal

from autotrading.domain import (
    AccountSnapshot,
    Direction,
    IntentAction,
    MarketTickSnapshot,
    OffsetFlag,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    OrderType,
    RuntimeMode,
)
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.risk import RiskDecision
from autotrading.runtime.orchestrator import RuntimeOrchestrator
from autotrading.store.repository import TradingStore
from tradingagents.futures.daily_graph import FuturesDailyDecision
from tradingagents.futures_schemas import (
    FuturesAction,
    FuturesDailyPlan,
    FuturesExecutionDecision,
    FuturesOrderIntent,
    FuturesRiskReview,
    FuturesTriggerCondition,
)


def fake_daily_runner(**kwargs):
    return FuturesDailyDecision(
        instrument_id="UR609",
        trading_day="2026-05-13",
        daily_plan=FuturesDailyPlan(
            instrument_id="UR609",
            bias="neutral_to_long",
            thesis="基差支撑，等待盘中突破",
            max_exposure_hands=1,
            key_levels=[Decimal("1910")],
            invalidation_conditions=["跌破 1880"],
            triggers=[
                FuturesTriggerCondition(
                    name="break_above_1910",
                    expression="last_price >= 1910",
                    rationale="突破关键价位",
                )
            ],
        ),
        agent_notes=["daily_ready"],
    )


def fake_intraday_runner(**kwargs):
    return FuturesExecutionDecision(
        summary="突破关键位，允许试单",
        order_intent=FuturesOrderIntent(
            instrument_id="UR609",
            action=FuturesAction.OPEN_LONG,
            quantity=1,
            limit_price=Decimal("1910"),
            confidence=0.71,
            reason="触发位突破",
        ),
        risk_review=FuturesRiskReview(
            approved_for_execution=True,
            concerns=[],
            constraints=["单笔 1 手"],
        ),
    )


class FakeRiskGateway:
    def evaluate(self, *args, **kwargs):
        return RiskDecision(approved=True, reasons=[])


class FakeBroker:
    def __init__(self) -> None:
        self.runtime_events: list[Event] = []

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        return OrderRecord(
            order_id="order-1",
            intent_id=intent.intent_id,
            instrument_id=intent.instrument_id,
            action=IntentAction.OPEN_LONG,
            direction=Direction.LONG,
            offset=OffsetFlag.OPEN,
            quantity=1,
            order_type=OrderType.LIMIT,
            limit_price=Decimal("1910"),
            status=OrderStatus.SUBMITTED,
            reason="submitted",
        )

    def drain_runtime_events(self) -> list[Event]:
        events = list(self.runtime_events)
        self.runtime_events.clear()
        return events


def test_orchestrator_runs_daily_plan_and_executes_intraday_decision(tmp_path) -> None:
    orchestrator = RuntimeOrchestrator(
        broker=FakeBroker(),
        daily_runner=fake_daily_runner,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=tmp_path / "events.jsonl",
    )
    orchestrator.bootstrap(
        account=AccountSnapshot(
            trading_day="20260513",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
            mode=RuntimeMode.CTP_SIM,
        )
    )
    orchestrator.run_daily_plan()
    record = orchestrator.handle_tick(
        MarketTickSnapshot(
            instrument_id="UR609",
            trading_day="20260513",
            update_time="09:31:00",
            last_price=Decimal("1910"),
        )
    )

    assert orchestrator.state.latest_daily_plan is not None
    assert record is not None
    assert record.status in {OrderStatus.SUBMITTED, OrderStatus.ACCEPTED}


def test_orchestrator_drains_broker_runtime_events_to_journal(tmp_path) -> None:
    broker = FakeBroker()
    broker.runtime_events.append(Event(type=EventType.CTP_CONNECTED, payload={"channel": "trader"}))
    event_journal_path = tmp_path / "events.jsonl"
    orchestrator = RuntimeOrchestrator(
        broker=broker,
        daily_runner=fake_daily_runner,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=event_journal_path,
    )

    drained = orchestrator.drain_broker_runtime_events()

    events = list(JsonlEventJournal(event_journal_path).read_all())
    assert [event.type for event in drained] == [EventType.CTP_CONNECTED]
    assert [event.type for event in events] == [EventType.CTP_CONNECTED]
    assert broker.runtime_events == []


def test_orchestrator_skips_unsupported_trigger_expressions(tmp_path) -> None:
    def daily_runner_with_complex_trigger(**kwargs):
        decision = fake_daily_runner(**kwargs)
        decision.daily_plan.triggers[0].expression = "last_price >= 1900 && volume > 20日均量的1.2倍"
        return decision

    orchestrator = RuntimeOrchestrator(
        broker=FakeBroker(),
        daily_runner=daily_runner_with_complex_trigger,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=tmp_path / "events.jsonl",
    )
    orchestrator.bootstrap(
        account=AccountSnapshot(
            trading_day="20260513",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
            mode=RuntimeMode.CTP_SIM,
        )
    )

    orchestrator.run_daily_plan()
    record = orchestrator.handle_tick(
        MarketTickSnapshot(
            instrument_id="UR609",
            trading_day="20260513",
            update_time="09:31:00",
            last_price=Decimal("1910"),
        )
    )

    assert record is None


def test_orchestrator_persists_events_and_account_to_store(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    orchestrator = RuntimeOrchestrator(
        broker=FakeBroker(),
        daily_runner=fake_daily_runner,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=tmp_path / "events.jsonl",
        store=store,
    )
    account = AccountSnapshot(
        trading_day="20260515",
        equity=Decimal("100000"),
        available=Decimal("90000"),
        margin_used=Decimal("10000"),
        mode=RuntimeMode.CTP_SIM,
    )

    orchestrator.bootstrap(account=account, positions=[])
    orchestrator.run_daily_plan()

    assert store.latest_account() is not None
    assert [event.type for event in store.list_events(limit=3)] == [EventType.AGENT_DECISION]
