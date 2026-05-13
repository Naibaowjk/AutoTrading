from pathlib import Path
from decimal import Decimal

from typer.testing import CliRunner

from autotrading.domain import AccountSnapshot, PositionSnapshot, RuntimeMode
from autotrading.cli import app
from autotrading.events import Event, EventType
from autotrading.reporting import write_analysis_report, write_daily_report
from tradingagents.futures.daily_graph import FuturesDailyDecision
from tradingagents.futures.urea import UreaDailyAnalysisReport
from tradingagents.futures_schemas import (
    FuturesDailyPlan,
    FuturesTriggerCondition,
)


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


def test_trading_report_mentions_simnow_orders_and_agent_runs(tmp_path):
    events = [
        Event(type=EventType.AGENT_DECISION, payload={"action": "open_long", "quantity": 1}),
        Event(type=EventType.RISK_REJECTED, payload={"approved": False, "reasons": ["price tick"]}),
        Event(type=EventType.ORDER_REJECTED, payload={"reason": "exchange rejected"}),
        Event(type=EventType.CTP_DISCONNECTED, payload={"error": "front disconnected"}),
    ]

    outputs = write_daily_report(
        report_dir=tmp_path,
        trading_day="2026-05-13",
        instrument_id="UR609",
        mode="ctp_sim",
        events=events,
        run_id="simnow-test",
    )
    text = outputs.markdown_path.read_text(encoding="utf-8")

    assert "SimNow 自动交易日报" in text
    assert "Agent 决策" in text
    assert "订单与成交" in text
    assert "拒单记录" in text
    assert "系统/柜台错误" in text
    assert "front disconnected" in text


def test_write_analysis_report_creates_markdown_and_json(tmp_path):
    daily_decision = FuturesDailyDecision(
        instrument_id="UR609",
        trading_day="2026-05-12",
        daily_plan=FuturesDailyPlan(
            instrument_id="UR609",
            bias="neutral",
            thesis="等待真实 LLM 多 Agent 触发",
            max_exposure_hands=1,
            key_levels=[Decimal("1900")],
            invalidation_conditions=["跌破 1880"],
            triggers=[
                FuturesTriggerCondition(
                    name="watch_1900",
                    expression="last_price >= 1900",
                    rationale="观察突破",
                )
            ],
        ),
        agent_notes=["unit"],
    )
    report = UreaDailyAnalysisReport(
        instrument_id="UR609",
        trading_day="2026-05-12",
        daily_decision=daily_decision,
        markdown=(
            "# 尿素期货 LLM 多 Agent 分析报告：UR609\n\n"
            "- 分析引擎: llm_multi_agent\n"
            "- LLM 多 Agent: 已启用\n"
        ),
    )
    events = [
        Event(
            type=EventType.AGENT_DECISION,
            payload=daily_decision.model_dump(mode="json"),
        )
    ]

    outputs = write_analysis_report(report_dir=tmp_path, report=report, events=events, run_id="unit")

    assert outputs.markdown_path.exists()
    assert outputs.json_path.exists()
    markdown = outputs.markdown_path.read_text(encoding="utf-8")
    assert "尿素期货 LLM 多 Agent 分析报告" in markdown
    assert "DailyPlan" in markdown
    assert "Agent notes" in markdown
    assert "UR609" in outputs.json_path.read_text(encoding="utf-8")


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
    assert "自动交易日报" in text
    assert "open_short" in text
    assert "2 手" in text
    assert "Agent 决策" in text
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


def test_run_simnow_command_exists():
    runner = CliRunner()

    result = runner.invoke(app, ["run-simnow", "--help"])

    assert result.exit_code == 0
    assert "runtime-config" in result.stdout


def test_web_serve_command_exists():
    runner = CliRunner()

    result = runner.invoke(app, ["web-serve", "--help"])

    assert result.exit_code == 0
    assert "host" in result.stdout


class FakeCtpAdapter:
    def __init__(self, positions: list[PositionSnapshot] | None = None) -> None:
        self.calls: list[str] = []
        self.account = AccountSnapshot(
            trading_day="20260512",
            equity=Decimal("100000.25"),
            available=Decimal("88000.5"),
            margin_used=Decimal("12000.75"),
            daily_pnl=Decimal("14.5"),
            mode=RuntimeMode.CTP_SIM,
        )
        self.positions = positions if positions is not None else [
            PositionSnapshot(
                instrument_id="UR609",
                long_qty=4,
                short_qty=2,
                long_available=3,
                short_available=1,
                long_avg_price=Decimal("1888"),
                short_avg_price=Decimal("1895"),
            )
        ]

    def connect(self) -> None:
        self.calls.append("connect")

    def disconnect(self) -> None:
        self.calls.append("disconnect")

    def query_account(self) -> AccountSnapshot:
        self.calls.append("query_account")
        return self.account

    def query_positions(self) -> list[PositionSnapshot]:
        self.calls.append("query_positions")
        return self.positions


def write_ctp_config(path: Path) -> None:
    path.write_text(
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


def test_ctp_snapshot_cli_queries_account_and_positions(monkeypatch, tmp_path):
    config_path = tmp_path / "ctp.yml"
    write_ctp_config(config_path)
    adapter = FakeCtpAdapter()
    monkeypatch.setattr("autotrading.cli._make_ctp_adapter", lambda config: adapter)
    runner = CliRunner()

    result = runner.invoke(app, ["ctp", "snapshot", "--config", str(config_path)])

    assert result.exit_code == 0
    assert "资金账户" in result.stdout
    assert "持仓" in result.stdout
    assert "UR609" in result.stdout
    assert "100000.25" in result.stdout
    assert "demo_password" not in result.stdout
    assert "0000000000000000" not in result.stdout
    assert adapter.calls == ["connect", "query_account", "query_positions", "disconnect"]


def test_ctp_account_cli_prints_only_account(monkeypatch, tmp_path):
    config_path = tmp_path / "ctp.yml"
    write_ctp_config(config_path)
    adapter = FakeCtpAdapter()
    monkeypatch.setattr("autotrading.cli._make_ctp_adapter", lambda config: adapter)
    runner = CliRunner()

    result = runner.invoke(app, ["ctp", "account", "--config", str(config_path)])

    assert result.exit_code == 0
    assert "资金账户" in result.stdout
    assert "可用资金" in result.stdout
    assert "持仓" not in result.stdout
    assert adapter.calls == ["connect", "query_account", "disconnect"]


def test_ctp_positions_cli_prints_empty_positions(monkeypatch, tmp_path):
    config_path = tmp_path / "ctp.yml"
    write_ctp_config(config_path)
    adapter = FakeCtpAdapter(positions=[])
    monkeypatch.setattr("autotrading.cli._make_ctp_adapter", lambda config: adapter)
    runner = CliRunner()

    result = runner.invoke(app, ["ctp", "positions", "--config", str(config_path)])

    assert result.exit_code == 0
    assert "持仓" in result.stdout
    assert "无持仓" in result.stdout
    assert adapter.calls == ["connect", "query_positions", "disconnect"]
