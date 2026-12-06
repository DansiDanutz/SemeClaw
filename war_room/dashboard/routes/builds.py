"""Meeting Execute and builds (server.py breakup slice 14).

- POST /api/meeting/execute          synthesize a meeting report into a single-file HTML build
- GET  /build/{build_slug}/{filename} serve a file from a build
- GET  /api/meeting/builds            list builds

`_BUILDS_DIR` and the LLM helpers stay in server.py and are reached lazily
through `_srv()`.
"""

import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

logger = logging.getLogger(__name__)

router = APIRouter(tags=["builds"])


def _srv():
    from war_room.dashboard import server

    return server


@router.post("/api/meeting/execute")
async def api_meeting_execute(request: Request):
    """Synthesize a finalized War Room meeting into production code.

    Reads all agent contributions from the meeting report, then calls an LLM
    to generate a complete, deployable single-file HTML+CSS+JS artifact.
    Stores the result in war_room/builds/{meeting_name}/ and returns a
    preview URL.

    Request body:
    {
      "name":    "report filename",
      "type":    "webpage" | "dashboard" | "landing" | "doc" (default: "webpage"),
      "deploy":  false  // set true to also push to Vercel
    }
    """
    data = await request.json()
    name = Path(data.get("name", "")).name
    kind = (data.get("type") or "webpage").strip().lower()

    if not name:
        return JSONResponse({"error": "name required"}, status_code=400)

    report_path = _srv()._find_report(name)
    if report_path is None:
        return JSONResponse({"error": "report not found"}, status_code=404)

    content = report_path.read_text(encoding="utf-8")

    # ── Build the synthesis prompt ────────────────────────────────────────
    system = """You are a senior full-stack engineer and UI designer.
You have just attended a War Room meeting where multiple specialist agents
produced research, strategy, copy, and architecture guidance.

Your job: synthesize ALL of their output into a single, production-ready
HTML file (inline CSS + inline JS, no external dependencies except Google Fonts).

Design system — "DansLab Claude Edition":
- Palette: background #080808, surface #111111, border #1e1e1e
  accent-gold #D4A853, accent-glow rgba(212,168,83,0.15)
  text-primary #F0EDE8, text-muted #888880
- Typography: 'Inter' (Google Fonts) — hero 72-96px, section 48px, body 16-18px
- Motion: subtle fade-in on scroll (IntersectionObserver), hover lifts
- Style: dark luxury — think Anthropic.com meets a Y Combinator portfolio site.
  Strong hierarchy, generous whitespace, no gradients, precise grid.
  Cards have 1px #1e1e1e border + soft box-shadow: 0 0 40px rgba(0,0,0,0.8)
- Must be self-contained: single HTML file, no external JS, minimal CDN (fonts only)
- Must be mobile-responsive with a hamburger nav
- No placeholder text — use ONLY real content from the meeting

Extract from each agent section and use verbatim where appropriate:
- Research Agent → facts, competitive context, market position
- Strategist/GSD → structure, priorities, messaging hierarchy
- Writer/Hermes → all copy (headlines, body, CTAs) — use their exact words
- Architect/David → any technical decisions to feature
- Coder/Dexter → any implementation notes to honour

Return ONLY the complete HTML document, starting with <!DOCTYPE html>.
No markdown, no explanation, no code fences. Just raw HTML."""

    user = f"""Meeting report content:

{content}

Generate the complete production HTML file for a {kind}.
Start immediately with <!DOCTYPE html>."""

    raw = await _srv()._call_openrouter_large("google/gemini-2.5-pro", system, user)

    if not raw:
        # Fallback 2: Claude Sonnet via OpenRouter
        raw = await _srv()._call_openrouter_large("anthropic/claude-sonnet-4-6", system, user)

    if not raw:
        # Fallback 3: local Gemma 4 (9.6GB, free, no rate limits)
        logger.info("OpenRouter unavailable — falling back to local Gemma 4")
        raw = await _srv()._call_ollama_large("gemma4:latest", system, user)

    if not raw:
        # Fallback 4: local Qwen3 8B (lightweight but can generate HTML)
        raw = await _srv()._call_ollama_large("qwen3:8b", system, user)

    if not raw:
        return JSONResponse({"error": "LLM synthesis failed — all models unavailable"}, status_code=502)

    # Strip any accidental markdown fences
    html = raw.strip()
    if html.startswith("```"):
        html = html.split("\n", 1)[-1]
        if html.endswith("```"):
            html = html.rsplit("```", 1)[0]
    html = html.strip()

    # Ensure it starts with a valid doctype
    if not html.lower().startswith("<!doctype"):
        idx = html.lower().find("<!doctype")
        if idx >= 0:
            html = html[idx:]

    # ── Persist ───────────────────────────────────────────────────────────
    build_slug = name.replace(".md", "").rstrip(".")
    build_dir = _srv()._BUILDS_DIR / build_slug
    build_dir.mkdir(parents=True, exist_ok=True)
    index_path = build_dir / "index.html"
    index_path.write_text(html, encoding="utf-8")

    preview_url = f"/build/{build_slug}/index.html"
    return JSONResponse(
        {
            "ok": True,
            "build_slug": build_slug,
            "preview_url": preview_url,
            "public_url": f"{_srv().SEMECLAW_PUBLIC_URL}{preview_url}",
            "file_size_kb": round(len(html.encode()) / 1024, 1),
            "kind": kind,
            "message": "War Room synthesis complete. Open preview_url to view the result.",
        }
    )


@router.get("/build/{build_slug}/{filename}")
async def api_build_file(build_slug: str, filename: str):
    """Serve files from a completed War Room build."""
    safe_slug = Path(build_slug).name
    safe_file = Path(filename).name
    file_path = _srv()._BUILDS_DIR / safe_slug / safe_file
    if not file_path.exists():
        return JSONResponse({"error": "build file not found"}, status_code=404)
    media = "text/html" if safe_file.endswith(".html") else "text/plain"
    return Response(
        content=file_path.read_bytes(),
        media_type=media,
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/api/meeting/builds")
async def api_meeting_builds():
    """List all completed War Room builds."""
    builds = []
    if _srv()._BUILDS_DIR.exists():
        for d in sorted(_srv()._BUILDS_DIR.iterdir()):
            if d.is_dir():
                index = d / "index.html"
                builds.append(
                    {
                        "slug": d.name,
                        "preview_url": f"/build/{d.name}/index.html",
                        "size_kb": round(index.stat().st_size / 1024, 1) if index.exists() else 0,
                        "modified": datetime.fromtimestamp(index.stat().st_mtime, tz=timezone.utc).isoformat()
                        if index.exists()
                        else None,
                    }
                )
    return JSONResponse({"count": len(builds), "builds": builds})
