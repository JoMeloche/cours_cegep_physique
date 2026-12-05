"""/api/simulations: interactive HTML pages and manim videos (simulations.py)."""
from __future__ import annotations

import re
import secrets
import tempfile
from collections import OrderedDict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import Response

from . import correction as CR, simulations as SM

router = APIRouter(prefix="/api/simulations")

# Previews are served from their own URL with their own policy: inline scripts allowed, nothing else, and a
# sandbox (opaque origin) so a page written by an AI cannot reach the app, its cookies or the network.
PREVIEW_CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; "
               "font-src data:; media-src data: blob:; sandbox allow-scripts")
_previews: OrderedDict[str, str] = OrderedDict()
MAX_PREVIEWS = 64


def _api():
    from . import api   # late: api includes this router
    return api


def _store() -> SM.SimStore:
    return SM.SimStore(_api().lib().root)


def _cfg() -> dict[str, Any]:
    return _api().lib().config


def _course_title(course: str) -> str:
    info = ((_cfg().get("courses") or {}).get(course)) or {}
    return str(info.get("full_title") or info.get("title") or "").strip()


def _ai() -> dict[str, Any] | None:
    from . import latex as LX
    try:
        s = CR.settings(_cfg(), restricted=LX.RESTRICTED)
    except CR.CorrectionError:
        return None
    return s if s["enabled"] else None


def _custom_video_ok() -> bool:
    """A custom manim scene is Python written by someone: it runs only on the teacher's own computer."""
    api = _api()
    return api.desktop_mode() or not api.auth.enabled()


def _err(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


def _sim(p: dict[str, Any]) -> SM.Simulation:
    try:
        return SM.Simulation.from_dict(str(p.get("course") or ""), str(p.get("name") or "apercu"), p.get("meta") or {})
    except SM.SimError as exc:
        raise _err(exc) from exc


def _filename(sim: SM.Simulation, ext: str) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]+", "_", sim.name).strip("_") or "simulation"
    return f"{base}.{ext}"


def _attachment(data: bytes | str, name: str, media: str) -> Response:
    return Response(data if isinstance(data, bytes) else data.encode("utf-8"), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/info")
def info() -> dict[str, Any]:
    s = _ai()
    return {"templates": SM.template_list(), "manim": SM.find_manim(_cfg()) is not None,
            "custom_video": _custom_video_ok(), "local_ai": bool(s), "model": (s or {}).get("text_model", ""),
            "qualities": SM.QUALITIES}


@router.get("")
def list_sims(course: str | None = None) -> dict[str, Any]:
    items, errors = _store().all(course)
    return {"items": [s.summary() for s in items], "errors": errors}


@router.get("/{course}/{name}")
def get_sim(course: str, name: str) -> dict[str, Any]:
    try:
        return _store().get(course, name).full()
    except FileNotFoundError:
        raise HTTPException(404, "Simulation introuvable") from None
    except SM.SimError as exc:
        raise _err(exc) from exc


@router.put("")
def save_sim(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    sim = _sim(payload)
    st = _store()
    old = str(payload.get("original_id") or "")
    if st.path(sim.course, sim.name).exists() and old != sim.id and not payload.get("overwrite"):
        raise HTTPException(409, f"Une simulation {sim.id} existe déjà : choisissez un autre nom.")
    st.save(sim)
    if old and old != sim.id:
        c, _, n = old.partition("/")
        try:
            st.delete(c, n)
        except SM.SimError:
            pass
    return sim.full()


@router.delete("/{course}/{name}")
def delete_sim(course: str, name: str) -> dict[str, str]:
    try:
        if not _store().delete(course, name):
            raise HTTPException(404, "Simulation introuvable")
    except SM.SimError as exc:
        raise _err(exc) from exc
    return {"deleted": f"{course}/{name}"}


def _page(payload: dict[str, Any]) -> tuple[SM.Simulation, str]:
    sim = _sim(payload)
    cfg = _cfg()
    try:
        return sim, SM.render_html(sim, accent=str(payload.get("accent") or ""), school=str(cfg.get("school") or ""),
                                   course_title=_course_title(sim.course))
    except SM.SimError as exc:
        raise _err(exc) from exc


@router.post("/page")
def page(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """The HTML page of a simulation as it stands in the editor (not saved), and a URL to preview it."""
    html = _page(payload)[1]
    token = secrets.token_urlsafe(18)
    _previews[token] = html
    while len(_previews) > MAX_PREVIEWS:
        _previews.popitem(last=False)
    return {"html": html, "url": f"/api/simulations/preview/{token}/page.html"}


@router.get("/preview/{token}/page.html")
def preview(token: str) -> Response:
    html = _previews.get(token)
    if html is None:
        raise HTTPException(404, "Aperçu expiré")
    return Response(html, media_type="text/html; charset=utf-8",
                    headers={"Content-Security-Policy": PREVIEW_CSP, "Cache-Control": "no-store"})


@router.post("/download.html")
def download_html(payload: dict[str, Any] = Body(...)) -> Response:
    sim, html = _page(payload)
    return _attachment(html, _filename(sim, "html"), "text/html; charset=utf-8")


@router.post("/script")
def script(payload: dict[str, Any] = Body(...)) -> Response:
    sim = _sim(payload)
    try:
        code = SM.manim_script(sim)
    except SM.SimError as exc:
        raise _err(exc) from exc
    return _attachment(code, _filename(sim, "py"), "text/x-python; charset=utf-8")


@router.post("/video")
def video(payload: dict[str, Any] = Body(...)) -> Response:
    sim = _sim(payload)
    if sim.template == SM.CUSTOM and not _custom_video_ok():
        raise HTTPException(403, "Sur le serveur, seules les simulations faites d'un modèle deviennent des vidéos. "
                                 "Téléchargez le script .py pour la produire sur votre ordinateur.")
    with tempfile.TemporaryDirectory(prefix="coursegen-manim-") as tmp:
        try:
            mp4 = SM.render_video(sim, Path(tmp), cfg=_cfg(), quality=str(payload.get("quality") or "l"))
        except SM.SimError as exc:
            raise _err(exc) from exc
        data = mp4.read_bytes()
    return _attachment(data, _filename(sim, "mp4"), "video/mp4")


@router.post("/ai/prompt")
def ai_prompt(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    try:
        return {"prompt": _prompt(payload)}
    except SM.SimError as exc:
        raise _err(exc) from exc


def _prompt(p: dict[str, Any]) -> str:
    return SM.ai_prompt(str(p.get("kind") or "html"), str(p.get("request") or ""),
                        course_title=_course_title(str(p.get("course") or "")), accent=str(p.get("accent") or ""),
                        current=str(p.get("current") or ""))


@router.post("/ai/local")
def ai_local(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """Ask the local AI (Ollama, Paramètres › Correction assistée) to write the page or the scene."""
    s = _ai()
    if not s:
        raise HTTPException(409, "Aucune IA locale : entrez l'adresse du serveur Ollama dans Paramètres, "
                                 "ou utilisez « Avec une autre IA ».")
    kind = str(payload.get("kind") or "html")
    try:
        reply = CR.Ollama(s["url"], s.get("timeout_s", 600)).chat(s["text_model"], _prompt(payload), num_ctx=32768)
        return {"code": SM.extract_code(str(reply), kind)}
    except (SM.SimError, CR.OllamaError) as exc:
        raise _err(exc) from exc


@router.post("/ai/parse")
def ai_parse(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """Read the code out of an AI's answer (pasted)."""
    try:
        return {"code": SM.extract_code(str(payload.get("reply") or ""), str(payload.get("kind") or "html"))}
    except SM.SimError as exc:
        raise _err(exc) from exc
