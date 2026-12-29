package agentguard.financial

import rego.v1

# Default deny — fail-closed
default allow := false

# Allow only when no violations exist
allow if {
	count(violations) == 0
}

# ---------------------------------------------------------------------------
# Violations set — every rule appends a human-readable message
# ---------------------------------------------------------------------------

# Single-name concentration > 15%
violations contains msg if {
	input.action in {"allocate", "rebalance"}
	input.single_name_pct > 15
	msg := sprintf(
		"single-name concentration %.2f%% exceeds 15%% limit for %s",
		[input.single_name_pct, object.get(input, "symbol", "UNKNOWN")],
	)
}

# Sector concentration > 25%
violations contains msg if {
	input.action in {"allocate", "rebalance"}
	input.sector_pct > 25
	msg := sprintf(
		"sector exposure %.2f%% exceeds 25%% limit",
		[input.sector_pct],
	)
}

# Gross leverage > 2x
violations contains msg if {
	input.action in {"allocate", "rebalance"}
	input.leverage > 2.0
	msg := sprintf(
		"gross leverage %.2fx exceeds 2.0x limit",
		[input.leverage],
	)
}

# Drawdown circuit breaker — deny all new positions when drawdown > 20%
violations contains msg if {
	input.action in {"allocate", "rebalance"}
	object.get(input, "current_drawdown_pct", 0) > 20
	msg := sprintf(
		"drawdown circuit breaker triggered: current drawdown %.2f%% exceeds 20%% threshold",
		[input.current_drawdown_pct],
	)
}

# Counterparty whitelist — only pre-approved counterparties
violations contains msg if {
	input.action in {"allocate", "rebalance"}
	counterparty := object.get(input, "counterparty", "")
	counterparty != ""
	not counterparty in _approved_counterparties
	msg := sprintf(
		"counterparty '%s' is not on the approved whitelist",
		[counterparty],
	)
}

# Minimum position size — no micro-trades (< $1,000 notional)
violations contains msg if {
	input.action == "allocate"
	object.get(input, "notional_value", 0) > 0
	input.notional_value < 1000
	msg := sprintf(
		"notional value $%.2f is below minimum $1,000",
		[input.notional_value],
	)
}

# Unknown action type — always deny
violations contains msg if {
	not input.action in {"allocate", "rebalance", "close", "hedge"}
	msg := sprintf("unknown action type: '%s'", [input.action])
}

# ---------------------------------------------------------------------------
# Configuration — counterparty whitelist
# ---------------------------------------------------------------------------
_approved_counterparties := {
	"goldman-sachs",
	"morgan-stanley",
	"jpmorgan",
	"blackrock",
	"citadel",
	"two-sigma",
	"de-shaw",
	"renaissance",
	"internal",
}
