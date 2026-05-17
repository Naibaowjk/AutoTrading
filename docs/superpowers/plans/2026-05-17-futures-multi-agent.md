# Futures Multi-Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a real futures multi-agent daily decision graph and wire AutoTrading to use it.

**Architecture:** Add futures agent opinion schemas, role prompts, and a multi-agent graph under `TradingAgents/tradingagents/futures/`. Keep the existing intraday execution graph. AutoTrading imports the multi-agent daily graph for daemon and run-simnow.

**Tech Stack:** Python 3.11, Pydantic v2, pytest, existing TradingAgents LLM client abstractions.

---

## Tasks

- [ ] Add `FuturesAgentOpinion` schema and multi-agent prompt builders.
- [ ] Add `run_multi_agent_daily_futures_graph`.
- [ ] Preserve `FuturesDailyDecision` compatibility while adding `agent_opinions`.
- [ ] Wire AutoTrading CLI daemon/run-simnow daily runner to multi-agent graph.
- [ ] Add tests for graph behavior and AutoTrading import/wiring.
- [ ] Verify with DeepSeek v4 config and full pytest.
