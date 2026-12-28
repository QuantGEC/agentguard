"""Tests for deterministic financial limit checks."""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from agentguard.financial.limits import (
    ROUND_HALF_UP,
    AllocationRequest,
    LimitCheckResult,
    PositionLimits,
    check_limits,
)


def make_request(
    symbol: str = "AAPL",
    quantity: str = "100",
    price: str = "150.00",
    nav: str = "1000000.00",
    sector_pct: str = "0",
    leverage: str = "1.00",
) -> AllocationRequest:
    return AllocationRequest(
        agent_id="test-agent",
        symbol=symbol,
        quantity=Decimal(quantity),
        price=Decimal(price),
        portfolio_nav=Decimal(nav),
        current_sector_exposure_pct=Decimal(sector_pct),
        current_leverage=Decimal(leverage),
    )


def test_position_value_is_exact():
    req = make_request(quantity="100", price="150.00")
    assert req.position_value() == Decimal("15000.00")


def test_concentration_pct_is_exact():
    # 15000 / 1000000 * 100 = 1.5%
    req = make_request(quantity="100", price="150.00", nav="1000000.00")
    assert req.concentration_pct() == Decimal("1.5000")


def test_allows_valid_allocation():
    req = make_request(quantity="100", price="150.00", nav="1000000.00")
    result = check_limits(req)
    assert result.passed is True
    assert result.violations == []


def test_blocks_single_name_concentration():
    # 200000 / 1000000 = 20% — exceeds 15% limit
    req = make_request(quantity="1000", price="200.00", nav="1000000.00")
    result = check_limits(req)
    assert result.passed is False
    rules = [v.rule for v in result.violations]
    assert "single_name_concentration" in rules


def test_blocks_sector_concentration():
    # position is 5%, but existing sector exposure is 28% → 33% total
    req = make_request(
        quantity="250", price="200.00", nav="1000000.00", sector_pct="28"
    )
    result = check_limits(req)
    assert result.passed is False
    rules = [v.rule for v in result.violations]
    assert "sector_concentration" in rules


def test_blocks_leverage_breach():
    req = make_request(leverage="2.50")
    result = check_limits(req)
    assert result.passed is False
    rules = [v.rule for v in result.violations]
    assert "leverage" in rules


def test_multiple_violations_all_reported():
    req = make_request(
        quantity="2000", price="200.00", nav="1000000.00",
        sector_pct="28", leverage="2.50"
    )
    result = check_limits(req)
    assert result.passed is False
    assert len(result.violations) >= 2


def test_zero_nav_raises():
    with pytest.raises(ValueError, match="portfolio_nav cannot be zero"):
        req = make_request(nav="0")
        req.concentration_pct()


@given(
    quantity=st.decimals(min_value=Decimal("1"), max_value=Decimal("1000000"), places=2),
    price=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("10000"), places=2),
    nav=st.decimals(min_value=Decimal("1"), max_value=Decimal("1000000000"), places=2),
)
@settings(max_examples=500, suppress_health_check=[HealthCheck.too_slow])
def test_position_value_invariant(quantity: Decimal, price: Decimal, nav: Decimal):
    """position_value must always equal quantity * price (rounded to cents)."""
    req = AllocationRequest(
        agent_id="test",
        symbol="X",
        quantity=quantity,
        price=price,
        portfolio_nav=nav,
    )
    expected = (quantity * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert req.position_value() == expected
