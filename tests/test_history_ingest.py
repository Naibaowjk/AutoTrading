from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.store.ingest import ingest_run_history
from autotrading.store.repository import TradingStore


def test_ingest_run_history_imports_events(tmp_path) -> None:
    run_dir = tmp_path / "run" / "live" / "case-1"
    journal = JsonlEventJournal(run_dir / "events.jsonl")
    journal.append(Event(type=EventType.MARKET_TICK, payload={"instrument_id": "UR609", "last_price": "1909"}))
    store = TradingStore(tmp_path / "autotrading.db")

    count = ingest_run_history(root=tmp_path / "run" / "live", store=store)

    assert count == 1
    assert store.list_events(limit=5)[0].type == EventType.MARKET_TICK
