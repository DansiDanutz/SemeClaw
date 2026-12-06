"""Lock the pipeline-run routes (moved to routes/runs.py in breakup slice 17)."""

import json
import sys
import time
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402

PATHS = ["/api/logs", "/api/demo/tasks", "/api/run"]


class _FakeProc:
    pid = 4242
    returncode = 0

    def __init__(self, cmd, **kwargs):
        self.cmd = cmd
        self.kwargs = kwargs

    def communicate(self):
        return ("pipeline finished", None)


def _auth():
    return (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
    )


def test_logs_newest_first_and_skip_bad_lines(tmp_path):
    (tmp_path / "run-2026-01-01.jsonl").write_text(
        json.dumps({"task": "a", "completed": "2026-01-01T10:00"}) + "\nnot json\n", encoding="utf-8"
    )
    (tmp_path / "run-2026-01-02.jsonl").write_text(
        json.dumps({"task": "b", "completed": "2026-01-02T10:00"}) + "\n", encoding="utf-8"
    )
    a, b = _auth()
    with a, b, patch.object(server, "LOGS_DIR", tmp_path):
        entries = TestClient(server.app).get("/api/logs").json()
    assert [e["task"] for e in entries] == ["b", "a"]


def test_demo_tasks_off_without_demo_agents():
    a, b = _auth()
    with a, b, patch.object(server, "_DEMO_AGENTS", {}):
        assert TestClient(server.app).get("/api/demo/tasks").json() == {"tasks": [], "demo": False}


def test_run_validates_and_starts_the_pipeline(tmp_path):
    events: list[dict] = []
    procs: list[_FakeProc] = []

    async def record(msg):
        events.append(msg)

    def fake_popen(cmd, **kwargs):
        procs.append(_FakeProc(cmd, **kwargs))
        return procs[-1]

    a, b = _auth()
    with (
        a,
        b,
        patch.object(server.manager, "broadcast", side_effect=record),
        patch.object(server, "STATE_FILE", tmp_path / "state.json"),
        patch.object(server, "RESEARCH_DIR", tmp_path),
        patch("subprocess.Popen", fake_popen),
    ):
        c = TestClient(server.app)
        assert c.post("/api/run", json={"task": "  "}).status_code == 400
        assert not procs

        r = c.post("/api/run", json={"task": "Price the plans", "agents": ["writer", "bogus"], "project": "p/1"})
        assert r.status_code == 200, r.text
        assert r.json() == {"status": "started", "pid": 4242, "task": "Price the plans"}

        cmd = procs[0].cmd
        assert cmd[1].endswith("war_room.py") and cmd[2:4] == ["run", "Price the plans"]
        assert "--agents=writer" in cmd and "--project=p1" in cmd

        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any(e["type"] == "task_completed" for e in events):
            time.sleep(0.02)

    kinds = [e["type"] for e in events]
    assert kinds[0] == "task_started" and events[0]["agents"] == ["writer"]
    done = next(e for e in events if e["type"] == "task_completed")
    assert done["exit_code"] == 0 and done["output"] == "pipeline finished"


def test_routes_are_served_by_the_runs_router():
    from war_room.dashboard.routes import runs

    owned = {r.path for r in runs.router.routes}
    assert set(PATHS) <= owned, owned
