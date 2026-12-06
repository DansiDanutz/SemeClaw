"""Dead-letter-queue admin routes (server.py breakup slice 11).

- GET  /api/admin/dlq               every registered DLQ with existence, bytes and line count
- GET  /api/admin/dlq/{name}        peek at the head and/or tail of one DLQ
- POST /api/admin/dlq/{name}/drain  move a DLQ file aside after it has been handled

`_DLQ_REGISTRY` stays in server.py (war_room/v1 imports it from there, and tests
reload server to re-read the DLQ paths from the environment), so it is read
lazily through `_srv()`. Bearer auth for /api/admin/* is applied by server.py's
middleware, as before.
"""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(tags=["admin"])


def _srv():
    from war_room.dashboard import server

    return server


@router.get("/api/admin/dlq")
async def api_admin_dlq_list():
    """List every DLQ known to the app with existence and size (bytes + line count)."""
    from pathlib import Path as _P

    out = {}
    for name, p in _srv()._DLQ_REGISTRY.items():
        pp = _P(p)
        entry: dict = {"path": p, "exists": pp.exists()}
        if pp.exists():
            try:
                entry["bytes"] = pp.stat().st_size
                with pp.open("r", encoding="utf-8") as f:
                    entry["lines"] = sum(1 for line in f if line.strip())
            except Exception as exc:
                entry["error"] = str(exc)[:120]
        out[name] = entry
    return JSONResponse({"dlqs": out})


@router.get("/api/admin/dlq/{name}")
async def api_admin_dlq_peek(name: str, head: int = 20, tail: int = 0):
    """Return up to `head` lines from the top and/or `tail` from the bottom."""
    import json as _j
    from pathlib import Path as _P

    if name not in _srv()._DLQ_REGISTRY:
        return JSONResponse({"error": f"unknown dlq {name!r}"}, status_code=404)
    p = _P(_srv()._DLQ_REGISTRY[name])
    if not p.exists():
        return JSONResponse({"name": name, "lines": [], "total": 0})
    head = max(0, min(int(head), 500))
    tail = max(0, min(int(tail), 500))
    top: list = []
    bot: list = []
    total = 0
    with p.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            total += 1
            if len(top) < head:
                try:
                    top.append(_j.loads(line))
                except Exception:
                    top.append({"_raw": line.strip()})
            if tail:
                if len(bot) >= tail:
                    bot.pop(0)
                try:
                    bot.append(_j.loads(line))
                except Exception:
                    bot.append({"_raw": line.strip()})
    return JSONResponse({"name": name, "total": total, "head": top, "tail": bot})


@router.post("/api/admin/dlq/{name}/drain")
async def api_admin_dlq_drain(name: str, keep_file: bool = False):
    """Move the DLQ file aside (renamed with .drained-<ts> suffix).

    Does NOT attempt to re-run entries — that requires human judgement or a
    purpose-built replayer per DLQ kind. This endpoint just lets ops clear
    the backlog once it has been inspected and replayed manually.
    """
    from datetime import datetime, timezone
    from pathlib import Path as _P

    if name not in _srv()._DLQ_REGISTRY:
        return JSONResponse({"error": f"unknown dlq {name!r}"}, status_code=404)
    p = _P(_srv()._DLQ_REGISTRY[name])
    if not p.exists():
        return JSONResponse({"name": name, "drained": 0, "archived_to": None})
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    archive = p.with_suffix(p.suffix + f".drained-{ts}")
    try:
        p.rename(archive)
        return JSONResponse({"name": name, "archived_to": str(archive)})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)
