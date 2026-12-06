"""server.py and the extracted routers must share one metrics registry and one cost ledger.

A duplicate copy in server.py once made /metrics ignore every counter bumped in
server.py, and made /api/tenants/{id}/costs ignore TTS usage recorded by
routes/voice.py.
"""

import sys
from pathlib import Path

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402
from war_room.dashboard.routes import deps  # noqa: E402


def test_server_shares_the_deps_registries():
    assert server._METRICS is deps._METRICS
    assert server._bump is deps._bump
    assert server._COST_LEDGER is deps._COST_LEDGER
    assert server._cost_bump is deps._cost_bump


def test_server_side_bumps_reach_metrics():
    client = TestClient(server.app)
    before = deps._METRICS.get("questions_asked", 0)
    server._bump("questions_asked", 3)
    body = client.get("/metrics").text
    assert f"semeclaw_questions_asked_total {before + 3}" in body


def test_router_cost_bumps_reach_tenant_costs():
    client = TestClient(server.app)
    tenant = "registry-test-tenant"
    deps._COST_LEDGER.pop(tenant, None)
    deps._cost_bump(tenant, "tts_chars", 1234)
    usage = client.get(f"/api/tenants/{tenant}/costs").json()["usage"]
    assert usage == {"tts_chars": 1234}
