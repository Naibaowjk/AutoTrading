from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import typer

from autotrading.agents.tradingagents_bridge import convert_futures_intent
from autotrading.broker.ctp import CtpBrokerAdapter
from autotrading.broker.paper import PaperBrokerAdapter
from autotrading.config import CtpConfig, load_ctp_config, load_risk_config
from autotrading.domain import AccountSnapshot, PositionSnapshot, RuntimeMode
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.logging_utils import configure_daily_file_logger
from autotrading.reporting import write_analysis_report, write_daily_report
from autotrading.risk import RiskGateway, RiskLimits
from tradingagents.futures.urea import (
    FuturesAccountContext,
    FuturesMarketSnapshot,
    UreaFundamentalSnapshot,
    build_urea_daily_analysis,
)
from tradingagents.futures_schemas import FuturesAction, FuturesOrderIntent

app = typer.Typer(help="AutoTrading CLI")
ctp_app = typer.Typer(help="CTP configuration and adapter commands")
app.add_typer(ctp_app, name="ctp")


class DemoAction(StrEnum):
    OPEN_LONG = "open-long"
    OPEN_SHORT = "open-short"
    WAIT = "wait"


class AccountSource(StrEnum):
    PAPER = "paper"
    CTP = "ctp"


@app.command()
def doctor() -> None:
    typer.echo("autotrading environment ok")


@ctp_app.command("doctor")
def ctp_doctor(config: Path = typer.Option(..., "--config", help="CTP YAML config path")) -> None:
    ctp_config = load_ctp_config(config)
    typer.echo("ctp config ok")
    for key, value in ctp_config.safe_summary().items():
        typer.echo(f"{key}: {value}")


@ctp_app.command("snapshot")
def ctp_snapshot(config: Path = typer.Option(..., "--config", help="CTP YAML config path")) -> None:
    def query(adapter: Any) -> tuple[AccountSnapshot, list[PositionSnapshot]]:
        return adapter.query_account(), adapter.query_positions()

    account, positions = _run_ctp_query(config, query)
    _print_account_snapshot(account)
    typer.echo("")
    _print_position_snapshots(positions)


@ctp_app.command("account")
def ctp_account(config: Path = typer.Option(..., "--config", help="CTP YAML config path")) -> None:
    account = _run_ctp_query(config, lambda adapter: adapter.query_account())
    _print_account_snapshot(account)


@ctp_app.command("positions")
def ctp_positions(config: Path = typer.Option(..., "--config", help="CTP YAML config path")) -> None:
    positions = _run_ctp_query(config, lambda adapter: adapter.query_positions())
    _print_position_snapshots(positions)


@app.command("daily-analysis")
def daily_analysis(
    output_dir: Path = typer.Option(Path("run/daily-analysis"), help="Output directory"),
    log_dir: Path = typer.Option(Path("logs"), help="Daily log directory"),
    run_id: str | None = typer.Option(None, help="Run id. Defaults to Asia/Shanghai timestamp."),
    append: bool = typer.Option(False, help="Append directly into output-dir instead of creating a child run directory."),
    trading_day: str | None = typer.Option(None, help="Trading day in YYYY-MM-DD. Defaults to Asia/Shanghai today."),
    instrument_id: str = typer.Option("UR609", help="Urea futures contract"),
    price: str = typer.Option(..., "--price", help="Required latest futures price input; no default market price is assumed"),
    previous_close: str | None = typer.Option(None, help="Previous close price"),
    spot_price: str | None = typer.Option(None, help="Urea spot price input"),
    basis: str | None = typer.Option(None, help="Spot minus futures basis input"),
    account_source: AccountSource = typer.Option(AccountSource.PAPER, help="Account snapshot source"),
    ctp_config: Path = typer.Option(Path("config/ctp.yml"), help="CTP config used when account-source=ctp"),
    risk_config: Path = typer.Option(Path("config/risk.yml"), help="Risk config path"),
) -> None:
    local_day = trading_day or _today_shanghai()
    actual_run_id = run_id or datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%dT%H%M%S%z")
    run_dir = output_dir if append else output_dir / actual_run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    logger = configure_daily_file_logger(log_dir=log_dir, trading_day=local_day)
    logger.info(
        "daily-analysis start run_id=%s instrument_id=%s account_source=%s market_source=manual price=%s",
        actual_run_id,
        instrument_id,
        account_source,
        price,
    )
    journal = JsonlEventJournal(run_dir / "events.jsonl")

    account, positions = _load_analysis_account_context(
        account_source=account_source,
        ctp_config_path=ctp_config,
        logger=logger,
    )
    journal.append(Event(type=EventType.ACCOUNT, payload=account.model_dump(mode="json")))
    for position in positions:
        journal.append(Event(type=EventType.POSITION, payload=position.model_dump(mode="json")))

    market = FuturesMarketSnapshot(
        instrument_id=instrument_id,
        trading_day=local_day,
        last_price=Decimal(price),
        previous_close=_optional_decimal(previous_close),
        spot_price=_optional_decimal(spot_price),
        basis=_optional_decimal(basis),
        data_source=_analysis_data_source(previous_close, spot_price, basis),
    )
    journal.append(Event(type=EventType.MARKET, payload=market.model_dump(mode="json")))

    position_context = _position_context_for_instrument(positions, instrument_id)
    analysis_account = FuturesAccountContext(
        equity=account.equity,
        available=account.available,
        margin_used=account.margin_used,
        daily_pnl=account.daily_pnl,
        long_qty=position_context.long_qty,
        short_qty=position_context.short_qty,
    )
    fundamentals = UreaFundamentalSnapshot(
        risk_notes=[
            "程序化交易报备未完成前，本系统仅输出分析，禁止自动下单。",
            "当前 CLI 只生成订单意图和风控记录，不发送 CTP 报单请求。",
        ],
    )
    analysis_report = build_urea_daily_analysis(
        market=market,
        account=analysis_account,
        fundamentals=fundamentals,
    )
    runtime_intent = convert_futures_intent(analysis_report.order_intent, source="tradingagents_urea_daily")
    journal.append(Event(type=EventType.AGENT_DECISION, payload=runtime_intent.model_dump(mode="json")))

    limits = _load_risk_limits(risk_config)
    risk_decision = RiskGateway(limits).evaluate(
        runtime_intent,
        account=account,
        current_long_qty=position_context.long_qty,
        current_short_qty=position_context.short_qty,
        orders_today=0,
        cancels_today=0,
        mode=account.mode.value,
        session_is_open=True,
    )
    journal.append(
        Event(
            type=EventType.RISK_APPROVED if risk_decision.approved else EventType.RISK_REJECTED,
            payload=risk_decision.model_dump(mode="json"),
        )
    )

    events = list(journal.read_all())
    outputs = write_analysis_report(
        report_dir=run_dir / "reports",
        report=analysis_report,
        events=events,
        run_id=actual_run_id,
    )
    journal.append(
        Event(
            type=EventType.REPORT_WRITTEN,
            payload={
                "markdown_path": str(outputs.markdown_path),
                "json_path": str(outputs.json_path),
            },
        )
    )
    logger.info("daily-analysis complete report=%s json=%s", outputs.markdown_path, outputs.json_path)
    typer.echo(f"daily analysis complete: {run_dir}")
    typer.echo(f"report: {outputs.markdown_path}")
    typer.echo(f"log: {Path(log_dir) / (local_day + '.log')}")


@app.command("paper-demo")
def paper_demo(
    output_dir: Path = typer.Option(Path("run/paper-demo"), help="Output directory"),
    run_id: str | None = typer.Option(None, help="Run id. Defaults to UTC timestamp."),
    append: bool = typer.Option(False, help="Append directly into output-dir instead of creating a child run directory."),
    instrument_id: str = typer.Option("UR609", help="Urea futures contract"),
    price: str = typer.Option("1888", help="Paper last price"),
    action: DemoAction = typer.Option(DemoAction.OPEN_LONG, help="Demo action"),
    quantity: int = typer.Option(1, min=1, help="Demo quantity in hands"),
) -> None:
    actual_run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = output_dir if append else output_dir / actual_run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    journal = JsonlEventJournal(run_dir / "events.jsonl")
    paper_price = Decimal(price)

    futures_action = {
        DemoAction.OPEN_LONG: FuturesAction.OPEN_LONG,
        DemoAction.OPEN_SHORT: FuturesAction.OPEN_SHORT,
        DemoAction.WAIT: FuturesAction.WAIT,
    }[action]
    ta_intent = FuturesOrderIntent(
        instrument_id=instrument_id,
        action=futures_action,
        quantity=quantity,
        limit_price=paper_price if futures_action != FuturesAction.WAIT else None,
        confidence=0.5,
        reason="phase 1 paper demo intent",
    )
    intent = convert_futures_intent(ta_intent, source="paper_demo")
    decision_event = Event(type=EventType.AGENT_DECISION, payload=intent.model_dump(mode="json"))
    journal.append(decision_event)

    account = AccountSnapshot(
        trading_day="paper",
        equity=Decimal("100000"),
        available=Decimal("100000"),
        margin_used=Decimal("0"),
        daily_pnl=Decimal("0"),
    )
    risk = RiskGateway(
        RiskLimits(
            max_daily_loss=Decimal("500"),
            max_long_qty=max(quantity, 1),
            max_short_qty=max(quantity, 1),
            max_margin_used=Decimal("10000"),
            max_orders_per_day=3,
            max_order_quantity=max(quantity, 1),
            live_unlocked=False,
            allowed_instruments={instrument_id},
        )
    )
    risk_decision = risk.evaluate(
        intent,
        account=account,
        current_long_qty=0,
        current_short_qty=0,
        orders_today=0,
        cancels_today=0,
        mode="paper",
        session_is_open=True,
    )
    journal.append(
        Event(
            type=EventType.RISK_APPROVED if risk_decision.approved else EventType.RISK_REJECTED,
            payload=risk_decision.model_dump(mode="json"),
        )
    )
    if not risk_decision.approved or futures_action == FuturesAction.WAIT:
        events = list(journal.read_all())
        outputs = write_daily_report(
            report_dir=run_dir / "reports",
            trading_day="paper",
            instrument_id=instrument_id,
            mode="paper",
            events=events,
            run_id=actual_run_id,
        )
        journal.append(
            Event(
                type=EventType.REPORT_WRITTEN,
                payload={
                    "markdown_path": str(outputs.markdown_path),
                    "json_path": str(outputs.json_path),
                },
            )
        )
        typer.echo(f"paper demo complete: {run_dir}")
        if not risk_decision.approved:
            raise typer.Exit(code=2)
        return

    broker = PaperBrokerAdapter(last_prices={instrument_id: paper_price})
    order = broker.submit_order(intent)
    journal.append(Event(type=EventType.ORDER, payload=order.model_dump(mode="json")))
    for trade in broker.query_trades():
        journal.append(Event(type=EventType.TRADE, payload=trade.model_dump(mode="json")))

    events = list(journal.read_all())
    outputs = write_daily_report(
        report_dir=run_dir / "reports",
        trading_day="paper",
        instrument_id=instrument_id,
        mode="paper",
        events=events,
        run_id=actual_run_id,
    )
    journal.append(
        Event(
            type=EventType.REPORT_WRITTEN,
            payload={
                "markdown_path": str(outputs.markdown_path),
                "json_path": str(outputs.json_path),
            },
        )
    )
    typer.echo(f"paper demo complete: {run_dir}")


def _make_ctp_adapter(config: CtpConfig) -> CtpBrokerAdapter:
    return CtpBrokerAdapter(config)


def _run_ctp_query(config_path: Path, query: Any) -> Any:
    ctp_config = load_ctp_config(config_path)
    adapter = _make_ctp_adapter(ctp_config)
    adapter.connect()
    try:
        return query(adapter)
    finally:
        adapter.disconnect()


def _print_account_snapshot(account: AccountSnapshot) -> None:
    typer.echo("资金账户")
    typer.echo(f"交易日: {account.trading_day}")
    typer.echo(f"模式: {account.mode}")
    typer.echo(f"权益: {_format_decimal(account.equity)}")
    typer.echo(f"可用资金: {_format_decimal(account.available)}")
    typer.echo(f"占用保证金: {_format_decimal(account.margin_used)}")
    typer.echo(f"当日盈亏: {_format_decimal(account.daily_pnl)}")


def _print_position_snapshots(positions: list[PositionSnapshot]) -> None:
    typer.echo("持仓")
    if not positions:
        typer.echo("无持仓")
        return
    typer.echo("合约 | 多头 | 空头 | 多头可用 | 空头可用 | 多头均价 | 空头均价")
    for position in positions:
        typer.echo(
            " | ".join(
                [
                    position.instrument_id,
                    str(position.long_qty),
                    str(position.short_qty),
                    str(position.long_available),
                    str(position.short_available),
                    _format_decimal(position.long_avg_price),
                    _format_decimal(position.short_avg_price),
                ]
            )
        )


def _format_decimal(value: Decimal | None) -> str:
    if value is None:
        return "-"
    return str(value)


def _today_shanghai() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")


def _optional_decimal(value: str | None) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(value)


def _analysis_data_source(previous_close: str | None, spot_price: str | None, basis: str | None) -> str:
    sources = ["manual"]
    if previous_close is not None:
        sources.append("previous_close")
    if spot_price is not None:
        sources.append("spot")
    if basis is not None:
        sources.append("basis")
    return "+".join(sources)


def _load_analysis_account_context(
    *,
    account_source: AccountSource,
    ctp_config_path: Path,
    logger: Any,
) -> tuple[AccountSnapshot, list[PositionSnapshot]]:
    if account_source == AccountSource.CTP:
        logger.info("querying CTP account snapshot config=%s", ctp_config_path)
        return _run_ctp_query(ctp_config_path, lambda adapter: (adapter.query_account(), adapter.query_positions()))
    logger.info("using paper account snapshot")
    return (
        AccountSnapshot(
            trading_day="paper",
            equity=Decimal("100000"),
            available=Decimal("100000"),
            margin_used=Decimal("0"),
            daily_pnl=Decimal("0"),
            mode=RuntimeMode.PAPER,
        ),
        [],
    )


def _position_context_for_instrument(
    positions: list[PositionSnapshot],
    instrument_id: str,
) -> PositionSnapshot:
    for position in positions:
        if position.instrument_id == instrument_id:
            return position
    return PositionSnapshot(instrument_id=instrument_id)


def _load_risk_limits(path: Path) -> RiskLimits:
    config = load_risk_config(path)
    return RiskLimits(
        max_daily_loss=config.max_daily_loss,
        max_long_qty=config.max_long_qty,
        max_short_qty=config.max_short_qty,
        max_margin_used=config.max_margin_used,
        max_orders_per_day=config.max_orders_per_day,
        max_cancels_per_day=config.max_cancels_per_day,
        max_order_quantity=config.max_order_quantity,
        allow_open_orders=config.allow_open_orders,
        allow_close_orders=config.allow_close_orders,
        instrument_price_ticks=config.instrument_price_ticks,
        live_unlocked=config.live_unlocked,
        allowed_instruments=config.allowed_instruments,
    )


if __name__ == "__main__":
    app()
