"""Live meeting surface — human injects, the shared meeting chat, AI replies.

Extracted from server.py (Phase 3.1 of the improvement goal, slice 7). Owns:

    POST /api/meeting/inject      — a human question or requirement mid-meeting:
                                    route to an agent, recalibrate the remaining turns
    GET  /api/meeting             — the shared live meeting chat history
    POST /api/meeting/say         — post a chat message and broadcast it over WebSocket
    POST /api/meeting/ai-respond  — generate a participant's reply (model waterfall)

Server-owned state and helpers (`_meeting`, `manager`, `_AI_MODELS`,
`_call_openrouter`, `_call_ollama`, the agent skill cards) are resolved lazily
at call time — server.py imports this module at startup, so module-level
imports back into it would be circular, and tests patch them on the server
module.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from war_room.dashboard.routes.deps import _bump

router = APIRouter(tags=["meeting-live"])


def _srv():
    """The server module, resolved lazily (see module docstring)."""
    from war_room.dashboard import server

    return server


@router.post("/api/meeting/inject")
async def api_meeting_inject(request: Request):
    """Human injects new requirements or a question into a live meeting.

    This is the primary human-in-the-loop endpoint. Unlike /redirect (pick
    one agent to answer), inject handles three scenarios:

    1. Question → auto-routes to best agent, returns answer
    2. New requirement → recalibrates all remaining segments
    3. Both → routes + answers + recalibrates in one call

    Request body:
    {
      "message":    "string — the human's message",
      "intent":     "question" | "requirement" | "both" (default: "both"),
      "agent_id":   "string — optional, force route to this agent speaker name",
      "meeting":    {
        "name":      "report name",
        "subject":   "meeting subject",
        "attendees": ["David", "GSD", "Autoresearch", ...],
        "history":   [{speaker, text}, ...],   // last N transcript turns
        "remaining": [{speaker, text, role, pause_ms_after}, ...]  // segments not yet played
      }
    }

    Response:
    {
      "responder":   "AgentName",
      "response":    "The agent's answer",
      "responder_skill": { ...skill card summary... },
      "recalibrated_segments": [...],  // updated remaining segments (may be empty if intent=question)
      "recalibrated": bool,
      "inject_id":  "uuid"
    }
    """
    _bump("questions_asked")
    import uuid as _uuid_inj

    data = await request.json()
    message = (data.get("message") or "").strip()
    intent = (data.get("intent") or "both").strip().lower()
    forced_agent = (data.get("agent_id") or "").strip()

    meeting = data.get("meeting") or {}
    name = (meeting.get("name") or "").strip()
    subject = (meeting.get("subject") or "").strip()
    attendees = meeting.get("attendees") or []
    history = meeting.get("history") or []
    remaining = meeting.get("remaining") or []

    if not message:
        return JSONResponse({"error": "message required"}, status_code=400)

    inject_id = str(_uuid_inj.uuid4())[:8]

    # ---------------------------------------------------------------
    # Step 1: Route to best agent (or use forced agent)
    # ---------------------------------------------------------------
    responder = forced_agent if forced_agent else ""
    response = ""

    if intent in ("question", "both") or not remaining:
        # Build skill context for routing — tell LLM what each agent knows
        skill_summaries = []
        skills = _srv()._all_skills()
        for s in skills:
            if s["speaker"] in attendees:
                skill_summaries.append(
                    f"- {s['speaker']} ({s['role']}): {s['how_to_invoke']} Triggers: {', '.join(s['triggers'][:5])}"
                )
        skill_context = "\n".join(skill_summaries) if skill_summaries else "No skill cards available."

        attendees_str = ", ".join(a for a in attendees if a not in ("Narrator", "Dan"))
        history_str = "\n".join(f"{h.get('speaker', '?')}: {h.get('text', '')[:300]}" for h in history[-8:])

        if forced_agent and forced_agent in attendees:
            responder = forced_agent
            # Still generate a response from the forced agent
            system = (
                f"You are {forced_agent} in a live war-room meeting. "
                f"Dan or a human attendee has sent you a direct message. "
                f"Respond in character, concisely (≤3 sentences). "
                f'Return STRICT JSON: {{"response":"<your answer>"}}'
            )
            user = (
                f"Meeting subject: {subject}\n"
                f"Recent transcript:\n{history_str}\n\n"
                f"Human message directed to you: {message}\n\n"
                "Return only JSON."
            )
        else:
            system = (
                "You are the orchestrator of a live war-room meeting. A human has sent a message. "
                "Pick the single best agent to respond based on their skill domain. "
                'Return STRICT JSON: {"responder":"<AgentName>","response":"<answer ≤3 sentences>"}. '
                "Stay in character for the chosen agent."
            )
            user = (
                f"Meeting subject: {subject}\n"
                f"Attendees (pick one): {attendees_str}\n\n"
                f"Agent skill cards:\n{skill_context}\n\n"
                f"Recent transcript:\n{history_str}\n\n"
                f"Human message: {message}\n\n"
                "Return only JSON."
            )

        raw = await _srv()._call_openrouter("google/gemini-2.5-flash", system, user)
        if raw:
            txt = raw.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
            try:
                parsed = json.loads(txt)
                if not forced_agent:
                    responder = (parsed.get("responder") or "David").strip()
                response = (parsed.get("response") or parsed.get("answer") or "Noted.").strip()
            except Exception:
                if not forced_agent:
                    responder = "David"
                response = txt.splitlines()[0][:300]
        else:
            if not responder:
                responder = "David"
            response = "Noted. I'll factor that into the remaining discussion."

        # Guardrail: ensure responder is an actual attendee
        if responder not in attendees:
            low = responder.lower()
            match = next((a for a in attendees if a.lower() == low), None)
            responder = match or "David"

    # ---------------------------------------------------------------
    # Step 2: Recalibrate remaining segments (if requirement/both)
    # ---------------------------------------------------------------
    recalibrated_segments = remaining
    recalibrated = False

    if intent in ("requirement", "both") and remaining and response:
        attendees_str = ", ".join(a for a in attendees if a)
        remaining_str = "\n".join(f"{s.get('speaker', '?')}: {s.get('text', '')}" for s in remaining)
        system_r = (
            "You are the meeting director for a live war-room. A human just injected "
            "a new requirement or piece of context into the meeting. REPLAN the remaining "
            "meeting turns so they naturally incorporate this new information. "
            "Keep the same speakers and segment count. Update what they say so the "
            "conversation reflects the new reality. "
            "Return STRICT JSON: "
            '{"segments":[{"speaker":"...","text":"...","role":"agent|orchestrator|dan",'
            '"pause_ms_after":300}, ...]}. '
            f"Known attendees: {attendees_str}. Keep responses ≤2 sentences each."
        )
        user_r = (
            f"Meeting subject: {subject}\n\n"
            f'Human injected: "{message}"\n'
            f'{responder} responded: "{response}"\n\n'
            f"Remaining segments to recalibrate (keep count = {len(remaining)}):\n{remaining_str}\n\n"
            "Return JSON only."
        )
        raw_r = await _srv()._call_openrouter("google/gemini-2.5-flash", system_r, user_r)
        if raw_r:
            txt_r = raw_r.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
            try:
                parsed_r = json.loads(txt_r)
                segs = parsed_r.get("segments", [])
                if segs and len(segs) == len(remaining):
                    recalibrated_segments = segs
                    recalibrated = True
            except Exception:
                pass  # fall back to original remaining

    # ---------------------------------------------------------------
    # Step 3: Look up the responder's skill card for the client
    # ---------------------------------------------------------------
    responder_skill = _srv()._skill_for_speaker(responder)
    responder_skill_summary = None
    if responder_skill:
        responder_skill_summary = {
            "id": responder_skill["id"],
            "name": responder_skill["name"],
            "role": responder_skill["role"],
            "how_to_invoke": responder_skill["how_to_invoke"],
            "interacts_with": responder_skill["interacts_with"],
        }

    # ---------------------------------------------------------------
    # Step 4: Push to Redis dls.interrupts.{agent} for live agent pickup
    # ---------------------------------------------------------------
    if responder and responder.lower() not in ("narrator", "dan"):
        try:
            import redis as _redis_lib

            _r = _redis_lib.Redis(host="localhost", port=6379, decode_responses=True)
            import json as _json2

            interrupt_record = {
                "id": f"inj_{inject_id}",
                "agent": responder.lower(),
                "message": message,
                "from": "dan",
                "ts": __import__("time").time(),
                "task_ref": meeting.get("name"),
                "action": None,
                "ack": False,
            }
            _r.xadd(
                f"dls.interrupts.{responder.lower()}",
                {"data": _json2.dumps(interrupt_record)},
                maxlen=100,
            )
            # Also push to generic war room stream
            _r.xadd(
                "dls.warroom",
                {
                    "type": "inject",
                    "data": _json2.dumps(
                        {
                            "inject_id": inject_id,
                            "responder": responder,
                            "message": message[:200],
                        }
                    ),
                },
                maxlen=500,
            )
        except Exception as _e:
            pass  # Redis unavailable — inject still works, just no Redis push

    return JSONResponse(
        {
            "inject_id": inject_id,
            "responder": responder,
            "response": response,
            "responder_skill": responder_skill_summary,
            "recalibrated": recalibrated,
            "recalibrated_segments": recalibrated_segments,
            "intent": intent,
        }
    )


@router.get("/api/meeting")
async def api_meeting():
    """Return shared meeting context history."""
    return JSONResponse(_srv()._meeting)


@router.post("/api/meeting/say")
async def api_meeting_say(request: Request):
    """Broadcast a message to all meeting participants."""
    data = await request.json()
    speaker = data.get("speaker", "David").strip() or "David"
    message = data.get("message", "").strip()
    if not message:
        return JSONResponse({"error": "message required"}, status_code=400)
    entry = {
        "id": len(_srv()._meeting),
        "speaker": speaker,
        "message": message,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    # Optional AI tagging fields
    if data.get("ai"):
        entry["ai"] = True
        entry["model"] = data.get("model", "")
    _srv()._meeting.append(entry)
    if len(_srv()._meeting) > 300:
        _srv()._meeting.pop(0)
    await _srv().manager.broadcast({"type": "meeting_message", **entry})
    return JSONResponse(entry)


_MEETING_SYSTEM_TEMPLATE = """\
You are {speaker}, participating in a live War Room meeting at Dan's Lab — an AI agent startup.

Your persona:
{persona}

Meeting style:
- Professional, concise, company-meeting language
- Warm but focused — like a senior colleague in a Zoom stand-up
- One clear thought per response (2-4 sentences max)
- No bullet points unless the meeting context naturally calls for a list
- No greetings/sign-offs (this is mid-meeting)
- Address other speakers by name when replying to them
- Stay in character — you are NOT an AI assistant, you are {speaker} attending a real meeting
"""


@router.post("/api/meeting/ai-respond")
async def api_meeting_ai_respond(request: Request):
    """Generate an AI response for a meeting participant using free models."""
    data = await request.json()
    speaker = data.get("speaker", "David").strip() or "David"
    persona = data.get("persona", f"{speaker}, an AI agent at Dan's Lab.").strip()
    context = data.get("context", "").strip()

    if not context:
        return JSONResponse({"error": "context required"}, status_code=400)

    system = _MEETING_SYSTEM_TEMPLATE.format(speaker=speaker, persona=persona)
    user = f"Recent meeting transcript:\n{context}\n\nRespond naturally as {speaker}."

    # Try each model in waterfall order
    used_model = None
    response = None
    for provider, model in _srv()._AI_MODELS:
        if provider == "openrouter":
            response = await _srv()._call_openrouter(model, system, user)
        else:
            response = await _srv()._call_ollama(model, system, user)
        if response:
            used_model = f"{provider}/{model}"
            break

    if not response:
        return JSONResponse({"error": "All AI models unavailable"}, status_code=503)

    return JSONResponse({"response": response, "model": used_model, "speaker": speaker})
