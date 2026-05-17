from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from autotrading.events import Event, EventType
from tradingagents.futures.urea import UreaDailyAnalysisReport


class ReportOutputs(BaseModel):
    markdown_path: Path
    json_path: Path


def write_daily_report(
    *,
    report_dir: str | Path,
    trading_day: str,
    instrument_id: str,
    mode: str,
    events: list[Event],
    run_id: str | None = None,
) -> ReportOutputs:
    report_path = Path(report_dir)
    report_path.mkdir(parents=True, exist_ok=True)
    stem = f"{trading_day}-{instrument_id}-{mode}"
    markdown_path = report_path / f"{stem}.md"
    json_path = report_path / f"{stem}.json"

    summary = _build_summary(events)
    title = "SimNow 自动交易日报" if mode == "ctp_sim" else "AutoTrading 自动交易日报"

    lines = [
        f"# {title}：{instrument_id}",
        "",
        "## 本次运行摘要",
        "",
        f"- Run ID: {run_id or 'unknown'}",
        f"- 交易日: {trading_day}",
        f"- 运行模式: {mode}",
        f"- 事件数: {len(events)}",
        f"- Action: {summary.get('action', 'n/a')}",
        f"- Quantity: {summary.get('quantity', 'n/a')} 手",
        f"- Price: {summary.get('price', 'n/a')}",
        f"- Risk: {summary.get('risk', 'n/a')}",
        f"- Order status: {summary.get('order_status', 'n/a')}",
        "",
        "## Agent 决策",
        "",
        _format_payload(summary.get("agent_intent")),
        "",
        "## 风控结果",
        "",
        _format_payload(summary.get("risk_event")),
        "",
        "## 订单与成交",
        "",
        _format_payload(summary.get("order")),
        "",
        _format_payload(summary.get("trade")),
        "",
        "## 拒单记录",
        "",
        _format_payload(summary.get("reject")),
        "",
        "## 系统/柜台错误",
        "",
        _format_payload(summary.get("runtime_error")),
        "",
        "## 原始事件",
    ]
    for event in events:
        lines.append(f"- `{event.type.value}`: `{event.event_id}`")

    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "trading_day": trading_day,
                "instrument_id": instrument_id,
                "mode": mode,
                "run_id": run_id,
                "summary": summary,
                "events": [event.model_dump(mode="json") for event in events],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return ReportOutputs(markdown_path=markdown_path, json_path=json_path)


def write_analysis_report(
    *,
    report_dir: str | Path,
    report: UreaDailyAnalysisReport,
    events: list[Event],
    run_id: str | None = None,
) -> ReportOutputs:
    report_path = Path(report_dir)
    report_path.mkdir(parents=True, exist_ok=True)
    stem = f"{report.trading_day}-{report.instrument_id}-analysis"
    markdown_path = report_path / f"{stem}.md"
    json_path = report_path / f"{stem}.json"

    structured_lines = [
        "",
        "## 多 Agent 结构化结果",
        "",
        "### Graph",
        "",
        f"- Graph type: {report.analysis_engine}",
        f"- LLM multi-agent enabled: {report.llm_multi_agent_enabled}",
        "",
        "### DailyPlan",
        "",
        _format_payload(report.daily_decision.daily_plan.model_dump(mode="json")),
        "",
        "### Agent opinions",
        "",
        _format_payload([opinion.model_dump(mode="json") for opinion in report.daily_decision.agent_opinions]),
        "",
        "### Agent notes",
        "",
        _format_payload(report.daily_decision.agent_notes),
        "",
        "### Decision summary",
        "",
        _format_payload(report.order_intent.model_dump(mode="json") if report.order_intent else None),
    ]
    event_lines = ["", "## 事件索引", ""]
    for event in events:
        event_lines.append(f"- `{event.type.value}`: `{event.event_id}`")
    markdown_path.write_text(
        report.markdown + "\n".join(structured_lines) + "\n".join(event_lines) + "\n",
        encoding="utf-8",
    )
    json_path.write_text(
        json.dumps(
            {
                "trading_day": report.trading_day,
                "instrument_id": report.instrument_id,
                "run_id": run_id,
                "analysis": report.model_dump(mode="json"),
                "events": [event.model_dump(mode="json") for event in events],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return ReportOutputs(markdown_path=markdown_path, json_path=json_path)


def write_daily_review(
    *,
    store: Any,
    report_dir: str | Path,
    trading_day: str,
    instrument_id: str,
    run_id: str | None = None,
) -> ReportOutputs:
    report_path = Path(report_dir)
    report_path.mkdir(parents=True, exist_ok=True)
    stem = f"{trading_day}-{instrument_id}-review"
    markdown_path = report_path / f"{stem}.md"
    json_path = report_path / f"{stem}.json"

    account = store.latest_account()
    open_orders = store.list_open_orders()
    account_payload = account.model_dump(mode="json") if account is not None else None
    lines = [
        f"# 每日复盘：{instrument_id}",
        "",
        f"- 交易日: {trading_day}",
        f"- Run ID: {run_id or 'unknown'}",
        "",
        "## 账户和PnL",
        "",
        _format_payload(account_payload),
        "",
        "## 当前委托",
        "",
        _format_payload(open_orders),
        "",
        "## Agent和风控",
        "",
        "详见事件日志和分析报告。",
    ]
    markdown_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "trading_day": trading_day,
                "instrument_id": instrument_id,
                "run_id": run_id,
                "account": account_payload,
                "open_orders": open_orders,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    if hasattr(store, "record_report"):
        store.record_report(
            trading_day=trading_day,
            instrument_id=instrument_id,
            report_type="review",
            markdown_path=markdown_path,
            json_path=json_path,
            run_id=run_id,
        )
    return ReportOutputs(markdown_path=markdown_path, json_path=json_path)


def _build_summary(events: list[Event]) -> dict[str, Any]:
    agent = _last_payload(events, EventType.AGENT_DECISION)
    risk = _last_payload(events, EventType.RISK_APPROVED) or _last_payload(events, EventType.RISK_REJECTED)
    order = _last_payload(events, EventType.ORDER)
    trade = _last_payload(events, EventType.TRADE)
    reject = (
        _last_payload(events, EventType.ORDER_REJECTED)
        or _last_payload(events, EventType.CANCEL_REJECTED)
        or _last_payload(events, EventType.RISK_REJECTED)
    )
    runtime_error = (
        _last_payload(events, EventType.RUNTIME_ERROR)
        or _last_payload(events, EventType.CTP_DISCONNECTED)
    )

    return {
        "action": _value(agent, "action"),
        "quantity": _value(agent, "quantity"),
        "price": _value(order, "limit_price") or _value(trade, "price"),
        "risk": "approved" if risk and risk.get("approved") else "rejected" if risk else None,
        "order_status": _value(order, "status"),
        "agent_intent": agent,
        "risk_event": risk,
        "order": order,
        "trade": trade,
        "reject": reject,
        "runtime_error": runtime_error,
    }


def _last_payload(events: list[Event], event_type: EventType) -> dict[str, Any] | None:
    for event in reversed(events):
        if event.type == event_type:
            return event.payload
    return None


def _value(payload: dict[str, Any] | None, key: str) -> Any:
    if not payload:
        return None
    return payload.get(key)


def _format_payload(payload: Any) -> str:
    if not payload:
        return "_无_"
    return "```json\n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n```"
