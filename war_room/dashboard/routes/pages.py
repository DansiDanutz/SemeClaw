"""Dashboard pages and state (server.py breakup slice 20).

- GET /version     deployed build manifest (version.json) + app version
- GET /            the War Room dashboard (index.html)
- GET /agents      the agents / orbital meeting room page (agents.html)
- GET /tasks       the tasks UI (tasks.html)
- GET /api/state   the pipeline state file
- GET /api/stats   aggregated stats for the dashboard metric cards

The HTML files live next to server.py, so paths are resolved from the server
module; `STATE_FILE`, `RESEARCH_DIR` and `static_dir` are reached lazily
through `_srv()`.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse

router = APIRouter(tags=["pages"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/version")
async def _version():
    """Return the deployed build manifest. Written by scripts/deploy_and_sync.sh."""
    import json as _json

    manifest_path = _srv().static_dir / "version.json"
    runtime = {
        "app_version": _srv().APP_VERSION,
        "service": "semeclaw-war-room",
    }
    if manifest_path.exists():
        try:
            runtime.update(_json.loads(manifest_path.read_text(encoding="utf-8")))
        except Exception:
            runtime["manifest_error"] = "could not parse version.json"
    else:
        runtime["manifest"] = "missing — run scripts/deploy_and_sync.sh to generate"
    return JSONResponse(runtime)


@router.get("/agents", response_class=HTMLResponse)
async def agents_page():
    """Serve the agents/orbital meeting room page."""
    agents_html = _srv().static_dir / "agents.html"
    if agents_html.exists():
        return HTMLResponse(content=agents_html.read_text(encoding="utf-8"))
    return JSONResponse({"error": "agents.html not found"}, status_code=404)


@router.get("/tasks", response_class=HTMLResponse)
async def tasks_page():
    """Serve the SemeClaw tasks UI (list + dialog + interventions)."""
    html_file = Path(_srv().__file__).parent / "tasks.html"
    if html_file.exists():
        return HTMLResponse(
            content=html_file.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store"},
        )
    return HTMLResponse(content="<h1>tasks.html not found</h1>", status_code=404)


@router.get("/", response_class=HTMLResponse)
async def index():
    html_file = Path(_srv().__file__).parent / "index.html"
    if html_file.exists():
        return HTMLResponse(
            content=html_file.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )
    return HTMLResponse(content="<h1>War Room Dashboard</h1><p>index.html not found.</p>")


@router.get("/api/state")
async def api_state():
    if _srv().STATE_FILE.exists():
        return JSONResponse(json.loads(_srv().STATE_FILE.read_text()))
    return JSONResponse({"error": "No state file", "metrics": {}, "completed_tasks": []})


@router.get("/api/stats")
async def api_stats():
    """Aggregated real-time dashboard stats for the metrics cards."""
    state: dict = {}
    if _srv().STATE_FILE.exists():
        try:
            state = json.loads(_srv().STATE_FILE.read_text())
        except Exception:
            pass
    completed = state.get("completed_tasks", [])
    active = state.get("active_tasks", [])
    metrics = state.get("metrics", {})
    today_str = datetime.now(timezone.utc).date().isoformat()
    today_count = sum(1 for t in completed if (t.get("completed_at") or "").startswith(today_str))
    report_count = len(list(_srv().RESEARCH_DIR.glob("*.md")))
    return JSONResponse(
        {
            "pipelines_total": len(completed),
            "pipelines_today": today_count,
            "active_now": len(active),
            "reports": report_count,
            "tasks_run": metrics.get("tasks_run", 0),
            "tasks_succeeded": metrics.get("tasks_succeeded", 0),
            "tasks_failed": metrics.get("tasks_failed", 0),
            "pc_issues": metrics.get("paperclip_issues_created", 0),
        }
    )
