from decimal import Decimal

from autotrading.config import InstrumentConfig, RuntimeConfig
from autotrading.domain import AccountSnapshot, MarketTickSnapshot, RuntimeMode
from autotrading.runtime.daemon import DaemonApp


class FakeBroker:
    def __init__(self) -> None:
        self.connected = False
        self.instrument_ids: list[str] = []

    def connect(self) -> None:
        self.connected = True

    def disconnect(self) -> None:
        self.connected = False

    def query_account(self) -> AccountSnapshot:
        return AccountSnapshot(
            trading_day="20260515",
            equity=Decimal("20500000"),
            available=Decimal("20500000"),
            margin_used=Decimal("0"),
            mode=RuntimeMode.CTP_SIM,
        )

    def query_positions(self) -> list:
        return []

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        self.instrument_ids = instrument_ids

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        return MarketTickSnapshot(
            instrument_id=instrument_id,
            trading_day="20260515",
            update_time="09:30:00",
            last_price=Decimal("1909"),
        )

    def drain_runtime_events(self) -> list:
        return []


def test_daemon_connects_broker_and_persists_account(tmp_path) -> None:
    broker = FakeBroker()
    runtime = RuntimeConfig(database_path=str(tmp_path / "db.sqlite"), run_dir=str(tmp_path / "run"))
    instrument = InstrumentConfig(
        profile="urea",
        exchange_id="CZCE",
        product_id="UR",
        instrument_id="UR609",
        contract_multiplier=20,
        price_tick=Decimal("1"),
    )
    daemon = DaemonApp(runtime=runtime, broker_factory=lambda: broker, llm_factory=lambda: (None, None))

    daemon.connect_broker(instrument=instrument)

    assert broker.connected is True
    assert broker.instrument_ids == ["UR609"]
    assert daemon.store.latest_account() is not None
