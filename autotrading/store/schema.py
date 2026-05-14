from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS schema_version (
        version INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS event_log (
        event_id TEXT PRIMARY KEY,
        type TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS service_status (
        service_name TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        web_url TEXT,
        pid INTEGER,
        last_error TEXT,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS account_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trading_day TEXT NOT NULL,
        equity TEXT NOT NULL,
        available TEXT NOT NULL,
        margin_used TEXT NOT NULL,
        daily_pnl TEXT NOT NULL,
        mode TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS position_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        instrument_id TEXT NOT NULL,
        long_qty INTEGER NOT NULL,
        short_qty INTEGER NOT NULL,
        long_available INTEGER NOT NULL,
        short_available INTEGER NOT NULL,
        long_avg_price TEXT,
        short_avg_price TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS orders (
        order_id TEXT PRIMARY KEY,
        intent_id TEXT NOT NULL,
        broker_order_ref TEXT,
        front_id INTEGER,
        session_id INTEGER,
        exchange_order_id TEXT,
        instrument_id TEXT NOT NULL,
        action TEXT NOT NULL,
        direction TEXT NOT NULL,
        offset TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        filled_quantity INTEGER NOT NULL,
        order_type TEXT NOT NULL,
        limit_price TEXT,
        status TEXT NOT NULL,
        reason TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS trades (
        trade_id TEXT PRIMARY KEY,
        order_id TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        direction TEXT NOT NULL,
        offset TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        price TEXT NOT NULL,
        traded_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        trading_day TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        report_type TEXT NOT NULL,
        markdown_path TEXT NOT NULL,
        json_path TEXT,
        run_id TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS operator_commands (
        command_id TEXT PRIMARY KEY,
        command_type TEXT NOT NULL,
        payload_json TEXT NOT NULL,
        status TEXT NOT NULL,
        result_json TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS position_lots (
        lot_id TEXT PRIMARY KEY,
        instrument_id TEXT NOT NULL,
        direction TEXT NOT NULL,
        quantity INTEGER NOT NULL,
        open_price TEXT NOT NULL,
        open_time TEXT NOT NULL,
        source_trade_id TEXT NOT NULL,
        status TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS lot_metrics (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_id TEXT NOT NULL,
        instrument_id TEXT NOT NULL,
        last_price TEXT NOT NULL,
        unrealized_pnl TEXT NOT NULL,
        holding_seconds INTEGER NOT NULL,
        profit_seconds INTEGER NOT NULL,
        longest_profit_seconds INTEGER NOT NULL,
        max_unrealized_pnl TEXT NOT NULL,
        drawdown_from_max TEXT NOT NULL,
        marked_at TEXT NOT NULL
    )
    """,
]


def connect_database(path: str | Path) -> sqlite3.Connection:
    database_path = Path(path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    initialize_schema(connection)
    return connection


def initialize_schema(connection: sqlite3.Connection) -> None:
    with connection:
        for statement in SCHEMA_STATEMENTS:
            connection.execute(statement)

        count = connection.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0]
        if count == 0:
            connection.execute(
                "INSERT INTO schema_version (version) VALUES (?)",
                (SCHEMA_VERSION,),
            )
