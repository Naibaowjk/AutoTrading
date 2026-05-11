from decimal import Decimal

import pytest

from autotrading.broker.ctp import CtpBrokerAdapter
from autotrading.config import CtpConfig
from autotrading.domain import RuntimeMode


def make_ctp_config() -> CtpConfig:
    return CtpConfig(
        mode=RuntimeMode.CTP_SIM,
        broker_id="9999",
        investor_id="demo_user",
        password="demo_password",
        app_id="simnow_client_test",
        auth_code="0000000000000000",
        market_front="tcp://180.168.146.187:10211",
        trade_front="tcp://180.168.146.187:10201",
        product_info="autotrading",
    )


def test_ctp_adapter_exposes_validated_config():
    adapter = CtpBrokerAdapter(make_ctp_config())

    assert adapter.config.broker_id == "9999"
    with pytest.raises(NotImplementedError, match="Phase 2"):
        adapter.connect()


def test_ctp_adapter_runtime_methods_are_explicitly_unimplemented():
    adapter = CtpBrokerAdapter(make_ctp_config())

    with pytest.raises(NotImplementedError, match="Phase 2"):
        adapter.query_account()
    with pytest.raises(NotImplementedError, match="Phase 2"):
        adapter.submit_order(  # type: ignore[arg-type]
            object()
        )
