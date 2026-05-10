from pathlib import Path

from typer.testing import CliRunner

from autotrading.cli import app
from autotrading.events import Event, EventType
from autotrading.reporting import write_daily_report


def test_write_daily_report_creates_markdown_and_json(tmp_path):
    events = [Event(type=EventType.AGENT_DECISION, payload={"action": "open_long"})]

    outputs = write_daily_report(
        report_dir=tmp_path,
        trading_day="2026-05-11",
        instrument_id="UR609",
        mode="paper",
        events=events,
    )

    assert outputs.markdown_path.exists()
    assert outputs.json_path.exists()
    assert "UR609" in outputs.markdown_path.read_text(encoding="utf-8")


def test_paper_demo_cli_runs_and_writes_outputs(tmp_path):
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "paper-demo",
            "--output-dir",
            str(tmp_path),
            "--instrument-id",
            "UR609",
            "--price",
            "1888",
        ],
    )

    assert result.exit_code == 0
    assert "paper demo complete" in result.stdout
    assert (Path(tmp_path) / "events.jsonl").exists()
