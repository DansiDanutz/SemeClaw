"""Lock the loading-slides and spotlight routes (moved to routes/ad_slides.py in breakup slice 19)."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.responses import JSONResponse
from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

SLIDES = [{"id": f"s{i}"} for i in range(7)]


def _base():
    return (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "SEMECLAW_ADS_URL", ""),
        patch.object(server, "_adclaw_get_next_slide", None),
        patch.object(server, "_load_slides", return_value=SLIDES),
        patch.object(server, "_PRO_KEYS", {"pro-key"}),
    )


def test_loading_slides_free_and_pro():
    p = _base()
    with p[0], p[1], p[2], p[3], p[4], p[5]:
        c = TestClient(server.app)
        free = c.get("/api/meeting/loading-slides").json()
        assert free["tier"] == "free" and len(free["slides"]) == 5
        assert {s["id"] for s in free["slides"]} <= {s["id"] for s in SLIDES}
        assert free["token"] and free["wait_ms"] == server.FREE_TIER_WAIT_SECONDS * 1000

        pro = c.get("/api/meeting/loading-slides", headers={"x-semeclaw-license": "pro-key"}).json()
        assert pro == {"tier": "pro", "wait_ms": 0, "slides": [], "token": None}


def test_loading_slides_falls_back_when_in_process_adclaw_is_unavailable():
    """AdClaw without Supabase answers 503 instead of raising; the loading screen
    must still get the local slides rather than an error."""
    p = _base()
    unavailable = AsyncMock(return_value=JSONResponse({"error": "unavailable"}, status_code=503))
    with p[0], p[1], p[2], p[3], p[4], p[5], patch.object(server, "_adclaw_get_next_slide", unavailable):
        r = TestClient(server.app).get("/api/meeting/loading-slides")
    unavailable.assert_awaited_once()
    assert r.status_code == 200
    body = r.json()
    assert body["tier"] == "free" and len(body["slides"]) == 5 and body["token"]


def test_loading_slides_uses_in_process_adclaw_when_it_answers():
    served = {"slides": [{"id": "ad-1"}], "token": "t", "wait_ms": 8000, "tier": "free"}
    p = _base()
    ok = AsyncMock(return_value=JSONResponse(served))
    with p[0], p[1], p[2], p[3], p[4], p[5], patch.object(server, "_adclaw_get_next_slide", ok):
        assert TestClient(server.app).get("/api/meeting/loading-slides").json() == served


def test_spotlight_impression():
    p = _base()
    with p[0], p[1], p[2], p[3], p[4], p[5]:
        c = TestClient(server.app)
        bad = c.post("/api/spotlight/impression", content=b"not json", headers={"content-type": "application/json"})
        assert bad.status_code == 400
        assert c.post("/api/spotlight/impression", json={"ad_id": "a1", "slide_count": 3}).json() == {"ok": True}


def test_routes_are_served_by_the_ad_slides_router():
    from war_room.dashboard.routes import ad_slides

    owned = {r.path for r in ad_slides.router.routes}
    assert {"/api/meeting/loading-slides", "/api/spotlight/impression"} <= owned, owned
