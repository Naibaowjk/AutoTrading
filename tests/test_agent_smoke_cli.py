from decimal import Decimal
from pathlib import Path

from typer.testing import CliRunner

from autotrading.cli import app
from autotrading.domain import AccountSnapshot, MarketTickSnapshot, PositionSnapshot, RuntimeMode
from tradingagents.futures.daily_graph import FuturesDailyDecision
from tradingagents.futures_schemas import FuturesAgentOpinion, FuturesDailyPlan, FuturesTriggerCondition


def test_agent_smoke_cli_runs_multi_agent_without_ctp(monkeypatch, tmp_path) -> None:
    llm_path = tmp_path / "llm.yml"
    llm_path.write_text(
        """
provider: deepseek
deep_model: deepseek-v4-pro
quick_model: deepseek-v4-flash
api_key_env: DEEPSEEK_API_KEY
base_url: "https://api.deepseek.com"
reasoning_effort: null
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

    monkeypatch.setattr("autotrading.cli._create_llms", lambda config: ("deep", "quick"))

    def fake_multi_agent(**kwargs):
        return FuturesDailyDecision(
            instrument_id="UR609",
            trading_day="2026-05-17",
            agent_opinions=[
                FuturesAgentOpinion(
                    role="fundamental",
                    stance="偏多",
                    confidence=0.6,
                    key_points=["基差支撑"],
                    concerns=[],
                    suggested_triggers=["last_price >= 1910"],
                )
            ],
            daily_plan=FuturesDailyPlan(
                instrument_id="UR609",
                bias="neutral_to_long",
                thesis="多 Agent smoke",
                max_exposure_hands=1,
                key_levels=[Decimal("1910")],
                invalidation_conditions=["跌破1880"],
                triggers=[
                    FuturesTriggerCondition(
                        name="break_1910",
                        expression="last_price >= 1910",
                        rationale="smoke",
                    )
                ],
            ),
            agent_notes=["fundamental_agent_complete", "synthesis_agent_complete"],
        )

    monkeypatch.setattr("autotrading.cli.run_multi_agent_daily_futures_graph", fake_multi_agent)

    result = CliRunner().invoke(
        app,
        [
            "agent-smoke",
            "--output-dir",
            str(tmp_path / "agent-smoke"),
            "--llm-config",
            str(llm_path),
            "--instrument-config",
            str(instrument_path),
            "--trading-day",
            "2026-05-17",
            "--market-source",
            "manual",
            "--price",
            "1909",
        ],
    )

    assert result.exit_code == 0
    assert "agent smoke complete" in result.stdout
    report_paths = list(Path(tmp_path / "agent-smoke").glob("*/reports/*-UR609-analysis.md"))
    assert report_paths
    assert "Agent opinions" in report_paths[0].read_text(encoding="utf-8")


def test_agent_smoke_cli_defaults_to_ctp_market_tick_and_account(monkeypatch, tmp_path) -> None:
    llm_path = tmp_path / "llm.yml"
    llm_path.write_text(
        """
provider: deepseek
deep_model: deepseek-v4-pro
quick_model: deepseek-v4-flash
api_key_env: DEEPSEEK_API_KEY
base_url: "https://api.deepseek.com"
reasoning_effort: null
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
    ctp_path = tmp_path / "ctp.yml"
    ctp_path.write_text(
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
query_timeout_seconds: 1
""".strip(),
        encoding="utf-8",
    )

    class FakeBroker:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def connect(self) -> None:
            self.calls.append("connect")

        def disconnect(self) -> None:
            self.calls.append("disconnect")

        def query_account(self) -> AccountSnapshot:
            self.calls.append("query_account")
            return AccountSnapshot(
                trading_day="20260517",
                equity=Decimal("100000"),
                available=Decimal("88000"),
                margin_used=Decimal("12000"),
                daily_pnl=Decimal("15"),
                mode=RuntimeMode.CTP_SIM,
            )

        def query_positions(self) -> list[PositionSnapshot]:
            self.calls.append("query_positions")
            return [
                PositionSnapshot(
                    instrument_id="UR609",
                    long_qty=1,
                    long_available=1,
                    long_avg_price=Decimal("1900"),
                )
            ]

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

    broker = FakeBroker()
    monkeypatch.setattr("autotrading.cli._make_ctp_adapter", lambda config: broker)
    monkeypatch.setattr("autotrading.cli._create_llms", lambda config: ("deep", "quick"))

    def fake_multi_agent(**kwargs):
        assert kwargs["market"].last_price == Decimal("1917")
        assert kwargs["account"].available == Decimal("88000")
        assert kwargs["account"].long_qty == 1
        return FuturesDailyDecision(
            instrument_id="UR609",
            trading_day="20260517",
            daily_plan=FuturesDailyPlan(
                instrument_id="UR609",
                bias="neutral",
                thesis="ctp market smoke",
                max_exposure_hands=1,
                key_levels=[Decimal("1917")],
                invalidation_conditions=[],
                triggers=[],
            ),
        )

    monkeypatch.setattr("autotrading.cli.run_multi_agent_daily_futures_graph", fake_multi_agent)

    result = CliRunner().invoke(
        app,
        [
            "agent-smoke",
            "--output-dir",
            str(tmp_path / "agent-smoke"),
            "--llm-config",
            str(llm_path),
            "--instrument-config",
            str(instrument_path),
            "--ctp-config",
            str(ctp_path),
            "--trading-day",
            "2026-05-17",
        ],
    )

    assert result.exit_code == 0
    assert "market source: ctp" in result.stdout
    assert "last price: 1917" in result.stdout
    assert broker.calls == [
        "connect",
        "query_account",
        "query_positions",
        "subscribe_market_data:UR609",
        "latest_tick:UR609",
        "disconnect",
    ]


def test_agent_smoke_cli_reports_ctp_failure_without_traceback(monkeypatch, tmp_path) -> None:
    llm_path = tmp_path / "llm.yml"
    llm_path.write_text(
        """
provider: deepseek
deep_model: deepseek-v4-pro
quick_model: deepseek-v4-flash
api_key_env: DEEPSEEK_API_KEY
base_url: "https://api.deepseek.com"
reasoning_effort: null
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
    ctp_path = tmp_path / "ctp.yml"
    ctp_path.write_text(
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

    class FailingBroker:
        def connect(self) -> None:
            raise RuntimeError("CTP front disconnected before login, reason=4097")

        def disconnect(self) -> None:
            return None

    monkeypatch.setattr("autotrading.cli._make_ctp_adapter", lambda config: FailingBroker())
    monkeypatch.setattr("autotrading.cli._create_llms", lambda config: ("deep", "quick"))

    result = CliRunner().invoke(
        app,
        [
            "agent-smoke",
            "--output-dir",
            str(tmp_path / "agent-smoke"),
            "--llm-config",
            str(llm_path),
            "--instrument-config",
            str(instrument_path),
            "--ctp-config",
            str(ctp_path),
        ],
    )

    assert result.exit_code == 1
    assert "agent smoke failed" in result.stdout
    assert "reason=4097" in result.stdout
    assert "Traceback" not in result.stdout
