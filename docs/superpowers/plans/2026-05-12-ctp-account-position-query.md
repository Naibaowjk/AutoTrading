# CTP Account Position Query Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user fill `config/ctp.yml`, connect to CTP, and query current account funds plus positions without sending orders.

**Architecture:** Keep the public broker adapter stable and add a synchronous OpenCTP gateway behind it. The gateway owns the callback-style TraderApi/Spi lifecycle and converts raw CTP structs into existing `AccountSnapshot` and `PositionSnapshot` domain models. CLI commands call the adapter and print human-readable, secret-free snapshots.

**Tech Stack:** Python 3.11, Typer, Pydantic v2, OpenCTP `openctp-ctp==6.7.7.1`, pytest with fake gateways for deterministic tests.

---

## File Structure

- Modify `autotrading/config.py`: add CTP runtime options `flow_dir`, `query_timeout_seconds`, `settlement_confirm`.
- Modify `autotrading/broker/ctp.py`: replace skeleton with adapter + `OpenCtpTraderGateway` + callback SPI + CTP field mappers.
- Modify `autotrading/cli.py`: add `ctp snapshot`, `ctp account`, and `ctp positions`.
- Modify `config/ctp.example.yml`: document new runtime fields.
- Modify `pyproject.toml` and `environment.yml`: include optional CTP dependency in the conda setup.
- Modify `README.md`: Chinese runbook for creating ignored config and querying CTP.
- Modify `tests/test_ctp_adapter.py`: fake-gateway tests for connect/query lifecycle and mapping.
- Modify `tests/test_reporting_cli.py`: CLI tests with monkeypatched adapter factory.

### Task 1: CTP Config Runtime Fields

**Files:**
- Modify: `autotrading/config.py`
- Modify: `config/ctp.example.yml`
- Test: `tests/test_ctp_config.py`

- [ ] **Step 1: Write failing config tests**

Add assertions that `load_ctp_config()` accepts:

```yaml
flow_dir: "data/ctp-flow"
query_timeout_seconds: 12
settlement_confirm: true
```

and rejects `query_timeout_seconds: 0`.

- [ ] **Step 2: Run failing test**

Run: `/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_config.py -q`
Expected: fail because the new fields do not exist.

- [ ] **Step 3: Implement minimal config fields**

Add:

```python
flow_dir: str = "data/ctp-flow"
query_timeout_seconds: int = Field(default=20, ge=1)
settlement_confirm: bool = True
```

- [ ] **Step 4: Run config tests**

Run: `/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_config.py -q`
Expected: pass.

### Task 2: Broker Adapter and OpenCTP Gateway

**Files:**
- Modify: `autotrading/broker/ctp.py`
- Test: `tests/test_ctp_adapter.py`

- [ ] **Step 1: Write fake-gateway tests**

Cover:

- `CtpBrokerAdapter.connect()` delegates to injected gateway.
- `query_account()` returns the fake account.
- `query_positions()` returns fake positions.
- `disconnect()` is idempotent.
- raw account fields map `Balance`, `Available`, `CurrMargin`, `PositionProfit + CloseProfit`.
- raw long/short CTP position rows aggregate by `InstrumentID`.

- [ ] **Step 2: Run failing adapter tests**

Run: `/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_adapter.py -q`
Expected: fail because runtime methods still raise `NotImplementedError`.

- [ ] **Step 3: Implement adapter and gateway**

Add:

```python
class CtpGatewayError(RuntimeError): ...
class CtpGatewayTimeout(CtpGatewayError): ...
class CtpGatewayProtocol(Protocol): ...
class CtpBrokerAdapter:
    def __init__(self, config: CtpConfig, gateway: CtpGatewayProtocol | None = None): ...
```

Implement `OpenCtpTraderGateway` with lazy import:

```python
from openctp_ctp import tdapi
```

Use `CThostFtdcTraderApi.CreateFtdcTraderApi(flow_dir)`, `RegisterSpi`, `SubscribePrivateTopic(THOST_TERT_QUICK)`, `SubscribePublicTopic(THOST_TERT_QUICK)`, `RegisterFront(trade_front)`, `Init()`, then wait for `OnFrontConnected`.

Authentication/login order:

```python
ReqAuthenticate(req, request_id)
ReqUserLogin(req, request_id, 0, "")
ReqSettlementInfoConfirm(req, request_id)
ReqQryTradingAccount(req, request_id)
ReqQryInvestorPosition(req, request_id)
```

- [ ] **Step 4: Run adapter tests**

Run: `/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_adapter.py -q`
Expected: pass.

### Task 3: CLI Snapshot Commands

**Files:**
- Modify: `autotrading/cli.py`
- Test: `tests/test_reporting_cli.py`

- [ ] **Step 1: Write CLI tests**

Monkeypatch an adapter factory to return fake account and positions. Verify:

- `ctp snapshot --config <path>` prints `资金账户` and `持仓`.
- Secret fields are not printed.
- `ctp account` prints only account values.
- `ctp positions` prints `无持仓` when empty.

- [ ] **Step 2: Run failing CLI tests**

Run: `/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py -q`
Expected: fail because the commands do not exist.

- [ ] **Step 3: Implement CLI commands**

Add `_make_ctp_adapter(config)` for test injection and `_print_account_snapshot()` / `_print_position_snapshots()`.

- [ ] **Step 4: Run CLI tests**

Run: `/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py -q`
Expected: pass.

### Task 4: Dependency and Chinese Runbook

**Files:**
- Modify: `pyproject.toml`
- Modify: `environment.yml`
- Modify: `README.md`

- [ ] **Step 1: Add optional dependency**

Add:

```toml
[project.optional-dependencies]
ctp = [
    "openctp-ctp==6.7.7.1",
]
```

and make conda install `-e .[dev,ctp]`.

- [ ] **Step 2: Document commands**

Add Chinese instructions:

```bash
cp config/ctp.example.yml config/ctp.yml
./scripts/bootstrap-conda.sh
./scripts/autotrading ctp snapshot --config config/ctp.yml
./scripts/autotrading ctp account --config config/ctp.yml
./scripts/autotrading ctp positions --config config/ctp.yml
```

Make clear that these commands log in and query only; no order submission.

### Task 5: Verification

**Files:**
- No direct code edits.

- [ ] **Step 1: Run full tests**

Run: `/opt/miniconda3/bin/conda run -n autotrading python -m pytest -q`
Expected: all tests pass.

- [ ] **Step 2: Run local no-credential checks**

Run:

```bash
./scripts/autotrading ctp doctor --config config/ctp.example.yml
./scripts/autotrading ctp positions --help
```

Expected: config doctor succeeds with masked secrets; help renders.

- [ ] **Step 3: Note real-account boundary**

Because no broker credentials are available in the repo or chat, do not claim a successful live login. Tell the user exactly which command will perform the real CTP login/query on their machine.
