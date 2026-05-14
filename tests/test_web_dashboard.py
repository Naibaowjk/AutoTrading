from fastapi.testclient import TestClient

from autotrading.runtime.state import RuntimeState
from autotrading.web.app import create_status_app


def test_dashboard_contains_live_trading_sections_and_china_colors() -> None:
    client = TestClient(create_status_app(RuntimeState(environment="simnow")))

    response = client.get("/")

    assert response.status_code == 200
    assert "实时交易" in response.text
    assert "当前持仓" in response.text
    assert "当前委托" in response.text
    assert "PnL日历" in response.text
    assert "--up-color: #d92d20" in response.text
    assert "--down-color: #079455" in response.text
