"""Paperclip adapter routes (server.py breakup slice 9).

- GET  /api/paperclip/agent-card       agent-card manifest for a Paperclip control plane
- POST /api/paperclip/trigger          submit a task: report, audio, webhook, share link in one shot
- GET  /api/paperclip/agents           live agent list from Paperclip, sorted by priority
- GET  /api/paperclip/agent/{agent_id} one agent's profile and open issues
"""

import logging
import re
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from war_room.dashboard.routes.meeting_media import _build_meeting_mp3

logger = logging.getLogger(__name__)

router = APIRouter(tags=["paperclip"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/api/paperclip/agent-card")
async def paperclip_agent_card():
    """Paperclip agent-card manifest. A Paperclip control plane can fetch this
    to register SemeClaw War Room as a native agent type on its marketplace."""
    return JSONResponse(
        {
            "agent_type": "semeclaw.war-room",
            "version": "0.7.0",
            "name": "War Room by SemeClaw",
            "icon": "🎭",
            "description": "Convene a cinematic multi-agent meeting on any task. "
            "Host announcer → orchestrator → 5 specialist agents → Dan closes. "
            "User can interject up to 2 questions; meeting recalibrates live. "
            "On close, task is re-analyzed with a VERDICT line.",
            "endpoint": _srv().SEMECLAW_PUBLIC_URL,
            "triggers": ["on_task_comment", "on_task_status_change:review", "manual_convene_meeting"],
            "input_schema": {
                "task_id": {"type": "string", "required": True},
                "task_markdown": {
                    "type": "string",
                    "required": True,
                    "desc": "The task content, ideally with ## Agent sections",
                },
                "task_title": {"type": "string", "required": False},
                "tenant_id": {"type": "string", "required": False},
                "auto_audio": {"type": "boolean", "required": False, "default": True},
                "webhook_url": {"type": "string", "required": False, "desc": "Posts back meeting.finalized payload"},
            },
            "output_schema": {
                "meeting_id": "string",
                "report_name": "string",
                "audio_url": "string",
                "embed_url": "string",
                "share_url": "string (30d TTL)",
                "verdict_line": "string (populated after finalize)",
                "updated_markdown_url": "string (populated after finalize)",
            },
            "pricing_hint": {"model": "per_meeting", "est_cents": 25},
            "docs_url": f"{_srv().SEMECLAW_PUBLIC_URL}/docs/INTEGRATION.md",
        }
    )


@router.post("/api/paperclip/trigger")
async def paperclip_trigger(request: Request):
    """Convenience endpoint for Paperclip: submit a task, get everything in one shot.

    Body:
        {task_id, task_title, task_markdown, tenant_id?, auto_audio?, webhook_url?}

    Creates the report, optionally builds audio, optionally registers a one-off
    webhook for this specific meeting's finalize event, and returns URLs.
    """
    data = await request.json()
    task_id = (data.get("task_id") or "").strip() or uuid.uuid4().hex[:8]
    title = (data.get("task_title") or task_id).strip()
    markdown = (data.get("task_markdown") or "").strip()
    tenant = (data.get("tenant_id") or _srv()._tenant_id(request) or "default").strip()
    auto_audio = bool(data.get("auto_audio", True))
    webhook_url = (data.get("webhook_url") or "").strip()

    if not markdown:
        return JSONResponse({"error": "task_markdown required"}, status_code=400)
    if webhook_url:
        try:
            from war_room.security.outbound import validate_public_https_url

            webhook_url = await validate_public_https_url(webhook_url)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    # Build a stable report filename from task_id
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", task_id).strip("-").lower()[:60] or "task"
    name = f"pc-{stem}.md"

    # Ensure well-formed header
    if not markdown.lstrip().startswith("#"):
        header = (
            f"# Paperclip Task · {title}\n\n"
            f"**Task:** {title}\n"
            f"**Paperclip ID:** {task_id}\n"
            f"**Date:** {datetime.now(timezone.utc).strftime('%Y-%m-%d')}\n"
            f"**Via:** Paperclip adapter\n\n---\n\n"
        )
        markdown = header + markdown

    # Pick storage dir based on tenant
    if tenant and tenant != "default":
        base = _srv().WAR_ROOM_DIR / "tenants" / re.sub(r"[^a-zA-Z0-9_-]", "-", tenant) / "research"
    else:
        base = _srv().RESEARCH_DIR
    base.mkdir(parents=True, exist_ok=True)
    path = base / name
    path.write_text(markdown, encoding="utf-8")

    # Optional: build audio now
    audio_url = None
    if auto_audio:
        mp3 = await _build_meeting_mp3(name)
        if mp3:
            audio_url = f"{_srv().SEMECLAW_PUBLIC_URL}/api/meeting/audio?name={name}"

    # Optional: register one-off webhook for this finalize event
    hook_id = None
    if webhook_url:
        hooks = _srv()._load_webhooks()
        hook_id = uuid.uuid4().hex[:8]
        hooks.append(
            {
                "id": hook_id,
                "url": webhook_url,
                "events": ["meeting.finalized"],
                "secret": "",
                "one_off_meeting": name,
                "source": "paperclip",
                "paperclip_task_id": task_id,
                "created": datetime.now(timezone.utc).isoformat(),
            }
        )
        _srv()._save_webhooks(hooks)

    # Create a share token
    token = uuid.uuid4().hex[:16]
    expires = int(time.time()) + _srv().SHARE_TTL_DAYS * 86400
    shares = _srv()._load_shares()
    shares[token] = {
        "name": name,
        "expires": expires,
        "created": datetime.now(timezone.utc).isoformat(),
        "source": "paperclip",
        "paperclip_task_id": task_id,
    }
    _srv()._save_shares(shares)

    # Emit a lifecycle event so SSE subscribers get notified immediately
    await _srv()._dispatch_webhook(
        "paperclip.triggered",
        {
            "paperclip_task_id": task_id,
            "report_name": name,
            "tenant_id": tenant,
        },
    )

    return JSONResponse(
        {
            "ok": True,
            "paperclip_task_id": task_id,
            "report_name": name,
            "meeting_id": path.stem,
            "audio_url": audio_url,
            "embed_url": f"{_srv().SEMECLAW_PUBLIC_URL}/embed?meeting={name}&v=2",
            "share_url": f"{_srv().SEMECLAW_PUBLIC_URL}/share/{token}",
            "script_url": f"{_srv().SEMECLAW_PUBLIC_URL}/api/meeting/script?name={name}",
            "manifest_url": f"{_srv().SEMECLAW_PUBLIC_URL}/api/paperclip/agent-card",
            "webhook_registered": bool(hook_id),
        }
    )


@router.get("/api/paperclip/agents")
async def api_paperclip_agents():
    """Live agent list from Paperclip, sorted by priority."""
    company_id = await _srv()._get_company_id()
    if not company_id:
        return JSONResponse({"error": "Paperclip unreachable"}, status_code=503)
    try:
        async with httpx.AsyncClient(base_url=_srv().PAPERCLIP_BASE, timeout=8.0) as c:
            r = await c.get(f"/api/companies/{company_id}/agents")
            r.raise_for_status()
            agents = r.json() if isinstance(r.json(), list) else []
        # Tier: droplet fleet first, then core Mac Studio AI, then services
        TIER = {
            "openclaw_gateway": 0,
            "claude_local": 1,
            "pi_local": 2,
            "process": 3,
            "codex_local": 4,
            "opencode_local": 5,
            "http": 6,
        }
        STATUS_PRI = {"running": 0, "error": 1, "paused": 2, "idle": 3}
        agents.sort(
            key=lambda a: (
                TIER.get(a.get("adapter", ""), 9),
                STATUS_PRI.get(a.get("status", "idle"), 9),
                -(a.get("spentCents", 0)),
            )
        )
        return JSONResponse(agents)
    except Exception as e:
        logger.error("api_paperclip_agents: %s", e)
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/api/paperclip/agent/{agent_id}")
async def api_paperclip_agent(agent_id: str):
    """Single agent profile + open issues."""
    company_id = await _srv()._get_company_id()
    if not company_id:
        return JSONResponse({"error": "Paperclip unreachable"}, status_code=503)
    try:
        async with httpx.AsyncClient(base_url=_srv().PAPERCLIP_BASE, timeout=8.0) as c:
            r = await c.get(f"/api/companies/{company_id}/agents/{agent_id}")
            r.raise_for_status()
            agent = r.json()
            # Fetch open issues for this agent by name
            try:
                ir = await c.get(
                    f"/api/companies/{company_id}/issues",
                    params={"assignee": agent.get("name", ""), "status": "todo", "limit": 15},
                )
                ir.raise_for_status()
                data = ir.json()
                agent["open_issues"] = data if isinstance(data, list) else []
            except Exception:
                agent["open_issues"] = []
        return JSONResponse(agent)
    except Exception as e:
        logger.error("api_paperclip_agent: %s", e)
        return JSONResponse({"error": str(e)}, status_code=500)
