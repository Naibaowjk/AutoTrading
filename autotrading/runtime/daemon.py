from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import uvicorn

from autotrading.config import RuntimeConfig
from autotrading.events import Event, EventType
from autotrading.runtime.state import RuntimeState
from autotrading.store.repository import TradingStore
from autotrading.web.app import create_status_app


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
        self.state = RuntimeState(environment="ctp_sim")
        self._initialized = False
        self._web_server: Any | None = None
        self._web_thread: threading.Thread | None = None
        self.paths = DaemonRuntimePaths(
            run_id="daemon",
            run_dir=Path(runtime.run_dir),
            report_dir=Path(runtime.run_dir) / "reports",
            journal_path=Path(runtime.run_dir) / "events.jsonl",
            web_url=f"http://{runtime.web_host}:{runtime.web_port}",
        )

    def initialize(self) -> None:
        if self._initialized:
            return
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
        self._initialized = True

    def connect_broker(self, *, instrument: Any) -> None:
        broker = self.broker_factory()
        broker.connect()
        account = broker.query_account()
        positions = broker.query_positions()
        self.state.connected = True
        self.state.set_account(account)
        self.state.set_positions(positions)
        self.store.save_account_snapshot(account)
        for position in positions:
            self.store.save_position_snapshot(position)
        broker.subscribe_market_data([instrument.instrument_id])
        self.broker = broker

    def start_web_server(self) -> None:
        if self._web_server is not None:
            return
        web_app = create_status_app(self.state, store=self.store)
        config = uvicorn.Config(
            web_app,
            host=self.runtime.web_host,
            port=self.runtime.web_port,
            log_level="info",
        )
        self._web_server = uvicorn.Server(config)
        self._web_thread = threading.Thread(
            target=self._web_server.run,
            name="autotrading-web",
            daemon=True,
        )
        self._web_thread.start()

    def run_once_for_test(self) -> None:
        self.initialize()
        self._mark_running()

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
        self.start_web_server()
        self._mark_running()
        try:
            while running:
                time.sleep(1)
        finally:
            self.stop()

    def stop(self) -> None:
        if self._web_server is not None:
            self._web_server.should_exit = True
        if self._web_thread is not None and self._web_thread.is_alive() and threading.current_thread() is not self._web_thread:
            self._web_thread.join(timeout=5)
        self.store.upsert_service_status(
            service_name="daemon",
            status="stopped",
            web_url=self.paths.web_url,
            pid=None,
            last_error=None,
        )
        self.store.append_event(Event(type=EventType.DAEMON_STOPPED, payload={"status": "stopped"}))

    def _mark_running(self) -> None:
        current = self.store.get_service_status()
        self.store.upsert_service_status(
            service_name="daemon",
            status="running",
            web_url=self.paths.web_url,
            pid=None,
            last_error=current.get("last_error"),
        )
