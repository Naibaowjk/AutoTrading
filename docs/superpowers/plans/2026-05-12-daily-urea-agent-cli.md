# Daily Urea Agent CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a daily CLI workflow that uses the local TradingAgents submodule to analyze urea futures, writes daily logs, and emits Markdown/JSON reports.

**Architecture:** `autotrading` owns CLI, logs, event journal, CTP/paper context, hard risk, and report files. `TradingAgents` owns futures-domain analysis artifacts and the urea-specific deterministic daily analysis engine. The CLI bridges the TradingAgents `FuturesOrderIntent` into AutoTrading `OrderIntent` and records every major step as events and logs.

**Tech Stack:** Python 3.11, Typer, Pydantic v2, local editable `TradingAgents` submodule, pytest.

---

### Task 1: Daily File Logging

**Files:**
- Create: `autotrading/logging_utils.py`
- Test: `tests/test_logging_utils.py`

- [ ] Write tests for creating `logs/YYYY-MM-DD.log`.
- [ ] Verify tests fail because the module does not exist.
- [ ] Implement `configure_daily_file_logger()`.
- [ ] Verify tests pass.

### Task 2: TradingAgents Urea Futures Analysis

**Files:**
- Create: `TradingAgents/tradingagents/futures/__init__.py`
- Create: `TradingAgents/tradingagents/futures/urea.py`
- Test: `tests/test_tradingagents_urea.py`

- [ ] Write tests for a manual market snapshot producing a cautious `wait` decision.
- [ ] Write tests for richer market/account inputs rendering Chinese Markdown sections.
- [ ] Verify tests fail because the package does not exist.
- [ ] Implement Pydantic schemas and `build_urea_daily_analysis()`.
- [ ] Verify tests pass.

### Task 3: Analysis Report Writer

**Files:**
- Modify: `autotrading/reporting.py`
- Test: `tests/test_reporting_cli.py`

- [ ] Write tests for `write_analysis_report()` creating Markdown and JSON.
- [ ] Verify tests fail because the function does not exist.
- [ ] Implement the writer using the TradingAgents report artifact.
- [ ] Verify tests pass.

### Task 4: `daily-analysis` CLI

**Files:**
- Modify: `autotrading/cli.py`
- Test: `tests/test_daily_analysis_cli.py`

- [ ] Write tests that `daily-analysis` writes log, event journal, Markdown report, JSON report.
- [ ] Write a regression test that `daily-analysis` requires explicit `--price` and does not invent a market price.
- [ ] Verify tests fail because the command does not exist.
- [ ] Implement the command with paper default and optional CTP account source.
- [ ] Verify tests pass.

### Task 5: Documentation, Smoke Run, Commit

**Files:**
- Modify: `README.md`

- [ ] Document `daily-analysis`.
- [ ] Run full pytest.
- [ ] Run `daily-analysis --trading-day 2026-05-12`.
- [ ] Commit parent repo and TradingAgents submodule changes.
