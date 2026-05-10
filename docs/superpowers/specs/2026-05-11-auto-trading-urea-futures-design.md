# AutoTrading Urea Futures Agent Trading System Design

Date: 2026-05-11

## Context

The repository is a new parent git project with `TradingAgents/` checked in as a submodule. `TradingAgents` is currently a stock-oriented LangGraph multi-agent framework. Its existing graph already provides a useful decision-making spine: analyst reports, bull/bear debate, research manager, trader, risk analysts, portfolio manager, structured outputs, checkpointing, and memory logs.

The AutoTrading system will use that submodule as the decision core. The goal is not to build a conventional quantitative signal tool. The goal is an Agent-driven futures trading system for Zhengzhou Commodity Exchange urea futures, with live market/account state, CTP execution, deterministic risk controls, daily review, and rule evolution.

## First-Slice Goal

Build a narrow end-to-end vertical slice around the urea main contract:

1. Normalize market, account, order, trade, and external information events.
2. Run `TradingAgents` as the futures decision brain.
3. Produce typed futures order intents.
4. Pass every intent through a deterministic hard risk gateway.
5. Execute through paper trading, backtest replay, CTP simulation, or CTP live adapters.
6. Persist a replayable audit trail.
7. Generate local Markdown/JSON reports and send email alerts.

The first implementation should prove the full live decision loop, even if each module starts narrow.

## Explicit Scope Decisions

- First target: Zhengzhou Commodity Exchange urea main contract.
- Direction: long and short trading are both allowed.
- Runtime: Mac local machine first.
- Python environment: Miniconda-managed environment with project scripts that create and activate the required environment.
- CTP stack preference: lightweight `ctpbee` / OpenCTP style integration over a heavyweight trading framework.
- CTP account state: the user has a Guotai Junan futures account and has traded manually, but has not yet obtained full programmatic CTP parameters.
- First CTP milestone: build the real adapter surface and configuration validation now; run with paper/local simulation until CTP parameters are available, then use CTP simulation before any live unlock.
- Trading automation: staged mode switches. Paper/replay/simulation can run fully automatically. Live mode requires explicit configuration and unlock before automatic small-position trading is allowed.
- Interface: CLI and configuration files first. A local web console is deferred, but internal state/event interfaces should not block a future dashboard.
- Reporting: local Markdown and JSON reports plus email alerts.
- Rule evolution: strategy parameters, prompts, indicator weights, and review labels may update automatically with a change log. Hard risk limits may receive automatic suggestions, but require human confirmation before activation.

## Architecture

The root project owns runtime orchestration. The submodule owns the Agent decision workflow.

```text
Market/account/order/external events
  -> AutoTrading event normalization and state store
  -> TradingAgents futures decision graph
  -> typed order intent
  -> AutoTrading hard risk gateway
  -> broker adapter: paper | backtest replay | CTP simulation | CTP live
  -> order/trade callbacks
  -> state update, audit log, TradingAgents memory, reports, email
```

### AutoTrading Root Project

The parent project will provide:

- Configuration and environment bootstrapping.
- CTP connection and broker adapters.
- Event bus and append-only event journal.
- State store for market snapshots, positions, orders, trades, account state, and risk counters.
- Hard risk gateway.
- Scheduler for daily and intraday workflows.
- Backtest/replay and paper trading adapters.
- Report generation and email notification.
- CLI entry points.

The parent project must be able to run without live CTP credentials by using paper trading or replay adapters.

### TradingAgents Submodule

`TradingAgents` remains the core decision framework, but it must be deeply adapted from stock investing to domestic futures trading.

The existing graph structure should be reused:

- Analyst nodes.
- Bull and Bear researchers.
- Research Manager.
- Trader.
- Aggressive, Neutral, and Conservative risk analysts.
- Portfolio Manager.

The main changes are to state, tools, prompts, schemas, and graph variants.

## TradingAgents Futures Adaptation

### State Model

Extend the current state from stock/ticker analysis to futures trading context:

- `FuturesInstrument`: exchange, product, main contract, contract multiplier, tick size, fee model, margin ratio, price limits, trading sessions.
- `AccountSnapshot`: equity, available funds, margin usage, realized/unrealized PnL, daily PnL.
- `PositionSnapshot`: long/short positions, today/yesterday position split, available close quantity, average cost.
- `OrderSnapshot`: live orders, rejected orders, fills, pending cancels.
- `RiskSnapshot`: current risk counters and lockout state.
- `DailyPlan`: direction bias, key levels, invalidation conditions, max intended exposure, event triggers.
- `IntradayContext`: latest ticks/bars, current position, active orders, recent events, daily plan reference.

### Data Tools

Add futures-focused data tools under `TradingAgents/tradingagents/dataflows` or a futures-specific package in the submodule:

- CTP real-time market snapshot and tick-derived bars.
- Historical urea futures K-line data from third-party or public sources.
- Zhengzhou Commodity Exchange contract metadata, announcements, trading calendar, delivery/rollover information.
- Urea spot price, basis, inventory, operating rate, demand, and cost-side indicators.
- Macro, policy, news, and event inputs relevant to urea.

Existing stock-oriented tools such as yfinance and Alpha Vantage should not be used for urea futures decisions except as examples of the tool-routing pattern.

### Agent Roles

Replace or extend the stock analyst roles:

- Market Analyst: technical trend, volatility, volume/open interest, key levels.
- Industry Analyst: urea spot, basis, inventory, production, demand, and cost drivers.
- Exchange and News Analyst: Zhengzhou exchange announcements, policy, macro, weather/agricultural demand, and relevant news.
- Execution Analyst: session state, liquidity, order book/tick conditions, slippage, current orders, executable action.
- Bull Researcher and Bear Researcher: keep the debate structure, but debate long/short futures scenarios.
- Research Manager: produce a daily futures trading plan.
- Trader: produce a typed `OrderIntent`, not a prose-only buy/sell/hold proposal.
- Risk Analysts and Portfolio Manager: assess execution risks and recommend action, while acknowledging that final enforcement belongs to AutoTrading's hard risk gateway.

### Structured Outputs

Replace stock-style ratings with futures trading schemas:

- `OrderIntent`: action, direction, open/close flag, quantity, order type, limit price, stop loss, take profit, time-in-force, confidence, reason, source graph, and required confirmations.
- `DailyPlan`: bias, key levels, max exposure, stop conditions, watch events, and intraday triggers.
- `RiskReview`: risk concerns, action approval/rejection recommendation, suggested constraints, and manual-confirmation requirements.
- `RuleChangeProposal`: proposed strategy/prompt/parameter changes, evidence, expected effect, rollback note, and whether human confirmation is required.

Supported intent actions:

- `open_long`
- `open_short`
- `close_long`
- `close_short`
- `reduce_long`
- `reduce_short`
- `cancel_order`
- `wait`
- `emergency_stop_recommendation`

### Daily and Intraday Graphs

Create two graph modes:

1. Daily full research graph.
   - Runs once per trading day or on demand.
   - Uses full analyst set and debate.
   - Produces `DailyPlan`, report sections, and watch triggers.

2. Intraday event-triggered execution graph.
   - Runs only on important events to control cost and latency.
   - Reads the daily plan, latest normalized state, and recent event journal.
   - Produces `OrderIntent`, `cancel_order`, `wait`, or risk-focused action.
   - Does not rerun the full debate unless explicitly escalated.

## Event and Data Flow

All runtime inputs become normalized events:

- Market tick and bar events.
- Account update events.
- Position update events.
- Order accepted/rejected/canceled events.
- Trade fill events.
- Risk counter update events.
- News/external data events.
- Agent decision events.
- Rule proposal and rule activation events.

The event journal is append-only and replayable. Backtest, paper trading, simulation, and live trading should share the same event shape so behavior can be compared across modes.

## Risk Gateway

`RiskGateway` lives in the parent project and is the only path from an intent to an execution adapter.

Hard checks:

- Live mode is disabled unless explicitly unlocked.
- Live mode requires all risk limits to be manually configured; there are no default live risk limits.
- Urea main contract and allowed direction must pass whitelist checks.
- Daily maximum loss must not be exceeded.
- Maximum long/short hands must not be exceeded.
- Maximum margin usage must not be exceeded.
- Order count and order frequency limits must not be exceeded.
- Trading session must allow the requested action.
- Current contract must not violate rollover, delivery, or maturity safety rules.
- Kill switch must not be active.

If any hard check fails, the gateway rejects the order intent and records a risk rejection event. The Agent may explain or suggest changes, but it cannot bypass this gateway.

Hard risk changes:

- Agents may propose changes.
- Human confirmation is required before activation.
- Every change is recorded with old value, new value, reason, proposer, confirmer, and activation time.

## Broker Adapters

Use a `BrokerAdapter` interface shared by all execution modes:

- `connect`
- `disconnect`
- `subscribe_market_data`
- `query_account`
- `query_positions`
- `query_orders`
- `query_trades`
- `submit_order`
- `cancel_order`
- `confirm_settlement`
- callback/event emission for market, order, trade, account, and error events

Adapters:

- Paper adapter: deterministic local fills for development.
- Backtest/replay adapter: historical event playback with realistic matching assumptions.
- CTP adapter: Mac-native Python process using `ctpbee` / OpenCTP-style integration where feasible.

The CTP adapter should validate configuration before connecting:

- Broker ID.
- Market data front address.
- Trading front address.
- Investor ID.
- Password.
- App ID.
- Auth code.
- Product info if required.
- Simulation/live environment label.

## Backtest and Replay

Backtesting should model futures mechanics, not only signal returns:

- Contract multiplier.
- Tick size.
- Commission.
- Slippage.
- Margin.
- Price limits.
- Day and night sessions.
- Trading calendar.
- Main-contract rollover.
- Long and short positions.
- Order lifecycle and partial fills where practical.

Backtest and replay should feed the same event journal shape used by live trading. Results should become input to reports, memory, and rule proposals.

## Scheduling

The first runtime should support:

- Pre-market/daily data refresh.
- Daily full TradingAgents run.
- Trading-session market monitoring.
- Event-triggered intraday TradingAgents run.
- End-of-day report and review.
- Rule proposal generation.
- Email delivery.

Because the first deployment target is a Mac local machine, startup scripts should make status obvious and fail loudly if the machine is asleep, CTP is unavailable, credentials are missing, or live mode is not unlocked.

## Reports and Notifications

Daily local reports:

- Markdown for human review.
- JSON for replay, future dashboard, and automated analysis.

Report sections:

- Date, contract, mode, account summary.
- Daily plan.
- Market and industry summaries.
- Intraday events and Agent decisions.
- Orders, cancellations, fills, and rejected intents.
- PnL and risk counters.
- Rule changes and rule proposals.
- Lessons for memory.

Email alerts:

- Daily summary.
- CTP connection/login failures.
- Order rejection.
- Fill notifications if configured.
- Risk rejection.
- Daily loss or kill-switch events.
- Missing data or stale market feed.

## Configuration

Configuration should be explicit and environment-aware:

- `paper`
- `backtest`
- `ctp_sim`
- `live`

Live mode must require:

- Manual mode selection.
- Complete CTP configuration.
- Complete hard risk configuration.
- Explicit contract/product whitelist.
- Confirmation that paper or simulation checks have passed.

No live trading risk limit should have a silent default.

## Environment

The project should include Miniconda-oriented setup:

- An environment file or equivalent dependency lock.
- A bootstrap command to create/update the conda environment.
- Run scripts that execute commands inside the environment without requiring manual activation.
- Clear separation of dependencies for root AutoTrading and the `TradingAgents` submodule.

If Mac-native CTP bindings become a blocker, the adapter interface should preserve an escape hatch, but the first design target remains Mac-native direct CTP.

## Repository Strategy

The parent repository should own AutoTrading code and pin the `TradingAgents` submodule commit.

Because `TradingAgents` must be deeply modified, use one of these controlled strategies before implementation:

1. Fork `TradingAgents`, apply futures changes there, and update the parent submodule URL/commit.
2. Keep a local branch in the submodule during early development, then fork before sharing or deploying.

The parent project should not hide large business logic inside glue scripts. Trading decision logic belongs in the adapted `TradingAgents` graph and schemas. Execution safety, state, and broker integration belong in the parent project.

## First Implementation Milestones

1. Project/environment skeleton in the parent repository.
2. Unified event, state, order-intent, and broker-adapter interfaces.
3. Paper adapter and replay journal.
4. Hard risk gateway with live-mode lockout.
5. Minimal CTP adapter surface and configuration validation.
6. TradingAgents futures schemas and state extensions.
7. Daily futures graph for urea main contract.
8. Intraday event-triggered lightweight graph.
9. Report generation and email alerts.
10. Standard futures backtest/replay expansion.
11. CTP simulation connection and order lifecycle validation.
12. Live-mode unlock flow for explicitly configured small-position trading.

## Implementation Decomposition

The system is intentionally large, so implementation should be split into focused phases.

Phase 1 is the first vertical slice:

- Parent-project environment and CLI skeleton.
- Unified event journal, state snapshots, `OrderIntent`, and `BrokerAdapter` contracts.
- Paper adapter.
- Hard risk gateway with live-mode lockout and explicit risk configuration checks.
- Minimal `TradingAgents` futures schema integration that can produce a typed `OrderIntent` from a controlled context.
- Markdown/JSON report stub for a paper-trading run.

Phase 1 proves that an Agent-produced futures intent can travel through state, risk, execution, and reporting without touching live CTP.

Phase 2 connects the CTP adapter surface:

- CTP configuration validation.
- Login/query/subscribe/order/cancel method surface.
- CTP simulation environment validation when credentials are available.
- Order and trade callback normalization into the same event journal.

Phase 3 deepens `TradingAgents`:

- Futures-specific analysts.
- Daily full graph.
- Intraday event-triggered graph.
- Urea industry and exchange/news data tools.
- Memory and review updates.

Phase 4 deepens replay and backtesting:

- Standard futures backtest mechanics.
- Main-contract rollover.
- Session calendar, margin, fee, slippage, price-limit behavior.
- Comparison of backtest, paper, simulation, and live logs.

Phase 5 enables controlled live trading:

- Explicit live unlock flow.
- Human-confirmed hard risk limits.
- Small-position live execution.
- Emergency stop and recovery procedures.

The next implementation plan should cover Phase 1 only unless the user explicitly asks to widen scope.

## Non-Goals for the First Slice

- A full local web dashboard.
- Multi-product trading beyond urea.
- Fully autonomous hard-risk modification.
- High-frequency full-LLM decision loops.
- Blind live trading before CTP simulation and risk configuration are validated.

## References Checked

- Local `TradingAgents` submodule at commit `db7e0a67e2722a5be8b870f5661efa3b6753419a`.
- `TradingAgents/tradingagents/graph/setup.py` for the current LangGraph workflow.
- `TradingAgents/tradingagents/agents/schemas.py` for current stock-oriented structured outputs.
- `TradingAgents/tradingagents/graph/trading_graph.py` for propagation, logging, memory, and signal processing.
- ctpbee project: https://github.com/ctpbee/ctpbee
- OpenCTP package reference: https://pypi.org/project/openctp-ctp/
