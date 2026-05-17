# Futures Multi-Agent Decision Design

## Goal

把 `TradingAgents` 的期货决策从单次 LLM 调用升级为真正的期货多 Agent 决策链路，并让 AutoTrading daemon/run-simnow 调用它。

## Scope

- 新增期货专用 Agent 层，不改股票 analyst 旧链路。
- 首批 Agent：产业基本面、技术价量、账户风控、执行计划、综合决策。
- 尿素只是第一个 profile；Agent 输入使用通用 `FuturesMarketContext` 和 `FuturesAccountContext`。
- CTP 当前只作为最终接入层；当 SimNow 前置不可登录时，用 fake market/account/broker 和真实 DeepSeek 验证模型端。

## Data Flow

```text
FuturesMarketContext + FuturesAccountContext
  -> fundamental_agent
  -> technical_agent
  -> risk_agent
  -> execution_agent
  -> synthesis_agent
  -> FuturesDailyDecision(FuturesDailyPlan + agent_opinions)
```

盘中仍沿用 `run_intraday_futures_graph`，但它消费 daily plan 里的 trigger，并输出 `FuturesExecutionDecision`。

## Error Handling

- Agent 输出必须是 JSON，可走 structured output，也可退回纯 JSON 解析。
- DeepSeek v4 使用 structured output；不再默认使用将弃用的 `deepseek-chat/deepseek-reasoner`。
- 单个 Agent 的输出必须进入最终报告，便于复盘和人工核验。

## Tests

- 单元测试验证多 Agent 顺序调用、输出角色和综合 daily plan。
- AutoTrading 侧测试验证 daemon/run-simnow 使用 multi-agent daily graph。
- LLM doctor 验证 DeepSeek v4-pro/v4-flash 可调用。
