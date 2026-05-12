from decimal import Decimal

from tradingagents.futures.urea import (
    FuturesAccountContext,
    FuturesMarketContext,
    load_urea_profile,
    run_daily_futures_graph,
    run_intraday_futures_graph,
)
from tradingagents.futures_schemas import FuturesAction


class FakeDailyLLM:
    def invoke(self, prompt: str):
        class Message:
            content = (
                '{"instrument_id":"UR609","bias":"neutral",'
                '"thesis":"等待盘中确认","max_exposure_hands":1,'
                '"key_levels":["1900"],"invalidation_conditions":["跌破 1880"],'
                '"triggers":[{"name":"watch_1900",'
                '"expression":"last_price >= 1900",'
                '"rationale":"观察突破"}]}'
            )

        return Message()


class FakeIntradayLLM:
    def invoke(self, prompt: str):
        class Message:
            content = (
                '{"summary":"等待更清晰流动性",'
                '"order_intent":{"instrument_id":"UR609","action":"wait",'
                '"quantity":1,"confidence":0.3,"reason":"执行条件不足"},'
                '"risk_review":{"approved_for_execution":false,'
                '"concerns":["缺少成交量确认"],"constraints":[]}}'
            )

        return Message()


def test_urea_profile_is_first_futures_profile() -> None:
    profile = load_urea_profile()

    assert profile.exchange_id == "CZCE"
    assert profile.product_id == "UR"
    assert "basis" in profile.focus_factors


def test_urea_daily_graph_uses_llm_multi_agent_path() -> None:
    decision = run_daily_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-13",
            last_price=Decimal("1909"),
            profile=load_urea_profile(),
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
        ),
        deep_llm=FakeDailyLLM(),
        quick_llm=FakeDailyLLM(),
    )

    assert decision.analysis_engine == "llm_multi_agent"
    assert decision.daily_plan.instrument_id == "UR609"


def test_urea_intraday_graph_returns_structured_execution_decision() -> None:
    decision = run_intraday_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-13",
            last_price=Decimal("1909"),
            profile=load_urea_profile(),
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
        ),
        trigger_reason="manual smoke",
        quick_llm=FakeIntradayLLM(),
    )

    assert decision.order_intent.action == FuturesAction.WAIT
    assert decision.risk_review.approved_for_execution is False
