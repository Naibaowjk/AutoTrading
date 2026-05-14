from decimal import Decimal

from autotrading.domain import (
    AccountSnapshot,
    Direction,
    IntentAction,
    OffsetFlag,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    OrderType,
    RuntimeMode,
)
from autotrading.runtime.control import ManualOrderRequest, TradingControl
from autotrading.runtime.orchestrator import RuntimeOrchestrator
from autotrading.risk import RiskDecision
from autotrading.store.repository import TradingStore


def fake_daily_runner(**kwargs):
    return None


def fake_intraday_runner(**kwargs):
    return None


class FakeRiskGateway:
    def evaluate(self, *args, **kwargs):
        return RiskDecision(approved=True, reasons=[])


class FakeBroker:
    def __init__(self) -> None:
        self.orders: dict[str, OrderRecord] = {}

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        record = OrderRecord(
            order_id="order-1",
            intent_id=intent.intent_id,
            instrument_id=intent.instrument_id,
            action=intent.action,
            direction=intent.direction,
            offset=intent.offset,
            quantity=intent.quantity,
            order_type=intent.order_type,
            limit_price=intent.limit_price,
            status=OrderStatus.SUBMITTED,
            reason="submitted",
        )
        self.orders[record.order_id] = record
        return record

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        order = self.orders.get(order_id)
        if order is None:
            return None
        order.status = OrderStatus.CANCELED
        return order

    def drain_runtime_events(self) -> list:
        return []


def make_orchestrator(tmp_path) -> RuntimeOrchestrator:
    orchestrator = RuntimeOrchestrator(
        broker=FakeBroker(),
        daily_runner=fake_daily_runner,
        intraday_runner=fake_intraday_runner,
        risk_gateway=FakeRiskGateway(),
        event_journal_path=tmp_path / "events.jsonl",
        store=TradingStore(tmp_path / "autotrading.db"),
    )
    orchestrator.bootstrap(
        account=AccountSnapshot(
            trading_day="20260515",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
            mode=RuntimeMode.CTP_SIM,
        ),
        positions=[],
    )
    return orchestrator


def test_manual_order_requires_confirmation(tmp_path) -> None:
    control = TradingControl(make_orchestrator(tmp_path))
    request = ManualOrderRequest(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=Decimal("1909"),
        reason="operator test",
        confirm=False,
    )

    result = control.submit_manual_order(request)

    assert result.accepted is False
    assert "confirmation required" in result.message


def test_pause_and_resume_toggle_auto_trading(tmp_path) -> None:
    orchestrator = make_orchestrator(tmp_path)
    control = TradingControl(orchestrator)

    paused = control.pause()
    resumed = control.resume()

    assert paused.accepted is True
    assert resumed.accepted is True
    assert orchestrator.auto_trading_enabled is True


def test_manual_order_submits_when_confirmed(tmp_path) -> None:
    control = TradingControl(make_orchestrator(tmp_path))
    request = ManualOrderRequest(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=Decimal("1909"),
        reason="operator test",
        confirm=True,
    )

    result = control.submit_manual_order(request)

    assert result.accepted is True
    assert result.order_id == "order-1"


def test_cancel_order_requests_broker_cancel(tmp_path) -> None:
    control = TradingControl(make_orchestrator(tmp_path))
    request = ManualOrderRequest(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=Decimal("1909"),
        reason="operator test",
        confirm=True,
    )
    submitted = control.submit_manual_order(request)

    result = control.cancel_order(submitted.order_id or "missing")

    assert result.accepted is True
    assert result.order_id == "order-1"
