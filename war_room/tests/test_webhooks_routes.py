"""Lock the webhook, SSE and share-link routes' behaviour (moved to routes/webhooks.py in breakup slice 10)."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

PATHS = [
    "/api/events",
    "/api/webhooks",
    "/api/webhooks/{hook_id}",
    "/api/meetings/{name}/share",
    "/share/{token}",
]


async def _echo_url(url):
    return url


def _patches(tmp_path):
    return (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "WEBHOOKS_FILE", tmp_path / "webhooks.json"),
        patch.object(server, "SHARES_FILE", tmp_path / "shares.json"),
        patch("war_room.security.outbound.validate_public_https_url", _echo_url),
    )


def test_webhook_register_list_delete(tmp_path):
    p = _patches(tmp_path)
    with p[0], p[1], p[2], p[3], p[4]:
        client = TestClient(server.app)
        r = client.post(
            "/api/webhooks",
            json={"url": "https://hooks.example.com/x", "events": ["meeting.finalized"], "secret": "s3"},
        )
        assert r.status_code == 200, r.text
        hook_id = r.json()["id"]

        listed = client.get("/api/webhooks").json()
        assert [h["id"] for h in listed] == [hook_id]
        assert listed[0]["secret"] == "***"

        assert client.delete(f"/api/webhooks/{hook_id}").json() == {"ok": True, "deleted": hook_id}
        assert client.delete(f"/api/webhooks/{hook_id}").status_code == 404
        assert client.get("/api/webhooks").json() == []


def test_share_link_create_and_open(tmp_path):
    report = tmp_path / "plan.md"
    report.write_text("# Plan\n", encoding="utf-8")
    p = _patches(tmp_path)
    with p[0], p[1], p[2], p[3], p[4], patch.object(server, "_find_report", return_value=report):
        client = TestClient(server.app)
        r = client.post("/api/meetings/plan.md/share")
        assert r.status_code == 200, r.text
        token = r.json()["token"]
        assert r.json()["url"].endswith(f"/share/{token}")

        page = client.get(f"/share/{token}")
        assert page.status_code == 200
        assert page.headers["X-SemeClaw-Meeting"] == "plan.md"
        assert "<html" in page.text.lower()

        assert client.get("/share/nope").status_code == 410

    with p[0], p[1], p[3], patch.object(server, "_find_report", return_value=None):
        assert TestClient(server.app).post("/api/meetings/missing.md/share").status_code == 404


def test_dispatch_reaches_an_sse_subscriber(tmp_path):
    """/api/events registers a queue that _dispatch_webhook fans out to."""

    async def run():
        with (
            patch.object(server, "WEBHOOKS_FILE", tmp_path / "webhooks.json"),
            patch("war_room.v1.webhooks.dispatch", AsyncMock()),
        ):
            before = set(server._SSE_SUBSCRIBERS)
            from war_room.dashboard.routes import webhooks

            resp = await webhooks.api_events(tenant=None, events="meeting.finalized")
            stream = resp.body_iterator
            hello = await stream.__anext__()
            assert hello.startswith("event: connected")
            (q,) = set(server._SSE_SUBSCRIBERS) - before
            await server._dispatch_webhook("meeting.finalized", {"meeting_id": "m-1"})
            frame = await asyncio.wait_for(stream.__anext__(), 5)
            assert frame.startswith("event: meeting.finalized") and '"m-1"' in frame
            await stream.aclose()
            assert q not in server._SSE_SUBSCRIBERS

    asyncio.run(run())


def test_routes_are_served_by_the_webhooks_router():
    from war_room.dashboard.routes import webhooks

    owned = {r.path for r in webhooks.router.routes}
    assert set(PATHS) <= owned, owned
