"""server.py and the extracted routers must share one metrics registry and one cost ledger.

A duplicate copy in server.py once made /metrics ignore every counter bumped in
server.py, and made /api/tenants/{id}/costs ignore TTS usage recorded by
routes/voice.py.

The checks run in a fresh interpreter: other tests importlib.reload() the
dashboard modules, which on its own splits module-level dicts between modules
and would make an in-process check test the harness instead of the code.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).parent.parent.parent

_PROBE = textwrap.dedent(
    """
    import sys
    sys.path.insert(0, "war_room/dashboard")
    from starlette.testclient import TestClient
    from war_room.dashboard import server
    from war_room.dashboard.routes import deps

    assert server._METRICS is deps._METRICS
    assert server._bump is deps._bump
    assert server._COST_LEDGER is deps._COST_LEDGER
    assert server._cost_bump is deps._cost_bump

    client = TestClient(server.app)

    server._bump("questions_asked", 3)
    body = client.get("/metrics").text
    assert "semeclaw_questions_asked_total 3" in body, body[:400]

    deps._cost_bump("registry-test-tenant", "tts_chars", 1234)
    usage = client.get("/api/tenants/registry-test-tenant/costs").json()["usage"]
    assert usage == {"tts_chars": 1234}, usage
    print("REGISTRY-OK")
    """
)


def test_server_and_routers_share_one_registry(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "WAR_ROOM_DIR": str(tmp_path)},
    )
    assert "REGISTRY-OK" in result.stdout, result.stdout[-2000:] + result.stderr[-2000:]
