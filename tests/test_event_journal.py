from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal


def test_journal_appends_and_reads_events(tmp_path):
    journal = JsonlEventJournal(tmp_path / "events.jsonl")
    event = Event(type=EventType.AGENT_DECISION, payload={"action": "wait"})

    journal.append(event)
    loaded = list(journal.read_all())

    assert loaded == [event]


def test_journal_filters_by_event_type(tmp_path):
    journal = JsonlEventJournal(tmp_path / "events.jsonl")
    journal.append(Event(type=EventType.MARKET, payload={"last_price": "1888"}))
    journal.append(Event(type=EventType.RISK_REJECTED, payload={"reason": "limit"}))

    rejected = list(journal.read_by_type(EventType.RISK_REJECTED))

    assert len(rejected) == 1
    assert rejected[0].payload["reason"] == "limit"
