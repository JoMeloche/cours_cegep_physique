"""Student accounts (see students.py): /api/etudiant/* for the student signed in, /api/etudiants/* for the teacher."""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import auth, course_notes as CN, planner as PL, students as ST
from .auth import AuthError, limiter

router = APIRouter()
# A whole class signs up from the cégep's single address in one period.
SIGNUP_IP = (150, 60 * 60)
REQUESTS = (10, 60 * 60)        # requests to teachers per student per hour
PDF = (30, 5 * 60)              # corrected copies made per student per 5 min
VOICE = (300, 5 * 60)           # requests for voice comments per student per 5 min (a browser may ask a file in pieces)

SIGNED_UP = ("Compte créé. Connectez-vous avec votre courriel et votre mot de passe : vos notes et votre horaire "
             "apparaîtront dès que votre enseignant aura accepté votre demande.")


def signup(request: Request, p: dict[str, Any]) -> JSONResponse:
    """The student's half of POST /api/auth/signup."""
    from .auth_routes import _str
    ip = auth.client_ip(request)
    limiter.check(f"signup-student-ip:{ip}", *SIGNUP_IP)
    first, last, da = ST.clean_identity(_str(p, "first_name", 60), _str(p, "last_name", 60), _str(p, "da", 20))
    email, pw = _str(p, "email", 320).lower(), _str(p, "password", 256)
    if not auth.EMAIL_RE.match(email):
        raise AuthError(400, "Adresse courriel invalide.")
    teacher = ST.check_teacher(p.get("teacher_id"))
    prob = auth.password_problem(pw, email)
    if prob:
        raise AuthError(400, prob)
    limiter.hit(f"signup-student-ip:{ip}")
    ST.purge()
    if auth.store().user_by_email(email)[0] is None:
        ST.create(email, pw, first, last, da, teacher)
    else:
        auth.hash_password(pw)   # as for teachers: neither the answer nor its delay says the address is taken
    return JSONResponse({"ok": True, "message": SIGNED_UP}, status_code=202)


@router.get("/api/auth/teachers")
def signup_teachers() -> dict[str, Any]:
    if not auth.enabled():
        raise AuthError(404, "Comptes désactivés")
    return {"teachers": ST.teachers()}


# ------------------------------------------------------------------ the student
def _me() -> ST.Student:
    u = auth.current_user.get()
    if not auth.enabled() or not u or not u.is_student:
        raise AuthError(403, "Réservé aux comptes étudiants")
    return ST.get(u)


def _title(teacher: auth.User, space: int, course: str) -> str:
    def make() -> str:
        from . import api
        with ST.as_teacher(teacher, space):
            return ST.course_title(api.lib().config, course)
    return ST.class_cache.get(("title", teacher.id, space, course), make)


@router.get("/api/etudiant/accueil")
def student_home() -> dict[str, Any]:
    me = _me()
    people = ST.teachers()
    names = {t["id"]: t["name"] for t in people}
    out = []
    for e in ST.enrolments(student_id=me.id):
        teacher = ST._teacher(e)
        if teacher is None:
            continue
        active = e.active()
        classes, reach = [], ST.spaces(teacher) if active else {}
        for i, c in active:
            reachable = c["space"] in reach
            title = _title(teacher, c["space"] if reachable else 0, c["course"])
            classes.append({"index": i, "course": c["course"], "title": title, "group": c["group"], "session": c["session"],
                            "schedule": bool(c["plan"]) and reachable, "until": ST.closes(c)})
        status = "ended" if e.status == "accepted" and not active else e.status
        out.append({"id": e.id, "teacher_id": e.teacher_id, "teacher": names[e.teacher_id], "status": status, "classes": classes})
    return {"student": {"first_name": me.first_name, "last_name": me.last_name, "da": me.da, "email": me.email},
            "enrolments": out, "teachers": people}


@router.post("/api/etudiant/demandes")
def student_request(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    me = _me()
    limiter.check(f"student-request:{me.id}", *REQUESTS)
    teacher = ST.check_teacher(payload.get("teacher_id"))
    limiter.hit(f"student-request:{me.id}")
    ST.request(me.id, teacher)
    return student_home()


@router.get("/api/etudiant/notes")
def student_marks() -> dict[str, Any]:
    views = [v for f in ST.published(_me()) if (v := ST.evaluation_view(f))]
    return {"evaluations": sorted(views, key=lambda v: (v["date"] or v["published_at"] or "", v["title"]), reverse=True)}


@router.get("/api/etudiant/notes/{set_id}/copie.pdf")
def student_copy(set_id: str) -> Response:
    from . import corrected_pdf as CP, correction as CR
    me = _me()
    limiter.check(f"student-pdf:{me.id}", *PDF)
    found = ST.find_evaluation(me, set_id).copy()
    if found is None:
        raise HTTPException(404, "Copie corrigée introuvable")
    limiter.hit(f"student-pdf:{me.id}")
    folder, job, copy = found
    try:
        data = CP.corrected_pdf(folder, job, copy)
    except CR.CorrectionError as exc:
        raise HTTPException(404, "Copie corrigée introuvable") from exc
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{CP.file_name(copy)}"', "Cache-Control": "no-store"})


@router.get("/api/etudiant/notes/{set_id}/audio/{name}")
def student_voice(set_id: str, name: str) -> FileResponse:
    """A voice comment of the student's own corrected copy; any other recording does not exist for them."""
    from . import copy_audio as CA
    me = _me()
    limiter.check(f"student-voice:{me.id}", *VOICE)
    limiter.hit(f"student-voice:{me.id}")
    found = ST.find_evaluation(me, set_id).copy()
    p = CA.path_of(found[0], name) if found and name in {v["file"] for v in ST.voices(found)} else None
    if p is None:
        raise HTTPException(404, "Commentaire audio introuvable")
    return FileResponse(p, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


# What a student needs of a row of the échéancier (its other fields name files and items of the teacher's bank).
_ROW = ("date", "end", "date_label", "week", "status", "kind", "slot_label", "hours_label", "hours", "start", "room", "swap_label",
        "label", "topics", "activity", "due", "due_labs", "note", "category", "color")


def _plan(c: dict[str, Any]) -> tuple[PL.CoursePlan, PL.Calendar]:
    from . import api
    st = api._plans()
    try:
        plan = st.plan(c["course"], c["plan"]).for_group(c["group"])
        return plan, st.calendar(plan.calendar)
    except (FileNotFoundError, PL.PlanError) as exc:   # deleted or renamed since the student was accepted
        raise HTTPException(404, "L'horaire de ce cours n'est plus disponible. Parlez-en à votre enseignant.") from exc


@dataclass
class ClassView:
    """The answer every student of a class gets today, and the course notes they can open: {file name: path}."""
    schedule: bytes
    notes: dict[str, Path]


def _class_view(teacher: auth.User, c: dict[str, Any]) -> ClassView:
    today, with_notes = dt.date.today(), CN.enabled()

    def make() -> ClassView:
        from . import api
        with ST.as_teacher(teacher, c["space"]):
            plan, cal = _plan(c)
            d = PL.schedule_payload(cal, plan, c["session"], labs=api._lab_index())
            root = api.own_lib().root
            opened = CN.opened(plan, PL.build_schedule(cal, plan), today, root) if with_notes else {}
        rows = [{**{k: r[k] for k in _ROW}, "course_notes": opened.pop(r["session"], [])} for r in d["rows"] if r["status"] != "free"]
        out = {"title": plan.title, "intro": plan.intro, "group": plan.group, "session": d["session"], "today": today.isoformat(),
               "categories": [{k: x[k] for k in ("key", "label", "color")} for x in d["categories"]], "rows": rows,
               # those of a séance that has no date this semester, opened from the start
               "undated_notes": [n for ns in opened.values() for n in ns]}
        files = [n["file"] for r in rows for n in r["course_notes"]] + [n["file"] for n in out["undated_notes"]]
        store = CN.NoteStore(root)
        return ClassView(json.dumps(out, ensure_ascii=False).encode(), {f: store.path(plan.course, f) for f in files})
    key = ("class", teacher.id, c["space"], c["course"], c["plan"], c["group"], c["session"], today, with_notes)
    return ST.class_cache.get(key, make)


@router.get("/api/etudiant/horaire/{eid}/{index}")
def student_schedule(eid: int, index: int) -> Response:
    return Response(_class_view(*ST.find_class(_me(), eid, index)).schedule, media_type="application/json")


@router.get("/api/etudiant/notes-de-cours/{eid}/{index}/{name}")
def student_course_note(request: Request, eid: int, index: int, name: str) -> Response:
    """A PDF of the course notes, once its date has come: before that, the answer is the same as for no file."""
    p = _class_view(*ST.find_class(_me(), eid, index)).notes.get(name)
    if p is None or not p.is_file():
        raise HTTPException(404, "Ces notes de cours ne sont pas disponibles.")
    return CN.pdf_response(request, p)


@router.get("/api/etudiant/horaire/{eid}/{index}/calendrier.ics")
def student_ics(request: Request, eid: int, index: int) -> Response:
    from . import api
    teacher, c = ST.find_class(_me(), eid, index)
    with ST.as_teacher(teacher, c["space"]):
        plan, cal = _plan(c)
        body, name = api._plan_ics(plan, cal, "etudiant", request=request)
    return Response(body, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


# ------------------------------------------------------------------ the teacher
def _teacher() -> auth.User:
    u = auth.current_user.get()
    if not auth.enabled():
        raise AuthError(404, "Les comptes étudiants existent dans l'application web seulement.")
    if not u or u.is_student:
        raise AuthError(403, "Réservé aux enseignants")
    return u


@router.get("/api/etudiants")
def list_students() -> dict[str, Any]:
    """This teacher's requests and accepted students. Colleagues and administrators do not see them."""
    t = _teacher()
    known = ST.identity_checks(t)
    out = []
    for e, s in ST._roster(t):
        active = {i for i, _ in e.active()}
        out.append({"id": e.id, "first_name": s.first_name, "last_name": s.last_name, "da": s.da, "email": s.email,
                    "status": "ended" if e.status == "accepted" and not active else e.status,
                    "classes": [{**c, "until": ST.closes(c), "active": i in active} for i, c in enumerate(e.classes)],
                    "created_at": auth._iso(e.created_at), "decided_at": auth._iso(e.decided_at), "check": ST.check_of(s, known)})
    return {"students": out, "classes": ST.class_options(t), "grace_days": ST.GRACE_DAYS}


@router.put("/api/etudiants/{eid}")
def accept_student(eid: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """{classes: [key]}: accept a student into these classes, or change those of an accepted student."""
    keys = payload.get("classes")
    if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
        raise AuthError(400, "Liste de cours invalide")
    ST.accept(_teacher(), eid, keys)
    return list_students()


@router.delete("/api/etudiants/{eid}")
def refuse_student(eid: int) -> dict[str, Any]:
    ST.refuse(_teacher(), eid)
    return list_students()
