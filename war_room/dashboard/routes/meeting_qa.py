"""Meeting Q&A surface — mid-meeting questions, replanning, and finalize.

Extracted from server.py (Phase 3.1 of the improvement goal, slice 6). Owns:

    POST /api/meeting/redirect  — pick the best agent to answer Dan's interjection
    POST /api/meeting/replan    — rewrite the remaining segments around the new Q&A
    POST /api/meeting/finalize  — append the Q&A + a verdict pass to the source report

LLM, report-parsing and webhook helpers (`_call_openrouter`,
`_extract_task_from_report`, `_dispatch_webhook`) still live in server.py and
are resolved lazily at call time — server.py imports this module at startup,
so module-level imports back into it would be circular, and tests patch them
on the server module.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from war_room.dashboard.routes.deps import _bump, _tenant_id
from war_room.dashboard.routes.meeting_media import MEETINGS_DIR, MEETINGS_SAVED, _find_report

router = APIRouter(tags=["meeting-qa"])


def _srv():
    """The server module, resolved lazily (see module docstring)."""
    from war_room.dashboard import server

    return server


@router.post("/api/meeting/redirect")
async def api_meeting_redirect(request: Request):
    """User injects a question/command mid-meeting. Pick best agent + generate response."""
    _bump("questions_asked")
    data = await request.json()
    question = (data.get("question") or "").strip()
    attendees = data.get("attendees") or []
    history = data.get("history") or []  # list of {speaker,text}
    subject = (data.get("subject") or "").strip()
    if not question:
        return JSONResponse({"error": "no question"}, status_code=400)

    # Compose a short context for the LLM
    attendees_str = ", ".join(a for a in attendees if a and a not in ("Narrator", "Dan"))
    history_str = "\n".join(f"{h.get('speaker', '?')}: {h.get('text', '')[:300]}" for h in history[-8:])
    system = (
        "You are the orchestrator of a live war-room meeting. Dan just interjected with a "
        "question. Pick the single best agent from the attendees to answer. Return STRICT JSON "
        'with this shape: {"responder":"<AgentName>","response":"<one or two sentences>"}. '
        "The response must stay in character for that agent, be concise (<=2 sentences), and "
        "directly address Dan's question."
    )
    user = (
        f"Meeting subject: {subject}\n"
        f"Attendees (pick one): {attendees_str}\n"
        f"Recent transcript:\n{history_str}\n\n"
        f"Dan's interjection: {question}\n\n"
        'Return only JSON. Example: {"responder":"GSD","response":"Short answer."}'
    )
    raw = await _srv()._call_openrouter("google/gemini-2.5-flash", system, user)
    if not raw:
        return JSONResponse({"responder": "David", "response": "Noted, Dan. I'll route that to the team now."})

    # Parse JSON (LLM sometimes wraps in code fences)
    txt = raw.strip()
    if txt.startswith("```"):
        txt = txt.strip("`").split("\n", 1)[-1]
        if txt.endswith("```"):
            txt = txt.rsplit("```", 1)[0]
    try:
        parsed = json.loads(txt)
        responder = parsed.get("responder", "").strip() or "David"
        response = parsed.get("response", "").strip() or "Noted, Dan."
    except Exception:
        responder, response = "David", txt.splitlines()[0][:240]

    # Guardrail: ensure responder is an actual attendee
    if responder not in attendees:
        # Best-effort fuzzy match
        low = responder.lower()
        match = next((a for a in attendees if a.lower() == low), None)
        responder = match or "David"

    return JSONResponse({"responder": responder, "response": response})


@router.post("/api/meeting/replan")
async def api_meeting_replan(request: Request):
    """Given the remaining segments + user's question + agent's answer,
    return a RECALIBRATED list of remaining segments that incorporates the
    new context. Agents may shift their take based on what Dan asked."""
    data = await request.json()
    remaining = data.get("remaining") or []  # [{speaker,text,role,pause_ms_after}, ...]
    question = (data.get("question") or "").strip()
    answer = (data.get("answer") or "").strip()
    answerer = (data.get("answerer") or "").strip()
    subject = (data.get("subject") or "").strip()
    attendees = data.get("attendees") or []

    if not remaining or not question:
        return JSONResponse({"segments": remaining, "changed": False})

    # Build context for the LLM
    attendees_str = ", ".join(a for a in attendees if a)
    remaining_str = "\n".join(f"{s.get('speaker', '?')}: {s.get('text', '')}" for s in remaining)
    system = (
        "You are the meeting director. Dan just asked a clarifying question mid-meeting and an "
        "agent answered. Now REPLAN the remaining meeting turns so they incorporate this new "
        "context naturally. Keep the same speakers where possible, but update what they say so "
        "the conversation flows smoothly from the new information. Do NOT add or remove turns; "
        "keep the same count. Return STRICT JSON: "
        '{"segments":[{"speaker":"...","text":"...","role":"agent|orchestrator|dan","pause_ms_after":300}, ...]}. '
        f"Known attendees: {attendees_str}. Keep responses short (≤2 sentences each)."
    )
    user = (
        f"Meeting subject: {subject}\n\n"
        f'Dan interjected: "{question}"\n'
        f'{answerer} answered: "{answer}"\n\n'
        f"Remaining segments to replan (keep count = {len(remaining)}):\n{remaining_str}\n\n"
        "Return JSON only."
    )
    raw = await _srv()._call_openrouter("google/gemini-2.5-flash", system, user)
    if not raw:
        return JSONResponse({"segments": remaining, "changed": False})

    txt = raw.strip()
    if txt.startswith("```"):
        txt = txt.strip("`").split("\n", 1)[-1]
        if txt.endswith("```"):
            txt = txt.rsplit("```", 1)[0]
    try:
        parsed = json.loads(txt)
        new_segs = parsed.get("segments") or []
    except Exception:
        return JSONResponse({"segments": remaining, "changed": False})

    # Guardrails: same length, valid speakers, sane text lengths
    if len(new_segs) != len(remaining):
        return JSONResponse({"segments": remaining, "changed": False})

    valid = set(attendees) | {"Dan", "David", "Narrator"}
    out = []
    for orig, nxt in zip(remaining, new_segs):
        speaker = nxt.get("speaker") or orig.get("speaker")
        if speaker not in valid:
            speaker = orig.get("speaker")
        text = (nxt.get("text") or "").strip()[:600] or orig.get("text", "")
        out.append(
            {
                "speaker": speaker,
                "text": text,
                "role": nxt.get("role") or orig.get("role") or "agent",
                "pause_ms_after": int(orig.get("pause_ms_after") or 300),
            }
        )
    return JSONResponse({"segments": out, "changed": True})


@router.post("/api/meeting/finalize")
async def api_meeting_finalize(request: Request):
    """Append the full Q&A transcript to the original report .md, then run a
    verification pass and persist an 'Updated Analysis' section. This is what
    ensures the task is correct going forward after Dan's interjections."""
    _bump("meetings_finalized")
    data = await request.json()
    name = Path(data.get("name", "")).name
    transcript = data.get("transcript") or []  # [{speaker,text,type}]
    qa_pairs = data.get("qa_pairs") or []  # [{question, responder, response}]

    path = _find_report(name)
    if not path or path.suffix != ".md":
        return JSONResponse({"error": "report not found"}, status_code=404)

    if not qa_pairs:
        return JSONResponse({"ok": True, "updated": False, "reason": "no interjections"})

    # Build the Q&A block
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    qa_block = [f"\n\n---\n\n## 💬 Meeting Interjections — {ts}\n"]
    for i, qa in enumerate(qa_pairs, 1):
        qa_block.append(f"\n### Q{i}. {qa.get('question', '').strip()}")
        qa_block.append(f"\n**{qa.get('responder', 'David')}:** {qa.get('response', '').strip()}\n")

    # Run the re-analysis via LLM
    original = path.read_text(encoding="utf-8")
    task = _srv()._extract_task_from_report(original)
    qa_text = "\n".join(
        f"Q: {qa.get('question', '')}\nA ({qa.get('responder', '')}): {qa.get('response', '')}" for qa in qa_pairs
    )
    system = (
        "You verify the correctness of a task analysis after new clarifications surfaced in a "
        "live meeting. Produce an 'Updated Analysis' paragraph (≤120 words) that integrates the "
        "Q&A into the original finding. End with a single-line verdict: "
        "'VERDICT: CORRECT — proceed' OR 'VERDICT: NEEDS REVISION — <what to change>'."
    )
    user = (
        f"Original task: {task}\n\n"
        f"Original report:\n{original[:4000]}\n\n"
        f"New Q&A surfaced in meeting:\n{qa_text}\n\n"
        "Write the Updated Analysis paragraph + verdict line."
    )
    updated = await _srv()._call_openrouter("google/gemini-2.5-flash", system, user) or "(re-analysis unavailable)"
    qa_block.append(f"\n### 🔎 Updated Analysis\n\n{updated.strip()}\n")

    # Append + save
    try:
        path.write_text(original + "".join(qa_block), encoding="utf-8")
    except Exception as e:
        return JSONResponse({"error": f"write failed: {e}"}, status_code=500)

    # Invalidate any cached meeting MP3 so next playback regenerates from updated .md
    for d in (MEETINGS_DIR, MEETINGS_SAVED):
        for f in d.glob("*.mp3"):
            stem = f.stem.split("_", 1)[-1]
            if stem in path.stem:
                try:
                    f.unlink()
                except Exception:
                    pass

    result = {
        "ok": True,
        "updated": True,
        "verdict_line": updated.strip().splitlines()[-1] if updated else "",
        "qa_count": len(qa_pairs),
    }
    await _srv()._dispatch_webhook(
        "meeting.finalized",
        {
            "name": name,
            "verdict_line": result["verdict_line"],
            "qa_count": result["qa_count"],
            "tenant_id": _tenant_id(request),
        },
    )
    return JSONResponse(result)
