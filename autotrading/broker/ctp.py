from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from threading import Event as ThreadingEvent
from threading import Lock
from time import monotonic, sleep
from types import SimpleNamespace
from typing import Any, Callable, Protocol
from uuid import uuid4

from autotrading.config import CtpConfig
from autotrading.domain import (
    AccountSnapshot,
    Direction,
    IntentAction,
    MarketTickSnapshot,
    OffsetFlag,
    OrderIntent,
    OrderRecord,
    OrderStatus,
    OrderType,
    PositionSnapshot,
    RuntimeMode,
    TradeRecord,
)
from autotrading.events import Event, EventType


class CtpGatewayError(RuntimeError):
    """Raised when CTP rejects a request or the adapter cannot use the CTP API."""


class CtpGatewayTimeout(CtpGatewayError):
    """Raised when a CTP callback does not arrive before the configured timeout."""


class CtpGatewayProtocol(Protocol):
    def connect(self) -> None: ...

    def disconnect(self) -> None: ...

    def query_account(self) -> AccountSnapshot: ...

    def query_positions(self) -> list[PositionSnapshot]: ...

    def query_orders(self) -> list[OrderRecord]: ...

    def query_trades(self) -> list[TradeRecord]: ...

    def submit_order(self, intent: OrderIntent) -> OrderRecord: ...

    def cancel_order(self, order_id: str) -> OrderRecord | None: ...

    def drain_runtime_events(self) -> list[Event]: ...


class CtpMarketGatewayProtocol(Protocol):
    def connect(self) -> None: ...

    def disconnect(self) -> None: ...

    def subscribe_market_data(self, instrument_ids: list[str]) -> None: ...

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot: ...

    def drain_runtime_events(self) -> list[Event]: ...


class CtpBrokerAdapter:
    def __init__(
        self,
        config: CtpConfig,
        gateway: CtpGatewayProtocol | None = None,
        market_gateway: CtpMarketGatewayProtocol | None = None,
    ):
        self.config = config
        self._gateway = gateway or OpenCtpTraderGateway(config)
        self._market_gateway = market_gateway or OpenCtpMarketGateway(config)

    def connect(self) -> None:
        self._gateway.connect()

    def disconnect(self) -> None:
        try:
            self._gateway.disconnect()
        finally:
            self._market_gateway.disconnect()

    def query_account(self) -> AccountSnapshot:
        return self._gateway.query_account()

    def query_positions(self) -> list[PositionSnapshot]:
        return self._gateway.query_positions()

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        self._market_gateway.subscribe_market_data(instrument_ids)

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        return self._market_gateway.latest_tick(instrument_id)

    def query_orders(self) -> list[OrderRecord]:
        return self._gateway.query_orders()

    def query_trades(self) -> list[TradeRecord]:
        return self._gateway.query_trades()

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        return self._gateway.submit_order(intent)

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        return self._gateway.cancel_order(order_id)

    def drain_runtime_events(self) -> list[Event]:
        return [
            *self._gateway.drain_runtime_events(),
            *self._market_gateway.drain_runtime_events(),
        ]


class OpenCtpMarketGateway:
    def __init__(self, config: CtpConfig):
        self.config = config
        self._mdapi: Any | None = None
        self._api: Any | None = None
        self._spi: Any | None = None
        self._front_connected = ThreadingEvent()
        self._connected = False
        self._front_connected_once = False
        self._latest_ticks: dict[str, MarketTickSnapshot] = {}
        self._runtime_events: list[Event] = []

    def connect(self) -> None:
        if self._connected:
            return
        mdapi = _load_mdapi()
        self._mdapi = mdapi
        flow_dir = Path(self.config.flow_dir).expanduser() / "md"
        flow_dir.mkdir(parents=True, exist_ok=True)
        flow_path = str(flow_dir) + "/"

        self._front_connected.clear()
        self._api = mdapi.CThostFtdcMdApi.CreateFtdcMdApi(flow_path)
        self._spi = _create_market_spi(mdapi, self)
        self._api.RegisterSpi(self._spi)
        self._api.RegisterFront(self.config.market_front)
        self._api.Init()
        if not self._front_connected.wait(timeout=self.config.query_timeout_seconds):
            self.disconnect()
            raise CtpGatewayTimeout(
                f"CTP market front connection timed out after {self.config.query_timeout_seconds}s: {self.config.market_front}"
            )
        self._login()
        self._connected = True

    def disconnect(self) -> None:
        api = self._api
        self._api = None
        was_connected = self._connected
        self._connected = False
        if api is not None:
            api.Release()
        self._spi = None
        if was_connected:
            self._runtime_events.append(
                Event(type=EventType.CTP_DISCONNECTED, payload={"reason": "manual", "channel": "market"})
            )

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        if not self._connected:
            self.connect()
        api = self._require_api()
        encoded_ids = [_ctp_bytes(instrument_id) for instrument_id in instrument_ids]
        ret = api.SubscribeMarketData(encoded_ids, len(encoded_ids))
        if ret != 0:
            raise CtpGatewayError(f"CTP market data subscription rejected locally, ret={ret}")

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        try:
            return self._latest_ticks[instrument_id]
        except KeyError as exc:
            raise CtpGatewayError(f"No market tick cached for {instrument_id}") from exc

    def drain_runtime_events(self) -> list[Event]:
        events = list(self._runtime_events)
        self._runtime_events.clear()
        return events

    def _login(self) -> None:
        mdapi = self._require_mdapi()
        req = mdapi.CThostFtdcReqUserLoginField()
        req.BrokerID = self.config.broker_id
        req.UserID = self.config.investor_id
        req.Password = self.config.password
        ret = self._require_api().ReqUserLogin(req, 1)
        if ret != 0:
            raise CtpGatewayError(f"CTP market login request rejected locally, ret={ret}")

    def _on_front_connected(self) -> None:
        event_type = EventType.CTP_RECONNECTED if self._front_connected_once else EventType.CTP_CONNECTED
        self._runtime_events.append(Event(type=event_type, payload={"channel": "market"}))
        self._front_connected_once = True
        self._front_connected.set()

    def _on_front_disconnected(self, reason: int) -> None:
        self._connected = False
        self._runtime_events.append(
            Event(type=EventType.CTP_DISCONNECTED, payload={"reason": reason, "channel": "market"})
        )

    def _on_depth_market_data(self, data: Any) -> None:
        tick = _map_market_tick(data)
        self._latest_ticks[tick.instrument_id] = tick

    def _require_mdapi(self) -> Any:
        if self._mdapi is None:
            raise CtpGatewayError("CTP mdapi is not loaded")
        return self._mdapi

    def _require_api(self) -> Any:
        if self._api is None:
            raise CtpGatewayError("CTP MdApi is not initialized")
        return self._api


@dataclass
class _PendingResponse:
    name: str
    event: ThreadingEvent = field(default_factory=ThreadingEvent)
    rows: list[Any] = field(default_factory=list)
    error: CtpGatewayError | None = None


class OpenCtpTraderGateway:
    _QUERY_INTERVAL_SECONDS = 1.0

    def __init__(self, config: CtpConfig):
        self.config = config
        self._tdapi: Any | None = None
        self._api: Any | None = None
        self._spi: Any | None = None
        self._lock = Lock()
        self._front_connected = ThreadingEvent()
        self._pending: dict[int, _PendingResponse] = {}
        self._request_id = 0
        self._order_ref = 0
        self._front_id: int | None = None
        self._session_id: int | None = None
        self._connected = False
        self._front_connected_once = False
        self._disconnected_reason: int | None = None
        self._last_query_sent_at = 0.0
        self._orders: dict[str, OrderRecord] = {}
        self._order_ids_by_ref: dict[str, str] = {}
        self._trades: list[TradeRecord] = []
        self._runtime_events: list[Event] = []

    def connect(self) -> None:
        if self._connected:
            return

        tdapi = _load_tdapi()
        self._tdapi = tdapi
        flow_dir = Path(self.config.flow_dir).expanduser()
        flow_dir.mkdir(parents=True, exist_ok=True)
        flow_path = str(flow_dir) + "/"

        self._front_connected.clear()
        self._disconnected_reason = None
        self._api = tdapi.CThostFtdcTraderApi.CreateFtdcTraderApi(flow_path)
        self._spi = _create_trader_spi(tdapi, self)
        self._api.RegisterSpi(self._spi)
        self._api.SubscribePrivateTopic(tdapi.THOST_TERT_QUICK)
        self._api.SubscribePublicTopic(tdapi.THOST_TERT_QUICK)
        self._api.RegisterFront(self.config.trade_front)
        self._api.Init()

        if not self._front_connected.wait(timeout=self.config.query_timeout_seconds):
            self.disconnect()
            raise CtpGatewayTimeout(
                f"CTP front connection timed out after {self.config.query_timeout_seconds}s: {self.config.trade_front}"
            )
        if self._disconnected_reason is not None:
            reason = self._disconnected_reason
            self.disconnect()
            raise CtpGatewayError(f"CTP front disconnected before login, reason={reason}")

        try:
            self._authenticate()
            self._login()
            if self.config.settlement_confirm:
                self._confirm_settlement()
            self._connected = True
        except Exception:
            self.disconnect()
            raise

    def disconnect(self) -> None:
        api = self._api
        self._api = None
        was_connected = self._connected
        self._connected = False
        if api is not None:
            api.Release()
        self._spi = None
        if was_connected:
            self._runtime_events.append(
                Event(type=EventType.CTP_DISCONNECTED, payload={"reason": "manual", "channel": "trader"})
            )

    def query_account(self) -> AccountSnapshot:
        self._require_connected()
        tdapi = self._require_tdapi()
        req = tdapi.CThostFtdcQryTradingAccountField()
        req.BrokerID = self.config.broker_id
        req.InvestorID = self.config.investor_id

        rows = self._send_request(
            "query trading account",
            lambda request_id: self._require_api().ReqQryTradingAccount(req, request_id),
            rate_limited=True,
        )
        if not rows:
            raise CtpGatewayError("CTP account query returned no rows")
        return _map_ctp_account(rows[-1], mode=self.config.mode)

    def query_positions(self) -> list[PositionSnapshot]:
        self._require_connected()
        tdapi = self._require_tdapi()
        req = tdapi.CThostFtdcQryInvestorPositionField()
        req.BrokerID = self.config.broker_id
        req.InvestorID = self.config.investor_id

        rows = self._send_request(
            "query investor positions",
            lambda request_id: self._require_api().ReqQryInvestorPosition(req, request_id),
            rate_limited=True,
        )
        return _map_ctp_positions(rows)

    def query_orders(self) -> list[OrderRecord]:
        return list(self._orders.values())

    def query_trades(self) -> list[TradeRecord]:
        return list(self._trades)

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        self._require_connected()
        tdapi = self._require_tdapi()
        req = tdapi.CThostFtdcInputOrderField()
        order_ref = self._next_order_ref()

        req.BrokerID = self.config.broker_id
        req.InvestorID = self.config.investor_id
        req.InstrumentID = intent.instrument_id
        req.OrderRef = order_ref
        req.Direction = _map_direction(tdapi, intent.direction)
        req.CombOffsetFlag = _map_offset(tdapi, intent.offset)
        req.OrderPriceType = _map_order_price_type(tdapi, intent.order_type)
        req.LimitPrice = float(_limit_price_for_order(intent))
        req.VolumeTotalOriginal = intent.quantity
        req.TimeCondition = tdapi.THOST_FTDC_TC_GFD
        req.VolumeCondition = tdapi.THOST_FTDC_VC_AV
        req.ContingentCondition = tdapi.THOST_FTDC_CC_Immediately
        req.CombHedgeFlag = tdapi.THOST_FTDC_HF_Speculation

        request_id = self._next_request_id()
        ret = self._require_api().ReqOrderInsert(req, request_id)
        if ret != 0:
            raise CtpGatewayError(f"CTP order insert request was rejected locally, ret={ret}")

        record = OrderRecord(
            order_id=uuid4().hex,
            intent_id=intent.intent_id,
            broker_order_ref=order_ref,
            front_id=self._front_id,
            session_id=self._session_id,
            instrument_id=intent.instrument_id,
            action=intent.action,
            direction=intent.direction,
            offset=intent.offset,
            quantity=intent.quantity,
            order_type=intent.order_type,
            limit_price=intent.limit_price,
            status=OrderStatus.SUBMITTED,
            reason=intent.reason,
        )
        with self._lock:
            self._orders[record.order_id] = record
            self._order_ids_by_ref[order_ref] = record.order_id
        return record

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        self._require_connected()
        order = self._orders.get(order_id)
        if order is None:
            return None
        if not order.broker_order_ref:
            raise CtpGatewayError(f"Order {order_id} has no CTP order ref and cannot be canceled")

        tdapi = self._require_tdapi()
        req = tdapi.CThostFtdcInputOrderActionField()
        req.BrokerID = self.config.broker_id
        req.InvestorID = self.config.investor_id
        req.OrderRef = order.broker_order_ref
        req.FrontID = order.front_id or self._front_id or 0
        req.SessionID = order.session_id or self._session_id or 0
        req.InstrumentID = order.instrument_id
        req.ActionFlag = tdapi.THOST_FTDC_AF_Delete

        request_id = self._next_request_id()
        ret = self._require_api().ReqOrderAction(req, request_id)
        if ret != 0:
            raise CtpGatewayError(f"CTP order cancel request was rejected locally, ret={ret}")
        return order

    def drain_runtime_events(self) -> list[Event]:
        events = list(self._runtime_events)
        self._runtime_events.clear()
        return events

    def _authenticate(self) -> None:
        tdapi = self._require_tdapi()
        req = tdapi.CThostFtdcReqAuthenticateField()
        req.BrokerID = self.config.broker_id
        req.UserID = self.config.investor_id
        req.AppID = self.config.app_id
        req.AuthCode = self.config.auth_code
        if self.config.product_info:
            req.UserProductInfo = self.config.product_info

        self._send_request(
            "authenticate",
            lambda request_id: self._require_api().ReqAuthenticate(req, request_id),
        )

    def _login(self) -> None:
        tdapi = self._require_tdapi()
        req = tdapi.CThostFtdcReqUserLoginField()
        req.BrokerID = self.config.broker_id
        req.UserID = self.config.investor_id
        req.Password = self.config.password
        if self.config.product_info:
            req.UserProductInfo = self.config.product_info

        def send(request_id: int) -> int:
            api = self._require_api()
            try:
                return api.ReqUserLogin(req, request_id, 0, "")
            except TypeError:
                return api.ReqUserLogin(req, request_id)

        rows = self._send_request("login", send)
        if rows:
            login = rows[-1]
            self._front_id = _integer(getattr(login, "FrontID", 0)) or None
            self._session_id = _integer(getattr(login, "SessionID", 0)) or None
            max_order_ref = _text(getattr(login, "MaxOrderRef", ""))
            if max_order_ref.isdigit():
                self._order_ref = int(max_order_ref)

    def _confirm_settlement(self) -> None:
        tdapi = self._require_tdapi()
        req = tdapi.CThostFtdcSettlementInfoConfirmField()
        req.BrokerID = self.config.broker_id
        req.InvestorID = self.config.investor_id

        self._send_request(
            "settlement confirmation",
            lambda request_id: self._require_api().ReqSettlementInfoConfirm(req, request_id),
        )

    def _send_request(
        self,
        name: str,
        send: Callable[[int], int],
        *,
        rate_limited: bool = False,
    ) -> list[Any]:
        request_id, pending = self._new_pending(name)
        if rate_limited:
            self._wait_for_query_slot()
        try:
            ret = send(request_id)
        except Exception:
            self._remove_pending(request_id)
            raise
        if ret != 0:
            self._remove_pending(request_id)
            raise CtpGatewayError(f"CTP {name} request was rejected locally, ret={ret}")
        if rate_limited:
            self._last_query_sent_at = monotonic()
        return self._wait_for_pending(request_id, pending)

    def _new_pending(self, name: str) -> tuple[int, _PendingResponse]:
        request_id = self._next_request_id()
        pending = _PendingResponse(name=name)
        with self._lock:
            self._pending[request_id] = pending
        return request_id, pending

    def _next_request_id(self) -> int:
        with self._lock:
            self._request_id += 1
            return self._request_id

    def _next_order_ref(self) -> str:
        with self._lock:
            self._order_ref += 1
            return str(self._order_ref)

    def _remove_pending(self, request_id: int) -> None:
        with self._lock:
            self._pending.pop(request_id, None)

    def _wait_for_pending(self, request_id: int, pending: _PendingResponse) -> list[Any]:
        if not pending.event.wait(timeout=self.config.query_timeout_seconds):
            self._remove_pending(request_id)
            raise CtpGatewayTimeout(
                f"CTP {pending.name} timed out after {self.config.query_timeout_seconds}s"
            )

        with self._lock:
            self._pending.pop(request_id, None)
            error = pending.error
            rows = list(pending.rows)
        if error is not None:
            raise error
        return rows

    def _wait_for_query_slot(self) -> None:
        elapsed = monotonic() - self._last_query_sent_at
        remaining = self._QUERY_INTERVAL_SECONDS - elapsed
        if remaining > 0:
            sleep(remaining)

    def _on_front_connected(self) -> None:
        event_type = EventType.CTP_RECONNECTED if self._front_connected_once else EventType.CTP_CONNECTED
        self._runtime_events.append(Event(type=event_type, payload={"channel": "trader"}))
        self._front_connected_once = True
        self._front_connected.set()

    def _on_front_disconnected(self, reason: int) -> None:
        self._disconnected_reason = reason
        self._connected = False
        self._runtime_events.append(
            Event(type=EventType.CTP_DISCONNECTED, payload={"reason": reason, "channel": "trader"})
        )
        self._front_connected.set()
        with self._lock:
            for pending in self._pending.values():
                pending.error = CtpGatewayError(f"CTP front disconnected, reason={reason}")
                pending.event.set()

    def _record_response(
        self,
        request_id: int,
        data: Any,
        rsp_info: Any,
        is_last: bool,
    ) -> None:
        with self._lock:
            pending = self._pending.get(request_id)
            if pending is None:
                return
            if _rsp_info_has_error(rsp_info):
                pending.error = CtpGatewayError(_format_rsp_error(pending.name, rsp_info))
            elif data is not None:
                pending.rows.append(_snapshot_ctp_response(pending.name, data))
            if is_last or pending.error is not None:
                pending.event.set()

    def _on_order(self, raw: Any) -> None:
        order_ref = _text(getattr(raw, "OrderRef", ""))
        if not order_ref:
            return
        with self._lock:
            order_id = self._order_ids_by_ref.get(order_ref)
            order = self._orders.get(order_id) if order_id else None
            if order is None:
                order = _map_ctp_order(raw)
                self._orders[order.order_id] = order
                self._order_ids_by_ref[order_ref] = order.order_id
            else:
                order.status = _map_ctp_order_status(_text(getattr(raw, "OrderStatus", "")))
                order.filled_quantity = _integer(getattr(raw, "VolumeTraded", order.filled_quantity))
                order.front_id = _integer(getattr(raw, "FrontID", order.front_id or 0)) or order.front_id
                order.session_id = _integer(getattr(raw, "SessionID", order.session_id or 0)) or order.session_id
                order.exchange_order_id = _text(getattr(raw, "OrderSysID", "")) or order.exchange_order_id
                status_msg = _text(getattr(raw, "StatusMsg", ""))
                if status_msg:
                    order.reason = status_msg
            event_type = EventType.ORDER_REJECTED if order.status == OrderStatus.REJECTED else EventType.ORDER
            self._runtime_events.append(Event(type=event_type, payload=order.model_dump(mode="json")))

    def _on_trade(self, raw: Any) -> None:
        order_ref = _text(getattr(raw, "OrderRef", ""))
        order_id = self._order_ids_by_ref.get(order_ref, order_ref or uuid4().hex)
        trade = TradeRecord(
            trade_id=_text(getattr(raw, "TradeID", "")) or uuid4().hex,
            order_id=order_id,
            instrument_id=_text(getattr(raw, "InstrumentID", "")) or _text(getattr(raw, "reserve1", "")),
            direction=_direction_from_ctp(_text(getattr(raw, "Direction", ""))),
            offset=_offset_from_ctp(_text(getattr(raw, "OffsetFlag", ""))),
            quantity=_integer(getattr(raw, "Volume", 0)),
            price=_decimal(getattr(raw, "Price", 0)),
        )
        with self._lock:
            self._trades.append(trade)
            self._runtime_events.append(Event(type=EventType.TRADE, payload=trade.model_dump(mode="json")))

    def _on_order_insert_error(self, raw: Any, rsp_info: Any) -> None:
        self._on_order_error(raw, rsp_info, event_type=EventType.ORDER_REJECTED)

    def _on_order_action_error(self, raw: Any, rsp_info: Any) -> None:
        self._on_order_error(raw, rsp_info, event_type=EventType.CANCEL_REJECTED)

    def _on_order_error(self, raw: Any, rsp_info: Any, *, event_type: EventType = EventType.ORDER_REJECTED) -> None:
        order_ref = _text(getattr(raw, "OrderRef", ""))
        if not order_ref:
            return
        with self._lock:
            order_id = self._order_ids_by_ref.get(order_ref)
            order = self._orders.get(order_id) if order_id else None
            if order is not None:
                order.reason = _format_rsp_error("order", rsp_info)
                if event_type == EventType.ORDER_REJECTED:
                    order.status = OrderStatus.REJECTED
                    payload = order.model_dump(mode="json")
                else:
                    payload = {
                        **order.model_dump(mode="json"),
                        "reason": order.reason,
                    }
                self._runtime_events.append(Event(type=event_type, payload=payload))

    def _require_connected(self) -> None:
        if not self._connected:
            raise CtpGatewayError("CTP gateway is not connected; call connect() first")

    def _require_tdapi(self) -> Any:
        if self._tdapi is None:
            raise CtpGatewayError("CTP tdapi is not loaded")
        return self._tdapi

    def _require_api(self) -> Any:
        if self._api is None:
            raise CtpGatewayError("CTP TraderApi is not initialized")
        return self._api


@dataclass
class _PositionAccumulator:
    instrument_id: str
    long_qty: int = 0
    short_qty: int = 0
    long_available: int = 0
    short_available: int = 0
    long_open_cost: Decimal = Decimal("0")
    short_open_cost: Decimal = Decimal("0")


def _map_ctp_account(raw: Any, *, mode: RuntimeMode) -> AccountSnapshot:
    return AccountSnapshot(
        trading_day=_text(getattr(raw, "TradingDay", "")) or "unknown",
        equity=_decimal(getattr(raw, "Balance", 0)),
        available=_decimal(getattr(raw, "Available", 0)),
        margin_used=_decimal(getattr(raw, "CurrMargin", 0)),
        daily_pnl=_decimal(getattr(raw, "PositionProfit", 0)) + _decimal(getattr(raw, "CloseProfit", 0)),
        mode=mode,
    )


def _map_ctp_order(raw: Any) -> OrderRecord:
    order_ref = _text(getattr(raw, "OrderRef", ""))
    direction = _direction_from_ctp(_text(getattr(raw, "Direction", "")))
    offset = _offset_from_ctp(_text(getattr(raw, "CombOffsetFlag", "")))
    quantity = max(_integer(getattr(raw, "VolumeTotalOriginal", 0)), 1)
    order_price_type = _text(getattr(raw, "OrderPriceType", ""))
    limit_price = _optional_positive_decimal(getattr(raw, "LimitPrice", None))
    status_msg = _text(getattr(raw, "StatusMsg", ""))
    return OrderRecord(
        order_id=uuid4().hex,
        intent_id="external",
        broker_order_ref=order_ref or None,
        front_id=_integer(getattr(raw, "FrontID", 0)) or None,
        session_id=_integer(getattr(raw, "SessionID", 0)) or None,
        exchange_order_id=_text(getattr(raw, "OrderSysID", "")) or None,
        instrument_id=_text(getattr(raw, "InstrumentID", "")) or _text(getattr(raw, "reserve1", "")),
        action=_action_from_direction_offset(direction, offset),
        direction=direction,
        offset=offset,
        quantity=quantity,
        filled_quantity=_integer(getattr(raw, "VolumeTraded", 0)),
        order_type=_order_type_from_ctp(order_price_type),
        limit_price=limit_price,
        status=_map_ctp_order_status(_text(getattr(raw, "OrderStatus", ""))),
        reason=status_msg or "ctp order return",
    )


def _map_market_tick(raw: Any) -> MarketTickSnapshot:
    return MarketTickSnapshot(
        instrument_id=_text(getattr(raw, "InstrumentID", "")) or _text(getattr(raw, "reserve1", "")),
        trading_day=_text(getattr(raw, "TradingDay", "")) or "unknown",
        update_time=_text(getattr(raw, "UpdateTime", "")) or "unknown",
        last_price=_decimal(getattr(raw, "LastPrice", 0)),
        bid_price_1=_optional_positive_decimal(getattr(raw, "BidPrice1", None)),
        ask_price_1=_optional_positive_decimal(getattr(raw, "AskPrice1", None)),
        volume=_integer(getattr(raw, "Volume", 0)),
        open_interest=_optional_positive_decimal(getattr(raw, "OpenInterest", None)),
    )


def _map_ctp_positions(rows: list[Any]) -> list[PositionSnapshot]:
    positions: dict[str, _PositionAccumulator] = {}
    for row in rows:
        instrument_id = _text(getattr(row, "InstrumentID", "")) or _text(getattr(row, "reserve1", ""))
        if not instrument_id:
            continue
        quantity = _integer(getattr(row, "Position", 0))
        if quantity <= 0:
            continue
        accumulator = positions.setdefault(
            instrument_id,
            _PositionAccumulator(instrument_id=instrument_id),
        )
        direction = _text(getattr(row, "PosiDirection", ""))
        open_cost = _decimal(getattr(row, "OpenCost", 0))
        if direction == "3":
            frozen = _integer(getattr(row, "ShortFrozen", 0))
            accumulator.short_qty += quantity
            accumulator.short_available += max(quantity - frozen, 0)
            accumulator.short_open_cost += open_cost
        else:
            frozen = _integer(getattr(row, "LongFrozen", 0))
            accumulator.long_qty += quantity
            accumulator.long_available += max(quantity - frozen, 0)
            accumulator.long_open_cost += open_cost

    snapshots = [
        PositionSnapshot(
            instrument_id=item.instrument_id,
            long_qty=item.long_qty,
            short_qty=item.short_qty,
            long_available=item.long_available,
            short_available=item.short_available,
            long_avg_price=_average_price(item.long_open_cost, item.long_qty),
            short_avg_price=_average_price(item.short_open_cost, item.short_qty),
        )
        for item in positions.values()
    ]
    return sorted(snapshots, key=lambda position: position.instrument_id)


def _average_price(open_cost: Decimal, quantity: int) -> Decimal | None:
    if quantity <= 0 or open_cost == Decimal("0"):
        return None
    return open_cost / Decimal(quantity)


def _map_direction(tdapi: Any, direction: Direction) -> str:
    if Direction(direction) == Direction.LONG:
        return tdapi.THOST_FTDC_D_Buy
    if Direction(direction) == Direction.SHORT:
        return tdapi.THOST_FTDC_D_Sell
    raise CtpGatewayError(f"CTP order direction cannot be {direction!r}")


def _map_offset(tdapi: Any, offset: OffsetFlag) -> str:
    match OffsetFlag(offset):
        case OffsetFlag.OPEN:
            return tdapi.THOST_FTDC_OF_Open
        case OffsetFlag.CLOSE:
            return tdapi.THOST_FTDC_OF_Close
        case OffsetFlag.CLOSE_TODAY:
            return tdapi.THOST_FTDC_OF_CloseToday
        case OffsetFlag.CLOSE_YESTERDAY:
            return tdapi.THOST_FTDC_OF_CloseYesterday
        case _:
            raise CtpGatewayError(f"CTP order offset cannot be {offset!r}")


def _map_order_price_type(tdapi: Any, order_type: OrderType) -> str:
    if OrderType(order_type) == OrderType.MARKET:
        return tdapi.THOST_FTDC_OPT_AnyPrice
    return tdapi.THOST_FTDC_OPT_LimitPrice


def _limit_price_for_order(intent: OrderIntent) -> Decimal:
    if OrderType(intent.order_type) == OrderType.MARKET:
        return Decimal("0")
    if intent.limit_price is None:
        raise CtpGatewayError("CTP limit order requires limit_price")
    return intent.limit_price


def _direction_from_ctp(value: str) -> Direction:
    if value == "0":
        return Direction.LONG
    if value == "1":
        return Direction.SHORT
    return Direction.NONE


def _offset_from_ctp(value: str) -> OffsetFlag:
    offset = value[:1]
    if offset == "0":
        return OffsetFlag.OPEN
    if offset == "1":
        return OffsetFlag.CLOSE
    if offset == "3":
        return OffsetFlag.CLOSE_TODAY
    if offset == "4":
        return OffsetFlag.CLOSE_YESTERDAY
    return OffsetFlag.NONE


def _order_type_from_ctp(value: str) -> OrderType:
    if value == "1":
        return OrderType.MARKET
    return OrderType.LIMIT


def _action_from_direction_offset(direction: Direction, offset: OffsetFlag) -> IntentAction:
    if offset == OffsetFlag.OPEN and direction == Direction.LONG:
        return IntentAction.OPEN_LONG
    if offset == OffsetFlag.OPEN and direction == Direction.SHORT:
        return IntentAction.OPEN_SHORT
    if offset != OffsetFlag.OPEN and direction == Direction.LONG:
        return IntentAction.CLOSE_SHORT
    if offset != OffsetFlag.OPEN and direction == Direction.SHORT:
        return IntentAction.CLOSE_LONG
    return IntentAction.WAIT


def _map_ctp_order_status(value: str) -> OrderStatus:
    if value == "0":
        return OrderStatus.FILLED
    if value in {"1", "2"}:
        return OrderStatus.PARTIALLY_FILLED
    if value == "5":
        return OrderStatus.CANCELED
    if value in {"3", "4", "a", "b", "c"}:
        return OrderStatus.ACCEPTED
    return OrderStatus.SUBMITTED


def _decimal(value: Any) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _optional_positive_decimal(value: Any) -> Decimal | None:
    decimal_value = _decimal(value)
    if decimal_value <= 0:
        return None
    return decimal_value


def _integer(value: Any) -> int:
    if value is None or value == "":
        return 0
    return int(value)


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        for encoding in ("utf-8", "gbk"):
            try:
                return value.decode(encoding).strip()
            except UnicodeDecodeError:
                continue
        return value.decode(errors="ignore").strip()
    return str(value).strip()


def _ctp_bytes(value: str) -> bytes:
    return _text(value).encode("utf-8")


def _rsp_info_has_error(rsp_info: Any) -> bool:
    if rsp_info is None:
        return False
    return _integer(getattr(rsp_info, "ErrorID", 0)) != 0


def _format_rsp_error(name: str, rsp_info: Any) -> str:
    error_id = _integer(getattr(rsp_info, "ErrorID", 0))
    message = _text(getattr(rsp_info, "ErrorMsg", ""))
    return f"CTP {name} failed: ErrorID={error_id}, ErrorMsg={message}"


_RESPONSE_FIELDS: dict[str, tuple[str, ...]] = {
    "login": ("TradingDay", "FrontID", "SessionID", "MaxOrderRef"),
    "query trading account": (
        "TradingDay",
        "Balance",
        "Available",
        "CurrMargin",
        "PositionProfit",
        "CloseProfit",
    ),
    "query investor positions": (
        "InstrumentID",
        "reserve1",
        "PosiDirection",
        "Position",
        "LongFrozen",
        "ShortFrozen",
        "OpenCost",
    ),
    "settlement confirmation": ("TradingDay", "BrokerID", "InvestorID"),
    "authenticate": ("BrokerID", "UserID", "AppID"),
}


def _snapshot_ctp_response(name: str, data: Any) -> SimpleNamespace:
    fields = _RESPONSE_FIELDS.get(name)
    if fields is None:
        fields = tuple(
            field
            for field in dir(data)
            if not field.startswith("_") and not callable(_safe_getattr(data, field))
        )
    return SimpleNamespace(**{field: _safe_getattr(data, field) for field in fields})


def _safe_getattr(data: Any, field: str) -> Any:
    try:
        return getattr(data, field)
    except Exception:
        return None


def _load_tdapi() -> Any:
    try:
        from openctp_ctp import tdapi
    except ImportError as exc:
        raise CtpGatewayError(
            "openctp-ctp is not installed. Run `./scripts/bootstrap-conda.sh` "
            "or install `pip install openctp-ctp==6.7.7.1` in the autotrading conda env."
        ) from exc
    return tdapi


def _load_mdapi() -> Any:
    try:
        from openctp_ctp import mdapi
    except ImportError as exc:
        raise CtpGatewayError(
            "openctp-ctp is not installed. Run `./scripts/bootstrap-conda.sh` "
            "or install `pip install openctp-ctp==6.7.7.1` in the autotrading conda env."
        ) from exc
    return mdapi


def _create_market_spi(mdapi: Any, gateway: OpenCtpMarketGateway) -> Any:
    class MarketSpi(mdapi.CThostFtdcMdSpi):
        def __init__(self) -> None:
            super().__init__()

        def OnFrontConnected(self) -> None:
            gateway._on_front_connected()

        def OnFrontDisconnected(self, nReason: int) -> None:
            gateway._on_front_disconnected(nReason)

        def OnRtnDepthMarketData(self, pDepthMarketData: Any) -> None:
            if pDepthMarketData is not None:
                gateway._on_depth_market_data(pDepthMarketData)

    return MarketSpi()


def _create_trader_spi(tdapi: Any, gateway: OpenCtpTraderGateway) -> Any:
    class TraderSpi(tdapi.CThostFtdcTraderSpi):
        def __init__(self) -> None:
            super().__init__()

        def OnFrontConnected(self) -> None:
            gateway._on_front_connected()

        def OnFrontDisconnected(self, nReason: int) -> None:
            gateway._on_front_disconnected(nReason)

        def OnRspAuthenticate(
            self,
            pRspAuthenticateField: Any,
            pRspInfo: Any,
            nRequestID: int,
            bIsLast: bool,
        ) -> None:
            gateway._record_response(nRequestID, pRspAuthenticateField, pRspInfo, bIsLast)

        def OnRspUserLogin(
            self,
            pRspUserLogin: Any,
            pRspInfo: Any,
            nRequestID: int,
            bIsLast: bool,
        ) -> None:
            gateway._record_response(nRequestID, pRspUserLogin, pRspInfo, bIsLast)

        def OnRspSettlementInfoConfirm(
            self,
            pSettlementInfoConfirm: Any,
            pRspInfo: Any,
            nRequestID: int,
            bIsLast: bool,
        ) -> None:
            gateway._record_response(nRequestID, pSettlementInfoConfirm, pRspInfo, bIsLast)

        def OnRspQryTradingAccount(
            self,
            pTradingAccount: Any,
            pRspInfo: Any,
            nRequestID: int,
            bIsLast: bool,
        ) -> None:
            gateway._record_response(nRequestID, pTradingAccount, pRspInfo, bIsLast)

        def OnRspQryInvestorPosition(
            self,
            pInvestorPosition: Any,
            pRspInfo: Any,
            nRequestID: int,
            bIsLast: bool,
        ) -> None:
            gateway._record_response(nRequestID, pInvestorPosition, pRspInfo, bIsLast)

        def OnRtnOrder(self, pOrder: Any) -> None:
            if pOrder is not None:
                gateway._on_order(pOrder)

        def OnRtnTrade(self, pTrade: Any) -> None:
            if pTrade is not None:
                gateway._on_trade(pTrade)

        def OnRspOrderInsert(
            self,
            pInputOrder: Any,
            pRspInfo: Any,
            nRequestID: int,
            bIsLast: bool,
        ) -> None:
            if _rsp_info_has_error(pRspInfo):
                gateway._on_order_insert_error(pInputOrder, pRspInfo)

        def OnErrRtnOrderInsert(self, pInputOrder: Any, pRspInfo: Any) -> None:
            gateway._on_order_insert_error(pInputOrder, pRspInfo)

        def OnRspOrderAction(
            self,
            pInputOrderAction: Any,
            pRspInfo: Any,
            nRequestID: int,
            bIsLast: bool,
        ) -> None:
            if _rsp_info_has_error(pRspInfo):
                gateway._on_order_action_error(pInputOrderAction, pRspInfo)

        def OnErrRtnOrderAction(self, pOrderAction: Any, pRspInfo: Any) -> None:
            gateway._on_order_action_error(pOrderAction, pRspInfo)

    return TraderSpi()
