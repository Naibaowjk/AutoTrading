from decimal import Decimal
from types import SimpleNamespace

from autotrading.broker.ctp import CtpBrokerAdapter, OpenCtpTraderGateway
from autotrading.config import CtpConfig
from autotrading.domain import (
    Direction,
    IntentAction,
    OffsetFlag,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    OrderType,
    RuntimeMode,
)
from autotrading.events import Event, EventType


class FakeOrderGateway:
    def __init__(self) -> None:
        self.orders: dict[str, OrderRecord] = {}
        self.runtime_events = [Event(type=EventType.CTP_CONNECTED, payload={})]

    def connect(self) -> None:
        return None

    def disconnect(self) -> None:
        return None

    def query_account(self):  # pragma: no cover - not used by this test
        raise AssertionError("not used")

    def query_positions(self):  # pragma: no cover - not used by this test
        raise AssertionError("not used")

    def query_orders(self) -> list[OrderRecord]:
        return list(self.orders.values())

    def query_trades(self) -> list:
        return []

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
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
        self.orders[record.order_id] = record
        return record

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        order = self.orders.get(order_id)
        if order is not None:
            order.status = OrderStatus.CANCELED
        return order

    def drain_runtime_events(self) -> list[Event]:
        events = list(self.runtime_events)
        self.runtime_events.clear()
        return events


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


def test_submit_order_maps_to_order_record() -> None:
    adapter = CtpBrokerAdapter(make_ctp_config(), gateway=FakeOrderGateway())
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        limit_price=Decimal("1909"),
        reason="graph approved",
    )

    record = adapter.submit_order(intent)

    assert record.status == OrderStatus.SUBMITTED
    assert record.instrument_id == "UR609"
    assert record.broker_order_ref is not None


def test_cancel_order_uses_broker_identifiers() -> None:
    adapter = CtpBrokerAdapter(make_ctp_config(), gateway=FakeOrderGateway())
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        limit_price=Decimal("1909"),
        reason="graph approved",
    )
    order = adapter.submit_order(intent)

    canceled = adapter.cancel_order(order.order_id)

    assert canceled is not None
    assert canceled.status == OrderStatus.CANCELED


def test_ctp_adapter_drains_gateway_runtime_events() -> None:
    adapter = CtpBrokerAdapter(make_ctp_config(), gateway=FakeOrderGateway())

    events = adapter.drain_runtime_events()

    assert [event.type for event in events] == [EventType.CTP_CONNECTED]
    assert adapter.drain_runtime_events() == []


class FakeInputOrderField:
    pass


class FakeInputOrderActionField:
    pass


class FakeTraderApi:
    def __init__(self) -> None:
        self.inserted = None
        self.canceled = None

    def ReqOrderInsert(self, req, request_id: int) -> int:
        self.inserted = (req, request_id)
        return 0

    def ReqOrderAction(self, req, request_id: int) -> int:
        self.canceled = (req, request_id)
        return 0


def make_fake_tdapi():
    return SimpleNamespace(
        CThostFtdcInputOrderField=FakeInputOrderField,
        CThostFtdcInputOrderActionField=FakeInputOrderActionField,
        THOST_FTDC_D_Buy="0",
        THOST_FTDC_D_Sell="1",
        THOST_FTDC_OF_Open="0",
        THOST_FTDC_OF_Close="1",
        THOST_FTDC_OF_CloseToday="3",
        THOST_FTDC_OF_CloseYesterday="4",
        THOST_FTDC_OPT_LimitPrice="2",
        THOST_FTDC_OPT_AnyPrice="1",
        THOST_FTDC_TC_GFD="3",
        THOST_FTDC_VC_AV="1",
        THOST_FTDC_CC_Immediately="1",
        THOST_FTDC_HF_Speculation="1",
        THOST_FTDC_AF_Delete="0",
    )


def test_trader_gateway_builds_ctp_order_insert_request() -> None:
    api = FakeTraderApi()
    gateway = OpenCtpTraderGateway(make_ctp_config())
    gateway._tdapi = make_fake_tdapi()
    gateway._api = api
    gateway._connected = True
    gateway._front_id = 11
    gateway._session_id = 22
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

    record = gateway.submit_order(intent)

    req, request_id = api.inserted
    assert request_id == 1
    assert req.BrokerID == "9999"
    assert req.InvestorID == "demo_user"
    assert req.InstrumentID == "UR609"
    assert req.Direction == "0"
    assert req.CombOffsetFlag == "0"
    assert req.LimitPrice == 1909.0
    assert req.VolumeTotalOriginal == 1
    assert req.OrderRef == record.broker_order_ref
    assert record.status == OrderStatus.SUBMITTED
    assert record.front_id == 11
    assert record.session_id == 22


def test_trader_gateway_builds_ctp_cancel_request_from_stored_order() -> None:
    api = FakeTraderApi()
    gateway = OpenCtpTraderGateway(make_ctp_config())
    gateway._tdapi = make_fake_tdapi()
    gateway._api = api
    gateway._connected = True
    gateway._front_id = 11
    gateway._session_id = 22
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
    order = gateway.submit_order(intent)

    canceled = gateway.cancel_order(order.order_id)

    req, request_id = api.canceled
    assert request_id == 2
    assert canceled is not None
    assert req.BrokerID == "9999"
    assert req.InvestorID == "demo_user"
    assert req.OrderRef == order.broker_order_ref
    assert req.FrontID == 11
    assert req.SessionID == 22
    assert req.InstrumentID == "UR609"
    assert req.ActionFlag == "0"


def test_trader_gateway_emits_order_and_trade_runtime_events() -> None:
    api = FakeTraderApi()
    gateway = OpenCtpTraderGateway(make_ctp_config())
    gateway._tdapi = make_fake_tdapi()
    gateway._api = api
    gateway._connected = True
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
    order = gateway.submit_order(intent)

    gateway._on_order(
        SimpleNamespace(
            OrderRef=order.broker_order_ref,
            InstrumentID="UR609",
            Direction="0",
            CombOffsetFlag="0",
            VolumeTotalOriginal=1,
            VolumeTraded=0,
            OrderPriceType="2",
            LimitPrice=1909,
            OrderStatus="3",
            StatusMsg="accepted",
        )
    )
    gateway._on_trade(
        SimpleNamespace(
            TradeID="trade-1",
            OrderRef=order.broker_order_ref,
            InstrumentID="UR609",
            Direction="0",
            OffsetFlag="0",
            Volume=1,
            Price=1909,
        )
    )

    events = gateway.drain_runtime_events()

    assert [event.type for event in events] == [EventType.ORDER, EventType.TRADE]
    assert events[0].payload["status"] == "accepted"
    assert events[1].payload["trade_id"] == "trade-1"


def test_trader_gateway_emits_order_and_cancel_rejection_events() -> None:
    api = FakeTraderApi()
    gateway = OpenCtpTraderGateway(make_ctp_config())
    gateway._tdapi = make_fake_tdapi()
    gateway._api = api
    gateway._connected = True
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
    order = gateway.submit_order(intent)
    rsp_info = SimpleNamespace(ErrorID=3, ErrorMsg="reject")

    gateway._on_order_insert_error(SimpleNamespace(OrderRef=order.broker_order_ref), rsp_info)
    gateway._on_order_action_error(SimpleNamespace(OrderRef=order.broker_order_ref), rsp_info)

    events = gateway.drain_runtime_events()

    assert [event.type for event in events] == [EventType.ORDER_REJECTED, EventType.CANCEL_REJECTED]
    assert "reject" in events[0].payload["reason"]
    assert "reject" in events[1].payload["reason"]


def test_trader_gateway_disconnect_and_reconnect_generate_runtime_events() -> None:
    gateway = OpenCtpTraderGateway(make_ctp_config())

    gateway._on_front_connected()
    first_events = gateway.drain_runtime_events()
    assert [event.type for event in first_events] == [EventType.CTP_CONNECTED]

    gateway._on_front_disconnected(0x1001)
    disconnected_events = gateway.drain_runtime_events()
    assert disconnected_events[0].type == EventType.CTP_DISCONNECTED
    assert disconnected_events[0].payload["reason"] == 0x1001

    gateway._on_front_connected()
    reconnected_events = gateway.drain_runtime_events()
    assert [event.type for event in reconnected_events] == [EventType.CTP_RECONNECTED]
