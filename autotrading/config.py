from __future__ import annotations

import os
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator

from autotrading.domain import RuntimeMode


class CtpConfig(BaseModel):
    mode: RuntimeMode
    broker_id: str = Field(min_length=1)
    investor_id: str = Field(min_length=1)
    password: str = Field(min_length=1)
    app_id: str = Field(min_length=1)
    auth_code: str = Field(min_length=1)
    market_front: str = Field(min_length=1)
    trade_front: str = Field(min_length=1)
    product_info: str | None = Field(default=None, max_length=10)
    flow_dir: str = Field(default="data/ctp-flow", min_length=1)
    query_timeout_seconds: int = Field(default=20, ge=1)
    settlement_confirm: bool = True

    @field_validator("mode")
    @classmethod
    def require_ctp_mode(cls, mode: RuntimeMode) -> RuntimeMode:
        if mode not in {RuntimeMode.CTP_SIM, RuntimeMode.LIVE}:
            raise ValueError("CTP config mode must be ctp_sim or live")
        return mode

    def safe_summary(self) -> dict[str, Any]:
        data = self.model_dump(mode="json")
        data["password"] = "***"
        data["auth_code"] = "***"
        return data


class RiskConfig(BaseModel):
    allowed_instruments: set[str] = Field(min_length=1)
    max_daily_loss: Decimal = Field(gt=Decimal("0"))
    max_long_qty: int = Field(ge=0)
    max_short_qty: int = Field(ge=0)
    max_margin_used: Decimal = Field(ge=Decimal("0"))
    max_orders_per_day: int = Field(ge=0)
    max_cancels_per_day: int = Field(default=0, ge=0)
    max_order_quantity: int = Field(default=1, ge=1)
    allow_open_orders: bool = True
    allow_close_orders: bool = True
    instrument_price_ticks: dict[str, Decimal] = Field(default_factory=dict)
    live_unlocked: bool = False


class LlmConfig(BaseModel):
    provider: str = Field(min_length=1)
    deep_model: str = Field(min_length=1)
    quick_model: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)
    base_url: str | None = None
    reasoning_effort: str | None = None
    timeout_seconds: int = Field(default=45, ge=1)
    max_retries: int = Field(default=1, ge=0)

    def resolve_api_key(self) -> str:
        value = os.getenv(self.api_key_env)
        if not value:
            raise ValueError(f"Missing required LLM API key env: {self.api_key_env}")
        return value


class RuntimeConfig(BaseModel):
    timezone: str = Field(default="Asia/Shanghai", min_length=1)
    daily_research_time: str = Field(default="08:30", min_length=1)
    intraday_trigger_interval_seconds: int = Field(default=60, ge=1)
    web_host: str = Field(default="127.0.0.1", min_length=1)
    web_port: int = Field(default=8765, ge=1, le=65535)
    log_dir: str = Field(default="logs", min_length=1)
    run_dir: str = Field(default="run/live", min_length=1)
    database_path: str = Field(default="data/autotrading.db", min_length=1)
    pid_dir: str = Field(default="data/daemon", min_length=1)
    daemon_log_dir: str = Field(default="logs", min_length=1)
    auto_open_web: bool = True
    enable_trading_controls: bool = True


class InstrumentConfig(BaseModel):
    profile: str = Field(min_length=1)
    exchange_id: str = Field(min_length=1)
    product_id: str = Field(min_length=1)
    instrument_id: str = Field(min_length=1)
    contract_multiplier: int = Field(gt=0)
    price_tick: Decimal = Field(gt=Decimal("0"))
    enabled: bool = True


def load_ctp_config(path: str | Path) -> CtpConfig:
    return CtpConfig.model_validate(_read_yaml(path))


def load_risk_config(path: str | Path) -> RiskConfig:
    return RiskConfig.model_validate(_read_yaml(path))


def load_llm_config(path: str | Path) -> LlmConfig:
    return LlmConfig.model_validate(_read_yaml(path))


def load_runtime_config(path: str | Path) -> RuntimeConfig:
    return RuntimeConfig.model_validate(_read_yaml(path))


def load_instrument_config(path: str | Path) -> InstrumentConfig:
    return InstrumentConfig.model_validate(_read_yaml(path))


def load_local_env_file(path: str | Path, *, override: bool = False) -> dict[str, str]:
    env_path = Path(path)
    if not env_path.exists():
        return {}

    loaded: dict[str, str] = {}
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = _strip_env_value(value.strip())
        if not key:
            continue
        if not override and os.getenv(key):
            continue
        os.environ[key] = value
        loaded[key] = value
    return loaded


def _read_yaml(path: str | Path) -> dict[str, Any]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Config file must contain a YAML mapping: {path}")
    return data


def _strip_env_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value
