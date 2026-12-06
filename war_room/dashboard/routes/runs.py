"""Pipeline runs (server.py breakup slice 17).

- GET  /api/logs        the newest 50 pipeline run log entries
- GET  /api/demo/tasks  preset demo tasks (only in DEMO_MODE)
- POST /api/run         start the War Room pipeline as a subprocess; broadcasts
                        task_started / task_completed / state_update, then
                        pre-generates the meeting script for the new report

Server-owned state (`manager`, `STATE_FILE`, `RESEARCH_DIR`, `LOGS_DIR`, the
task-meeting index helpers) is reached lazily through `_srv()`.
"""

import asyncio
import json
import logging
import re
import subprocess
import sys

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["runs"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/api/logs")
async def api_logs():
    entries = []
    for log_file in sorted(_srv().LOGS_DIR.glob("run-*.jsonl"), reverse=True)[:3]:
        for line in log_file.read_text(encoding="utf-8").splitlines():
            try:
                entries.append(json.loads(line))
            except Exception:
                pass
    entries.sort(key=lambda x: x.get("completed", ""), reverse=True)
    return JSONResponse(entries[:50])


@router.get("/api/demo/tasks")
async def api_demo_tasks():
    """Return the pre-built demo tasks (only populated in DEMO_MODE)."""
    if not _srv()._DEMO_AGENTS:
        return JSONResponse({"tasks": [], "demo": False})
    from demo.loader import DEMO_TASKS

    return JSONResponse({"tasks": DEMO_TASKS, "demo": True})


@router.post("/api/run")
async def api_run(request: Request):
    data = await request.json()
    task = data.get("task", "").strip()
    if not task:
        return JSONResponse({"error": "task required"}, status_code=400)

    VALID_AGENTS = {"research", "strategist", "architect", "coder", "writer", "narrator", "david"}
    agents = [a for a in (data.get("agents") or []) if a in VALID_AGENTS]
    if not agents:
        agents = list(VALID_AGENTS - {"narrator", "david"})  # sensible default
    project = re.sub(r"[^\w\-]", "", (data.get("project") or "default"))[:80]

    # Broadcast that a task is starting
    await _srv().manager.broadcast(
        {
            "type": "task_started",
            "task": task,
            "agents": agents,
            "project": project,
        }
    )

    # Run war_room.py as a subprocess so it doesn't block
    war_room_script = _srv().WAR_ROOM_DIR / "war_room.py"
    cmd = [
        sys.executable,
        str(war_room_script),
        "run",
        task,
        f"--agents={','.join(agents)}",
        f"--project={project}",
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(_srv().ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        # Monitor the subprocess and broadcast completion
        asyncio.create_task(_monitor_subprocess(proc, task))
        return JSONResponse({"status": "started", "pid": proc.pid, "task": task})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)


async def _monitor_subprocess(proc: subprocess.Popen, task: str):
    """Monitor a background war_room process and broadcast when it completes."""
    stdout, _ = proc.communicate()
    await _srv().manager.broadcast(
        {
            "type": "task_completed",
            "task": task,
            "exit_code": proc.returncode,
            "output": stdout[-1000:] if stdout else "",
        }
    )
    # Trigger a state refresh broadcast
    if _srv().STATE_FILE.exists():
        await _srv().manager.broadcast(
            {
                "type": "state_update",
                "state": json.loads(_srv().STATE_FILE.read_text()),
            }
        )
    # Auto-generate meeting script in the background so it is ready immediately
    asyncio.create_task(_auto_generate_meeting_for_task(task))


async def _auto_generate_meeting_for_task(task: str):
    """Auto-generate meeting script after pipeline completes. Stored in task_meetings index."""
    await asyncio.sleep(2)  # let report file settle
    try:
        from war_room.dashboard.meeting_skill import build_script

        # Find the newest report matching this task
        reports = sorted(_srv().RESEARCH_DIR.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
        report = next(
            (r for r in reports if task[:30].lower().replace(" ", "-") in r.name.lower()),
            reports[0] if reports else None,
        )
        if not report:
            return

        content = report.read_text(encoding="utf-8")
        run_id = _srv()._lookup_run_id_for_task(task) or report.stem[:8]

        # Build meeting script
        script_obj = build_script(report_content=content, task=task, meeting_id=run_id)
        script = script_obj.to_dict()

        # Store in task_meetings index
        _srv()._store_task_meeting(task, run_id, report.name, script)

        # Broadcast that meeting is ready for this task
        await _srv().manager.broadcast(
            {
                "type": "meeting_ready",
                "task": task,
                "run_id": run_id,
                "report_name": report.name,
                "segment_count": len(script.get("segments", [])),
            }
        )
    except Exception as e:
        logger.error("_auto_generate_meeting_for_task error: %s", e)
