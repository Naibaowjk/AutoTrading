from decimal import Decimal

from autotrading.broker.paper import PaperBrokerAdapter
from autotrading.domain import Direction, IntentAction, OffsetFlag, OrderIntent, OrderStatus, OrderType


def test_paper_broker_fills_market_order_immediately():
    broker = PaperBrokerAdapter(last_prices={"UR609": Decimal("1888")})
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.MARKET,
        reason="test fill",
    )

    order = broker.submit_order(intent)
    trades = broker.query_trades()

    assert order.status == OrderStatus.FILLED
    assert order.filled_quantity == 1
    assert len(trades) == 1
    assert trades[0].price == Decimal("1888")


def test_paper_broker_rejects_order_without_market_price():
    broker = PaperBrokerAdapter()
    intent = OrderIntent(
        instrument_id="UR609",
        action=IntentAction.OPEN_LONG,
        direction=Direction.LONG,
        offset=OffsetFlag.OPEN,
        quantity=1,
        order_type=OrderType.MARKET,
        reason="missing price",
    )

    order = broker.submit_order(intent)

    assert order.status == OrderStatus.REJECTED
    assert order.reason == "missing last price for paper fill"
