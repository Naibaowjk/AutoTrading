# SimNow Futures Multi-Agent AutoTrading Design

Date: 2026-05-13

## 1. Purpose

This spec replaces any "paper demo first" interpretation for the next delivery slice.

The next target is a serious end-to-end automated futures trading system that:

- Uses **SimNow** as the first real CTP acceptance environment.
- Uses **real LLM API calls** through the `TradingAgents` provider abstraction, not deterministic placeholders.
- Preserves a **true multi-agent reasoning workflow**.
- Completes a **closed trading loop** from signal trigger to SimNow order lifecycle.
- Produces **daily logs, trading reports, and analysis reports** suitable for later broker-facing validation work.

The first supported instrument is Zhengzhou Commodity Exchange urea futures, but the architecture must become a reusable **domestic futures multi-agent decision framework**, not a urea-only branch.

## 2. Product Decision

We choose the layered approach:

1. `AutoTrading` owns runtime orchestration, CTP/SimNow integration, scheduling, state, risk, logging, reporting, and the local status web app.
2. `TradingAgents` owns LLM-based multi-agent reasoning, futures-specific prompts, structured outputs, and daily/intraday decision graphs.
3. `TradingAgents` never bypasses `AutoTrading` risk controls or submits broker orders directly.

This separation keeps:

- Reasoning flexible.
- Execution auditable.
- Risk enforcement deterministic.
- Future broker migration feasible.

## 3. First Acceptance Target

The first delivery is complete only when all of the following are true in **SimNow**:

1. Configured credentials are loaded from files and environment variables.
2. Trader and market data APIs connect successfully.
3. Authentication, login, and settlement confirmation complete.
4. Account funds and positions can be queried.
5. Market data subscription works for the configured futures instrument.
6. The scheduler or event engine triggers `TradingAgents`.
7. `TradingAgents` performs real multi-agent LLM reasoning and emits validated structured decisions.
8. `AutoTrading` risk checks approve or reject those decisions.
9. Approved intents can submit and cancel SimNow orders.
10. Order, trade, cancel, reject, disconnect, and reconnect events are recorded.
11. Daily logs, trading reports, and analysis reports are generated.
12. The local web status page opens successfully and exposes the expected runtime summary.

This is the technical basis for later reporting to the futures broker before any real GTJA CTP migration.

## 4. LLM Integration Policy

### 4.1 Real Model Invocation

The system must not fabricate agent outputs.

The runtime invokes models through the provider abstraction already present in the `TradingAgents` submodule:

- Provider selected by config.
- Models selected by config.
- API keys read from environment variables.
- Optional provider base URL remains configurable.

The initial deployment path uses hosted APIs rather than local models because the current operating environment has limited local compute. Local model support may remain available through provider configuration where the existing submodule already supports it.

### 4.2 Required Config Surface

LLM runtime config must cover at least:

```yaml
llm:
  provider: openai
  deep_model: gpt-5.5
  quick_model: gpt-5.4-mini
  api_key_env: OPENAI_API_KEY
  base_url: null
  reasoning_effort: high
```

Exact defaults remain implementation choices, but the configuration surface must stay explicit and replaceable.

### 4.3 Auditing of Every Agent Run

Every agent invocation records:

- Trigger source.
- Graph type.
- Provider and model names.
- Prompt/version identifiers.
- Input context digest.
- Structured output validation status.
- Final summarized result.
- Errors, retries, or conservative fallbacks.

## 5. Runtime Architecture

```text
Scheduler + Event Trigger Engine
  -> State Aggregator
  -> TradingAgents Daily or Intraday Graph
  -> Structured Decision
  -> Risk Gateway
  -> SimNow CTP Executor
  -> Broker Callbacks
  -> State Store + Event Journal + Logs + Reports + Web Status
```

### 5.1 AutoTrading Responsibilities

`AutoTrading` owns:

- Config loading and environment bootstrapping.
- SimNow TraderApi and MdApi lifecycle.
- State synchronization for account, positions, orders, trades, and connection status.
- Trading session awareness.
- Daily scheduler.
- Intraday trigger engine.
- Hard risk gateway.
- Order submission and cancellation orchestration.
- Append-only event journal.
- Log management.
- Report generation.
- Local web status page.

### 5.2 TradingAgents Responsibilities

`TradingAgents` owns:

- Futures-specific state schemas.
- Futures-specific prompt packs.
- Futures data tool contracts.
- Daily research graph.
- Intraday execution graph.
- Multi-agent debate and synthesis.
- Structured outputs for plans, order intents, risk review, and rule proposals.

It may recommend trades. It does not execute trades.

## 6. Triggering Strategy

The selected triggering strategy is **hybrid**:

1. A **daily full research graph** provides the day's thesis and operating plan.
2. A **minute-level event-driven execution graph** reacts to selected runtime conditions.

### 6.1 Daily Graph

Runs once per trading day or on demand.

Inputs include:

- Latest account snapshot.
- Current positions.
- Current instrument profile.
- Prior report and memory summary.
- Market summary.
- Futures-specific industry, exchange, and macro context.

Outputs include:

- `DailyPlan`
- Key levels.
- Invalidating conditions.
- Risk emphasis.
- Intraday trigger conditions.
- Narrative sections for the daily analysis report.

### 6.2 Intraday Graph

Runs only when triggered, to control cost and latency.

Representative triggers:

- Price crossing a daily plan level.
- Volatility regime change.
- Unexpected order/trade/reject event.
- Position or margin state change.
- CTP disconnect/reconnect related trading-state transition.
- Operator-defined timer checkpoint.

Outputs include:

- `OrderIntent`
- `CancelDecision`
- `WaitDecision`
- `EmergencyActionRecommendation`

If agent output is invalid, conflicted, or incomplete, the runtime defaults to `wait`.

## 7. Futures Framework, Not Urea-Only Logic

The system must evolve `TradingAgents` into a **generic domestic futures decision framework**.

### 7.1 Core Abstractions

Create a reusable futures layer with:

- `FuturesInstrument`
- `ContractMetadata`
- `AccountSnapshot`
- `PositionSnapshot`
- `OrderSnapshot`
- `RiskSnapshot`
- `DailyPlan`
- `IntradayContext`
- `OrderIntent`
- `RiskReview`
- `RuleChangeProposal`

### 7.2 Extension Model

Use three levels:

1. **Futures Core**
   - Trading mechanics common to domestic futures.
2. **Commodity Profile**
   - Shared data and concepts for a commodity category where helpful.
3. **Instrument Profile**
   - Instrument-specific configuration and prompt enrichment.

Urea becomes the first `Instrument Profile`, not a special one-off architecture.

### 7.3 Urea as First Profile

The urea profile initially defines:

- Exchange and product identifiers.
- Contract rules and risk annotations.
- Relevant industry inputs.
- Domain-specific prompt additions.
- Futures-market interpretation cues for the agents.

Additional instruments should later reuse the same graph machinery through new profile files and configs.

## 8. Multi-Agent Design

### 8.1 Daily Research Graph Agents

Recommended roles:

- Market Structure Analyst
- Fundamental / Industry Analyst
- Macro & Policy Analyst
- Bull Researcher
- Bear Researcher
- Research Manager
- Risk Debate Agents
- Portfolio Manager

### 8.2 Intraday Execution Graph Agents

Recommended roles:

- Execution Analyst
- Trader Agent
- Risk Reviewer
- Portfolio/Final Decision Integrator

### 8.3 Structured Outputs

Replace prose-only stock-style decisions with typed futures outputs:

- `DailyPlan`
- `TriggerCondition`
- `OrderIntent`
- `ExecutionDecision`
- `RiskReview`
- `RuleChangeProposal`

Supported intent families:

- `open_long`
- `open_short`
- `close_long`
- `close_short`
- `reduce_long`
- `reduce_short`
- `cancel_order`
- `wait`
- `emergency_stop_recommendation`

## 9. SimNow / CTP Acceptance Coverage

The SimNow implementation must be explicitly aligned with the broker validation document already provided in `ctp-access/`.

### 9.1 Connectivity

Required:

- Config-driven TraderApi and MdApi startup.
- Authentication and login.
- Settlement confirmation.
- Connection status visibility.
- Disconnect and reconnect transitions.

### 9.2 Query Operations

Required:

- Account funds query.
- Position query.
- Orders query where available.
- Trades query where available.

### 9.3 Trading Operations

Required:

- Open long.
- Open short.
- Close long.
- Close short.
- Cancel order.

### 9.4 Callback/Event Handling

Required event support:

- Order accepted.
- Order rejected.
- Trade fill.
- Partial fill.
- Full fill.
- Cancel accepted.
- Cancel rejected.
- Connection lost.
- Reconnected.

### 9.5 Risk and Validation Coverage

Required runtime checks:

- Valid contract check.
- Tick-size-compliant pricing.
- Maximum order quantity.
- Daily limits.
- Order-frequency limits.
- Trading session validation.
- Kill switch enforcement.

Required error archiving:

- Insufficient funds.
- Insufficient position.
- Market/session state disallows trade.
- Broker/CTP error codes.

### 9.6 Monitoring Counters

Track at least:

- Total orders.
- Total cancels.
- Combined order + cancel count.
- Threshold hits and alerts.

## 10. Risk Gateway

`RiskGateway` is mandatory and deterministic.

It is the only route from agent intent to broker execution.

Hard checks include:

- Trading environment state.
- Explicit mode permission.
- Instrument whitelist.
- Contract validity.
- Direction and open/close permission.
- Order size.
- Daily loss limit.
- Margin usage limit.
- Order count and cancel count.
- Session state.
- Kill switch state.

LLM agents may recommend risk changes, but hard live risk constraints do not self-activate without human approval.

## 11. Configuration Model

Recommended files:

- `config/runtime.yml`
- `config/ctp.simnow.yml`
- `config/llm.yml`
- `config/risk.yml`
- `config/instruments/urea.yml`

Sensitive values must be referenced from environment variables where appropriate.

## 12. Logs and Reports

### 12.1 Logs

Generate daily:

- System log.
- CTP log.
- Agent log.
- Risk log.
- Error log.
- Append-only event journal.

### 12.2 Daily Analysis Report

Includes:

- Instrument and contract context.
- Agent viewpoints.
- Debate summary.
- Research manager synthesis.
- Daily plan.
- Key levels.
- Trigger conditions.
- Next-session focus.

### 12.3 Daily Trading Report

Includes:

- Runtime state.
- Agent run counts.
- Orders and cancels.
- Trades.
- Rejects.
- Risk refusals.
- Position and fund changes.
- Incident summary.
- Suggested rule changes.

## 13. Local Web Status Page

The local web app must:

- Actually start.
- Expose a reachable URL.
- Survive port conflict by choosing an alternative port if needed.
- Provide a health endpoint or equivalent validation path.

It should display:

- Environment: SimNow.
- TraderApi/MdApi connection state.
- Account summary.
- Position summary.
- Latest daily plan.
- Latest intraday decision.
- Recent orders, trades, cancels, rejects.
- Risk state and counters.
- Latest reports and logs.

The implementation verification step must include opening the page successfully.

## 14. Failure Handling

### 14.1 LLM Failures

If the LLM:

- Times out.
- Returns invalid structured output.
- Returns contradictory unresolved instructions.

Then:

- Record the incident.
- Do not submit a new order.
- Fall back to `wait`.

### 14.2 CTP Failures

If CTP:

- Disconnects.
- Rejects an order.
- Rejects a cancel.
- Returns incomplete state.

Then:

- Record the broker event.
- Pause unsafe actions as needed.
- Surface state in logs, web UI, and reports.

### 14.3 Risk Failures

If a risk rule is violated:

- Reject the intent.
- Record the reason.
- Include the rejection in the daily trading report.

## 15. Test Strategy

### 15.1 Unit Tests

- Config loading.
- Schema validation.
- Risk rules.
- Order lifecycle state handling.
- Report generation.

### 15.2 Integration Tests

- TradingAgents structured output to runtime intent intake.
- Risk gate to execution adapter.
- CTP callback normalization.
- Report assembly from event journal.

### 15.3 SimNow Verification Tests

- Login.
- Settlement confirm.
- Query account.
- Query positions.
- Subscribe market data.
- Submit order.
- Cancel order.
- Receive order/trade callbacks.
- Reconnect scenario where feasible.

### 15.4 End-to-End Scenarios

- Daily graph -> trigger -> intraday graph -> risk approval -> SimNow order -> callback -> report.
- LLM failure -> conservative hold behavior.
- Risk rejection -> no broker order.
- Broker rejection -> archived error and report inclusion.

## 16. Delivery Phases

### Phase 1: SimNow End-to-End Closed Loop

The currently prioritized implementation phase.

### Phase 2: Broker-Facing Validation Package

Consolidate:

- Logs.
- Reports.
- Screenshots or exported state evidence if needed.
- Runtime instructions.
- Validation traces aligned with the broker document.

### Phase 3: GTJA Real CTP Migration

Only after SimNow validation and programmatic-trading reporting work are complete.

## 17. Out of Scope for This Phase

- Direct real-money GTJA production trading.
- Arbitrary multi-broker support beyond keeping broker boundaries clean.
- Complex portfolio optimization across many simultaneous futures products.
- Automatically activating hard risk-limit changes suggested by agents.

## 18. Design Decisions Locked by User Approval

Confirmed decisions:

- Use layered architecture: `AutoTrading` runtime + `TradingAgents` reasoning engine.
- Use SimNow as the first real acceptance environment.
- Use real hosted LLM API calls in the running software.
- Use hybrid triggering: daily full graph plus minute-level event-driven execution graph.
- Build a reusable futures multi-agent framework, with urea as the first instrument profile.
- Require complete logs, daily reports, and a reachable local web status page.
