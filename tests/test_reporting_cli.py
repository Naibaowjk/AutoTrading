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
    run_dirs = [path for path in Path(tmp_path).iterdir() if path.is_dir()]
    assert len(run_dirs) == 1
    assert (run_dirs[0] / "events.jsonl").exists()


def test_paper_demo_cli_writes_isolated_run_report(tmp_path):
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "paper-demo",
            "--output-dir",
            str(tmp_path),
            "--run-id",
            "case-001",
            "--instrument-id",
            "UR609",
            "--price",
            "1888",
            "--action",
            "open-short",
            "--quantity",
            "2",
        ],
    )

    assert result.exit_code == 0
    run_dir = Path(tmp_path) / "case-001"
    report = run_dir / "reports" / "paper-UR609-paper.md"
    assert report.exists()
    text = report.read_text(encoding="utf-8")
    assert "纸交易演示" in text
    assert "open_short" in text
    assert "2 手" in text
    assert "未连接 CTP" in text
    assert (run_dir / "events.jsonl").exists()


def test_ctp_doctor_masks_secrets(tmp_path):
    config_path = tmp_path / "ctp.yml"
    config_path.write_text(
        """
mode: ctp_sim
broker_id: "9999"
investor_id: "demo_user"
password: "demo_password"
app_id: "simnow_client_test"
auth_code: "0000000000000000"
market_front: "tcp://180.168.146.187:10211"
trade_front: "tcp://180.168.146.187:10201"
product_info: "autotrading"
""".strip(),
        encoding="utf-8",
    )
    runner = CliRunner()

    result = runner.invoke(app, ["ctp", "doctor", "--config", str(config_path)])

    assert result.exit_code == 0
    assert "ctp config ok" in result.stdout
    assert "demo_password" not in result.stdout
    assert "0000000000000000" not in result.stdout
    assert "***" in result.stdout
    assert "9999" in result.stdout
