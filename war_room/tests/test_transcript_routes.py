"""Lock the transcript export and replay/backfill routes (moved to routes/transcripts.py in breakup slice 13)."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import patch

from starlette.testclient import TestClient

ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(ROOT / "war_room" / "dashboard"))

from war_room.dashboard import server  # noqa: E402
from war_room.dashboard.meeting_log import MeetingLog  # noqa: E402

PATHS = [
    "/api/meetings/{name}/transcript.srt",
    "/api/meetings/{name}/transcript.html",
    "/api/meeting/{meeting_id}/replay",
    "/api/meeting/{meeting_id}/transcript",
]

REPORT = """# Research Report · Ship the billing page

**Task:** Ship the billing page

## Research Agent

Stripe checkout is the fastest path & it is <already> wired.

## Writer Agent

Draft the pricing copy for three tiers.

VERDICT: CORRECT — proceed
"""


def _patched(report_path):
    return (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "_find_report", side_effect=lambda n: report_path if n == report_path.name else None),
    )


def test_srt_and_html_exports(tmp_path):
    report = tmp_path / "billing.md"
    report.write_text(REPORT, encoding="utf-8")
    p = _patched(report)
    with p[0], p[1], p[2]:
        c = TestClient(server.app)

        srt = c.get("/api/meetings/billing.md/transcript.srt")
        assert srt.status_code == 200, srt.text
        assert srt.headers["content-type"].startswith("application/x-subrip")
        assert 'filename="billing.srt"' in srt.headers["content-disposition"]
        assert srt.text.startswith("1\n00:00:00,000 --> ")

        html = c.get("/api/meetings/billing.md/transcript.html")
        assert html.status_code == 200
        assert html.text.startswith("<!doctype html>")
        assert "VERDICT: CORRECT" in html.text
        assert "&lt;already" in html.text and "<already" not in html.text
        assert "fastest path &amp; it" in html.text

        assert c.get("/api/meetings/missing.md/transcript.srt").status_code == 404
        assert c.get("/api/meetings/missing.md/transcript.html").status_code == 404


def test_transcript_backfill_since(tmp_path):
    with (
        patch.object(server, "SEMECLAW_API_KEY", ""),
        patch.object(server, "_is_loopback_request", return_value=True),
        patch.object(server, "meeting_log", MeetingLog(tmp_path)),
    ):
        mid = "m-backfill"
        for i in range(3):
            asyncio.run(server.meeting_log.record({"type": "meeting_message", "meeting_id": mid, "i": i}))
        c = TestClient(server.app)
        body = c.get(f"/api/meeting/{mid}/transcript").json()
        assert body["meeting_id"] == mid and len(body["events"]) == 3
        first_seq = body["events"][0]["seq"]
        later = c.get(f"/api/meeting/{mid}/transcript?since={first_seq}").json()
        assert [e["i"] for e in later["events"]] == [1, 2]


def test_routes_are_served_by_the_transcripts_router():
    from war_room.dashboard.routes import transcripts

    owned = {r.path for r in transcripts.router.routes}
    assert set(PATHS) <= owned, owned
