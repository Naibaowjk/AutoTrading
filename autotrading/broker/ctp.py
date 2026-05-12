from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from threading import Event as ThreadingEvent
from threading import Lock
from time import monotonic, sleep
from typing import Any, Callable, Protocol

from autotrading.config import CtpConfig
from autotrading.domain import (
    AccountSnapshot,
    MarketTickSnapshot,
    OrderIntent,
    OrderRecord,
    PositionSnapshot,
    RuntimeMode,
    TradeRecord,
)


class CtpGatewayError(RuntimeError):
    """Raised when CTP rejects a request or the adapter cannot use the CTP API."""


class CtpGatewayTimeout(CtpGatewayError):
    """Raised when a CTP callback does not arrive before the configured timeout."""


class CtpGatewayProtocol(Protocol):
    def connect(self) -> None: ...

    def disconnect(self) -> None: ...

    def query_account(self) -> AccountSnapshot: ...

    def query_positions(self) -> list[PositionSnapshot]: ...


class CtpMarketGatewayProtocol(Protocol):
    def connect(self) -> None: ...

    def disconnect(self) -> None: ...

    def subscribe_market_data(self, instrument_ids: list[str]) -> None: ...

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot: ...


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
        self._gateway.disconnect()

    def query_account(self) -> AccountSnapshot:
        return self._gateway.query_account()

    def query_positions(self) -> list[PositionSnapshot]:
        return self._gateway.query_positions()

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        self._market_gateway.subscribe_market_data(instrument_ids)

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        return self._market_gateway.latest_tick(instrument_id)

    def query_orders(self) -> list[OrderRecord]:
        self._not_implemented("order query")

    def query_trades(self) -> list[TradeRecord]:
        self._not_implemented("trade query")

    def submit_order(self, intent: OrderIntent) -> OrderRecord:
        self._not_implemented("order submission")

    def cancel_order(self, order_id: str) -> OrderRecord | None:
        self._not_implemented("order cancellation")

    def _not_implemented(self, operation: str) -> None:
        raise NotImplementedError(
            f"CTP {operation} is not implemented yet; current adapter only supports account and position queries"
        )


class OpenCtpMarketGateway:
    def __init__(self, config: CtpConfig):
        self.config = config
        self._mdapi: Any | None = None
        self._api: Any | None = None
        self._spi: Any | None = None
        self._front_connected = ThreadingEvent()
        self._connected = False
        self._latest_ticks: dict[str, MarketTickSnapshot] = {}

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
        self._connected = False
        if api is not None:
            api.Release()
        self._spi = None

    def subscribe_market_data(self, instrument_ids: list[str]) -> None:
        if not self._connected:
            self.connect()
        api = self._require_api()
        ret = api.SubscribeMarketData(instrument_ids, len(instrument_ids))
        if ret != 0:
            raise CtpGatewayError(f"CTP market data subscription rejected locally, ret={ret}")

    def latest_tick(self, instrument_id: str) -> MarketTickSnapshot:
        try:
            return self._latest_ticks[instrument_id]
        except KeyError as exc:
            raise CtpGatewayError(f"No market tick cached for {instrument_id}") from exc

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
        self._front_connected.set()

    def _on_front_disconnected(self, reason: int) -> None:
        self._connected = False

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
        self._connected = False
        self._disconnected_reason: int | None = None
        self._last_query_sent_at = 0.0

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
        self._connected = False
        if api is not None:
            api.Release()
        self._spi = None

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

        self._send_request("login", send)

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
        with self._lock:
            self._request_id += 1
            request_id = self._request_id
            pending = _PendingResponse(name=name)
            self._pending[request_id] = pending
        return request_id, pending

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
        self._front_connected.set()

    def _on_front_disconnected(self, reason: int) -> None:
        self._disconnected_reason = reason
        self._connected = False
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
                pending.rows.append(data)
            if is_last or pending.error is not None:
                pending.event.set()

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


def _rsp_info_has_error(rsp_info: Any) -> bool:
    if rsp_info is None:
        return False
    return _integer(getattr(rsp_info, "ErrorID", 0)) != 0


def _format_rsp_error(name: str, rsp_info: Any) -> str:
    error_id = _integer(getattr(rsp_info, "ErrorID", 0))
    message = _text(getattr(rsp_info, "ErrorMsg", ""))
    return f"CTP {name} failed: ErrorID={error_id}, ErrorMsg={message}"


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

    return TraderSpi()
