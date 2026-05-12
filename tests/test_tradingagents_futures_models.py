from decimal import Decimal

from tradingagents.futures_schemas import (
    FuturesAction,
    FuturesDailyPlan,
    FuturesOrderIntent,
    FuturesTriggerCondition,
)
from tradingagents.futures.models import (
    FuturesAccountContext,
    FuturesInstrumentProfile,
    FuturesMarketContext,
)
from tradingagents.futures.profiles import load_profile
from tradingagents.futures.prompts import (
    build_daily_research_prompt,
    build_intraday_execution_prompt,
)


def test_futures_daily_plan_supports_intraday_triggers() -> None:
    plan = FuturesDailyPlan(
        instrument_id="UR609",
        bias="neutral_to_long",
        thesis="观察基差与盘面共振",
        max_exposure_hands=1,
        key_levels=[Decimal("1880"), Decimal("1910")],
        invalidation_conditions=["跌破 1880 且现货走弱"],
        triggers=[
            FuturesTriggerCondition(
                name="break_above_1910",
                expression="last_price >= 1910",
                rationale="突破关键压力位",
            )
        ],
    )

    assert plan.triggers[0].name == "break_above_1910"
    assert plan.max_exposure_hands == 1


def test_order_intent_accepts_wait_and_trade_actions() -> None:
    wait_intent = FuturesOrderIntent(
        instrument_id="UR609",
        action=FuturesAction.WAIT,
        quantity=1,
        confidence=0.2,
        reason="数据不足",
    )
    long_intent = FuturesOrderIntent(
        instrument_id="UR609",
        action=FuturesAction.OPEN_LONG,
        quantity=1,
        limit_price=Decimal("1909"),
        confidence=0.7,
        reason="多 Agent 汇总结论",
    )

    assert wait_intent.action == FuturesAction.WAIT
    assert long_intent.limit_price == Decimal("1909")


def test_load_urea_profile() -> None:
    profile = load_profile("urea")

    assert profile.product_id == "UR"
    assert profile.exchange_id == "CZCE"
    assert "basis" in profile.focus_factors


def test_market_context_carries_profile_and_price() -> None:
    profile = FuturesInstrumentProfile(
        name="urea",
        exchange_id="CZCE",
        product_id="UR",
        contract_multiplier=20,
        price_tick=Decimal("1"),
        focus_factors=["basis"],
    )
    market = FuturesMarketContext(
        instrument_id="UR609",
        trading_day="2026-05-13",
        last_price=Decimal("1909"),
        previous_close=Decimal("1900"),
        profile=profile,
    )
    account = FuturesAccountContext(
        equity=Decimal("100000"),
        available=Decimal("90000"),
        margin_used=Decimal("10000"),
        daily_pnl=Decimal("0"),
    )

    assert market.profile.product_id == "UR"
    assert account.available == Decimal("90000")


def test_prompt_builders_reference_futures_and_profile_context() -> None:
    market = FuturesMarketContext(
        instrument_id="UR609",
        trading_day="2026-05-13",
        last_price=Decimal("1909"),
        previous_close=Decimal("1900"),
        profile=load_profile("urea"),
    )
    account = FuturesAccountContext(
        equity=Decimal("100000"),
        available=Decimal("90000"),
        margin_used=Decimal("10000"),
    )

    daily_prompt = build_daily_research_prompt(market=market, account=account)
    intraday_prompt = build_intraday_execution_prompt(
        market=market,
        account=account,
        trigger_reason="last_price crossed 1910",
    )

    assert "国内期货" in daily_prompt
    assert "尿素" in daily_prompt
    assert "last_price crossed 1910" in intraday_prompt
