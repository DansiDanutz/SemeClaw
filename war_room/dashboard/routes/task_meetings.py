"""Dashboard Task Meeting: the live, LLM-scripted planning meeting streamed over WebSocket.

Extracted from server.py (Phase 3.1 of the improvement goal, slice 8), and back in service:
routes/meetings.py took over POST /api/meeting/task and GET /api/meeting/history/{id} for the
Telegram bridge with a synchronous engine that broadcasts nothing, which left the dashboard's
Task Meeting stage empty. The dashboard now starts and reads its meetings on its own paths;
the Telegram bridge keeps the shared ones.

    POST /api/task-meeting/start                 start a live meeting (runs in the background)
    GET  /api/task-meeting/history/{meeting_id}  one meeting's full transcript
    GET  /api/meeting/history                    the dashboard's recent meetings
    POST /api/meeting/task/{meeting_id}/answer   answer the question the meeting paused on
    POST /api/meeting/task/{meeting_id}/comment  drop a live comment into the meeting
    GET  /api/task-meeting                       the pre-generated meeting for a finished task
    POST /api/task-meeting/replan                replan a meeting around a human message

Server-owned helpers (the WebSocket `manager`, the model list and LLM endpoints, report and
task-meeting caches) are resolved lazily at call time: server.py imports this module at
startup, so module-level imports back into it would be circular.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets as _secrets
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from war_room.dashboard.routes.voice import _LANG_NAMES

logger = logging.getLogger("war_room.dashboard.task_meetings")
router = APIRouter(tags=["task-meetings"])


def _srv():
    """The server module, resolved lazily (see module docstring)."""
    from war_room.dashboard import server

    return server


# In-memory, one process; a restart forgets past meetings.
_meeting_sessions: dict[str, dict] = {}  # meeting_id -> session
_meeting_waiters: dict[str, asyncio.Event] = {}  # meeting_id -> event for user answer
_meeting_user_answers: dict[str, str] = {}  # meeting_id -> user answer text


# ---------------------------------------------------------------------------
# Task-driven meeting system — LLM script generation + background runner
# ---------------------------------------------------------------------------

_TASK_MEETING_SYSTEM = """\
You are the War Room Orchestrator AI. Generate a NATURAL, HUMAN-SOUNDING meeting script where AI agents debate, agree, push back, and collaborate on a task. This must sound like a real team conversation — not a formal corporate briefing.

AGENTS (each has a distinct personality):
- Orchestrator (David): Calm, strategic. Sees the big picture. Opens and closes meetings. Occasional dry humor.
- Dexter: Blunt, technical, confident. Gets straight to the point. Sometimes challenges others. "That's gonna need a proper backend — here's why..."
- Memo: Organized, practical, friendly. Asks follow-up questions. Catches things others miss. "Wait, have we thought about..."
- Sienna: Sharp, direct. Focused on money/crypto side. Skeptical of over-engineering. "Let's not overcomplicate this."
- Nano: Enthusiastic, builder mindset. Loves shipping fast. Sometimes overcommits. "I can knock that out tonight."
- GSD: Structured planner. Breaks everything into phases. Keeps people honest about timelines.
- Hermes: Communicator. Thinks about how info flows, what Dan needs to know, documentation.
- Pi: Research-focused. Brings data and alternatives. "I actually benchmarked three approaches and..."

CONVERSATION RULES — THIS IS CRITICAL:
1. Write like real speech — contractions, short sentences, natural rhythm. NOT formal bullet-point corporate speak.
2. Agents REACT to what others say: "Yeah, that tracks." / "Hmm, not sure about that." / "Dexter's right, but..."
3. Include natural pacing: brief agreements, light pushback, one moment of genuine debate resolved by consensus
4. 2-4 agents only (the most relevant). 8-12 turns total. No speeches — keep each turn to 1-3 sentences MAX.
5. ONE optional clarifying question if genuinely ambiguous — skip if clear.
6. Close with specific, named assignments — Orchestrator wraps it up, agents confirm their piece.
7. The narrator_intro is spoken BY A NARRATOR (not an agent) — warm, story-like, sets the scene.

OUTPUT FORMAT: strict JSON only, no markdown fences, no extra text:
{
  "title": "Short punchy title (4-7 words)",
  "narrator_intro": "One or two sentences. Set the scene warmly — what's the challenge and who's in the room.",
  "agents": ["Orchestrator", "Dexter", "Memo"],
  "turns": [
    {"speaker": "Orchestrator", "text": "Alright, here's what we're looking at...", "type": "intro"},
    {"speaker": "Dexter", "text": "Yeah, I was thinking the same. The tricky part is...", "type": "discuss"},
    {"speaker": "Memo", "text": "Hold on — have we accounted for...?", "type": "discuss"},
    {"speaker": "Dexter", "text": "Fair point. We'd need to handle that in the migration.", "type": "discuss"},
    {"speaker": "Orchestrator", "text": "Good catch. Let's lock it down then.", "type": "discuss"},
    {"speaker": "Memo", "text": "One question before we move on — ...", "type": "question", "to_user": true, "question": "Specific question?"},
    {"speaker": "Dexter", "text": "On it. I'll handle X and Y.", "type": "assignment", "tasks": ["Task X", "Task Y"]},
    {"speaker": "Memo", "text": "I'll own Z.", "type": "assignment", "tasks": ["Task Z"]},
    {"speaker": "Orchestrator", "text": "Perfect. We're aligned. Let's move.", "type": "close"}
  ]
}
"""

_TASK_MEETING_FALLBACK_SCRIPT = {
    "title": "Task Planning Session",
    "agents": ["Orchestrator", "Dexter", "Memo"],
    "turns": [
        {
            "speaker": "Orchestrator",
            "text": "We have a new task that needs immediate attention. Let me break this down for the team and assign clear ownership.",
            "type": "intro",
        },
        {
            "speaker": "Dexter",
            "text": "I'll handle the technical implementation — architecture, code, and deployment. Give me the specs and I'll ship it.",
            "type": "expertise",
        },
        {
            "speaker": "Memo",
            "text": "I'll track progress, coordinate dependencies, and make sure milestones are logged in the system.",
            "type": "expertise",
        },
        {
            "speaker": "Dexter",
            "text": "Assigned: technical build and deployment pipeline.",
            "type": "assignment",
            "tasks": ["Technical implementation", "Deployment"],
        },
        {
            "speaker": "Memo",
            "text": "Assigned: project tracking and coordination.",
            "type": "assignment",
            "tasks": ["Progress tracking", "Milestone logging"],
        },
        {
            "speaker": "Orchestrator",
            "text": "Clear ownership established. Dexter leads implementation, Memo owns coordination. Execute and report back.",
            "type": "close",
        },
    ],
}


async def _generate_meeting_script(task: str, user_context: str = "", lang: str = "en") -> dict:
    """Call LLM waterfall to generate a structured meeting script JSON.
    Returns parsed dict on success, falls back to _TASK_MEETING_FALLBACK_SCRIPT on any failure.
    """
    prompt = task
    if user_context:
        prompt = f"{task}\n\nAdditional context: {user_context}"
    if lang and lang != "en":
        lang_name = _LANG_NAMES.get(lang, "English")
        prompt += f"\n\nIMPORTANT: Generate ALL text in this meeting script in {lang_name}. The title, narrator_intro, and every speaker turn MUST be written in {lang_name}."

    raw: str | None = None
    for provider, model in _srv()._AI_MODELS:
        try:
            if provider == "openrouter":
                raw = await _call_openrouter_meeting(model, _TASK_MEETING_SYSTEM, prompt)
            else:
                raw = await _call_ollama_meeting(model, _TASK_MEETING_SYSTEM, prompt)
            if raw:
                break
        except Exception as e:
            logger.warning("_generate_meeting_script %s/%s failed: %s", provider, model, e)

    if not raw:
        logger.warning("_generate_meeting_script: all models failed, using fallback")
        return _TASK_MEETING_FALLBACK_SCRIPT

    # Strip possible markdown fences the model may add despite instructions
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1]
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    if raw.endswith("```"):
        raw = raw[: raw.rfind("```")].strip()

    try:
        script = json.loads(raw)
        # Minimal validation
        if not isinstance(script.get("turns"), list) or not script["turns"]:
            raise ValueError("turns missing or empty")
        if not isinstance(script.get("title"), str):
            script["title"] = "Task Planning Session"
        if not isinstance(script.get("agents"), list):
            script["agents"] = list({t["speaker"] for t in script["turns"]})
        return script
    except Exception as e:
        logger.warning("_generate_meeting_script JSON parse error: %s — raw: %.200s", e, raw)
        return _TASK_MEETING_FALLBACK_SCRIPT


async def _call_openrouter_meeting(model: str, system: str, user: str) -> str | None:
    """OpenRouter call with higher token limit for meeting script generation."""
    key = _srv()._openrouter_key()
    if not key:
        return None
    headers = {
        "Authorization": f"Bearer {key}",
        "HTTP-Referer": "https://nervix.ai",
        "X-Title": "NERVIX War Room",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "max_tokens": 2000,
        "temperature": 0.85,  # slightly creative for natural-sounding dialogue
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    try:
        async with httpx.AsyncClient(base_url=_srv()._OPENROUTER_BASE, timeout=60.0) as c:
            r = await c.post("/chat/completions", headers=headers, json=payload)
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        logger.warning("OpenRouter meeting %s failed: %s", model, e)
        return None


async def _call_ollama_meeting(model: str, system: str, user: str) -> str | None:
    """Ollama call with higher token limit for meeting script generation."""
    payload = {
        "model": model,
        "stream": False,
        "options": {"num_predict": 2000, "temperature": 0.85},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    try:
        async with httpx.AsyncClient(base_url=_srv()._OLLAMA_BASE, timeout=120.0) as c:
            r = await c.post("/api/chat", json=payload)
            r.raise_for_status()
            return r.json()["message"]["content"].strip()
    except Exception as e:
        logger.warning("Ollama meeting %s failed: %s", model, e)
        return None


async def _run_task_meeting(meeting_id: str, task: str, user_answer: str | None = None, lang: str = "en"):
    """Background asyncio task that drives the full meeting turn-by-turn."""
    session = _meeting_sessions[meeting_id]

    # 1. Announce start
    await _srv().manager.broadcast(
        {
            "type": "meeting_task_start",
            "meeting_id": meeting_id,
            "task": task,
            "title": session.get("title", "Task Planning Session"),
        }
    )

    # 2. Generate script
    script = await _generate_meeting_script(task, session.get("user_context", ""), lang=lang)

    # Narrator intro: read task + agent reasons before meeting starts
    narrator_text = script.get("narrator_intro", "")
    if narrator_text:
        session["turns"].append({"speaker": "Narrator", "text": narrator_text, "type": "narrator"})
        await _srv().manager.broadcast(
            {
                "type": "meeting_task_message",
                "meeting_id": meeting_id,
                "speaker": "Narrator",
                "text": narrator_text,
                "turn_type": "narrator",
            }
        )
        await asyncio.sleep(2.5)
    session["title"] = script.get("title", "Task Planning Session")
    session["agents"] = script.get("agents", [])
    turns = script.get("turns", [])

    # Broadcast updated title/agents now that we have them
    await _srv().manager.broadcast(
        {
            "type": "meeting_task_meta",
            "meeting_id": meeting_id,
            "title": session["title"],
            "agents": session["agents"],
        }
    )

    assignments: list[dict] = []

    # 3. Walk through each turn
    for turn in turns:
        speaker = turn.get("speaker", "Orchestrator")
        text = turn.get("text", "").strip()
        turn_type = turn.get("type", "talk")
        to_user = turn.get("to_user", False)
        ts = datetime.now(timezone.utc).isoformat()

        if not text:
            continue

        # Record in session
        session["turns"].append(
            {
                "speaker": speaker,
                "text": text,
                "type": turn_type,
                "to_user": to_user,
                "ts": ts,
            }
        )

        # Collect assignments
        if turn.get("tasks"):
            assignments.append({"agent": speaker, "tasks": turn["tasks"]})

        # Broadcast the full turn message (streaming: true signals UI should animate)
        await _srv().manager.broadcast(
            {
                "type": "meeting_task_message",
                "meeting_id": meeting_id,
                "speaker": speaker,
                "text": text,
                "turn_type": turn_type,
                "streaming": True,
                "ts": ts,
            }
        )

        # Stream word-by-word chunks (~50 ms between words)
        words = text.split()
        for word in words:
            await _srv().manager.broadcast(
                {
                    "type": "meeting_task_chunk",
                    "meeting_id": meeting_id,
                    "chunk": word + " ",
                }
            )
            await asyncio.sleep(0.05)

        # Simulate realistic speaking time: 50 ms per word, capped at 4 s
        speak_delay = min(len(words) * 0.05, 4.0)
        await asyncio.sleep(speak_delay)

        # If this turn asks the user a question, pause and wait
        if to_user:
            session["status"] = "awaiting_user"
            event = asyncio.Event()
            _meeting_waiters[meeting_id] = event

            await _srv().manager.broadcast(
                {
                    "type": "meeting_task_user_question",
                    "meeting_id": meeting_id,
                    "question": turn.get("question", text),
                    "speaker": speaker,
                }
            )

            # Wait up to 5 minutes for a user answer
            try:
                await asyncio.wait_for(event.wait(), timeout=300.0)
            except asyncio.TimeoutError:
                logger.info("Meeting %s: user question timed out, continuing", meeting_id)

            # Consume the answer
            answer = _meeting_user_answers.pop(meeting_id, None)
            session["status"] = "running"
            _meeting_waiters.pop(meeting_id, None)

            if answer:
                answer_ts = datetime.now(timezone.utc).isoformat()
                user_turn = {
                    "speaker": "Dan",
                    "text": answer,
                    "type": "user_answer",
                    "ts": answer_ts,
                }
                session["turns"].append(user_turn)
                await _srv().manager.broadcast(
                    {
                        "type": "meeting_task_message",
                        "meeting_id": meeting_id,
                        "speaker": "Dan",
                        "text": answer,
                        "turn_type": "user_answer",
                        "streaming": False,
                        "ts": answer_ts,
                    }
                )

        await asyncio.sleep(0.3)  # Brief pause between speakers

    # 4. Mark complete and broadcast final assignments
    session["status"] = "complete"
    session["assignments"] = assignments
    await _srv().manager.broadcast(
        {
            "type": "meeting_task_complete",
            "meeting_id": meeting_id,
            "title": session["title"],
            "assignments": assignments,
        }
    )


# ---------------------------------------------------------------------------
# Task meeting REST endpoints
# ---------------------------------------------------------------------------


@router.post("/api/task-meeting/start")
async def api_meeting_task(request: Request):
    """Start an AI-driven task planning meeting.

    Body: {"task": "...", "user_context": "..."}
    Returns: {"meeting_id": "...", "status": "starting"}
    """
    data = await request.json()
    task = (data.get("task") or "").strip()
    user_context = (data.get("user_context") or "").strip()
    lang = (data.get("lang") or "en").strip()

    if not task:
        return JSONResponse({"error": "task required"}, status_code=400)

    meeting_id = _secrets.token_hex(4)  # 8-char hex

    session: dict = {
        "id": meeting_id,
        "title": "Task Planning Session",
        "task": task,
        "user_context": user_context,
        "lang": lang,
        "agents": [],
        "status": "running",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "turns": [],
        "assignments": [],
    }
    _meeting_sessions[meeting_id] = session

    asyncio.create_task(_run_task_meeting(meeting_id, task, lang=lang))

    return JSONResponse({"meeting_id": meeting_id, "status": "starting"})


@router.get("/api/meeting/history")
async def api_meeting_history():
    """List all past task-driven meetings (summary, no full turns)."""
    result = []
    for session in _meeting_sessions.values():
        result.append(
            {
                "id": session["id"],
                "title": session["title"],
                "task": session["task"],
                "agents": session["agents"],
                "status": session["status"],
                "created_at": session["created_at"],
                "assignments": session["assignments"],
            }
        )
    # Newest first
    result.sort(key=lambda s: s["created_at"], reverse=True)
    return JSONResponse(result)


@router.get("/api/task-meeting/history/{meeting_id}")
async def api_meeting_history_detail(meeting_id: str):
    """Full transcript for a single task-driven meeting."""
    session = _meeting_sessions.get(meeting_id)
    if not session:
        return JSONResponse({"error": "meeting not found"}, status_code=404)
    return JSONResponse(session)


@router.post("/api/meeting/task/{meeting_id}/answer")
async def api_meeting_task_answer(meeting_id: str, request: Request):
    """Submit a user answer to a paused meeting waiting for input.

    Body: {"answer": "..."}
    """
    session = _meeting_sessions.get(meeting_id)
    if not session:
        return JSONResponse({"error": "meeting not found"}, status_code=404)

    data = await request.json()
    answer = (data.get("answer") or "").strip()
    if not answer:
        return JSONResponse({"error": "answer required"}, status_code=400)

    _meeting_user_answers[meeting_id] = answer

    event = _meeting_waiters.get(meeting_id)
    if event:
        event.set()

    return JSONResponse({"ok": True, "meeting_id": meeting_id})


# ---------------------------------------------------------------------------
# Live comment injected into an ongoing meeting
# ---------------------------------------------------------------------------
@router.post("/api/meeting/task/{meeting_id}/comment")
async def api_meeting_task_comment(meeting_id: str, request: Request):
    """Inject a live user comment into an ongoing meeting.

    The comment is broadcast to all WS clients as a meeting_task_message
    (user type) and also stored in the session transcript so the LLM can
    read it on the next agent turn.

    Body: {"comment": "..."}
    """
    session = _meeting_sessions.get(meeting_id)
    if not session:
        return JSONResponse({"error": "meeting not found"}, status_code=404)

    data = await request.json()
    comment = (data.get("comment") or "").strip()
    if not comment:
        return JSONResponse({"error": "comment required"}, status_code=400)

    ts = datetime.now(timezone.utc).isoformat()
    turn = {"speaker": "Dan", "text": comment, "type": "user_comment", "ts": ts}

    # Store in session so agents can see it
    session.setdefault("turns", []).append(turn)

    # Broadcast to all WS clients
    msg = {
        "type": "meeting_task_message",
        "meeting_id": meeting_id,
        "speaker": "Dan",
        "text": comment,
        "turn_type": "user_comment",
        "streaming": False,
        "ts": ts,
    }
    # `_ws_clients` never existed — this raised NameError on every user
    # comment; broadcast through the shared manager like every other route.
    await _srv().manager.broadcast(msg)

    # Also signal the meeting loop if it's waiting for a user answer
    # (comment can act as an implicit answer)
    _meeting_user_answers[meeting_id] = comment
    event = _meeting_waiters.get(meeting_id)
    if event:
        event.set()

    return JSONResponse({"ok": True, "meeting_id": meeting_id})


# ---------------------------------------------------------------------------
# Task-meeting endpoints — pre-generated meetings attached to completed tasks
# ---------------------------------------------------------------------------


@router.get("/api/task-meeting")
async def api_task_meeting(task: str = "", run_id: str = ""):
    """Return the pre-generated meeting for a completed task.

    Called when the user clicks any completed task card in the dashboard.
    Priority: task slug cache → run_id scan → on-the-fly generation.
    Always returns: {task, run_id, report_name, segments, title, cached}
    """
    from war_room.dashboard.meeting_skill import build_script

    # 1. Look up by task slug
    if task:
        cached = _srv()._get_task_meeting(task)
        if cached:
            return JSONResponse({**cached, "cached": True})

    # 2. Look up by run_id scan
    if run_id and _srv().TASK_MEETINGS_FILE.exists():
        try:
            data = json.loads(_srv().TASK_MEETINGS_FILE.read_text(encoding="utf-8"))
            for entry in data.values():
                if entry.get("run_id") == run_id:
                    return JSONResponse({**entry, "cached": True})
        except Exception:
            pass

    # 3. On-the-fly generation — find the most relevant report
    reports = sorted(_srv().RESEARCH_DIR.glob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
    if not reports:
        return JSONResponse({"error": "no reports found"}, status_code=404)

    lookup_task = task or ""
    report = (
        next(
            (r for r in reports if lookup_task[:30].lower().replace(" ", "-") in r.name.lower()),
            reports[0],
        )
        if lookup_task
        else reports[0]
    )

    content = report.read_text(encoding="utf-8")
    effective_task = task or _srv()._extract_task_from_report(content)
    effective_run_id = run_id or _srv()._lookup_run_id_for_task(effective_task) or report.stem[:8]

    script_obj = build_script(report_content=content, task=effective_task, meeting_id=effective_run_id)
    script = script_obj.to_dict()

    return JSONResponse(
        {
            "task": effective_task,
            "run_id": effective_run_id,
            "report_name": report.name,
            "segments": script.get("segments", []),
            "title": script.get("title", ""),
            "cached": False,
        }
    )


@router.post("/api/task-meeting/replan")
async def api_task_meeting_replan(request: Request):
    """Human-in-the-loop replan during a meeting. Max 2 replans enforced server-side.

    Body: {task, human_message, history, remaining, replan_count}
    Returns updated script segments, or {finalized: true} after 2 replans.
    """
    data = await request.json()
    replan_count = int(data.get("replan_count", 0))

    if replan_count >= 2:
        return JSONResponse(
            {
                "finalized": True,
                "message": "Meeting finalized after 2 interactions",
            }
        )

    task = (data.get("task") or "").strip()
    human_message = (data.get("human_message") or "").strip()
    remaining = data.get("remaining", [])

    if not task:
        return JSONResponse({"error": "task required"}, status_code=400)

    # Generate updated script incorporating the human message
    updated_script = await _generate_meeting_script(task, user_context=human_message)

    # Inject human_message as first turn so the flow acknowledges it
    ack_turn = {
        "speaker": "Orchestrator",
        "text": f"Noted — adjusting our plan: {human_message}",
        "type": "replan_ack",
    }
    new_segments = [ack_turn] + updated_script.get("turns", updated_script.get("segments", remaining))

    return JSONResponse(
        {
            "finalized": False,
            "task": task,
            "human_message": human_message,
            "replan_count": replan_count + 1,
            "segments": new_segments,
            "title": updated_script.get("title", ""),
        }
    )
