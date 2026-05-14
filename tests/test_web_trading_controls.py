from fastapi.testclient import TestClient

from autotrading.runtime.control import CommandResult
from autotrading.runtime.state import RuntimeState
from autotrading.store.repository import TradingStore
from autotrading.web.app import create_status_app


class FakeControl:
    def __init__(self) -> None:
        self.paused = False

    def pause(self) -> CommandResult:
        self.paused = True
        return CommandResult(accepted=True, message="auto trading paused")


def test_pause_api_records_operator_command(tmp_path) -> None:
    store = TradingStore(tmp_path / "autotrading.db")
    control = FakeControl()
    client = TestClient(create_status_app(RuntimeState(environment="simnow"), store=store, control=control))

    response = client.post("/api/trading/pause")

    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert control.paused is True
    row = store.connection.execute("SELECT command_type FROM operator_commands").fetchone()
    assert row["command_type"] == "pause"
