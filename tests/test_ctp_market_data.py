from decimal import Decimal

from autotrading.broker.ctp import CtpBrokerAdapter, OpenCtpMarketGateway
from autotrading.config import CtpConfig
from autotrading.domain import MarketTickSnapshot, RuntimeMode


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


class FakeMarketGateway:
    def __init__(self) -> None:
        self.subscriptions: list[str] = []
        self.disconnected = False

    def connect(self) -> None:
        return None

    def disconnect(self) -> None:
        self.disconnected = True

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        self.subscriptions.extend(instrument_ids)

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        return MarketTickSnapshot(
            instrument_id=instrument_id,
            trading_day="20260513",
            update_time="09:30:00",
            last_price=Decimal("1909"),
        )


def test_ctp_adapter_delegates_market_data_subscription() -> None:
    trader = object()
    market = FakeMarketGateway()
    adapter = CtpBrokerAdapter(make_ctp_config(), gateway=trader, market_gateway=market)

    adapter.subscribe_market_data(["UR609"])
    tick = adapter.latest_tick("UR609")

    assert market.subscriptions == ["UR609"]
    assert tick.last_price == Decimal("1909")


def test_ctp_adapter_disconnects_market_gateway() -> None:
    trader = FakeMarketGateway()
    market = FakeMarketGateway()
    adapter = CtpBrokerAdapter(make_ctp_config(), gateway=trader, market_gateway=market)

    adapter.disconnect()

    assert trader.disconnected is True
    assert market.disconnected is True


class FakeMdApi:
    def __init__(self) -> None:
        self.subscribed = None

    def SubscribeMarketData(self, instrument_ids, count: int) -> int:
        self.subscribed = (instrument_ids, count)
        if instrument_ids != [b"UR609"]:
            raise TypeError("list must contain strings")
        return 0


def test_open_ctp_market_gateway_encodes_instrument_ids_for_mdapi() -> None:
    gateway = OpenCtpMarketGateway(make_ctp_config())
    api = FakeMdApi()
    gateway._api = api
    gateway._connected = True

    gateway.subscribe_market_data(["UR609"])

    assert api.subscribed == ([b"UR609"], 1)
