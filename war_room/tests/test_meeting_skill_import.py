"""Routes that build a meeting script must work when the server is started the
production way.

The Dockerfile runs `uvicorn war_room.dashboard.server:app` with only the repo
root on the path, and `semeclaw war-room` loads server.py the same way. A bare
`from meeting_skill import build_script` then raised ModuleNotFoundError, so
the meeting script, audio and transcript routes all answered 500. The in-process
tests never saw it because they put the dashboard folder on sys.path first; this
probe runs in a fresh interpreter without it.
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
    from pathlib import Path
    from unittest.mock import patch

    dashboard = str(Path("war_room/dashboard").resolve())
    sys.path[:] = [p for p in sys.path if p not in ("", ".", dashboard)]
    from starlette.testclient import TestClient
    from war_room.dashboard import server

    report = Path(sys.argv[1])
    report.write_text("# Report\\n\\n**Task:** Ship it\\n\\n## Research Agent\\n\\nDo the thing.\\n", encoding="utf-8")
    with patch.object(server, "SEMECLAW_API_KEY", ""), patch.object(server, "_is_loopback_request", return_value=True), \\
            patch.object(server, "_find_report", return_value=report):
        from war_room.dashboard.routes import meeting_media
        with patch.object(meeting_media, "_find_report", return_value=report):
            c = TestClient(server.app, raise_server_exceptions=False)
            for url in (
                "/api/meeting/script?name=probe.md",
                "/api/meetings/probe.md/transcript.srt",
                "/api/meetings/probe.md/transcript.html",
            ):
                r = c.get(url)
                assert r.status_code == 200, (url, r.status_code, r.text[:300])
    assert "meeting_skill" not in sys.modules, "bare meeting_skill import still used"
    print("IMPORT-OK")
    """
)


def test_script_routes_work_without_the_dashboard_dir_on_sys_path(tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", _PROBE, str(tmp_path / "probe.md")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "WAR_ROOM_DIR": str(tmp_path), "PYTHONPATH": str(ROOT)},
    )
    assert "IMPORT-OK" in result.stdout, result.stdout[-2000:] + result.stderr[-3000:]
