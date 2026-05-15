from autotrading.config import RuntimeConfig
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
