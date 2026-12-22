package agentguard.financial

import rego.v1

# Default deny — fail-closed
default allow := false

# Allow only when no violations exist
allow if {
	count(violations) == 0
}

# --- Violation rules ---

violations contains msg if {
	input.action == "allocate"
	input.single_name_pct > 15
	msg := sprintf(
		"single-name concentration %.2f%% exceeds 15%% limit",
		[input.single_name_pct],
	)
}

violations contains msg if {
	input.action == "allocate"
	input.sector_pct > 30
	msg := sprintf(
		"sector exposure %.2f%% exceeds 30%% limit",
		[input.sector_pct],
	)
}

violations contains msg if {
	input.action == "allocate"
	input.leverage > 2.0
	msg := sprintf(
		"leverage %.2fx exceeds 2.0x limit",
		[input.leverage],
	)
}

# Unknown action type is always denied
violations contains msg if {
	not input.action in {"allocate", "rebalance", "close"}
	msg := sprintf("unknown action type: %s", [input.action])
}
