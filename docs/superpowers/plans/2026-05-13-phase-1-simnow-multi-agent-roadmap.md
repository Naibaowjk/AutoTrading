# Phase 1 SimNow 多 Agent 自动交易路线图

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将已确认的中文设计拆成一组可单独执行、可独立验收的 Phase 1 实施计划，最终交付 SimNow 上可验证的 LLM 多 Agent 自动交易闭环。

**Architecture:** Phase 1 分成四条依赖关系清晰的工作流：配置与凭据、TradingAgents 期货化、多 Agent 与 SimNow 执行、运行时闭环与网页报告。每条工作流都产出可运行的软件成果，并为下一条计划提供稳定接口。

**Tech Stack:** Python 3.11, Typer, Pydantic v2, local `TradingAgents` submodule, OpenCTP, hosted LLM provider config, pytest, FastAPI/Uvicorn for local status UI.

---

## 分解原则

整份 spec 覆盖多个独立子系统，不能用一份巨型计划硬做到底。
Phase 1 采用下面四份子计划：

1. [2026-05-13-phase-1a-secrets-config-runtime-foundation.md](./2026-05-13-phase-1a-secrets-config-runtime-foundation.md)
   - 敏感凭据处理
   - Google/Gemini 首个 provider 配置
   - 运行时、LLM、品种配置模型
   - CLI 自动加载本地 key 的安全约束

2. [2026-05-13-phase-1b-futures-multi-agent-tradingagents.md](./2026-05-13-phase-1b-futures-multi-agent-tradingagents.md)
   - `TradingAgents` 期货通用模型
   - 尿素首个 profile
   - 每日研究图
   - 盘中执行图
   - 真实 LLM provider 接入点

3. [2026-05-13-phase-1c-simnow-ctp-execution-risk.md](./2026-05-13-phase-1c-simnow-ctp-execution-risk.md)
   - SimNow TraderApi / MdApi 完整链路
   - 发单、撤单、委托/成交回报
   - 连接状态与重连事件
   - 风控扩展到执行级别

4. [2026-05-13-phase-1d-runtime-loop-reports-web.md](./2026-05-13-phase-1d-runtime-loop-reports-web.md)
   - 调度器
   - 事件触发器
   - Agent -> 风控 -> 执行的闭环编排
   - 每日日志、交易报告、分析报告
   - 可访问的本地网页状态页

## 执行顺序

严格顺序：

1. 先执行 **1A**
2. 再执行 **1B**
3. 再执行 **1C**
4. 最后执行 **1D**

原因：

- 1A 提供配置和凭据基础。
- 1B 提供真实多 Agent 决策产物。
- 1C 提供真实 SimNow 执行接口。
- 1D 负责把这些模块编排成完整系统。

## Phase 1 完成定义

只有当下面条件全部满足，Phase 1 才算完成：

- 本地敏感 key 不会进入 git。
- 首个 provider 配置能使用 `GOOGLE_API_KEY`。
- `TradingAgents` 已从尿素固定规则改造成期货通用多 Agent 框架。
- 尿素 profile 能跑每日图和盘中图。
- SimNow 能查询资金、持仓、行情。
- SimNow 能发单、撤单并接收回报。
- 风控会阻止非法交易意图。
- 运行时能真实触发 Agent，并根据结果进入风控和执行。
- 日志、日报、分析报告每日生成。
- 本地状态页真实可打开。

## 计划间接口约定

### 1A 输出

- `load_llm_config()`
- `load_runtime_config()`
- `load_instrument_config()`
- 本地 key 自动注入规则

### 1B 输出

- `FuturesDailyDecision`
- `FuturesIntradayDecision`
- `run_daily_futures_graph()`
- `run_intraday_futures_graph()`

### 1C 输出

- 完整 `CtpBrokerAdapter`
- 行情订阅能力
- 发单与撤单能力
- 执行级 `RiskGateway`

### 1D 输出

- `RuntimeOrchestrator`
- `run simnow` 类 CLI
- 报告生成入口
- Web status app

## 统一验证命令

整个 Phase 1 结束时，至少执行：

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest -q
./scripts/autotrading doctor
./scripts/autotrading ctp doctor --config config/ctp.yml
```

在具备 SimNow 有效配置和 key 的机器上，还要完成真实联调命令，具体命令在 1C 与 1D 中定义。
