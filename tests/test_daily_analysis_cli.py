from pathlib import Path

from typer.testing import CliRunner

from autotrading.cli import app


def test_daily_analysis_cli_writes_log_events_and_reports(tmp_path):
    output_dir = tmp_path / "run"
    log_dir = tmp_path / "logs"
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "daily-analysis",
            "--output-dir",
            str(output_dir),
            "--log-dir",
            str(log_dir),
            "--run-id",
            "unit",
            "--trading-day",
            "2026-05-12",
            "--instrument-id",
            "UR609",
            "--price",
            "1888",
            "--account-source",
            "paper",
        ],
    )

    assert result.exit_code == 0
    assert "daily analysis complete" in result.stdout

    run_dir = output_dir / "unit"
    assert (run_dir / "events.jsonl").exists()
    report = run_dir / "reports" / "2026-05-12-UR609-analysis.md"
    payload = run_dir / "reports" / "2026-05-12-UR609-analysis.json"
    assert report.exists()
    assert payload.exists()
    assert "尿素期货日频 Agent 分析报告" in report.read_text(encoding="utf-8")

    log_path = log_dir / "2026-05-12.log"
    assert log_path.exists()
    assert "daily-analysis start" in log_path.read_text(encoding="utf-8")


def test_daily_analysis_cli_can_append_into_output_dir(tmp_path):
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "daily-analysis",
            "--output-dir",
            str(tmp_path),
            "--log-dir",
            str(tmp_path / "logs"),
            "--append",
            "--trading-day",
            "2026-05-12",
            "--price",
            "1888",
        ],
    )

    assert result.exit_code == 0
    assert (Path(tmp_path) / "events.jsonl").exists()
