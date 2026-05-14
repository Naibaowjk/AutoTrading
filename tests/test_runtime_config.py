from decimal import Decimal
from pathlib import Path

from autotrading.config import RuntimeConfig, load_instrument_config, load_runtime_config


def test_load_runtime_config(tmp_path: Path) -> None:
    path = tmp_path / "runtime.yml"
    path.write_text(
        "\n".join(
            [
                "timezone: Asia/Shanghai",
                "daily_research_time: '08:30'",
                "intraday_trigger_interval_seconds: 60",
                "web_host: 127.0.0.1",
                "web_port: 8765",
                "log_dir: logs",
                "run_dir: run/live",
            ]
        ),
        encoding="utf-8",
    )

    config = load_runtime_config(path)

    assert config.timezone == "Asia/Shanghai"
    assert config.web_port == 8765
    assert config.intraday_trigger_interval_seconds == 60


def test_runtime_config_has_daemon_persistence_defaults() -> None:
    config = RuntimeConfig()

    assert config.web_host == "127.0.0.1"
    assert config.web_port == 8765
    assert config.database_path == "data/autotrading.db"
    assert config.pid_dir == "data/daemon"
    assert config.daemon_log_dir == "logs"
    assert config.auto_open_web is True
    assert config.enable_trading_controls is True


def test_load_instrument_config_for_urea(tmp_path: Path) -> None:
    path = tmp_path / "urea.yml"
    path.write_text(
        "\n".join(
            [
                "profile: urea",
                "exchange_id: CZCE",
                "product_id: UR",
                "instrument_id: UR609",
                "contract_multiplier: 20",
                "price_tick: '1'",
                "enabled: true",
            ]
        ),
        encoding="utf-8",
    )

    config = load_instrument_config(path)

    assert config.profile == "urea"
    assert config.exchange_id == "CZCE"
    assert config.price_tick == Decimal("1")
