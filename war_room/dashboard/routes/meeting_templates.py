"""Meeting templates (server.py breakup slice 12).

- GET  /api/meeting/templates                     list the templates
- GET  /api/meeting/templates/{template_id}       one template
- POST /api/meeting/templates/{template_id}/use   fill a template, write the report, optionally build audio
"""

import re
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from war_room.dashboard.routes.meeting_media import _build_meeting_mp3

router = APIRouter(tags=["meeting-templates"])


def _srv():
    from war_room.dashboard import server

    return server


MEETING_TEMPLATES = {
    "bug-triage": {
        "id": "bug-triage",
        "name": "Bug Triage",
        "description": "Team reviews a bug report, assigns severity, owner, and next step.",
        "icon": "🐛",
        "markdown_template": (
            "# Bug Triage — {title}\n\n"
            "**Task:** {title}\n\n"
            "## Research Agent\n\n"
            "Repro steps: {repro}\nImpact: {impact}\nFirst seen: {first_seen}.\n\n"
            "## Strategist Agent\n\n"
            "Severity recommendation + priority tier. Cross-reference known similar incidents.\n\n"
            "## Writer Agent\n\n"
            "Write the fix plan: 1-2 sentence approach, assign owner, estimate LOE.\n"
        ),
        "required_fields": ["title", "repro", "impact", "first_seen"],
    },
    "sprint-planning": {
        "id": "sprint-planning",
        "name": "Sprint Planning",
        "description": "Team scopes upcoming sprint by balancing priorities against capacity.",
        "icon": "🏃",
        "markdown_template": (
            "# Sprint Planning — {sprint_name}\n\n"
            "**Task:** Plan sprint {sprint_name}\n"
            "**Capacity:** {capacity} story points\n\n"
            "## Research Agent\n\n"
            "Pull backlog stats: open items, recent velocity, carry-over.\n\n"
            "## Strategist Agent\n\n"
            "Top priorities: {priorities}. Trade-off matrix vs available capacity.\n\n"
            "## Writer Agent\n\n"
            "Commit list: ordered stories with point estimates summing to ≤ capacity.\n"
        ),
        "required_fields": ["sprint_name", "capacity", "priorities"],
    },
    "post-mortem": {
        "id": "post-mortem",
        "name": "Post-Mortem",
        "description": "Blameless incident review with clear corrective actions.",
        "icon": "🔥",
        "markdown_template": (
            "# Post-Mortem — {incident}\n\n"
            "**Task:** Post-mortem for {incident}\n"
            "**Duration:** {duration}\n"
            "**Impact:** {impact}\n\n"
            "## Research Agent\n\n"
            "Timeline of events leading up to and during the incident.\n\n"
            "## Strategist Agent\n\n"
            "Root cause analysis (5 whys). Was this a known risk?\n\n"
            "## Writer Agent\n\n"
            "3 concrete action items with owners + due dates. Preventive + detective.\n"
        ),
        "required_fields": ["incident", "duration", "impact"],
    },
    "customer-interview": {
        "id": "customer-interview",
        "name": "Customer Interview Debrief",
        "description": "Synthesize a customer call into insights + next steps.",
        "icon": "💬",
        "markdown_template": (
            "# Customer Interview — {customer}\n\n"
            "**Task:** Debrief {customer} interview\n"
            "**Persona:** {persona}\n\n"
            "## Research Agent\n\n"
            "Key quotes + raw observations from the call.\n\n"
            "## Strategist Agent\n\n"
            "Pattern match against existing customer data. What's a signal vs noise?\n\n"
            "## Writer Agent\n\n"
            "Top 3 product implications + recommended follow-up.\n"
        ),
        "required_fields": ["customer", "persona"],
    },
}


@router.get("/api/meeting/templates")
async def api_meeting_templates():
    """List available meeting templates."""
    return JSONResponse(
        {
            "templates": list(MEETING_TEMPLATES.values()),
            "count": len(MEETING_TEMPLATES),
        }
    )


@router.get("/api/meeting/templates/{template_id}")
async def api_meeting_template_get(template_id: str):
    tpl = MEETING_TEMPLATES.get(template_id)
    if not tpl:
        return JSONResponse({"error": "template not found"}, status_code=404)
    return JSONResponse(tpl)


@router.post("/api/meeting/templates/{template_id}/use")
async def api_meeting_template_use(template_id: str, request: Request):
    """Convene a meeting from a template.
    Body: {fields: {...}, auto_audio?: bool, tenant_id?}
    Returns the same shape as /api/paperclip/trigger."""
    tpl = MEETING_TEMPLATES.get(template_id)
    if not tpl:
        return JSONResponse({"error": "template not found"}, status_code=404)

    body = await request.json()
    fields = body.get("fields") or {}
    required = tpl.get("required_fields") or []
    missing = [f for f in required if not fields.get(f)]
    if missing:
        return JSONResponse(
            {
                "error": f"missing required fields: {', '.join(missing)}",
                "required": required,
            },
            status_code=400,
        )

    try:
        markdown = tpl["markdown_template"].format(**fields)
    except KeyError as e:
        return JSONResponse({"error": f"missing template field: {e}"}, status_code=400)

    task = (
        fields.get("title")
        or fields.get("incident")
        or fields.get("customer")
        or fields.get("sprint_name")
        or tpl["name"]
    )
    name = f"{template_id}-{re.sub(r'[^a-z0-9]+', '-', task.lower()).strip('-')[:50]}-{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.md"

    base = _srv()._report_dir_for_tenant(request)
    path = base / name
    path.write_text(markdown, encoding="utf-8")

    audio_url = None
    if body.get("auto_audio"):
        mp3 = await _build_meeting_mp3(name)
        if mp3:
            audio_url = f"{_srv().SEMECLAW_PUBLIC_URL}/api/meeting/audio?name={name}"

    await _srv()._dispatch_webhook(
        "template.used",
        {
            "template_id": template_id,
            "report_name": name,
            "tenant_id": _srv()._tenant_id(request),
        },
    )

    return JSONResponse(
        {
            "ok": True,
            "template_id": template_id,
            "report_name": name,
            "audio_url": audio_url,
            "embed_url": f"{_srv().SEMECLAW_PUBLIC_URL}/embed?meeting={name}&v=2",
            "script_url": f"{_srv().SEMECLAW_PUBLIC_URL}/api/meeting/script?name={name}",
            "tenant_id": _srv()._tenant_id(request),
        }
    )
