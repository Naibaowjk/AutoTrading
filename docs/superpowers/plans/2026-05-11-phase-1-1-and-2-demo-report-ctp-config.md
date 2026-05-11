# Phase 1.1 Demo Report and Phase 2 CTP Config Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the paper demo useful to read and add a safe CTP configuration/adaptor surface without connecting to a real broker.

**Architecture:** Phase 1.1 keeps the existing event journal but makes each paper demo run isolated by default, adds typed run metadata, and renders reports with summaries for Agent intent, risk, order, and trade sections. Phase 2 adds local YAML config models and a CTP adapter skeleton that validates required fields and exposes the broker method surface while refusing real runtime operations until the actual CTP integration is implemented.

**Tech Stack:** Python 3.11, Pydantic v2, Typer, PyYAML, pytest, local `TradingAgents` submodule.

---

## File Structure

- Modify `autotrading/reporting.py`: build readable Markdown/JSON reports with run summary and event-derived sections.
- Modify `autotrading/cli.py`: add isolated `paper-demo` run directories, `--run-id`, `--append`, `--action`, `--quantity`, and a `ctp doctor` command.
- Create `autotrading/config.py`: CTP config and risk config loading/validation.
- Create `autotrading/broker/ctp.py`: CTP adapter skeleton with validated config and explicit not-implemented runtime methods.
- Create `config/ctp.example.yml`: safe CTP config template with sample values.
- Create `config/risk.example.yml`: safe risk config template with no live defaults.
- Modify `.gitignore`: ignore local config files such as `config/*.local.yml`, `config/ctp.yml`, and `config/risk.yml`.
- Modify `README.md`: document improved paper demo and CTP config doctor.
- Tests:
  - Modify `tests/test_reporting_cli.py`
  - Create `tests/test_ctp_config.py`
  - Create `tests/test_ctp_adapter.py`

## Task 1: Improve Paper Demo Report

**Files:**
- Modify: `tests/test_reporting_cli.py`
- Modify: `autotrading/reporting.py`
- Modify: `autotrading/cli.py`

- [ ] **Step 1: Write failing report tests**

Add tests that assert `paper-demo` writes to a unique run directory by default, supports `--run-id`, and renders readable sections:

```python
def test_paper_demo_cli_writes_isolated_run_report(tmp_path):
    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "paper-demo",
            "--output-dir",
            str(tmp_path),
            "--run-id",
            "case-001",
            "--instrument-id",
            "UR609",
            "--price",
            "1888",
            "--action",
            "open-short",
            "--quantity",
            "2",
        ],
    )
    assert result.exit_code == 0
    run_dir = Path(tmp_path) / "case-001"
    report = run_dir / "reports" / "paper-UR609-paper.md"
    assert report.exists()
    text = report.read_text(encoding="utf-8")
    assert "纸交易演示" in text
    assert "open_short" in text
    assert "2 手" in text
    assert "未连接 CTP" in text
    assert (run_dir / "events.jsonl").exists()
```

- [ ] **Step 2: Run the focused test to verify it fails**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py::test_paper_demo_cli_writes_isolated_run_report -q
```

Expected: FAIL because the CLI has no `--run-id`, `--action`, or isolated run directory behavior.

- [ ] **Step 3: Implement readable reporting and isolated CLI runs**

Implement:

- `write_daily_report(..., run_id: str | None = None)` writes:
  - title
  - "纸交易演示，未连接 CTP"
  - summary table
  - Agent intent section
  - risk section
  - order section
  - trade section
  - raw event list
- `paper-demo` defaults to `run/paper-demo/<UTC timestamp>/`.
- `--run-id` sets deterministic child directory.
- `--append` allows writing directly into the supplied output directory for legacy behavior.
- `--action` accepts `open-long`, `open-short`, or `wait`.
- `--quantity` controls the demo quantity.

- [ ] **Step 4: Run report tests**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_reporting_cli.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/reporting.py autotrading/cli.py tests/test_reporting_cli.py
git commit -m "feat: improve paper demo reports"
```

## Task 2: Add CTP Config Models and Examples

**Files:**
- Create: `tests/test_ctp_config.py`
- Create: `autotrading/config.py`
- Create: `config/ctp.example.yml`
- Create: `config/risk.example.yml`
- Modify: `.gitignore`

- [ ] **Step 1: Write failing CTP config tests**

Create tests for loading a valid CTP config and rejecting missing required fields:

```python
def test_load_valid_ctp_config(tmp_path):
    path = tmp_path / "ctp.yml"
    path.write_text(
        """
mode: ctp_sim
broker_id: "9999"
investor_id: "demo_user"
password: "demo_password"
app_id: "simnow_client_test"
auth_code: "0000000000000000"
market_front: "tcp://180.168.146.187:10211"
trade_front: "tcp://180.168.146.187:10201"
product_info: "autotrading"
""".strip(),
        encoding="utf-8",
    )
    config = load_ctp_config(path)
    assert config.mode == RuntimeMode.CTP_SIM
    assert config.broker_id == "9999"
    assert config.safe_summary()["password"] == "***"


def test_ctp_config_requires_auth_code(tmp_path):
    path = tmp_path / "ctp.yml"
    path.write_text(
        """
mode: ctp_sim
broker_id: "9999"
investor_id: "demo_user"
password: "demo_password"
market_front: "tcp://md"
trade_front: "tcp://td"
""".strip(),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        load_ctp_config(path)
```

- [ ] **Step 2: Run config tests to verify they fail**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_config.py -q
```

Expected: FAIL because `autotrading.config` does not exist.

- [ ] **Step 3: Implement config models and examples**

Implement:

- `CtpConfig`
- `RiskConfig`
- `load_ctp_config(path)`
- `load_risk_config(path)`
- `safe_summary()` masking secrets
- example YAML files with sample values only
- `.gitignore` entries for local secret config

- [ ] **Step 4: Run config tests**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_config.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/config.py tests/test_ctp_config.py config/ctp.example.yml config/risk.example.yml .gitignore
git commit -m "feat: add CTP config validation"
```

## Task 3: Add CTP Adapter Skeleton and CLI Doctor

**Files:**
- Create: `tests/test_ctp_adapter.py`
- Modify: `tests/test_reporting_cli.py`
- Create: `autotrading/broker/ctp.py`
- Modify: `autotrading/cli.py`

- [ ] **Step 1: Write failing CTP adapter and CLI tests**

Create tests that instantiate the adapter and run `ctp doctor`:

```python
def test_ctp_adapter_exposes_validated_config(tmp_path):
    config = CtpConfig(...)
    adapter = CtpBrokerAdapter(config)
    assert adapter.config.broker_id == "9999"
    with pytest.raises(NotImplementedError, match="Phase 2"):
        adapter.connect()


def test_ctp_doctor_masks_secrets(tmp_path):
    result = runner.invoke(app, ["ctp", "doctor", "--config", str(path)])
    assert result.exit_code == 0
    assert "ctp config ok" in result.stdout
    assert "demo_password" not in result.stdout
    assert "***" in result.stdout
```

- [ ] **Step 2: Run focused tests to verify they fail**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_adapter.py tests/test_reporting_cli.py::test_ctp_doctor_masks_secrets -q
```

Expected: FAIL because the adapter and command do not exist.

- [ ] **Step 3: Implement adapter skeleton and CLI command**

Implement:

- `CtpBrokerAdapter`
- methods matching `BrokerAdapter`
- every runtime method raises `NotImplementedError("CTP runtime integration is not implemented in Phase 2")`
- `ctp doctor --config <path>` loads config and prints masked safe summary

- [ ] **Step 4: Run CTP tests**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_ctp_config.py tests/test_ctp_adapter.py tests/test_reporting_cli.py -q
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add autotrading/broker/ctp.py autotrading/cli.py tests/test_ctp_adapter.py tests/test_reporting_cli.py
git commit -m "feat: add CTP adapter skeleton"
```

## Task 4: Documentation and Full Verification

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Update README**

Document:

- New isolated paper demo output shape.
- `--run-id`, `--action`, `--quantity`, `--append`.
- `ctp doctor --config config/ctp.example.yml`.
- Reminder that example CTP config is sample credentials only.

- [ ] **Step 2: Run all verification**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest -q
./scripts/autotrading paper-demo --output-dir run/paper-demo --run-id smoke --instrument-id UR609 --price 1888 --action open-long --quantity 1
./scripts/autotrading ctp doctor --config config/ctp.example.yml
```

Expected:

- tests pass
- paper demo prints `paper demo complete`
- CTP doctor prints `ctp config ok` and masks secrets

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: document demo reports and CTP doctor"
```

## Self-Review Checklist

- Spec coverage: implements Phase 1.1 paper demo/report usability and Phase 2 CTP config/adaptor surface only.
- Scope guard: no real CTP login, no real account credentials, no live trading.
- Type consistency: CLI actions map to `FuturesAction`, CTP mode uses `RuntimeMode`, adapter uses existing `BrokerAdapter` shape.
