from autotrading.config import RuntimeConfig
import autotrading.runtime.daemon_manager as daemon_manager_module
from autotrading.runtime.daemon_manager import DaemonManager


def test_launchd_plist_contains_foreground_command(tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "db.sqlite"),
        pid_dir=str(tmp_path / "daemon"),
        daemon_log_dir=str(tmp_path / "logs"),
    )
    manager = DaemonManager(runtime)

    plist = manager.render_launchd_plist(runtime_config_path=tmp_path / "runtime.yml")

    assert "com.autotrading.daemon" in plist
    assert "daemon" in plist
    assert "foreground" in plist


def test_start_reports_starting_while_child_process_boots(monkeypatch, tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "db.sqlite"),
        pid_dir=str(tmp_path / "daemon"),
        daemon_log_dir=str(tmp_path / "logs"),
    )
    manager = DaemonManager(runtime)
    manager.startup_wait_seconds = 0

    class FakeProcess:
        pass

    monkeypatch.setattr(daemon_manager_module.subprocess, "Popen", lambda *args, **kwargs: FakeProcess())

    status = manager.start(tmp_path / "runtime.yml", no_open=True)

    assert status.status == "starting"


def test_wait_for_startup_requires_web_health(monkeypatch, tmp_path) -> None:
    runtime = RuntimeConfig(
        database_path=str(tmp_path / "db.sqlite"),
        pid_dir=str(tmp_path / "daemon"),
        daemon_log_dir=str(tmp_path / "logs"),
    )
    manager = DaemonManager(runtime)
    manager.startup_wait_seconds = 0
    manager.store.upsert_service_status(
        service_name="daemon",
        status="running",
        web_url=manager.web_url,
        pid=None,
        last_error=None,
    )
    monkeypatch.setattr(manager, "_web_responding", lambda: False)

    status = manager._wait_for_startup()

    assert status.status == "starting"
