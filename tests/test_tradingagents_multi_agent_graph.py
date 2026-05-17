from decimal import Decimal

from tradingagents.futures.models import FuturesAccountContext, FuturesMarketContext
from tradingagents.futures.multi_agent_graph import run_multi_agent_daily_futures_graph
from tradingagents.futures.profiles import load_profile


class FakeMultiAgentLLM:
    def __init__(self, *, include_unsupported_trigger: bool = False) -> None:
        self.prompts: list[str] = []
        self.include_unsupported_trigger = include_unsupported_trigger

    def invoke(self, prompt: str):
        self.prompts.append(prompt)

        class Message:
            content = "{}"

        message = Message()
        if "FUTURES_AGENT_ROLE=fundamental" in prompt:
            message.content = (
                '{"role":"fundamental","stance":"偏多","confidence":0.62,'
                '"key_points":["基差支撑"],"concerns":["库存变化"],'
                '"suggested_triggers":["last_price >= 1910"]}'
            )
        elif "FUTURES_AGENT_ROLE=technical" in prompt:
            message.content = (
                '{"role":"technical","stance":"突破观察","confidence":0.58,'
                '"key_points":["1900上方偏强"],"concerns":["假突破"],'
                '"suggested_triggers":["last_price >= 1910"]}'
            )
        elif "FUTURES_AGENT_ROLE=risk" in prompt:
            message.content = (
                '{"role":"risk","stance":"小仓位允许","confidence":0.70,'
                '"key_points":["最多1手"],"concerns":["日内波动"],'
                '"suggested_triggers":["last_price <= 1880"]}'
            )
        elif "FUTURES_AGENT_ROLE=execution" in prompt:
            message.content = (
                '{"role":"execution","stance":"等待触发","confidence":0.66,'
                '"key_points":["突破后限价"],"concerns":["滑点"],'
                '"suggested_triggers":["last_price >= 1910"]}'
            )
        elif "FUTURES_AGENT_ROLE=synthesis" in prompt:
            extra_trigger = (
                ',{"name":"basis_signal","expression":"basis > 50",'
                '"rationale":"unsupported smoke"}'
                if self.include_unsupported_trigger
                else ""
            )
            message.content = (
                '{"instrument_id":"UR609","bias":"neutral_to_long",'
                '"thesis":"基本面和技术面等待向上确认，风控限制为1手",'
                '"max_exposure_hands":1,"key_levels":["1880","1910"],'
                '"invalidation_conditions":["跌破1880"],'
                '"triggers":[{"name":"break_1910","expression":"last_price >= 1910",'
                '"rationale":"多 Agent 共识突破触发"}'
                + extra_trigger
                + "]}"
            )
        return message


class TimeoutLLM:
    def invoke(self, prompt: str):
        raise TimeoutError("deep synthesis timeout")


def test_multi_agent_daily_graph_collects_role_opinions_and_synthesizes_plan() -> None:
    quick_llm = FakeMultiAgentLLM()
    deep_llm = FakeMultiAgentLLM()

    result = run_multi_agent_daily_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-17",
            last_price=Decimal("1909"),
            previous_close=Decimal("1900"),
            profile=load_profile("urea"),
        ),
        account=FuturesAccountContext(
            equity=Decimal("20500000"),
            available=Decimal("20500000"),
            margin_used=Decimal("0"),
        ),
        deep_llm=deep_llm,
        quick_llm=quick_llm,
    )

    assert [opinion.role for opinion in result.agent_opinions] == [
        "fundamental",
        "technical",
        "risk",
        "execution",
    ]
    assert result.daily_plan.instrument_id == "UR609"
    assert result.daily_plan.triggers[0].expression == "last_price >= 1910"
    assert "fundamental_agent_complete" in result.agent_notes
    assert len(quick_llm.prompts) == 4
    assert len(deep_llm.prompts) == 1


def test_multi_agent_daily_graph_filters_unexecutable_trigger_expressions() -> None:
    result = run_multi_agent_daily_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-17",
            last_price=Decimal("1909"),
            previous_close=Decimal("1900"),
            profile=load_profile("urea"),
        ),
        account=FuturesAccountContext(
            equity=Decimal("20500000"),
            available=Decimal("20500000"),
            margin_used=Decimal("0"),
        ),
        deep_llm=FakeMultiAgentLLM(include_unsupported_trigger=True),
        quick_llm=FakeMultiAgentLLM(),
    )

    assert [trigger.expression for trigger in result.daily_plan.triggers] == ["last_price >= 1910"]


def test_multi_agent_daily_graph_falls_back_to_quick_llm_when_deep_synthesis_times_out() -> None:
    result = run_multi_agent_daily_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-17",
            last_price=Decimal("1909"),
            previous_close=Decimal("1900"),
            profile=load_profile("urea"),
        ),
        account=FuturesAccountContext(
            equity=Decimal("20500000"),
            available=Decimal("20500000"),
            margin_used=Decimal("0"),
        ),
        deep_llm=TimeoutLLM(),
        quick_llm=FakeMultiAgentLLM(),
    )

    assert result.daily_plan.instrument_id == "UR609"
    assert result.daily_plan.triggers[0].expression == "last_price >= 1910"
    assert "synthesis_fallback_to_quick" in result.agent_notes
