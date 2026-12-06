"""Lock the page and state routes (moved to routes/pages.py in breakup slice 20, the last one)."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

PATHS = ["/version", "/agents", "/tasks", "/", "/api/state", "/api/stats"]


def _client():
    return TestClient(server.app)


def _auth():
    return (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
    )


def test_pages():
    a, b = _auth()
    with a, b:
        c = _client()
        index = c.get("/")
        assert index.status_code == 200 and "no-store" in index.headers["cache-control"]
        assert index.text == (ROOT / "war_room" / "dashboard" / "index.html").read_text(encoding="utf-8")

        tasks = c.get("/tasks")
        assert tasks.status_code == 200 and tasks.headers["cache-control"] == "no-store"

        agents = c.get("/agents")
        if (ROOT / "war_room" / "dashboard" / "agents.html").exists():
            assert agents.status_code == 200
        else:
            assert agents.status_code == 404 and agents.json() == {"error": "agents.html not found"}

        version = c.get("/version").json()
        assert version["app_version"] == server.APP_VERSION and version["service"] == "semeclaw-war-room"


def test_state_and_stats(tmp_path):
    state_file = tmp_path / "state.json"
    research = tmp_path / "research"
    research.mkdir()
    (research / "a.md").write_text("# a", encoding="utf-8")
    (research / "b.md").write_text("# b", encoding="utf-8")
    today = datetime.now(timezone.utc).date().isoformat()
    a, b = _auth()
    with a, b, patch.object(server, "STATE_FILE", state_file), patch.object(server, "RESEARCH_DIR", research):
        c = _client()
        assert c.get("/api/state").json() == {"error": "No state file", "metrics": {}, "completed_tasks": []}

        state = {
            "completed_tasks": [{"completed_at": f"{today}T01:00:00"}, {"completed_at": "2020-01-01T00:00:00"}],
            "active_tasks": [{"task": "x"}],
            "metrics": {"tasks_run": 5, "tasks_failed": 1, "paperclip_issues_created": 2},
        }
        state_file.write_text(json.dumps(state), encoding="utf-8")
        assert c.get("/api/state").json() == state

        stats = c.get("/api/stats").json()
        assert stats == {
            "pipelines_total": 2,
            "pipelines_today": 1,
            "active_now": 1,
            "reports": 2,
            "tasks_run": 5,
            "tasks_succeeded": 0,
            "tasks_failed": 1,
            "pc_issues": 2,
        }


def test_routes_are_served_by_the_pages_router():
    from war_room.dashboard.routes import pages

    owned = {r.path for r in pages.router.routes}
    assert set(PATHS) <= owned, owned
