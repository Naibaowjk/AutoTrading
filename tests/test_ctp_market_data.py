from decimal import Decimal

from autotrading.broker.ctp import CtpBrokerAdapter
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
        market_front="tcp://180.168.146.187:10211",
        trade_front="tcp://180.168.146.187:10201",
        product_info="autotrading",
    )


class FakeMarketGateway:
    def __init__(self) -> None:
        self.subscriptions: list[str] = []

    def connect(self) -> None:
        return None

    def disconnect(self) -> None:
        return None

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
