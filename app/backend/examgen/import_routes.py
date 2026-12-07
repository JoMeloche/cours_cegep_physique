"""/api/import: turn a teacher's own documents into questions, a lab, an échéancier or a plan de cours (doc_import.py).

The local AI route needs the Ollama server of Paramètres › Correction assistée; the prompt route always works."""
from __future__ import annotations

import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from . import correction as CR, doc_import as DI, import_tikz as TZ, labs as LB, latex as LX, plan_cours as PC, planner as PL
from .generate import preview_question
from .library import Library
from .model import Question
from .values import DrawError

router = APIRouter(prefix="/api/import")
MAX_FILE = 25 * 1024 * 1024
MAX_COMPILED = 60   # questions compiled for the preview of one import


def _api():
    from . import api   # late: api includes this router
    return api


def _ai() -> dict[str, Any] | None:
    """The Ollama settings when a local AI is set, else None."""
    from . import latex as LX
    try:
        s = CR.settings(_api().lib().config, restricted=LX.RESTRICTED)
    except CR.CorrectionError:
        return None
    return s if s["enabled"] else None


def _err(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


def _topics(course: str) -> list[str]:
    return _api().lib().topics(course) if course else []


@router.get("/info")
def info() -> dict[str, Any]:
    s = _ai()
    return {"kinds": DI.KINDS, "extensions": sorted(DI.EXTENSIONS), "local_ai": bool(s),
            "model": (s or {}).get("text_model", "")}


@router.post("/prompt")
def prompt(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """The prompt to copy into any AI, with the document attached there (or its text, when given)."""
    try:
        kind, course = str(payload.get("kind") or ""), str(payload.get("course") or "")
        text = payload.get("text")
        return {"prompt": DI.build_prompt(kind, course=course, topics=_topics(course),
                                          text=str(text) if text else None, tikz=_var_opts(payload)["tikz"])}
    except DI.ImportError_ as exc:
        raise _err(exc) from exc


async def _read(file: UploadFile) -> tuple[str, bytes]:
    data = await file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise HTTPException(413, "Fichier trop gros (25 Mo au plus)")
    return file.filename or "document", data


@router.post("/extract")
async def extract(file: UploadFile = File(...)) -> dict[str, Any]:
    name, data = await _read(file)
    try:
        ex = await run_in_threadpool(DI.extract, name, data)
    except DI.ImportError_ as exc:
        raise _err(exc) from exc
    return {"name": name, "text": ex.text, "chars": len(ex.text), "images": len(ex.images), "skipped": ex.skipped}


@router.post("/local")
async def local(kind: str = Form(...), course: str = Form(""), text: str = Form(""), auto_variables: str = Form("true"),
                tikz: str = Form("true"), file: UploadFile | None = File(None)) -> dict[str, Any]:
    """Convert with the local AI: the document (or pasted text) goes to the Ollama server, the YAML comes back."""
    s = _ai()
    if not s:
        raise HTTPException(409, "Aucune IA locale : entrez l'adresse du serveur Ollama dans Paramètres, "
                                 "ou utilisez « Avec une autre IA ».")
    images = None
    try:
        if file is not None:
            name, data = await _read(file)
            ex = await run_in_threadpool(DI.extract, name, data)
            text, images = ex.text, ex.images
        if not text.strip():
            raise DI.ImportError_("Le document est vide.")
        opts = _var_opts({"auto_variables": auto_variables, "tikz": tikz})
        prompt = DI.build_prompt(kind, course=course, topics=_topics(course), text=text, tikz=opts["tikz"])
        reply = await run_in_threadpool(
            CR.Ollama(s["url"], s.get("timeout_s", 600)).chat, s["text_model"], prompt, num_ctx=32768)
        if kind == "questions" and opts["tikz"] and images:
            reply = await run_in_threadpool(_draw, s, str(reply), images)
        ctx = _context()
        return {"reply": str(reply),
                **await run_in_threadpool(_preview, kind, course, str(reply), "", "", images, ctx, True, opts)}
    except (DI.ImportError_, CR.OllamaError, PL.PlanError, LB.LabError, PC.CourseInfoError, ValueError) as exc:
        raise _err(exc) from exc


@router.post("/fix")
async def fix(request: Request) -> dict[str, Any]:
    """Ask the local AI to correct the questions that did not compile; the corrected answer is read again."""
    s = _ai()
    if not s:
        raise HTTPException(409, "Aucune IA locale : copiez plutôt la demande de correction dans votre IA.")
    payload, images = await _payload(request)
    kind, course = str(payload.get("kind") or ""), str(payload.get("course") or "")
    try:
        prompt = DI.build_fix_prompt(str(payload.get("reply") or ""), _failures(payload))
        reply = await run_in_threadpool(
            CR.Ollama(s["url"], s.get("timeout_s", 600)).chat, s["text_model"], prompt, num_ctx=32768)
        ctx = _context()
        opts = {**_var_opts(payload), "edits": None}   # a new answer: the earlier edits may not fit it
        return {"reply": str(reply),
                **await run_in_threadpool(_preview, kind, course, str(reply), "", "", images, ctx, True, opts)}
    except (DI.ImportError_, CR.OllamaError, ValueError) as exc:
        raise _err(exc) from exc


@router.post("/fix-prompt")
def fix_prompt(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """The same correction request, to copy into any AI."""
    try:
        return {"prompt": DI.build_fix_prompt(str(payload.get("reply") or ""), _failures(payload))}
    except DI.ImportError_ as exc:
        raise _err(exc) from exc


def _failures(payload: dict[str, Any]) -> list[dict[str, str]]:
    raw = payload.get("failures") or []
    if isinstance(raw, str):
        raw = json.loads(raw or "[]")
    return [{k: str(f.get(k) or "") for k in ("title", "error", "hint", "near")} for f in raw if isinstance(f, dict)]


async def _payload(request: Request) -> tuple[dict[str, Any], list[DI.DocImage] | None]:
    """The fields of a JSON body, or of a form with the document (whose images the questions use)."""
    if not request.headers.get("content-type", "").startswith("multipart/"):
        return await request.json(), None
    form = await request.form()
    payload: dict[str, Any] = {k: v for k, v in form.items() if isinstance(v, str)}
    for k in ("keep", "failures", "variables"):
        if payload.get(k):
            try:
                payload[k] = json.loads(payload[k])
            except ValueError:
                raise HTTPException(422, f"Champ {k} illisible") from None
    file = form.get("file")
    if file is None or isinstance(file, str):
        return payload, None
    name, data = await _read(file)   # type: ignore[arg-type]
    try:
        ex = await run_in_threadpool(DI.extract, name, data)
    except DI.ImportError_ as exc:
        raise _err(exc) from exc
    return payload, ex.images


def _context() -> dict[str, Any]:
    """What the preview needs from the request (the teacher's bank and preview folder), read before any thread."""
    api = _api()
    return {"lib": api.lib(), "previews": api._PREVIEWS / api._user_key(), "author": api._author()}


_LINE = re.compile(r"^l\.\d+\s?(.*)$", re.M)


def _compile_drafts(L: Library, drafts: list[dict[str, Any]], images: list[DI.DocImage] | None, base: Path) -> None:
    """Compile each question once, as it will print: a preview PDF, or the error in plain French."""
    by_name = {im.name: im for im in images or []}
    todo = [d for d in drafts if not d.get("error")][:MAX_COMPILED]

    def one(d: dict[str, Any]) -> None:
        p = d["payload"]
        try:
            q = Question.from_dict(d["id"], p["meta"], p["body"], solution_tex=p.get("solution_tex") or "")
            pid = uuid.uuid4().hex
            wd = base / pid
            (wd / "Figures").mkdir(parents=True, exist_ok=True)
            for f in q.figures:
                if f in by_name:
                    (wd / "Figures" / f).write_bytes(by_name[f].data)
            preview_question(L, q, seed=1, n=1, workdir=wd)
            d["preview"] = pid
        except LX.LatexError as exc:
            if d.get("with_images") and not d.get("tikz_failed"):   # the drawing may be the culprit: the images
                alt = d.pop("with_images")
                before = (p["body"], p["solution_tex"], list(p["meta"].get("figures") or []), d["tikz"],
                          list(d.get("problems") or []))
                p["body"], p["solution_tex"] = alt["body"], alt["solution_tex"]
                p["meta"]["figures"] = alt["figures"]
                if not alt["figures"]:
                    p["meta"].pop("figures", None)
                d["tikz_failed"], d["tikz"] = True, []
                d["tikz_error"] = re.sub(r"\s*\(question [^)]*\)\s*$", "", str(exc))
                if alt["missing"]:
                    d.setdefault("problems", []).append(f"{', '.join(alt['missing'])} du document introuvable.")
                one(d)
                if d.get("compile_error"):   # not the drawing's fault: the TikZ version and its error
                    p["body"], p["solution_tex"], figs, d["tikz"], d["problems"] = before
                    p["meta"].pop("figures", None)
                    if figs:
                        p["meta"]["figures"] = figs
                    for k in ("tikz_failed", "tikz_error", "compile_error", "hint", "near", "log"):
                        d.pop(k, None)
                else:
                    return
            msg = re.sub(r" ligne \d+", "", str(exc))
            msg = re.sub(r"\s*\(question [^)]*\)\s*$", "", msg)
            d["compile_error"] = msg
            d["hint"] = LX.explain(str(exc), exc.log_excerpt)
            near = _LINE.search(exc.log_excerpt or "")
            if near and near.group(1).strip():
                d["near"] = near.group(1).strip()[:120]
            d["log"] = exc.log_excerpt
        except DrawError as exc:
            d["compile_error"] = f"Valeurs des variables : {exc}"
        except Exception as exc:  # noqa: BLE001 - one bad question must not stop the others
            d["compile_error"] = str(exc) or exc.__class__.__name__

    if todo:
        with ThreadPoolExecutor(max_workers=min(4, len(todo))) as pool:
            list(pool.map(one, todo))


def _draw(s: dict[str, Any], reply: str, images: list[DI.DocImage]) -> str:
    """The local AI's text model cannot see the images: its vision model redraws in TikZ each one the questions use,
    added to the answer (`tikz:`). An image it cannot draw stays an image."""
    try:
        data = DI.parse_reply(reply)
    except DI.ImportError_:
        return reply
    model = s.get("vision_model")
    have = TZ.drawings(data)
    todo = [n for n in TZ.wanted(data) if n not in have][:TZ.MAX_DRAWN]
    by_n = {im.n: im for im in images if not im.name.endswith(".pdf")}
    if not model or not todo:
        return reply
    ai = CR.Ollama(s["url"], s.get("timeout_s", 600))
    drawn: dict[int, str] = {}
    for n in todo:
        if n not in by_n:
            continue
        try:
            code = TZ.clean(ai.chat(model, TZ.PROMPT, images=[by_n[n].data]))
        except CR.OllamaError:
            break   # the server or the model is not there: the images stay
        if code:
            drawn[n] = code
    return TZ.add_to_reply(reply, drawn)


def _flag(v: Any) -> bool:
    return str(v if v is not None else True).lower() not in {"false", "0", "non"}


def _var_opts(payload: dict[str, Any]) -> dict[str, Any]:
    """The options of a questions import: the document's values as variables and figures in TikZ (both on unless
    « false »), the teacher's edits to the variables and the questions that keep the document's images."""
    edits = payload.get("variables")
    if isinstance(edits, str):
        try:
            edits = json.loads(edits or "{}")
        except ValueError:
            raise HTTPException(422, "Champ variables illisible") from None
    keep = payload.get("images_for") or []
    if isinstance(keep, str):
        try:
            keep = json.loads(keep or "[]")
        except ValueError:
            keep = []
    return {"auto_vars": _flag(payload.get("auto_variables")), "tikz": _flag(payload.get("tikz")),
            "images_for": {int(i) for i in keep if str(i).isdigit()} if isinstance(keep, list) else set(),
            "edits": {str(k): v for k, v in edits.items() if isinstance(v, dict)} if isinstance(edits, dict) else None}


def _preview(kind: str, course: str, reply: str, name: str = "", calendar: str = "",
             images: list[DI.DocImage] | None = None, ctx: dict[str, Any] | None = None,
             compile_: bool = True, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    data = DI.parse_reply(reply)
    ctx = ctx or _context()
    L = ctx["lib"]
    if kind == "questions":
        if not course:
            raise DI.ImportError_("Choisissez le cours qui recevra les questions.")
        drafts = DI.question_drafts(L, course, data, images, **(opts or {}))
        lcfg = L.config.get("latex") or {}
        if compile_ and LX.find_engine(lcfg.get("engine", "pdflatex"), lcfg.get("path", "")):
            _compile_drafts(L, drafts, images, ctx["previews"])
        for d in drafts:
            d.pop("with_images", None)
        return {"questions": drafts, "images": len(images) if images is not None else None}
    if kind == "labo":
        return {"lab": DI.lab_draft(course, data)}
    if kind == "echeancier":
        plan = DI.plan_draft(course, name or "importe", calendar or "X", data)
        return {"plan": plan.to_dict(as_groups=True)}
    if kind == "plan_de_cours":
        info = DI.course_info_draft(course, data)
        return {"course_info": info.to_dict()}
    raise DI.ImportError_(f"Type d'import inconnu : {kind}")


@router.post("/parse")
async def parse(request: Request) -> dict[str, Any]:
    """Read an AI's answer (pasted) into drafts to review, each question compiled once. Nothing is saved.
    JSON, or a form with the document (`file`) so that its images go with the questions."""
    payload, images = await _payload(request)
    ctx = _context()
    try:
        return await run_in_threadpool(
            _preview, str(payload.get("kind") or ""), str(payload.get("course") or ""), str(payload.get("reply") or ""),
            str(payload.get("name") or ""), str(payload.get("calendar") or ""), images, ctx, True, _var_opts(payload))
    except (DI.ImportError_, PL.PlanError, LB.LabError, PC.CourseInfoError, ValueError) as exc:
        raise _err(exc) from exc


@router.post("/save")
async def save(request: Request) -> dict[str, Any]:
    """Save what the teacher kept: questions (in my bank, « à vérifier »), a lab, an échéancier or the plan de cours."""
    payload, images = await _payload(request)
    return await run_in_threadpool(_save, payload, images, _context())


def _save(payload: dict[str, Any], images: list[DI.DocImage] | None, ctx: dict[str, Any]) -> dict[str, Any]:
    api = _api()
    kind, course = str(payload.get("kind") or ""), str(payload.get("course") or "")
    reply = str(payload.get("reply") or "")
    try:
        data = DI.parse_reply(reply)
        if kind == "questions":
            L = ctx["lib"]
            drafts = DI.question_drafts(L, course, data, images, **_var_opts(payload))
            keep = payload.get("keep")
            if isinstance(keep, list):
                drafts = [d for d in drafts if d["index"] in {int(i) for i in keep}]
            drafts = [d for d in drafts if not d.get("error")]
            if not drafts:
                raise DI.ImportError_("Aucune question à ajouter.")
            saved = DI.save_questions(L, drafts, author=ctx["author"], images=images)
            return {"saved": saved}
        if kind == "labo":
            d = DI.lab_draft(course, data)
            store = LB.LabStore(api.lib().root)
            name, n = d["name"], 1
            while store.path(course, name).exists():
                n += 1
                name = f"{d['name']}_{n}"
            lab = LB.Lab.from_dict(course, name, d["meta"], d["body"])
            store.save(lab)
            return {"saved": [lab.id]}
        if kind == "echeancier":
            name, calendar = str(payload.get("name") or ""), str(payload.get("calendar") or "")
            plan = DI.plan_draft(course, PL.check_code(name), PL.check_code(calendar, "Calendrier"), data)
            store = api._plans()
            if store.plan_path(course, plan.name).exists() and not payload.get("overwrite"):
                raise DI.ImportError_(f"Un échéancier {course}/{plan.name} existe déjà : choisissez un autre nom.")
            store.save_plan(plan)
            return {"saved": [f"{course}/{plan.name}"]}
        if kind == "plan_de_cours":
            st = PC.CourseInfoStore(api.lib().root)
            info = DI.course_info_draft(course, data, st.get(course) if st.exists(course) else None)
            st.save(info)
            return {"saved": [course]}
    except (DI.ImportError_, PL.PlanError, LB.LabError, PC.CourseInfoError, ValueError, KeyError) as exc:
        raise _err(exc) from exc
    raise HTTPException(422, f"Type d'import inconnu : {kind}")
