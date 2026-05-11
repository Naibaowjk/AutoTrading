from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pathlib import Path

import typer

from autotrading.agents.tradingagents_bridge import convert_futures_intent
from autotrading.broker.paper import PaperBrokerAdapter
from autotrading.config import load_ctp_config
from autotrading.domain import AccountSnapshot
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.reporting import write_daily_report
from autotrading.risk import RiskGateway, RiskLimits
from tradingagents.futures_schemas import FuturesAction, FuturesOrderIntent

app = typer.Typer(help="AutoTrading CLI")
ctp_app = typer.Typer(help="CTP configuration and adapter commands")
app.add_typer(ctp_app, name="ctp")


class DemoAction(StrEnum):
    OPEN_LONG = "open-long"
    OPEN_SHORT = "open-short"
    WAIT = "wait"


@app.command()
def doctor() -> None:
    typer.echo("autotrading environment ok")


@ctp_app.command("doctor")
def ctp_doctor(config: Path = typer.Option(..., "--config", help="CTP YAML config path")) -> None:
    ctp_config = load_ctp_config(config)
    typer.echo("ctp config ok")
    for key, value in ctp_config.safe_summary().items():
        typer.echo(f"{key}: {value}")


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
        mode="paper",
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


if __name__ == "__main__":
    app()
