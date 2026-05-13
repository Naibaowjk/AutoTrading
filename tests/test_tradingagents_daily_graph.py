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


class FakeFencedJsonLLM:
    def __init__(self) -> None:
        self.prompt = ""

    def invoke(self, prompt: str):
        self.prompt = prompt

        class Message:
            content = (
                "```json\n"
                '{"instrument_id":"UR609","bias":"neutral_to_long",'
                '"thesis":"基差支撑但等待确认","max_exposure_hands":1,'
                '"key_levels":["1880","1910"],'
                '"invalidation_conditions":["跌破 1880"],'
                '"triggers":[{"name":"break_above_1910",'
                '"expression":"last_price >= 1910",'
                '"rationale":"突破压力位"}]}'
                "\n```"
            )

        return Message()


class FakeWithStructuredOutputLLM:
    def __init__(self) -> None:
        self.schema = None
        self.prompt = ""

    def with_structured_output(self, schema):
        self.schema = schema
        return self

    def invoke(self, prompt: str):
        self.prompt = prompt
        return self.schema(
            instrument_id="UR609",
            bias="neutral",
            thesis="结构化输出",
            max_exposure_hands=1,
            key_levels=[Decimal("1909")],
            invalidation_conditions=["跌破 1880"],
            triggers=[],
        )


class FakeGlmLikeLLM(FakeFencedJsonLLM):
    model_name = "glm-4.7"

    def with_structured_output(self, schema):
        raise AssertionError("glm futures graph should use plain JSON mode")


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


def test_daily_graph_parses_fenced_json_and_prompts_for_json_only() -> None:
    llm = FakeFencedJsonLLM()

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
        deep_llm=llm,
        quick_llm=llm,
    )

    assert result.daily_plan.instrument_id == "UR609"
    assert "只输出一个 JSON 对象" in llm.prompt
    assert "不要输出 Markdown" in llm.prompt


def test_daily_graph_prefers_structured_output_when_supported() -> None:
    llm = FakeWithStructuredOutputLLM()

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
        deep_llm=llm,
        quick_llm=llm,
    )

    assert result.daily_plan.thesis == "结构化输出"
    assert llm.schema is not None


def test_daily_graph_strips_model_string_fields() -> None:
    class Message:
        content = (
            '{"instrument_id":"UR609\\n","bias":"观望\\n",'
            '"thesis":"等待\\n","max_exposure_hands":0,'
            '"key_levels":["1880"],"invalidation_conditions":[],'
            '"triggers":[{"name":"突破1900\\n","expression":"last_price >= 1900\\n",'
            '"rationale":"观察\\n"}]}'
        )

    class LLM:
        def invoke(self, prompt: str):
            return Message()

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
        deep_llm=LLM(),
        quick_llm=LLM(),
    )

    assert result.daily_plan.instrument_id == "UR609"
    assert result.daily_plan.bias == "观望"
    assert result.daily_plan.triggers[0].expression == "last_price >= 1900"


def test_daily_graph_skips_structured_output_for_glm_models() -> None:
    llm = FakeGlmLikeLLM()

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
        deep_llm=llm,
        quick_llm=llm,
    )

    assert result.daily_plan.instrument_id == "UR609"
