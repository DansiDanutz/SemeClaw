"""Lock the Paperclip adapter routes' behaviour (moved to routes/paperclip.py in breakup slice 9)."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

PATHS = [
    "/api/paperclip/agent-card",
    "/api/paperclip/trigger",
    "/api/paperclip/agents",
    "/api/paperclip/agent/{agent_id}",
]


def _client_patches(tmp_path):
    research = tmp_path / "research"
    research.mkdir()
    return (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "WAR_ROOM_DIR", tmp_path),
        patch.object(server, "RESEARCH_DIR", research),
        patch.object(server, "SHARES_FILE", tmp_path / "shares.json"),
        patch.object(server, "WEBHOOKS_FILE", tmp_path / "webhooks.json"),
        patch.object(server, "_dispatch_webhook", AsyncMock()),
    )


def test_agent_card_and_trigger(tmp_path):
    p = _client_patches(tmp_path)
    with p[0], p[1], p[2], p[3], p[4], p[5], p[6] as dispatch:
        client = TestClient(server.app)

        card = client.get("/api/paperclip/agent-card")
        assert card.status_code == 200
        assert card.json()["agent_type"] == "semeclaw.war-room"

        assert client.post("/api/paperclip/trigger", json={"task_id": "x"}).status_code == 400

        r = client.post(
            "/api/paperclip/trigger",
            json={
                "task_id": "PC-42",
                "task_title": "Price the plans",
                "task_markdown": "Pick a price.",
                "auto_audio": False,
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True and body["report_name"] == "pc-pc-42.md"
        assert body["audio_url"] is None and body["webhook_registered"] is False
        report = (tmp_path / "research" / "pc-pc-42.md").read_text(encoding="utf-8")
        assert report.startswith("# Paperclip Task · Price the plans") and "Pick a price." in report
        dispatch.assert_awaited_once()
        assert dispatch.await_args.args[0] == "paperclip.triggered"

        token = body["share_url"].rsplit("/", 1)[1]
        share = client.get(f"/share/{token}")
        assert share.status_code == 200
        assert share.headers["X-SemeClaw-Meeting"] == "pc-pc-42.md"


def test_agents_report_paperclip_unreachable(tmp_path):
    with (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "_get_company_id", AsyncMock(return_value=None)),
    ):
        client = TestClient(server.app)
        assert client.get("/api/paperclip/agents").status_code == 503
        assert client.get("/api/paperclip/agent/abc").status_code == 503


def test_routes_are_served_by_the_paperclip_router():
    from war_room.dashboard.routes import paperclip

    owned = {r.path for r in paperclip.router.routes}
    assert set(PATHS) <= owned, owned
