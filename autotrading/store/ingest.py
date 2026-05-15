from __future__ import annotations

from pathlib import Path

from autotrading.journal import JsonlEventJournal
from autotrading.store.repository import TradingStore


def ingest_run_history(*, root: str | Path, store: TradingStore) -> int:
    count = 0
    for journal_path in sorted(Path(root).glob("*/events.jsonl")):
        for event in JsonlEventJournal(journal_path).read_all():
            store.append_event(event)
            count += 1
    return count
