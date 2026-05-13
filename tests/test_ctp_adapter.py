from decimal import Decimal
from types import SimpleNamespace

from autotrading.broker.ctp import (
    CtpBrokerAdapter,
    OpenCtpTraderGateway,
    _map_ctp_account,
    _map_ctp_positions,
)
from autotrading.config import CtpConfig
from autotrading.domain import (
    AccountSnapshot,
    Direction,
    IntentAction,
    OffsetFlag,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    OrderType,
    PositionSnapshot,
    RuntimeMode,
    TradeRecord,
)


def make_ctp_config() -> CtpConfig:
    return CtpConfig(
        mode=RuntimeMode.CTP_SIM,
        broker_id="9999",
        investor_id="demo_user",
        password="demo_password",
        app_id="simnow_client_test",
        auth_code="0000000000000000",
        market_front="tcp://182.254.243.31:30011",
        trade_front="tcp://182.254.243.31:30001",
        product_info="autotrade",
    )


def test_ctp_adapter_exposes_validated_config():
    adapter = CtpBrokerAdapter(make_ctp_config())

    assert adapter.config.broker_id == "9999"


class FakeGateway:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.account = AccountSnapshot(
            trading_day="20260512",
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
            daily_pnl=Decimal("12.5"),
            mode=RuntimeMode.CTP_SIM,
        )
        self.positions = [
            PositionSnapshot(
                instrument_id="UR609",
                long_qty=2,
                short_qty=1,
                long_available=2,
                short_available=1,
                long_avg_price=Decimal("1888"),
                short_avg_price=Decimal("1895"),
            )
        ]
        self.orders: list[OrderRecord] = []
        self.trades: list[TradeRecord] = []

    def connect(self) -> None:
        self.calls.append("connect")

    def disconnect(self) -> None:
        self.calls.append("disconnect")

    def query_account(self) -> AccountSnapshot:
        self.calls.append("query_account")
        return self.account

    def query_positions(self) -> list[PositionSnapshot]:
        self.calls.append("query_positions")
        return self.positions

    def query_orders(self) -> list[OrderRecord]:
        self.calls.append("query_orders")
        return self.orders

    def query_trades(self) -> list[TradeRecord]:
        self.calls.append("query_trades")
        return self.trades

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        self.calls.append("submit_order")
        record = OrderRecord(
            order_id="runtime-order-1",
            intent_id=intent.intent_id,
            broker_order_ref="12",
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
        self.orders.append(record)
        return record

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        self.calls.append("cancel_order")
        if not self.orders:
            return None
        self.orders[0].status = OrderStatus.CANCELED
        return self.orders[0]


def test_ctp_adapter_delegates_queries_to_gateway():
    gateway = FakeGateway()
    adapter = CtpBrokerAdapter(make_ctp_config(), gateway=gateway)

    adapter.connect()
    account = adapter.query_account()
    positions = adapter.query_positions()
    adapter.disconnect()

    assert account.available == Decimal("90000")
    assert positions[0].instrument_id == "UR609"
    assert gateway.calls == ["connect", "query_account", "query_positions", "disconnect"]


def test_ctp_adapter_delegates_order_methods_to_gateway():
    gateway = FakeGateway()
    adapter = CtpBrokerAdapter(make_ctp_config(), gateway=gateway)
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.LIMIT,
        limit_price=Decimal("1909"),
        reason="graph approved",
    )

    order = adapter.submit_order(intent)
    canceled = adapter.cancel_order(order.order_id)

    assert order.status == OrderStatus.CANCELED
    assert canceled is not None
    assert canceled.broker_order_ref == "12"
    assert gateway.calls == ["submit_order", "cancel_order"]


def test_map_ctp_account_to_domain_snapshot():
    raw = SimpleNamespace(
        TradingDay="20260512",
        Balance=100000.25,
        Available=88000.5,
        CurrMargin=12000.75,
        PositionProfit=-25.5,
        CloseProfit=40,
    )

    account = _map_ctp_account(raw, mode=RuntimeMode.LIVE)

    assert account.trading_day == "20260512"
    assert account.equity == Decimal("100000.25")
    assert account.available == Decimal("88000.5")
    assert account.margin_used == Decimal("12000.75")
    assert account.daily_pnl == Decimal("14.5")
    assert account.mode == RuntimeMode.LIVE


def test_trader_gateway_copies_ctp_callback_rows_before_callback_memory_changes():
    gateway = OpenCtpTraderGateway(make_ctp_config())
    request_id, pending = gateway._new_pending("query trading account")
    raw = SimpleNamespace(
        TradingDay="20260513",
        Balance=100000.25,
        Available=88000.5,
        CurrMargin=12000.75,
        PositionProfit=-25.5,
        CloseProfit=40,
    )

    gateway._record_response(request_id, raw, rsp_info=None, is_last=True)
    raw.TradingDay = "蝎鄌"
    raw.Balance = Decimal("3.37751211E-314")

    rows = gateway._wait_for_pending(request_id, pending)
    account = _map_ctp_account(rows[-1], mode=RuntimeMode.CTP_SIM)

    assert account.trading_day == "20260513"
    assert account.equity == Decimal("100000.25")


def test_map_ctp_positions_aggregates_long_and_short_rows():
    rows = [
        SimpleNamespace(
            InstrumentID="UR609",
            PosiDirection="2",
            Position=3,
            LongFrozen=1,
            ShortFrozen=0,
            OpenCost=Decimal("5664"),
        ),
        SimpleNamespace(
            InstrumentID="UR609",
            PosiDirection="2",
            Position=1,
            LongFrozen=0,
            ShortFrozen=0,
            OpenCost=Decimal("1888"),
        ),
        SimpleNamespace(
            InstrumentID="UR609",
            PosiDirection="3",
            Position=2,
            LongFrozen=0,
            ShortFrozen=1,
            OpenCost=Decimal("3790"),
        ),
        SimpleNamespace(
            InstrumentID="UR610",
            PosiDirection="3",
            Position=0,
            LongFrozen=0,
            ShortFrozen=0,
            OpenCost=Decimal("0"),
        ),
    ]

    positions = _map_ctp_positions(rows)

    assert len(positions) == 1
    position = positions[0]
    assert position.instrument_id == "UR609"
    assert position.long_qty == 4
    assert position.short_qty == 2
    assert position.long_available == 3
    assert position.short_available == 1
    assert position.long_avg_price == Decimal("1888")
    assert position.short_avg_price == Decimal("1895")
