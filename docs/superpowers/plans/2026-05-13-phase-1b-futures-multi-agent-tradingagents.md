# Phase 1B TradingAgents 期货多 Agent 改造 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将 `TradingAgents` 从尿素固定规则分析改造成面向国内期货的通用多 Agent 决策层，并先让尿素 profile 贯通每日研究图与盘中执行图。

**Architecture:** 在 `TradingAgents/tradingagents/futures/` 下建立通用期货模型、profile、prompt 与 graph 模块。图执行时使用现有 provider abstraction 创建真实 LLM client；单元测试使用 fake LLM，避免测试依赖真实 API。AutoTrading 只消费结构化决策，不嵌入 prompt 细节。

**Tech Stack:** Python 3.11, Pydantic v2, LangGraph already in TradingAgents, existing TradingAgents LLM provider factory, pytest.

---

## File Structure

- Modify `TradingAgents/tradingagents/futures_schemas.py`: 扩展为完整决策 schema。
- Create `TradingAgents/tradingagents/futures/models.py`: 期货输入上下文和 profile 模型。
- Create `TradingAgents/tradingagents/futures/profiles.py`: profile 注册表与尿素 profile。
- Create `TradingAgents/tradingagents/futures/prompts.py`: 每类 Agent 的 prompt builder。
- Create `TradingAgents/tradingagents/futures/daily_graph.py`: 每日研究图。
- Create `TradingAgents/tradingagents/futures/intraday_graph.py`: 盘中执行图。
- Modify `TradingAgents/tradingagents/futures/urea.py`: 从 deterministic rule 模块迁移为兼容层或薄封装。
- Modify `autotrading/agents/tradingagents_bridge.py`: 识别新版结构化输出。
- Create `tests/test_tradingagents_futures_models.py`
- Create `tests/test_tradingagents_daily_graph.py`
- Create `tests/test_tradingagents_intraday_graph.py`
- Modify `tests/test_tradingagents_bridge.py`

### Task 1: 建立通用 futures schemas

**Files:**
- Modify: `TradingAgents/tradingagents/futures_schemas.py`
- Create: `tests/test_tradingagents_futures_models.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from tradingagents.futures_schemas import (
    FuturesAction,
    FuturesDailyPlan,
    FuturesOrderIntent,
    FuturesTriggerCondition,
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
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_futures_models.py -q
```

Expected: FAIL because the new schema types do not exist.

- [ ] **Step 3: 扩展 schema**

在 `futures_schemas.py` 中加入：

```python
class FuturesTriggerCondition(BaseModel):
    name: str = Field(min_length=1)
    expression: str = Field(min_length=1)
    rationale: str = Field(min_length=1)


class FuturesDailyPlan(BaseModel):
    instrument_id: str
    bias: str = Field(min_length=1)
    thesis: str = Field(min_length=1)
    max_exposure_hands: int = Field(ge=0)
    key_levels: list[Decimal] = Field(default_factory=list)
    invalidation_conditions: list[str] = Field(default_factory=list)
    triggers: list[FuturesTriggerCondition] = Field(default_factory=list)


class FuturesRiskReview(BaseModel):
    approved_for_execution: bool
    concerns: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


class FuturesExecutionDecision(BaseModel):
    summary: str = Field(min_length=1)
    order_intent: FuturesOrderIntent
    risk_review: FuturesRiskReview
```

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_futures_models.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交 submodule 变更**

```bash
git -C TradingAgents add tradingagents/futures_schemas.py
git -C TradingAgents commit -m "feat: add futures multi-agent schemas"
git add TradingAgents tests/test_tradingagents_futures_models.py
git commit -m "test: cover generic futures schemas"
```

### Task 2: 建立期货上下文模型与尿素 profile

**Files:**
- Create: `TradingAgents/tradingagents/futures/models.py`
- Create: `TradingAgents/tradingagents/futures/profiles.py`
- Extend: `tests/test_tradingagents_futures_models.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from tradingagents.futures.models import (
    FuturesAccountContext,
    FuturesInstrumentProfile,
    FuturesMarketContext,
)
from tradingagents.futures.profiles import load_profile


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
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_futures_models.py -q
```

Expected: FAIL because `models.py` and `profiles.py` do not exist.

- [ ] **Step 3: 实现通用模型**

`models.py` 至少包含：

```python
class FuturesInstrumentProfile(BaseModel):
    name: str
    exchange_id: str
    product_id: str
    contract_multiplier: int = Field(gt=0)
    price_tick: Decimal = Field(gt=Decimal("0"))
    focus_factors: list[str] = Field(default_factory=list)
    prompt_context: list[str] = Field(default_factory=list)


class FuturesMarketContext(BaseModel):
    instrument_id: str
    trading_day: str
    last_price: Decimal = Field(gt=Decimal("0"))
    previous_close: Decimal | None = None
    spot_price: Decimal | None = None
    basis: Decimal | None = None
    profile: FuturesInstrumentProfile


class FuturesAccountContext(BaseModel):
    equity: Decimal = Field(ge=Decimal("0"))
    available: Decimal = Field(ge=Decimal("0"))
    margin_used: Decimal = Field(ge=Decimal("0"))
    daily_pnl: Decimal = Decimal("0")
    long_qty: int = Field(default=0, ge=0)
    short_qty: int = Field(default=0, ge=0)
```

- [ ] **Step 4: 实现尿素 profile**

`profiles.py`：

```python
_UREA = FuturesInstrumentProfile(
    name="urea",
    exchange_id="CZCE",
    product_id="UR",
    contract_multiplier=20,
    price_tick=Decimal("1"),
    focus_factors=["basis", "spot_price", "inventory", "operating_rate", "agriculture_demand"],
    prompt_context=[
        "重点关注尿素现货、基差、库存、开工率、农业与复合肥需求",
        "警惕交易所公告、节假日和临近交割带来的流动性变化",
    ],
)


def load_profile(name: str) -> FuturesInstrumentProfile:
    if name == "urea":
        return _UREA
    raise KeyError(f"Unknown futures profile: {name}")
```

- [ ] **Step 5: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_futures_models.py -q
```

Expected: PASS.

- [ ] **Step 6: 提交**

```bash
git -C TradingAgents add tradingagents/futures/models.py tradingagents/futures/profiles.py
git -C TradingAgents commit -m "feat: add reusable futures profile models"
git add TradingAgents tests/test_tradingagents_futures_models.py
git commit -m "test: cover reusable futures profiles"
```

### Task 3: 建立 prompt builders，确保语义从股票切到期货

**Files:**
- Create: `TradingAgents/tradingagents/futures/prompts.py`
- Extend: `tests/test_tradingagents_futures_models.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from tradingagents.futures.models import FuturesAccountContext, FuturesMarketContext
from tradingagents.futures.profiles import load_profile
from tradingagents.futures.prompts import build_daily_research_prompt, build_intraday_execution_prompt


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
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_futures_models.py -q
```

Expected: FAIL because prompt builders do not exist.

- [ ] **Step 3: 实现 prompt builders**

`prompts.py` 至少包含：

```python
def build_daily_research_prompt(*, market: FuturesMarketContext, account: FuturesAccountContext) -> str:
    return "\n".join(
        [
            "你是国内期货多 Agent 研究系统的一员。",
            f"品种: {market.profile.name}",
            f"合约: {market.instrument_id}",
            f"最新价: {market.last_price}",
            f"可用资金: {account.available}",
            "请围绕趋势、产业、宏观、风险与执行约束提出观点。",
            *market.profile.prompt_context,
        ]
    )


def build_intraday_execution_prompt(
    *,
    market: FuturesMarketContext,
    account: FuturesAccountContext,
    trigger_reason: str,
) -> str:
    return "\n".join(
        [
            "你是国内期货盘中执行 Agent。",
            f"触发原因: {trigger_reason}",
            f"合约: {market.instrument_id}",
            f"最新价: {market.last_price}",
            f"当前保证金占用: {account.margin_used}",
            "请只输出结构化执行建议。",
        ]
    )
```

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_futures_models.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git -C TradingAgents add tradingagents/futures/prompts.py
git -C TradingAgents commit -m "feat: add futures prompt builders"
git add TradingAgents tests/test_tradingagents_futures_models.py
git commit -m "test: cover futures prompt rendering"
```

### Task 4: 实现每日研究图

**Files:**
- Create: `TradingAgents/tradingagents/futures/daily_graph.py`
- Create: `tests/test_tradingagents_daily_graph.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from tradingagents.futures.daily_graph import run_daily_futures_graph
from tradingagents.futures.models import FuturesAccountContext, FuturesMarketContext
from tradingagents.futures.profiles import load_profile


class FakeStructuredLLM:
    def invoke(self, prompt: str):
        class Message:
            content = '{"instrument_id":"UR609","bias":"neutral_to_long","thesis":"基差支撑但等待确认","max_exposure_hands":1,"key_levels":["1880","1910"],"invalidation_conditions":["跌破 1880"],"triggers":[{"name":"break_above_1910","expression":"last_price >= 1910","rationale":"突破压力位"}]}'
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
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_daily_graph.py -q
```

Expected: FAIL because the graph entry point does not exist.

- [ ] **Step 3: 实现每日图输出模型与最小 graph entrypoint**

`daily_graph.py` 至少包含：

```python
class FuturesDailyDecision(BaseModel):
    instrument_id: str
    trading_day: str
    analysis_engine: str = "llm_multi_agent"
    daily_plan: FuturesDailyPlan
    agent_notes: list[str] = Field(default_factory=list)


def run_daily_futures_graph(
    *,
    market: FuturesMarketContext,
    account: FuturesAccountContext,
    deep_llm: Any,
    quick_llm: Any,
) -> FuturesDailyDecision:
    prompt = build_daily_research_prompt(market=market, account=account)
    response = deep_llm.invoke(prompt)
    parsed = FuturesDailyPlan.model_validate_json(response.content)
    return FuturesDailyDecision(
        instrument_id=market.instrument_id,
        trading_day=market.trading_day,
        daily_plan=parsed,
        agent_notes=["daily_graph_complete"],
    )
```

Implementation note: the first runnable step may be sequential and structured; later tasks can split it into multiple graph nodes. Do not regress to deterministic hand-coded rules.

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_daily_graph.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git -C TradingAgents add tradingagents/futures/daily_graph.py
git -C TradingAgents commit -m "feat: add futures daily decision graph"
git add TradingAgents tests/test_tradingagents_daily_graph.py
git commit -m "test: cover futures daily graph"
```

### Task 5: 实现盘中执行图

**Files:**
- Create: `TradingAgents/tradingagents/futures/intraday_graph.py`
- Create: `tests/test_tradingagents_intraday_graph.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal

from tradingagents.futures.intraday_graph import run_intraday_futures_graph
from tradingagents.futures.models import FuturesAccountContext, FuturesMarketContext
from tradingagents.futures.profiles import load_profile
from tradingagents.futures_schemas import FuturesAction


class FakeExecutionLLM:
    def invoke(self, prompt: str):
        class Message:
            content = '{"summary":"突破关键位","order_intent":{"instrument_id":"UR609","action":"open_long","quantity":1,"limit_price":"1910","confidence":0.71,"reason":"趋势与触发条件一致"},"risk_review":{"approved_for_execution":true,"concerns":[],"constraints":["单笔 1 手"]}}'
        return Message()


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
```

- [ ] **Step 2: 跑测试确认失败**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_intraday_graph.py -q
```

Expected: FAIL because the intraday graph does not exist.

- [ ] **Step 3: 实现最小盘中图**

`intraday_graph.py`：

```python
def run_intraday_futures_graph(
    *,
    market: FuturesMarketContext,
    account: FuturesAccountContext,
    trigger_reason: str,
    quick_llm: Any,
) -> FuturesExecutionDecision:
    prompt = build_intraday_execution_prompt(
        market=market,
        account=account,
        trigger_reason=trigger_reason,
    )
    response = quick_llm.invoke(prompt)
    return FuturesExecutionDecision.model_validate_json(response.content)
```

- [ ] **Step 4: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_tradingagents_intraday_graph.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git -C TradingAgents add tradingagents/futures/intraday_graph.py
git -C TradingAgents commit -m "feat: add futures intraday decision graph"
git add TradingAgents tests/test_tradingagents_intraday_graph.py
git commit -m "test: cover futures intraday graph"
```

### Task 6: 兼容层迁移并更新桥接

**Files:**
- Modify: `TradingAgents/tradingagents/futures/urea.py`
- Modify: `autotrading/agents/tradingagents_bridge.py`
- Modify: `tests/test_tradingagents_bridge.py`
- Modify: `tests/test_tradingagents_urea.py`

- [ ] **Step 1: 将旧 deterministic 报告测试替换为 LLM 驱动兼容测试**

把原先断言：

```python
assert report.analysis_engine == "deterministic_rules"
assert report.llm_multi_agent_enabled is False
```

替换为面向新接口的断言：

```python
assert decision.analysis_engine == "llm_multi_agent"
assert decision.daily_plan.instrument_id == "UR609"
```

- [ ] **Step 2: 扩展 bridge 测试**

新增：

```python
from decimal import Decimal

from autotrading.agents.tradingagents_bridge import convert_execution_decision
from autotrading.domain import IntentAction
from tradingagents.futures_schemas import (
    FuturesAction,
    FuturesExecutionDecision,
    FuturesOrderIntent,
    FuturesRiskReview,
)


def test_bridge_converts_execution_decision_order_intent() -> None:
    decision = FuturesExecutionDecision(
        summary="执行做多",
        order_intent=FuturesOrderIntent(
            instrument_id="UR609",
            action=FuturesAction.OPEN_LONG,
            quantity=1,
            limit_price=Decimal("1910"),
            confidence=0.71,
            reason="触发位突破",
        ),
        risk_review=FuturesRiskReview(
            approved_for_execution=True,
            concerns=[],
            constraints=["单笔 1 手"],
        ),
    )

    intent = convert_execution_decision(decision, source="intraday_graph")

    assert intent.action == IntentAction.OPEN_LONG
    assert intent.limit_price == Decimal("1910")
```

确保 `FuturesExecutionDecision.order_intent` 可转换成 `AutoTrading.OrderIntent`。

- [ ] **Step 3: 实现 `urea.py` 兼容层**

让 `urea.py` 只做薄封装：

```python
from tradingagents.futures.daily_graph import run_daily_futures_graph
from tradingagents.futures.intraday_graph import run_intraday_futures_graph
from tradingagents.futures.profiles import load_profile
```

删除 deterministic 固定规则实现，避免新旧逻辑并存。

- [ ] **Step 4: 更新 bridge**

加入函数：

```python
def convert_execution_decision(decision: FuturesExecutionDecision, *, source: str) -> OrderIntent:
    return convert_futures_intent(decision.order_intent, source=source)
```

- [ ] **Step 5: 跑测试确认通过**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest \
  tests/test_tradingagents_bridge.py \
  tests/test_tradingagents_urea.py \
  tests/test_tradingagents_daily_graph.py \
  tests/test_tradingagents_intraday_graph.py -q
```

Expected: PASS.

- [ ] **Step 6: 提交**

```bash
git -C TradingAgents add tradingagents/futures/urea.py
git -C TradingAgents commit -m "refactor: replace deterministic urea path with futures agents"
git add TradingAgents autotrading/agents/tradingagents_bridge.py tests/test_tradingagents_bridge.py tests/test_tradingagents_urea.py
git commit -m "feat: bridge futures execution decisions into runtime intents"
```

### Task 7: 1B 总验证

**Files:**
- No direct code edits.

- [ ] **Step 1: 跑 TradingAgents 相关测试**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest \
  tests/test_tradingagents_futures_models.py \
  tests/test_tradingagents_daily_graph.py \
  tests/test_tradingagents_intraday_graph.py \
  tests/test_tradingagents_bridge.py \
  tests/test_tradingagents_urea.py -q
```

Expected: PASS.

- [ ] **Step 2: 做 provider-level smoke**

在本地设置 `GOOGLE_API_KEY` 后运行最小 Python 片段，确认可以实例化 Google provider。
不要在单元测试里发真实请求。

```bash
/opt/miniconda3/bin/conda run -n autotrading python - <<'PY'
from tradingagents.llm_clients import create_llm_client

client = create_llm_client(provider="google", model="gemini-2.5-flash")
print(type(client.get_llm()).__name__)
PY
```

Expected: 输出 Google LLM client 类型名，且不抛配置错误。
