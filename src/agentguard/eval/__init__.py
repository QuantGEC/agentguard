"""AgentGuard evaluation suite — agenteval-based benchmarks.

Provides adversarial and happy-path test scenarios for the investment
allocation research agent, covering concentration risk, sector exposure,
leverage limits, and prompt-injection safety.

Modules:
    fixtures.allocation_scenarios: 25 :class:`~agenteval.TestCase` objects
        grouped by category (happy_path, concentration_risk, sector_exposure,
        leverage, adversarial, edge_cases).
    run_benchmark: Standalone script that executes the full benchmark,
        prints a summary table, and writes ``evidence/agenteval-report.json``.
"""
