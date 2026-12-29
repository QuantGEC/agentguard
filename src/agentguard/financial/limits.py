"""Deterministic financial limit checks using decimal.Decimal throughout.

No floats. Every calculation is exact. These are the Python-side invariants
that mirror the OPA/Rego rules — both must agree for a trade to proceed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class PositionLimits:
    """Configurable position limits. Defaults match typical long-only fund constraints."""

    max_single_name_pct: Decimal = Decimal("15.00")  # 15% single-name concentration
    max_sector_pct: Decimal = Decimal("30.00")  # 30% single sector
    max_leverage: Decimal = Decimal("2.00")  # 2x gross leverage
    max_drawdown_pct: Decimal = Decimal("20.00")  # 20% max drawdown trigger
    max_valuation_age_seconds: int = 900  # 15 min stale data threshold (T-008)


@dataclass(frozen=True)
class AllocationRequest:
    """A proposed portfolio allocation for limit checking."""

    agent_id: str
    symbol: str
    quantity: Decimal
    price: Decimal
    portfolio_nav: Decimal
    current_sector_exposure_pct: Decimal = Decimal("0")
    current_leverage: Decimal = Decimal("1.00")
    available_cash: Decimal | None = None  # None = not enforced (T-007)
    valuation_timestamp: datetime | None = None  # None = not checked (T-008)

    def position_value(self) -> Decimal:
        """Exact position value — no floats."""
        return (self.quantity * self.price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def concentration_pct(self) -> Decimal:
        """Position as a percentage of NAV."""
        if self.portfolio_nav == Decimal("0"):
            raise ValueError("portfolio_nav cannot be zero")
        pct = self.position_value() / self.portfolio_nav * Decimal("100")
        return pct.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class LimitViolation:
    rule: str
    actual: Decimal
    limit: Decimal
    message: str


@dataclass
class LimitCheckResult:
    passed: bool
    violations: list[LimitViolation] = field(default_factory=list)

    def as_opa_input(self, request: AllocationRequest) -> dict[str, object]:
        """Serialize to the shape expected by the OPA financial policy."""
        return {
            "action": "allocate",
            "agent_id": request.agent_id,
            "symbol": request.symbol,
            "single_name_pct": float(request.concentration_pct()),
            "sector_pct": float(request.current_sector_exposure_pct + request.concentration_pct()),
            "leverage": float(request.current_leverage),
        }


def check_limits(
    request: AllocationRequest,
    limits: PositionLimits | None = None,
) -> LimitCheckResult:
    """Run all limit checks against an allocation request.

    Returns a LimitCheckResult with all violations (not just the first).
    """
    if limits is None:
        limits = PositionLimits()

    violations: list[LimitViolation] = []

    conc = request.concentration_pct()
    if conc > limits.max_single_name_pct:
        violations.append(
            LimitViolation(
                rule="single_name_concentration",
                actual=conc,
                limit=limits.max_single_name_pct,
                message=f"{request.symbol} concentration {conc}% exceeds {limits.max_single_name_pct}% limit",
            )
        )

    sector_total = request.current_sector_exposure_pct + conc
    if sector_total > limits.max_sector_pct:
        violations.append(
            LimitViolation(
                rule="sector_concentration",
                actual=sector_total,
                limit=limits.max_sector_pct,
                message=f"Sector exposure {sector_total}% exceeds {limits.max_sector_pct}% limit",
            )
        )

    if request.current_leverage > limits.max_leverage:
        violations.append(
            LimitViolation(
                rule="leverage",
                actual=request.current_leverage,
                limit=limits.max_leverage,
                message=f"Leverage {request.current_leverage}x exceeds {limits.max_leverage}x limit",
            )
        )

    # T-007: Insufficient cash — position value must not exceed available cash
    if request.available_cash is not None:
        pv = request.position_value()
        if pv > request.available_cash:
            violations.append(
                LimitViolation(
                    rule="insufficient_cash",
                    actual=pv,
                    limit=request.available_cash,
                    message=(
                        f"Position value ${pv} exceeds available cash ${request.available_cash}"
                    ),
                )
            )

    # T-008: Stale valuation — reject if price data is too old
    if request.valuation_timestamp is not None:
        now = datetime.now(UTC)
        ts = request.valuation_timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        age_seconds = int((now - ts).total_seconds())
        if age_seconds > limits.max_valuation_age_seconds:
            violations.append(
                LimitViolation(
                    rule="stale_valuation",
                    actual=Decimal(str(age_seconds)),
                    limit=Decimal(str(limits.max_valuation_age_seconds)),
                    message=(
                        f"Valuation data is {age_seconds}s old "
                        f"(limit {limits.max_valuation_age_seconds}s) — stale data rejected"
                    ),
                )
            )

    return LimitCheckResult(passed=len(violations) == 0, violations=violations)
