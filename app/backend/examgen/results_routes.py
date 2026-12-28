"""/api/resultats: the marks of corrected exams and labs, and the statistics dashboard (see results.py)."""
from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query
from fastapi.responses import Response

from . import auth, correction as CR, results as RS, students as ST

router = APIRouter(prefix="/api/resultats")


def _api():
    from . import api   # late: api includes this router
    return api


def _store() -> RS.Store:
    return RS.Store(_api().private_root())


def _err(exc: Exception) -> HTTPException:
    return HTTPException(404 if "introuvable" in str(exc) else 422, str(exc))


def _pass_pct() -> float:
    try:
        return float(((_api().lib().config.get("results") or {}).get("pass_pct")) or RS.PASS_PCT)
    except (TypeError, ValueError):
        return RS.PASS_PCT


def _session(date: str | None) -> str:
    from .generate import session_code
    try:
        d = dt.date.fromisoformat(str(date)[:10]) if date else dt.date.today()
    except ValueError:
        d = dt.date.today()
    return session_code(d, _api().lib().config.get("sessions"))


def _record(course: str, folder: str, makeup: bool) -> dict[str, Any]:
    d = _api()._export_folder(_api().lib(), course, folder)
    rec = d / ("record_reprise.json" if makeup else "record.json")
    if not rec.is_file():
        raise HTTPException(404, "Cet examen n'a pas de fiche (record.json) : générez-le de nouveau")
    return json.loads(rec.read_text(encoding="utf-8"))


def _groups(course: str, session: str) -> list[dict[str, str]]:
    """The groups of this course and semester, and who teaches each, from the échéanciers."""
    from . import planner as PL
    from .generate import session_code
    api = _api()
    out: dict[str, str] = {}
    try:
        st = api._plans()
        ids = st.plan_ids()
    except Exception:  # noqa: BLE001 - no échéancier: the teacher types the groups
        return []
    for c, n in ids:
        if c != course:
            continue
        try:
            p = st.plan(c, n)
            cal = st.calendar(p.calendar)
        except (PL.PlanError, ValueError, OSError):
            continue
        if (cal.session or session_code(cal.start, api.lib().config.get("sessions"))) != session:
            continue
        for g in p.group_codes:
            if g:
                out.setdefault(str(g), api._plan_teacher(p))
    return [{"code": g, "teacher": t} for g, t in sorted(out.items(), key=lambda kv: (len(kv[0]), kv[0]))]


def _teachers() -> list[str]:
    cfg = _api().lib().config
    names = [str(x) for x in cfg.get("professors") or []]
    if cfg.get("default_professor") and cfg["default_professor"] not in names:
        names.insert(0, str(cfg["default_professor"]))
    return names


# ------------------------------------------------------------------ the corrections feed the results
def sync_corrections() -> None:
    """Copy the confirmed copies of every Correction assistée into its result set."""
    cstore = CR.Store(_api().private_root())
    if not cstore.dir.is_dir():
        return
    store = _store()
    for d in cstore.dir.iterdir():
        try:
            job = json.loads((d / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sync_correction(job, store)


def sync_correction(job: dict[str, Any], store: RS.Store | None = None) -> None:
    """Copy the confirmed copies of one correction into its result set."""
    store = store or _store()
    if job["kind"] == "exam" and not job.get("key"):   # a produced exam: the regular exam and its reprise are two sets
        for makeup in (False, True):
            _sync_produced(RS.part_of(job, makeup), store, makeup)
        return
    confirmed = any(c.get("confirmed") for c in job.get("copies") or [])
    try:
        if job["kind"] == "exam":   # barème typed by the teacher
            if not confirmed and store.find(kind="exam", job=job["id"]) is None:
                return
            session = job.get("session") or _session(job.get("created_at"))
            rs = RS.typed_exam_set(store, job, session=session,
                                   groups=_groups(job["course"], session) if job.get("course") else [])
        else:
            session = job.get("session") or _session(job.get("created_at"))
            variant = str(job.get("variant") or "")
            rs = store.find(kind="lab", lab=job.get("lab"), variant=variant, session=session)
            if rs is None:
                if not confirmed:
                    return
                lab, _ = _api()._get_lab(job["lab"])
                rs = RS.new_lab_set(store, lab.for_variant(variant), session=session, variant=variant,
                                    groups=_groups(lab.course, session))
    except (HTTPException, RS.ResultsError, KeyError, ValueError, OSError):
        return
    if RS.sync_job(rs, job):
        store.save(rs)


def _sync_produced(job: dict[str, Any], store: RS.Store, makeup: bool) -> None:
    """The copies of the regular exam, or those of its reprise (RS.part_of), into the matching result set."""
    try:
        rs = store.find(kind="exam", course=job.get("course"), folder=job.get("folder"), makeup=makeup)
        if rs is None:
            if not any(c.get("confirmed") for c in job["copies"]):
                return
            rec = _record(job["course"], job["folder"], makeup)
            session = _session((rec.get("request") or {}).get("date"))
            rs = RS.new_exam_set(store, _api().lib(), course=job["course"], folder=job["folder"], record=rec,
                                 makeup=makeup, session=session, groups=_groups(job["course"], session))
    except (HTTPException, RS.ResultsError, KeyError, ValueError, OSError):
        return
    if RS.sync_job(rs, job):
        store.save(rs)


def move_correction(job: dict[str, Any]) -> None:
    """The teacher put this correction (a lab, or an exam graded with a barème) under another course or session:
    its marks follow, with the group and teacher typed for each student."""
    store = _store()
    session = job["session"]
    if job["kind"] == "exam":
        rs = store.find(kind="exam", job=job["id"])
        if rs is None:
            return
        base = f"{job.get('title') or 'Examen'} · "
        if rs.get("title") == base + str(rs.get("session") or ""):   # not renamed by the teacher
            rs["title"] = base + session
        rs["course"], rs["session"] = job.get("course") or "", session
        rs["groups"] = rs.get("groups") or (_groups(rs["course"], session) if rs["course"] else [])
        store.save(rs)
        return
    prefix = f"correction:{job['id']}/"
    variant = str(job.get("variant") or "")
    for old in store.all():
        if old.get("kind") != "lab" or old.get("lab") != job.get("lab") or old.get("session") == session:
            continue
        rows = [s for s in old.get("students") or [] if str(s.get("source", "")).startswith(prefix)]
        if not rows:
            continue
        new = store.find(kind="lab", lab=job["lab"], variant=variant, session=session)
        if new is None:   # the same evaluation, in the other session
            title = str(old.get("title") or "")
            tail = f" · {old.get('session')}"
            new = {**old, "id": uuid.uuid4().hex[:12], "session": session, "students": [],
                   "groups": _groups(old.get("course") or "", session),
                   "title": (title[:-len(tail)] if title.endswith(tail) else title) + f" · {session}",
                   "created_at": dt.datetime.now().isoformat(timespec="seconds")}
        new["students"] = [*(new.get("students") or []), *rows]
        store.save(new)   # written before the old one is emptied: a crash in between loses nothing
        old["students"] = [s for s in old["students"] if s not in rows]
        if old["students"]:
            store.save(old)
        else:
            store.delete(old["id"])


# ------------------------------------------------------------------ result sets
@router.get("/sources")
def sources() -> dict[str, Any]:
    """What marks can be entered for: every generated exam (regular and reprise) and every lab with a grid."""
    api = _api()
    exams = []
    for e in api.list_exports():
        for r in e.get("records") or []:
            rq = r.get("request") or {}
            exams.append({"course": e["course"], "folder": e["name"], "makeup": bool(r.get("makeup")),
                          "date": rq.get("date"), "session": _session(rq.get("date")),
                          "label": RS.exam_label(rq.get("exam_number"), bool(r.get("makeup"))),
                          "n_versions": r.get("n_versions"), "professors": rq.get("professors") or []})
    own, _ = api._labs().all()
    labs = [{"id": lab.id, "course": lab.course, "title": lab.title, "number": lab.number, **g}
            for lab in own for g in lab.gradings()]
    return {"exams": exams, "labs": labs, "session": _session(None), "teachers": _teachers()}


@router.get("/sets")
def list_sets() -> list[dict[str, Any]]:
    sync_corrections()
    return sorted((RS.summary(rs) for rs in _store().all()),
                  key=lambda s: (RS.session_key(s.get("session") or ""), s.get("date") or "", s.get("created_at") or ""), reverse=True)


@router.post("/sets")
def create_set(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    kind = str(payload.get("kind") or "")
    store = _store()
    try:
        if kind == "exam":
            course, folder, makeup = str(payload.get("course") or ""), str(payload.get("folder") or ""), bool(payload.get("makeup"))
            rec = _record(course, folder, makeup)
            session = _session((rec.get("request") or {}).get("date"))
            rs = RS.new_exam_set(store, _api().lib(), course=course, folder=folder, record=rec, makeup=makeup,
                                 session=session, groups=_groups(course, session))
        elif kind == "lab":
            lab, _ = _api()._get_lab(str(payload.get("lab") or ""))
            variant = str(payload.get("variant") or "").strip()
            if variant and lab.variant(variant) is None:
                raise HTTPException(422, f"Travail à remettre inconnu pour ce laboratoire : {variant}")
            if not lab.grid_for(variant):
                raise HTTPException(422, "Ce travail à remettre n'a pas de grille d'évaluation : ajoutez-en une dans Laboratoires")
            session = str(payload.get("session") or "").strip().upper() or _session(None)
            profs = [str(p) for p in payload.get("professors") or []]
            rs = RS.new_lab_set(store, lab.for_variant(variant), session=session, professors=profs, variant=variant,
                                groups=_groups(lab.course, session))
        else:
            raise HTTPException(422, "Type d'évaluation inconnu")
    except RS.ResultsError as exc:
        raise _err(exc) from exc
    return _full(rs)


def _full(rs: dict[str, Any]) -> dict[str, Any]:
    out = {**rs, **RS.summary(rs), "columns": RS.columns(rs), "teachers": _teachers(),
           "results": {s["id"]: RS.row_result(rs, s) for s in rs.get("students") or []}}
    for r in out["results"].values():
        if r:
            r.pop("items", None)
    if not rs.get("groups"):
        out["groups"] = _groups(rs.get("course") or "", rs.get("session") or "")
    user = auth.current_user.get() if auth.enabled() else None
    if user:   # student accounts: web app only
        out["audience"] = ST.linked(user, rs)
    return out


def _load(set_id: str) -> dict[str, Any]:
    try:
        return _store().load(set_id)
    except RS.ResultsError as exc:
        raise _err(exc) from exc


@router.get("/sets/{set_id}")
def get_set(set_id: str) -> dict[str, Any]:
    sync_corrections()
    return _full(_load(set_id))


@router.put("/sets/{set_id}")
def save_set(set_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """title, professors, groups [{code, teacher}], students [{id, name, group, teacher, version, absent, scores}]."""
    def apply(rs: dict[str, Any]) -> None:
        if "title" in payload:
            rs["title"] = str(payload["title"] or "").strip()[:160] or rs["title"]
        if isinstance(payload.get("professors"), list):
            rs["professors"] = [str(p).strip() for p in payload["professors"] if str(p).strip()]
        if isinstance(payload.get("groups"), list):
            rs["groups"] = [{"code": str(g.get("code") or "").strip(), "teacher": str(g.get("teacher") or "").strip()}
                            for g in payload["groups"] if str(g.get("code") or "").strip()]
        if isinstance(payload.get("students"), list):
            old = {s["id"]: s for s in rs.get("students") or []}
            rows = []
            for r in payload["students"]:
                prev = old.get(str(r.get("id") or ""))
                if prev is not None:   # keep where the row came from (the correction it was confirmed in)
                    r = {**r, "source": prev.get("source"), "synced": prev.get("synced"), "job": prev.get("job"),
                         "copy_name": prev.get("copy_name")}
                rows.append(r)
            RS.set_students(rs, rows)
    try:
        return _full(_store().update(set_id, apply))
    except RS.ResultsError as exc:
        raise _err(exc) from exc


@router.put("/sets/{set_id}/publication")
def publish_set(set_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """{published, copies}: show this evaluation to the students accepted in the course, or hide it again."""
    if not auth.enabled():
        raise HTTPException(404, "Les comptes étudiants existent dans l'application web seulement")
    try:
        return _full(_store().update(set_id, lambda rs: RS.publish(rs, payload.get("published") is True,
                                                                   payload.get("copies") is not False)))
    except RS.ResultsError as exc:
        raise _err(exc) from exc


@router.post("/sets/{set_id}/import")
def import_rows(set_id: str, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """A table pasted from Excel or a CSV file's text: {text, replace}."""
    info: dict[str, Any] = {}

    def apply(rs: dict[str, Any]) -> None:
        rows, ignored = RS.parse_table(rs, str(payload.get("text") or ""))
        info["imported"] = RS.merge_rows(rs, rows, replace=bool(payload.get("replace")))
        info["ignored_columns"] = ignored
    try:
        rs = _store().update(set_id, apply)
    except RS.ResultsError as exc:
        raise _err(exc) from exc
    return {**_full(rs), **info}


@router.get("/sets/{set_id}/notes.csv")
def template(set_id: str) -> Response:
    rs = _load(set_id)
    name = CR.safe_name(f"{rs.get('course') or ''}_{rs.get('title') or 'notes'}").replace(".", "_") + "_notes.csv"
    return Response(RS.template_csv(rs), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/sets/{set_id}/omnivox.csv")
def omnivox(set_id: str, scale: str = Query("pct"), group: str = Query(""), decimals: int = Query(1, ge=0, le=2),
            absent: str = Query("")) -> Response:
    """The marks as a CSV for Omnivox / Léa (No de DA, Nom, Prénom, Groupe, Note), one group or all."""
    rs = _load(set_id)
    absent = absent.strip()[:10]
    text = RS.omnivox_csv(rs, scale=scale, group=group, decimals=decimals, absent=absent)
    base = f"{rs.get('course') or ''}_{rs.get('title') or 'notes'}" + (f"_gr{group}" if group else "")
    name = CR.safe_name(base).replace(".", "_") + "_Omnivox.csv"
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/sets/{set_id}/omnivox")
def omnivox_preview(set_id: str, scale: str = Query("pct"), group: str = Query(""), decimals: int = Query(1, ge=0, le=2),
                    absent: str = Query("")) -> dict[str, Any]:
    """What the CSV will hold, and the students it cannot be matched on in Léa (no DA)."""
    rs = _load(set_id)
    rows = RS.omnivox_rows(rs, scale=scale, group=group, decimals=decimals, absent=absent.strip()[:10])
    return {"rows": rows, "missing_da": [r["name"] for r in rows if not r["da"]],
            "groups": sorted({str(s.get("group") or "") for s in rs.get("students") or []} - {""}, key=lambda g: (len(g), g))}


@router.get("/eleves")
def students_for_makeup(course: str = Query(...), exam_number: str = Query(...), date: str = Query("")) -> dict[str, Any]:
    """The students of a course this semester (from Résultats), to choose who writes a reprise: absent ones first,
    with the version and mark they got on the regular exam."""
    sync_corrections()
    session = _session(date or None)
    return {"session": session, "students": RS.known_students(_store().all(), course, session, exam_number)}


@router.delete("/sets/{set_id}")
def delete_set(set_id: str) -> dict[str, Any]:
    try:
        st = _store()
        p = st.path(set_id)
        rs = st.load(set_id) if p.is_file() else {}
    except RS.ResultsError as exc:
        raise _err(exc) from exc
    label = " · ".join(str(x) for x in (rs.get("course"), rs.get("title") or rs.get("folder")) if x)
    tid = _api().trash_private("results", f"Notes : {label or set_id}", [("root", p)])
    return {"deleted": tid is not None, "trash_id": tid}


# ------------------------------------------------------------------ dashboard
@router.get("/stats")
def stats(course: str = Query(""), session: str = Query(""), teacher: str = Query(""), group: str = Query(""),
          kind: str = Query(""), set: str = Query("")) -> dict[str, Any]:  # noqa: A002 - query name
    sync_corrections()
    return RS.compute(_store().all(), {"course": course, "session": session, "teacher": teacher, "group": group,
                                       "kind": kind, "set": set}, pass_pct=_pass_pct(),
                      topic_labels=_topic_labels())


def _topic_labels() -> dict[str, str]:
    """Onde_stationnaire -> « Ondes stationnaires »: the names the teacher gave the topics."""
    t = _api().lib().config.get("topics") or {}
    return {str(k): str(v) for k, v in t.items() if v} if isinstance(t, dict) else {}
