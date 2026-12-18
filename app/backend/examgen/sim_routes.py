"""/api/simulations: generate, preview, store and export simulations (simulations.py).

    GET    /api/simulations/info                         starter models, manim and local AI available?
    GET    /api/simulations/{course}                     the course's simulations
    POST   /api/simulations/{course}/generate            new simulation: AI (prompt and/or bank question), pasted answer, or starter
    GET    /api/simulations/{course}/{slug}              sim.yaml, sim.html, scene.py, videos and their render status
    POST   /api/simulations/{course}/{slug}/render       save edited code; render the video (draft 480p or hd 1080p)
    POST   /api/simulations/{course}/{slug}/repair       send a JS error or a manim traceback to the AI for a fix
    POST   /api/simulations/{course}/{slug}/revise       new instructions: the AI changes the current code (« Modifier avec l'IA »)
    POST   /api/simulations/{course}/{slug}/revise-prompt   the same request, as a prompt to paste into another AI
    POST   /api/simulations/{course}/{slug}/restore/{v}  go back to an earlier version (history/, kept before each change)
    DELETE /api/simulations/{course}/{slug}              move to the trash (<library>/.corbeille/, restorable)
    GET    /api/simulations/{course}/{slug}/page         the page for the preview iframe (sandboxed, reports its errors)
    GET    /api/simulations/{course}/{slug}/video/{q}    preview.mp4 / final.mp4
    GET    /api/simulations/{course}/{slug}/download/{what}   sim.html (self-contained), scene.py or the video
    GET    /api/public/sim/{owner}/{course}/{token}/{slug}[/video]   student link, signed like the slides' PDFs
"""
from __future__ import annotations

import datetime as dt

import os
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse, Response

from . import auth, correction as CR, simulations as SM, slides as SL

router = APIRouter(prefix="/api/simulations")
public_router = APIRouter(prefix="/api/public/sim")


def _api():
    from . import api   # late: api includes this router
    return api


def _root() -> Path:
    return _api().own_lib().root


def _store() -> SM.SimStore:
    return SM.SimStore(_root())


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


def _ask():
    s = _ai()
    if not s:
        return None
    client = CR.Ollama(s["url"], s.get("timeout_s", 600))

    def ask(prompt: str) -> str:
        try:
            return str(client.chat(s["text_model"], prompt, num_ctx=32768))
        except CR.OllamaError as exc:
            raise SM.SimError(f"IA locale : {exc}") from exc
    return ask


def _err(exc: Exception, code: int = 422) -> HTTPException:
    return HTTPException(code, str(exc))


def _get(course: str, slug: str) -> SM.Simulation:
    try:
        return _store().get(course, slug)
    except FileNotFoundError:
        raise HTTPException(404, "Simulation introuvable") from None
    except (SM.SimError, ValueError) as exc:
        raise _err(exc) from exc


def _public_links(sim: SM.Simulation, request: Request | None, expires: dt.date | None = None) -> dict[str, str | None]:
    """The signed student links; they stop working after `expires` (the échéancier's last date, see api.link_expiry)."""
    api = _api()
    base = api._base_url(request, public=True)
    if not base:
        return {"page": None, "video": None}
    owner = api._owner_id()
    token = SL.public_token(auth.base_root(), owner, sim.course, f"sim:{sim.slug}",
                            expires or api.course_link_expiry(sim.course, sim.slug))
    url = f"{base}/api/public/sim/{owner}/{sim.course}/{token}/{sim.slug}"
    st = _store()
    has_page = bool(st.read(sim.course, sim.slug, "sim.html").strip())
    return {"page": url if has_page else None, "video": f"{url}/video" if st.best_video(sim.course, sim.slug) else None}


def _full(sim: SM.Simulation, request: Request | None = None) -> dict[str, Any]:
    st, root = _store(), _root()
    videos = {}
    for q, (_, name, label) in SM.QUALITIES.items():
        p = st.video(sim.course, sim.slug, q)
        videos[q] = {"label": label, "exists": p.is_file(), "mtime": int(p.stat().st_mtime) if p.is_file() else 0,
                     **SM.QUEUE.status(root, sim.course, sim.slug, q)}
    return {"id": sim.id, "course": sim.course, "slug": sim.slug, "meta": sim.to_dict(),
            "status": sim.status, "errors": sim.errors, "html": st.read(sim.course, sim.slug, "sim.html"), "scene": st.read(sim.course, sim.slug, "scene.py"),
            "videos": videos, "public": _public_links(sim, request), "history": st.history(sim.course, sim.slug),
            "revisions": _revisions(sim)}


def _revisions(sim: SM.Simulation) -> list[dict[str, str]]:
    """The instructions the teacher gave the AI after the first version (sim.yaml: revisions)."""
    raw = sim.extra.get("revisions")
    return [{"at": str(r.get("at") or ""), "instruction": str(r.get("instruction") or "")}
            for r in raw if isinstance(r, dict)] if isinstance(raw, list) else []


def _summary(sim: SM.Simulation) -> dict[str, Any]:
    st = _store()
    return {"id": sim.id, "slug": sim.slug, "title": sim.title, "mode": sim.mode, "status": sim.status,
            "created_at": sim.created_at, "template": sim.template, "source_question": sim.source_question,
            "has_video": st.best_video(sim.course, sim.slug) is not None}


@router.get("/info")
def info() -> dict[str, Any]:
    s = _ai()
    why = SM.manim_unavailable_reason(_cfg())
    return {"templates": SM.template_list(), "manim": not why, "manim_note": why, "local_ai": bool(s),
            "model": (s or {}).get("text_model", ""), "vendor": SM.vendor_file("jsxgraph/jsxgraphcore.js") is not None}


@router.post("/prompt")
def prompt(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """The prompt to paste into any AI (always offered, even with a local AI)."""
    try:
        mode, course = str(payload.get("mode") or "interactive"), str(payload.get("course") or "")
        question, _ = _question(str(payload.get("source_question") or ""))
        return {"prompt": SM.build_prompt(mode, str(payload.get("prompt") or ""), course_title=_course_title(course),
                                          question=question, accent=str(payload.get("accent") or ""))}
    except SM.SimError as exc:
        raise _err(exc) from exc


def _question(qid: str) -> tuple[str, list[dict[str, Any]]]:
    if not qid:
        return "", []
    from . import sharing
    try:
        L = _api().lib(include_shared=sharing.split_shared_id(qid) is not None)
        return SM.question_context(L.get(qid))
    except KeyError:
        raise SM.SimError(f"Question introuvable : {qid}") from None


@router.get("/{course}")
def list_sims(course: str) -> dict[str, Any]:
    try:
        items, errors = _store().all(course)
    except (SM.SimError, ValueError) as exc:
        raise _err(exc) from exc
    return {"items": [_summary(s) for s in sorted(items, key=lambda s: s.created_at, reverse=True)], "errors": errors}


@router.post("/{course}/generate")
def generate(course: str, request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """A new simulation, from a starter model, from the local AI, or from an answer pasted from another AI.
    The code is checked; the AI fixes its own errors (two retries). What it cannot fix is saved « à corriger »."""
    st = _store()
    mode = str(payload.get("mode") or "interactive")
    text = str(payload.get("prompt") or "").strip()
    template = str(payload.get("template") or "")
    qid = str(payload.get("source_question") or "")
    try:
        if mode not in SM.MODES:
            raise SM.SimError(f"Mode inconnu : {mode!r}")
        question, q_params = _question(qid)
        title = str(payload.get("title") or "").strip()
        if template:
            if template not in SM.BY_KEY:
                raise SM.SimError(f"Modèle inconnu : {template!r}")
            title = title or SM.BY_KEY[template]["title"]
        title = title or (text.split("\n")[0][:70] if text else "") or (question.split("«")[1].split("»")[0].strip()
                                                                         if "«" in question else "Simulation")
        sim = SM.Simulation(course=course, slug=st.new_slug(course, title), title=title, mode=mode, prompt=text,
                            source_question=qid, template=template)
        if template:
            sim.parameters = SM.template_params(template)
            st.save(sim, html=SM.template_html(template, title, accent=str(payload.get("accent") or "")),
                    scene=SM.template_scene(template, title))
            if mode == "manim" and SM.manim_available(_cfg()):
                SM.QUEUE.submit(_root(), course, sim.slug, "draft", st.read(course, sim.slug, "scene.py"), _cfg())
            return _full(sim, request)
        reply = payload.get("reply")
        ask = _ask()
        if reply is None and ask is None:
            raise HTTPException(409, "Aucune IA locale : entrez l'adresse du serveur Ollama dans Paramètres, ou copiez "
                                     "le prompt dans une autre IA et collez sa réponse.")
        full_prompt = SM.build_prompt(mode, text, course_title=_course_title(course), question=question,
                                      accent=str(payload.get("accent") or ""))
        st.dir(course, sim.slug).mkdir(parents=True, exist_ok=True)
        out = SM.generate(ask, mode, full_prompt, cfg=_cfg(), preview=st.video(course, sim.slug, "draft"),
                          first_reply=str(reply) if reply is not None else None)
    except SM.SimError as exc:
        raise _err(exc) from exc
    sim.parameters = out.parameters or q_params
    sim.status, sim.errors = ("a_corriger", out.errors) if out.errors else ("ok", [])
    st.save(sim, **({"html": out.code} if mode == "interactive" else {"scene": out.code}))
    res = _full(sim, request)
    res["attempts"], res["fixed"] = out.attempts, out.fixed
    return res


@router.get("/{course}/{slug}")
def get_sim(course: str, slug: str, request: Request) -> dict[str, Any]:
    return _full(_get(course, slug), request)


@router.post("/{course}/{slug}/render")
def render(course: str, slug: str, request: Request, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """Save what the teacher edited (title, parameters, sim.html, scene.py) and test it: the page is checked, the
    scene is checked and queued for a render (« draft » 480p, or « hd » 1080p for the final export)."""
    sim, st = _get(course, slug), _store()
    if payload.get("title"):
        sim.title = str(payload["title"]).strip()
    if "parameters" in payload:
        try:
            sim.parameters = SM.clean_params(payload.get("parameters"))
        except SM.SimError as exc:
            raise _err(exc) from exc
    if payload.get("mode") in SM.MODES:
        sim.mode = payload["mode"]
    html = payload.get("html")
    scene = payload.get("scene")
    errors: list[str] = []
    if html is not None:
        html, errs = SM.validate_html(str(html))
        errors += errs
    if scene is not None:
        scene = str(scene)
        errors += SM.validate_scene(scene) if scene.strip() else []
    try:
        st.save(sim, html=html, scene=scene)
    except SM.SimError as exc:
        raise _err(exc) from exc
    quality = str(payload.get("quality") or "")
    if quality:
        if quality not in SM.QUALITIES:
            raise HTTPException(422, f"Qualité inconnue : {quality}")
        code = st.read(course, slug, "scene.py")
        scene_errors = SM.validate_scene(code)
        if scene_errors:
            errors += [e for e in scene_errors if e not in errors]
        elif why := SM.manim_unavailable_reason(_cfg()):
            raise HTTPException(409, why)
        else:
            SM.QUEUE.submit(_root(), course, slug, quality, code, _cfg())
    sim.status, sim.errors = ("a_corriger", errors) if errors else ("ok", [])
    st.save(sim)
    return _full(sim, request)


@router.post("/{course}/{slug}/repair")
def repair(course: str, slug: str, request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Send the error (from the preview, or manim's traceback) to the local AI, which fixes the code."""
    sim, st = _get(course, slug), _store()
    ask = _ask()
    if ask is None:
        raise HTTPException(409, "Aucune IA locale : corrigez le code à la main, ou copiez l'erreur dans une autre IA.")
    target = str(payload.get("target") or ("html" if sim.mode == "interactive" else "scene"))
    mode = "interactive" if target == "html" else "manim"
    name = "sim.html" if mode == "interactive" else "scene.py"
    code = st.read(course, slug, name)
    error = str(payload.get("error") or "").strip()
    if not error and mode == "manim":
        error = SM.QUEUE.status(_root(), course, slug, "draft").get("error") or "\n".join(sim.errors)
    if not code.strip() or not error:
        raise HTTPException(422, "Rien à corriger : pas de code ou pas d'erreur.")
    try:
        out = SM.generate(ask, mode, "", cfg=_cfg(), preview=st.video(course, slug, "draft"),
                          first_reply=ask(SM.repair_prompt(mode, code, error)))
    except SM.SimError as exc:
        raise _err(exc) from exc
    st.snapshot(sim, "Avant la correction par l'IA")
    sim.status, sim.errors = ("a_corriger", out.errors) if out.errors else ("ok", [])
    st.save(sim, **({"html": out.code} if mode == "interactive" else {"scene": out.code}))
    res = _full(sim, request)
    res["attempts"] = out.attempts
    return res


def _revise_target(sim: SM.Simulation, payload: dict[str, Any]) -> tuple[str, str]:
    target = str(payload.get("target") or ("html" if sim.mode == "interactive" else "scene"))
    if target not in ("html", "scene"):
        raise HTTPException(422, f"Cible inconnue : {target}")
    return ("interactive", "sim.html") if target == "html" else ("manim", "scene.py")


def _revise_text(sim: SM.Simulation, payload: dict[str, Any]) -> tuple[str, str, str]:
    mode, name = _revise_target(sim, payload)
    code = _store().read(sim.course, sim.slug, name)
    prompt = SM.revise_prompt(mode, code, str(payload.get("instruction") or ""), parameters=sim.parameters,
                              history=[r["instruction"] for r in _revisions(sim)],
                              accent=str(payload.get("accent") or ""))
    return mode, name, prompt


@router.post("/{course}/{slug}/revise-prompt")
def revise_prompt(course: str, slug: str, payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """« Modifier avec l'IA » for another AI: the prompt to paste there (its answer comes back to /revise as `reply`)."""
    sim = _get(course, slug)
    try:
        return {"prompt": _revise_text(sim, payload)[2]}
    except SM.SimError as exc:
        raise _err(exc) from exc


@router.post("/{course}/{slug}/revise")
def revise(course: str, slug: str, request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """New instructions from the teacher (« rends le camion plus gros », « ajoute la friction ») : the AI changes the
    current code instead of starting over, the result is checked (and fixed by the AI, as for a new simulation), and
    the version before is kept in the history to go back. `reply` is an answer pasted from another AI."""
    sim, st = _get(course, slug), _store()
    instruction = str(payload.get("instruction") or "").strip()
    reply = payload.get("reply")
    ask = _ask()
    if reply is None and ask is None:
        raise HTTPException(409, "Aucune IA locale : copiez le prompt dans une autre IA et collez sa réponse.")
    try:
        mode, _, prompt = _revise_text(sim, payload)
        out = SM.generate(ask, mode, prompt, cfg=_cfg(), preview=st.video(course, slug, "draft"),
                          first_reply=str(reply) if reply is not None else None)
    except SM.SimError as exc:
        raise _err(exc) from exc
    st.snapshot(sim, f"Avant : « {instruction[:200]} »")
    if out.parameters:
        sim.parameters = out.parameters
    revisions = _revisions(sim) + [{"at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
                                    .replace("+00:00", "Z"), "instruction": instruction[:1000]}]
    sim.extra["revisions"] = revisions[-20:]
    sim.status, sim.errors = ("a_corriger", out.errors) if out.errors else ("ok", [])
    st.save(sim, **({"html": out.code} if mode == "interactive" else {"scene": out.code}))
    res = _full(sim, request)
    res["attempts"], res["fixed"] = out.attempts, out.fixed
    return res


@router.post("/{course}/{slug}/restore/{version}")
def restore(course: str, slug: str, version: str, request: Request) -> dict[str, Any]:
    """Go back to an earlier version. The current one goes to the history first: a restore can be undone too."""
    sim, st = _get(course, slug), _store()
    try:
        old = st.version(course, slug, version)
    except FileNotFoundError:
        raise HTTPException(404, "Version introuvable") from None
    except (SM.SimError, ValueError) as exc:
        raise _err(exc) from exc
    st.snapshot(sim, "Avant le retour à une version précédente")
    html, scene = str(old.get("html") or ""), str(old.get("scene") or "")
    try:
        sim.parameters = SM.clean_params(old.get("parameters"))
    except SM.SimError:
        pass
    errors: list[str] = []
    if html.strip():
        html, errs = SM.validate_html(html)
        errors += errs
    if scene.strip():
        errors += SM.validate_scene(scene)
    sim.status, sim.errors = ("a_corriger", errors) if errors else ("ok", [])
    try:
        st.save(sim, html=html, scene=scene)
    except SM.SimError as exc:
        raise _err(exc) from exc
    if scene.strip() and sim.mode == "manim" and not errors and SM.manim_available(_cfg()):
        SM.QUEUE.submit(_root(), course, slug, "draft", scene, _cfg())
    return _full(sim, request)


@router.delete("/{course}/{slug}")
def delete(course: str, slug: str) -> dict[str, Any]:
    sim = _get(course, slug)
    tid = _api().trash_item("simulation", f"Simulation : {course} · {sim.title or slug}", [("root", _store().dir(course, slug))])
    return {"deleted": f"{course}/{slug}", "trash_id": tid}


def _page_response(html: str, *, report_errors: bool, download: str = "") -> Response:
    headers = {"Content-Security-Policy": SM.PAGE_CSP, "Cache-Control": "no-store"}
    if download:
        headers = {"Content-Disposition": f'attachment; filename="{download}"'}
    return Response(SM.serve_page(html, report_errors=report_errors), media_type="text/html; charset=utf-8",
                    headers=headers)


@router.get("/{course}/{slug}/page")
def page(course: str, slug: str) -> Response:
    sim = _get(course, slug)
    html = _store().read(course, slug, "sim.html")
    if not html.strip():
        raise HTTPException(404, "Cette simulation n'a pas de page interactive")
    return _page_response(html, report_errors=True)


@router.get("/{course}/{slug}/video/{quality}")
def video(course: str, slug: str, quality: str):
    _get(course, slug)
    if quality not in SM.QUALITIES:
        raise HTTPException(404)
    p = _store().video(course, slug, quality)
    if not p.is_file():
        raise HTTPException(404, "Vidéo pas encore rendue")
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "no-store"})


@router.get("/{course}/{slug}/download/{what}")
def download(course: str, slug: str, what: str):
    sim, st = _get(course, slug), _store()
    if what == "html":
        html = st.read(course, slug, "sim.html")
        if not html.strip():
            raise HTTPException(404, "Pas de page interactive")
        return _page_response(html, report_errors=False, download=f"{slug}.html")
    if what == "scene":
        code = st.read(course, slug, "scene.py")
        if not code.strip():
            raise HTTPException(404, "Pas de scène manim")
        return Response(code, media_type="text/x-python; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{slug}.py"'})
    if what == "video":
        p = st.best_video(course, slug)
        if p is None:
            raise HTTPException(404, "Pas de vidéo")
        return FileResponse(p, media_type="video/mp4", filename=f"{slug}.mp4")
    raise HTTPException(404)


# ---------------------------------------------------------------------------------------------- students

def _public_root(owner: int) -> Path:
    if owner:
        if not auth.enabled():
            raise HTTPException(404)
        user = auth.store().user_by_id(owner)
        if user is None or user.status != "approved":
            raise HTTPException(404)
        return auth.library_root(user)
    if auth.enabled():
        raise HTTPException(404)
    from .library import Library
    return Path(os.environ.get("EXAM_APP_HOME") or Library().root).expanduser()


def _public_sim(owner: int, course: str, token: str, slug: str) -> SM.SimStore:
    try:
        SM.check_slug(slug)
        from .planner import check_code
        check_code(course, "Cours")
    except (SM.SimError, ValueError):
        raise HTTPException(404) from None
    if not SL.check_token(auth.base_root(), owner, course, f"sim:{slug}", token):
        raise HTTPException(404)
    st = SM.SimStore(_public_root(owner))
    if not st.exists(course, slug):
        raise HTTPException(404)
    return st


@public_router.get("/{owner}/{course}/{token}/{slug}")
def public_page(owner: int, course: str, token: str, slug: str) -> Response:
    """The interactive page, for students: no account, a link signed by the server, a strict CSP."""
    st = _public_sim(owner, course, token, slug)
    html = st.read(course, slug, "sim.html")
    if not html.strip():
        p = st.best_video(course, slug)
        if p is None:
            raise HTTPException(404)
        return FileResponse(p, media_type="video/mp4")
    resp = _page_response(html, report_errors=False)
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


@public_router.get("/{owner}/{course}/{token}/{slug}/video")
def public_video(owner: int, course: str, token: str, slug: str):
    st = _public_sim(owner, course, token, slug)
    p = st.best_video(course, slug)
    if p is None:
        raise HTTPException(404)
    return FileResponse(p, media_type="video/mp4", headers={"Cache-Control": "public, max-age=300"})
