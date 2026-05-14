from typer.testing import CliRunner

from autotrading.cli import app


def test_daemon_status_reports_stopped_with_temp_runtime(tmp_path) -> None:
    config_path = tmp_path / "runtime.yml"
    config_path.write_text(
        "\n".join(
            [
                "timezone: Asia/Shanghai",
                "daily_research_time: '08:30'",
                "intraday_trigger_interval_seconds: 60",
                "web_host: 127.0.0.1",
                "web_port: 8765",
                "log_dir: logs",
                "run_dir: run/live",
                f"database_path: {tmp_path / 'autotrading.db'}",
                f"pid_dir: {tmp_path / 'daemon'}",
                "daemon_log_dir: logs",
                "auto_open_web: false",
                "enable_trading_controls: true",
            ]
        ),
        encoding="utf-8",
    )

    result = CliRunner().invoke(app, ["daemon", "status", "--runtime-config", str(config_path)])

    assert result.exit_code == 0
    assert "stopped" in result.stdout
