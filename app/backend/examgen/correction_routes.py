"""/api/correction: AI-assisted grading with a local Ollama server (see correction.py). Off until an address is set."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse

from . import copy_audio as CA, copy_notes as CN, copy_view as CV, corrected_pdf as CP, correction as CR, correction_phone as PH, lms_zip as LZ

router = APIRouter(prefix="/api/correction")
MAX_FILE = 40 * 1024 * 1024
MAX_FILES = 300
MAX_ZIP = 600 * 1024 * 1024    # « télécharger tous les travaux remis » of a whole group, scans included


def _api():
    from . import api   # late: api includes this router
    return api


def _settings() -> dict[str, Any]:
    from . import latex as LX
    try:
        return CR.settings(_api().lib().config, restricted=LX.RESTRICTED)
    except CR.CorrectionError as exc:
        raise HTTPException(422, str(exc)) from exc


def _enabled() -> dict[str, Any]:
    s = _settings()
    if not s["enabled"]:
        raise HTTPException(409, "Correction assistée désactivée : entrez l'adresse du serveur Ollama dans Paramètres")
    return s


def _store() -> CR.Store:
    return CR.Store(_api().private_root())


def _err(exc: Exception) -> HTTPException:
    return HTTPException(404 if "introuvable" in str(exc) else 422, str(exc))


def _record(course: str, folder: str, makeup: bool = False) -> dict[str, Any]:
    """The record of a produced exam, or of its reprise (same folder, other questions, other key)."""
    d = _api()._export_folder(_api().lib(), course, folder)
    rec = d / ("record_reprise.json" if makeup else "record.json")
    if not rec.is_file():
        raise HTTPException(404, "Cet examen n'a pas de fiche (record.json) : générez-le de nouveau")
    return json.loads(rec.read_text(encoding="utf-8"))


def _exam_title(course: str, folder: str, makeup: bool) -> str:
    return f"{course} · {folder.replace('_', ' ')}" + (" (reprise)" if makeup else "")


def _context(job: dict[str, Any], s: dict[str, Any] | None = None) -> CR.Context:
    L = _api().lib()
    ctx = CR.Context(_store(), s or _settings(), version_label=(L.config.get("naming") or {}).get("version_label") or "Version")
    if job["kind"] == "exam" and job.get("key"):   # barème typed by the teacher: no generated exam behind it
        ctx.exam = CR.typed_key(job["key"])
    elif job["kind"] == "exam":
        # the regular versions, then the reprise when there is one: a late copy may be either
        ctx.exam = {} if job.get("makeup") else CR.exam_key(L, _record(job["course"], job["folder"]))
        try:
            ctx.exam |= CR.makeup_key(L, _record(job["course"], job["folder"], True))
        except (HTTPException, OSError, ValueError):   # no reprise
            if job.get("makeup"):
                raise
        if not ctx.exam:
            raise HTTPException(422, "Cet examen n'a aucune version")
    else:
        lab, _ = _api()._get_lab(job["lab"])
        ctx.variant = str(job.get("variant") or "")
        ctx.lab = lab.for_variant(ctx.variant)
    ctx.ai_points = job.get("ai_points", True) is not False
    return ctx


def _lab_variant(lab_id: str, variant: str):
    """The lab and the way of handing it in that is corrected; 422 when that way has no grid."""
    lb, _ = _api()._get_lab(lab_id)
    variant = variant.strip()
    if variant and lb.variant(variant) is None:
        raise HTTPException(422, f"Travail à remettre inconnu pour ce laboratoire : {variant}")
    if not lb.grid_for(variant):
        raise HTTPException(422, "Ce travail à remettre n'a pas de grille d'évaluation : ajoutez-en une dans Laboratoires")
    return lb, variant


# ------------------------------------------------------------------ the course and the session of a correction
def _place(job: dict[str, Any]) -> dict[str, str]:
    """{course, session} of a correction. A produced exam: those of the exam. Otherwise what the teacher chose, and
    for the corrections made before that choice existed, the lab's course and the session of the day it was made."""
    from . import results_routes as RR
    course, session = str(job.get("course") or ""), str(job.get("session") or "")
    if job["kind"] == "exam" and not job.get("key") and job.get("folder"):
        m = re.search(r"_([A-Z]\d{2})$", str(job["folder"]))   # Examen_1_A26
        if m:
            return {"course": course, "session": m[1]}
        try:
            date = (_record(course, job["folder"], bool(job.get("makeup"))).get("request") or {}).get("date")
        except (HTTPException, OSError, ValueError):   # the export was deleted
            date = job.get("created_at")
        return {"course": course, "session": RR._session(date)}
    if job["kind"] == "lab" and not course:
        try:
            course = _api()._get_lab(job["lab"])[0].course
        except HTTPException:   # the lab was deleted; its id starts with the course
            course = str(job.get("lab") or "").split("/")[0]
    return {"course": course, "session": session or RR._session(job.get("created_at"))}


def _clean_place(course: str, session: str) -> tuple[str, str]:
    """What the teacher chose, checked; "" = not said."""
    course, session = course.strip(), session.strip().upper()
    if course and course not in _api().lib().courses():
        raise HTTPException(422, f"Cours inconnu : {course}")
    if session and not re.fullmatch(r"[A-Z]\d{2}", session):
        raise HTTPException(422, "Session attendue : une lettre et l'année, par exemple A26")
    return course, session


def _with_key(job: dict[str, Any], ctx: CR.Context | None = None) -> dict[str, Any]:
    """The job, plus the answer key per version (exam) or the grid (lab) for the review screen."""
    out = {**job, **CR.summary(job), **_place(job), "running": CR.is_running(job["id"]), "typed_key": bool(job.get("key"))}
    if job.get("remise"):
        from . import remises as RM
        try:
            out["remise_due"] = RM.last_due(RM.Store(_api().private_root()).load(job["remise"]))
        except RM.RemiseError:   # the teacher took it back
            pass
    try:
        ctx = ctx or _context(job)
    except HTTPException as exc:
        out["key_error"] = exc.detail
        return out
    if ctx.exam:
        out["versions"] = {str(v): [CR.as_dict(q) for q in qs] for v, qs in ctx.exam.items()}
    if ctx.lab is not None:
        out["grid"] = [g.to_dict() for g in ctx.lab.grid]
        out["lab_title"] = ctx.lab.title
        v = ctx.lab.variant(ctx.variant) if ctx.variant or ctx.lab.variants else None
        out["variant_name"] = v.name if v else ""
        out["expected_files"] = list(v.files) if v else []
    return out


# ------------------------------------------------------------------ status and settings
@router.get("/status")
def status(probe: bool = True) -> dict[str, Any]:
    """probe=false: only whether the feature is on (the menu), without calling the server."""
    s = _settings()
    out = {k: s[k] for k in ("enabled", "locked", "url", "vision_model", "text_model", "tolerance_pct", "min_confidence")}
    out.update(reachable=False, models=[], missing=[])
    if not probe:
        return out
    if s["enabled"]:
        try:
            out["models"] = CR.Ollama(s["url"]).models()
            out["reachable"] = True
            have = set(out["models"]) | {m.split(":")[0] for m in out["models"] if m.endswith(":latest")}
            out["missing"] = [m for m in {s["vision_model"], s["text_model"]} if m not in have]
        except CR.OllamaError as exc:
            out["error"] = str(exc)
    out["training"] = _store().training_stats()
    return out


@router.post("/test")
def test_server(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Try an address before saving it (desktop / single-user only: a server decides its own address)."""
    s = _settings()
    url = s["url"] if s["locked"] else str(payload.get("url") or "")
    try:
        return {"ok": True, "models": CR.Ollama(url).models(), "url": CR.normalize_url(url)}
    except (CR.OllamaError, CR.CorrectionError) as exc:
        return {"ok": False, "error": str(exc), "models": []}


@router.get("/sources")
def sources() -> dict[str, Any]:
    """What can be corrected: generated exams with a record, their reprises, and labs with a grading grid."""
    api = _api()
    exams = [{"course": e["course"], "session": e.get("session") or "", "folder": e["name"],
              "makeup": bool(r.get("makeup")), "date": (r.get("request") or {}).get("date"), "n_versions": r.get("n_versions"),
              "modified": e.get("modified")}
             for e in api.list_exports() for r in e.get("records") or []]
    own, _ = api._labs().all()
    # one entry per « travail à remettre » with a grid: a partial report in Excel and a full report in PDF are
    # not marked with the same grid
    labs = [{"id": lab.id, "course": lab.course, "title": lab.title, "number": lab.number, **g}
            for lab in own for g in lab.gradings()]
    return {"exams": exams, "labs": labs}


# ------------------------------------------------------------------ jobs
@router.get("/jobs")
def list_jobs() -> list[dict[str, Any]]:
    return [{**j, **_place({**j, "key": j["typed_key"]}), "running": CR.is_running(j["id"])} for j in _store().list()]


@router.post("/jobs")
async def create_job(kind: str = Form(""), job: str = Form(""), course: str = Form(""), folder: str = Form(""), lab: str = Form(""),
                     variant: str = Form(""),
                     title: str = Form(""), start: bool = Form(True), phone: str = Form(""), key: str = Form(""),
                     ai_points: bool = Form(True), session: str = Form(""), makeup: bool = Form(False),
                     files: list[UploadFile] = File(default=[])) -> dict[str, Any]:
    """files: uploaded from the computer, or the zip exported by Moodle or Omnivox (one copy per student, see lms_zip);
    phone: id of a phone session whose copies are added (and then cleared).
    key: the barème typed by the teacher (JSON, see correction.clean_key), for an exam the app did not generate.
    session: A26… for a lab or an exam graded with a barème (default: today's); a produced exam has its own.
    makeup: the copies are those of the exam's reprise only. Without it, a produced exam also knows its reprise.
    job: id of an existing correction that gets these copies (a late student); its exam or lab, barème and options
    apply, and its other copies are left as they are. Same address as a new correction, so that the reverse proxy's
    size limit for a zip covers it too."""
    s = _enabled()
    late = late_ctx = None
    if job:
        late = _job(job)
        late_ctx = _context(late, s)   # the exam or the lab may be gone: say so before saving anything
        kind = late["kind"]
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"Au plus {MAX_FILES} fichiers à la fois")
    typed = None
    if late is not None:
        pass
    elif kind == "exam" and key:
        try:
            typed = CR.clean_key(key)
        except CR.CorrectionError as exc:
            raise _err(exc) from exc
        folder = ""
        course, session = _clean_place(course, session)
        title = title.strip() or f"Examen corrigé avec un barème · {len(typed['questions'])} questions"
    elif kind == "exam":
        _record(course, folder, makeup)   # 404 early
        title = title or _exam_title(course, folder, makeup)
    elif kind == "lab":
        lb, variant = _lab_variant(lab, variant)
        course, session = lb.course, _clean_place("", session)[1]
        title = title or f"{lb.course} · {lb.title}" + (f" · {variant}" if variant else "")
    data = []
    groups: list[tuple[str, list[tuple[str, bytes]]]] = []
    sources: list[str] = []
    skipped: list[str] = []
    allowed = CR.EXAM_EXT if kind == "exam" else CR.LAB_EXT
    for f in files:
        name = f.filename or "copie"
        if name.lower().endswith(".zip"):
            if (f.size or 0) > MAX_ZIP:
                raise HTTPException(413, f"Zip trop gros : {name} (600 Mo au plus)")
            try:
                ex = LZ.read_export(f.file, allowed)   # read where the upload was spooled, not copied in memory
            except LZ.ZipImportError as exc:
                raise HTTPException(422, f"{name} : {exc}") from exc
            groups += [(s.student, s.files) for s in ex.submissions]
            sources.append(ex.source)
            skipped += ex.skipped
            continue
        b = await f.read(MAX_FILE + 1)
        if len(b) > MAX_FILE:
            raise HTTPException(413, f"Fichier trop gros : {name} (40 Mo au plus)")
        data.append((name, b))
    ph = None
    if phone:
        try:
            ph = PH.get(phone, _api()._user_key())
        except CR.CorrectionError as exc:
            raise _err(exc) from exc
        data += PH.files_for_job(ph)
    source = " + ".join(dict.fromkeys(sources))
    known: list[str] = []
    ids: list[str] | None = None
    try:
        if late is not None:
            rec, ids, known = CR.add_copies(_store(), late["id"], files=data, groups=groups, source=source)
        else:
            rec = CR.new_job(_store(), kind=kind, title=title[:160], files=data, course=course, folder=folder, lab=lab,
                             variant=variant if kind == "lab" else "", key=typed, groups=groups, source=source,
                             ai_points=ai_points, makeup=makeup and kind == "exam" and typed is None,
                             session="" if kind == "exam" and typed is None else session)
    except CR.CorrectionError as exc:
        raise _err(exc) from exc
    if ph is not None:
        PH.close(ph, delete_files=True)   # the copies now live in the job
    ctx = late_ctx or _context(rec, s)
    if start:
        CR.start(ctx, rec["id"], ids, join=late is not None)
        rec = ctx.store.load(rec["id"])
    out = _with_key(rec, ctx)
    if sources:
        out["zip"] = {"source": source, "copies": len(groups), "skipped": skipped[:50], "n_skipped": len(skipped)}
    if ids is not None:
        out["added"] = {"ids": ids, "known": known[:50], "n_known": len(known)}
    return out


# ------------------------------------------------------------------ default barème from the exam's own file
MAX_EXAM_FILE = 25 * 1024 * 1024


@router.post("/bareme/draft")
async def bareme_draft(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    """A default barème for an exam made outside the app, from its questionnaire (and its corrigé): every page is
    looked at by the vision model (figures, graphs and tables included). Runs in the background: answers a job id,
    asked about at GET /bareme/draft/{job}."""
    from . import bareme_auto as BA, import_routes as IR
    s = _settings()
    data = []
    for f in files[:BA.MAX_FILES + 1]:
        b = await f.read(MAX_EXAM_FILE + 1)
        if len(b) > MAX_EXAM_FILE:
            raise HTTPException(413, f"Fichier trop gros : {f.filename} (25 Mo au plus)")
        data.append((f.filename or "examen.pdf", b))
    if not data:
        raise HTTPException(422, "Déposez le fichier de l'examen")
    if len(data) > BA.MAX_FILES:
        raise HTTPException(422, f"Au plus {BA.MAX_FILES} fichiers (le questionnaire et son corrigé, par exemple)")
    bad = [n for n, _ in data if Path(n).suffix.lower() not in BA.EXT]
    if bad:
        raise HTTPException(422, f"Format non pris en charge : {', '.join(bad)}")

    def work() -> dict[str, Any]:
        try:
            return BA.draft(data, s)
        except (CR.CorrectionError, CR.OllamaError) as exc:
            raise HTTPException(422, str(exc)) from exc

    return IR._start(work)


@router.get("/bareme/draft/{jid}")
def bareme_draft_status(jid: str) -> dict[str, Any]:
    from . import import_routes as IR
    return IR.job_status(jid)


# ------------------------------------------------------------------ copies sent from a phone (QR code)
@router.post("/phone")
def phone_start(request: Request, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """A QR code for the phone: its page adds copies to this correction-to-be, for 30 minutes."""
    s = _enabled()
    api = _api()
    kind = str(payload.get("kind") or "")
    course, folder, lab, variant = (str(payload.get(k) or "") for k in ("course", "folder", "lab", "variant"))
    if kind == "exam" and payload.get("typed_key"):   # barème typed in the app: nothing to look up
        title = str(payload.get("title") or "").strip()[:160] or "Examen corrigé avec un barème"
        folder = ""
    elif kind == "exam":
        makeup = bool(payload.get("makeup"))
        _record(course, folder, makeup)
        title = _exam_title(course, folder, makeup)
    elif kind == "lab":
        lb, variant = _lab_variant(lab, variant)
        title = f"{lb.course} · {lb.title}" + (f" · {variant}" if variant else "")
    else:
        raise HTTPException(422, "Type de correction inconnu")
    prev = str(payload.get("replace") or "")
    if prev:   # a new QR code for the same pending copies: keep what the phone already sent
        try:
            old = PH.get(prev, api._user_key())
            old.expires = 0
        except CR.CorrectionError:
            old = None
    else:
        old = None
    sess = PH.create(api.private_root(), api._user_key(), kind, title, {"course": course, "folder": folder, "lab": lab})
    if old is not None:
        for c in old.copies:
            src = old.dir / c["file"]
            if src.is_file():
                src.replace(sess.dir / c["file"])
                sess.copies.append(c)
        PH.close(old, delete_files=True)
    try:
        base, warning = PH.phone_url(str(request.base_url), desktop=api.desktop_mode(),
                                     configured=str(s.get("phone_url") or ""), port=int(s.get("phone_port") or PH.DEFAULT_PORT))
    except OSError as exc:
        raise HTTPException(500, f"Impossible d'ouvrir l'accès réseau pour le téléphone : {exc}") from exc
    url = f"{base}/m/{sess.token}"
    return {**sess.public(), "url": url, "qr": PH.qr_svg(url), "warning": warning}


@router.get("/phone/{session_id}")
def phone_status(session_id: str) -> dict[str, Any]:
    try:
        return PH.get(session_id, _api()._user_key()).public()
    except CR.CorrectionError as exc:
        raise _err(exc) from exc


@router.get("/phone/{session_id}/files/{name}")
def phone_file(session_id: str, name: str):
    try:
        sess = PH.get(session_id, _api()._user_key())
    except CR.CorrectionError as exc:
        raise _err(exc) from exc
    p = sess.dir / Path(name).name
    if Path(name).name != name or not p.is_file():
        raise HTTPException(404, "Copie introuvable")
    return FileResponse(p, media_type="application/pdf")


@router.delete("/phone/{session_id}/copies/{name}")
def phone_remove(session_id: str, name: str) -> dict[str, Any]:
    try:
        sess = PH.get(session_id, _api()._user_key())
    except CR.CorrectionError as exc:
        raise _err(exc) from exc
    PH.remove_copy(sess, name)
    return sess.public()


@router.delete("/phone/{session_id}")
def phone_close(session_id: str) -> dict[str, bool]:
    try:
        PH.close(PH.get(session_id, _api()._user_key()), delete_files=True)
    except CR.CorrectionError:
        pass
    return {"closed": True}


def _job(job_id: str) -> dict[str, Any]:
    try:
        return _store().load(job_id)
    except CR.CorrectionError as exc:
        raise _err(exc) from exc


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    return _with_key(_job(job_id))


@router.post("/jobs/{job_id}/run")
def run_job(job_id: str, payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """Read again the pending copies, or the given ones (« Relire avec l'IA »). manual: the teacher marks without the
    AI: the pages are prepared, nothing is read and no point is given (also without an Ollama server)."""
    manual = payload.get("manual") is True
    s = _settings() if manual else _enabled()
    job = _job(job_id)
    ids = [str(x) for x in payload.get("copies") or []] or None
    if ids:
        job = _store().update(job_id, lambda j: [c.update(confirmed=False) for c in j["copies"] if c["id"] in ids])
    if manual and not CR.is_running(job_id) and not any(c.get("status") == "done" for c in job["copies"]):
        job = _store().update(job_id, lambda j: j.update(ai_points=False))
    ctx = _context(job, s)
    if manual:
        ctx.manual, ctx.ai_points = True, False
    if not CR.start(ctx, job_id, ids):
        raise HTTPException(409, "Cette correction est déjà en cours")
    return _with_key(ctx.store.load(job_id), ctx)


@router.put("/jobs/{job_id}/key")
def edit_key(job_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Change the barème typed by the teacher (and the title): every read copy is graded again, no AI call."""
    job = _job(job_id)
    if not job.get("key"):
        raise HTTPException(422, "Cette correction suit la clé de l'examen produit : modifiez l'examen")
    if CR.is_running(job_id):
        raise HTTPException(409, "Attendez la fin de la lecture pour modifier le barème")
    try:
        key = CR.clean_key(payload.get("key"))
    except CR.CorrectionError as exc:
        raise _err(exc) from exc
    ctx = _context({**job, "key": key})

    def apply(j: dict[str, Any]) -> None:
        j["key"] = key
        if str(payload.get("title") or "").strip():
            j["title"] = str(payload["title"]).strip()[:160]
        CR.regrade(ctx, j)
    return _with_key(ctx.store.update(job_id, apply), ctx)


@router.put("/jobs/{job_id}/options")
def job_options(job_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """ai_points: points are given automatically (an exam's parts from the key, a lab report's from the AI).
    Off: the reads, the key and the AI's comments stay, and the teacher gives every point. The copies already
    read are graded again at once, with no new AI call."""
    job = _job(job_id)
    if "ai_points" not in payload:
        raise HTTPException(422, "Option attendue : ai_points")
    if CR.is_running(job_id):
        raise HTTPException(409, "Attendez la fin de la lecture")
    on = bool(payload["ai_points"])

    def apply(j: dict[str, Any]) -> None:
        j["ai_points"] = on
        ctx.ai_points = on
        if j["kind"] == "lab":
            CR.regrade_lab(ctx, j)
        else:
            CR.regrade(ctx, j)
    ctx = _context(job)
    return _with_key(ctx.store.update(job_id, apply), ctx)


@router.put("/jobs/{job_id}/place")
def job_place(job_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Put a correction under another session (lab), or another course and session (exam graded with a barème).
    The marks already sent to Notes follow. A produced exam keeps its own course and session."""
    from . import results_routes as RR
    job = _job(job_id)
    if job["kind"] == "exam" and not job.get("key"):
        raise HTTPException(422, "Le cours et la session viennent de l'examen produit")
    course, session = _clean_place(str(payload.get("course") or ""), str(payload.get("session") or ""))
    if not session:
        raise HTTPException(422, "Choisissez une session")
    if job["kind"] == "lab":
        course = _place(job)["course"]
    RR.sync_corrections()   # the marks are where the old session says before they move

    def apply(j: dict[str, Any]) -> None:
        j["course"], j["session"] = course, session
    job = _store().update(job_id, apply)
    RR.move_correction(job)
    return _with_key(job)


@router.put("/jobs/{job_id}/copies/{copy_id}")
def review_copy(job_id: str, copy_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    job = _job(job_id)
    ctx = _context(job)
    store = ctx.store

    def apply(j: dict[str, Any]) -> None:
        c = next((c for c in j["copies"] if c["id"] == copy_id), None)
        if c is None:
            raise CR.CorrectionError("Copie introuvable")
        if c.get("status") != "done":
            raise CR.CorrectionError("Cette copie n'a pas encore été lue")
        CR.review(ctx, j, c, payload)
        if c.get("audio") is not None:
            CA.sweep(store.job_dir(job_id), c)      # a comment deleted with its recording
    try:
        job = store.update(job_id, apply)
    except (CR.CorrectionError, ValueError, TypeError) as exc:
        raise _err(exc) from exc
    from . import results_routes as RR
    RR.sync_correction(job)   # students may already see these marks: they follow the copy without waiting for Notes
    return next(c for c in job["copies"] if c["id"] == copy_id)


def _copy(job: dict[str, Any], copy_id: str) -> dict[str, Any]:
    c = next((c for c in job["copies"] if c["id"] == copy_id), None)
    if c is None:
        raise HTTPException(404, "Copie introuvable")
    return c


@router.get("/jobs/{job_id}/copies/{copy_id}/ink")
def get_ink(job_id: str, copy_id: str) -> dict[str, Any]:
    """What was drawn on the copy: {"pages": {"1": [stroke]}} (see copy_notes)."""
    _copy(_job(job_id), copy_id)
    return {"pages": CN.load_ink(_store().job_dir(job_id), copy_id)}


@router.post("/jobs/{job_id}/copies/{copy_id}/ink")
def save_ink(job_id: str, copy_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """{"ops": [{"page", "add": stroke} | {"page", "remove": id}]}, in order."""
    c = _copy(_job(job_id), copy_id)
    try:
        n = CN.apply_ink(_store().job_dir(job_id), copy_id, len(c.get("pages") or []), payload.get("ops"))
    except ValueError as exc:
        raise _err(exc) from exc
    return {"strokes": n}


def _change_audio(job_id: str, copy_id: str, change: Callable[[Path, dict, dict], None]) -> dict[str, Any]:
    d = _store().job_dir(job_id) if CR._ID_RE.match(job_id) else None
    if d is None:
        raise HTTPException(404, "Correction introuvable")

    def apply(j: dict[str, Any]) -> None:
        c = _copy(j, copy_id)
        if c.get("status") != "done":
            raise CR.CorrectionError("Cette copie n'a pas encore été lue")
        change(d, j, c)
    try:
        return _copy(_store().update(job_id, apply), copy_id)
    except (CR.CorrectionError, ValueError) as exc:
        raise _err(exc) from exc


@router.post("/jobs/{job_id}/copies/{copy_id}/audio")
async def save_audio(job_id: str, copy_id: str, file: UploadFile = File(...), key: str = Form(...),
                     seconds: float = Form(0), anchor: str = Form("")) -> dict[str, Any]:
    """A voice comment (MP3) on a comment of the copy, in place of the one it had. anchor (JSON): where a new
    comment « n:<id> » goes."""
    data = await file.read(CA.MAX_BYTES + 1)
    try:
        where = json.loads(anchor) if anchor else None
    except ValueError as exc:
        raise HTTPException(422, "Emplacement illisible") from exc
    from starlette.concurrency import run_in_threadpool

    def change(d: Path, j: dict, c: dict) -> None:
        sheets = c.get("sheets") or {f: CV.sheet_names(d / "files" / f) for f in c.get("files") or [] if Path(f).suffix.lower() in CV.SHEET_EXT}
        CA.attach(d, c, key, data, seconds, where, len(c.get("pages") or []), sheets)
    return await run_in_threadpool(_change_audio, job_id, copy_id, change)


@router.delete("/jobs/{job_id}/copies/{copy_id}/audio")
def delete_audio(job_id: str, copy_id: str, key: str) -> dict[str, Any]:
    return _change_audio(job_id, copy_id, lambda d, _j, c: CA.detach(d, c, key))


@router.get("/jobs/{job_id}/audio/{name}")
def play_audio(job_id: str, name: str) -> FileResponse:
    p = CA.path_of(_store().job_dir(job_id), name) if CR._ID_RE.match(job_id) else None
    if p is None:
        raise HTTPException(404, "Enregistrement introuvable")
    return FileResponse(p, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/jobs/{job_id}/copies/{copy_id}/comments")
def ai_comments(job_id: str, copy_id: str) -> dict[str, Any]:
    """The AI comments the parts of an exam copy that lost points, as it is graded now. In the background: answers
    a job id, asked about at GET /bareme/draft/{job}; its result is the copy. The teacher's comments stay."""
    from . import import_routes as IR
    s = _enabled()
    job = _job(job_id)
    copy = _copy(job, copy_id)
    if job["kind"] != "exam" or copy.get("status") != "done":
        raise HTTPException(422, "Cette copie n'a pas encore été lue" if job["kind"] == "exam" else "Pour un examen seulement")
    ctx = _context(job, s)

    def work() -> dict[str, Any]:
        try:
            drafted = CR.comment_again(ctx, job, copy)

            def apply(j: dict[str, Any]) -> None:
                c = next((c for c in j["copies"] if c["id"] == copy_id), None)
                if c is None or c.get("status") != "done":
                    raise CR.CorrectionError("Cette copie a changé pendant la lecture : recommencez")
                c["ai_comments"] = drafted
                CN.part_comments(c)
            return _copy(ctx.store.update(job_id, apply), copy_id)
        except (CR.CorrectionError, CR.OllamaError) as exc:
            raise HTTPException(422, str(exc)) from exc

    return IR._start(work)


@router.get("/jobs/{job_id}/copies/{copy_id}/corrected.pdf")
def corrected_copy(job_id: str, copy_id: str) -> Response:
    """The corrected copy to hand back: grade, comments and what was drawn on the pages."""
    job = _job(job_id)
    c = _copy(job, copy_id)
    try:
        data = CP.corrected_pdf(_store().job_dir(job_id), job, c)
    except CR.CorrectionError as exc:
        raise _err(exc) from exc
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{CP.file_name(c)}"', "Cache-Control": "no-store"})


@router.get("/jobs/{job_id}/copies/{copy_id}/corrected.zip")
def corrected_copy_audio(job_id: str, copy_id: str) -> StreamingResponse:
    """The corrected copy and its voice comments, to hand back to the student."""
    job = _job(job_id)
    c = _copy(job, copy_id)
    if not c.get("result"):
        raise HTTPException(422, "Cette copie n'a pas encore été lue")
    return StreamingResponse(CP.corrected_zip(_store().job_dir(job_id), job, [c], grades=False), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{CP.file_name(c)[:-4]}.zip"', "Cache-Control": "no-store"})


@router.get("/jobs/{job_id}/corrected.zip")
def corrected_group(job_id: str, confirmed: bool = False) -> StreamingResponse:
    """Every corrected copy, one PDF each, with the grades (CSV). confirmed=true: only the copies the teacher confirmed."""
    job = _job(job_id)
    copies = [c for c in job["copies"] if c.get("result") and (c.get("confirmed") or not confirmed)]
    if not copies:
        raise HTTPException(422, "Aucune copie confirmée" if confirmed else "Aucune copie lue")
    name = CR.safe_name(job.get("title") or "copies").replace(".", "_") + "_corrige.zip"
    return StreamingResponse(CP.corrected_zip(_store().job_dir(job_id), job, copies), media_type="application/zip",
                             headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/jobs/{job_id}/pages/{name}")
def page_image(job_id: str, name: str):
    d = _store().job_dir(job_id) if CR._ID_RE.match(job_id) else None
    if d is None or Path(name).name != name:
        raise HTTPException(404, "Page introuvable")
    for sub in ("pages", "files"):
        p = d / sub / name
        if p.is_file():
            return FileResponse(p, headers={"Cache-Control": "private, max-age=3600"})
    raise HTTPException(404, "Page introuvable")


@router.get("/jobs/{job_id}/sheets/{name}")
def sheet_view(job_id: str, name: str) -> dict[str, Any]:
    """An Excel or CSV file of a copy as a grid of cells, for the viewer beside the grading."""
    d = _store().job_dir(job_id) if CR._ID_RE.match(job_id) else None
    p = d / "files" / name if d is not None and Path(name).name == name else None
    if p is None or not p.is_file() or p.suffix.lower() not in CV.SHEET_EXT:
        raise HTTPException(404, "Fichier introuvable")
    try:
        return CV.sheet_grid(p)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(422, f"Classeur illisible : {name}") from exc


@router.get("/jobs/{job_id}/grades.csv")
def grades(job_id: str) -> Response:
    job = _job(job_id)
    name = CR.safe_name(job.get("title") or "notes").replace(".", "_") + "_notes.csv"
    return Response(CR.grades_csv(job), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.delete("/jobs/{job_id}")
def delete_job(job_id: str) -> dict[str, Any]:
    if CR.is_running(job_id):
        raise HTTPException(409, "Attendez la fin de la lecture avant de supprimer")
    try:
        st = _store()
        d = st.job_dir(job_id)
        title = str(st.load(job_id).get("title") or job_id) if d.is_dir() else job_id
    except CR.CorrectionError as exc:
        raise _err(exc) from exc
    tid = _api().trash_private("correction", f"Correction : {title}", [("root", d)])
    return {"deleted": tid is not None, "trash_id": tid}
