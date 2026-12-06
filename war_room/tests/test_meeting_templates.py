"""Lock the meeting-template routes' behaviour (moved to routes/meeting_templates.py in breakup slice 12)."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

PATHS = [
    "/api/meeting/templates",
    "/api/meeting/templates/{template_id}",
    "/api/meeting/templates/{template_id}/use",
]

FIELDS = {"title": "Login loop", "repro": "Sign in twice", "impact": "All users", "first_seen": "Monday"}


def _client():
    return TestClient(server.app)


def test_list_and_get():
    with patch.object(server, "SEMECLAW_API_KEY", ""), patch.object(server, "_is_loopback_request", return_value=True):
        c = _client()
        body = c.get("/api/meeting/templates").json()
        assert body["count"] == len(body["templates"]) >= 4
        ids = {t["id"] for t in body["templates"]}
        assert "bug-triage" in ids

        one = c.get("/api/meeting/templates/bug-triage")
        assert one.status_code == 200 and one.json()["name"] == "Bug Triage"
        assert c.get("/api/meeting/templates/nope").status_code == 404


def test_use_validates_and_writes_the_report(tmp_path):
    with (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "_report_dir_for_tenant", return_value=tmp_path),
        patch.object(server, "_dispatch_webhook", AsyncMock()) as dispatch,
    ):
        c = _client()
        assert c.post("/api/meeting/templates/nope/use", json={"fields": FIELDS}).status_code == 404

        missing = c.post("/api/meeting/templates/bug-triage/use", json={"fields": {"title": "x"}})
        assert missing.status_code == 400
        assert "repro" in missing.json()["error"]

        r = c.post("/api/meeting/templates/bug-triage/use", json={"fields": FIELDS})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] is True and body["audio_url"] is None
        assert body["report_name"].startswith("bug-triage-login-loop-")
        report = (tmp_path / body["report_name"]).read_text(encoding="utf-8")
        assert report.startswith("# Bug Triage — Login loop") and "Repro steps: Sign in twice" in report
        dispatch.assert_awaited_once()
        assert dispatch.await_args.args[0] == "template.used"


def test_routes_are_served_by_the_templates_router():
    from war_room.dashboard.routes import meeting_templates

    owned = {r.path for r in meeting_templates.router.routes}
    assert set(PATHS) <= owned, owned
