from decimal import Decimal

from tradingagents.futures.urea import (
    FuturesAccountContext,
    FuturesMarketSnapshot,
    UreaFundamentalSnapshot,
    build_urea_daily_analysis,
)
from tradingagents.futures_schemas import FuturesAction


def test_urea_daily_analysis_waits_when_data_quality_is_manual_only():
    report = build_urea_daily_analysis(
        market=FuturesMarketSnapshot(
            instrument_id="UR609",
            trading_day="2026-05-12",
            last_price=Decimal("1888"),
            data_source="manual",
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("100000"),
            margin_used=Decimal("0"),
        ),
        fundamentals=UreaFundamentalSnapshot(),
    )

    assert report.order_intent.action == FuturesAction.WAIT
    assert report.order_intent.confidence <= 0.35
    assert report.analysis_engine == "deterministic_rules"
    assert report.llm_multi_agent_enabled is False
    assert "数据质量" in report.markdown
    assert "不下单" in report.markdown
    assert "LLM 多 Agent: 未启用" in report.markdown


def test_urea_daily_analysis_renders_futures_sections_with_richer_context():
    report = build_urea_daily_analysis(
        market=FuturesMarketSnapshot(
            instrument_id="UR609",
            trading_day="2026-05-12",
            last_price=Decimal("1888"),
            previous_close=Decimal("1860"),
            spot_price=Decimal("1900"),
            basis=Decimal("12"),
            data_source="manual+spot",
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("88000"),
            margin_used=Decimal("12000"),
            long_qty=1,
            short_qty=0,
        ),
        fundamentals=UreaFundamentalSnapshot(
            industry_notes=["农业需求进入观察期", "现货升水显示基差支持"],
            risk_notes=["程序化交易报备未完成，禁止自动下单"],
        ),
    )

    assert report.instrument_id == "UR609"
    assert "## 市场结构" in report.markdown
    assert "## 多空论证" in report.markdown
    assert "现货升水显示基差支持" in report.markdown
    assert report.order_intent.instrument_id == "UR609"
