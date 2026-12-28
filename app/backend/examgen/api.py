"""FastAPI app: JSON API under /api and the built UI under /."""
from __future__ import annotations

import datetime as dt
from urllib.parse import quote
import json
import os
import platform
import random
import re
import shutil
import tempfile
import threading
import uuid
from urllib.parse import quote
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, auth, latex as LX, sharing, values as V
from .auth_routes import AuthMiddleware, router as auth_router
from .remise_routes import router as remise_router
from .student_routes import router as student_router
from .backup_routes import router as backup_router, start_auto as start_auto_backup
from .correction_routes import router as correction_router
from .import_routes import router as import_router
from .sim_routes import public_router as sim_public_router, router as sim_router
from .branding import admin_router as branding_admin_router, router as branding_router
from .update_routes import router as update_router
from .remote import client_router as remote_router, server_router as sync_router, start_auto as start_auto_sync
from .correction_phone import router as phone_router
from .results_routes import router as results_router
from .generate import (ExamRequest, alternatives, exam_basename, export_dir, export_exam, plan_exam,
                       preview_question, session_code, load_usage)
from .latex import LatexError, find_engine
from .library import ExamDef, Library, check_material, exam_id
from .model import NAME_RE, VREF_RE, Question, QuestionError, label_key
from .opener import open_with_os
from . import course_pack as CP, labs as LB, pdc_templates as PT, plan_cours as PC, planner as PL, slides as SL
from . import sources as SRC, sync as SY, topic_status as TS
from . import students as ST, teams as TM
from . import update_check as UC
from . import corbeille as CB
from .course_notes import router as course_notes_router
from . import docx_export as DX
from .solve import SolveError, solve_parts
from .validate import validate_question

@asynccontextmanager
async def _lifespan(_app):
    LX.RESTRICTED = auth.enabled()
    if auth.enabled():
        auth.store().purge_expired()  # also creates the first admin or prints the setup code
        ST.purge()                    # student accounts of past semesters
    start_auto_backup()   # desktop app: automatic backups of the marks and corrections, when a folder is chosen
    if auth.desktop_mode():
        start_auto_sync()  # desktop app connected to the cégep's server: synchronise in the background
    yield


app = FastAPI(title="Générateur d'examens", version=__version__, lifespan=_lifespan,
              docs_url=None if auth.enabled() else "/docs", redoc_url=None,
              openapi_url=None if auth.enabled() else "/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
app.add_middleware(AuthMiddleware)
app.include_router(auth_router)
app.include_router(student_router)      # comptes étudiants : leurs notes, leurs copies corrigées, leur horaire
app.include_router(remise_router)       # travaux à remettre : publiés aux étudiants, déposés par eux, corrigés ici
app.include_router(course_notes_router)  # notes de cours publiées selon l'échéancier (option de l'administrateur)
app.include_router(correction_router)   # correction assistée (local AI), off until configured
app.include_router(phone_router)        # /m/<token>: the phone page that sends copies (token, no account)
app.include_router(results_router)      # résultats et statistiques
app.include_router(backup_router)       # sauvegarde des notes et des corrections
app.include_router(import_router)       # importer des documents (.pdf, .docx…) avec une IA
app.include_router(sim_router)          # simulations : pages HTML interactives et vidéos manim
app.include_router(sim_public_router)   # simulations : liens signés pour les élèves
app.include_router(branding_router)     # nom et logo du cégep, thème par défaut, accueil de la connexion (public)
app.include_router(branding_admin_router)
app.include_router(update_router)       # app de bureau : télécharger et installer la nouvelle version
app.include_router(sync_router)         # serveur : sauvegarde et banque des collègues pour l'app de bureau
app.include_router(remote_router)       # app de bureau : connexion au serveur du cégep

_PREVIEWS = Path(tempfile.gettempdir()) / "examgen-previews"
_PREVIEWS.mkdir(exist_ok=True)
MAX_UPLOAD = 20 * 1024 * 1024
_libs: dict[Path, Library] = {}
_libs_lock = threading.Lock()


def own_lib() -> Library:
    """The library of the signed-in teacher or of the team they are working in (web app), or the single local
    library (desktop, auth off)."""
    user = auth.current_user.get() if auth.enabled() else None
    team = TM.current.get() if user else 0
    root = TM.root(team) if team else auth.library_root(user) if user else Path(os.environ.get("EXAM_APP_HOME") or Library().root).expanduser()
    with _libs_lock:
        L = _libs.get(root)
        if L is None:
            if user and not team:
                auth.provision_library(user)
            L = _libs[root] = Library(root).ensure()
            try:   # copies of older starter questions belong to the integrated bank, not to « Ma banque »
                SRC.upgrade_starter_copies(L)
            except Exception as exc:  # noqa: BLE001 - never keep a teacher out of their library
                print(f"Mise à jour de la banque intégrée impossible dans {root} : {exc}", flush=True)
    L.refresh()
    return L


def private_root() -> Path:
    """Where this teacher's marks and corrections are: their own folder, also in a team (students' data)."""
    return TM.private_root(own_lib().root)


def owns_shares() -> bool:
    """The library in use is the teacher's own: its items may carry their shares (a team's never do)."""
    return sharing_on() and not TM.current.get()


def sharing_on() -> bool:
    return auth.enabled() and auth.library_mode() == "per-user" and auth.current_user.get() is not None


def lib(include_shared: bool = False) -> Library:
    """Own library, or own + questions colleagues shared with this teacher."""
    L = own_lib()
    if include_shared and sharing_on():
        return sharing.SharedLibrary(L, auth.current_user.get())  # type: ignore[arg-type]
    if include_shared and not auth.enabled() and (cached := SY.cached_colleagues(L.root)):
        return sharing.CachedColleaguesLibrary(L, cached)   # desktop app connected to a server
    return L


def colleagues_available() -> bool:
    """A colleagues' bank exists: accounts with sharing (web app), or the copy a synchronisation brought."""
    return sharing_on() or (not auth.enabled() and bool(SY.cached_colleagues(own_lib().root)))


def draw_lib(payload: dict[str, Any]) -> Library:
    """The library an exam, a homework or a quiz draws from: the banks chosen in `sources` (integrated, mine,
    colleagues, with a teacher filter). Older clients send `include_shared` instead."""
    src = SRC.Sources.from_dict(payload.get("sources"), include_shared=bool(payload.get("include_shared")))
    base = lib(include_shared=src.colleagues)
    if src.everything_own and (not src.colleagues or not src.teachers):
        return base
    return SRC.SourceView(base, src)


def desktop_mode() -> bool:
    return auth.desktop_mode()


def _user_key() -> str:
    u = auth.current_user.get()
    return f"u{u.id}" if u else "local"


@app.exception_handler(auth.AuthError)
async def _auth_error(_, exc: auth.AuthError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail}, headers=exc.headers)


@app.exception_handler(LatexError)
async def _latex_error(_, exc: LatexError):
    return JSONResponse(status_code=422, content={"detail": str(exc), "log": exc.log_excerpt,
                                                  "question_id": exc.question_id})


@app.exception_handler(QuestionError)
async def _question_error(_, exc: QuestionError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


# ------------------------------------------------------------------ meta
@app.get("/api/health")
def health() -> dict[str, Any]:
    if auth.enabled() and auth.current_user.get() is None:
        return {"version": __version__, "desktop": False, "auth": True}
    L = lib()
    cfg = L.config.get("latex") or {}
    return {"version": __version__, "root": str(L.root), "desktop": desktop_mode(), "auth": auth.enabled(),
            "latex_locked": LX.RESTRICTED,
            "latex": find_engine(cfg.get("engine", "pdflatex"), cfg.get("path", "")),
            "slides_converter": SL.converter_available(str(L.config.get("libreoffice_path") or "")),
            "platform": platform.system()}


@app.get("/api/update-check")
def update_check() -> dict[str, Any]:
    """{current, update}: `update` is the latest GitHub release when it is newer than this app, else null.
    Offline or any other failure: null (the check stays quiet)."""
    return UC.check()


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    cfg = lib().config
    user = auth.current_user.get()
    if TM.current.get() and user:   # the team's settings are common, but each member signs their own documents
        cfg["professors"] = list(dict.fromkeys([*(cfg.get("professors") or []), *(m["name"] for m in TM.members(TM.current.get()))]))
        cfg["default_professor"] = user.name
    return cfg


@app.put("/api/config")
def put_config(cfg: dict[str, Any] = Body(...)) -> dict[str, Any]:
    L = lib()
    if LX.RESTRICTED:  # the server decides which programs run (TeX, manim, LibreOffice)
        cfg = {k: v for k, v in cfg.items() if k not in {"latex", "manim_path", "libreoffice_path"}}
    cfg = {k: v for k, v in cfg.items() if k != "exports_folder"}  # changed with PUT /api/exports/location
    cfg.pop("backup", None)                                         # changed with PUT /api/sauvegarde
    if "folder_layout" in cfg and cfg["folder_layout"] not in PL.FOLDER_LAYOUTS:
        raise HTTPException(422, "Organisation des dossiers inconnue")
    if TM.current.get():
        cfg.pop("default_professor", None)   # each member's own name, see get_config
    merged = {**L.config, **cfg}
    L.save_config(merged)
    return get_config()


@app.get("/api/session-code")
def get_session_code(date: str) -> dict[str, str]:
    return {"code": session_code(dt.date.fromisoformat(date[:10]), lib().config.get("sessions"))}


@app.get("/api/courses")
def courses() -> list[dict[str, Any]]:
    L = lib()
    cfg = L.config
    out = []
    for c in L.courses():
        info = (cfg.get("courses") or {}).get(c, {})
        topics = []
        status = TS.statuses(L, c)
        for t in L.topics(c):
            qs = L.questions(c, t)
            subs = sorted({q.subtopic for q in qs if q.subtopic}, key=label_key)
            topics.append({"name": t, "label": (cfg.get("topics") or {}).get(t, t.replace("_", " ")),
                           "status": status.get(t, ""),
                           "n_dev": sum(q.type == "developpement" for q in qs),
                           "n_concept": sum(q.type == "conceptuel" for q in qs),
                           "subtopics": [{"name": st,
                                          "n_dev": sum(q.subtopic == st and q.type == "developpement" for q in qs),
                                          "n_concept": sum(q.subtopic == st and q.type == "conceptuel" for q in qs)}
                                         for st in subs]})
        exams = L.exam_numbers(c)
        titles = {str(n): t for n in exams if (t := L.exam_def(c, n).title)}
        out.append({**info, "code": c, "topics": topics, "exams": exams, "exam_titles": titles,
                    "homework": {m: L.exam_numbers(c, m) for m in ("devoir", "exercices")}})
    return out


# ------------------------------------------------------------------ questions
def _share_info(L: Library, qid: str) -> dict[str, Any]:
    """Who shared it (questions from colleagues), or how I share it (my own questions)."""
    origins = getattr(L, "origins", None) or {}
    if qid in origins:
        o = origins[qid]
        return {"shared_by": o.owner_name, "shared_by_id": o.owner_id, "read_only": True}
    return {}


def _my_share_map() -> dict[str, str]:
    if not owns_shares():
        return {}
    return {s["target"]: s["audience"] for s in sharing.my_shares(auth.current_user.get())}  # type: ignore[arg-type]


def _full(q: Question, L: Library | None = None) -> dict[str, Any]:
    L = L or lib()
    usage = load_usage(L).get(q.id, [])
    shares = _my_share_map()
    return {**q.summary(), "meta": q.meta_dict(), "body": q.body, "solution_tex": q.solution_tex,
            "problems": q.problems(), "usage": usage, **_share_info(L, q.id),
            "my_share": shares.get(q.id) or shares.get("*")}


@app.get("/api/sources")
def question_sources(course: str | None = None) -> dict[str, Any]:
    """The three banks (integrated, mine, colleagues) with their question counts, and the colleagues who share."""
    L = lib(include_shared=True)
    qs = L.questions(course)
    n = SRC.counts(L, qs)
    teachers: dict[int, dict[str, Any]] = {}
    for qq in qs:
        o = (getattr(L, "origins", None) or {}).get(qq.id)
        if o is not None:
            t = teachers.setdefault(o.owner_id, {"id": o.owner_id, "name": o.owner_name, "count": 0})
            t["count"] += 1
    return {"sources": [{"key": k, "label": SRC.LABELS[k], "description": SRC.DESCRIPTIONS[k], "count": n[k],
                         "available": k != "colleagues" or colleagues_available()} for k in SRC.ORIGINS],
            "teachers": sorted(teachers.values(), key=lambda t: t["name"].casefold())}


@app.get("/api/questions")
def list_questions(course: str | None = None, topic: str | None = None, type: str | None = None,
                   q: str | None = None, scope: str = "mine", subtopic: str | None = None,
                   origin: str | None = None, teacher: int | None = None) -> dict[str, Any]:
    """scope: mine (default: my library, integrated and own) | shared (colleagues' questions shared with me) | all.
    origin: integrated | mine | colleagues, one of the three banks (overrides scope)."""
    if origin in SRC.ORIGINS:
        scope = "shared" if origin == "colleagues" else "mine"
    L = lib(include_shared=scope in {"shared", "all"})
    usage = load_usage(L)
    shares = _my_share_map()
    seed = SRC.seed_root()
    items = []
    needle = (q or "").lower()
    for qq in L.questions(course, topic, type, subtopic=subtopic):
        if scope == "shared" and not _share_info(L, qq.id):
            continue
        qo = SRC.origin_of(L, qq, seed)
        if origin in SRC.ORIGINS and qo != origin:
            continue
        if teacher is not None and getattr(L, "origins", {}).get(qq.id) and L.origins[qq.id].owner_id != teacher:  # type: ignore[attr-defined]
            continue
        if needle and needle not in (qq.title + " " + qq.subtopic + " " + qq.body + " " + qq.name).lower():
            continue
        s = qq.summary()
        u = usage.get(qq.id, [])
        s["times_used"] = len(u)
        s["last_used"] = max((x.get("date", "") for x in u), default="")
        txt = re.sub(r"\\v\{(\w+)\}", r"\1", qq.clean_body)
        txt = re.sub(r"\\(begin|end)\{[^}]*\}(\[[^\]]*\])?|\\\\(\[[^\]]*\])?|\\(rule|hrulefill|vfill|vspace|includegraphics)(\[[^\]]*\])?(\{[^}]*\})*", " ", txt)
        txt = re.sub(r"Justification\s*:|Réponse\s*:", " ", txt)
        s["excerpt"] = re.sub(r"\s+", " ", re.sub(r"\\[a-zA-Z]+|[{}$\\]", " ", txt))[:180].strip()
        s["answer"] = qq.answer
        s["origin"] = qo
        s.update(_share_info(L, qq.id))
        if not s.get("shared_by"):
            s["my_share"] = shares.get(qq.id) or shares.get("*")
        items.append(s)
    items.sort(key=lambda x: (x["course"], x["topic"], label_key(x["subtopic"]), x["type"], x["name"]))
    return {"items": items, "errors": L.load_errors}


@app.get("/api/questions/{qid:path}")
def get_question(qid: str) -> dict[str, Any]:
    try:
        L = lib(include_shared=sharing.split_shared_id(qid) is not None)
        return _full(L.get(qid), L)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


def _question_from_payload(p: dict[str, Any]) -> Question:
    course, topic, name = p.get("course", ""), p.get("topic", ""), p.get("name", "")
    for label, v in (("cours", course), ("thème", topic), ("nom", name)):
        if not v or not NAME_RE.match(v):
            raise QuestionError(f"{label} invalide : utilisez lettres, chiffres, - et _ (sans accents ni espaces)")
    return Question.from_dict(f"{course}/{topic}/{name}", p.get("meta") or {}, p.get("body", ""),
                              solution_tex=p.get("solution_tex", ""))


@app.put("/api/questions")
def save_question(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    L = lib()
    q = _question_from_payload(payload)
    if sharing_on() and sharing.split_shared_id(q.id):
        raise HTTPException(403, "Question partagée : copiez-la dans votre banque pour la modifier.")
    old_id = payload.get("original_id")
    try:
        existing = L.get(q.id)
        q.history = existing.history
    except KeyError:
        existing = None
    if existing is not None and old_id != q.id and not payload.get("overwrite"):
        raise HTTPException(409, f"Une question {q.id} existe déjà")
    errs = q.problems()
    if errs and not payload.get("force"):
        raise HTTPException(422, {"detail": "Question invalide", "problems": errs})
    if payload.get("reviewed"):   # reviewed: the « à réviser » mark and the list of what the AI made up go
        q.extra.pop("needs_review", None)
        q.extra.pop("invented", None)
    L.save_question(q, author=_author())
    if old_id and old_id != q.id and not (sharing_on() and sharing.split_shared_id(old_id)):
        try:
            L.delete_question(old_id, author=_author(), reason=f"renommée en {q.id}")
        except KeyError:
            pass
    return _full(L.get(q.id))


def _delete_one(L: Library, qid: str) -> str:
    """Move one of my questions to the trash (yaml, statement and solution). Returns its version in the trash."""
    if sharing_on() and sharing.split_shared_id(qid):
        raise HTTPException(403, "Question partagée : seul son auteur peut la supprimer.")
    try:
        version = L.delete_question(qid, author=_author())
    except KeyError as exc:
        raise HTTPException(404, f"Question introuvable : {qid}") from exc
    if owns_shares():
        sharing.unshare_question(auth.current_user.get(), qid)  # type: ignore[arg-type]
    return version


@app.delete("/api/questions/{qid:path}")
def delete_question(qid: str) -> dict[str, str]:
    return {"deleted": qid, "version": _delete_one(lib(), qid)}


@app.post("/api/questions/delete")
def delete_questions(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Several questions at once, from the library page. Each goes to the trash, where it can be put back.
    Questions colleagues share stay out of reach (only their author deletes them)."""
    ids = payload.get("ids")
    if not isinstance(ids, list) or not all(isinstance(i, str) and i for i in ids):
        raise HTTPException(422, "ids : liste d'identifiants de questions attendue")
    L = lib()
    deleted: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []
    for qid in dict.fromkeys(ids):
        try:
            deleted.append({"id": qid, "version": _delete_one(L, qid)})
        except HTTPException as exc:
            errors.append({"id": qid, "error": str(exc.detail)})
    return {"deleted": deleted, "errors": errors}


@app.post("/api/questions/detect-variables")
def detect_variables(payload: dict[str, Any] = Body(...)) -> dict[str, list[str]]:
    names: list[str] = []
    for text in (payload.get("body", ""), payload.get("solution_tex", "")):
        for _, n in VREF_RE.findall(text or ""):
            if n and n not in names:
                names.append(n)
    return {"variables": names}


@app.post("/api/questions/test")
def test_question(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Static checks + n random draws + compile. Returns problems and a preview PDF id."""
    q = _question_from_payload(payload)
    L = lib(include_shared=sharing.split_shared_id(q.id) is not None)
    n = max(1, min(int(payload.get("draws", 5)), 20))
    problems = q.problems()
    result: dict[str, Any] = {"problems": problems, "pdf": None, "draws": [], "answers": []}
    if problems:
        return result
    pid = uuid.uuid4().hex
    wd = _PREVIEWS / _user_key() / pid
    try:
        pdf, draws = preview_question(L, q, seed=random.randrange(1, 10**6), n=n, workdir=wd)
        result["pdf"] = pid
        result["draws"] = [{k: (V.fmt_plain(v) if not isinstance(v, str) else v) for k, v in d.items()} for d in draws]
        if q.parts:
            for d in draws:
                try:
                    result["answers"].append([{"key": r.key, "name": r.name, "value": V.fmt_sig(r.value, 4),
                                               "unit": r.unit} for r in solve_parts(q, d, with_latex=False)])
                except (SolveError, Exception) as exc:  # noqa: BLE001
                    result["problems"].append(f"solution : {exc}")
                    break
    except V.DrawError as exc:
        result["problems"].append(str(exc))
    except LatexError as exc:
        result["problems"].append(str(exc))
        result["log"] = exc.log_excerpt
    return result


@app.get("/api/previews/{pid}.pdf")
def get_preview(pid: str):
    if not re.fullmatch(r"[0-9a-f]{32}", pid):
        raise HTTPException(404)
    p = _PREVIEWS / _user_key() / pid / "apercu.pdf"
    if not p.exists():
        raise HTTPException(404)
    n = p.parent / "name.txt"
    if n.is_file():  # a plan de cours keeps its real name when the teacher saves it
        return FileResponse(p, media_type="application/pdf", filename=n.read_text(encoding="utf-8"),
                            content_disposition_type="inline")
    return FileResponse(p, media_type="application/pdf")


# ------------------------------------------------------------------ Word versions (.docx)
@app.exception_handler(DX.DocxError)
async def _docx_error(_, exc: DX.DocxError):
    return JSONResponse(status_code=422, content={"detail": f"Version Word impossible : {exc}"})


def _docx(tex: Path) -> bytes:
    """The Word version of a document, from the LaTeX source its PDF was made with. A preview has its figures beside
    it; those of a generated exam come from the bank (and from the colleagues' ones)."""
    L = lib(include_shared=True)
    names = re.findall(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^{}]+)\}", tex.read_text(encoding="utf-8"))
    names = sorted({n for n in names if not (tex.parent / Path(n).name).is_file()
                    and not (tex.parent / "Figures" / Path(n).name).is_file()})
    with tempfile.TemporaryDirectory(prefix="examgen-docx-") as tmp:
        if names:
            L.copy_figures(names, Path(tmp))
        return DX.convert_file(tex, figure_dirs=[Path(tmp) / "Figures", L.figures_dir],
                               latex_cfg=L.config.get("latex") or {})[0]


def _docx_response(body: bytes, name: str, saved: Path | None = None) -> Response:
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
    if saved:   # the desktop window cannot download files: it opens this one in Word
        headers["X-Saved-Path"] = quote(str(saved))
    return Response(body, media_type=DX.MIME, headers=headers)


def _save_docx(dest: Path, tex: Path) -> Path:
    """Desktop: write the Word version at `dest`. A document that is already there may hold the teacher's own
    changes: it is opened as it is, or kept under another name when the PDF was produced again since."""
    if dest.is_file():
        if dest.stat().st_mtime >= tex.stat().st_mtime:
            return dest
        stamp = dt.datetime.fromtimestamp(dest.stat().st_mtime).strftime("%Y-%m-%d_%H%M%S")
        body = _docx(tex)
        try:
            dest.replace(dest.with_name(f"{dest.stem}_{stamp}.docx"))
        except PermissionError:
            raise HTTPException(409, f"{dest.name} est ouvert dans Word : fermez-le, puis réessayez") from None
    else:
        body = _docx(tex)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(body)
    return dest


@app.get("/api/previews/{pid}.docx")
def get_preview_docx(pid: str, name: str = Query("", max_length=200)):
    """The same document as /api/previews/<pid>.pdf, for Word. `name`: the file name, with or without extension."""
    if not re.fullmatch(r"[0-9a-f]{32}", pid):
        raise HTTPException(404)
    wd = _PREVIEWS / _user_key() / pid
    tex = wd / "apercu.tex"
    if not tex.is_file():
        raise HTTPException(404, "Aperçu expiré : refaites le PDF")
    if not name and (wd / "name.txt").is_file():
        name = (wd / "name.txt").read_text(encoding="utf-8")
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", re.sub(r"\.(pdf|docx)$", "", name.strip(), flags=re.I)).strip(". ")
    fname = f"{stem or 'apercu'}.docx"
    if not desktop_mode():
        return _docx_response(_docx(tex), fname)
    saved = _save_docx(lib().exports_dir / "Documents Word" / fname, tex)
    return _docx_response(saved.read_bytes(), fname, saved)


@app.post("/api/validate")
def validate_all(course: str | None = None, compile: bool = False) -> dict[str, list[str]]:
    L = lib()
    return {q.id: validate_question(L, q, compile_check=compile) for q in L.questions(course)}


# ------------------------------------------------------------------ figures
@app.get("/api/figures")
def list_figures() -> list[str]:
    d = lib().figures_dir
    return sorted(p.name for p in d.iterdir() if p.is_file()) if d.exists() else []


@app.post("/api/figures")
async def upload_figure(file: UploadFile = File(...)) -> dict[str, str]:
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(file.filename or "figure.png").name)
    if not re.search(r"\.(png|jpe?g|pdf|eps)$", name, re.I):
        raise HTTPException(400, "Formats acceptés : png, jpg, pdf, eps")
    dest = lib().figures_dir / name
    tmp = dest.with_name(f".{name}.{uuid.uuid4().hex}.part")
    size = 0
    try:
        with tmp.open("wb") as fh:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Fichier trop volumineux (20 Mo au maximum)")
                fh.write(chunk)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    return {"name": name}


@app.get("/api/figures/{name}")
def get_figure(name: str):
    p = lib().figures_dir / Path(name).name
    if not p.exists() and sharing_on():  # a figure of a question a colleague shared with me
        view = lib(include_shared=True)
        view.questions()
        for o in view.origins.values():  # type: ignore[attr-defined]
            if Path(name).name in {Path(f).name for f in o.library.get(o.original_id).figures}:
                p = o.library.figures_dir / Path(name).name
                break
    if not p.exists():
        raise HTTPException(404)
    return _figure_response(p)


_FIGURE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                 ".webp": "image/webp", ".pdf": "application/pdf", ".svg": "image/svg+xml"}
# An image never needs to run anything: an SVG (or a file of another kind that a synchronisation or an import put in
# figures/) opened directly must not run scripts on the app's origin.
_FIGURE_CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"


def _figure_response(p: Path) -> FileResponse:
    ctype = _FIGURE_TYPES.get(p.suffix.lower())
    if ctype is None:   # .eps and anything else: a download, never rendered by the browser
        return FileResponse(p, media_type="application/octet-stream", filename=p.name,
                            headers={"Content-Security-Policy": _FIGURE_CSP})
    headers = {"Content-Security-Policy": _FIGURE_CSP} if ctype == "image/svg+xml" else None
    return FileResponse(p, media_type=ctype, headers=headers)


# ------------------------------------------------------------------ exams
def _exam_id(number: str) -> int | str:
    try:
        return exam_id(number)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _date_param(date: str | None) -> dt.date | None:
    if not date:
        return None
    try:
        return dt.date.fromisoformat(date[:10])
    except ValueError as exc:
        raise HTTPException(400, f"Date invalide : {date!r}") from exc


@app.get("/api/exams/{course}/{number}")
def get_exam_def(course: str, number: str, date: str | None = None, material: str = "examen") -> dict[str, Any]:
    """The saved structure, or a proposed one (topics of the échéancier before the exam on `date`).
    `material`: examen (default), devoir or exercices."""
    L = lib()
    n = _exam_id(number)
    m = _material(material)
    return {**L.exam_def(course, n, _date_param(date), m).to_dict(), "saved": L.exam_path(course, n, m).exists()}


def _material(v: Any) -> str:
    try:
        return check_material(v)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ------------------------------------------------------------------ topic status (DM / C / NE)
@app.exception_handler(TS.TopicStatusError)
async def _topic_status_error(_, exc: TS.TopicStatusError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/api/courses/{course}/topic-status")
def get_topic_status(course: str) -> dict[str, Any]:
    L = lib()
    return {"statuses": TS.statuses(L, course), "own": TS.own_statuses(L, course), "labels": TS.STATUSES}


@app.put("/api/courses/{course}/topic-status")
def put_topic_status(course: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Change the tags of some topics: {"statuses": {"MHS": "dm", "Compton": "ne", "Lorentz": ""}}."""
    L = lib()
    changes = payload.get("statuses") if isinstance(payload.get("statuses"), dict) else payload
    TS.set_statuses(L, course, changes)
    return {"statuses": TS.statuses(L, course), "own": TS.own_statuses(L, course), "labels": TS.STATUSES}


def _check_args(payload: dict[str, Any]) -> tuple[Library, str, int | str, dt.date]:
    course = str(payload.get("course") or "")
    if not course:
        raise HTTPException(422, "Cours manquant")
    number = _exam_id(str(payload.get("exam_number") if payload.get("exam_number") is not None else 1))
    return lib(), course, number, _date_param(str(payload.get("date") or "")) or dt.date.today()


@app.post("/api/exams/suggest")
def suggest_exam(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """A structure for the exam from the échéancier: the topics taught since the previous exam (the whole course
    for the final), without the topics tagged NE."""
    L, course, number, date = _check_args(payload)
    topics, taught = TS.suggested_topics(L, course, number, date)
    ed = L.default_structure(course, number, topics)
    return {"exam_def": ed.to_dict(), "topics": topics, "taught": taught.to_dict()}


@app.post("/api/exams/topic-check")
def topic_check(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Statuses of the topics, what the échéancier teaches before the exam, and the warnings: obligatory (DM)
    topics not evaluated yet this session, and topics not taught (NE) that the exam draws from."""
    L, course, number, date = _check_args(payload)
    ed = (ExamDef.from_dict({**payload["exam_def"], "course": course, "number": number})
          if isinstance(payload.get("exam_def"), dict) else L.exam_def(course, number, date))
    placed = [str(t) for t in payload.get("placed_topics") or [] if t]
    return TS.check(L, course, number, date, ed, placed or None)


@app.put("/api/exams/{course}/{number}")
def put_exam_def(course: str, number: str, payload: dict[str, Any] = Body(...), material: str | None = None) -> dict[str, Any]:
    L = lib()
    ed = ExamDef.from_dict({**payload, "course": course, "number": _exam_id(number),
                            "material": _material(material or payload.get("material"))})
    L.save_exam_def(ed)
    return ed.to_dict()


@app.delete("/api/exams/{course}/{number}")
def delete_exam_def(course: str, number: str, material: str = "examen") -> dict[str, Any]:
    """Forget a saved exam structure (generated PDFs are kept). It goes to the trash."""
    L = lib()
    m = _material(material)
    n = _exam_id(number)
    tid = _to_trash("exam", f"Structure : {course} · {m} {n}", [("root", L.exam_path(course, n, m))],
                    course=course, material=m, number=n)
    return {"deleted": tid is not None, "trash_id": tid, "exams": L.exam_numbers(course, m)}


@app.post("/api/exams/plan")
def plan(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    L = draw_lib(payload)
    req = ExamRequest.from_dict(payload)
    p = plan_exam(L, req)
    out = p.to_dict(L)
    for v in out["versions"]:
        for item in v["placed"]:
            item.update(_share_info(L, item["question_id"]))
    out["session"] = session_code(req.date, L.config.get("sessions"))
    out["export_dir"] = str(export_dir(L, req))
    out["formula_sheet"] = bool(L.formula_sheet(req.course, req.exam_number).strip())
    out["coverage"] = _coverage(L, p)
    out["warnings"] += _ne_warnings(L, p)
    return out


def _ne_warnings(L: Library, p) -> list[str]:
    """One warning per question drawn from a topic tagged « non enseigné »."""
    st = TS.statuses(L, p.request.course)
    labels = L.config.get("topics") or {}
    out: list[str] = []
    for v in p.versions:
        for it in v.placed:
            try:
                q = L.get(it.question_id)
            except KeyError:
                continue
            if st.get(q.topic) == "ne":
                w = (f"« {q.title} » vient d'un sujet non enseigné (NE) : "
                     f"{labels.get(q.topic) or q.topic.replace('_', ' ')}")
                if w not in out:
                    out.append(w)
    return out


def _coverage(L: Library, p) -> dict[str, Any] | None:
    """Points per element of the competency, for each version (when the course has a competency)."""
    try:
        info = PC.CourseInfoStore(L.root).get(p.request.course)
    except (PC.CourseInfoError, OSError, ValueError):
        return None
    if not info.competency.elements:
        return None
    per_version = []
    for v in p.versions:
        items = []
        for it in v.placed:
            try:
                items.append((L.get(it.question_id).topic, it.points))
            except KeyError:
                pass
        per_version.append(PC.coverage(info, items))
    first = dict(per_version[0]) if per_version and per_version[0] else None
    if first is not None:
        first["versions"] = per_version
        first["is_final"] = p.exam_def.is_final
    return first


@app.post("/api/exams/alternatives")
def exam_alternatives(payload: dict[str, Any] = Body(...)) -> list[dict[str, Any]]:
    L = draw_lib(payload)
    req = ExamRequest.from_dict(payload)
    ed = req.exam_def or L.exam_def(req.course, req.exam_number, req.date, req.material)
    exclude = set(payload.get("exclude") or [])
    return [{**q.summary(), **_share_info(L, q.id)} for q in alternatives(L, ed, req.course, payload["slot"], exclude)]


@app.post("/api/exams/export")
def export(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    L = draw_lib(payload)
    req = ExamRequest.from_dict(payload)
    p = plan_exam(L, req)
    root = _exam_course_folder(req)
    res = export_exam(L, p, record_usage=bool(payload.get("record_usage", True)), root=root)
    base = f"/api/exports/{quote(req.course)}/{quote(res.folder.name)}"
    return {"folder": str(res.folder), "course": req.course, "name": res.folder.name,
            "files": [{"name": f.name, "url": f"{base}/{quote(f.name)}", "path": str(f),
                       "kind": _file_kind(f.name, _sol_suffix(L))} for f in res.files],
            "warnings": res.warnings, "seed": p.seed}


def _file_kind(name: str, suffix: str) -> str:
    """exam | solution | key | print | adapted, from the file name."""
    stem = Path(name).stem
    if stem.endswith(suffix or "_solution"):
        return "solution"
    for end, kind in (("_cle", "key"), ("_impression", "print"), ("_adapte", "adapted")):
        if stem.endswith(end):
            return kind
    return "exam"


@app.get("/api/exports")
def list_exports() -> list[dict[str, Any]]:
    L = lib()
    letters = L.config.get("sessions")
    out = []
    if L.exports_dir.exists():
        for course, d in sorted(_exam_dirs(L), key=lambda x: x[1].stat().st_mtime, reverse=True):
            if d.is_dir():
                pdfs = sorted(f.name for f in d.glob("*.pdf"))
                info: dict[str, Any] = {}
                records = []
                for name in ("record.json", "record_reprise.json"):
                    rec = d / name
                    if rec.is_file():
                        try:
                            r = json.loads(rec.read_text(encoding="utf-8"))
                        except (OSError, ValueError):
                            continue
                        rq = r.get("request") or {}
                        records.append({"makeup": bool(rq.get("makeup")), "seed": r.get("seed"), "request": rq,
                                        "generated_at": r.get("generated_at"),
                                        "n_versions": len(r.get("versions") or []) or None})
                        if name == "record.json" or not info:
                            profs = rq.get("professors") or ([rq["professor"]] if rq.get("professor") else [])
                            info = {"date": rq.get("date"), "professor": rq.get("professor"), "professors": profs,
                                    "n_versions": len(r.get("versions") or []) or None, "seed": r.get("seed")}
                try:
                    info["session"] = session_code(dt.date.fromisoformat(str(info["date"])[:10]), letters)
                except (KeyError, ValueError):
                    pass
                suffix = _sol_suffix(L)
                main = [f for f in pdfs if _file_kind(f, suffix) in {"exam", "solution"}]
                extras = [{"name": f, "kind": _file_kind(f, suffix)} for f in pdfs if f not in main]
                out.append({"course": course, "name": d.name, "files": pdfs, **info, "records": records,
                            "word": [f for f in pdfs if (d / "tex" / f"{Path(f).stem}.tex").is_file()],
                            "extras": extras, "pairs": _pair_pdfs(main, suffix),
                            "folder": str(d), "modified": dt.datetime.fromtimestamp(d.stat().st_mtime).isoformat()})
    return out


def _pair_pdfs(names: list[str], suffix: str) -> list[dict[str, str | None]]:
    """[{exam, solution}] per version, using the configured solution suffix."""
    suffix = suffix or "_solution"
    sols = {n for n in names if Path(n).stem.endswith(suffix)}
    pairs: list[dict[str, str | None]] = []
    for n in names:
        if n in sols:
            continue
        sol = f"{Path(n).stem}{suffix}.pdf"
        pairs.append({"exam": n, "solution": sol if sol in sols else None})
    paired = {p["solution"] for p in pairs}
    pairs += [{"exam": None, "solution": n} for n in sorted(sols - paired)]
    return pairs


def _sol_suffix(L: Library) -> str:
    return (L.config.get("naming") or {}).get("solution_suffix") or "_solution"


def _exam_dirs(L: Library) -> list[tuple[str, Path]]:
    """Every generated exam folder with its course: exports/<course>/Examen_1_A26 (before 2.0), and
    <course>/<session>/<first name>/Examens/Examen_1_A26 (or <teacher>/<session>/<course>/…) in the course folders."""
    out: list[tuple[str, Path]] = []
    base = L.exports_dir
    for d in base.glob("*/*"):
        if d.is_dir() and (any(d.glob("*.pdf")) or (d / "record.json").is_file()):
            out.append((d.parent.name, d))
    for pattern in ("*/*/Examens/*", "*/*/*/Examens/*"):
        for d in base.glob(pattern):
            if not d.is_dir():
                continue
            course = ""
            for name in ("record.json", "record_reprise.json"):   # a reprise alone in its session has only the second
                try:
                    course = course or str((json.loads((d / name).read_text(encoding="utf-8")).get("request") or {}).get("course") or "")
                except (OSError, ValueError):
                    pass
            out.append((course or d.parent.parent.name, d))
    return out


def _export_folder(L: Library, course: str, folder: str) -> Path:
    base = L.exports_dir.resolve()
    for c, d in _exam_dirs(L):
        if c == course and d.name == folder and base in d.resolve().parents:
            return d
    raise HTTPException(404, "Examen introuvable")


def _plan_teacher(plan: PL.CoursePlan) -> str:
    cfg = lib().config
    return plan.teacher or str(cfg.get("default_professor") or "") or next(iter(cfg.get("professors") or []), "")


def _course_dir(plan: PL.CoursePlan, cal: PL.Calendar, *, create: bool = False) -> Path:
    """The course folder <teacher>/<session>/<course>/ (shared by every group of the échéancier)."""
    from .generate import printed_code
    L = own_lib()
    session = cal.session or session_code(cal.start, L.config.get("sessions"))
    return PL.course_folder(L.exports_dir, _plan_teacher(plan), session, printed_code(plan.course, L.config),
                            create=create, layout=_folder_layout(L))


def _folder_layout(L: Library) -> str:
    layout = str(L.config.get("folder_layout") or "")
    return layout if layout in PL.FOLDER_LAYOUTS else PL.DEFAULT_FOLDER_LAYOUT


# ------------------------------------------------------------------ where generated files go
def _location(L: Library) -> dict[str, Any]:
    return {"path": str(L.exports_dir), "default": str(L.default_exports_dir),
            "custom": L.exports_dir != L.default_exports_dir, "layout": _folder_layout(L),
            "editable": desktop_mode()}


@app.get("/api/exports/location")
def get_exports_location() -> dict[str, Any]:
    return _location(own_lib())


@app.put("/api/exports/location")
def put_exports_location(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Desktop only: choose the folder that receives generated files (empty: back to <library>/exports).
    `move`: also move what the old folder holds into the new one (files already there are left alone)."""
    if not desktop_mode():
        raise HTTPException(403, "Disponible seulement dans l'application de bureau")
    L = own_lib()
    raw = str(payload.get("path") or "").strip()
    new = Path(raw).expanduser() if raw else L.default_exports_dir
    if not new.is_absolute():
        raise HTTPException(422, "Indiquez un chemin complet, par exemple C:\\Users\\Jo\\Documents\\Cours")
    if new.exists() and not new.is_dir():
        raise HTTPException(422, "Ce chemin est un fichier, pas un dossier")
    try:
        new.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HTTPException(422, f"Impossible de créer ce dossier : {exc}") from None
    old = L.exports_dir
    skipped: list[str] = []
    if payload.get("move") and old.is_dir() and old.resolve() != new.resolve():
        o, n = old.resolve(), new.resolve()
        if o in n.parents or n in o.parents:
            raise HTTPException(422, "Le nouveau dossier ne peut pas être dans l'ancien (ni l'inverse) si on déplace les fichiers")
        skipped = PL.merge_folder(old, new)
        if old == L.default_exports_dir:
            old.mkdir(exist_ok=True)
    cfg = L.config
    cfg["exports_folder"] = "" if new == L.default_exports_dir else str(new)
    L.save_config(cfg)
    return {**_location(L), "skipped": skipped}


@app.post("/api/exports/reorganize")
def reorganize_exports() -> dict[str, Any]:
    """Move the course folder of every échéancier made with the other layout to where the current layout
    puts it (e.g. Jo Meloche/A26/203-NYC-05/ -> 203-NYC-05/A26/Jo/). Files already at the destination stay."""
    from .generate import printed_code
    L = own_lib()
    layout = _folder_layout(L)
    st = _plans()
    moved: list[str] = []
    skipped: list[str] = []
    base = L.exports_dir
    for c, n in st.plan_ids():
        try:
            p = st.plan(c, n)
            cal = st.calendar(p.calendar)
        except (PL.PlanError, ValueError, OSError):
            continue
        session = cal.session or session_code(cal.start, L.config.get("sessions"))
        code, teacher = printed_code(p.course, L.config), _plan_teacher(p)
        dest = PL.course_folder(base, teacher, session, code, layout=layout)
        for other in PL.FOLDER_LAYOUTS:
            src = PL.course_folder(base, teacher, session, code, layout=other)
            if other == layout or src == dest or not src.is_dir():
                continue
            if dest in src.parents or src in dest.parents:
                continue
            rel = f"{src.relative_to(base).as_posix()} → {dest.relative_to(base).as_posix()}"
            left = PL.merge_folder(src, dest)
            moved.append(rel)
            skipped += [f"{src.relative_to(base).as_posix()}/{x}" for x in left]
            for d in list(src.parents):   # the emptied <teacher>/<session>/ above it
                if d == base or base not in d.parents or not d.is_dir() or any(d.iterdir()):
                    break
                d.rmdir()
    return {"moved": moved, "skipped": skipped, "layout": layout}


def _exam_course_folder(req: ExamRequest) -> Path | None:
    """Examens/ of the course folder of the échéancier of this course and semester, if there is one."""
    st = _plans()
    want = session_code(req.date, lib().config.get("sessions"))
    profs = getattr(req, "professors", None) or [getattr(req, "professor", "")]
    found = []
    for c, n in st.plan_ids():
        if c != req.course:
            continue
        try:
            p = st.plan(c, n)
            cal = st.calendar(p.calendar)
        except (PL.PlanError, ValueError, OSError):
            continue
        if (cal.session or session_code(cal.start, lib().config.get("sessions"))) == want:
            found.append((_plan_teacher(p) not in profs, p, cal))
    if not found:
        return None
    _, p, cal = min(found, key=lambda x: x[0])   # the échéancier of the exam's teacher first
    return _course_dir(p, cal, create=True) / "Examens"


@app.get("/api/exports/{course}/{folder}.zip")
def zip_export(course: str, folder: str, which: str = Query("all", pattern="^(all|exams|solutions)$"),
               format: str = Query("pdf", pattern="^(pdf|docx)$")):
    """All the PDFs (or the Word versions) of one generated exam in a ZIP: exams, solutions or both."""
    L = lib()
    d = _export_folder(L, course, folder)
    suffix = _sol_suffix(L)
    pdfs = sorted(d.glob("*.pdf"))
    if which == "exams":
        pdfs = [f for f in pdfs if _file_kind(f.name, suffix) in {"exam", "adapted"}]
    elif which == "solutions":
        pdfs = [f for f in pdfs if _file_kind(f.name, suffix) in {"solution", "key"}]
    if not pdfs:
        raise HTTPException(404, "Aucun PDF dans cet examen")
    word = [(f"{f.stem}.docx", t) for f in pdfs if (t := d / "tex" / f"{f.stem}.tex").is_file()]
    if format == "docx" and not word:
        raise HTTPException(404, "Pas de version Word : les sources de cet examen n'ont pas été conservées")
    docs = [(name, _docx(tex)) for name, tex in word] if format == "docx" else []
    import zipfile
    tmp = tempfile.NamedTemporaryFile(prefix="examgen-", suffix=".zip", delete=False)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if format == "docx":
            for name, body in docs:
                z.writestr(name, body)
        else:
            for f in pdfs:
                z.write(f, f.name)
    tmp.close()
    label = {"all": "", "exams": "_examens", "solutions": "_solutions"}[which] + ("_word" if format == "docx" else "")
    from starlette.background import BackgroundTask
    return FileResponse(tmp.name, media_type="application/zip", filename=f"{course}_{folder}{label}.zip",
                        background=BackgroundTask(os.unlink, tmp.name))


@app.delete("/api/exports/{course}/{folder}")
def delete_export(course: str, folder: str) -> dict[str, Any]:
    """Delete one generated exam (its PDFs and LaTeX sources): it goes to the trash. Usage history is kept."""
    L = lib()
    d = _export_folder(L, course, folder)
    tid = _to_trash("export", f"Document produit : {course} · {folder}", [("exports", d)], course=course)
    if d.parent.parent.resolve() == L.exports_dir.resolve() and d.parent.is_dir() and not any(d.parent.iterdir()):
        d.parent.rmdir()   # exports/<course>/ (before 2.0); a course folder's Examens/ stays
    return {"ok": True, "trash_id": tid}


@app.get("/api/exports/{course}/{folder}/{stem}.docx")
def get_export_docx(course: str, folder: str, stem: str):
    """The Word version of one PDF of a generated exam."""
    d = _export_folder(lib(), course, folder)
    tex = (d / "tex" / f"{stem}.tex").resolve()
    if tex.parent != (d / "tex").resolve() or not tex.is_file():
        raise HTTPException(404, "Pas de version Word de ce document")
    if not desktop_mode():
        return _docx_response(_docx(tex), f"{stem}.docx")
    saved = _save_docx(d / f"{stem}.docx", tex)
    return _docx_response(saved.read_bytes(), saved.name, saved)


@app.get("/api/exports/{course}/{folder}/{name}")
def get_export(course: str, folder: str, name: str):
    L = lib()
    d = _export_folder(L, course, folder)
    p = (d / name).resolve()
    if p.parent != d or not p.is_file():
        raise HTTPException(404)
    # inline: the PDF opens in a browser tab; its real name is kept when the teacher saves it
    return FileResponse(p, media_type="application/pdf", filename=p.name, content_disposition_type="inline")


@app.post("/api/open")
def open_path(payload: dict[str, str] = Body(...)) -> dict[str, bool]:
    """Desktop only: open a file or folder with the OS."""
    if not desktop_mode():
        raise HTTPException(403, "Disponible seulement dans l'application de bureau")
    L = lib()
    p = Path(payload["path"]).resolve()
    allowed = (L.root.resolve(), L.exports_dir.resolve())
    if not any(p == a or a in p.parents for a in allowed):
        raise HTTPException(403)
    if payload.get("reveal") and p.is_file():
        p = p.parent
    open_with_os(str(p))
    return {"ok": True}


# ------------------------------------------------------------------ course plans (calendar + day-to-day plan)
@app.exception_handler(PL.PlanError)
async def _plan_error(_, exc: PL.PlanError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


def _plans() -> PL.PlanStore:
    return PL.PlanStore(lib().root)


def _calendar_summary(c: PL.Calendar, cfg: dict[str, Any]) -> dict[str, Any]:
    return {"code": c.code, "title": c.title, "start": c.start.isoformat(), "end": c.end.isoformat(),
            "session": c.session or session_code(c.start, cfg.get("sessions"))}


@app.get("/api/calendars")
def list_calendars() -> list[dict[str, Any]]:
    st, cfg, out = _plans(), lib().config, []
    for code in st.calendar_codes():
        try:
            out.append(_calendar_summary(st.calendar(code), cfg))
        except (PL.PlanError, ValueError, OSError) as exc:
            out.append({"code": code, "error": str(exc)})
    return out


@app.get("/api/calendars/{code}")
def get_calendar(code: str) -> dict[str, Any]:
    try:
        c = _plans().calendar(code)
    except FileNotFoundError:
        raise HTTPException(404, "Calendrier introuvable") from None
    return {"code": c.code, **c.to_dict()}


@app.put("/api/calendars/{code}")
def put_calendar(code: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    c = PL.Calendar.from_dict(PL.check_code(code, "Calendrier"), payload)
    _plans().save_calendar(c)
    return {"code": c.code, **c.to_dict()}


@app.delete("/api/calendars/{code}")
def delete_calendar(code: str) -> dict[str, Any]:
    st = _plans()
    used = [f"{c}/{n}" for c, n in st.plan_ids() if _plan_calendar(st, c, n) == code]
    if used:
        raise HTTPException(409, "Ce calendrier sert aux plans : " + ", ".join(used))
    tid = _to_trash("calendar", f"Calendrier : {code}", [("root", st.calendars_dir / f"{PL.check_code(code, 'Calendrier')}.yaml")])
    return {"deleted": tid is not None, "trash_id": tid}


def _plan_calendar(st: PL.PlanStore, course: str, name: str) -> str:
    try:
        return st.plan(course, name).calendar
    except (PL.PlanError, ValueError, OSError):
        return ""


def _adopt_labs(plan: PL.CoursePlan, st: PL.PlanStore, shared: dict[str, LB.SharedLab]) -> bool:
    """In a team, a lab linked from a colleague's bank (or my own) is copied into the team's, where every member
    sees it. Returns whether the plan changed."""
    store, done = LB.LabStore(st.plans_dir.parent), {}
    for s in plan.sessions:
        if s.lab and s.lab in shared:
            if s.lab not in done:
                done[s.lab] = LB.copy_to(store, shared[s.lab])
            s.lab = done[s.lab]
    return bool(done)


def _adopt_questions(quiz: "QZ.Quiz", team: Library) -> bool:
    """The same for the questions of a quiz."""
    view = sharing.SharedLibrary(team, auth.current_user.get())  # type: ignore[arg-type]
    done: dict[str, str] = {}
    for item in quiz.items:
        if sharing.split_shared_id(item.question):
            if item.question not in done:
                try:
                    done[item.question] = sharing.copy_to_own(view, item.question)
                except auth.AuthError:
                    continue   # no longer shared: the quiz says so
            item.question = done[item.question]
    return bool(done)


@app.get("/api/plans")
def list_plans() -> list[dict[str, Any]]:
    st, out = _plans(), []
    shares = _my_share_map()
    letters = lib().config.get("sessions")
    sessions: dict[str, str] = {}   # calendar -> session code, e.g. A26
    for course, name in st.plan_ids():
        try:
            p = st.plan(course, name)
            if p.calendar not in sessions:
                try:
                    c = st.calendar(p.calendar)
                    sessions[p.calendar] = c.session or session_code(c.start, letters)
                except (PL.PlanError, ValueError, OSError):
                    sessions[p.calendar] = ""
            out.append({"course": course, "name": name, "calendar": p.calendar, "title": p.title, "group": p.group,
                        "session": sessions[p.calendar], "teachers": [g.teacher or p.teacher for g in p.groups],
                        "groups": p.group_codes, "n_sessions": len(p.sessions), "my_share": shares.get(sharing.course_target(course, name))})
        except (PL.PlanError, ValueError, OSError) as exc:
            out.append({"course": course, "name": name, "error": str(exc)})
    return out


@app.get("/api/plans/{course}/{name}")
def get_plan(course: str, name: str) -> dict[str, Any]:
    try:
        p = _plans().plan(course, name)
    except FileNotFoundError:
        raise HTTPException(404, "Plan introuvable") from None
    out = {"course": p.course, "name": p.name, **p.to_dict(as_groups=True)}
    try:
        out["folder"] = _course_dir(p, _plans().calendar(p.calendar)).relative_to(own_lib().exports_dir).as_posix()
    except (OSError, PL.PlanError, ValueError):
        pass
    return out


@app.put("/api/plans/{course}/{name}")
def put_plan(course: str, name: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    p = PL.CoursePlan.from_dict(course, name, payload)
    st = _plans()
    try:
        st.calendar(p.calendar)
    except FileNotFoundError:
        raise HTTPException(422, f"Calendrier introuvable : {p.calendar}") from None
    if TM.current.get():
        _adopt_labs(p, st, _shared_labs())
    st.save_plan(p)
    try:  # the course folder <teacher>/<session>/<course>/ is made with the échéancier
        _course_dir(p, st.calendar(p.calendar), create=True)
    except (OSError, PL.PlanError, ValueError):
        pass
    return {"course": p.course, "name": p.name, **p.to_dict(as_groups=True)}


@app.post("/api/plans/{course}/{name}/folder")
def plan_folder(course: str, name: str) -> dict[str, str]:
    """Make (if needed) and give the course folder: <teacher>/<session>/<course>/ with Examens, Echeancier,
    Laboratoires, Quiz and Moodle. The desktop app opens it."""
    st = _plans()
    p = st.plan(course, name)
    d = _course_dir(p, st.calendar(p.calendar), create=True)
    return {"path": str(d), "relative": d.relative_to(own_lib().exports_dir).as_posix()}


@app.delete("/api/plans/{course}/{name}")
def delete_plan(course: str, name: str) -> dict[str, Any]:
    tid = _to_trash("plan", f"Échéancier : {course} · {name}", [("root", _plans().plan_path(course, name))])
    deleted = tid is not None
    if deleted and owns_shares():
        sharing.unshare_question(auth.current_user.get(), sharing.course_target(course, name))  # type: ignore[arg-type]
    return {"deleted": deleted, "trash_id": tid}


def _plan_and_calendar(payload: dict[str, Any]) -> tuple[PL.CoursePlan, PL.Calendar]:
    """A plan as edited on screen (maybe unsaved) and its calendar (as edited, or the saved one)."""
    pd = payload.get("plan") or {}
    plan = PL.CoursePlan.from_dict(pd.get("course") or "", pd.get("name") or "plan", pd)
    cd = payload.get("calendar")
    if cd:
        cal = PL.Calendar.from_dict(PL.check_code(cd.get("code") or plan.calendar, "Calendrier"), cd)
    else:
        try:
            cal = _plans().calendar(plan.calendar)
        except FileNotFoundError:
            raise HTTPException(422, f"Calendrier introuvable : {plan.calendar}") from None
    return plan, cal


def _group_view(plan: PL.CoursePlan, payload: dict[str, Any]) -> PL.CoursePlan:
    """The plan as the group chosen on screen sees it (`group` in the request; default: the first group)."""
    return plan.for_group(str(payload.get("group") or ""))


@app.post("/api/plans/schedule")
def plan_schedule(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    plan, cal = _plan_and_calendar(payload)
    view = _group_view(plan, payload)
    code = session_code(cal.start, lib().config.get("sessions"))
    labs = _lab_index()
    out = PL.schedule_payload(cal, view, code, labs=labs)
    out["group"] = view.group
    # the other groups follow the same sessions on other days: say when one of them runs out of periods
    groups = []
    for v in plan.views():
        warns = out["warnings"] if v.group == view.group else PL.schedule_payload(cal, v, code, labs=labs)["warnings"]
        groups.append({"code": v.group, "warnings": len(warns)})
        if v.group != view.group:
            out["warnings"] += [f"Groupe {v.group} : {w}" for w in warns if not w.startswith("Laboratoire introuvable")]
    out["groups"] = groups
    return out


@app.post("/api/plans/pdf")
def plan_pdf(request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """Compile the day-to-day plan; the PDF is served like a question preview. `version`: « etudiant » (default:
    each class links its slides as a PDF) or « enseignant » (links the presentations)."""
    plan, cal = _plan_and_calendar(payload)
    version = "enseignant" if payload.get("version") == "enseignant" else "etudiant"
    link = _slide_link(plan.course, version, request, link_expiry(cal))
    plan = _group_view(plan, payload)
    L = lib()
    cfg = L.config
    info = (cfg.get("courses") or {}).get(plan.course) or {}
    from .generate import printed_code
    plan_for_pdf = PL.CoursePlan(**{**plan.__dict__, "course": printed_code(plan.course, cfg)})
    tex = PL.plan_tex(cal, plan_for_pdf, session_code(cal.start, cfg.get("sessions")),
                      course_title=str(info.get("full_title") or info.get("title") or ""), labs=_lab_index(),
                      slide_link=link)
    pid = uuid.uuid4().hex
    wd = _PREVIEWS / _user_key() / pid
    lcfg = cfg.get("latex") or {}
    LX.compile_tex(tex, wd, "apercu", engine=lcfg.get("engine", "pdflatex"), engine_path=lcfg.get("path", ""), runs=2)
    return {"pdf": pid}


# ------------------------------------------------------------------ lab bank
@app.exception_handler(LB.LabError)
async def _lab_error(_, exc: LB.LabError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


def _labs() -> LB.LabStore:
    return LB.LabStore(lib().root)


def _shared_labs() -> dict[str, LB.SharedLab]:
    return LB.shared_with(auth.current_user.get(), _labs()) if sharing_on() else {}


def _lab_index() -> dict[str, LB.Lab]:
    """Every lab the teacher can link from an échéancier: their own, then colleagues' (suffixed ids)."""
    own, _ = _labs().all()
    out: dict[str, LB.Lab] = {lab.id: lab for lab in own}
    out.update({nid: sl.lab for nid, sl in _shared_labs().items()})
    return out


def _lab_share_map() -> dict[str, str]:
    m = _my_share_map()
    return {k[4:]: v for k, v in m.items() if k.startswith("lab:")} | ({"*": m["*"]} if "*" in m else {})


def _lab_payload(lab: LB.Lab, shared: LB.SharedLab | None = None, shares: dict[str, str] | None = None) -> dict[str, Any]:
    d = lab.full()
    if shared:
        d.update({"shared_by": shared.owner_name, "read_only": True})
    elif shares is not None:
        d["my_share"] = shares.get(lab.id) or shares.get("*")
    return d


def _get_lab(lab_id: str) -> tuple[LB.Lab, LB.SharedLab | None]:
    if LB.split_shared(lab_id):
        sl = _shared_labs().get(lab_id)
        if not sl:
            raise HTTPException(404, "Laboratoire introuvable")
        return sl.lab, sl
    try:
        return _labs().get_id(lab_id), None
    except FileNotFoundError:
        raise HTTPException(404, "Laboratoire introuvable") from None


@app.get("/api/labs")
def list_labs(course: str | None = None, scope: str = "mine") -> dict[str, Any]:
    """scope: mine (default) | shared (colleagues' labs shared with me) | all."""
    items: list[dict[str, Any]] = []
    errors: dict[str, str] = {}
    if scope in {"mine", "all"}:
        own, errors = _labs().all(course)
        shares = _lab_share_map()
        items += [{**lab.summary(), "my_share": shares.get(lab.id) or shares.get("*")} for lab in own]
    if scope in {"shared", "all"}:
        items += [{**sl.lab.summary(), "shared_by": sl.owner_name, "read_only": True}
                  for sl in _shared_labs().values() if not course or sl.lab.course == course]
    items.sort(key=lambda x: (x["course"], x["number"] if x["number"] is not None else 999, x["title"].lower()))
    return {"items": items, "errors": errors}


@app.get("/api/labs/{course}/{name}")
def get_lab(course: str, name: str) -> dict[str, Any]:
    lab, shared = _get_lab(f"{course}/{name}")
    return _lab_payload(lab, shared, _lab_share_map())


def _lab_from_payload(p: dict[str, Any]) -> LB.Lab:
    return LB.Lab.from_dict(p.get("course", ""), p.get("name", ""), p.get("meta") or {}, p.get("body", ""))


@app.put("/api/labs")
def save_lab(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    lab = _lab_from_payload(payload)
    if LB.split_shared(lab.id):
        raise HTTPException(403, "Laboratoire partagé : copiez-le dans votre banque pour le modifier.")
    st = _labs()
    old_id = payload.get("original_id") or ""
    if old_id != lab.id and st.path(lab.course, lab.name).exists() and not payload.get("overwrite"):
        raise HTTPException(409, f"Un laboratoire {lab.id} existe déjà")
    st.save(lab)
    if old_id and old_id != lab.id and not LB.split_shared(old_id):
        c, _, n = old_id.partition("/")
        try:
            st.delete(c, n)
        except LB.LabError:
            pass
        if owns_shares():
            auth.store().x("UPDATE shares SET target = ? WHERE owner_id = ? AND target = ?",
                           (f"lab:{lab.id}", auth.current_user.get().id, f"lab:{old_id}"))  # type: ignore[union-attr]
    return _lab_payload(st.get(lab.course, lab.name), None, _lab_share_map())


@app.delete("/api/labs/{course}/{name}")
def delete_lab(course: str, name: str) -> dict[str, Any]:
    if LB.split_shared(f"{course}/{name}"):
        raise HTTPException(403, "Laboratoire partagé : seul son auteur peut le supprimer.")
    y = _labs().path(course, name)
    tid = _to_trash("lab", f"Laboratoire : {course} · {name}", [("root", y), ("root", y.with_suffix(".tex"))])
    if tid is None:
        raise HTTPException(404, "Laboratoire introuvable")
    if y.parent.exists() and not any(y.parent.iterdir()):
        y.parent.rmdir()
    if owns_shares():
        auth.store().x("DELETE FROM shares WHERE owner_id = ? AND target = ?",
                       (auth.current_user.get().id, f"lab:{course}/{name}"))  # type: ignore[union-attr]
    return {"deleted": f"{course}/{name}", "trash_id": tid}


@app.post("/api/labs/copy")
def copy_lab(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """Copy a lab a colleague shared into my bank."""
    sl = _shared_labs().get(str(payload.get("id") or ""))
    if not sl:
        raise HTTPException(404, "Laboratoire partagé introuvable")
    return {"id": LB.copy_to(_labs(), sl)}


def _compile_lab(lab: LB.Lab, ctx: LB.LabContext, wd: Path, jobname: str = "apercu",
                 shared: LB.SharedLab | None = None) -> Path:
    L = lib()
    cfg = L.config
    tex = LB.render_tex(L.template("lab.tex", lab.course), lab, ctx, cfg)
    extra = [shared.store.figures_dir] if shared else [sl.store.figures_dir for sl in _shared_labs().values()]
    LB.LabStore(L.root).copy_figures(lab.figures, wd, extra)
    lcfg = cfg.get("latex") or {}
    return LX.compile_tex(tex, wd, jobname, engine=lcfg.get("engine", "pdflatex"), engine_path=lcfg.get("path", ""),
                          runs=2).pdf


@app.post("/api/labs/preview")
def preview_lab(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Compile a lab as edited on screen. Optional: session (A26), number, variant, due_date, lab_date."""
    lab = _lab_from_payload(payload)
    shared = _shared_labs().get(lab.id) if LB.split_shared(lab.id) else None
    problems = lab.problems()
    if [p for p in problems if "accolades" in p.lower() or "documentclass" in p or "begin{document}" in p]:
        return {"pdf": None, "problems": problems}
    o = payload.get("options") or {}
    try:
        ctx = LB.LabContext(
            session=str(o.get("session") or session_code(dt.date.today(), lib().config.get("sessions"))),
            number=int(o["number"]) if o.get("number") not in (None, "") else None,
            variant=o.get("variant") or None, box_text=str(o.get("box_text") or ""),
            due_date=PL.to_date(o["due_date"]) if o.get("due_date") else None,
            lab_date=PL.to_date(o["lab_date"]) if o.get("lab_date") else None)
    except (ValueError, PL.PlanError) as exc:
        raise HTTPException(422, str(exc)) from exc
    pid = uuid.uuid4().hex
    try:
        _compile_lab(lab, ctx, _PREVIEWS / _user_key() / pid, shared=shared)
    except LatexError as exc:
        return {"pdf": None, "problems": problems + [str(exc)], "log": exc.log_excerpt}
    return {"pdf": pid, "problems": problems}


def _plan_lab_contexts(plan: PL.CoursePlan, cal: PL.Calendar) -> list[tuple[LB.Lab, LB.LabContext, LB.SharedLab | None]]:
    """Every linked lab of a plan with what the échéancier says about it (number, dates, box)."""
    sch = PL.build_schedule(cal, plan)
    index = _lab_index()
    shared = _shared_labs()
    code = cal.session or session_code(cal.start, lib().config.get("sessions"))
    out = []
    for lab_id, u in PL.lab_uses(plan, sch).items():
        lab = index.get(lab_id)
        if lab is None:
            raise HTTPException(422, f"Laboratoire introuvable dans la banque : {lab_id}")
        out.append((lab, LB.LabContext(session=code, number=u.number, variant=u.remettre or None,
                                       box_text=u.remettre_text, lab_date=u.lab_date, due_date=u.due_date),
                    shared.get(lab_id)))
    return out


@app.post("/api/plans/lab-pdf")
def plan_lab_pdf(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """One lab of an échéancier, printed with its number, the session code and its due date."""
    plan, cal = _plan_and_calendar(payload)
    plan = _group_view(plan, payload)
    want = str(payload.get("lab") or "")
    for lab, ctx, shared in _plan_lab_contexts(plan, cal):
        if lab.id == want:
            pid = uuid.uuid4().hex
            _compile_lab(lab, ctx, _PREVIEWS / _user_key() / pid, shared=shared)
            return {"pdf": pid, "name": _lab_file_name(lab, ctx, plan)}
    raise HTTPException(404, "Ce laboratoire n'est pas dans l'échéancier")


def _lab_file_name(lab: LB.Lab, ctx: LB.LabContext, plan: PL.CoursePlan) -> str:
    from .generate import printed_code
    n = f"Lab{ctx.number}_" if ctx.number is not None else ""
    title = re.sub(r"[^A-Za-z0-9À-ÿ]+", "_", lab.title).strip("_")
    group = f"_gr{plan.group}" if plan.n_groups > 1 and plan.group else ""  # due dates differ from group to group
    return re.sub(r'[<>:"/\\|?*\s]+', "_", f"{printed_code(plan.course, lib().config)}_{n}{title}_{ctx.session}{group}") + ".pdf"


@app.post("/api/plans/labs.zip")
def plan_labs_zip(payload: dict[str, Any] = Body(...)):
    """All the labs of an échéancier, each with its number, session code and due date, in one ZIP.
    `format`: pdf (default) or docx."""
    word = payload.get("format") == "docx"
    plan, cal = _plan_and_calendar(payload)
    plan = _group_view(plan, payload)
    items = _plan_lab_contexts(plan, cal)
    if not items:
        raise HTTPException(404, "Aucun laboratoire de la banque n'est lié à cet échéancier")
    import zipfile
    from starlette.background import BackgroundTask
    work = Path(tempfile.mkdtemp(prefix="examgen-labs-"))
    tmp = tempfile.NamedTemporaryFile(prefix="examgen-", suffix=".zip", delete=False)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for k, (lab, ctx, shared) in enumerate(items):
                pdf = _compile_lab(lab, ctx, work / str(k), "lab", shared=shared)
                name = _lab_file_name(lab, ctx, plan)
                if word:
                    z.writestr(f"{Path(name).stem}.docx", _docx(pdf.with_suffix(".tex")))
                else:
                    z.write(pdf, name)
        tmp.close()
    except BaseException:
        tmp.close()
        os.unlink(tmp.name)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return FileResponse(tmp.name, media_type="application/zip", filename=f"{plan.course}_{plan.name}_laboratoires{'_word' if word else ''}.zip",
                        background=BackgroundTask(os.unlink, tmp.name))


# ------------------------------------------------------------------ whole courses: duplicate, export, import, share
@app.exception_handler(CP.PackError)
async def _pack_error(_, exc: CP.PackError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


MAX_PACK = 500 * 1024 * 1024   # a course with the slides of every class


def _author() -> str:
    u = auth.current_user.get() if auth.enabled() else None
    return u.name if u else str(lib().config.get("default_professor") or "")


def _build(course: str, name: str) -> bytes:
    try:
        return CP.build_pack(own_lib(), course, name, author=_author())
    except FileNotFoundError:
        raise HTTPException(404, "Échéancier introuvable") from None


@app.post("/api/plans/{course}/{name}/duplicate")
def duplicate_plan(course: str, name: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Same échéancier under a new name, e.g. A26-g2 -> H27-g2 on the H27 calendar."""
    try:
        p = CP.duplicate_plan(own_lib(), course, name, str(payload.get("name") or ""), payload.get("calendar") or None)
    except FileNotFoundError as exc:
        raise HTTPException(404, f"Introuvable : {exc}") from None
    return {"course": p.course, "name": p.name, **p.to_dict(as_groups=True)}


@app.get("/api/plans/{course}/{name}/export")
def export_course(course: str, name: str) -> Response:
    """The course as one .cours file: échéancier, calendar, exam structures, questions, figures, labs, quizzes."""
    data = _build(course, name)
    fname = CP.pack_filename(course, name)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.post("/api/plans/{course}/{name}/export-file")
def export_course_file(course: str, name: str) -> dict[str, str]:
    """Desktop: write the .cours file next to the exported exams (the window cannot download files)."""
    data = _build(course, name)
    st = _plans()
    p = st.plan(course, name)
    d = _course_dir(p, st.calendar(p.calendar), create=True)
    p = d / CP.pack_filename(course, name)
    p.write_bytes(data)
    return {"path": str(p), "name": p.name}


async def _read_upload(file: UploadFile) -> bytes:
    chunks, size = [], 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > MAX_PACK:
            raise HTTPException(413, "Fichier trop volumineux (500 Mo au maximum)")
        chunks.append(chunk)
    return b"".join(chunks)


@app.post("/api/course-packs/inspect")
async def inspect_course(file: UploadFile = File(...)) -> dict[str, Any]:
    """What a .cours file holds, and what importing it would do (nothing is written)."""
    pack = CP.read_pack(await _read_upload(file))
    return {"summary": CP.summary(pack), "report": CP.import_pack(own_lib(), pack, dry_run=True)}


@app.post("/api/course-packs/import")
async def import_course(file: UploadFile = File(...), name: str = Form(""), replace_exams: bool = Form(False)) -> dict[str, Any]:
    pack = CP.read_pack(await _read_upload(file))
    return CP.import_pack(own_lib(), pack, name=name.strip() or None, replace_exams=replace_exams)


def _require_sharing() -> auth.User:
    if not sharing_on():
        raise HTTPException(404, "Le partage est disponible dans l'application web avec une banque par enseignant.")
    return auth.current_user.get()  # type: ignore[return-value]


def _shared_source(owner_id: int, course: str, name: str) -> tuple[auth.User, Library]:
    me = _require_sharing()
    if not sharing.can_see(me, owner_id, sharing.course_target(course, name)):
        raise HTTPException(404, "Cours partagé introuvable")
    owner = auth.store().user_by_id(owner_id)
    if not owner:
        raise HTTPException(404, "Cours partagé introuvable")
    return owner, sharing.owner_library(owner)


@app.get("/api/shared-courses")
def list_shared_courses() -> list[dict[str, Any]]:
    """Courses colleagues shared with me (an échéancier and what it uses)."""
    me = _require_sharing()
    out = []
    for owner, course, name in sharing.shared_courses(me):
        st = PL.PlanStore(sharing.owner_library(owner).root)
        try:
            p = st.plan(course, name)
        except (FileNotFoundError, PL.PlanError, ValueError, OSError):
            continue  # deleted or broken since it was shared
        try:
            c = st.calendar(p.calendar)
            cal = {"code": c.code, "title": c.title, "start": c.start.isoformat()}
        except (FileNotFoundError, PL.PlanError, ValueError, OSError):
            cal = {"code": p.calendar}
        out.append({"owner_id": owner.id, "owner": owner.name, "course": course, "name": name, "title": p.title,
                    "group": p.group, "groups": p.group_codes, "calendar": cal, "n_sessions": len(p.sessions)})
    return out


@app.get("/api/shared-courses/{owner_id}/{course}/{name}")
def get_shared_course(owner_id: int, course: str, name: str) -> dict[str, Any]:
    """Read-only view: the échéancier, its calendar and what a copy would bring."""
    owner, L = _shared_source(owner_id, course, name)
    st = PL.PlanStore(L.root)
    p = st.plan(course, name)
    try:
        c = st.calendar(p.calendar)
        cal = {"code": c.code, **c.to_dict()}
    except FileNotFoundError:
        cal = None
    pack = CP.read_pack(CP.build_pack(L, course, name, author=owner.name))
    return {"owner": owner.name, "plan": {"course": p.course, "name": p.name, **p.to_dict(as_groups=True)}, "calendar": cal,
            "summary": CP.summary(pack), "report": CP.import_pack(own_lib(), pack, dry_run=True)}


@app.post("/api/shared-courses/copy")
def copy_shared_course(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Copy a colleague's course into my bank, to adapt it. Their files are never changed."""
    try:
        owner_id = int(payload.get("owner_id"))
    except (TypeError, ValueError):
        raise HTTPException(400, "owner_id invalide") from None
    course, name = str(payload.get("course") or ""), str(payload.get("name") or "")
    owner, L = _shared_source(owner_id, course, name)
    pack = CP.read_pack(CP.build_pack(L, course, name, author=owner.name))
    return CP.import_pack(own_lib(), pack, name=str(payload.get("new_name") or "").strip() or None,
                          replace_exams=bool(payload.get("replace_exams")))


# ------------------------------------------------------------------ co-teaching teams (teams.py)
def _require_teams() -> auth.User:
    user = auth.current_user.get()
    if not TM.available() or user is None:
        raise HTTPException(404, "Les équipes sont disponibles dans l'application web avec une banque par enseignant.")
    return user


def _fill_team(team_id: int, mine: Library, course: str, name: str, user: auth.User) -> None:
    """Copy a course from the teacher's bank into the team's new library: everything a .cours file holds, plus the
    settings, homework structures, aide-mémoire, plan de cours and LaTeX templates that go with it."""
    pack = CP.read_pack(CP.build_pack(mine, course, name, author=user.name))
    shared_labs = _shared_labs()
    cfg = mine.config
    keep = {k: v for k, v in cfg.items() if k not in {"backup", "exports_folder", "courses", "professors", "default_professor"}}
    names = [m["name"] for m in TM.members(team_id)]
    team = Library(TM.root(team_id))
    team.save_config({**keep, "setup_done": True, "courses": {c: v for c, v in (cfg.get("courses") or {}).items() if c == course},
                      "professors": names, "default_professor": user.name})
    team.ensure()
    copies = [Path("exams") / course, Path("formulas") / course, Path("plans_de_cours") / f"{course}.yaml",
              Path("plans_de_cours") / "modeles", Path("templates")]
    copies += [Path("formulas") / f"{c}.tex" for c in mine.course_sources(course)]
    if cfg.get("logo"):
        copies.append(Path("figures") / Path(str(cfg["logo"])).name)
    for rel in copies:
        src, dest = mine.root / rel, team.root / rel
        if src.is_dir():
            shutil.copytree(src, dest, dirs_exist_ok=True)
        elif src.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    CP.import_pack(team, pack, name=name)
    st = PL.PlanStore(team.root)
    plan = st.plan(course, name)
    plan.teacher = plan.teacher or _plan_teacher(plan)
    _adopt_labs(plan, st, shared_labs)
    st.save_plan(plan)
    quizzes = QZ.QuizStore(team.root)
    for p in sorted((team.root / "quizzes" / course).glob("*.yaml")):
        try:
            q = quizzes.get(course, p.stem)
        except (QZ.QuizError, ValueError, OSError):
            continue
        if _adopt_questions(q, team):
            quizzes.save(q)


@app.get("/api/teams/people")
def team_people() -> dict[str, Any]:
    """Approved colleagues a teacher can invite."""
    return {"users": sharing.directory(_require_teams())}


@app.post("/api/teams")
def create_team(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """{name, course, plan, user_ids, remove_mine}: a team that starts from one of my échéanciers. `remove_mine`:
    my own échéancier goes to my trash, so the course is in one place only."""
    user = _require_teams()
    if TM.current.get():
        raise HTTPException(400, "Créez l'équipe à partir de votre propre banque.")
    course, name = str(payload.get("course") or ""), str(payload.get("plan") or "")
    ids = payload.get("user_ids") or []
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
        raise HTTPException(400, "Liste d'utilisateurs invalide")
    if not _plans().plan_path(course, name).is_file():
        raise HTTPException(404, "Échéancier introuvable dans votre banque")
    tid = TM.create(user, payload.get("name"), ids)
    try:
        _fill_team(tid, own_lib(), course, name, user)
    except Exception:
        auth.store().x("DELETE FROM teams WHERE id = ?", (tid,))
        shutil.rmtree(TM.root(tid), ignore_errors=True)
        raise
    trash = delete_plan(course, name)["trash_id"] if payload.get("remove_mine") else None
    return {"team": TM.view(tid, user), "course": course, "plan": name, "trash_id": trash}


@app.put("/api/teams/{team_id}")
def update_team(team_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """{name?, members?: [{id, role}]}, by a person in charge."""
    user = _require_teams()
    TM.view(team_id, user)
    if not TM.can_manage(team_id, user):
        raise HTTPException(403, "Seul un responsable de l'équipe peut la modifier.")
    people = payload.get("members")
    if people is not None and not (isinstance(people, list) and all(isinstance(p, dict) for p in people)):
        raise HTTPException(400, "Liste de membres invalide")
    TM.update(team_id, payload.get("name"), people)
    return {"team": TM.view(team_id, user) if TM.is_member(team_id, user) else None}


@app.post("/api/teams/{team_id}/leave")
def leave_team(team_id: int) -> dict[str, bool]:
    user = _require_teams()
    TM.view(team_id, user)
    if len(TM.members(team_id)) <= 1:
        raise HTTPException(400, "Vous êtes la dernière personne de l'équipe : supprimez-la plutôt.")
    TM.leave(team_id, user)
    return {"ok": True}


@app.delete("/api/teams/{team_id}")
def delete_team(team_id: int) -> dict[str, bool]:
    user = _require_teams()
    TM.view(team_id, user)
    if not TM.can_manage(team_id, user):
        raise HTTPException(403, "Seul un responsable de l'équipe peut la supprimer.")
    with _libs_lock:
        _libs.pop(TM.root(team_id), None)
    TM.dissolve(team_id)
    return {"ok": True}


@app.post("/api/teams/{team_id}/copy")
def copy_team_course(team_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Copy one of the team's échéanciers, with what it uses, into my own bank. The team's files do not change."""
    user = _require_teams()
    view = TM.view(team_id, user)
    with TM.use(team_id):
        pack = CP.read_pack(_build(str(payload.get("course") or ""), str(payload.get("plan") or "")))
    pack.manifest["author"] = view["name"]
    with TM.use(0):
        return CP.import_pack(own_lib(), pack)


# ------------------------------------------------------------------ quizzes (Moodle XML)
from . import quiz as QZ  # noqa: E402
from . import ics as ICS  # noqa: E402


@app.exception_handler(QZ.QuizError)
async def _quiz_error(_, exc: QZ.QuizError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


def _quizzes() -> QZ.QuizStore:
    return QZ.QuizStore(lib().root)


def _quiz_links(course: str) -> dict[str, list[dict[str, Any]]]:
    """quiz name -> the échéancier sessions that use it, with their dates."""
    st, out = _plans(), {}
    for c, n in st.plan_ids():
        if c != course:
            continue
        try:
            plan = st.plan(c, n)
            cal = st.calendar(plan.calendar)
        except (PL.PlanError, ValueError, OSError):
            continue
        for slot in QZ.all_quiz_slots(cal, plan):
            out.setdefault(slot.quiz, []).append(_slot_dict(n, slot))
    return out


def _slot_dict(plan_name: str, s: "QZ.QuizSlot") -> dict[str, Any]:
    return {"plan": plan_name, "group": s.group, "session": s.session, "date": s.date.isoformat(), "date_label": PL.date_short_fr(s.date),
            "weekday": s.weekday, "week": s.week, "label": s.label, "topics": s.topics,
            "opens": s.opens.isoformat(timespec="minutes"), "closes": s.closes.isoformat(timespec="minutes")}


def _quiz_summary(q: "QZ.Quiz", links: dict[str, list]) -> dict[str, Any]:
    return {"course": q.course, "name": q.name, "title": q.display_title, "n_questions": len(q.items),
            "sessions": links.get(q.name, [])}


@app.get("/api/quizzes")
def list_quizzes(course: str = Query(...)) -> list[dict[str, Any]]:
    st, links, out = _quizzes(), _quiz_links(course), []
    for c, n in st.names(course):
        try:
            out.append(_quiz_summary(st.get(c, n), links))
        except (QZ.QuizError, PL.PlanError, ValueError, OSError) as exc:
            out.append({"course": c, "name": n, "title": n, "error": str(exc), "n_questions": 0, "sessions": []})
    return out


@app.get("/api/quizzes/{course}/{name}")
def get_quiz(course: str, name: str) -> dict[str, Any]:
    try:
        q = _quizzes().get(course, name)
    except FileNotFoundError:
        raise HTTPException(404, "Quiz introuvable") from None
    return {"course": q.course, "name": q.name, **q.to_dict(), "sessions": _quiz_links(course).get(q.name, [])}


@app.put("/api/quizzes/{course}/{name}")
def put_quiz(course: str, name: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    q = QZ.Quiz.from_dict(course, name, payload)
    if TM.current.get():
        _adopt_questions(q, own_lib())
    _quizzes().save(q)
    attach = payload.get("attach")  # {"plan": "A26-g2", "session": 4}: link the quiz to that session
    if isinstance(attach, dict) and attach.get("plan") is not None and attach.get("session") is not None:
        st = _plans()
        plan = st.plan(course, PL.check_code(attach["plan"]))
        i = int(attach["session"])
        if not 0 <= i < len(plan.sessions):
            raise HTTPException(422, "Séance introuvable")
        for s in plan.sessions:  # one session per quiz in a given échéancier
            if s.extra.get("quiz") == q.name:
                s.extra.pop("quiz")
        plan.sessions[i].extra["quiz"] = q.name
        st.save_plan(plan)
    return get_quiz(course, q.name)


@app.delete("/api/quizzes/{course}/{name}")
def delete_quiz(course: str, name: str) -> dict[str, Any]:
    st = _plans()
    links: list[list[Any]] = []   # [plan, session index]: put back if the quiz is restored
    for c, n in st.plan_ids():  # unlink it from the échéanciers first
        if c != course:
            continue
        try:
            plan = st.plan(c, n)
        except (PL.PlanError, ValueError, OSError):
            continue
        changed = False
        for i, s in enumerate(plan.sessions):
            if s.extra.get("quiz") == name:
                s.extra.pop("quiz")
                links.append([n, i])
                changed = True
        if changed:
            st.save_plan(plan)
    tid = _to_trash("quiz", f"Quiz : {course} · {name}", [("root", _quizzes().path(course, name))],
                    course=course, name=name, links=links)
    return {"deleted": tid is not None, "trash_id": tid}


@app.post("/api/quizzes/suggest")
def suggest_questions(payload: dict[str, Any] = Body(...)) -> list[dict[str, Any]]:
    kinds = ("conceptuel", "developpement") if payload.get("numeric") else ("conceptuel",)
    L = draw_lib(payload) if payload.get("sources") else lib(include_shared=True)
    qs = QZ.suggest(L, str(payload.get("course") or ""), [str(t) for t in payload.get("topics") or []],
                    int(payload.get("n") or 4), kinds=kinds, exclude=set(payload.get("exclude") or []))
    return [q.summary() for q in qs]


@app.post("/api/quizzes/preview")
def preview_quiz(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """The quiz as students will see it in Moodle (HTML with LaTeX for MathJax, images inline)."""
    course = str(payload.get("course") or "")
    q = QZ.Quiz.from_dict(course, payload.get("name") or "apercu", payload)
    L = lib(include_shared=True)
    figs = QZ.M.Figures(L.figures_dir, L.template("preamble.tex"), inline=True, latex_cfg=L.config.get("latex") or {})
    rendered, skipped = QZ.render_quiz(L, q, QZ.M.Builder(figs, tolerance=q.tolerance / 100))
    out = []
    for r, grade in rendered:
        item: dict[str, Any] = {"kind": r.kind, "name": r.name, "html": r.text, "source": r.source, "grade": grade,
                                "note": r.note, "warnings": r.warnings}
        if r.kind == "multichoice":
            item["answers"] = [{"html": a, "correct": f > 0} for f, a in r.answers]
            item["feedback"] = r.feedback
        elif r.kind == "calculated":
            item["formula"] = r.formula
            item["sets"] = len(next(iter(r.datasets.values()), []))
            item["example"] = {w: col[0] for w, col in r.datasets.items()}
            # show the first value set, as one student would see it
            item["html"] = re.sub(r"\{([A-Za-z][\w]*)\}", lambda m: (QZ.M.T.number_text(QZ.M._num(item["example"][m.group(1)]), math_mode=False)
                                  if m.group(1) in item["example"] else m.group(0)), r.text)
        elif r.kind == "numerical":
            item["answer"] = r.answer
        out.append(item)
    return {"questions": out, "skipped": skipped, "intro_html": QZ.intro_html(q.intro)}


def _export_quizzes(course: str, names: list[str], plan: str,
                    group: str = "") -> tuple[list["QZ.Quiz"], dict[str, list["QZ.QuizSlot"]]]:
    """The quizzes to export, and for each one its dates in every group of the échéancier (or the chosen group)."""
    st = _quizzes()
    slots: list[QZ.QuizSlot] = []
    if plan:
        p = _plans().plan(course, PL.check_code(plan))
        cal = _plans().calendar(p.calendar)
        slots = QZ.quiz_slots(cal, p.for_group(group)) if group else QZ.all_quiz_slots(cal, p)
        names = names or list(dict.fromkeys(s.quiz for s in slots))
    names = names or [n for _, n in st.names(course)]
    quizzes = []
    for n in names:
        try:
            quizzes.append(st.get(course, n))
        except FileNotFoundError:
            raise HTTPException(404, f"Quiz introuvable : {n}") from None
    by_quiz: dict[str, list[QZ.QuizSlot]] = {}
    for s in slots:
        by_quiz.setdefault(s.quiz, []).append(s)
    return quizzes, by_quiz


def _category_root(course: str, plan: str) -> str:
    return "top/" + " ".join(x for x in ("Quiz", course, plan) if x)


@app.get("/api/quizzes/{course}/export/report")
def quiz_export_report(course: str, names: str = "", plan: str = "", group: str = "") -> dict[str, Any]:
    """What the Moodle XML file will hold, and the settings to give each quiz activity in Moodle.

    The questions are the same for every group. When the échéancier has several groups, each quiz lists the
    dates of every group: in Moodle, the quiz takes the first group's dates and a group override for each other."""
    quizzes, slots = _export_quizzes(course, [n for n in names.split(",") if n], plan, group)
    rep = QZ.export_moodle(lib(include_shared=True), quizzes, category_root=_category_root(course, plan))
    settings = []
    for q in quizzes:
        per_group = [{"group": s.group, "opens": q.opens or s.opens.isoformat(timespec="minutes"),
                      "closes": q.closes or s.closes.isoformat(timespec="minutes"), "date_label": PL.date_short_fr(s.date),
                      "week": s.week} for s in slots.get(q.name, [])]
        first = per_group[0] if per_group else {"opens": q.opens, "closes": q.closes, "date_label": "", "week": None}
        settings.append({"name": q.name, "title": q.display_title, "category": f"{q.display_title} [{q.name}]",
                         "opens": first["opens"], "closes": first["closes"], "date_label": first["date_label"],
                         "week": first["week"], "groups": per_group if len(per_group) > 1 else [],
                         "intro_html": QZ.intro_html(q.intro), "intro": q.intro})
    return {"questions": rep.questions, "calculated": rep.calculated, "fixed": rep.fixed, "skipped": rep.skipped,
            "warnings": rep.warnings, "category_root": _category_root(course, plan), "quizzes": settings}


@app.get("/api/quizzes/{course}/export/moodle.xml")
def quiz_export_xml(course: str, names: str = "", plan: str = "", group: str = ""):
    quizzes, _ = _export_quizzes(course, [n for n in names.split(",") if n], plan, group)
    infos = {q.name: QZ.intro_html(q.intro) for q in quizzes}
    rep = QZ.export_moodle(lib(include_shared=True), quizzes, category_root=_category_root(course, plan), infos=infos)
    from fastapi.responses import Response
    label = "_".join(x for x in (course, plan or (quizzes[0].name if len(quizzes) == 1 else "")) if x)
    return Response(rep.xml, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="quiz_{label}.xml"'})


@app.post("/api/plans/{course}/{name}/quizzes/auto")
def auto_quizzes(course: str, name: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """Create a « Préparation au cours » quiz for every class session of the échéancier that has none yet."""
    st = _plans()
    plan = st.plan(course, name)
    cal = st.calendar(plan.calendar)
    kinds = tuple(k for k in (payload.get("kinds") or ["theorie"]) if k in PL.KINDS) or ("theorie",)
    made, notes = QZ.build_prep_quizzes(lib(include_shared=True), _quizzes(), cal, plan,
                                        n_questions=max(1, min(10, int(payload.get("n_questions") or 4))),
                                        kinds=kinds, numeric=bool(payload.get("numeric")))
    st.save_plan(plan)
    if TM.current.get():
        for q in made:
            if _adopt_questions(q, own_lib()):
                _quizzes().save(q)
    return {"created": [q.name for q in made], "notes": notes}


def _plan_ics(plan: PL.CoursePlan, cal: PL.Calendar, version: str = "etudiant",
              hand_in_time: dt.time | None = None, request: Request | None = None) -> tuple[str, str]:
    """The échéancier as an .ics (text, file name)."""
    from .generate import printed_code
    quizzes = {}
    for _, n in _quizzes().names(plan.course):
        try:
            quizzes[n] = _quizzes().get(plan.course, n).display_title
        except (QZ.QuizError, OSError, ValueError):
            pass
    cfg = lib().config
    info = (cfg.get("courses") or {}).get(plan.course) or {}
    code = printed_code(plan.course, cfg)
    try:
        body = ICS.plan_ics(cal, plan, quiz_titles=quizzes, version=version, code=code, labs=_lab_index(),
                            course_title=str(info.get("title") or ""), hand_in_time=hand_in_time,
                            slide_link=_slide_link(plan.course, version, request, link_expiry(cal)),
                            sim_links=_sim_links(plan.course, request, link_expiry(cal)))
    except PL.PlanError as exc:
        raise HTTPException(422, str(exc)) from None
    return body, ICS.filename(plan, version, code)


@app.get("/api/plans/{course}/{name}/calendar.ics")
def plan_ics(request: Request, course: str, name: str, version: str = "etudiant", group: str = ""):
    """One group's échéancier for a calendar app (default: the first group). ?version=etudiant (to share
    with the group) or enseignant."""
    st = _plans()
    plan = st.plan(course, name).for_group(group)
    cal = st.calendar(plan.calendar)
    from fastapi.responses import Response
    body, fname = _plan_ics(plan, cal, version, request=request)
    headers = {"Content-Disposition": f'attachment; filename="{fname}"'}
    if desktop_mode():  # the desktop window cannot download files: write it in the course folder
        d = _course_dir(plan, cal, create=True) / "Echeancier"
        d.mkdir(parents=True, exist_ok=True)
        (d / fname).write_text(body, encoding="utf-8", newline="")
        headers["X-Saved-Path"] = quote(str(d / fname))
    return Response(body, media_type="text/calendar; charset=utf-8", headers=headers)


# ------------------------------------------------------------------ slides of each class (PowerPoint -> PDF)
@app.exception_handler(SL.SlidesError)
async def _slides_error(_, exc: SL.SlidesError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


def _slides() -> SL.SlideStore:
    return SL.SlideStore(own_lib().root)


def _owner_id() -> int:
    u = auth.current_user.get() if auth.enabled() else None
    return (-TM.current.get() or u.id) if u else 0   # negative: a team's files (teams.public_root)


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]", "0.0.0.0", "testserver"}


def _base_url(request: Request | None, *, public: bool) -> str | None:
    """The address of the app for links in files: $EXAMGEN_PUBLIC_URL, the « public_url » setting, or the address the
    request came to. Students cannot open a local address (the desktop app): no public link then."""
    set_url = os.environ.get("EXAMGEN_PUBLIC_URL") or str(lib().config.get("public_url") or "")
    if set_url.strip():
        return set_url.strip().rstrip("/")
    if request is None:
        return None
    base = str(request.base_url).rstrip("/")
    if public and (request.url.hostname or "") in _LOCAL_HOSTS:
        return None
    return base


def link_expiry(cal: PL.Calendar) -> dt.date:
    """Student links stop working after the last date of the échéancier (its calendar, finals included)."""
    return max(d for d in (cal.end, cal.finals_end) if d)


def course_link_expiry(course: str, slug: str = "") -> dt.date:
    """The expiry of a link made outside an échéancier (« Lien élèves » of a simulation): the last date of the
    échéanciers of the course that show this simulation, else of any échéancier of the course, else in 6 months."""
    st = _plans()
    ends: list[tuple[bool, dt.date]] = []
    for c, n in st.plan_ids():
        if c != course:
            continue
        try:
            plan = st.plan(c, n)
            end = link_expiry(st.calendar(plan.calendar))
        except (PL.PlanError, ValueError, OSError):
            continue
        ends.append((bool(slug) and any(slug in s.simulations for s in plan.sessions), end))
    using = [e for u, e in ends if u]
    if using or ends:
        return max(using or [e for _, e in ends])
    return dt.date.today() + dt.timedelta(days=183)


def _slides_url(course: str, name: str, request: Request | None, *, public: bool,
                expires: dt.date | None = None) -> str | None:
    if not public and desktop_mode():   # the teacher's own computer: the file itself
        return _slides().path(course, name).resolve().as_uri()
    base = _base_url(request, public=public)
    if not base:
        return None
    if not public:
        team = f"?{TM.PARAM}={TM.current.get()}" if TM.current.get() else ""
        return f"{base}/api/slides/{quote(course)}/{quote(name)}{team}"
    owner = _owner_id()
    token = SL.public_token(auth.base_root(), owner, course, name, expires or course_link_expiry(course))
    return f"{base}/api/public/slides/{owner}/{quote(course)}/{token}/{quote(name)}"


def _slide_link(course: str, version: str, request: Request | None, expires: dt.date | None = None) -> PL.SlideLink:
    """What a séance links to: the presentation for the teacher (its PDF when there is none), the PDF for students."""
    st = _slides()
    teacher = version == "enseignant"

    def link(s: PL.Session) -> tuple[str, str] | None:
        if teacher and st.exists(course, s.slides):
            url = _slides_url(course, s.slides, request, public=False)
            return (url, "Diapositives (PowerPoint)") if url else None
        if st.exists(course, s.slides_pdf):
            url = _slides_url(course, s.slides_pdf, request, public=not teacher, expires=expires)
            return (url, "Diapositives (PDF)") if url else None
        return None
    return link


def _sim_links(course: str, request: Request | None, expires: dt.date | None = None) -> PL.SimLinks:
    """The signed student links of a séance's simulations (its page, else its video), for the .ics."""
    from . import sim_routes as SR, simulations as SM
    st = SM.SimStore(own_lib().root)

    def links(s: PL.Session) -> list[tuple[str, str]]:
        out = []
        for slug in s.simulations:
            try:
                sim = st.get(course, slug)
            except (FileNotFoundError, SM.SimError, ValueError):
                continue
            pub = SR._public_links(sim, request, expires)
            url = pub["page"] or pub["video"]
            if url:
                out.append((url, f"Simulation « {sim.title} »"))
        return out
    return links


def _course_sims(plan: PL.CoursePlan, cal: PL.Calendar) -> tuple[list[CX.SimItem], list[str]]:
    """The simulations of the classes, for Moodle: the self-contained page, else the video."""
    from . import simulations as SM
    st, out, missing = SM.SimStore(own_lib().root), [], []
    sch = PL.build_schedule(cal, plan)
    for r in sch.rows:
        if r.session is None or r.status not in {"class", "final"}:
            continue
        for slug in plan.sessions[r.session].simulations:
            try:
                sim = st.get(plan.course, slug)
            except (FileNotFoundError, SM.SimError, ValueError):
                missing.append(slug)
                continue
            html = st.read(plan.course, slug, "sim.html")
            video = st.best_video(plan.course, slug)
            if html.strip():
                out.append(CX.SimItem(r.date, sim.title, f"{slug}.html", SM.serve_page(html).encode("utf-8")))
            elif video is not None:
                out.append(CX.SimItem(r.date, sim.title, f"{slug}.mp4", video.read_bytes()))
            else:
                missing.append(f"{sim.title} (vidéo pas encore rendue)")
    return out, missing


def _course_slides(plan: PL.CoursePlan, cal: PL.Calendar) -> tuple[list[CX.SlideItem], list[str]]:
    """The slides PDFs of the classes of the échéancier, for Moodle; and the presentations that have no PDF."""
    st, out, missing = _slides(), [], []
    sch = PL.build_schedule(cal, plan)
    for r in sch.rows:
        if r.session is None or r.status not in {"class", "final"}:
            continue
        s = plan.sessions[r.session]
        slot = "Examen final" if r.status == "final" else f"{PL.KIND_SHORT[r.kind]} {r.number}"
        title = s.activity or (s.topics[0] if s.topics else "")
        if st.exists(plan.course, s.slides_pdf):
            out.append(CX.SlideItem(r.date, f"{slot} : {title}" if title else slot, s.slides_pdf,
                                    st.path(plan.course, s.slides_pdf).read_bytes()))
        elif s.slides:
            missing.append(f"{slot} ({s.slides})")
    return out, missing


def _convert_slides(course: str, name: str) -> str:
    st = _slides()
    out = st.path(course, SL.pdf_name(name))
    SL.convert_to_pdf(st.path(course, name), out, converter=SL.find_converter(str(lib().config.get("libreoffice_path") or "")))
    return out.name


@app.post("/api/slides/{course}")
async def upload_slides(course: str, file: UploadFile = File(...), convert: bool = Form(True)) -> dict[str, Any]:
    """Upload the slides of a class into slides/<course>/. A presentation (.pptx…) is converted to PDF with
    LibreOffice when it can be; a PDF is stored as it is (the students' copy, e.g. when LibreOffice is missing).
    A file of the same name replaces the previous version, so the links stay the same."""
    PL.check_code(course, "Cours")
    chunks, size = [], 0
    while chunk := await file.read(1024 * 1024):
        size += len(chunk)
        if size > SL.MAX_BYTES:
            raise HTTPException(413, "Fichier trop volumineux (100 Mo au maximum)")
        chunks.append(chunk)
    saved = _slides().save(course, file.filename or "", b"".join(chunks))
    if not SL.is_presentation(saved.name):
        return {"slides": None, "slides_pdf": saved.name, "converted": False, "warning": None}
    out: dict[str, Any] = {"slides": saved.name, "slides_pdf": None, "converted": False, "warning": None}
    if convert:
        from starlette.concurrency import run_in_threadpool
        try:
            out["slides_pdf"] = await run_in_threadpool(_convert_slides, course, saved.name)
            out["converted"] = True
        except SL.SlidesError as exc:
            out["warning"] = str(exc)
    return out


@app.post("/api/slides/{course}/{name}/convert")
async def convert_slides(course: str, name: str) -> dict[str, Any]:
    """Convert an uploaded presentation to PDF again (after installing LibreOffice, say)."""
    if not _slides().exists(course, name) or not SL.is_presentation(name):
        raise HTTPException(404, "Présentation introuvable")
    from starlette.concurrency import run_in_threadpool
    return {"slides_pdf": await run_in_threadpool(_convert_slides, course, name), "converted": True}


_SLIDE_TYPES = {".pdf": "application/pdf", ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                ".ppsx": "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
                ".ppt": "application/vnd.ms-powerpoint", ".pps": "application/vnd.ms-powerpoint",
                ".odp": "application/vnd.oasis.opendocument.presentation", ".key": "application/vnd.apple.keynote"}


def _slide_response(p: Path) -> FileResponse:
    ext = p.suffix.lower()
    return FileResponse(p, media_type=_SLIDE_TYPES.get(ext, "application/octet-stream"), filename=p.name,
                        content_disposition_type="inline" if ext == ".pdf" else "attachment")


@app.get("/api/slides/{course}/{name}")
def get_slides(course: str, name: str):
    """The teacher's own file (presentation or PDF)."""
    try:
        p = _slides().path(course, name)
    except (SL.SlidesError, ValueError):
        raise HTTPException(404) from None
    if not p.is_file():
        raise HTTPException(404, "Diapositives introuvables")
    return _slide_response(p)


@app.get("/api/public/slides/{owner}/{course}/{token}/{name}")
def get_public_slides(owner: int, course: str, token: str, name: str):
    """The PDF of a class's slides, for students: no account, but a link signed by the server. Presentations are
    never served here."""
    try:
        SL.check_name(name)
        PL.check_code(course, "Cours")
    except (SL.SlidesError, ValueError):
        raise HTTPException(404) from None
    if not name.lower().endswith(".pdf") or not SL.check_token(auth.base_root(), owner, course, name, token):
        raise HTTPException(404)
    if owner:
        if not auth.enabled():
            raise HTTPException(404)
        found = TM.public_root(owner)
        if found is None:
            raise HTTPException(404)
        root = found
    else:
        if auth.enabled():
            raise HTTPException(404)
        root = Path(os.environ.get("EXAM_APP_HOME") or Library().root).expanduser()
    p = SL.SlideStore(root).path(course, name)
    if not p.is_file():
        raise HTTPException(404)
    resp = _slide_response(p)
    resp.headers["Cache-Control"] = "public, max-age=300"
    return resp


# ------------------------------------------------------------------ the whole course for Moodle (.mbz)
from . import course_export as CX  # noqa: E402
from . import moodle as MD  # noqa: E402
from . import texhtml as TH  # noqa: E402


def _box_html(lab: LB.Lab, ctx: LB.LabContext, cfg: dict[str, Any]) -> tuple[str, str, dt.time | None]:
    """What students hand in for a lab: (short name, box text as HTML, time read from the text)."""
    if ctx.variant == LB.NO_BOX:
        return "", "", None
    text = ctx.box_text.strip()
    v = lab.variant(ctx.variant)
    if not text:
        text = v.text.strip() if v else ""
    if not text:
        return "", "", None
    fields = {"date_remise": CX.day_long(ctx.due_date) if ctx.due_date else "(date à venir)",
              "date_labo": CX.day_long(ctx.lab_date) if ctx.lab_date else "(date à venir)",
              "numero": str(ctx.number if ctx.number is not None else lab.number or ""),
              "titre": PL.tex_escape(lab.title), "session": PL.tex_escape(ctx.session),
              "cours": PL.tex_escape(LB.course_label(lab.course, cfg))}
    tex = re.sub(r"<<(\w+)>>", lambda m: fields.get(m.group(1), m.group(0)), text)
    conv = TH.Converter(value=lambda n: n, fpeval=lambda e, o: e)
    try:
        body = conv.convert(tex)
    except Exception:  # noqa: BLE001 - a box that does not convert still gets a plain description
        body = f"<p>{CX._e(tex)}</p>"
    name = (v.name if v and not ctx.box_text.strip() else "") or lab.box_title or LB.DEFAULT_BOX_TITLE
    return name, body, CX.time_in_text(text)


def _course_labs(plan: PL.CoursePlan, cal: PL.Calendar, work: Path) -> list[CX.LabItem]:
    cfg = lib().config
    out = []
    for k, (lab, ctx, shared) in enumerate(_plan_lab_contexts(plan, cal)):
        try:
            pdf = _compile_lab(lab, ctx, work / f"lab{k}", "lab", shared=shared).read_bytes()
        except LatexError:
            pdf = None
        what, html, t = _box_html(lab, ctx, cfg)
        marked = lab.for_variant(ctx.variant)   # the grid of the « travail à remettre » this échéancier asks for
        out.append(CX.LabItem(ctx.number, lab.title, ctx.lab_date, ctx.due_date, pdf, _lab_file_name(lab, ctx, plan),
                              what, html, t, LB.grid_html(marked), marked.grid_total or None))
    return out


def _course_quizzes(plan: PL.CoursePlan, cal: PL.Calendar) -> list[CX.QuizItem]:
    L = lib(include_shared=True)
    figs = MD.Figures(L.figures_dir, L.template("preamble.tex"), latex_cfg=L.config.get("latex") or {})
    out, seen = [], set()
    for s in QZ.quiz_slots(cal, plan):
        if s.quiz in seen:
            continue
        seen.add(s.quiz)
        try:
            q = _quizzes().get(plan.course, s.quiz)
        except FileNotFoundError:
            out.append(CX.QuizItem(s.quiz, s.quiz, "", [], None, None, s.date, ["quiz introuvable"]))
            continue
        rendered, skipped = QZ.render_quiz(L, q, MD.Builder(figs, tolerance=q.tolerance / 100))
        opens = QZ._when(q.opens) if q.opens else s.opens
        closes = QZ._when(q.closes) if q.closes else s.closes
        out.append(CX.QuizItem(q.name, q.display_title, QZ.intro_html(q.intro), rendered, opens, closes, s.date, skipped))
    return out


def _plan_pdf_bytes(plan: PL.CoursePlan, cal: PL.Calendar, wd: Path, request: Request | None = None) -> bytes | None:
    from .generate import printed_code
    cfg = lib().config
    info = (cfg.get("courses") or {}).get(plan.course) or {}
    plan_for_pdf = PL.CoursePlan(**{**plan.__dict__, "course": printed_code(plan.course, cfg)})
    tex = PL.plan_tex(cal, plan_for_pdf, session_code(cal.start, cfg.get("sessions")),
                      course_title=str(info.get("full_title") or info.get("title") or ""), labs=_lab_index(),
                      slide_link=_slide_link(plan.course, "etudiant", request, link_expiry(cal)))
    lcfg = cfg.get("latex") or {}
    try:
        return LX.compile_tex(tex, wd, "echeancier", engine=lcfg.get("engine", "pdflatex"),
                              engine_path=lcfg.get("path", ""), runs=2).pdf.read_bytes()
    except LatexError:
        return None


@app.post("/api/plans/moodle-course")
def plan_moodle_course(request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """The whole course as a Moodle backup (.mbz): weeks, Échéancier, labs and their assignments, quizzes, exams.
    Returns a report and an id; the file is then downloaded from /api/moodle-course/<id>.mbz."""
    plan, cal = _plan_and_calendar(payload)
    plan = _group_view(plan, payload)   # one Moodle course per group: its dates, its rooms
    opts = CX.Options.from_dict(payload.get("options"))
    from .generate import printed_code
    L = lib()
    cfg = L.config
    info = (cfg.get("courses") or {}).get(plan.course) or {}
    code = session_code(cal.start, cfg.get("sessions"))
    session = cal.session or code
    pid = uuid.uuid4().hex
    wd = _PREVIEWS / _user_key() / pid
    wd.mkdir(parents=True, exist_ok=True)
    warnings = []
    plan_pdf = _plan_pdf_bytes(plan, cal, wd / "plan", request)
    if plan_pdf is None:
        warnings.append("Échéancier : PDF non produit (LaTeX)")
    labs = _course_labs(plan, cal, wd / "labs") if any(s.lab for s in plan.sessions) else []
    quizzes = _course_quizzes(plan, cal)
    teacher = plan.active.teacher or _author()
    ics_body, ics_name = _plan_ics(plan, cal, "etudiant", opts.due_time, request=request)
    slides, missing = _course_slides(plan, cal)
    warnings += [f"Diapositives sans PDF (seul le PDF va dans Moodle) : {x}" for x in missing]
    sims, sims_missing = _course_sims(plan, cal)
    warnings += [f"Simulation introuvable ou sans contenu : {x}" for x in sims_missing]
    backup, rep = CX.build_course(
        cal, plan, session=session, course_title=str(info.get("full_title") or info.get("title") or ""),
        code=printed_code(plan.course, cfg), teacher=teacher, school=str(cfg.get("school") or ""),
        labs=labs, quizzes=quizzes, plan_pdf=plan_pdf, options=opts,
        ics=(ics_name, ics_body.encode()) if opts.calendar_file else None, slides=slides, sims=sims)
    rep.warnings = warnings + rep.warnings
    name = re.sub(r'[<>:"/\\|?*\s]+', "_", f"moodle_{printed_code(plan.course, cfg)}_{session}"
                  + (f"_gr{plan.group}" if plan.group else "")) + ".mbz"
    (wd / "course.mbz").write_bytes(backup.write(filename=name))
    (wd / "name.txt").write_text(name, encoding="utf-8")
    for sub in ("plan", "labs"):
        shutil.rmtree(wd / sub, ignore_errors=True)
    out = {"id": pid, "name": name, "size": (wd / "course.mbz").stat().st_size, "report": rep.to_dict()}
    if desktop_mode():  # the desktop window cannot download files: write it next to the exported exams
        d = _course_dir(plan, cal, create=True) / "Moodle"
        shutil.copy(wd / "course.mbz", d / name)
        out["path"] = str(d / name)
    return out


@app.get("/api/moodle-course/{pid}.mbz")
def get_moodle_course(pid: str):
    if not re.fullmatch(r"[0-9a-f]{32}", pid):
        raise HTTPException(404)
    wd = _PREVIEWS / _user_key() / pid
    if not (wd / "course.mbz").exists():
        raise HTTPException(404, "Sauvegarde expirée : relancez l'export")
    name = (wd / "name.txt").read_text(encoding="utf-8") if (wd / "name.txt").exists() else "course.mbz"
    return FileResponse(wd / "course.mbz", media_type="application/vnd.moodle.backup", filename=name)


# ------------------------------------------------------------------ bank history and trash
def _history_lib() -> Library:
    return own_lib()


@app.get("/api/history/questions/{qid:path}")
def question_history(qid: str) -> list[dict[str, Any]]:
    return _history_lib().question_history(qid)


@app.get("/api/history/snapshot")
def history_snapshot(id: str, version: str, trash: bool = False) -> dict[str, Any]:
    try:
        files = _history_lib().history_snapshot(id, version, trash=trash)
    except KeyError as exc:
        raise HTTPException(404, "Version introuvable") from exc
    return {"id": id, "version": version, "files": files}


@app.post("/api/history/restore")
def history_restore(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    L = _history_lib()
    qid, version, trash = str(payload.get("id") or ""), str(payload.get("version") or ""), bool(payload.get("trash"))
    if trash and not payload.get("overwrite"):
        try:
            L.get(qid)
            raise HTTPException(409, f"Une question {qid} existe déjà dans la banque")
        except KeyError:
            pass
    try:
        L.restore_question(qid, version, trash=trash, author=_author())
    except KeyError as exc:
        raise HTTPException(404, "Version introuvable") from exc
    return _full(L.get(qid))


@app.get("/api/trash")
def list_trash() -> list[dict[str, Any]]:
    return _history_lib().trash()


@app.delete("/api/trash")
def empty_trash(id: str | None = None, version: str | None = None) -> dict[str, int]:
    try:
        return {"deleted": _history_lib().purge_trash(id, version)}
    except KeyError as exc:
        raise HTTPException(404, "Version introuvable") from exc


# ------------------------------------------------------------------ corbeille: everything else that gets deleted
def _trash() -> CB.Trash:
    L = own_lib()
    return CB.Trash(L.root, {"root": L.root, "exports": L.exports_dir})


def _to_trash(kind: str, label: str, paths: list[tuple[str, Path]], **extra: Any) -> str | None:
    """Move what is being deleted to the trash (instead of erasing it). Returns the trash id for « Annuler »."""
    try:
        return _trash().put(kind, label, paths, extra=extra, author=_author())
    except CB.TrashError as exc:
        raise HTTPException(422, str(exc)) from exc


def trash_item(kind: str, label: str, paths: list[tuple[str, Path]], **extra: Any) -> str | None:
    """For the routers (correction, results, simulations)."""
    return _to_trash(kind, label, paths, **extra)


def _private_trash() -> CB.Trash:
    return CB.Trash(private_root(), {"root": private_root()})


def trash_private(kind: str, label: str, paths: list[tuple[str, Path]], **extra: Any) -> str | None:
    """Corrections and marks: in a team, they go to the member's own trash, not to the common one."""
    if not TM.current.get():
        return _to_trash(kind, label, paths, **extra)
    try:
        return _private_trash().put(kind, label, paths, extra=extra, author=_author())
    except CB.TrashError as exc:
        raise HTTPException(422, str(exc)) from exc


def _trash_of(tid: str) -> CB.Trash:
    """The trash that holds an item: the common one, else (in a team) the member's own."""
    if TM.current.get():
        own = _private_trash()
        if own.has(tid):
            return own
    return _trash()


def _after_restore(m: dict[str, Any]) -> None:
    """What a delete undid besides moving files: put it back too."""
    x = m.get("extra") or {}
    if m["kind"] == "quiz" and x.get("links"):
        st = _plans()
        for plan_name, i in x["links"]:
            try:
                plan = st.plan(x["course"], plan_name)
            except (PL.PlanError, ValueError, OSError):
                continue
            if 0 <= i < len(plan.sessions) and not plan.sessions[i].extra.get("quiz"):
                plan.sessions[i].extra["quiz"] = x["name"]
                st.save_plan(plan)
    elif m["kind"] == "pdc_template" and x.get("default"):
        L = lib()
        cfg = L.config
        if not cfg.get("plan_de_cours_template"):
            cfg["plan_de_cours_template"] = x.get("tid", "")
            L.save_config(cfg)


@app.get("/api/corbeille")
def list_corbeille() -> dict[str, Any]:
    items = _trash().items()
    if TM.current.get():
        items = sorted(items + _private_trash().items(), key=lambda m: m["id"], reverse=True)
    return {"items": items, "keep_days": CB.KEEP_DAYS}


@app.post("/api/corbeille/{tid}/restore")
def restore_corbeille(tid: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    try:
        m = _trash_of(tid).restore(tid, overwrite=bool(payload.get("overwrite")))
    except KeyError as exc:
        raise HTTPException(404, "Élément introuvable dans la corbeille") from exc
    except CB.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except CB.TrashError as exc:
        raise HTTPException(422, str(exc)) from exc
    _after_restore(m)
    return {"restored": tid, "kind": m["kind"], "label": m["label"], "extra": m.get("extra") or {}}


@app.delete("/api/corbeille/{tid}")
def purge_corbeille_item(tid: str) -> dict[str, int]:
    try:
        return {"deleted": _trash_of(tid).purge(tid)}
    except KeyError as exc:
        raise HTTPException(404, "Élément introuvable dans la corbeille") from exc


@app.delete("/api/corbeille")
def purge_corbeille() -> dict[str, int]:
    """Empty the whole trash: these items and the deleted questions."""
    mine = _private_trash().purge() if TM.current.get() else 0
    return {"deleted": mine + _trash().purge() + _history_lib().purge_trash()}


# ------------------------------------------------------------------ formula sheets (aide-mémoire)
def _sheet_number(exam: str | None) -> int | str | None:
    return _exam_id(exam) if exam not in (None, "") else None


@app.get("/api/formula-sheets/{course}")
def get_formula_sheet(course: str, exam: str | None = None) -> dict[str, Any]:
    L = lib()
    n = _sheet_number(exam)
    try:
        own_exam = L.formula_sheet_path(course, n).is_file() if n is not None else False
        own_course = L.formula_sheet_path(course).is_file()
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    text = L.formula_sheet(course, n)
    source = "exam" if own_exam else "course" if own_course else ("bank" if text else "")
    return {"course": course, "exam": n, "text": text, "source": source,
            "course_text": L.formula_sheet_path(course).read_text(encoding="utf-8") if own_course else ""}


@app.put("/api/formula-sheets/{course}")
def put_formula_sheet(course: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    L = lib()
    n = _sheet_number(payload.get("exam")) if payload.get("for_exam") else None
    try:
        L.save_formula_sheet(course, str(payload.get("text") or ""), n)
        if payload.get("for_exam") is False and payload.get("exam") not in (None, ""):
            L.save_formula_sheet(course, "", _sheet_number(payload.get("exam")))  # back to the course's sheet
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return get_formula_sheet(course, str(payload.get("exam")) if payload.get("exam") not in (None, "") else None)


@app.post("/api/formula-sheets/preview")
def preview_formula_sheet(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    L = lib()
    course = str(payload.get("course") or "")
    text = str(payload.get("text") or "")
    if re.search(r"\\documentclass|\\begin\{document\}", text):
        raise HTTPException(422, "L'aide-mémoire ne doit pas contenir \\documentclass ni \\begin{document}")
    tex = "\n".join([LX.fill(L.template("preamble.tex", course or None), {"version": "1"}), r"\begin{document}",
                     r"\section*{Aide-mémoire}", text, r"\end{document}"])
    pid = uuid.uuid4().hex
    wd = _PREVIEWS / _user_key() / pid
    lcfg = L.config.get("latex") or {}
    LX.compile_tex(tex, wd, "apercu", engine=lcfg.get("engine", "pdflatex"), engine_path=lcfg.get("path", ""), runs=1)
    return {"pdf": pid}


# ------------------------------------------------------------------ gabarits (LaTeX templates per document type)
from . import doc_templates as DT  # noqa: E402


@app.exception_handler(DT.GabaritError)
async def _gabarit_error(_, exc: DT.GabaritError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/api/gabarits")
def get_gabarits() -> list[dict[str, Any]]:
    return DT.describe(lib().templates_dir)


@app.put("/api/gabarits/{name}")
def put_gabarit(name: str, payload: dict[str, Any] = Body(...)) -> list[dict[str, Any]]:
    DT.save(lib().templates_dir, name, str(payload.get("content") or ""))
    return get_gabarits()


@app.delete("/api/gabarits/{name}")
def reset_gabarit(name: str) -> list[dict[str, Any]]:
    DT.reset(lib().templates_dir, name)
    return get_gabarits()


@app.post("/api/gabarits/apercu")
def preview_gabarit(payload: dict[str, Any] = Body(...)) -> dict[str, str]:
    """Compile a short sample document laid out by the gabarits being edited (`drafts`: {file name: text})."""
    L = lib()
    drafts = {str(k): str(v) for k, v in (payload.get("drafts") or {}).items()}
    tex = DT.preview_tex(str(payload.get("type") or ""), drafts, L.templates_dir, L.config)
    pid = uuid.uuid4().hex
    wd = _PREVIEWS / _user_key() / pid
    lcfg = L.config.get("latex") or {}
    LX.compile_tex(tex, wd, "apercu", engine=lcfg.get("engine", "pdflatex"), engine_path=lcfg.get("path", ""), runs=1)
    return {"pdf": pid}


# ------------------------------------------------------------------ plan de cours and competency
@app.exception_handler(PC.CourseInfoError)
async def _course_info_error(_, exc: PC.CourseInfoError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


def _course_infos() -> PC.CourseInfoStore:
    return PC.CourseInfoStore(lib().root)


def _info_payload(info: PC.CourseInfo) -> dict[str, Any]:
    return {"course": info.course, **info.to_dict(), "total_weight": info.total_weight, "problems": info.problems(),
            "saved": _course_infos().exists(info.course)}


@app.get("/api/plans-de-cours/{course}")
def get_course_info(course: str) -> dict[str, Any]:
    return _info_payload(_course_infos().get(course))


@app.put("/api/plans-de-cours/{course}")
def put_course_info(course: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    info = PC.CourseInfo.from_dict(course, payload)
    # the DM / C / NE tags are changed with PUT /api/courses/{course}/topic-status: keep the saved ones
    info.topic_status = _course_infos().get(course).topic_status
    _course_infos().save(info)
    return _info_payload(info)


@app.post("/api/plans-de-cours/{course}/suggest")
def suggest_course_evaluations(course: str, payload: dict[str, Any] = Body(...)) -> list[dict[str, Any]]:
    """Evaluations read from an échéancier of the course: its exams, labs and quizzes."""
    st = _plans()
    try:
        plan = st.plan(course, PL.check_code(payload.get("plan") or "", "Échéancier"))
    except FileNotFoundError:
        raise HTTPException(404, "Échéancier introuvable") from None
    labs = len({s.lab for s in plan.sessions if s.lab})
    quizzes = sum(1 for s in plan.sessions if s.extra.get("quiz"))
    return [e.to_dict() for e in PC.suggest_evaluations(plan, labs, quizzes)]


@app.post("/api/plans-de-cours/{course}/pdf")
def course_info_pdf(course: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Compile the plan de cours with the dates of one échéancier and its modèle; served like a question preview.
    `info` and `template` (unsaved edits) override the saved course file and modèle, for the previews."""
    L = lib()
    info = PC.CourseInfo.from_dict(course, payload.get("info")) if isinstance(payload.get("info"), dict) else _course_infos().get(course)
    st = _plans()
    try:
        plan = st.plan(course, PL.check_code(payload.get("plan") or "", "Échéancier"))
        cal = st.calendar(plan.calendar)
    except FileNotFoundError:
        raise HTTPException(404, "Échéancier ou calendrier introuvable") from None
    from .generate import printed_code
    cfg = L.config
    if isinstance(payload.get("template"), dict):
        t = payload["template"]
        tpl = PT.builtin() if t.get("id") == PT.BUILTIN_ID else PT.Template.from_dict(PT.slug(t.get("id") or "") or "apercu", t)
    else:
        tpl = _resolve_template(info.template or _s(cfg.get("plan_de_cours_template")))
    pid = uuid.uuid4().hex
    wd = _PREVIEWS / _user_key() / pid
    wd.mkdir(parents=True, exist_ok=True)
    logo = PC.template_logo(tpl, cfg)
    src = L.figures_dir / Path(logo).name if logo else None
    logo_file = None
    if src and src.is_file():
        logo_file = "logo" + src.suffix.lower()
        shutil.copyfile(src, wd / logo_file)
    tex = PC.plan_de_cours_tex(info, cal, plan, cfg, printed_code=printed_code(course, cfg),
                               session=cal.session or session_code(cal.start, cfg.get("sessions")),
                               professors=([g.teacher for g in plan.groups if g.teacher] and plan.group_teachers)
                               or list(cfg.get("professors") or [])[:1], template=tpl, logo_file=logo_file)
    lcfg = cfg.get("latex") or {}
    LX.compile_tex(tex, wd, "apercu", engine=lcfg.get("engine", "pdflatex"), engine_path=lcfg.get("path", ""), runs=2)
    name = f"{printed_code(course, cfg)}_Plan_de_cours_{cal.session or plan.name}.pdf"
    (wd / "name.txt").write_text(name, encoding="utf-8")
    problems = info.problems() + ([] if src is None or logo_file else [f"Logo introuvable : {logo}"])
    return {"pdf": pid, "name": name, "problems": problems, "template": tpl.id}


# ------------------------------------------------------------------ modèles de plan de cours (one per cégep)
@app.exception_handler(PT.TemplateError)
async def _template_error(_, exc: PT.TemplateError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


def _s(v: Any) -> str:
    return str(v or "").strip()


def _templates() -> PT.TemplateStore:
    return PT.TemplateStore(lib().root)


def _resolve_template(tid: str) -> PT.Template:
    """A course's modèle; a modèle deleted since falls back on the built-in one."""
    try:
        return _templates().get(tid)
    except (FileNotFoundError, PT.TemplateError):
        return PT.builtin()


def _tpl_payload(t: PT.Template) -> dict[str, Any]:
    return {"id": t.id, "builtin": t.builtin, **t.to_dict(), "problems": t.problems()}


@app.get("/api/pdc-modeles")
def list_templates() -> dict[str, Any]:
    cfg = lib().config
    default = _s(cfg.get("plan_de_cours_template"))
    store = _templates()
    return {"templates": [_tpl_payload(t) for t in store.list()],
            "default": default if default and store.exists(default) else PT.BUILTIN_ID,
            "placeholders": PT.PLACEHOLDERS, "blocks": PT.BLOCKS}


@app.post("/api/pdc-modeles")
def create_template(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """A new modèle, copied from `from` (the built-in one by default)."""
    store = _templates()
    src = _resolve_template(_s(payload.get("from")))
    name = _s(payload.get("name")) or f"Copie de {src.name}"
    d = {**src.to_dict(), "name": name}
    if src.builtin:
        cfg = lib().config
        d.update(school=_s(cfg.get("school")), logo=_s(cfg.get("logo")))
    t = PT.Template.from_dict(store.free_id(name), d)
    store.save(t)
    return _tpl_payload(t)


@app.get("/api/pdc-modeles/{tid}")
def get_template(tid: str) -> dict[str, Any]:
    try:
        return _tpl_payload(_templates().get(tid))
    except FileNotFoundError:
        raise HTTPException(404, "Modèle introuvable") from None


@app.put("/api/pdc-modeles/{tid}")
def put_template(tid: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    if tid == PT.BUILTIN_ID:
        raise HTTPException(422, "Le modèle de base ne se modifie pas : dupliquez-le pour créer celui de votre cégep")
    t = PT.Template.from_dict(tid, payload)
    _templates().save(t)
    return _tpl_payload(t)


@app.delete("/api/pdc-modeles/{tid}")
def delete_template(tid: str) -> dict[str, Any]:
    if tid == PT.BUILTIN_ID:
        raise HTTPException(422, "Le modèle de base ne se supprime pas")
    L = lib()
    cfg = L.config
    was_default = cfg.get("plan_de_cours_template") == tid
    trash_id = _to_trash("pdc_template", f"Modèle de plan de cours : {tid}", [("root", _templates().path(tid))],
                         tid=tid, default=was_default)
    if was_default:
        cfg["plan_de_cours_template"] = ""
        L.save_config(cfg)
    return {"ok": True, "trash_id": trash_id}


@app.post("/api/pdc-modeles/{tid}/default")
def set_default_template(tid: str) -> dict[str, Any]:
    """The modèle of every course that picks none."""
    L = lib()
    if not _templates().exists(tid):
        raise HTTPException(404, "Modèle introuvable")
    cfg = L.config
    cfg["plan_de_cours_template"] = "" if tid == PT.BUILTIN_ID else tid
    L.save_config(cfg)
    return {"default": tid}


@app.get("/api/pdc-modeles/{tid}/export")
def export_template(tid: str):
    """One JSON file, logo inside, for a colleague of the same cégep."""
    try:
        t = _templates().get(tid)
    except FileNotFoundError:
        raise HTTPException(404, "Modèle introuvable") from None
    body = PT.export_json(t, lib().figures_dir)
    fname = f"{t.id}.modele-plan-de-cours.json"
    return Response(body, media_type="application/json",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"})


@app.post("/api/pdc-modeles/import")
async def import_template(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read(PT.MAX_LOGO * 2 + 1)
    if len(raw) > PT.MAX_LOGO * 2:
        raise HTTPException(413, "Fichier trop volumineux")
    L = lib()
    t = PT.import_json(raw, _templates(), L.figures_dir)
    return _tpl_payload(t)


# ------------------------------------------------------------------ static UI
_STATIC = Path(os.environ.get("EXAMGEN_STATIC", Path(__file__).parent / "static")).resolve()
if (_STATIC / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=_STATIC / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(404, "Adresse inconnue")
        if full_path.startswith("static/vendor/"):  # the bundled JSXGraph and KaTeX, under either name
            full_path = full_path.removeprefix("static/")
        f = _STATIC / full_path
        if full_path and f.is_file() and _STATIC in f.resolve().parents:
            return FileResponse(f)
        return FileResponse(_STATIC / "index.html")

_ = exam_basename  # re-exported for clients
