from decimal import Decimal

import pytest
from pydantic import ValidationError

from autotrading.config import load_ctp_config, load_risk_config
from autotrading.domain import RuntimeMode


def test_load_valid_ctp_config(tmp_path):
    path = tmp_path / "ctp.yml"
    path.write_text(
        """
mode: ctp_sim
broker_id: "9999"
investor_id: "demo_user"
password: "demo_password"
app_id: "simnow_client_test"
auth_code: "0000000000000000"
market_front: "tcp://182.254.243.31:30011"
trade_front: "tcp://182.254.243.31:30001"
product_info: "autotrade"
""".strip(),
        encoding="utf-8",
    )

    config = load_ctp_config(path)

    assert config.mode == RuntimeMode.CTP_SIM
    assert config.broker_id == "9999"
    assert config.flow_dir == "data/ctp-flow"
    assert config.query_timeout_seconds == 20
    assert config.settlement_confirm is True
    assert config.safe_summary()["password"] == "***"
    assert config.safe_summary()["auth_code"] == "***"


def test_load_ctp_config_accepts_runtime_fields(tmp_path):
    path = tmp_path / "ctp.yml"
    path.write_text(
        """
mode: live
broker_id: "2071"
investor_id: "real_user"
password: "real_password"
app_id: "client_app"
auth_code: "client_auth_code"
market_front: "tcp://md"
trade_front: "tcp://td"
product_info: "autotrade"
flow_dir: "run/ctp-flow"
query_timeout_seconds: 12
settlement_confirm: false
""".strip(),
        encoding="utf-8",
    )

    config = load_ctp_config(path)

    assert config.mode == RuntimeMode.LIVE
    assert config.flow_dir == "run/ctp-flow"
    assert config.query_timeout_seconds == 12
    assert config.settlement_confirm is False


def test_ctp_config_rejects_non_positive_query_timeout(tmp_path):
    path = tmp_path / "ctp.yml"
    path.write_text(
        """
mode: ctp_sim
broker_id: "9999"
investor_id: "demo_user"
password: "demo_password"
app_id: "simnow_client_test"
auth_code: "0000000000000000"
market_front: "tcp://md"
trade_front: "tcp://td"
query_timeout_seconds: 0
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_ctp_config(path)


def test_ctp_config_rejects_product_info_longer_than_ctp_field(tmp_path):
    path = tmp_path / "ctp.yml"
    path.write_text(
        """
mode: ctp_sim
broker_id: "9999"
investor_id: "demo_user"
password: "demo_password"
app_id: "simnow_client_test"
auth_code: "0000000000000000"
market_front: "tcp://md"
trade_front: "tcp://td"
product_info: "autotrading"
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_ctp_config(path)


def test_ctp_config_requires_auth_code(tmp_path):
    path = tmp_path / "ctp.yml"
    path.write_text(
        """
mode: ctp_sim
broker_id: "9999"
investor_id: "demo_user"
password: "demo_password"
app_id: "simnow_client_test"
market_front: "tcp://md"
trade_front: "tcp://td"
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        load_ctp_config(path)


def test_load_risk_config_has_explicit_limits(tmp_path):
    path = tmp_path / "risk.yml"
    path.write_text(
        """
allowed_instruments:
  - UR609
max_daily_loss: "500"
max_long_qty: 1
max_short_qty: 1
max_margin_used: "10000"
max_orders_per_day: 3
live_unlocked: false
""".strip(),
        encoding="utf-8",
    )

    config = load_risk_config(path)

    assert config.allowed_instruments == {"UR609"}
    assert config.max_daily_loss == Decimal("500")
    assert not config.live_unlocked
