from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from autotrading.events import Event, EventType


class JsonlEventJournal:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def append(self, event: Event) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(event.model_dump_json() + "\n")

    def read_all(self) -> Iterator[Event]:
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if stripped:
                    yield Event.model_validate(json.loads(stripped))

    def read_by_type(self, event_type: EventType) -> Iterator[Event]:
        for event in self.read_all():
            if event.type == event_type:
                yield event
