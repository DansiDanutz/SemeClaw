"""Meeting transcript exports and replay (server.py breakup slice 13).

- GET /api/meetings/{name}/transcript.srt   SRT subtitles from a meeting script (~150 WPM timing)
- GET /api/meetings/{name}/transcript.html  standalone printable HTML transcript
- GET /api/meeting/{meeting_id}/replay      persisted events with replay delays
- GET /api/meeting/{meeting_id}/transcript  backfill events after a given seq (WS reconnect)

Server-owned helpers and the `meeting_log` instance are reached lazily through
`_srv()`, so tests that reload server or patch its names keep working.
"""

from datetime import datetime, timezone

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(tags=["transcripts"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/api/meetings/{name}/transcript.srt")
async def api_meeting_srt(name: str):
    """Generate SRT subtitles from a meeting script. Approximates timing
    at ~150 WPM plus a fixed pause — good enough for YouTube-style overlays."""
    from fastapi.responses import Response as FR

    from war_room.dashboard.meeting_skill import build_script

    path = _srv()._find_report(name)
    if not path or path.suffix != ".md":
        return JSONResponse({"error": "not found"}, status_code=404)
    content = path.read_text(encoding="utf-8")
    task = _srv()._extract_task_from_report(content)
    meeting_id = _srv()._lookup_run_id_for_task(task) or path.stem
    script = build_script(report_content=content, task=task, meeting_id=meeting_id)

    def _fmt(ms: int) -> str:
        h, rem = divmod(ms, 3_600_000)
        m, rem = divmod(rem, 60_000)
        s, ms2 = divmod(rem, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms2:03d}"

    WPM = 150
    lines: list[str] = []
    t_ms = 0
    for i, seg in enumerate(script.segments, 1):
        words = max(1, len(seg.text.split()))
        dur_ms = int((words / WPM) * 60_000)
        start = t_ms
        end = t_ms + dur_ms
        lines.append(str(i))
        lines.append(f"{_fmt(start)} --> {_fmt(end)}")
        lines.append(f"{seg.speaker}: {seg.text}")
        lines.append("")
        t_ms = end + int(seg.pause_ms_after or 0)

    body = "\n".join(lines)
    return FR(
        content=body,
        media_type="application/x-subrip",
        headers={
            "Content-Disposition": f'attachment; filename="{path.stem}.srt"',
        },
    )


@router.get("/api/meetings/{name}/transcript.html")
async def api_meeting_html(name: str):
    """Render a nicely styled standalone HTML transcript for the meeting.
    Zero extra deps; consumers can print-to-PDF in the browser or pipe to
    chrome --headless --print-to-pdf for a real PDF."""
    from fastapi.responses import HTMLResponse

    from war_room.dashboard.meeting_skill import build_script

    path = _srv()._find_report(name)
    if not path or path.suffix != ".md":
        return HTMLResponse(f"<h1>404</h1><p>Report not found: {name}</p>", status_code=404)
    content = path.read_text(encoding="utf-8")
    task = _srv()._extract_task_from_report(content)
    meeting_id = _srv()._lookup_run_id_for_task(task) or path.stem
    script = build_script(report_content=content, task=task, meeting_id=meeting_id)

    def _esc(s: str) -> str:
        return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    turns_html = []
    color_map = {
        "Narrator": "#8b5cf6",
        "David": "#f59e0b",
        "Dan": "#10b981",
        "Autoresearch": "#06b6d4",
        "GSD": "#ec4899",
        "Hermes": "#eab308",
    }
    for seg in script.segments:
        col = color_map.get(seg.speaker, "#64748b")
        turns_html.append(
            f'<div class="turn role-{seg.role or "agent"}">'
            f'<div class="speaker" style="color:{col}">{_esc(seg.speaker)}</div>'
            f'<div class="text">{_esc(seg.text)}</div>'
            f"</div>"
        )
    qa_note = " · including any Q&A interjections" if "## 💬 Meeting Interjections" in content else ""
    verdict = ""
    for line in content.splitlines()[::-1]:
        if line.strip().startswith("VERDICT:"):
            verdict = line.strip()
            break

    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Meeting Transcript — {_esc(script.subject)}</title>
<style>
  :root{{--bg:#f8fafc;--card:#fff;--text:#0f172a;--muted:#64748b;--border:#e2e8f0;--amber:#f59e0b}}
  @media print{{:root{{--bg:#fff}}}}
  *{{box-sizing:border-box}}
  body{{margin:0;padding:40px 28px;background:var(--bg);color:var(--text);font-family:-apple-system,Segoe UI,Roboto,sans-serif;line-height:1.6;max-width:780px;margin:0 auto}}
  header{{border-bottom:3px solid var(--amber);padding-bottom:18px;margin-bottom:28px}}
  h1{{margin:0 0 6px;font-size:26px;letter-spacing:-.4px}}
  .meta{{color:var(--muted);font-size:13px;font-family:ui-monospace,monospace}}
  .meta span{{margin-right:14px}}
  .verdict{{display:inline-block;margin-top:14px;padding:6px 14px;background:#10b98122;border:1px solid #10b98155;color:#047857;border-radius:6px;font-family:ui-monospace,monospace;font-size:12px;font-weight:700}}
  .turn{{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 18px;margin-bottom:10px;break-inside:avoid}}
  .turn.role-host{{background:#8b5cf608;border-color:#8b5cf633}}
  .turn.role-orchestrator{{background:#f59e0b08;border-color:#f59e0b33}}
  .turn.role-dan{{background:#10b98108;border-color:#10b98133}}
  .speaker{{font-weight:700;font-size:11px;letter-spacing:.8px;text-transform:uppercase;margin-bottom:6px}}
  .text{{font-size:15px}}
  footer{{margin-top:40px;padding-top:18px;border-top:1px solid var(--border);color:var(--muted);font-size:11px;font-family:ui-monospace,monospace;text-align:center}}
</style></head>
<body>
  <header>
    <h1>{_esc(script.subject)}</h1>
    <div class="meta">
      <span>🎭 Meeting <b>{_esc(script.meeting_id)}</b></span>
      <span>👥 {len(script.attendees)} attendees{qa_note}</span>
      <span>📝 {len(script.segments)} turns</span>
    </div>
    {f'<div class="verdict">{_esc(verdict)}</div>' if verdict else ""}
  </header>
  {"".join(turns_html)}
  <footer>
    Generated by SemeClaw War Room v{_srv().request_version()} · {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}
  </footer>
</body></html>"""

    return HTMLResponse(
        content=html,
        headers={"Content-Disposition": f'inline; filename="{path.stem}.html"'},
    )


@router.get("/api/meeting/{meeting_id}/replay")
async def api_meeting_replay(meeting_id: str, speed: float = 1.0, cap: int = 5000):
    """Stream the persisted meeting transcript back with original-looking timing.

    Query params:
        speed  — playback multiplier (>0). 1.0 = real time between events,
                 2.0 = twice as fast, 0.5 = half speed, 10.0 = near-instant.
        cap    — max events to return (safety cap, default 5000).

    Returns JSON: ``{meeting_id, speed, frames: [{seq, delay_ms, event}...]}``

    For each event we compute the delay until the next one in milliseconds
    so a client can simply ``await sleep(delay_ms/1000)`` between them. A
    real streaming version (SSE) is a follow-up — this endpoint is enough
    for a "re-watch" page that feeds the existing UI code.
    """
    speed = max(0.01, min(float(speed), 50.0))
    cap = max(1, min(int(cap), 10000))

    events = await _srv().meeting_log.backfill(meeting_id, since=0, limit=cap)
    frames: list[dict] = []
    # Fall back on a steady 80 ms/event when no timestamps exist so the UI
    # still animates at a readable pace.
    _DEFAULT_GAP_MS = 80

    def _ts_ms(ev: dict) -> int | None:
        ts = ev.get("ts") or ev.get("viewed_at") or ev.get("at")
        if isinstance(ts, (int, float)):
            # seconds -> ms
            return int(ts * (1000 if ts < 1e12 else 1))
        if isinstance(ts, str):
            try:
                from datetime import datetime

                # tolerate either "Z" or offset suffixes
                cleaned = ts.replace("Z", "+00:00")
                dt = datetime.fromisoformat(cleaned)
                return int(dt.timestamp() * 1000)
            except Exception:  # noqa: BLE001
                return None
        return None

    prev_ts: int | None = None
    for ev in events:
        now_ts = _ts_ms(ev)
        if now_ts is not None and prev_ts is not None:
            gap_ms = max(0, now_ts - prev_ts)
        else:
            gap_ms = _DEFAULT_GAP_MS
        # Apply speed: faster playback shortens the gap.
        delay_ms = int(gap_ms / speed)
        frames.append({"seq": ev.get("seq"), "delay_ms": delay_ms, "event": ev})
        if now_ts is not None:
            prev_ts = now_ts

    return JSONResponse(
        {
            "meeting_id": meeting_id,
            "speed": speed,
            "frame_count": len(frames),
            "frames": frames,
        }
    )


@router.get("/api/meeting/{meeting_id}/transcript")
async def api_meeting_transcript(meeting_id: str, since: int = 0, limit: int = 2000):
    """Backfill endpoint for mid-meeting reconnection.

    The client keeps the max ``seq`` it has rendered; on WS reconnect it calls
    this endpoint with ``since=<max_seq>`` and replays the returned events
    before wiring up the live feed again.
    """
    events = await _srv().meeting_log.backfill(meeting_id, since=since, limit=min(max(limit, 1), 5000))
    return JSONResponse({"meeting_id": meeting_id, "since": since, "events": events})
