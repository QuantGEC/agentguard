"""OPA REST API client — fail-closed by design.

If OPA is unreachable or returns an unexpected response, the decision
is always DENY. There is no default-allow path.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
import structlog

from agentguard.core.config import settings
from agentguard.core.models import PolicyCheckRequest, PolicyCheckResponse, PolicyDecision

log = structlog.get_logger(__name__)


class OPAClient:
    """Thin async wrapper around the OPA REST API."""

    def __init__(self, base_url: str | None = None, timeout: float | None = None) -> None:
        self._base_url = (base_url or settings.opa_url).rstrip("/")
        self._timeout = timeout or settings.opa_timeout_seconds

    async def check(
        self,
        request: PolicyCheckRequest,
        policy_path: str = "agentguard/financial",
    ) -> PolicyCheckResponse:
        """Evaluate a policy against the OPA sidecar.

        Always returns DENY if OPA is unreachable, times out, or returns
        an unexpected payload (fail-closed).
        """
        url = f"{self._base_url}/v1/data/{policy_path.replace('.', '/')}"
        # The Rego policy accesses fields at the top level of `input`
        # (e.g. input.action, input.single_name_pct).  Sending the payload
        # dict directly — which already contains "action" — is the correct
        # format.  Wrapping in model_dump() would nest values under
        # input.payload.*, which Rego would never find.
        input_doc = {"input": request.payload}

        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(url, json=input_doc)
                latency_ms = (time.perf_counter() - start) * 1000

                resp.raise_for_status()
                body: dict[str, Any] = resp.json()

                result = body.get("result", {})
                allowed: bool = result.get("allow", False)
                violations: list[str] = list(result.get("violations", []))

                decision = PolicyDecision.ALLOW if allowed else PolicyDecision.DENY

                log.info(
                    "opa_policy_checked",
                    agent_id=request.agent_id,
                    action=request.action,
                    decision=decision,
                    violations=violations,
                    latency_ms=round(latency_ms, 2),
                )

                return PolicyCheckResponse(
                    decision=decision,
                    policy_path=policy_path,
                    violations=violations,
                    latency_ms=round(latency_ms, 2),
                )

        except httpx.TimeoutException:
            latency_ms = (time.perf_counter() - start) * 1000
            log.error("opa_timeout", url=url, latency_ms=round(latency_ms, 2))
            return self._deny(policy_path, latency_ms, ["OPA timeout — fail-closed"])

        except httpx.HTTPStatusError as exc:
            latency_ms = (time.perf_counter() - start) * 1000
            log.error("opa_http_error", status=exc.response.status_code)
            return self._deny(
                policy_path, latency_ms, [f"OPA HTTP {exc.response.status_code} — fail-closed"]
            )

        except Exception as exc:  # noqa: BLE001
            latency_ms = (time.perf_counter() - start) * 1000
            log.error("opa_unreachable", error=str(exc))
            return self._deny(policy_path, latency_ms, ["OPA unreachable — fail-closed"])

    @staticmethod
    def _deny(policy_path: str, latency_ms: float, violations: list[str]) -> PolicyCheckResponse:
        return PolicyCheckResponse(
            decision=PolicyDecision.DENY,
            policy_path=policy_path,
            violations=violations,
            latency_ms=round(latency_ms, 2),
        )
