"""The dashboard's live Task Meeting must run, separately from the Telegram bridge's meetings.

routes/meetings.py took over POST /api/meeting/task (and the history detail) for the Telegram
bridge with a synchronous engine that broadcasts nothing, while the dashboard drew its Task
Meeting stage only from the old engine's meeting_task_* WebSocket events: the stage stayed
empty, and history, answer and comment found no session.
"""

import asyncio
import sys
import time
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

_real_sleep = asyncio.sleep


async def _no_wait(_delay=0, *args, **kwargs):
    await _real_sleep(0)


def _start_and_finish(client, events):
    """Start a dashboard task meeting (no LLM reachable: fallback script) and wait for it."""
    r = client.post("/api/task-meeting/start", json={"task": "Ship the billing page", "lang": "en"})
    assert r.status_code == 200, r.text
    meeting_id = r.json()["meeting_id"]
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if any(e.get("type") == "meeting_task_complete" and e.get("meeting_id") == meeting_id for e in events):
            break
        time.sleep(0.05)  # the meeting runs on the client's event-loop thread
    return meeting_id


def test_dashboard_task_meeting_runs_and_is_listed():
    events: list[dict] = []

    async def record(msg):
        events.append(msg)

    with (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "_AI_MODELS", []),
        patch.object(server.manager, "broadcast", side_effect=record),
        patch("asyncio.sleep", _no_wait),
    ):
        with TestClient(server.app) as client:
            meeting_id = _start_and_finish(client, events)

            kinds = [e["type"] for e in events if e.get("meeting_id") == meeting_id]
            assert kinds[0] == "meeting_task_start"
            assert "meeting_task_message" in kinds
            assert kinds[-1] == "meeting_task_complete"

            listed = client.get("/api/meeting/history").json()
            mine = next(m for m in listed if m["id"] == meeting_id)
            assert mine["status"] == "complete"
            assert mine["task"] == "Ship the billing page"

            detail = client.get(f"/api/task-meeting/history/{meeting_id}").json()
            assert detail["id"] == meeting_id
            assert len(detail["turns"]) >= 3

            assert (
                client.post(f"/api/meeting/task/{meeting_id}/comment", json={"comment": "Keep it small"}).status_code
                == 200
            )
            assert client.post(f"/api/meeting/task/{meeting_id}/answer", json={"answer": "Yes"}).status_code == 200


def test_telegram_path_keeps_the_synchronous_engine():
    with (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
    ):
        with TestClient(server.app) as client:
            r = client.post("/api/meeting/task", json={"task": "Write the launch post"})
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["ok"] is True and body["status"] == "complete"


def test_dashboard_calls_the_dashboard_routes():
    html = (ROOT / "war_room" / "dashboard" / "index.html").read_text(encoding="utf-8")
    assert "fetch('/api/task-meeting/start'" in html or 'fetch("/api/task-meeting/start"' in html
    assert "/api/task-meeting/history/" in html
