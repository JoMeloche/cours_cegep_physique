"""The isolated manim render service for the web server (docker-compose service « manim »).

A manim scene is Python written by an AI or a teacher. The AST check in simulations.py catches mistakes, not a
determined author, so on a server shared by several teachers the scene runs here: a container with no network access
(an internal Docker network that only the app can reach), no volume (none of the teachers' data, accounts or keys),
a read-only file system, no capabilities and limits on memory, CPU and processes. The app sends the code and gets
the MP4 back:

    POST /render   {"code": "...", "quality": "draft" | "hd", "timeout": 45}   -> video/mp4, or 422 {"detail"}
    GET  /health

Run:  uvicorn examgen.manim_worker:app --host 0.0.0.0 --port 8770
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import Response

from . import simulations as SM

app = FastAPI(title="CourseGen manim", docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health() -> dict[str, Any]:
    return {"manim": SM.find_manim() is not None}


@app.post("/render")
def render(payload: dict[str, Any] = Body(...)) -> Response:
    code = payload.get("code")
    quality = str(payload.get("quality") or "draft")
    if not isinstance(code, str) or len(code) > SM.MAX_CODE:
        raise HTTPException(422, "Scène invalide")
    if quality not in SM.QUALITIES:
        raise HTTPException(422, f"Qualité inconnue : {quality!r}")
    limit = SM.VALIDATE_TIMEOUT if quality == "draft" else SM.HD_TIMEOUT
    try:
        timeout = max(5, min(int(payload.get("timeout") or limit), limit))
    except (TypeError, ValueError):
        timeout = limit
    with tempfile.TemporaryDirectory(prefix="coursegen-out-") as tmp:
        out = Path(tmp) / "sim.mp4"
        try:
            SM.render_locally(code, out, quality=quality, timeout=timeout)
        except SM.SimError as exc:
            raise HTTPException(422, str(exc)) from None
        return Response(out.read_bytes(), media_type="video/mp4")
