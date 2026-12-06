"""Lock the tenant cost routes (moved to routes/billing.py in breakup slice 18)."""

import sys
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402
from war_room.dashboard.routes import billing  # noqa: E402


def test_tenant_costs():
    ledger = {
        "small": {"tts_chars": 200_000},
        "big": {"tts_chars": 1_000_000, "llm_tokens": 1_000_000},
    }
    with (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.dict(billing._COST_LEDGER, ledger, clear=True),
    ):
        c = TestClient(server.app)
        one = c.get("/api/tenants/big/costs").json()
        assert one["usage"] == ledger["big"] and one["approx_cost_cents"] == 530
        assert one["pricing_notes"]["tts_chars_per_dollar"] == 200_000

        unknown = c.get("/api/tenants/nobody/costs").json()
        assert unknown["usage"] == {} and unknown["approx_cost_cents"] == 0

        every = c.get("/api/tenants/costs").json()
        assert [t["tenant_id"] for t in every] == ["big", "small"]
        assert every[1]["approx_cost_cents"] == 100


def test_cost_routes_are_served_by_the_billing_router():
    owned = {r.path for r in billing.router.routes}
    assert {"/api/tenants/{tenant_id}/costs", "/api/tenants/costs"} <= owned, owned
