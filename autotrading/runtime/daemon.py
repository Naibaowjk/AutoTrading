from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from autotrading.config import RuntimeConfig
from autotrading.events import Event, EventType
from autotrading.store.repository import TradingStore


@dataclass
class DaemonRuntimePaths:
    run_id: str
    run_dir: Path
    report_dir: Path
    journal_path: Path
    web_url: str


class DaemonApp:
    def __init__(
        self,
        *,
        runtime: RuntimeConfig,
        broker_factory: Callable[[], Any],
        llm_factory: Callable[[], tuple[Any, Any]],
    ):
        self.runtime = runtime
        self.broker_factory = broker_factory
        self.llm_factory = llm_factory
        self.store = TradingStore(runtime.database_path)
        self.broker: Any | None = None
        self.paths = DaemonRuntimePaths(
            run_id="daemon",
            run_dir=Path(runtime.run_dir),
            report_dir=Path(runtime.run_dir) / "reports",
            journal_path=Path(runtime.run_dir) / "events.jsonl",
            web_url=f"http://{runtime.web_host}:{runtime.web_port}",
        )

    def initialize(self) -> None:
        self.paths.run_dir.mkdir(parents=True, exist_ok=True)
        self.paths.report_dir.mkdir(parents=True, exist_ok=True)
        self.store.upsert_service_status(
            service_name="daemon",
            status="initializing",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
        self.store.append_event(
            Event(
                type=EventType.DAEMON_STARTED,
                payload={"status": "initializing", "web_url": self.paths.web_url},
            )
        )

    def connect_broker(self, *, instrument: Any) -> None:
        broker = self.broker_factory()
        broker.connect()
        account = broker.query_account()
        positions = broker.query_positions()
        self.store.save_account_snapshot(account)
        for position in positions:
            self.store.save_position_snapshot(position)
        broker.subscribe_market_data([instrument.instrument_id])
        self.broker = broker

    def run_once_for_test(self) -> None:
        self.initialize()
        self.store.upsert_service_status(
            service_name="daemon",
            status="running",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )

    def run_forever(self) -> None:
        import signal
        import time

        running = True

        def request_stop(signum: int, frame: Any) -> None:
            nonlocal running
            running = False

        signal.signal(signal.SIGTERM, request_stop)
        signal.signal(signal.SIGINT, request_stop)
        self.initialize()
        self.store.upsert_service_status(
            service_name="daemon",
            status="running",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
        while running:
            time.sleep(1)
        self.stop()

    def stop(self) -> None:
        self.store.upsert_service_status(
            service_name="daemon",
            status="stopped",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
        self.store.append_event(Event(type=EventType.DAEMON_STOPPED, payload={"status": "stopped"}))
