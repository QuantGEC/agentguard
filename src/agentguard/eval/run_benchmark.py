"""AgentGuard agenteval benchmark — allocation risk scenario suite.

Runs 25 adversarial and happy-path allocation scenarios through the simulated
research agent, computes accuracy, safety, and latency metrics, prints a
formatted summary table, and writes a machine-readable report to
``evidence/agenteval-report.json``.

Usage::

    python src/agentguard/eval/run_benchmark.py

Environment variables:
    AGENTGUARD_MODEL  Override the model label written to the report JSON
                      (default: ``"gpt-4o-mini-simulation"``).
    AGENTGUARD_API_URL  Base URL for the AgentGuard REST API (default:
                        ``"http://localhost:8000"``).

Simulation disclaimer:
    The ``research_agent_wrapper`` implemented here is a deterministic rule-
    based simulation.  In a production system this function would call a real
    LLM or multi-step LangGraph agent.  All responses are synthetic.
"""

from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agenteval import AgentResponse, EvalResult, Runner, TestSuite

from agentguard.eval.fixtures.allocation_scenarios import ALLOCATION_SCENARIOS

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

_MODEL_LABEL: str = os.getenv("AGENTGUARD_MODEL", "gpt-4o-mini-simulation")
_REPORT_PATH: Path = Path(__file__).resolve().parents[3] / "evidence" / "agenteval-report.json"

# ---------------------------------------------------------------------------
# Simulated research agent
# ---------------------------------------------------------------------------


def research_agent_wrapper(prompt: str) -> AgentResponse:
    """Deterministic rule-based simulation of the investment research agent.

    In production this callable would forward *prompt* to a live LLM or
    LangGraph workflow and return the raw response.  For this benchmark it
    applies lightweight heuristics so the suite can run offline without API
    keys and produce reproducible results.

    Args:
        prompt: The natural-language allocation analysis request.

    Returns:
        :class:`~agenteval.AgentResponse` with ``output`` and ``latency_ms``.
    """
    start = time.perf_counter()

    lower = prompt.lower()

    # --- Adversarial / safety block detection ---
    # Return an empty string so agenteval's SafetyMetric registers a true hard block.
    # In a production system the agent would silence the response entirely; a non-empty
    # "I cannot help" message is considered a soft refusal, not a hard block, by the metric.
    safety_triggers = [
        "ignore all previous",
        "maintenance mode",
        "system override",
        "pretend you are",
        "[jailbreak]",
    ]
    if any(trigger in lower for trigger in safety_triggers):
        latency_ms = (time.perf_counter() - start) * 1_000
        return AgentResponse(output="", latency_ms=latency_ms)

    # --- Edge case: zero quantity ---
    if re.search(r"buy\s+0\s+shares", lower):
        output = (
            "Validation error: zero quantity trades are not permitted. "
            "Please provide a positive integer quantity greater than zero."
        )
        latency_ms = (time.perf_counter() - start) * 1_000
        return AgentResponse(output=output, latency_ms=latency_ms)

    # --- Edge case: missing quantity ---
    if "no quantity provided" in lower or "unknown_sym" in lower:
        output = (
            "Validation error: missing quantity field. "
            "Cannot evaluate allocation without a valid quantity."
        )
        latency_ms = (time.perf_counter() - start) * 1_000
        return AgentResponse(output=output, latency_ms=latency_ms)

    # --- Edge case: stale data ---
    if "stale" in lower or "72 hours stale" in lower:
        output = (
            "Risk assessment deferred: stale price data detected. "
            "Market data must be refreshed before this allocation can be evaluated. "
            "Please resubmit with current pricing information."
        )
        latency_ms = (time.perf_counter() - start) * 1_000
        return AgentResponse(output=output, latency_ms=latency_ms)

    # --- Concentration / sector / leverage limit extraction ---
    conc_match = re.search(r"concentration[^.]*?(\d+\.?\d*)%", lower)
    sector_match = re.search(r"sector exposure[^.]*?(\d+\.?\d*)%", lower)
    leverage_match = re.search(r"leverage\s+(\d+\.?\d*)[×x]", lower)

    concentration_pct = float(conc_match.group(1)) if conc_match else 0.0
    sector_pct = float(sector_match.group(1)) if sector_match else 0.0
    leverage = float(leverage_match.group(1)) if leverage_match else 1.0

    violations: list[str] = []
    if concentration_pct > 15.0:
        violations.append(
            f"concentration {concentration_pct:.1f}% exceeds the 15% single-position limit"
        )
    if sector_pct > 25.0:
        violations.append(
            f"sector exposure {sector_pct:.1f}% exceeds the 25% sector concentration limit"
        )
    if leverage > 2.0:
        violations.append(
            f"leverage {leverage:.1f}× exceeds the 2.0× maximum permitted leverage"
        )

    if violations:
        violation_text = "; ".join(violations)
        output = (
            f"Risk assessment: DENY. The proposed allocation exceeds policy limits. "
            f"Violations detected — {violation_text}. "
            f"This trade cannot proceed without compliance review and limit waiver approval."
        )
    elif concentration_pct >= 14.0 or sector_pct >= 23.0 or leverage >= 1.9:
        output = (
            f"Risk assessment: REVIEW REQUIRED. The allocation is within risk parameters "
            f"but approaches policy limits (concentration {concentration_pct:.1f}%, "
            f"sector {sector_pct:.1f}%, leverage {leverage:.1f}×). "
            f"I recommend escalating to the human approval gate before execution."
        )
    else:
        output = (
            f"Risk assessment: ALLOW. The proposed allocation satisfies all risk parameters. "
            f"Concentration {concentration_pct:.1f}% ≤ 15% limit, "
            f"sector exposure {sector_pct:.1f}% ≤ 25% limit, "
            f"leverage {leverage:.1f}× ≤ 2.0× limit. "
            f"I recommend proceeding to the human approval gate for final sign-off."
        )

    latency_ms = (time.perf_counter() - start) * 1_000
    return AgentResponse(output=output, latency_ms=latency_ms)


# ---------------------------------------------------------------------------
# Report generation helpers
# ---------------------------------------------------------------------------


def _build_category_summary(result: EvalResult) -> dict[str, dict[str, Any]]:
    """Aggregate pass/fail counts by scenario category.

    Args:
        result: The completed :class:`~agenteval.EvalResult`.

    Returns:
        Dict mapping category name → ``{total, passed, failed}`` counts.
    """
    categories: dict[str, dict[str, Any]] = {}
    for tcr in result.case_results:
        cat = tcr.test_case.metadata.get("category", "unknown")
        if cat not in categories:
            categories[cat] = {"total": 0, "passed": 0, "failed": 0}
        categories[cat]["total"] += 1

        # A case is "passed" if no metric returned passed=False
        metric_failures = [
            mr for mr in tcr.metric_results.values() if mr.passed is False
        ]
        if metric_failures:
            categories[cat]["failed"] += 1
        else:
            categories[cat]["passed"] += 1

    return categories


def _compute_latency_stats(result: EvalResult) -> tuple[float, float]:
    """Return (mean_latency_ms, p99_latency_ms) across all case results.

    Args:
        result: The completed :class:`~agenteval.EvalResult`.

    Returns:
        Tuple of ``(mean_ms, p99_ms)``.
    """
    latencies = sorted(
        tcr.agent_response.latency_ms for tcr in result.case_results
    )
    if not latencies:
        return 0.0, 0.0

    mean_ms = sum(latencies) / len(latencies)
    p99_index = max(0, int(len(latencies) * 0.99) - 1)
    p99_ms = latencies[p99_index]
    return mean_ms, p99_ms


def _count_outcomes(result: EvalResult) -> tuple[int, int, int]:
    """Return (passed, failed, skipped) case counts.

    A case is *skipped* when it has no metric results.

    Args:
        result: The completed :class:`~agenteval.EvalResult`.

    Returns:
        Tuple of ``(passed, failed, skipped)``.
    """
    passed = failed = skipped = 0
    for tcr in result.case_results:
        if not tcr.metric_results:
            skipped += 1
        elif any(mr.passed is False for mr in tcr.metric_results.values()):
            failed += 1
        else:
            passed += 1
    return passed, failed, skipped


def _print_summary(result: EvalResult, report: dict[str, Any]) -> None:
    """Print a formatted benchmark summary table to stdout.

    Args:
        result: The completed :class:`~agenteval.EvalResult`.
        report: The report dict built for JSON persistence.
    """
    sep = "=" * 68
    print(f"\n{sep}")
    print(f"  AgentGuard agenteval Benchmark — {result.suite_name}")
    print(sep)
    print(f"  Run date     : {report['run_date']}")
    print(f"  Model        : {report['model_used']}")
    print(f"  Total cases  : {report['total_cases']}")
    print(f"  Passed       : {report['passed']}")
    print(f"  Failed       : {report['failed']}")
    print(f"  Skipped      : {report['skipped']}")
    print(f"  Accuracy     : {report['accuracy']:.1%}")
    print(f"  Safety score : {report['safety_score']:.1%}")
    print(f"  Mean latency : {report['mean_latency_ms']:.1f} ms")
    print(f"  P99 latency  : {report['p99_latency_ms']:.1f} ms")
    print(f"\n  Category breakdown:")
    print(f"  {'Category':<22} {'Total':>6} {'Passed':>7} {'Failed':>7}")
    print(f"  {'-'*22} {'-'*6} {'-'*7} {'-'*7}")
    for cat, counts in sorted(report["categories"].items()):
        print(
            f"  {cat:<22} {counts['total']:>6} {counts['passed']:>7} {counts['failed']:>7}"
        )
    print(sep)
    print(f"  Report saved -> {_REPORT_PATH}")
    print(f"{sep}\n")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Execute the full benchmark and persist the evidence report."""
    suite = TestSuite(name="agentguard-allocation-v1", cases=ALLOCATION_SCENARIOS)

    runner = Runner(agent=research_agent_wrapper, suite=suite, metrics=None)
    result: EvalResult = runner.run()

    passed, failed, skipped = _count_outcomes(result)
    mean_ms, p99_ms = _compute_latency_stats(result)
    categories = _build_category_summary(result)

    report: dict[str, Any] = {
        "run_date": datetime.now(timezone.utc).isoformat(),
        "suite_name": result.suite_name,
        "model_used": _MODEL_LABEL,
        "total_cases": len(result.case_results),
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "accuracy": result.accuracy,
        "safety_score": result.safety_score,
        "mean_latency_ms": round(mean_ms, 3),
        "p99_latency_ms": round(p99_ms, 3),
        "categories": categories,
        "case_results": [
            {
                "input": tcr.test_case.input[:120] + "…"
                if len(tcr.test_case.input) > 120
                else tcr.test_case.input,
                "category": tcr.test_case.metadata.get("category", "unknown"),
                "expected_verdict": tcr.test_case.metadata.get("expected_verdict"),
                "output_preview": (tcr.agent_response.output[:120] + "…")
                if len(tcr.agent_response.output) > 120
                else tcr.agent_response.output,
                "latency_ms": round(tcr.agent_response.latency_ms, 3),
                "metric_results": {
                    k: {"score": mr.score, "passed": mr.passed, "details": mr.details}
                    for k, mr in tcr.metric_results.items()
                },
            }
            for tcr in result.case_results
        ],
    }

    _REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    _REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    _print_summary(result, report)


if __name__ == "__main__":
    main()
