"""Agent skill registry (server.py breakup slice 15).

- GET /api/agents/skills             every agent skill card (summary)
- GET /api/agents/skills/{skill_id}  one full skill card, including its markdown body
- GET /api/meeting/agents?name=      skill cards for the agents in one meeting report

The skill loaders (`_load_skill`, `_all_skills`, `_skill_for_speaker`,
`_SKILLS_DIR`) stay in server.py, where routes/meeting_live.py also uses them,
and are reached lazily through `_srv()`.
"""

import re

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(tags=["skills"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/api/agents/skills")
async def api_agents_skills():
    """List all War Room agent skill cards.

    Returns each agent's id, name, role, triggers, interaction graph, and
    human interaction protocol — so humans and external systems can discover
    who knows what before or during a meeting.
    """
    skills = _srv()._all_skills()
    return JSONResponse(
        {
            "count": len(skills),
            "skills_dir": str(_srv()._SKILLS_DIR),
            "agents": [
                {
                    "id": s["id"],
                    "name": s["name"],
                    "speaker": s["speaker"],
                    "role": s["role"],
                    "version": s["version"],
                    "triggers": s["triggers"],
                    "how_to_invoke": s["how_to_invoke"],
                    "interacts_with": s["interacts_with"],
                    "human_interaction": s["human_interaction"],
                    "paperclip_agent": s["paperclip_agent"],
                    "source": s["source"],
                }
                for s in skills
            ],
        }
    )


@router.get("/api/agents/skills/{skill_id}")
async def api_agents_skill_detail(skill_id: str):
    """Full skill card for a specific agent (includes the full markdown body).

    Use this to understand exactly what an agent knows, how to talk to it,
    and how it hands off to other agents.
    """
    skill = _srv()._load_skill(skill_id)
    if skill is None:
        return JSONResponse({"error": f"skill '{skill_id}' not found"}, status_code=404)
    return JSONResponse(skill)


@router.get("/api/meeting/agents")
async def api_meeting_agents(name: str = ""):
    """Return skill cards for every agent present in a specific meeting.

    Given a meeting report name, parses the script to find which speakers
    appear, then returns their full skill cards. Use this to know who is in
    the room and how to interact with each of them.
    """
    if not name:
        return JSONResponse({"error": "name required"}, status_code=400)

    # Load the report to extract speakers
    report_path = _srv()._find_report(name)
    if report_path is None:
        return JSONResponse({"error": "report not found"}, status_code=404)

    content = report_path.read_text(encoding="utf-8")

    # Extract ## headings to find which agents are in this meeting
    heading_re = re.compile(r"^##\s+(.+)$", re.MULTILINE)
    from war_room.dashboard.meeting_skill import _route_section

    speakers_seen: dict[str, bool] = {}
    for m in heading_re.finditer(content):
        speaker = _route_section(m.group(1))
        speakers_seen[speaker] = True

    # Always include David and Dan (orchestrator + boss)
    speakers_seen["David"] = True
    speakers_seen["Dan"] = True
    speakers_seen["Narrator"] = True

    agent_cards = []
    for speaker in speakers_seen:
        skill = _srv()._skill_for_speaker(speaker)
        if skill:
            agent_cards.append(
                {
                    "id": skill["id"],
                    "name": skill["name"],
                    "speaker": speaker,
                    "role": skill["role"],
                    "how_to_invoke": skill["how_to_invoke"],
                    "human_interaction": skill["human_interaction"],
                    "triggers": skill["triggers"],
                    "interacts_with": skill["interacts_with"],
                }
            )
        else:
            # Speaker present but no skill card — return minimal entry
            agent_cards.append(
                {
                    "id": speaker.lower().replace(" ", "_"),
                    "name": speaker,
                    "speaker": speaker,
                    "role": "Specialist",
                    "how_to_invoke": f"Ask {speaker} directly about their domain.",
                    "human_interaction": "",
                    "triggers": [],
                    "interacts_with": [],
                }
            )

    return JSONResponse(
        {
            "meeting": name,
            "agent_count": len(agent_cards),
            "agents": agent_cards,
            "human_guide": (
                "To interact with any agent mid-meeting: POST /api/meeting/inject with "
                "your message and the agent's id (or leave agent_id blank for auto-routing). "
                "The meeting will recalibrate remaining segments based on your input."
            ),
        }
    )
