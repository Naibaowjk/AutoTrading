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
    report_text = report.read_text(encoding="utf-8")
    assert "尿素期货日频 Agent 分析报告" in report_text
    assert "分析引擎: deterministic_rules" in report_text
    assert "LLM 多 Agent: 未启用" in report_text

    log_path = log_dir / "2026-05-12.log"
    assert log_path.exists()
    log_text = log_path.read_text(encoding="utf-8")
    assert "daily-analysis start" in log_text
    assert "price=1888" in log_text
    assert "market_source=manual" in log_text


def test_daily_analysis_cli_requires_explicit_price(tmp_path):
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "daily-analysis",
            "--output-dir",
            str(tmp_path / "run"),
            "--log-dir",
            str(tmp_path / "logs"),
            "--trading-day",
            "2026-05-12",
            "--instrument-id",
            "UR609",
            "--account-source",
            "paper",
        ],
    )

    assert result.exit_code == 2
    assert not (tmp_path / "run").exists()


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
