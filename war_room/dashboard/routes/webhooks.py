"""Webhook, live-event and share-link routes (server.py breakup slice 10).

- GET    /api/events                  Server-Sent Events stream of lifecycle events
- POST   /api/webhooks                register a webhook URL for lifecycle events
- GET    /api/webhooks                list webhooks (secrets redacted)
- DELETE /api/webhooks/{hook_id}      remove a webhook
- POST   /api/meetings/{name}/share   create a public share link for a meeting
- GET    /share/{token}               public playback page for a share link

The stores and the dispatcher (`_load_webhooks`, `_load_shares`, `_SSE_SUBSCRIBERS`,
`_dispatch_webhook`, ...) stay in server.py, which other routers and tests use, and
are reached lazily through `_srv()`.
"""

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["webhooks"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/api/events")
async def api_events(tenant: str | None = None, events: str | None = None):
    """Server-Sent Events stream of lifecycle events.

    Query params:
        tenant=<id>      only forward events for this tenant
        events=a,b,c     filter to these event names (comma-sep)

    Usage (browser):
        const es = new EventSource('/api/events');
        es.addEventListener('meeting.finalized', e => console.log(JSON.parse(e.data)));

    Usage (server/Python):
        httpx.stream('GET', url) then iter_lines() — parse SSE frames manually.
    """
    from fastapi.responses import StreamingResponse

    wanted_events = set()
    if events:
        wanted_events = {e.strip() for e in events.split(",") if e.strip()}

    q: asyncio.Queue = asyncio.Queue(maxsize=64)
    _srv()._SSE_SUBSCRIBERS.add(q)

    async def _stream():
        # Initial hello
        hello = {
            "event": "connected",
            "ts": datetime.now(timezone.utc).isoformat(),
            "agent_version": _srv().APP_VERSION,
            "data": {"subscribers": len(_srv()._SSE_SUBSCRIBERS)},
        }
        yield f"event: connected\ndata: {json.dumps(hello)}\n\n"
        try:
            while True:
                try:
                    body = await asyncio.wait_for(q.get(), timeout=20.0)
                except asyncio.TimeoutError:
                    # Keepalive comment — stops intermediaries from closing the stream
                    yield ": keepalive\n\n"
                    continue
                ev = body.get("event", "message")
                if wanted_events and ev not in wanted_events:
                    continue
                if tenant and body.get("tenant_id") != tenant:
                    continue
                yield f"event: {ev}\ndata: {json.dumps(body)}\n\n"
        finally:
            _srv()._SSE_SUBSCRIBERS.discard(q)

    return StreamingResponse(
        _stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",  # disable nginx buffering
            "Connection": "keep-alive",
        },
    )


@router.post("/api/webhooks")
async def api_webhooks_register(request: Request):
    """Register a webhook URL for lifecycle events.
    Body: {url, events: ["meeting.finalized", ...], secret?}"""
    data = await request.json()
    url = (data.get("url") or "").strip()
    try:
        from war_room.security.outbound import validate_public_https_url

        url = await validate_public_https_url(url)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    events = data.get("events") or ["*"]
    secret = data.get("secret") or ""
    hooks = _srv()._load_webhooks()
    hook_id = str(uuid.uuid4())[:8]
    hooks.append(
        {
            "id": hook_id,
            "url": url,
            "events": events,
            "secret": secret,
            "created": datetime.now(timezone.utc).isoformat(),
        }
    )
    _srv()._save_webhooks(hooks)
    return JSONResponse({"ok": True, "id": hook_id, "url": url, "events": events})


@router.get("/api/webhooks")
async def api_webhooks_list():
    hooks = _srv()._load_webhooks()
    # Redact secrets
    return JSONResponse([{**h, "secret": "***" if h.get("secret") else ""} for h in hooks])


@router.delete("/api/webhooks/{hook_id}")
async def api_webhooks_delete(hook_id: str):
    hooks = _srv()._load_webhooks()
    before = len(hooks)
    hooks = [h for h in hooks if h.get("id") != hook_id]
    if len(hooks) == before:
        return JSONResponse({"error": "not found"}, status_code=404)
    _srv()._save_webhooks(hooks)
    return JSONResponse({"ok": True, "deleted": hook_id})


@router.post("/api/meetings/{name}/share")
async def api_meeting_share(name: str):
    """Create a share token for a meeting. Returns public URL good for SHARE_TTL_DAYS days."""
    safe = Path(name).name
    if not _srv()._find_report(safe):
        return JSONResponse({"error": "report not found"}, status_code=404)
    token = uuid.uuid4().hex[:16]
    expires = int(time.time()) + _srv().SHARE_TTL_DAYS * 86400
    shares = _srv()._load_shares()
    shares[token] = {"name": safe, "expires": expires, "created": datetime.now(timezone.utc).isoformat()}
    _srv()._save_shares(shares)
    return JSONResponse(
        {
            "ok": True,
            "token": token,
            "url": f"{_srv().SEMECLAW_PUBLIC_URL}/share/{token}",
            "expires_at": datetime.fromtimestamp(expires, timezone.utc).isoformat(),
        }
    )


@router.get("/share/{token}")
async def share_page(token: str):
    """Public landing page for a shared meeting — serves the embed UI without auth."""
    from fastapi.responses import FileResponse

    shares = _srv()._load_shares()
    s = shares.get(token)
    if not s or s.get("expires", 0) < time.time():
        return JSONResponse({"error": "share link invalid or expired"}, status_code=410)
    index = Path(_srv().__file__).parent / "index.html"
    return FileResponse(
        index, media_type="text/html", headers={"X-SemeClaw-Share": token, "X-SemeClaw-Meeting": s["name"]}
    )
