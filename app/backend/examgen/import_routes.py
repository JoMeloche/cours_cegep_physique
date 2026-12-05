"""/api/import: turn a teacher's own documents into questions, a lab, an échéancier or a plan de cours (doc_import.py).

The local AI route needs the Ollama server of Paramètres › Correction assistée; the prompt route always works."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile

from . import correction as CR, doc_import as DI, labs as LB, plan_cours as PC, planner as PL

router = APIRouter(prefix="/api/import")
MAX_FILE = 25 * 1024 * 1024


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
                                          text=str(text) if text else None)}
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
        text = DI.extract_text(name, data)
    except DI.ImportError_ as exc:
        raise _err(exc) from exc
    return {"name": name, "text": text, "chars": len(text)}


@router.post("/local")
async def local(kind: str = Form(...), course: str = Form(""), text: str = Form(""),
                file: UploadFile | None = File(None)) -> dict[str, Any]:
    """Convert with the local AI: the document (or pasted text) goes to the Ollama server, the YAML comes back."""
    s = _ai()
    if not s:
        raise HTTPException(409, "Aucune IA locale : entrez l'adresse du serveur Ollama dans Paramètres, "
                                 "ou utilisez « Avec une autre IA ».")
    try:
        if file is not None:
            name, data = await _read(file)
            text = DI.extract_text(name, data)
        if not text.strip():
            raise DI.ImportError_("Le document est vide.")
        prompt = DI.build_prompt(kind, course=course, topics=_topics(course), text=text)
        reply = CR.Ollama(s["url"], s.get("timeout_s", 600)).chat(s["text_model"], prompt, num_ctx=32768)
    except (DI.ImportError_, CR.OllamaError) as exc:
        raise _err(exc) from exc
    return {"reply": str(reply), **_preview(kind, course, str(reply))}


def _preview(kind: str, course: str, reply: str, name: str = "", calendar: str = "") -> dict[str, Any]:
    data = DI.parse_reply(reply)
    L = _api().lib()
    if kind == "questions":
        if not course:
            raise DI.ImportError_("Choisissez le cours qui recevra les questions.")
        return {"questions": DI.question_drafts(L, course, data)}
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
def parse(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Read an AI's answer (pasted) into drafts to review. Nothing is saved."""
    try:
        return _preview(str(payload.get("kind") or ""), str(payload.get("course") or ""), str(payload.get("reply") or ""),
                        str(payload.get("name") or ""), str(payload.get("calendar") or ""))
    except (DI.ImportError_, PL.PlanError, LB.LabError, PC.CourseInfoError, ValueError) as exc:
        raise _err(exc) from exc


@router.post("/save")
def save(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Save what the teacher kept: questions (in my bank, « à vérifier »), a lab, an échéancier or the plan de cours."""
    api = _api()
    kind, course = str(payload.get("kind") or ""), str(payload.get("course") or "")
    reply = str(payload.get("reply") or "")
    try:
        data = DI.parse_reply(reply)
        if kind == "questions":
            L = api.lib()
            drafts = DI.question_drafts(L, course, data)
            keep = payload.get("keep")
            if isinstance(keep, list):
                drafts = [d for d in drafts if d["index"] in {int(i) for i in keep}]
            drafts = [d for d in drafts if not d.get("error")]
            if not drafts:
                raise DI.ImportError_("Aucune question à ajouter.")
            saved = DI.save_questions(L, drafts, author=api._author())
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
