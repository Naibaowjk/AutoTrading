from autotrading.config import RuntimeConfig
from autotrading.runtime.daemon import DaemonApp
from autotrading.store.repository import TradingStore


def test_daemon_app_initializes_store_and_status(tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "autotrading.db"),
        pid_dir=str(tmp_path / "daemon"),
        run_dir=str(tmp_path / "run"),
        log_dir=str(tmp_path / "logs"),
        daemon_log_dir=str(tmp_path / "logs"),
    )

    app = DaemonApp(runtime=runtime, broker_factory=lambda: None, llm_factory=lambda: (None, None))
    app.initialize()

    store = TradingStore(runtime.database_path)
    status = store.get_service_status()
    assert status["status"] == "initializing"
    assert status["web_url"] == "http://127.0.0.1:8765"
