from decimal import Decimal

from tradingagents.futures.daily_graph import run_daily_futures_graph
from tradingagents.futures.models import FuturesAccountContext, FuturesMarketContext
from tradingagents.futures.profiles import load_profile


class FakeStructuredLLM:
    def invoke(self, prompt: str):
        class Message:
            content = (
                '{"instrument_id":"UR609","bias":"neutral_to_long",'
                '"thesis":"基差支撑但等待确认","max_exposure_hands":1,'
                '"key_levels":["1880","1910"],'
                '"invalidation_conditions":["跌破 1880"],'
                '"triggers":[{"name":"break_above_1910",'
                '"expression":"last_price >= 1910",'
                '"rationale":"突破压力位"}]}'
            )

        return Message()


def test_daily_graph_returns_daily_plan() -> None:
    result = run_daily_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-13",
            last_price=Decimal("1909"),
            previous_close=Decimal("1900"),
            profile=load_profile("urea"),
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
        ),
        deep_llm=FakeStructuredLLM(),
        quick_llm=FakeStructuredLLM(),
    )

    assert result.daily_plan.instrument_id == "UR609"
    assert result.daily_plan.max_exposure_hands == 1
    assert result.analysis_engine == "llm_multi_agent"
