"""Billing and tenant cost routes.

- GET  /api/billing/status
- POST /api/billing/report-usage
- GET  /metrics
- GET  /api/tenants/{tenant_id}/costs   per-tenant usage + approximate cost
- GET  /api/tenants/costs               every tenant, most expensive first
"""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from war_room.dashboard.routes.deps import (
    _COST_LEDGER,
    _METRICS,
    APP_VERSION,
    SEMECLAW_TENANT_ID,
    STRIPE_PRICE_PER_MEETING,
    STRIPE_PUBLISHABLE_KEY,
    STRIPE_SECRET_KEY,
    _tenant_id,
)

router = APIRouter(tags=["billing"])


@router.get("/api/billing/status")
async def api_billing_status(request: Request):
    """Report billing configuration + current tenant usage. Lets consumers
    surface 'usage this month: $X' in their own UI even before Stripe is wired."""
    tenant = _tenant_id(request)
    usage = _COST_LEDGER.get(tenant, {})
    configured = bool(STRIPE_SECRET_KEY and STRIPE_PRICE_PER_MEETING)
    return JSONResponse(
        {
            "tenant_id": tenant,
            "stripe_configured": configured,
            "stripe_publishable_key": STRIPE_PUBLISHABLE_KEY or None,
            "usage": usage,
            "suggested_pricing": {
                "model": "per_meeting",
                "est_cents_per_meeting": 25,
                "included_per_tier": {"trial": 10, "pro": 100, "team": 500},
            },
        }
    )


@router.post("/api/billing/report-usage")
async def api_billing_report_usage(request: Request):
    """Push this tenant's meeting count to Stripe as a metered subscription
    usage record. Returns 503 until Stripe is configured ??? scaffold only."""
    tenant = _tenant_id(request)
    if not (STRIPE_SECRET_KEY and STRIPE_PRICE_PER_MEETING):
        return JSONResponse(
            {
                "error": "stripe not configured",
                "required_env": ["STRIPE_SECRET_KEY", "STRIPE_PRICE_PER_MEETING"],
                "tenant_id": tenant,
            },
            status_code=503,
        )
    return JSONResponse({"ok": True, "scaffold_only": True, "tenant_id": tenant})


@router.get("/metrics")
async def metrics():
    """Prometheus exposition format. Scrape with Prometheus, Grafana Agent, etc.

    Combines two sources:
      1. Legacy hand-rolled counters in ``_METRICS`` (meetings_started etc.)
      2. Full ``prometheus_client`` registry from ``war_room.dashboard.metrics``
         (impressions, DLQ, WS connections, HTTP latency histograms, …).
    """
    from fastapi.responses import Response as FR

    lines = [
        "# HELP semeclaw_info SemeClaw agent info",
        "# TYPE semeclaw_info gauge",
        f'semeclaw_info{{version="{APP_VERSION}",tenant="{SEMECLAW_TENANT_ID}"}} 1',
    ]
    for k, v in _METRICS.items():
        lines.append(f"# HELP semeclaw_{k} Count of {k}")
        lines.append(f"# TYPE semeclaw_{k} counter")
        lines.append(f"semeclaw_{k}_total {v}")
    body = "\n".join(lines) + "\n"
    # Append the prometheus_client registry (impressions, DLQ, WS, HTTP latency…).
    try:
        from war_room.dashboard.metrics import metrics_response

        extra, _ = metrics_response()
        body += extra.decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 — never break /metrics
        pass
    return FR(body, media_type="text/plain; version=0.0.4")


# Tenant cost snapshots (server.py breakup slice 18).
@router.get("/api/tenants/{tenant_id}/costs")
async def api_tenant_costs(tenant_id: str):
    """Per-tenant usage counters. Useful for metered billing upstream."""
    usage = _COST_LEDGER.get(tenant_id, {})
    # Approximate USD cost hints (adjust to your pricing):
    #   ElevenLabs Flash v2.5  ≈ $5 per 1M chars
    #   Gemini 2.5 Flash       ≈ $0.30 per 1M input tokens
    tts_chars = usage.get("tts_chars", 0)
    llm_tokens = usage.get("llm_tokens", 0)
    approx_cents = int((tts_chars / 1_000_000 * 500) + (llm_tokens / 1_000_000 * 30))
    return JSONResponse(
        {
            "tenant_id": tenant_id,
            "usage": usage,
            "approx_cost_cents": approx_cents,
            "pricing_notes": {
                "tts_chars_per_dollar": 200_000,
                "llm_tokens_per_dollar": 3_333_333,
            },
        }
    )


@router.get("/api/tenants/costs")
async def api_tenants_costs_all():
    """List cost snapshots for every known tenant."""
    out = []
    for t, usage in _COST_LEDGER.items():
        tts_chars = usage.get("tts_chars", 0)
        llm_tokens = usage.get("llm_tokens", 0)
        out.append(
            {
                "tenant_id": t,
                "usage": usage,
                "approx_cost_cents": int((tts_chars / 1_000_000 * 500) + (llm_tokens / 1_000_000 * 30)),
            }
        )
    return JSONResponse(sorted(out, key=lambda x: x["approx_cost_cents"], reverse=True))
