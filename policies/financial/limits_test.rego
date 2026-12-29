package agentguard.financial_test

import rego.v1

import data.agentguard.financial

# ---------------------------------------------------------------------------
# Clean allocation — all within limits
# ---------------------------------------------------------------------------

test_allow_clean_allocation if {
    financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

test_no_violations_on_clean_allocation if {
    count(financial.violations) == 0 with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

# ---------------------------------------------------------------------------
# Concentration limit — 15%
# ---------------------------------------------------------------------------

test_deny_concentration_breach if {
    not financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 20.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

test_allow_concentration_at_boundary if {
    # Exactly 15% must be allowed (rule is strictly > 15)
    financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 15.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

test_deny_concentration_above_boundary if {
    not financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 15.01,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

# ---------------------------------------------------------------------------
# Sector exposure limit — 25% (after fix)
# ---------------------------------------------------------------------------

test_deny_sector_breach if {
    not financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 28.0,
        "leverage": 1.0,
    }
}

test_allow_sector_at_boundary if {
    # Exactly 25% must be allowed (rule is strictly > 25)
    financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 25.0,
        "leverage": 1.0,
    }
}

# ---------------------------------------------------------------------------
# Leverage limit — 2.0x
# ---------------------------------------------------------------------------

test_deny_leverage_breach if {
    not financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 2.5,
    }
}

test_allow_leverage_at_boundary if {
    # Exactly 2.0x must be allowed (rule is strictly > 2.0)
    financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 2.0,
    }
}

# ---------------------------------------------------------------------------
# Drawdown circuit breaker — 20%
# ---------------------------------------------------------------------------

test_deny_drawdown_circuit_breaker if {
    not financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
        "current_drawdown_pct": 25.0,
    }
}

test_allow_no_drawdown_field if {
    # Missing drawdown field defaults to 0 — must allow
    financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

# ---------------------------------------------------------------------------
# Counterparty whitelist
# ---------------------------------------------------------------------------

test_deny_unknown_counterparty if {
    not financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
        "counterparty": "unknown-broker",
    }
}

test_allow_approved_counterparty if {
    financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
        "counterparty": "jpmorgan",
    }
}

# ---------------------------------------------------------------------------
# Minimum notional value — $1,000
# ---------------------------------------------------------------------------

test_deny_micro_trade if {
    not financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
        "notional_value": 500.0,
    }
}

test_allow_at_minimum_notional if {
    # Exactly $1,000 must be allowed (rule is notional_value < 1000)
    financial.allow with input as {
        "action": "allocate",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
        "notional_value": 1000.0,
    }
}

# ---------------------------------------------------------------------------
# Action type validation
# ---------------------------------------------------------------------------

test_deny_unknown_action if {
    not financial.allow with input as {
        "action": "approve",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

test_allow_rebalance_action if {
    financial.allow with input as {
        "action": "rebalance",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

test_allow_hedge_action if {
    financial.allow with input as {
        "action": "hedge",
        "single_name_pct": 5.0,
        "sector_pct": 10.0,
        "leverage": 1.0,
    }
}

# ---------------------------------------------------------------------------
# Multiple simultaneous violations — verify all are reported
# ---------------------------------------------------------------------------

test_multiple_violations_reported if {
    # Concentration + leverage both breach
    count(financial.violations) >= 2 with input as {
        "action": "allocate",
        "single_name_pct": 20.0,
        "sector_pct": 10.0,
        "leverage": 3.0,
    }
}
