from decimal import Decimal

from fastapi.testclient import TestClient

from autotrading.domain import AccountSnapshot, RuntimeMode
from autotrading.runtime.state import RuntimeState
from autotrading.store.repository import TradingStore
from autotrading.web.app import create_status_app


def test_status_page_and_health_endpoint_render() -> None:
    app = create_status_app(RuntimeState(environment="simnow"))
    client = TestClient(app)

    health = client.get("/healthz")
    home = client.get("/")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert home.status_code == 200
    assert "SimNow" in home.text


def test_web_api_reads_latest_account_from_store(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    store.save_account_snapshot(
        AccountSnapshot(
            trading_day="20260515",
            equity=Decimal("20500000"),
            available=Decimal("20400000"),
            margin_used=Decimal("100000"),
            daily_pnl=Decimal("1200"),
            mode=RuntimeMode.CTP_SIM,
        )
    )
    app = create_status_app(RuntimeState(environment="simnow"), store=store)
    client = TestClient(app)

    response = client.get("/api/account/latest")

    assert response.status_code == 200
    assert response.json()["equity"] == "20500000"
