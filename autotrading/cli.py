from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from zoneinfo import ZoneInfo

import typer

from autotrading.agents.tradingagents_bridge import convert_futures_intent
from autotrading.broker.ctp import CtpBrokerAdapter
from autotrading.broker.paper import PaperBrokerAdapter
from autotrading.config import (
    CtpConfig,
    InstrumentConfig,
    LlmConfig,
    RuntimeConfig,
    load_ctp_config,
    load_instrument_config,
    load_llm_config,
    load_local_env_file,
    load_risk_config,
    load_runtime_config,
)
from autotrading.domain import AccountSnapshot, MarketTickSnapshot, PositionSnapshot, RuntimeMode
from autotrading.events import Event, EventType
from autotrading.journal import JsonlEventJournal
from autotrading.logging_utils import configure_daily_file_logger
from autotrading.reporting import write_analysis_report, write_daily_report
from autotrading.risk import RiskGateway, RiskLimits
from autotrading.runtime.orchestrator import RuntimeOrchestrator
from autotrading.web.app import create_status_app
from tradingagents.futures.daily_graph import FuturesDailyDecision
from tradingagents.futures.intraday_graph import run_intraday_futures_graph
from tradingagents.futures.models import FuturesInstrumentProfile, FuturesMarketContext
from tradingagents.futures.multi_agent_graph import run_multi_agent_daily_futures_graph
from tradingagents.futures.profiles import load_profile
from tradingagents.futures.urea import (
    FuturesAccountContext,
    FuturesMarketSnapshot,
    UreaFundamentalSnapshot,
    UreaDailyAnalysisReport,
    build_urea_daily_analysis,
)
from tradingagents.llm_clients import create_llm_client
from tradingagents.futures_schemas import FuturesAction, FuturesOrderIntent

app = typer.Typer(help="AutoTrading CLI")
ctp_app = typer.Typer(help="CTP configuration and adapter commands")
daemon_app = typer.Typer(help="Background daemon commands")
app.add_typer(ctp_app, name="ctp")
app.add_typer(daemon_app, name="daemon")


class DemoAction(StrEnum):
    OPEN_LONG = "open-long"
    OPEN_SHORT = "open-short"
    WAIT = "wait"


class AccountSource(StrEnum):
    PAPER = "paper"
    CTP = "ctp"


class MarketSource(StrEnum):
    CTP = "ctp"
    MANUAL = "manual"


@app.command()
def doctor() -> None:
    typer.echo("autotrading environment ok")


@app.command("llm-doctor")
def llm_doctor(config: Path = typer.Option(Path("config/llm.yml"), "--config", help="LLM YAML config path")) -> None:
    try:
        llm_config = load_llm_config(config)
    except Exception as exc:
        typer.echo("llm config failed")
        typer.echo(f"config: {config}")
        typer.echo(f"error: {_text_preview(exc, limit=500)}")
        raise typer.Exit(code=1) from exc

    try:
        deep_llm, _quick_llm = _create_llms(llm_config)
        response = deep_llm.invoke("ping")
    except Exception as exc:
        typer.echo("llm config failed")
        typer.echo(f"provider: {llm_config.provider}")
        typer.echo(f"deep_model: {llm_config.deep_model}")
        typer.echo(f"error: {_text_preview(exc, limit=500)}")
        raise typer.Exit(code=1) from exc

    typer.echo("llm config ok")
    typer.echo(f"provider: {llm_config.provider}")
    typer.echo(f"deep_model: {llm_config.deep_model}")
    typer.echo(f"response: {_text_preview(getattr(response, 'content', response))}")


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


@ctp_app.command("quote")
def ctp_quote(
    config: Path = typer.Option(..., "--config", help="CTP YAML config path"),
    instrument_id: str = typer.Option(..., "--instrument-id", help="Instrument id, for example UR609"),
) -> None:
    ctp_config = load_ctp_config(config)
    adapter = _make_ctp_adapter(ctp_config)
    try:
        adapter.subscribe_market_data([instrument_id])
        tick = _wait_for_latest_tick(adapter, instrument_id, timeout_seconds=ctp_config.query_timeout_seconds)
    except Exception as exc:
        typer.echo("ctp quote failed")
        typer.echo(f"error: {_text_preview(exc, limit=500)}")
        raise typer.Exit(code=1)
    finally:
        adapter.disconnect()
    _print_market_tick(tick)


@daemon_app.command("status")
def daemon_status(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    status = DaemonManager(runtime).status()
    typer.echo(f"status: {status.status}")
    typer.echo(f"pid: {status.pid or '-'}")
    typer.echo(f"web: {status.web_url}")
    if status.last_error:
        typer.echo(f"last_error: {status.last_error}")


@daemon_app.command("start")
def daemon_start(
    runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path"),
    no_open: bool = typer.Option(False, "--no-open", help="Do not open browser"),
) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    status = DaemonManager(runtime).start(runtime_config, no_open=no_open)
    typer.echo(f"status: {status.status}")
    typer.echo(f"web: {status.web_url}")


@daemon_app.command("stop")
def daemon_stop(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    status = DaemonManager(runtime).stop()
    typer.echo(f"status: {status.status}")


@daemon_app.command("restart")
def daemon_restart(
    runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path"),
    no_open: bool = typer.Option(False, "--no-open", help="Do not open browser"),
) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    manager.stop()
    status = manager.start(runtime_config, no_open=no_open)
    typer.echo(f"status: {status.status}")
    typer.echo(f"web: {status.web_url}")


@daemon_app.command("open")
def daemon_open(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    manager.open_web()
    typer.echo(f"web: {manager.status().web_url}")


@daemon_app.command("logs")
def daemon_logs(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    log_path = Path(runtime.daemon_log_dir) / "daemon.out.log"
    typer.echo(f"log: {log_path}")
    if log_path.exists():
        typer.echo(log_path.read_text(encoding="utf-8")[-4000:])


@daemon_app.command("install")
def daemon_install(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    plist_dir = Path.home() / "Library" / "LaunchAgents"
    plist_dir.mkdir(parents=True, exist_ok=True)
    plist_path = plist_dir / "com.autotrading.daemon.plist"
    plist_path.write_text(manager.render_launchd_plist(runtime_config_path=runtime_config), encoding="utf-8")
    typer.echo(f"installed: {plist_path}")


@daemon_app.command("uninstall")
def daemon_uninstall() -> None:
    plist_path = Path.home() / "Library" / "LaunchAgents" / "com.autotrading.daemon.plist"
    if plist_path.exists():
        plist_path.unlink()
    typer.echo(f"removed: {plist_path}")


@daemon_app.command("foreground")
def daemon_foreground(runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path")) -> None:
    runtime = load_runtime_config(runtime_config)
    ctp = load_ctp_config(Path("config/ctp.yml"))
    llm = load_llm_config(Path("config/llm.yml"))
    instrument = load_instrument_config(Path("config/instruments/urea.yml"))
    risk_config = Path("config/risk.yml")
    from autotrading.runtime.daemon import DaemonApp
    from autotrading.runtime.daemon_manager import DaemonManager

    manager = DaemonManager(runtime)
    manager.write_pid()
    daemon = DaemonApp(
        runtime=runtime,
        broker_factory=lambda: _make_ctp_adapter(ctp),
        llm_factory=lambda: _create_llms(llm),
    )
    daemon.initialize()
    daemon.start_web_server()
    try:
        daemon.connect_broker(instrument=instrument)
        _attach_daemon_simnow_loop(
            daemon=daemon,
            instrument=instrument,
            ctp=ctp,
            risk_config=risk_config,
        )
    except Exception as exc:
        daemon.state.last_error = str(exc)
        daemon.store.upsert_service_status(
            service_name="daemon",
            status="initializing",
            web_url=daemon.paths.web_url,
            pid=None,
            last_error=str(exc),
        )
        daemon.store.append_event(
            Event(
                type=EventType.RUNTIME_ERROR,
                payload={"stage": "daemon_connect_broker", "error": str(exc)},
            )
        )
    daemon.run_forever()


@daemon_app.command("ingest-history")
def daemon_ingest_history(
    runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path"),
) -> None:
    runtime = load_runtime_config(runtime_config)
    from autotrading.store.ingest import ingest_run_history
    from autotrading.store.repository import TradingStore

    count = ingest_run_history(root=runtime.run_dir, store=TradingStore(runtime.database_path))
    typer.echo(f"ingested events: {count}")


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


@app.command("agent-smoke")
def agent_smoke(
    output_dir: Path = typer.Option(Path("run/agent-smoke"), help="Output directory"),
    llm_config: Path = typer.Option(Path("config/llm.yml"), help="LLM YAML config path"),
    ctp_config: Path = typer.Option(Path("config/ctp.yml"), help="CTP YAML config path"),
    instrument_config: Path = typer.Option(
        Path("config/instruments/urea.yml"),
        help="Instrument YAML config path",
    ),
    trading_day: str | None = typer.Option(None, help="Trading day in YYYY-MM-DD. Defaults to Asia/Shanghai today."),
    market_source: MarketSource = typer.Option(
        MarketSource.CTP,
        "--market-source",
        help="Market source: ctp uses SimNow/latest CTP tick; manual requires --price.",
    ),
    price: str | None = typer.Option(None, "--price", help="Manual latest futures price when --market-source manual"),
    previous_close: str | None = typer.Option(None, help="Previous close price"),
) -> None:
    instrument = load_instrument_config(instrument_config)
    llm = load_llm_config(llm_config)
    deep_llm, quick_llm = _create_llms(llm)
    local_day = trading_day or _today_shanghai()
    run_id = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y%m%dT%H%M%S%z")
    run_dir = output_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    journal = JsonlEventJournal(run_dir / "events.jsonl")

    broker: CtpBrokerAdapter | None = None
    try:
        if market_source == MarketSource.CTP:
            ctp = load_ctp_config(ctp_config)
            broker = _make_ctp_adapter(ctp)
            try:
                broker.connect()
                account_snapshot = broker.query_account()
                positions = broker.query_positions()
                journal.append(Event(type=EventType.ACCOUNT, payload=account_snapshot.model_dump(mode="json")))
                for position in positions:
                    journal.append(Event(type=EventType.POSITION, payload=position.model_dump(mode="json")))
                broker.subscribe_market_data([instrument.instrument_id])
                tick = _wait_for_latest_tick(
                    broker,
                    instrument.instrument_id,
                    timeout_seconds=ctp.query_timeout_seconds,
                )
                journal.append(Event(type=EventType.MARKET_TICK, payload=tick.model_dump(mode="json")))
            finally:
                if broker is not None:
                    broker.disconnect()
            position = _position_context_for_instrument(positions, instrument.instrument_id)
            market = _market_context_from_tick(tick, instrument)
            account = _futures_account_context(account_snapshot, position)
        else:
            if price is None:
                typer.echo("--price is required when --market-source manual")
                raise typer.Exit(code=2)
            tick = MarketTickSnapshot(
                instrument_id=instrument.instrument_id,
                trading_day=local_day,
                update_time="manual",
                last_price=Decimal(price),
            )
            journal.append(Event(type=EventType.MARKET_TICK, payload={**tick.model_dump(mode="json"), "source": "manual"}))
            market = FuturesMarketContext(
                instrument_id=instrument.instrument_id,
                trading_day=local_day,
                last_price=Decimal(price),
                previous_close=_optional_decimal(previous_close),
                profile=_instrument_profile(instrument),
            )
            account = FuturesAccountContext(
                equity=Decimal("20500000"),
                available=Decimal("20500000"),
                margin_used=Decimal("0"),
            )
        decision = run_multi_agent_daily_futures_graph(
            market=market,
            account=account,
            deep_llm=deep_llm,
            quick_llm=quick_llm,
        )
        journal.append(Event(type=EventType.AGENT_DECISION, payload=decision.model_dump(mode="json")))
        outputs = write_analysis_report(
            report_dir=run_dir / "reports",
            report=_analysis_report_from_daily_decision(decision),
            events=list(journal.read_all()),
            run_id=run_id,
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
    except Exception as exc:
        journal.append(Event(type=EventType.RUNTIME_ERROR, payload={"stage": "agent_smoke", "error": str(exc)}))
        typer.echo(f"agent smoke failed: {_text_preview(exc, limit=500)}")
        typer.echo(f"run: {run_dir}")
        raise typer.Exit(code=1)
    typer.echo(f"agent smoke complete: {run_dir}")
    typer.echo(f"market source: {market_source.value}")
    typer.echo(f"last price: {market.last_price}")
    typer.echo(f"report: {outputs.markdown_path}")


@app.command("run-simnow")
def run_simnow(
    runtime_config: Path = typer.Option(Path("config/runtime.yml"), help="Runtime YAML config path"),
    llm_config: Path = typer.Option(Path("config/llm.yml"), help="LLM YAML config path"),
    ctp_config: Path = typer.Option(Path("config/ctp.yml"), help="CTP YAML config path"),
    risk_config: Path = typer.Option(Path("config/risk.yml"), help="Risk YAML config path"),
    instrument_config: Path = typer.Option(
        Path("config/instruments/urea.yml"),
        help="Instrument YAML config path",
    ),
    once: bool = typer.Option(True, "--once/--loop", help="Run one cycle or keep polling market data"),
) -> None:
    runtime = load_runtime_config(runtime_config)
    instrument = load_instrument_config(instrument_config)
    ctp = load_ctp_config(ctp_config)
    llm = load_llm_config(llm_config)
    limits = _load_risk_limits(risk_config)

    local_day = _today_shanghai()
    run_id = datetime.now(ZoneInfo(runtime.timezone)).strftime("%Y%m%dT%H%M%S%z")
    run_dir = Path(runtime.run_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    logger = configure_daily_file_logger(log_dir=runtime.log_dir, trading_day=local_day)
    logger.info("run-simnow start run_id=%s instrument=%s once=%s", run_id, instrument.instrument_id, once)

    journal_path = run_dir / "events.jsonl"
    journal = JsonlEventJournal(journal_path)
    broker: CtpBrokerAdapter | None = None
    orchestrator: RuntimeOrchestrator | None = None
    runtime_stage = "initialize"

    try:
        runtime_stage = "create_broker"
        broker = _make_ctp_adapter(ctp)
        runtime_stage = "create_llm"
        deep_llm, quick_llm = _create_llms(llm)
        daily_tick: MarketTickSnapshot | None = None

        def daily_runner(**kwargs: Any) -> FuturesDailyDecision:
            if daily_tick is None:
                raise RuntimeError("daily market tick is not initialized")
            account = kwargs["account"]
            positions = kwargs.get("positions") or []
            position = _position_context_for_instrument(positions, instrument.instrument_id)
            return run_multi_agent_daily_futures_graph(
                market=_market_context_from_tick(daily_tick, instrument),
                account=_futures_account_context(account, position),
                deep_llm=deep_llm,
                quick_llm=quick_llm,
            )

        def intraday_runner(**kwargs: Any):
            tick = kwargs["tick"]
            trigger = kwargs["trigger"]
            account = kwargs["account"]
            positions = kwargs.get("positions") or []
            position = _position_context_for_instrument(positions, instrument.instrument_id)
            return run_intraday_futures_graph(
                market=_market_context_from_tick(tick, instrument),
                account=_futures_account_context(account, position),
                trigger_reason=f"{trigger.name}: {trigger.rationale}",
                quick_llm=quick_llm,
            )

        orchestrator = RuntimeOrchestrator(
            broker=broker,
            daily_runner=daily_runner,
            intraday_runner=intraday_runner,
            risk_gateway=RiskGateway(limits),
            event_journal_path=journal_path,
        )

        runtime_stage = "connect_ctp"
        broker.connect()
        orchestrator.state.connected = True
        _drain_broker_runtime_events(orchestrator, logger)
        runtime_stage = "query_account"
        account = broker.query_account()
        runtime_stage = "query_positions"
        positions = broker.query_positions()
        orchestrator.bootstrap(account=account, positions=positions)
        journal.append(Event(type=EventType.ACCOUNT, payload=account.model_dump(mode="json")))
        for position in positions:
            journal.append(Event(type=EventType.POSITION, payload=position.model_dump(mode="json")))

        runtime_stage = "subscribe_market_data"
        broker.subscribe_market_data([instrument.instrument_id])
        _drain_broker_runtime_events(orchestrator, logger)
        runtime_stage = "wait_market_tick"
        daily_tick = _wait_for_latest_tick(broker, instrument.instrument_id, timeout_seconds=ctp.query_timeout_seconds)
        runtime_stage = "daily_llm"
        daily_decision = _load_cached_daily_decision(runtime.run_dir, daily_tick.trading_day, instrument.instrument_id)
        if daily_decision is not None:
            orchestrator.state.latest_daily_plan = daily_decision.daily_plan
            journal.append(Event(type=EventType.AGENT_DECISION, payload=daily_decision.model_dump(mode="json")))
            logger.info("daily plan loaded from cache instrument=%s trading_day=%s", instrument.instrument_id, daily_tick.trading_day)
        else:
            daily_decision = orchestrator.run_daily_plan()
        runtime_stage = "write_analysis_report"
        analysis_outputs = write_analysis_report(
            report_dir=run_dir / "reports",
            report=_analysis_report_from_daily_decision(daily_decision),
            events=list(journal.read_all()),
            run_id=run_id,
        )
        logger.info("analysis report written path=%s", analysis_outputs.markdown_path)

        while True:
            runtime_stage = "read_market_tick"
            tick = broker.latest_tick(instrument.instrument_id)
            runtime_stage = "intraday_llm_or_execution"
            order = orchestrator.handle_tick(tick)
            _drain_broker_runtime_events(orchestrator, logger)
            if order is not None:
                logger.info("order submitted order_id=%s instrument=%s status=%s", order.order_id, order.instrument_id, order.status)
            if once:
                break
            sleep(runtime.intraday_trigger_interval_seconds)
    except Exception as exc:
        if orchestrator is not None:
            orchestrator.state.last_error = str(exc)
            _drain_broker_runtime_events(orchestrator, logger)
        logger.exception("run-simnow failed")
        journal.append(Event(type=EventType.RUNTIME_ERROR, payload={"stage": runtime_stage, "error": str(exc)}))
        _write_runtime_daily_report(run_dir, local_day, instrument.instrument_id, ctp.mode.value, run_id, journal)
        typer.echo(f"run-simnow failed: {exc}")
        typer.echo(f"run: {run_dir}")
        typer.echo(f"log: {Path(runtime.log_dir) / (local_day + '.log')}")
        raise typer.Exit(code=1) from exc
    finally:
        if broker is not None:
            try:
                broker.disconnect()
            except Exception:
                logger.exception("broker disconnect failed")

    daily_outputs = _write_runtime_daily_report(run_dir, local_day, instrument.instrument_id, ctp.mode.value, run_id, journal)
    typer.echo(f"run-simnow complete: {run_dir}")
    typer.echo(f"daily report: {daily_outputs.markdown_path}")
    typer.echo(f"log: {Path(runtime.log_dir) / (local_day + '.log')}")


@app.command("web-serve")
def web_serve(
    host: str = typer.Option("127.0.0.1", help="Web server host"),
    port: int = typer.Option(8765, help="Web server port"),
    environment: str = typer.Option("simnow", help="Displayed runtime environment"),
) -> None:
    import uvicorn

    from autotrading.runtime.state import RuntimeState

    uvicorn.run(create_status_app(RuntimeState(environment=environment)), host=host, port=port)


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


def _attach_daemon_simnow_loop(
    *,
    daemon: Any,
    instrument: InstrumentConfig,
    ctp: CtpConfig,
    risk_config: Path,
) -> None:
    broker = daemon.broker
    if broker is None:
        raise RuntimeError("daemon broker is not connected")
    deep_llm, quick_llm = daemon.llm_factory()
    daily_tick: MarketTickSnapshot | None = None

    def daily_runner(**kwargs: Any) -> FuturesDailyDecision:
        if daily_tick is None:
            raise RuntimeError("daily market tick is not initialized")
        account = kwargs["account"]
        positions = kwargs.get("positions") or []
        position = _position_context_for_instrument(positions, instrument.instrument_id)
        return run_multi_agent_daily_futures_graph(
            market=_market_context_from_tick(daily_tick, instrument),
            account=_futures_account_context(account, position),
            deep_llm=deep_llm,
            quick_llm=quick_llm,
        )

    def intraday_runner(**kwargs: Any):
        tick = kwargs["tick"]
        trigger = kwargs["trigger"]
        account = kwargs["account"]
        positions = kwargs.get("positions") or []
        position = _position_context_for_instrument(positions, instrument.instrument_id)
        return run_intraday_futures_graph(
            market=_market_context_from_tick(tick, instrument),
            account=_futures_account_context(account, position),
            trigger_reason=f"{trigger.name}: {trigger.rationale}",
            quick_llm=quick_llm,
        )

    orchestrator = RuntimeOrchestrator(
        broker=broker,
        daily_runner=daily_runner,
        intraday_runner=intraday_runner,
        risk_gateway=RiskGateway(_load_risk_limits(risk_config)),
        event_journal_path=daemon.paths.journal_path,
        store=daemon.store,
    )
    orchestrator.state = daemon.state
    account = daemon.state.account
    if account is None:
        raise RuntimeError("daemon account snapshot is not initialized")
    orchestrator.bootstrap(account=account, positions=list(daemon.state.positions.values()))
    orchestrator.state.connected = True
    orchestrator.drain_broker_runtime_events()

    daily_tick = _wait_for_latest_tick(
        broker,
        instrument.instrument_id,
        timeout_seconds=ctp.query_timeout_seconds,
    )
    cached_daily_decision = _load_cached_daily_decision(
        daemon.runtime.run_dir,
        daily_tick.trading_day,
        instrument.instrument_id,
    )
    if cached_daily_decision is not None:
        orchestrator.state.latest_daily_plan = cached_daily_decision.daily_plan
        event = Event(type=EventType.AGENT_DECISION, payload=cached_daily_decision.model_dump(mode="json"))
        orchestrator.journal.append(event)
        daemon.store.append_event(event)
        daily_decision = cached_daily_decision
    else:
        daily_decision = orchestrator.run_daily_plan()

    analysis_outputs = write_analysis_report(
        report_dir=daemon.paths.report_dir,
        report=_analysis_report_from_daily_decision(daily_decision),
        events=list(orchestrator.journal.read_all()),
        run_id=daemon.paths.run_id,
    )
    daemon.store.record_report(
        trading_day=daily_decision.trading_day,
        instrument_id=instrument.instrument_id,
        report_type="analysis",
        markdown_path=analysis_outputs.markdown_path,
        json_path=analysis_outputs.json_path,
        run_id=daemon.paths.run_id,
    )
    daemon.attach_trading_loop(orchestrator=orchestrator, instrument_id=instrument.instrument_id)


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


def _print_market_tick(tick: MarketTickSnapshot) -> None:
    typer.echo("行情快照")
    typer.echo(f"合约: {tick.instrument_id}")
    typer.echo(f"交易日: {tick.trading_day}")
    typer.echo(f"更新时间: {tick.update_time}")
    typer.echo(f"最新价: {_format_decimal(tick.last_price)}")
    typer.echo(f"买一: {_format_decimal(tick.bid_price_1)}")
    typer.echo(f"卖一: {_format_decimal(tick.ask_price_1)}")
    typer.echo(f"成交量: {tick.volume if tick.volume is not None else '-'}")
    typer.echo(f"持仓量: {_format_decimal(tick.open_interest)}")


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


def _create_llms(config: LlmConfig) -> tuple[Any, Any]:
    _load_local_env_files()
    api_key = config.resolve_api_key()
    kwargs: dict[str, Any] = {"api_key": api_key}
    if config.reasoning_effort:
        kwargs["thinking_level"] = config.reasoning_effort
    kwargs["timeout"] = config.timeout_seconds
    kwargs["max_retries"] = config.max_retries
    deep_client = create_llm_client(
        provider=config.provider,
        model=config.deep_model,
        base_url=config.base_url,
        **kwargs,
    )
    quick_client = create_llm_client(
        provider=config.provider,
        model=config.quick_model,
        base_url=config.base_url,
        **kwargs,
    )
    return deep_client.get_llm(), quick_client.get_llm()


def _load_local_env_files() -> None:
    for path in (Path(".env.local"), Path(".env")):
        load_local_env_file(path)


def _load_cached_daily_decision(
    run_dir: str | Path,
    trading_day: str,
    instrument_id: str,
) -> FuturesDailyDecision | None:
    normalized_day = _normalize_trading_day(trading_day)
    root = Path(run_dir)
    if not root.exists():
        return None

    candidates = sorted(
        root.glob(f"*/reports/*-{instrument_id}-analysis.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in candidates:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if _normalize_trading_day(str(data.get("trading_day", ""))) != normalized_day:
                continue
            if data.get("instrument_id") != instrument_id:
                continue
            decision = data.get("analysis", {}).get("daily_decision")
            if decision:
                return FuturesDailyDecision.model_validate(decision)
        except Exception:
            continue
    return None


def _normalize_trading_day(value: str) -> str:
    return value.replace("-", "")


def _drain_broker_runtime_events(orchestrator: RuntimeOrchestrator, logger: Any) -> None:
    for event in orchestrator.drain_broker_runtime_events():
        logger.info("broker runtime event type=%s payload=%s", event.type.value, event.payload)


def _text_preview(value: Any, *, limit: int = 120) -> str:
    text = str(value).replace("\n", " ")
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _market_context_from_tick(tick: MarketTickSnapshot, instrument: InstrumentConfig) -> FuturesMarketContext:
    return FuturesMarketContext(
        instrument_id=instrument.instrument_id,
        trading_day=tick.trading_day,
        last_price=tick.last_price,
        profile=_instrument_profile(instrument),
    )


def _instrument_profile(instrument: InstrumentConfig) -> FuturesInstrumentProfile:
    try:
        return load_profile(instrument.profile)
    except KeyError:
        return FuturesInstrumentProfile(
            name=instrument.profile,
            exchange_id=instrument.exchange_id,
            product_id=instrument.product_id,
            contract_multiplier=instrument.contract_multiplier,
            price_tick=instrument.price_tick,
        )


def _futures_account_context(account: AccountSnapshot, position: PositionSnapshot) -> FuturesAccountContext:
    return FuturesAccountContext(
        equity=account.equity,
        available=account.available,
        margin_used=account.margin_used,
        daily_pnl=account.daily_pnl,
        long_qty=position.long_qty,
        short_qty=position.short_qty,
    )


def _wait_for_latest_tick(
    broker: Any,
    instrument_id: str,
    *,
    timeout_seconds: int,
) -> MarketTickSnapshot:
    deadline = monotonic() + timeout_seconds
    last_error: Exception | None = None
    while monotonic() < deadline:
        try:
            return broker.latest_tick(instrument_id)
        except Exception as exc:
            last_error = exc
            sleep(0.5)
    raise RuntimeError(f"No market tick received for {instrument_id}: {last_error}")


def _analysis_report_from_daily_decision(decision: FuturesDailyDecision) -> UreaDailyAnalysisReport:
    plan = decision.daily_plan
    trigger_lines = [f"- {item.name}: `{item.expression}`，{item.rationale}" for item in plan.triggers]
    markdown = "\n".join(
        [
            f"# 期货 LLM 多 Agent 分析报告：{decision.instrument_id}",
            "",
            f"- 交易日: {decision.trading_day}",
            f"- 分析引擎: {decision.analysis_engine}",
            f"- 方向倾向: {plan.bias}",
            "",
            "## 核心论点",
            "",
            plan.thesis,
            "",
            "## 盘中触发",
            "",
            *(trigger_lines or ["- 暂无触发条件"]),
            "",
        ]
    )
    return UreaDailyAnalysisReport(
        instrument_id=decision.instrument_id,
        trading_day=decision.trading_day,
        daily_decision=decision,
        markdown=markdown,
    )


def _write_runtime_daily_report(
    run_dir: Path,
    trading_day: str,
    instrument_id: str,
    mode: str,
    run_id: str,
    journal: JsonlEventJournal,
):
    events = list(journal.read_all())
    outputs = write_daily_report(
        report_dir=run_dir / "reports",
        trading_day=trading_day,
        instrument_id=instrument_id,
        mode=mode,
        events=events,
        run_id=run_id,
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
    return outputs


if __name__ == "__main__":
    app()
