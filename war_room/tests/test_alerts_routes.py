"""Lock the alert-dan and morning-brief routes (moved to routes/alerts.py in breakup slice 16)."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))  # no ~/.openclaw fallbacks
    for k in ("DLS_DAVID_BOT_TOKEN", "DLS_DAN_CHAT_ID", "DLS_TELEGRAM_BOT_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    with patch.object(server, "SEMECLAW_API_KEY", ""), patch.object(server, "_is_loopback_request", return_value=True):
        yield monkeypatch


def test_alert_dan(env):
    c = TestClient(server.app)
    assert c.post("/api/alert-dan", json={"message": "  "}).status_code == 400
    assert c.post("/api/alert-dan", json={"message": "fire"}).status_code == 503

    env.setenv("DLS_DAVID_BOT_TOKEN", "tok")
    env.setenv("DLS_DAN_CHAT_ID", "42")
    post = AsyncMock(return_value=SimpleNamespace(status_code=200, text="ok"))
    with patch("httpx.AsyncClient.post", post):
        r = c.post("/api/alert-dan", json={"message": "fire"})
    assert r.json() == {"ok": True}
    url = post.await_args.args[0]
    sent = post.await_args.kwargs["json"]
    assert url == "https://api.telegram.org/bottok/sendMessage"
    assert sent["chat_id"] == "42" and sent["text"].endswith("fire")


def test_morning_brief(env):
    c = TestClient(server.app)
    assert c.post("/api/morning-brief").status_code == 503

    env.setenv("DLS_DAVID_BOT_TOKEN", "tok")
    post = AsyncMock(return_value=SimpleNamespace(status_code=500, text="telegram down"))
    with (
        patch.object(server, "_get_company_id", AsyncMock(return_value=None)),
        patch.object(server, "_supa", AsyncMock(side_effect=RuntimeError("no supabase"))),
        patch("httpx.AsyncClient.post", post),
    ):
        r = c.post("/api/morning-brief")
    assert r.status_code == 502 and r.json()["error"] == "telegram down"
    sent = post.await_args.kwargs["json"]
    assert sent["chat_id"] == "424184493"  # documented fallback chat id
    assert "Morning Brief" in sent["text"] and "0 agents" in sent["text"] and "N/A" in sent["text"]


def test_routes_are_served_by_the_alerts_router():
    from war_room.dashboard.routes import alerts

    owned = {r.path for r in alerts.router.routes}
    assert {"/api/alert-dan", "/api/morning-brief"} <= owned, owned
