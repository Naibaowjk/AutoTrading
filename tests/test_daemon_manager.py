from autotrading.config import RuntimeConfig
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
