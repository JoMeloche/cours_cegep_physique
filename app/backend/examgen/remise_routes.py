"""Travaux à remettre (see remises.py): /api/remises for the teacher, /api/etudiant/travaux for the student."""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from . import auth, correction as CR, correction_phone as PH, labs as LB, planner as PL, remises as RM, students as ST, teams
from .auth import limiter
from .student_routes import _me, _teacher

router = APIRouter()
DEPOSITS = (40, 10 * 60)         # per student per 10 min
_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


def _err(exc: Exception) -> HTTPException:
    return HTTPException(404 if "introuvable" in str(exc) else 409 if isinstance(exc, RM.Closed) else 422, str(exc))


def _api():
    from . import api   # late: api includes this router
    return api


def _store() -> RM.Store:
    return RM.Store(_api().private_root())


def _load(rid: str) -> dict[str, Any]:
    _teacher()
    try:
        return _store().load(rid)
    except RM.RemiseError as exc:
        raise _err(exc) from exc


def _file(p: Path | None, name: str = "", *, download: bool = False) -> FileResponse:
    """Files sent by students: only a PDF or a picture opens in the browser, the rest is downloaded."""
    if p is None:
        raise HTTPException(404, "Fichier introuvable")
    media = _TYPES.get(p.suffix.lower())
    inline = media is not None and not download
    return FileResponse(p, media_type=media or "application/octet-stream", filename=name or p.name,
                        content_disposition_type="inline" if inline else "attachment", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ the teacher: what can be asked, and from whom
def _classes(t: auth.User) -> list[dict[str, Any]]:
    """The groups of the library in use."""
    here = teams.current.get()
    return [{**{k: c[k] for k in ("course", "plan", "group", "session", "title")}, "key": RM.target_key(c)}
            for c in ST.class_options(t) if c["space"] == here]


def _homeworks() -> list[dict[str, Any]]:
    out = []
    for e in _api().list_exports():
        rec = next((r for r in e.get("records") or [] if not r["makeup"]), None)
        material = (rec or {}).get("request", {}).get("material")
        if material in {"devoir", "exercices"}:
            word = "Devoir" if material == "devoir" else "Exercices"
            out.append({"course": e["course"], "folder": e["name"], "session": e.get("session") or "", "date": str(e.get("date") or "")[:10],
                        "title": f"{word} {rec['request'].get('exam_number')}"})
    return out


def _plan_uses(course: str) -> dict[str, dict[str, dict[str, Any]]]:
    """{lab id: {« plan|group »: {due, variant, session}}} from the échéanciers of a course."""
    api = _api()
    st, out = api._plans(), {}
    for c, name in st.plan_ids():
        if c != course:
            continue
        try:
            plan = st.plan(c, name)
            cal = st.calendar(plan.calendar)
            for g in plan.group_codes:
                view = plan.for_group(g)
                for lab_id, u in PL.lab_uses(view, PL.build_schedule(cal, view)).items():
                    out.setdefault(lab_id, {})[f"{name}|{g}"] = {"due": u.due_date.isoformat() if u.due_date else "", "variant": u.remettre}
        except (PL.PlanError, ValueError, OSError):
            continue
    return out


@router.get("/api/remises/choix")
def choices() -> dict[str, Any]:
    t = _teacher()
    classes = _classes(t)
    labs = []
    uses = {c: _plan_uses(c) for c in {c["course"] for c in classes}}
    for lab in _api()._lab_index().values():
        for g in lab.gradings():
            labs.append({"id": lab.id, "course": lab.course, "title": lab.title, "number": lab.number, "variant": g["variant"],
                         "files": g["files"], "due": uses.get(lab.course, {}).get(lab.id, {})})
    return {"classes": classes, "homeworks": _homeworks(), "labs": labs}


# ------------------------------------------------------------------ the teacher: publish
def _formats(raw: Any, kind: str) -> list[str]:
    known = list(LB.FILE_KINDS) if kind == "lab" else ["pdf", "image"]
    if not isinstance(raw, list) or any(k not in known for k in raw):
        raise RM.RemiseError("Format de fichier inconnu")
    return [k for k in known if k in raw]


def _statements(st: RM.Store, r: dict[str, Any], mode: str, upload: bytes | None) -> dict[str, str]:
    """Write the énoncé(s) and return {« plan|group »: file}. A lab prints its due date: one PDF per date."""
    folder = st.path(r["id"])
    old = {p.name for p in folder.glob("enonce-*.pdf")}
    n = max((int(m[1]) for f in old if (m := re.match(r"enonce-(\d+)", f))), default=0)
    keys = [RM.target_key(t) for t in r["targets"]]
    pdfs: dict[str, bytes] = {}
    if mode == "file":
        if upload is not None:
            if not upload[:1024].lstrip().startswith(b"%PDF-"):
                raise RM.RemiseError("L'énoncé doit être un PDF.")
            pdfs = dict.fromkeys(keys, upload)
        elif current := next((p for f in (r.get("statements") or {}).values() if (p := folder / f).is_file()), None):
            pdfs = dict.fromkeys(keys, current.read_bytes())
        else:
            raise RM.RemiseError("Choisissez le PDF de l'énoncé.")
    elif mode == "auto" and r["kind"] == "devoir":
        pdfs = dict.fromkeys(keys, _homework_pdf(r["course"], r["folder"]))
    elif mode == "auto":
        pdfs = _lab_pdfs(r)
    names: dict[bytes, str] = {}
    out = {}
    folder.mkdir(parents=True, exist_ok=True)
    for key, data in pdfs.items():
        if data not in names:
            n += 1
            names[data] = f"enonce-{n}.pdf"
            (folder / names[data]).write_bytes(data)
        out[key] = names[data]
    for f in old - set(out.values()):
        (folder / f).unlink(missing_ok=True)
    return out


def _homework_pdf(course: str, folder: str) -> bytes:
    """The students' version of a homework made here: never its solution, never an exam."""
    api = _api()
    if not any((h["course"], h["folder"]) == (course, folder) for h in _homeworks()):
        raise RM.RemiseError("Devoir introuvable dans vos documents produits")
    L = api.lib()
    d = api._export_folder(L, course, folder)
    pdf = next((p for p in sorted(d.glob("*.pdf")) if api._file_kind(p.name, api._sol_suffix(L)) == "exam"), None)
    if pdf is None:
        raise RM.RemiseError("Le PDF de ce devoir est introuvable : produisez-le de nouveau")
    return pdf.read_bytes()


def _lab_pdfs(r: dict[str, Any]) -> dict[str, bytes]:
    api = _api()
    lab, shared = api._get_lab(r["lab"])
    st, out, made = api._plans(), {}, {}
    for t in r["targets"]:
        ctx = LB.LabContext(session=r["session"], number=lab.number)
        if t["plan"]:
            plan = st.plan(r["course"], t["plan"]).for_group(t["group"])
            u = PL.lab_uses(plan, PL.build_schedule(st.calendar(plan.calendar), plan)).get(lab.id)
            if u is not None:
                ctx.number, ctx.lab_date = u.number, u.lab_date
                ctx.box_text = u.remettre_text if u.remettre in {"", r["variant"]} else ""
        ctx.variant, ctx.due_date = r["variant"] or None, dt.date.fromisoformat(t["due"][:10])
        key = (ctx.number, ctx.lab_date, ctx.due_date, ctx.box_text)
        if key not in made:
            wd = Path(tempfile.mkdtemp(prefix="examgen-remise-"))
            try:
                made[key] = api._compile_lab(lab, ctx, wd, "labo", shared=shared).read_bytes()
            finally:
                shutil.rmtree(wd, ignore_errors=True)
        out[RM.target_key(t)] = made[key]
    return out


def _fill(t: auth.User, r: dict[str, Any], p: dict[str, Any]) -> dict[str, Any]:
    """The part of a remise the teacher can change after publishing it."""
    from . import correction_routes as CO
    title = " ".join(str(p.get("title") or "").split())[:160]
    if not title:
        raise RM.RemiseError("Donnez un titre au travail.")
    classes = {(c["course"], c["session"], c["key"]): c for c in _classes(t)}
    kept = {RM.target_key(x): x for x in r.get("targets") or []}
    targets = []
    for x in p.get("targets") if isinstance(p.get("targets"), list) else []:
        key = str((x or {}).get("key") or "|")
        c = classes.get((r["course"], r["session"], key)) or kept.get(key)
        if c is None:
            raise RM.RemiseError("Groupe inconnu pour ce cours et cette session.")
        targets.append({"plan": c["plan"], "group": c["group"], "due": RM.clean_due(x.get("due"))})
    if not targets:
        raise RM.RemiseError("Choisissez au moins un groupe.")
    opens = str(p.get("opens") or "").strip()
    if opens:
        opens = PL.to_date(opens).isoformat()
    points = CR.parse_number(p.get("points")) or 10
    if not 0 < points <= 1000:
        raise RM.RemiseError("Points invalides")
    CO._clean_place(r["course"], r["session"])
    return {**r, "title": title, "instructions": str(p.get("instructions") or "").strip()[:2000], "targets": targets, "opens": opens,
            "formats": _formats(p.get("formats") or [], r["kind"]), "late": p.get("late") is not False, "points": points}


def _read(payload: str, file: UploadFile | None) -> tuple[dict[str, Any], bytes | None]:
    try:
        p = json.loads(payload)
    except ValueError as exc:
        raise HTTPException(422, "Demande illisible") from exc
    if not isinstance(p, dict):
        raise HTTPException(422, "Demande illisible")
    data = file.file.read(RM.MAX_STATEMENT + 1) if file is not None else None
    if data is not None and len(data) > RM.MAX_STATEMENT:
        raise HTTPException(413, "Énoncé trop volumineux (20 Mo au maximum)")
    return p, data


def _mode(p: dict[str, Any], r: dict[str, Any]) -> str:
    mode = p.get("statement") if p.get("statement") in {"auto", "file", "none"} else "auto"
    return "file" if mode == "auto" and r["kind"] == "devoir" and not r["folder"] else mode


@router.post("/api/remises")
def publish(payload: str = Form(...), file: UploadFile | None = File(None)) -> dict[str, Any]:
    """payload (JSON): {kind: devoir|lab, course, session, folder (a homework made here) | lab + variant, title, targets:
    [{key, due}], formats, late, opens, instructions, points, statement: auto|file|none}; file: the énoncé (PDF)."""
    from . import correction_routes as CO
    t = _teacher()
    p, data = _read(payload, file)
    try:
        kind = p.get("kind")
        if kind not in RM.KINDS:
            raise RM.RemiseError("Type de travail inconnu")
        course, session = CO._clean_place(str(p.get("course") or ""), str(p.get("session") or ""))
        r: dict[str, Any] = {"id": uuid.uuid4().hex[:12], "kind": kind, "course": course, "session": session, "folder": "", "lab": "",
                             "variant": "", "job": "", "created_at": RM.now().isoformat()}
        if kind == "lab":
            lab, r["variant"] = CO._lab_variant(str(p.get("lab") or ""), str(p.get("variant") or ""))
            r["lab"], r["course"] = lab.id, lab.course
        else:
            r["folder"] = str(p.get("folder") or "")
        r = _fill(t, r, p)
        st = _store()
        r["statement"] = _mode(p, r)
        try:
            r["statements"] = _statements(st, r, r["statement"], data)
            st.save(r)
        except Exception:
            shutil.rmtree(st.path(r["id"]), ignore_errors=True)
            raise
    except (RM.RemiseError, PL.PlanError, FileNotFoundError) as exc:
        raise _err(exc) from exc
    return _view(t, r)


@router.put("/api/remises/{rid}")
def edit(rid: str, payload: str = Form(...), file: UploadFile | None = File(None)) -> dict[str, Any]:
    t = _teacher()
    p, data = _read(payload, file)
    st = _store()
    try:
        r = _fill(t, _load(rid), p)
        r["statement"] = _mode(p, r)
        # a homework students already answered keeps the énoncé they had, even if it was produced again since
        frozen = r["kind"] == "devoir" and r["statement"] == "auto" and st.depots(rid) and r.get("statements")
        made = dict.fromkeys(map(RM.target_key, r["targets"]), next(iter(r["statements"].values()))) if frozen \
            else _statements(st, r, r["statement"], data)
        with RM._lock:
            r["statements"], r["job"] = made, st.load(rid)["job"]      # the first deposit may have come meanwhile
            st.save(r)
    except (RM.RemiseError, PL.PlanError, FileNotFoundError) as exc:
        raise _err(exc) from exc
    return _view(t, r)


# ------------------------------------------------------------------ the teacher: who handed in
def _view(t: auth.User, r: dict[str, Any], *, students: bool = False) -> dict[str, Any]:
    st = _store()
    everyone = st.depots(r["id"])
    depots = {d["student_id"]: d for d in everyone}
    people = RM.roster(t, teams.current.get(), r)
    job = RM._job(CR.Store(st.root), r)
    rows = []
    for s, target in people:
        d = depots.pop(s.id, None)
        rows.append(_row(st, r, s.id, s.name, target["group"], d, job, None if d else RM.mate_of(everyone, s.name, s.id)))
    for d in depots.values():        # handed in, then removed from the class
        rows.append(_row(st, r, d["student_id"], d["name"], d["target"].split("|")[-1], d, job, None))
    copies = (job or {}).get("copies") or []
    out = {k: r[k] for k in ("id", "kind", "title", "course", "session", "folder", "lab", "variant", "formats", "late", "opens", "instructions",
                             "points", "statement", "created_at")}
    out |= {"targets": [{**x, "key": RM.target_key(x), "statement": st.statement(r, RM.target_key(x)) is not None} for x in r["targets"]],
            "due": RM.last_due(r), "job": job["id"] if job else "", "n_students": len(people),
            "n_in": sum(1 for x in rows if x["files"] or x["with"]), "n_copies": sum(1 for x in rows if x["files"]),
            "n_late": sum(1 for x in rows if x["late"]), "n_incomplete": sum(1 for x in rows if x["missing"]),
            "n_to_read": sum(1 for c in copies if c.get("status") == "pending"), "n_confirmed": sum(1 for c in copies if c.get("confirmed"))}
    return out | ({"students": rows} if students else {})


def _row(st: RM.Store, r: dict[str, Any], sid: int, name: str, group: str, d: dict[str, Any] | None, job: dict[str, Any] | None,
         mate: dict[str, Any] | None) -> dict[str, Any]:
    raw = d or st.depot(r["id"], sid) or {}
    return {"id": sid, "name": name, "group": group, "at": d["at"] if d else "", "late": bool(d and d["late"]),
            "missing": RM.missing(r["formats"], [f["name"] for f in d["files"]]) if d else [], "team": d["team"] if d else [],
            "files": [{k: f[k] for k in ("file", "name", "size")} for f in d["files"]] if d else [], "with": mate["name"] if mate else "",
            "reopened": bool(raw.get("reopened")), "locked": not RM.state(st, r, {"due": "9999"}, sid, job)["open"]}


@router.get("/api/remises")
def list_remises() -> dict[str, Any]:
    t = _teacher()
    return {"items": [_view(t, r) for r in _store().all()]}


@router.get("/api/remises/{rid}")
def get_remise(rid: str) -> dict[str, Any]:
    return _view(_teacher(), _load(rid), students=True)


@router.delete("/api/remises/{rid}")
def delete_remise(rid: str) -> dict[str, Any]:
    """Students no longer see it. The correction made from their copies stays."""
    r = _load(rid)
    tid = _api().trash_private("remise", f"Travail à remettre : {r['title']}", [("root", _store().path(rid))])
    return {"deleted": tid is not None, "trash_id": tid}


@router.post("/api/remises/{rid}/corriger")
def correct(rid: str) -> dict[str, str]:
    """The correction that holds the students' copies."""
    try:
        return {"job": RM.ensure_job(_store(), _load(rid))["id"]}
    except (RM.RemiseError, CR.CorrectionError) as exc:
        raise _err(exc) from exc


@router.put("/api/remises/{rid}/etudiants/{sid}")
def let_again(rid: str, sid: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """{reopened}: this student can hand in again, even late or after their copy was read."""
    t, r = _teacher(), _load(rid)
    if sid not in {s.id for s, _ in RM.roster(t, teams.current.get(), r)}:
        raise HTTPException(404, "Étudiant introuvable")
    RM.reopen(_store(), rid, sid, payload.get("reopened") is True)
    return _view(t, r, students=True)


@router.get("/api/remises/{rid}/etudiants/{sid}/{name}")
def handed_in(rid: str, sid: int, name: str) -> FileResponse:
    _load(rid)
    return _file(_store().file(rid, sid, name) if RM.safe_file(name) else None, name)


@router.get("/api/remises/{rid}/enonce.pdf")
def teacher_statement(rid: str, groupe: str = "") -> FileResponse:
    r = _load(rid)
    return _file(_store().statement(r, groupe or RM.target_key(r["targets"][0])), CR.safe_name(r["title"]) + ".pdf")


# ------------------------------------------------------------------ the student
def _mine(eid: int, rid: str):
    me = _me()
    found = RM.find(me, eid, rid)
    if found is None:
        raise HTTPException(404, "Travail introuvable")
    return me, found


def _student_view(me: ST.Student, found) -> dict[str, Any]:
    eid, teacher, st, r, target, _ = found
    d = st.depot(r["id"], me.id)
    d = d if d and d["files"] else None
    can = RM.state(st, r, target, me.id)
    mate = RM.mate_of(st.depots(r["id"]), me.name, me.id) if r["kind"] == "lab" and d is None else None
    return {"id": r["id"], "enrolment": eid, "teacher": teacher.name, "kind": r["kind"], "title": r["title"], "course": r["course"],
            "session": r["session"], "due": target["due"], "instructions": r["instructions"],
            "statement": st.statement(r, RM.target_key(target)) is not None, "open": can["open"], "reason": can["reason"], "overdue": can["late"],
            "formats": [{"kind": k, "label": LB.FILE_KIND_LABELS[k], "ext": list(LB.FILE_KINDS[k])} for k in r["formats"]],
            "accept": sorted(RM.allowed(r)), "handed_by": mate["name"] if mate else "",
            "depot": d and {"at": d["at"], "late": d["late"], "team": d["team"], "missing": RM.missing(r["formats"], [f["name"] for f in d["files"]]),
                            "files": [{k: f[k] for k in ("file", "name", "size")} for f in d["files"]]}}


@router.get("/api/etudiant/travaux")
def my_work() -> dict[str, Any]:
    me = _me()
    items = [_student_view(me, x) for x in RM.for_student(me)]
    return {"now": RM.now().isoformat(timespec="minutes"), "items": sorted(items, key=lambda x: (x["due"], x["title"]))}


@router.get("/api/etudiant/travaux/{eid}/{rid}")
def one_work(eid: int, rid: str) -> dict[str, Any]:
    return _student_view(*_mine(eid, rid))


@router.get("/api/etudiant/travaux/{eid}/{rid}/enonce.pdf")
def my_statement(eid: int, rid: str) -> FileResponse:
    _, (_, _, st, r, target, _) = _mine(eid, rid)
    return _file(st.statement(r, RM.target_key(target)), CR.safe_name(r["title"]) + ".pdf", download=True)


@router.get("/api/etudiant/travaux/{eid}/{rid}/fichiers/{name}")
def my_file(eid: int, rid: str, name: str) -> FileResponse:
    me, (_, _, st, r, _, _) = _mine(eid, rid)
    return _file(st.file(rid, me.id, name) if RM.safe_file(name) else None, name)


def _hand_in(me: ST.Student, eid: int, rid: str, uploads: list[tuple[str, bytes]], **kw: Any) -> dict[str, Any]:
    """Also from the phone page, which has no signed-in user: the rights are looked up again here."""
    limiter.check(f"student-depot:{me.id}", *DEPOSITS)
    limiter.hit(f"student-depot:{me.id}")
    found = RM.find(me, eid, rid)
    if found is None:
        raise HTTPException(404, "Travail introuvable")
    _, teacher, st, r, target, c = found
    had = (RM._copy_of(RM._job(CR.Store(st.root), r), me.id) or {}).get("confirmed")
    try:
        RM.hand_in(st, rid, target, me, uploads, **kw)
    except (RM.RemiseError, CR.CorrectionError) as exc:
        raise _err(exc) from exc
    r = st.load(rid)
    if had and (job := RM._job(CR.Store(st.root), r)):
        from . import results_routes as RR
        with ST.as_teacher(teacher, c["space"]):
            RR.sync_correction(job)      # a copy handed in again takes back the mark of the old one
    return _student_view(me, (eid, teacher, st, r, target, c))


def _uploads(files: list[UploadFile], limit: int = RM.MAX_FILE) -> list[tuple[str, bytes]]:
    out = []
    for f in files[:41]:
        b = f.file.read(limit + 1)
        if len(b) > limit:
            raise HTTPException(413, f"« {f.filename} » est trop gros ({limit // 1024 ** 2} Mo au plus).")
        out.append((f.filename or "fichier", b))
    return out


@router.post("/api/etudiant/travaux/{eid}/{rid}")
def deposit(eid: int, rid: str, keep: str = Form(""), team: str = Form(""), files: list[UploadFile] = File(default=[])) -> dict[str, Any]:
    """keep (JSON list): the files already handed in that stay; team (JSON list): the teammates, for a lab."""
    me = _me()
    try:
        keep_, team_ = (json.loads(x) if x else None for x in (keep, team))
    except ValueError as exc:
        raise HTTPException(422, "Demande illisible") from exc
    if not all(x is None or (isinstance(x, list) and all(isinstance(y, str) for y in x)) for x in (keep_, team_)):
        raise HTTPException(422, "Demande illisible")
    return _hand_in(me, eid, rid, _uploads(files), keep=keep_, team=team_)


@router.post("/api/etudiant/travaux/{eid}/{rid}/telephone")
def phone_link(request: Request, eid: int, rid: str) -> dict[str, Any]:
    """A link to the page that takes the pages in photo, for this work and this student only, for 30 minutes: as a QR
    code on a computer, opened at once on a phone."""
    me, (_, _, st, r, _, _) = _mine(eid, rid)
    limiter.check(f"student-phone:{me.id}", *DEPOSITS)
    limiter.hit(f"student-phone:{me.id}")
    s = PH.create(st.root, f"etudiant:{me.id}", "travail", r["title"], {"eid": str(eid), "rid": rid}, folder=False)
    base, warning = PH.phone_url(str(request.base_url), desktop=False)
    url = f"{base}/m/{s.token}"
    return {"path": f"/m/{s.token}", "url": url, "qr": PH.qr_svg(url), "warning": warning, "minutes": PH.TTL // 60}


def _phone_student(s: PH.PhoneSession) -> ST.Student:
    u = auth.store().user_by_id(int(s.owner.split(":")[1]))
    if u is None or u.status != "approved" or not u.is_student:
        raise HTTPException(404, "Lien inconnu : scannez de nouveau le code QR")
    return ST.get(u)


def phone_info(s: PH.PhoneSession) -> dict[str, Any]:
    me = _phone_student(s)
    found = RM.find(me, int(s.target["eid"]), s.target["rid"])
    if found is None:
        raise HTTPException(404, "Ce travail n'est plus publié.")
    v = _student_view(me, found)
    return {k: v[k] for k in ("due", "open", "reason", "overdue", "accept", "depot")} | {"student": me.name, "formats": [f["label"] for f in v["formats"]]}


def phone_deposit(s: PH.PhoneSession, photos: list[tuple[str, bytes]]) -> dict[str, Any]:
    _hand_in(_phone_student(s), int(s.target["eid"]), s.target["rid"], photos)
    return phone_info(s)
