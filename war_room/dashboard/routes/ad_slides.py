"""Loading-screen ad slides and Sponsored Spotlight impressions (server.py breakup slice 19).

- GET  /api/meeting/loading-slides  free tier: 5 slides + a signed watch token; pro: none
- POST /api/spotlight/impression    log a Spotlight view (proxied to AdClaw when configured)

Tier, slide and AdClaw settings stay in server.py (routes/meeting_media.py also
reads them) and are reached lazily through `_srv()`.
"""

import logging
import random

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

router = APIRouter(tags=["ad-slides"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/api/meeting/loading-slides")
async def api_meeting_loading_slides(request: Request):
    """Return randomised loading slides + tier info for the meeting room screen.

    Free tier: 5 random slides + a signed watch token the client echoes back
               to /api/meeting/script to prove it went through the ad flow.
    Pro tier:  empty slides list, zero wait, no token required.

    When _srv().SEMECLAW_ADS_URL is configured the request is proxied to the central
    AdClaw server. Impressions are logged there atomically on fetch — no client
    trust required, works even across open-source self-hosted forks.
    """
    tier = _srv()._get_tier(request)

    if tier == "pro":
        return JSONResponse({"tier": "pro", "wait_ms": 0, "slides": [], "token": None})

    ip = (
        (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "unknown"))
        .split(",")[0]
        .strip()
    )

    # --- AdClaw proxy path ---
    if _srv().SEMECLAW_ADS_URL:
        try:
            async with httpx.AsyncClient(timeout=4.0) as _c:
                _r = await _c.get(
                    f"{_srv().SEMECLAW_ADS_URL}/api/slides/next",
                    params={
                        "instance_id": _srv().SEMECLAW_INSTANCE_ID,
                        "ip_hash": _srv()._hash_ip(ip),
                        "tenant_id": _srv().SEMECLAW_TENANT_ID,
                    },
                )
                if _r.status_code == 200:
                    data = _r.json()
                    data.setdefault("wait_ms", _srv().FREE_TIER_WAIT_SECONDS * 1000)
                    data.setdefault("tier", "free")
                    return JSONResponse(data)
        except Exception as _ads_err:
            logger.warning("AdClaw proxy failed, falling back to local slides: %s", _ads_err)

    # --- In-process AdClaw fallback (when no external AdClaw URL is set) ---
    if _srv()._adclaw_get_next_slide:
        try:
            served = await _srv()._adclaw_get_next_slide(
                instance_id=_srv().SEMECLAW_INSTANCE_ID,
                ip_hash=_srv()._hash_ip(ip),
                tenant_id=_srv().SEMECLAW_TENANT_ID,
                count=5,
            )
            # AdClaw answers 503 (rather than raising) when Supabase is not
            # configured; use its answer only when it actually served slides.
            if getattr(served, "status_code", 200) == 200:
                return served
            logger.warning(
                "In-process AdClaw answered %s, falling back to local slides", getattr(served, "status_code", "?")
            )
        except Exception as _adclaw_err:
            logger.warning("In-process AdClaw serving failed, falling back to local slides: %s", _adclaw_err)

    # --- Local fallback (always available, no impression tracking) ---
    all_slides = _srv()._load_slides()
    count = min(5, len(all_slides))
    slides = random.sample(all_slides, count) if len(all_slides) >= count else list(all_slides)
    token = _srv()._issue_watch_token_v2(ip)

    return JSONResponse(
        {
            "tier": "free",
            "wait_ms": _srv().FREE_TIER_WAIT_SECONDS * 1000,
            "slides": slides,
            "token": token,
        }
    )


@router.post("/api/spotlight/impression")
async def api_spotlight_impression(request: Request):
    """Log a Sponsored Spotlight impression for billing (1 credit = 1 view).
    Proxies to AdClaw if _srv().SEMECLAW_ADS_URL configured, else local logging."""
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid json"}, status_code=400)

    ad_id = body.get("ad_id", "unknown")
    slide_count = body.get("slide_count", 0)
    ip = (
        ((request.headers.get("x-forwarded-for") or "") or (request.client.host if request.client else "unknown"))
        .split(",")[0]
        .strip()
    )

    if _srv().SEMECLAW_ADS_URL:
        try:
            async with httpx.AsyncClient(timeout=4.0) as _c:
                await _c.post(
                    f"{_srv().SEMECLAW_ADS_URL}/api/impressions/log",
                    json={
                        "ad_id": ad_id,
                        "instance_id": _srv().SEMECLAW_INSTANCE_ID,
                        "ip_hash": _srv()._hash_ip(ip),
                        "slide_count": slide_count,
                    },
                )
        except Exception as _e:
            logger.warning("AdClaw impression proxy failed (non-fatal): %s", _e)
    else:
        logger.info("Spotlight impression: ad=%s slides=%s ip_hash=%s", ad_id, slide_count, _srv()._hash_ip(ip))

    return JSONResponse({"ok": True})
