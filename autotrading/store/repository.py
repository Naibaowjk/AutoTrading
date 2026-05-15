from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

from autotrading.domain import AccountSnapshot, OrderStatus, RuntimeMode
from autotrading.events import Event, EventType
from autotrading.store.schema import connect_database


class TradingStore:
    def __init__(self, path: str | Path) -> None:
        self.connection = connect_database(path)

    def append_event(self, event: Event) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT OR IGNORE INTO event_log (
                    event_id,
                    type,
                    payload_json,
                    created_at
                ) VALUES (?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.type.value,
                    json.dumps(event.payload, default=str),
                    event.created_at.isoformat(),
                ),
            )

    def list_events(self, limit: int = 100) -> list[Event]:
        rows = self.connection.execute(
            """
            SELECT event_id, type, payload_json, created_at
            FROM event_log
            ORDER BY created_at DESC, event_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            Event(
                event_id=row["event_id"],
                type=EventType(row["type"]),
                payload=json.loads(row["payload_json"]),
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in rows
        ]

    def save_account_snapshot(self, account: AccountSnapshot) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO account_snapshots (
                    trading_day,
                    equity,
                    available,
                    margin_used,
                    daily_pnl,
                    mode
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    account.trading_day,
                    str(account.equity),
                    str(account.available),
                    str(account.margin_used),
                    str(account.daily_pnl),
                    account.mode.value,
                ),
            )

    def latest_account(self) -> AccountSnapshot | None:
        row = self.connection.execute(
            """
            SELECT trading_day, equity, available, margin_used, daily_pnl, mode
            FROM account_snapshots
            ORDER BY created_at DESC, id DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None

        return AccountSnapshot(
            trading_day=row["trading_day"],
            equity=Decimal(row["equity"]),
            available=Decimal(row["available"]),
            margin_used=Decimal(row["margin_used"]),
            daily_pnl=Decimal(row["daily_pnl"]),
            mode=RuntimeMode(row["mode"]),
        )

    def save_position_snapshot(self, position: Any) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO position_snapshots (
                    instrument_id,
                    long_qty,
                    short_qty,
                    long_available,
                    short_available,
                    long_avg_price,
                    short_avg_price
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    position.instrument_id,
                    position.long_qty,
                    position.short_qty,
                    position.long_available,
                    position.short_available,
                    str(position.long_avg_price) if position.long_avg_price is not None else None,
                    str(position.short_avg_price) if position.short_avg_price is not None else None,
                ),
            )

    def upsert_service_status(
        self,
        service_name: str,
        status: str,
        web_url: str | None,
        pid: int | None,
        last_error: str | None,
    ) -> None:
        updated_at = _utc_now()
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO service_status (
                    service_name,
                    status,
                    web_url,
                    pid,
                    last_error,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(service_name) DO UPDATE SET
                    status = excluded.status,
                    web_url = excluded.web_url,
                    pid = excluded.pid,
                    last_error = excluded.last_error,
                    updated_at = excluded.updated_at
                """,
                (service_name, status, web_url, pid, last_error, updated_at),
            )

    def get_service_status(self) -> dict[str, Any]:
        row = self.connection.execute(
            """
            SELECT service_name, status, web_url, pid, last_error, updated_at
            FROM service_status
            WHERE service_name = ?
            """,
            ("daemon",),
        ).fetchone()
        if row is None:
            return {"service_name": "daemon", "status": "stopped"}
        return dict(row)

    def upsert_order(self, order: dict[str, Any]) -> None:
        now = _utc_now()
        values = {
            "order_id": order["order_id"],
            "intent_id": order["intent_id"],
            "broker_order_ref": order.get("broker_order_ref"),
            "front_id": order.get("front_id"),
            "session_id": order.get("session_id"),
            "exchange_order_id": order.get("exchange_order_id"),
            "instrument_id": order["instrument_id"],
            "action": _enum_value(order["action"]),
            "direction": _enum_value(order["direction"]),
            "offset": _enum_value(order["offset"]),
            "quantity": order["quantity"],
            "filled_quantity": order.get("filled_quantity", 0),
            "order_type": _enum_value(order["order_type"]),
            "limit_price": _optional_text(order.get("limit_price")),
            "status": _enum_value(order["status"]),
            "reason": order["reason"],
            "created_at": _isoformat(order.get("created_at", now)),
            "updated_at": now,
        }

        with self.connection:
            self.connection.execute(
                """
                INSERT INTO orders (
                    order_id,
                    intent_id,
                    broker_order_ref,
                    front_id,
                    session_id,
                    exchange_order_id,
                    instrument_id,
                    action,
                    direction,
                    offset,
                    quantity,
                    filled_quantity,
                    order_type,
                    limit_price,
                    status,
                    reason,
                    created_at,
                    updated_at
                ) VALUES (
                    :order_id,
                    :intent_id,
                    :broker_order_ref,
                    :front_id,
                    :session_id,
                    :exchange_order_id,
                    :instrument_id,
                    :action,
                    :direction,
                    :offset,
                    :quantity,
                    :filled_quantity,
                    :order_type,
                    :limit_price,
                    :status,
                    :reason,
                    :created_at,
                    :updated_at
                )
                ON CONFLICT(order_id) DO UPDATE SET
                    intent_id = excluded.intent_id,
                    broker_order_ref = excluded.broker_order_ref,
                    front_id = excluded.front_id,
                    session_id = excluded.session_id,
                    exchange_order_id = excluded.exchange_order_id,
                    instrument_id = excluded.instrument_id,
                    action = excluded.action,
                    direction = excluded.direction,
                    offset = excluded.offset,
                    quantity = excluded.quantity,
                    filled_quantity = excluded.filled_quantity,
                    order_type = excluded.order_type,
                    limit_price = excluded.limit_price,
                    status = excluded.status,
                    reason = excluded.reason,
                    updated_at = excluded.updated_at
                """,
                values,
            )

    def list_open_orders(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT *
            FROM orders
            WHERE status IN (?, ?, ?)
            ORDER BY created_at ASC, order_id ASC
            """,
            (
                OrderStatus.SUBMITTED.value,
                OrderStatus.ACCEPTED.value,
                OrderStatus.PARTIALLY_FILLED.value,
            ),
        ).fetchall()
        return [dict(row) for row in rows]

    def create_operator_command(self, command_type: str, payload: dict[str, Any]) -> str:
        command_id = uuid4().hex
        now = _utc_now()
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO operator_commands (
                    command_id,
                    command_type,
                    payload_json,
                    status,
                    result_json,
                    created_at,
                    updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    command_id,
                    command_type,
                    json.dumps(payload, default=str),
                    "pending",
                    None,
                    now,
                    now,
                ),
            )
        return command_id

    def record_report(
        self,
        *,
        trading_day: str,
        instrument_id: str,
        report_type: str,
        markdown_path: str | Path,
        json_path: str | Path | None = None,
        run_id: str | None = None,
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO reports (
                    trading_day,
                    instrument_id,
                    report_type,
                    markdown_path,
                    json_path,
                    run_id
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    trading_day,
                    instrument_id,
                    report_type,
                    str(markdown_path),
                    str(json_path) if json_path is not None else None,
                    run_id,
                ),
            )

    def list_reports(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT *
            FROM reports
            ORDER BY created_at DESC, id DESC
            LIMIT 100
            """
        ).fetchall()
        return [dict(row) for row in rows]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _enum_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _isoformat(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)
