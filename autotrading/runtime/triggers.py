from __future__ import annotations

from decimal import Decimal

from autotrading.domain import MarketTickSnapshot


def evaluate_trigger_expression(expression: str, *, tick: MarketTickSnapshot) -> bool:
    parts = expression.split()
    if len(parts) != 3:
        raise ValueError(f"Unsupported trigger expression: {expression}")

    lhs, operator, rhs = parts
    if lhs != "last_price":
        raise ValueError(f"Unsupported trigger lhs: {lhs}")

    target = Decimal(rhs)
    if operator == ">=":
        return tick.last_price >= target
    if operator == "<=":
        return tick.last_price <= target
    if operator == ">":
        return tick.last_price > target
    if operator == "<":
        return tick.last_price < target
    if operator == "==":
        return tick.last_price == target
    raise ValueError(f"Unsupported trigger operator: {operator}")
