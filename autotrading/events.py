from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class EventType(StrEnum):
    MARKET = "market"
    MARKET_TICK = "market_tick"
    ACCOUNT = "account"
    POSITION = "position"
    CTP_CONNECTED = "ctp_connected"
    CTP_DISCONNECTED = "ctp_disconnected"
    CTP_RECONNECTED = "ctp_reconnected"
    ORDER = "order"
    ORDER_REJECTED = "order_rejected"
    TRADE = "trade"
    CANCEL_REJECTED = "cancel_rejected"
    AGENT_DECISION = "agent_decision"
    RISK_APPROVED = "risk_approved"
    RISK_REJECTED = "risk_rejected"
    RISK_COUNTER = "risk_counter"
    OPERATOR_COMMAND = "operator_command"
    DAEMON_STARTED = "daemon_started"
    DAEMON_STOPPED = "daemon_stopped"
    RUNTIME_ERROR = "runtime_error"
    REPORT_WRITTEN = "report_written"


class Event(BaseModel):
    event_id: str = Field(default_factory=lambda: uuid4().hex)
    type: EventType
    payload: dict[str, Any]
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
