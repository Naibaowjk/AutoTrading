from decimal import Decimal

from tradingagents.futures.intraday_graph import run_intraday_futures_graph
from tradingagents.futures.models import FuturesAccountContext, FuturesMarketContext
from tradingagents.futures.profiles import load_profile
from tradingagents.futures_schemas import FuturesAction


class FakeExecutionLLM:
    def invoke(self, prompt: str):
        class Message:
            content = (
                '{"summary":"突破关键位",'
                '"order_intent":{"instrument_id":"UR609","action":"open_long",'
                '"quantity":1,"limit_price":"1910","confidence":0.71,'
                '"reason":"趋势与触发条件一致"},'
                '"risk_review":{"approved_for_execution":true,'
                '"concerns":[],"constraints":["单笔 1 手"]}}'
            )

        return Message()


class FakeFencedExecutionLLM:
    def __init__(self) -> None:
        self.prompt = ""

    def invoke(self, prompt: str):
        self.prompt = prompt

        class Message:
            content = (
                "```json\n"
                '{"summary":"突破关键位",'
                '"order_intent":{"instrument_id":"UR609","action":"open_long",'
                '"quantity":1,"limit_price":"1910","confidence":0.71,'
                '"reason":"趋势与触发条件一致"},'
                '"risk_review":{"approved_for_execution":true,'
                '"concerns":[],"constraints":["单笔 1 手"]}}'
                "\n```"
            )

        return Message()


class FakeStructuredExecutionLLM:
    def __init__(self) -> None:
        self.schema = None

    def with_structured_output(self, schema):
        self.schema = schema
        return self

    def invoke(self, prompt: str):
        return self.schema.model_validate_json(
            '{"summary":"结构化执行",'
            '"order_intent":{"instrument_id":"UR609","action":"wait",'
            '"quantity":1,"confidence":0.5,"reason":"等待"},'
            '"risk_review":{"approved_for_execution":false,'
            '"concerns":["等待"],"constraints":[]}}'
        )


def test_intraday_graph_returns_order_intent() -> None:
    decision = run_intraday_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-13",
            last_price=Decimal("1910"),
            profile=load_profile("urea"),
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
        ),
        trigger_reason="last_price >= 1910",
        quick_llm=FakeExecutionLLM(),
    )

    assert decision.order_intent.action == FuturesAction.OPEN_LONG
    assert decision.risk_review.approved_for_execution is True


def test_intraday_graph_parses_fenced_json_and_prompts_for_json_only() -> None:
    llm = FakeFencedExecutionLLM()

    decision = run_intraday_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-13",
            last_price=Decimal("1910"),
            profile=load_profile("urea"),
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
        ),
        trigger_reason="last_price >= 1910",
        quick_llm=llm,
    )

    assert decision.order_intent.action == FuturesAction.OPEN_LONG
    assert "只输出一个 JSON 对象" in llm.prompt
    assert "不要输出 Markdown" in llm.prompt


def test_intraday_graph_prefers_structured_output_when_supported() -> None:
    llm = FakeStructuredExecutionLLM()

    decision = run_intraday_futures_graph(
        market=FuturesMarketContext(
            instrument_id="UR609",
            trading_day="2026-05-13",
            last_price=Decimal("1910"),
            profile=load_profile("urea"),
        ),
        account=FuturesAccountContext(
            equity=Decimal("100000"),
            available=Decimal("90000"),
            margin_used=Decimal("10000"),
        ),
        trigger_reason="last_price >= 1910",
        quick_llm=llm,
    )

    assert decision.summary == "结构化执行"
    assert llm.schema is not None
