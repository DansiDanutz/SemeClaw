"""Telegram alert and morning-brief routes (server.py breakup slice 16).

- POST /api/alert-dan      send an urgent Telegram alert to Dan
- POST /api/morning-brief  build a fleet/health brief and send it to Dan

`_get_tg_creds` lives here (nothing else uses it). The Paperclip and Supabase
helpers the brief reads stay in server.py and are reached lazily via `_srv()`.
"""

from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["alerts"])


def _srv():
    from war_room.dashboard import server

    return server


def _get_tg_creds() -> tuple[str, str]:
    """Return (bot_token, chat_id) for Dan alerts.
    Resolution order:
      1. Environment variables (DLS_DAVID_BOT_TOKEN, DLS_DAN_CHAT_ID)
      2. ~/.openclaw/fleet.env
      3. ~/.openclaw/openclaw.json  (danslabmodel account botToken + hardcoded chat_id)
    """
    import json as _json
    import os

    token = os.environ.get("DLS_DAVID_BOT_TOKEN", "").strip()
    chat = os.environ.get("DLS_DAN_CHAT_ID", "").strip()

    # 2. fleet.env
    fleet_env = Path.home() / ".openclaw" / "fleet.env"
    if fleet_env.exists():
        for line in fleet_env.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, _, v = line.partition("=")
                k = k.strip()
                v = v.strip().strip('"').strip("'")
                if k in ("DLS_DAVID_BOT_TOKEN", "DLS_TELEGRAM_BOT_TOKEN") and not token:
                    token = v
                elif k == "DLS_DAN_CHAT_ID" and not chat:
                    chat = v

    # 3. openclaw.json — use danslabmodel account (primary orchestrator bot)
    if not token:
        oc = Path.home() / ".openclaw" / "openclaw.json"
        if oc.exists():
            try:
                cfg = _json.loads(oc.read_text())
                accts = cfg.get("channels", {}).get("telegram", {}).get("accounts", {})
                for acct_name in ("danslabmodel", "main", "default", "david"):
                    tok = accts.get(acct_name, {}).get("botToken", "")
                    if tok:
                        token = tok
                        break
            except Exception:
                pass

    # 4. Hardcoded Dan chat ID fallback (known value)
    if not chat:
        chat = "424184493"

    return token, chat


@router.post("/api/alert-dan")
async def api_alert_dan(request: Request):
    """Send an urgent Telegram alert to Dan from the War Room quick-action button."""
    data = await request.json()
    message = (data.get("message") or "").strip()
    if not message:
        return JSONResponse({"error": "message required"}, status_code=400)

    bot_token, chat_id = _get_tg_creds()
    if not bot_token:
        return JSONResponse({"error": "Telegram bot token not configured"}, status_code=503)

    payload = f"🚨 *War Room Alert*\n\n{message}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={"chat_id": chat_id, "text": payload, "parse_mode": "Markdown"},
            )
        if r.status_code == 200:
            return JSONResponse({"ok": True})
        return JSONResponse({"error": r.text}, status_code=502)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=502)


@router.post("/api/morning-brief")
async def api_morning_brief():
    """Trigger a morning brief generation and send to Dan via Telegram."""
    bot_token, chat_id = _get_tg_creds()
    if not bot_token:
        return JSONResponse({"error": "Telegram not configured"}, status_code=503)

    # Build a brief from live state — fetch fresh data
    total_agents = 0
    healthy_pct = None
    active_now = 0
    try:
        company_id = await _srv()._get_company_id()
        if company_id:
            async with httpx.AsyncClient(base_url=_srv().PAPERCLIP_BASE, timeout=6.0) as c:
                ra = await c.get(f"/api/companies/{company_id}/agents")
                agents_list = ra.json() if ra.status_code == 200 and isinstance(ra.json(), list) else []
                total_agents = len(agents_list)
                active_now = sum(1 for a in agents_list if a.get("status") == "running")
    except Exception:
        pass
    try:
        health_data = await _srv()._supa("get", "agent_health_summary?select=health_pct")
        vals = [float(r["health_pct"]) for r in (health_data or []) if r.get("health_pct") is not None]
        healthy_pct = round(sum(vals) / len(vals)) if vals else None
    except Exception:
        pass

    active_str = f" ({active_now} running)" if active_now else ""
    health_str = f"{healthy_pct}% avg" if healthy_pct is not None else "N/A"
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    brief = (
        f"⚡ *War Room Morning Brief*\n_{now_str}_\n\n"
        f"🤖 *Fleet:* {total_agents} agents{active_str}\n"
        f"💚 *Health:* {health_str} success rate\n\n"
        f"Dashboard → http://127.0.0.1:8765"
    )

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{bot_token}/sendMessage",
                json={"chat_id": chat_id, "text": brief, "parse_mode": "Markdown"},
            )
        if r.status_code == 200:
            return JSONResponse({"ok": True})
        return JSONResponse({"error": r.text}, status_code=502)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=502)
