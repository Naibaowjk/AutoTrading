from types import SimpleNamespace
from decimal import Decimal

import autotrading.runtime.daemon as daemon_module
from autotrading.config import RuntimeConfig
from autotrading.domain import MarketTickSnapshot
from autotrading.runtime.daemon import DaemonApp


def test_daemon_app_can_run_one_fake_cycle(tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "autotrading.db"),
        pid_dir=str(tmp_path / "daemon"),
        run_dir=str(tmp_path / "run"),
        log_dir=str(tmp_path / "logs"),
        daemon_log_dir=str(tmp_path / "logs"),
    )
    app = DaemonApp(runtime=runtime, broker_factory=lambda: None, llm_factory=lambda: (None, None))

    app.run_once_for_test()

    assert app.store.get_service_status()["status"] == "running"


def test_daemon_app_starts_embedded_web_server(monkeypatch, tmp_path) -> None:
    started: list[tuple[str, int]] = []

    class FakeConfig:
        def __init__(self, app, host: str, port: int, log_level: str) -> None:
            self.app = app
            self.host = host
            self.port = port
            self.log_level = log_level

    class FakeServer:
        def __init__(self, config: FakeConfig) -> None:
            self.config = config
            self.should_exit = False

        def run(self) -> None:
            started.append((self.config.host, self.config.port))

    monkeypatch.setattr(
        daemon_module,
        "uvicorn",
        SimpleNamespace(Config=FakeConfig, Server=FakeServer),
        raising=False,
    )
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "autotrading.db"),
        run_dir=str(tmp_path / "run"),
        web_host="127.0.0.1",
        web_port=8765,
    )
    app = DaemonApp(runtime=runtime, broker_factory=lambda: None, llm_factory=lambda: (None, None))

    app.start_web_server()

    assert app._web_thread is not None
    app._web_thread.join(timeout=1)
    assert started == [("127.0.0.1", 8765)]


def test_daemon_app_runs_attached_trading_cycle(tmp_path) -> None:
    class FakeBroker:
        def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
            return MarketTickSnapshot(
                instrument_id=instrument_id,
                trading_day="20260515",
                update_time="09:31:00",
                last_price=Decimal("1909"),
            )

    class FakeOrchestrator:
        def __init__(self) -> None:
            self.handled: list[MarketTickSnapshot] = []
            self.drained = False

        def handle_tick(self, tick: MarketTickSnapshot) -> None:
            self.handled.append(tick)

        def drain_broker_runtime_events(self) -> None:
            self.drained = True

    runtime = RuntimeConfig(database_path=str(tmp_path / "autotrading.db"), run_dir=str(tmp_path / "run"))
    app = DaemonApp(runtime=runtime, broker_factory=lambda: None, llm_factory=lambda: (None, None))
    app.broker = FakeBroker()
    orchestrator = FakeOrchestrator()
    app.attach_trading_loop(orchestrator=orchestrator, instrument_id="UR609")

    app.run_trading_cycle_once()

    assert [tick.last_price for tick in orchestrator.handled] == [Decimal("1909")]
    assert orchestrator.drained is True
