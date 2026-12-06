"""Lock the agent skill-registry routes (moved to routes/skills.py in breakup slice 15)."""

import sys
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

PATHS = ["/api/agents/skills", "/api/agents/skills/{skill_id}", "/api/meeting/agents"]

SKILL = """---
id: hermes
name: Hermes (Writer) Agent
speaker: Hermes
role: Writer
triggers:
  - write
---
Writes the copy.
"""


def _patches(tmp_path):
    skills = tmp_path / "skills"
    skills.mkdir()
    (skills / "hermes.md").write_text(SKILL, encoding="utf-8")
    return (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "_SKILLS_DIR", skills),
    )


def test_skill_list_and_detail(tmp_path):
    p = _patches(tmp_path)
    with p[0], p[1], p[2]:
        c = TestClient(server.app)
        body = c.get("/api/agents/skills").json()
        assert body["count"] == 1
        assert body["agents"][0]["id"] == "hermes" and body["agents"][0]["triggers"] == ["write"]
        assert "body" not in body["agents"][0]

        one = c.get("/api/agents/skills/hermes").json()
        assert one["role"] == "Writer" and one["body"] == "Writes the copy."
        assert c.get("/api/agents/skills/nope").status_code == 404


def test_meeting_agents(tmp_path):
    report = tmp_path / "m.md"
    report.write_text("# M\n\n## Writer Agent\n\nCopy.\n", encoding="utf-8")
    p = _patches(tmp_path)
    with p[0], p[1], p[2], patch.object(server, "_find_report", side_effect=lambda n: report if n == "m.md" else None):
        c = TestClient(server.app)
        assert c.get("/api/meeting/agents").status_code == 400
        assert c.get("/api/meeting/agents?name=nope.md").status_code == 404

        body = c.get("/api/meeting/agents?name=m.md").json()
        speakers = {a["speaker"]: a for a in body["agents"]}
        assert {"Hermes", "David", "Dan", "Narrator"} <= set(speakers)
        assert speakers["Hermes"]["id"] == "hermes"
        assert speakers["Dan"]["role"] == "Specialist"  # no skill card for Dan
        assert body["agent_count"] == len(body["agents"])


def test_routes_are_served_by_the_skills_router():
    from war_room.dashboard.routes import skills

    owned = {r.path for r in skills.router.routes}
    assert set(PATHS) <= owned, owned
