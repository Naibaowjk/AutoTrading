# Phase 1A 凭据、配置与运行基础 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 建立不会泄露敏感信息的配置体系，让项目能稳定加载 LLM、运行时和品种配置，并兼容用户当前提供的本地 Google/Gemini key。

**Architecture:** 保留现有 `autotrading.config` 作为统一配置入口，新增 LLM、Runtime、Instrument 三类配置模型。`scripts/autotrading` 在不覆盖现有环境变量的前提下，从本地忽略文件 `api_key` 注入 `GOOGLE_API_KEY`，这样用户给出的 key 能“保留好”但不会被提交到仓库。

**Tech Stack:** Python 3.11, Pydantic v2, PyYAML, Bash, pytest.

---

## File Structure

- Modify `.gitignore`: 明确忽略 `api_key`。
- Modify `scripts/autotrading`: 在执行 CLI 前按需加载 `GOOGLE_API_KEY`。
- Modify `autotrading/config.py`: 增加 `LlmConfig`、`RuntimeConfig`、`InstrumentConfig` 与对应加载函数。
- Create `config/llm.example.yml`: Google/Gemini 首个 provider 示例。
- Create `config/runtime.example.yml`: 调度器、日志、网页端口配置示例。
- Create `config/instruments/urea.example.yml`: 尿素 profile 配置示例。
- Create `tests/test_llm_config.py`: LLM 配置与密钥解析测试。
- Create `tests/test_runtime_config.py`: Runtime / Instrument 配置测试。
- Modify `README.md`: 中文说明本地 key 的安全放置方式与配置文件拷贝方式。

### Task 1: 先把敏感 key 留在本地，永不提交

**Files:**
- Modify: `.gitignore`
- Modify: `scripts/autotrading`
- Test: shell verification only

- [ ] **Step 1: 扩充 `.gitignore`**

加入：

```gitignore
api_key
```

- [ ] **Step 2: 在脚本里按需注入 `GOOGLE_API_KEY`**

在 `scripts/autotrading` 的 `cd "$ROOT_DIR"` 之前加入：

```bash
if [ -z "${GOOGLE_API_KEY:-}" ] && [ -f "$ROOT_DIR/api_key" ]; then
  export GOOGLE_API_KEY="$(tr -d '\r\n' < "$ROOT_DIR/api_key")"
fi
```

必须满足：

- 如果用户已经显式设置了 `GOOGLE_API_KEY`，脚本不得覆盖。
- `api_key` 文件只作为本地 fallback。
- 该文件永远不能进入 git。

- [ ] **Step 3: 验证忽略规则**

Run:

```bash
git check-ignore -v api_key
```

Expected:

```text
.gitignore:<line>:api_key    api_key
```

- [ ] **Step 4: 提交**

```bash
git add .gitignore scripts/autotrading
git commit -m "chore: protect local llm api key handling"
```

### Task 2: 增加 LLM 配置模型与密钥解析

**Files:**
- Modify: `autotrading/config.py`
- Create: `tests/test_llm_config.py`

- [ ] **Step 1: 写失败测试**

```python
from pathlib import Path

import pytest

from autotrading.config import load_llm_config


def test_load_llm_config_supports_google_provider(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "llm.yml"
    path.write_text(
        "\n".join(
            [
                "provider: google",
                "deep_model: gemini-2.5-pro",
                "quick_model: gemini-2.5-flash",
                "api_key_env: GOOGLE_API_KEY",
                "base_url: null",
                "reasoning_effort: high",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("GOOGLE_API_KEY", "local-test-key")

    config = load_llm_config(path)

    assert config.provider == "google"
    assert config.resolve_api_key() == "local-test-key"
    assert config.deep_model == "gemini-2.5-pro"


def test_llm_config_raises_clear_error_when_env_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "llm.yml"
    path.write_text(
        "\n".join(
            [
                "provider: google",
                "deep_model: gemini-2.5-pro",
                "quick_model: gemini-2.5-flash",
                "api_key_env: GOOGLE_API_KEY",
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    config = load_llm_config(path)

    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        config.resolve_api_key()
```

- [ ] **Step 2: 跑测试确认失败**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_llm_config.py -q
```

Expected: FAIL because `load_llm_config` and `LlmConfig` do not exist.

- [ ] **Step 3: 实现最小 LLM 配置**

在 `autotrading/config.py` 新增：

```python
import os


class LlmConfig(BaseModel):
    provider: str = Field(min_length=1)
    deep_model: str = Field(min_length=1)
    quick_model: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)
    base_url: str | None = None
    reasoning_effort: str | None = None

    def resolve_api_key(self) -> str:
        value = os.getenv(self.api_key_env)
        if not value:
            raise ValueError(f"Missing required LLM API key env: {self.api_key_env}")
        return value


def load_llm_config(path: str | Path) -> LlmConfig:
    return LlmConfig.model_validate(_read_yaml(path))
```

- [ ] **Step 4: 跑测试确认通过**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_llm_config.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add autotrading/config.py tests/test_llm_config.py
git commit -m "feat: add llm runtime configuration"
```

### Task 3: 增加 Runtime 与 Instrument 配置模型

**Files:**
- Modify: `autotrading/config.py`
- Create: `tests/test_runtime_config.py`

- [ ] **Step 1: 写失败测试**

```python
from decimal import Decimal
from pathlib import Path

from autotrading.config import load_instrument_config, load_runtime_config


def test_load_runtime_config(tmp_path: Path) -> None:
    path = tmp_path / "runtime.yml"
    path.write_text(
        "\n".join(
            [
                "timezone: Asia/Shanghai",
                "daily_research_time: '08:30'",
                "intraday_trigger_interval_seconds: 60",
                "web_host: 127.0.0.1",
                "web_port: 8765",
                "log_dir: logs",
                "run_dir: run/live",
            ]
        ),
        encoding="utf-8",
    )

    config = load_runtime_config(path)

    assert config.timezone == "Asia/Shanghai"
    assert config.web_port == 8765
    assert config.intraday_trigger_interval_seconds == 60


def test_load_instrument_config_for_urea(tmp_path: Path) -> None:
    path = tmp_path / "urea.yml"
    path.write_text(
        "\n".join(
            [
                "profile: urea",
                "exchange_id: CZCE",
                "product_id: UR",
                "instrument_id: UR609",
                "contract_multiplier: 20",
                "price_tick: '1'",
                "enabled: true",
            ]
        ),
        encoding="utf-8",
    )

    config = load_instrument_config(path)

    assert config.profile == "urea"
    assert config.exchange_id == "CZCE"
    assert config.price_tick == Decimal("1")
```

- [ ] **Step 2: 跑测试确认失败**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_config.py -q
```

Expected: FAIL because `RuntimeConfig`, `InstrumentConfig`, and loaders do not exist.

- [ ] **Step 3: 实现最小配置模型**

在 `autotrading/config.py` 新增：

```python
class RuntimeConfig(BaseModel):
    timezone: str = Field(default="Asia/Shanghai", min_length=1)
    daily_research_time: str = Field(default="08:30", min_length=1)
    intraday_trigger_interval_seconds: int = Field(default=60, ge=1)
    web_host: str = Field(default="127.0.0.1", min_length=1)
    web_port: int = Field(default=8765, ge=1, le=65535)
    log_dir: str = Field(default="logs", min_length=1)
    run_dir: str = Field(default="run/live", min_length=1)


class InstrumentConfig(BaseModel):
    profile: str = Field(min_length=1)
    exchange_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    instrument_id: str = Field(min_length=1)
    contract_multiplier: int = Field(gt=0)
    price_tick: Decimal = Field(gt=Decimal("0"))
    enabled: bool = True


def load_runtime_config(path: str | Path) -> RuntimeConfig:
    return RuntimeConfig.model_validate(_read_yaml(path))


def load_instrument_config(path: str | Path) -> InstrumentConfig:
    return InstrumentConfig.model_validate(_read_yaml(path))
```

- [ ] **Step 4: 跑测试确认通过**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_runtime_config.py -q
```

Expected: PASS.

- [ ] **Step 5: 提交**

```bash
git add autotrading/config.py tests/test_runtime_config.py
git commit -m "feat: add runtime and instrument configs"
```

### Task 4: 增加示例配置文件

**Files:**
- Create: `config/llm.example.yml`
- Create: `config/runtime.example.yml`
- Create: `config/instruments/urea.example.yml`

- [ ] **Step 1: 新建 LLM 示例**

```yaml
provider: google
deep_model: gemini-2.5-pro
quick_model: gemini-2.5-flash
api_key_env: GOOGLE_API_KEY
base_url: null
reasoning_effort: high
```

- [ ] **Step 2: 新建 Runtime 示例**

```yaml
timezone: Asia/Shanghai
daily_research_time: "08:30"
intraday_trigger_interval_seconds: 60
web_host: "127.0.0.1"
web_port: 8765
log_dir: "logs"
run_dir: "run/live"
```

- [ ] **Step 3: 新建尿素 Instrument 示例**

```yaml
profile: urea
exchange_id: CZCE
product_id: UR
instrument_id: UR609
contract_multiplier: 20
price_tick: "1"
enabled: true
```

- [ ] **Step 4: 用现有加载函数做 smoke check**

Run:

```bash
/opt/miniconda3/bin/conda run -n autotrading python - <<'PY'
from autotrading.config import load_instrument_config, load_llm_config, load_runtime_config

print(load_llm_config("config/llm.example.yml").provider)
print(load_runtime_config("config/runtime.example.yml").web_port)
print(load_instrument_config("config/instruments/urea.example.yml").instrument_id)
PY
```

Expected:

```text
google
8765
UR609
```

- [ ] **Step 5: 提交**

```bash
git add config/llm.example.yml config/runtime.example.yml config/instruments/urea.example.yml
git commit -m "docs: add runtime llm and instrument config examples"
```

### Task 5: README 写清楚本地 key 和配置准备

**Files:**
- Modify: `README.md`

- [ ] **Step 1: 增加凭据说明**

写入中文说明：

```markdown
### LLM 凭据

首版示例默认使用 Google/Gemini provider。

1. 将本地 key 放在仓库根目录 `api_key` 文件中，或自行导出 `GOOGLE_API_KEY`。
2. `api_key` 已被 `.gitignore` 忽略，不会进入 git。
3. `./scripts/autotrading` 会在 `GOOGLE_API_KEY` 未设置时，从本地 `api_key` 自动加载。
```

- [ ] **Step 2: 增加配置拷贝说明**

```bash
cp config/llm.example.yml config/llm.yml
cp config/runtime.example.yml config/runtime.yml
mkdir -p config/instruments
cp config/instruments/urea.example.yml config/instruments/urea.yml
```

- [ ] **Step 3: 提交**

```bash
git add README.md
git commit -m "docs: explain local llm credentials and configs"
```

### Task 6: 1A 总验证

**Files:**
- No direct code edits.

- [ ] **Step 1: 跑配置相关测试**

```bash
/opt/miniconda3/bin/conda run -n autotrading python -m pytest tests/test_llm_config.py tests/test_runtime_config.py tests/test_ctp_config.py -q
```

Expected: PASS.

- [ ] **Step 2: 验证脚本不会泄露 key**

Run:

```bash
./scripts/autotrading doctor
git status --short
```

Expected:

- CLI 可正常执行。
- `api_key` 仍保持 ignored，不出现在待提交文件中。
