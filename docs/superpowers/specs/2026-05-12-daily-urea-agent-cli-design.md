# Daily Urea Agent CLI Design

## Goal

Build the next safe vertical slice for the urea futures system: a CLI command that runs a daily TradingAgents-based urea futures analysis, writes append-only events, writes a daily log file, and produces Markdown/JSON reports for review.

## Scope

This version does not place orders. It can optionally read CTP account and position snapshots, but the default run is paper/offline so it can be tested without broker credentials.

## Approach

1. Add `logs/YYYY-MM-DD.log` file logging for CLI runs.
2. Add a futures/urea analysis module inside the local `TradingAgents` submodule.
3. The urea module returns structured Pydantic artifacts: market snapshot, account context, risk context, daily analysis report, and a `FuturesOrderIntent`.
4. Add `autotrading daily-analysis` to gather inputs, call TradingAgents, convert the intent into AutoTrading runtime intent, evaluate hard risk, append events, and write reports.
5. Generate reports under `run/daily-analysis/<run-id>/reports/`.

## Data Sources

The first implementation accepts explicit CLI market inputs such as `--price`, `--previous-close`, `--spot-price`, and `--basis`. `--price` is required; the CLI must never invent a default futures price. It must label the data source in the report. If only manual inputs are available, the TradingAgents report should prefer `wait` and explain that the market data quality is insufficient for live execution.

This version uses a deterministic futures analysis engine inside the local `TradingAgents` submodule. It does not call a live LLM multi-agent graph yet, and every generated report must say so plainly.

## Safety

- No order submission.
- Live mode still requires hard risk checks.
- The generated report is a decision-support artifact, not a live order.
- Missing or weak market data must reduce confidence and produce `wait`.

## Outputs

- `logs/YYYY-MM-DD.log`
- `run/daily-analysis/<run-id>/events.jsonl`
- `run/daily-analysis/<run-id>/reports/<trading-day>-<instrument>-analysis.md`
- `run/daily-analysis/<run-id>/reports/<trading-day>-<instrument>-analysis.json`

## Verification

- Unit tests for daily log creation.
- Unit tests for TradingAgents urea report generation.
- CLI tests for report/log/event output.
- Full pytest run.
- A smoke run for trading day `2026-05-12` producing the final local report.
