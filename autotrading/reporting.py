from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from autotrading.events import Event


class ReportOutputs(BaseModel):
    markdown_path: Path
    json_path: Path


def write_daily_report(
    *,
    report_dir: str | Path,
    trading_day: str,
    instrument_id: str,
    mode: str,
    events: list[Event],
) -> ReportOutputs:
    report_path = Path(report_dir)
    report_path.mkdir(parents=True, exist_ok=True)
    stem = f"{trading_day}-{instrument_id}-{mode}"
    markdown_path = report_path / f"{stem}.md"
    json_path = report_path / f"{stem}.json"

    lines = [
        f"# AutoTrading Daily Report: {instrument_id}",
        "",
        f"- Trading day: {trading_day}",
        f"- Mode: {mode}",
        f"- Event count: {len(events)}",
        "",
        "## Events",
    ]
    for event in events:
        lines.append(f"- `{event.type.value}`: `{event.event_id}`")

    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "trading_day": trading_day,
                "instrument_id": instrument_id,
                "mode": mode,
                "events": [event.model_dump(mode="json") for event in events],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return ReportOutputs(markdown_path=markdown_path, json_path=json_path)
