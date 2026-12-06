"""The isolated service of the web server (docker-compose service « isolation »), see sandbox.py.

It runs what a teacher or an AI controls and could abuse: manim scenes (Python code) and LibreOffice conversions of
uploaded documents. Its container has no network access (an internal Docker network that only the app reaches), no
volume (none of the teachers' data, accounts or keys), a read-only file system, no capabilities and limits on memory,
CPU and processes. The app sends the work and gets the result back:

    POST /render                 {"code": "...", "quality": "draft" | "hd", "timeout": 45}   -> video/mp4
    POST /convert?ext=.pptx&to=pdf   the document's bytes                                     -> the PDF (or text)
    GET  /health

Errors: 422 {"detail": "..."}, shown to the teacher.

Run:  uvicorn examgen.sandbox_worker:app --host 0.0.0.0 --port 8770
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from . import simulations as SM
from . import slides as SL

app = FastAPI(title="CourseGen isolation", docs_url=None, redoc_url=None, openapi_url=None)

CONVERT_EXTS = SL.PRESENTATION_EXTS | {".doc", ".odt", ".docx", ".rtf"}
CONVERT_TO = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8"}


@app.get("/health")
def health() -> dict[str, Any]:
    return {"manim": SM.find_manim() is not None, "libreoffice": SL.find_converter() is not None}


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


@app.post("/convert")
async def convert(request: Request, ext: str, to: str = "pdf") -> Response:
    ext = ext.lower()
    if ext not in CONVERT_EXTS or to not in CONVERT_TO:
        raise HTTPException(422, "Format non pris en charge")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > SL.MAX_BYTES:
            raise HTTPException(413, "Fichier trop volumineux (100 Mo au maximum)")
    if not data:
        raise HTTPException(422, "Fichier vide")
    with tempfile.TemporaryDirectory(prefix="coursegen-convert-") as tmp:
        src = Path(tmp) / ("in" + ext)
        src.write_bytes(bytes(data))
        try:
            out = await run_in_threadpool(SL.convert_locally, src, Path(tmp) / f"out.{to}", to=to)
        except SL.SlidesError as exc:
            raise HTTPException(422, str(exc)) from None
        return Response(out.read_bytes(), media_type=CONVERT_TO[to])
