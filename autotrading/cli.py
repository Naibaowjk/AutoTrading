from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import typer

from autotrading.agents.tradingagents_bridge import convert_futures_intent
from autotrading.broker.paper import PaperBrokerAdapter
from autotrading.domain import AccountSnapshot
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.reporting import write_daily_report
from autotrading.risk import RiskGateway, RiskLimits
from tradingagents.futures_schemas import FuturesAction, FuturesOrderIntent

app = typer.Typer(help="AutoTrading CLI")


@app.command()
def doctor() -> None:
    typer.echo("autotrading environment ok")


@app.command("paper-demo")
def paper_demo(
    output_dir: Path = typer.Option(Path("run/paper-demo"), help="Output directory"),
    instrument_id: str = typer.Option("UR609", help="Urea futures contract"),
    price: str = typer.Option("1888", help="Paper last price"),
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    journal = JsonlEventJournal(output_dir / "events.jsonl")
    paper_price = Decimal(price)

    ta_intent = FuturesOrderIntent(
        instrument_id=instrument_id,
        action=FuturesAction.OPEN_LONG,
        quantity=1,
        limit_price=paper_price,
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
            max_long_qty=1,
            max_short_qty=1,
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
    if not risk_decision.approved:
        raise typer.Exit(code=2)

    broker = PaperBrokerAdapter(last_prices={instrument_id: paper_price})
    order = broker.submit_order(intent)
    journal.append(Event(type=EventType.ORDER, payload=order.model_dump(mode="json")))
    for trade in broker.query_trades():
        journal.append(Event(type=EventType.TRADE, payload=trade.model_dump(mode="json")))

    events = list(journal.read_all())
    outputs = write_daily_report(
        report_dir=output_dir / "reports",
        trading_day="paper",
        instrument_id=instrument_id,
        mode="paper",
        events=events,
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
    typer.echo(f"paper demo complete: {output_dir}")


if __name__ == "__main__":
    app()
