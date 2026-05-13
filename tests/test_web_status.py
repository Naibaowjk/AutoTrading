from fastapi.testclient import TestClient

from autotrading.runtime.state import RuntimeState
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
