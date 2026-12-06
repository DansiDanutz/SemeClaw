"""Lock the Meeting Execute + builds routes (moved to routes/builds.py in breakup slice 14)."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

PATHS = ["/api/meeting/execute", "/build/{build_slug}/{filename}", "/api/meeting/builds"]


def _base(tmp_path):
    builds = tmp_path / "builds"
    builds.mkdir()
    return builds, (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "_BUILDS_DIR", builds),
    )


def test_builds_list_and_serve(tmp_path):
    builds, p = _base(tmp_path)
    (builds / "launch").mkdir()
    (builds / "launch" / "index.html").write_text("<!doctype html><p>hi</p>", encoding="utf-8")
    (builds / "empty").mkdir()
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    with p[0], p[1], p[2]:
        c = TestClient(server.app)
        body = c.get("/api/meeting/builds").json()
        assert body["count"] == 2
        by_slug = {b["slug"]: b for b in body["builds"]}
        assert by_slug["launch"]["preview_url"] == "/build/launch/index.html"
        assert by_slug["empty"]["size_kb"] == 0 and by_slug["empty"]["modified"] is None

        page = c.get("/build/launch/index.html")
        assert page.status_code == 200 and page.text == "<!doctype html><p>hi</p>"
        assert page.headers["content-type"].startswith("text/html")
        assert c.get("/build/launch/missing.html").status_code == 404
        # Path components are stripped, so a traversal attempt cannot leave the builds dir.
        assert c.get("/build/..%2F/secret.txt").status_code == 404


def test_execute_writes_a_build(tmp_path):
    builds, p = _base(tmp_path)
    report = tmp_path / "launch-plan.md"
    report.write_text("# Launch\n\n## Writer Agent\n\nShip it.\n", encoding="utf-8")
    llm = AsyncMock(return_value="```html\n<!DOCTYPE html><h1>Launch</h1>\n```")
    with (
        p[0],
        p[1],
        p[2],
        patch.object(server, "_find_report", side_effect=lambda n: report if n == report.name else None),
        patch.object(server, "_call_openrouter_large", llm),
    ):
        c = TestClient(server.app)
        assert c.post("/api/meeting/execute", json={}).status_code == 400
        assert c.post("/api/meeting/execute", json={"name": "nope.md"}).status_code == 404

        r = c.post("/api/meeting/execute", json={"name": "launch-plan.md", "type": "landing"})
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["build_slug"] == "launch-plan" and body["kind"] == "landing"
        assert (builds / "launch-plan" / "index.html").read_text(encoding="utf-8") == "<!DOCTYPE html><h1>Launch</h1>"


def test_execute_reports_when_every_model_fails(tmp_path):
    builds, p = _base(tmp_path)
    report = tmp_path / "r.md"
    report.write_text("# R\n", encoding="utf-8")
    with (
        p[0],
        p[1],
        p[2],
        patch.object(server, "_find_report", return_value=report),
        patch.object(server, "_call_openrouter_large", AsyncMock(return_value=None)),
        patch.object(server, "_call_ollama_large", AsyncMock(return_value=None)),
    ):
        r = TestClient(server.app).post("/api/meeting/execute", json={"name": "r.md"})
        assert r.status_code == 502
        assert not any(builds.iterdir())


def test_routes_are_served_by_the_builds_router():
    from war_room.dashboard.routes import builds

    owned = {r.path for r in builds.router.routes}
    assert set(PATHS) <= owned, owned
