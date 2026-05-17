from decimal import Decimal
from pathlib import Path

from typer.testing import CliRunner

from autotrading.cli import app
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
            "--price",
            "1909",
        ],
    )

    assert result.exit_code == 0
    assert "agent smoke complete" in result.stdout
    report_paths = list(Path(tmp_path / "agent-smoke").glob("*/reports/*-UR609-analysis.md"))
    assert report_paths
    assert "Agent opinions" in report_paths[0].read_text(encoding="utf-8")
