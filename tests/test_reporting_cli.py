from pathlib import Path
from decimal import Decimal

from typer.testing import CliRunner

from autotrading.domain import AccountSnapshot, MarketTickSnapshot, PositionSnapshot, RuntimeMode
from autotrading.cli import app
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.reporting import write_analysis_report, write_daily_report
from tradingagents.futures.daily_graph import FuturesDailyDecision
from tradingagents.futures.urea import UreaDailyAnalysisReport
from tradingagents.futures_schemas import (
    FuturesAgentOpinion,
    FuturesDailyPlan,
    FuturesTriggerCondition,
)
from autotrading.cli import _load_cached_daily_decision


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
        Event(type=EventType.RUNTIME_ERROR, payload={"stage": "llm", "error": "api key invalid"}),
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
    assert "api key invalid" in text


def test_trading_report_does_not_show_successful_connections_as_errors(tmp_path):
    events = [
        Event(type=EventType.CTP_CONNECTED, payload={"channel": "trader"}),
        Event(type=EventType.CTP_CONNECTED, payload={"channel": "market"}),
        Event(type=EventType.AGENT_DECISION, payload={"daily_plan": {"bias": "观望"}}),
    ]

    outputs = write_daily_report(
        report_dir=tmp_path,
        trading_day="2026-05-14",
        instrument_id="UR609",
        mode="ctp_sim",
        events=events,
        run_id="simnow-ok",
    )
    text = outputs.markdown_path.read_text(encoding="utf-8")

    error_section = text.split("## 系统/柜台错误", 1)[1].split("## 原始事件", 1)[0]
    assert "_无_" in error_section
    assert '"channel": "market"' not in error_section


def test_write_analysis_report_creates_markdown_and_json(tmp_path):
    daily_decision = FuturesDailyDecision(
        instrument_id="UR609",
        trading_day="2026-05-12",
        agent_opinions=[
            FuturesAgentOpinion(
                role="fundamental",
                stance="偏多",
                confidence=0.61,
                key_points=["基差支撑"],
                concerns=["库存"],
                suggested_triggers=["last_price >= 1910"],
            )
        ],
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
    assert "Agent opinions" in markdown
    assert "fundamental" in markdown
    assert "Agent notes" in markdown
    assert "UR609" in outputs.json_path.read_text(encoding="utf-8")


def test_load_cached_daily_decision_reuses_same_day_analysis(tmp_path):
    daily_decision = FuturesDailyDecision(
        instrument_id="UR609",
        trading_day="20260514",
        daily_plan=FuturesDailyPlan(
            instrument_id="UR609\n",
            bias="观望\n",
            thesis="等待",
            max_exposure_hands=1,
            key_levels=[Decimal("1900")],
            invalidation_conditions=[],
            triggers=[],
        ),
        agent_notes=["daily_graph_complete"],
    )
    report = UreaDailyAnalysisReport(
        instrument_id="UR609",
        trading_day="20260514",
        daily_decision=daily_decision,
        markdown="# report\n",
    )
    write_analysis_report(
        report_dir=tmp_path / "run1" / "reports",
        report=report,
        events=[],
        run_id="run1",
    )

    cached = _load_cached_daily_decision(tmp_path, "2026-05-14", "UR609")

    assert cached is not None
    assert cached.trading_day == "20260514"
    assert cached.daily_plan.instrument_id == "UR609"
    assert cached.daily_plan.bias == "观望"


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
market_front: "tcp://182.254.243.31:30011"
trade_front: "tcp://182.254.243.31:30001"
product_info: "autotrade"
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


def test_run_simnow_records_daily_llm_runtime_stage(monkeypatch, tmp_path):
    runtime_path = tmp_path / "runtime.yml"
    runtime_path.write_text(
        f"""
timezone: Asia/Shanghai
daily_research_time: "08:30"
intraday_trigger_interval_seconds: 1
web_host: "127.0.0.1"
web_port: 8765
log_dir: "{tmp_path / "logs"}"
run_dir: "{tmp_path / "run"}"
""".strip(),
        encoding="utf-8",
    )
    ctp_path = tmp_path / "ctp.yml"
    write_ctp_config(ctp_path)
    llm_path = tmp_path / "llm.yml"
    llm_path.write_text(
        """
provider: google
deep_model: gemini-test
quick_model: gemini-flash-test
api_key_env: GOOGLE_API_KEY
base_url: null
reasoning_effort: high
""".strip(),
        encoding="utf-8",
    )
    risk_path = tmp_path / "risk.yml"
    risk_path.write_text(
        """
allowed_instruments:
  - UR609
max_daily_loss: "500"
max_long_qty: 1
max_short_qty: 1
max_margin_used: "10000"
max_orders_per_day: 3
max_cancels_per_day: 3
max_order_quantity: 1
allow_open_orders: true
allow_close_orders: true
instrument_price_ticks:
  UR609: "1"
live_unlocked: false
""".strip(),
        encoding="utf-8",
    )
    instrument_path = tmp_path / "urea.yml"
    instrument_path.write_text(
        """
profile: urea
exchange_id: CZCE
product_id: UR
instrument_id: UR609
contract_multiplier: 20
price_tick: "1"
enabled: true
""".strip(),
        encoding="utf-8",
    )

    class FakeBroker(FakeCtpAdapter):
        def __init__(self, positions: list[PositionSnapshot] | None = None) -> None:
            super().__init__(positions=positions)
            self.runtime_events: list[Event] = []

        def connect(self) -> None:
            super().connect()
            self.runtime_events.append(Event(type=EventType.CTP_CONNECTED, payload={"channel": "trader"}))

        def subscribe_market_data(self, instrument_ids: list[str]) -> None:
            self.calls.append("subscribe_market_data")
            self.runtime_events.append(Event(type=EventType.CTP_CONNECTED, payload={"channel": "market"}))

        def latest_tick(self, instrument_id: str):
            self.calls.append("latest_tick")
            return MarketTickSnapshot(
                instrument_id=instrument_id,
                trading_day="20260513",
                update_time="09:30:00",
                last_price=Decimal("1909"),
            )

        def drain_runtime_events(self) -> list[Event]:
            events = list(self.runtime_events)
            self.runtime_events.clear()
            return events

    class FakeLlm:
        pass

    broker = FakeBroker(positions=[])
    monkeypatch.setattr("autotrading.cli._make_ctp_adapter", lambda config: broker)
    monkeypatch.setattr("autotrading.cli._create_llms", lambda config: (FakeLlm(), FakeLlm()))

    def fail_daily_graph(**kwargs):
        raise RuntimeError("LLM daily failure")

    monkeypatch.setattr("autotrading.cli.run_multi_agent_daily_futures_graph", fail_daily_graph)
    runner = CliRunner()

    result = runner.invoke(
        app,
        [
            "run-simnow",
            "--runtime-config",
            str(runtime_path),
            "--llm-config",
            str(llm_path),
            "--ctp-config",
            str(ctp_path),
            "--risk-config",
            str(risk_path),
            "--instrument-config",
            str(instrument_path),
            "--once",
        ],
    )

    assert result.exit_code == 1
    run_dirs = [path for path in (tmp_path / "run").iterdir() if path.is_dir()]
    assert len(run_dirs) == 1
    events = list(JsonlEventJournal(run_dirs[0] / "events.jsonl").read_all())
    runtime_errors = [event for event in events if event.type == EventType.RUNTIME_ERROR]
    ctp_connected = [event for event in events if event.type == EventType.CTP_CONNECTED]
    assert [event.payload["channel"] for event in ctp_connected] == ["trader", "market"]
    assert runtime_errors[-1].payload["stage"] == "daily_llm"
    assert "LLM daily failure" in runtime_errors[-1].payload["error"]


def test_web_serve_command_exists():
    runner = CliRunner()

    result = runner.invoke(app, ["web-serve", "--help"])

    assert result.exit_code == 0
    assert "host" in result.stdout


def test_llm_doctor_command_invokes_configured_model(monkeypatch, tmp_path):
    config_path = tmp_path / "llm.yml"
    config_path.write_text(
        """
provider: google
deep_model: gemini-test
quick_model: gemini-flash-test
api_key_env: GOOGLE_API_KEY
base_url: null
reasoning_effort: high
""".strip(),
        encoding="utf-8",
    )

    class FakeResponse:
        content = "ok"

    class FakeLlm:
        def __init__(self) -> None:
            self.prompts: list[str] = []

        def invoke(self, prompt: str):
            self.prompts.append(prompt)
            return FakeResponse()

    fake_deep = FakeLlm()
    fake_quick = FakeLlm()
    monkeypatch.setattr("autotrading.cli._create_llms", lambda config: (fake_deep, fake_quick))
    runner = CliRunner()

    result = runner.invoke(app, ["llm-doctor", "--config", str(config_path)])

    assert result.exit_code == 0
    assert "llm config ok" in result.stdout
    assert fake_deep.prompts == ["ping"]


def test_create_llms_passes_timeout_and_retry_settings(monkeypatch, tmp_path):
    from autotrading.cli import _create_llms
    from autotrading.config import load_llm_config

    config_path = tmp_path / "llm.yml"
    config_path.write_text(
        """
provider: glm
deep_model: glm-4.7
quick_model: glm-4.7
api_key_env: ZHIPU_API_KEY
base_url: "https://open.bigmodel.cn/api/paas/v4/"
timeout_seconds: 12
max_retries: 1
""".strip(),
        encoding="utf-8",
    )
    monkeypatch.setenv("ZHIPU_API_KEY", "unit-key")
    calls = []

    class FakeClient:
        def __init__(self, model: str):
            self.model = model

        def get_llm(self):
            return self.model

    def fake_create_llm_client(**kwargs):
        calls.append(kwargs)
        return FakeClient(kwargs["model"])

    monkeypatch.setattr("autotrading.cli.create_llm_client", fake_create_llm_client)

    deep, quick = _create_llms(load_llm_config(config_path))

    assert (deep, quick) == ("glm-4.7", "glm-4.7")
    assert calls[0]["timeout"] == 12
    assert calls[0]["max_retries"] == 1
    assert calls[0]["api_key"] == "unit-key"


def test_llm_doctor_reports_model_errors_without_traceback(monkeypatch, tmp_path):
    config_path = tmp_path / "llm.yml"
    config_path.write_text(
        """
provider: google
deep_model: gemini-test
quick_model: gemini-flash-test
api_key_env: GOOGLE_API_KEY
base_url: null
reasoning_effort: high
""".strip(),
        encoding="utf-8",
    )

    class FailingLlm:
        def invoke(self, prompt: str):
            raise RuntimeError(("provider diagnostic prefix " * 8) + "API key not valid")

    monkeypatch.setattr("autotrading.cli._create_llms", lambda config: (FailingLlm(), FailingLlm()))
    runner = CliRunner()

    result = runner.invoke(app, ["llm-doctor", "--config", str(config_path)])

    assert result.exit_code == 1
    assert "llm config failed" in result.stdout
    assert "provider: google" in result.stdout
    assert "deep_model: gemini-test" in result.stdout
    assert "API key not valid" in result.stdout
    assert "Traceback" not in result.stdout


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
market_front: "tcp://182.254.243.31:30011"
trade_front: "tcp://182.254.243.31:30001"
product_info: "autotrade"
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


def test_ctp_quote_cli_queries_market_tick_without_trader_login(monkeypatch, tmp_path):
    config_path = tmp_path / "ctp.yml"
    write_ctp_config(config_path)

    class FakeQuoteAdapter:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def subscribe_market_data(self, instrument_ids: list[str]) -> None:
            self.calls.append(f"subscribe_market_data:{','.join(instrument_ids)}")

        def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
            self.calls.append(f"latest_tick:{instrument_id}")
            return MarketTickSnapshot(
                instrument_id=instrument_id,
                trading_day="20260517",
                update_time="10:15:00",
                last_price=Decimal("1917"),
            )

        def disconnect(self) -> None:
            self.calls.append("disconnect")

    adapter = FakeQuoteAdapter()
    monkeypatch.setattr("autotrading.cli._make_ctp_adapter", lambda config: adapter)
    runner = CliRunner()

    result = runner.invoke(app, ["ctp", "quote", "--config", str(config_path), "--instrument-id", "UR609"])

    assert result.exit_code == 0
    assert "行情快照" in result.stdout
    assert "最新价: 1917" in result.stdout
    assert adapter.calls == ["subscribe_market_data:UR609", "latest_tick:UR609", "disconnect"]
