"""Student accounts (web app): one's own marks, corrected copies and class schedule,
read-only, and the « travaux à remettre » of the teacher, where a student hands in their copy (remises.py).

A student signs up with their name, their numéro de demande d'admission (DA) and a teacher. The account opens
nothing by itself: that teacher, and nobody else, accepts the student into one or more of their classes (an
*enrolment*). The access to a class closes GRACE_DAYS after the end of its semester.

What keeps a student to their own data:
- the middleware (auth_routes) refuses a student every address of the API but /api/etudiant/ and their session;
- /api/etudiant/ never takes a name or a DA: the student is the one signed in, and every request looks their row
  up again in the evaluations of the teachers who accepted them, for the course and the semester they are in;
- a teacher's marks stay hidden until the teacher publishes the evaluation (results.py, `published`).

Rows of marks are matched on the DA. A row without a DA (a scanned copy often has only a name) is matched on the
full name, and only when nobody else could be meant.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from . import auth, results as RS, teams
from .auth import AuthError, User

GRACE_DAYS = 30          # after the last day of the semester (finals included): time to see the final marks
KEEP_DAYS = 180          # an account that opens nothing and is not used any more is deleted
MAX_TEACHERS = 12        # per student
DA_RE = re.compile(r"^\d{5,10}$")
_SOURCE_RE = re.compile(r"^correction:([a-f0-9]{12})/([^#/]+)(?:#\d+)?$")


# ------------------------------------------------------------------ what a whole class reads
class ClassCache:
    """What every student of a class gets alike (its dated schedule, its title), computed once for all of them:
    reading a teacher's library for each student would hold the server for minutes when 1000 of them open the page.

    Only for data that depends on the class. Who may read it is checked on each request, before asking here. Any
    change made by a teacher in the app clears it (AuthMiddleware); TTL covers files changed by hand on the server."""
    TTL = 60.0
    MAX = 2000

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._making: dict[tuple, threading.Lock] = {}
        self._kept: dict[tuple, tuple[float, Any]] = {}
        self._round = 0

    def clear(self) -> None:
        with self._lock:
            self._round += 1
            self._kept.clear()

    def _fresh(self, key: tuple) -> tuple[float, Any] | None:
        hit = self._kept.get(key)
        return hit if hit and time.monotonic() - hit[0] < self.TTL else None

    def get(self, key: tuple, make: Callable[[], Any]) -> Any:
        with self._lock:
            if hit := self._fresh(key):
                return hit[1]
            one = self._making.setdefault(key, threading.Lock())
        with one:   # the rest of the class waits for the first student's answer
            with self._lock:
                if hit := self._fresh(key):
                    return hit[1]
                started = self._round
            try:
                value = make()
                with self._lock:
                    if started == self._round:   # else a teacher saved meanwhile: this may be the old version
                        if len(self._kept) >= self.MAX:
                            self._kept.clear()
                        self._kept[key] = (time.monotonic(), value)
                return value
            finally:
                with self._lock:
                    self._making.pop(key, None)


class_cache = ClassCache()


# ------------------------------------------------------------------ people
@dataclass
class Student:
    id: int
    first_name: str
    last_name: str
    da: str
    email: str = ""

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"


_COLS = "s.user_id, s.first_name, s.last_name, s.da, u.email"


def get(user: User) -> Student:
    rows = auth.store().q(f"SELECT {_COLS} FROM students s JOIN users u ON u.id = s.user_id WHERE u.id = ?", (user.id,))
    if not rows:
        raise AuthError(403, "Réservé aux comptes étudiants")
    return Student(*rows[0])


def teachers() -> list[dict[str, Any]]:
    """The teachers a student can choose: names only, this list is public (sign-up form)."""
    rows = auth.store().q("SELECT id, name FROM users WHERE status = 'approved' AND role != 'student' ORDER BY name COLLATE NOCASE")
    return [{"id": i, "name": n} for i, n in rows]


def check_teacher(teacher_id: Any) -> int:
    if not isinstance(teacher_id, int) or isinstance(teacher_id, bool) or teacher_id not in {t["id"] for t in teachers()}:
        raise AuthError(400, "Choisissez votre enseignant dans la liste.")
    return teacher_id


def clean_identity(first: str, last: str, da: str) -> tuple[str, str, str]:
    first, last, da = " ".join(first.split()), " ".join(last.split()), RS.clean_da(da)
    if not RS.norm_name(first) or not RS.norm_name(last):
        raise AuthError(400, "Indiquez votre prénom et votre nom.")
    if not DA_RE.match(da):
        raise AuthError(400, "Le numéro d'admission (DA) ne contient que des chiffres, 7 le plus souvent.")
    return first, last, da


def create(email: str, password: str, first: str, last: str, da: str, teacher_id: int) -> None:
    s = auth.store()
    # « approved »: the account can sign in, but it shows nothing until a teacher accepts it
    u = s.create_user(email, f"{first} {last}", password, role="student", status="approved", library="__etudiant__")
    s.x("INSERT INTO students (user_id, first_name, last_name, da) VALUES (?, ?, ?, ?)", (u.id, first, last, da))
    request(u.id, teacher_id)


def purge(now: float | None = None) -> int:
    """Delete the student accounts that have not been used, and have opened nothing, for KEEP_DAYS."""
    s = auth.store()
    limit = (now or auth._now()) - KEEP_DAYS * 86400
    n = 0
    for uid, used in s.q("SELECT id, MAX(created_at, COALESCE(last_login, 0)) FROM users WHERE role = 'student'"):
        if used >= limit:
            continue
        mine = enrolments(student_id=uid)
        ends = [dt.datetime.combine(dt.date.fromisoformat(c["ends"]), dt.time()).timestamp() for e in mine for c in e.classes]
        if any(x >= limit for x in [*ends, *(e.created_at for e in mine)]):
            continue
        s.delete_user(uid)
        n += 1
    return n


# ------------------------------------------------------------------ enrolments
@dataclass
class Enrolment:
    id: int
    student_id: int
    teacher_id: int
    status: str                       # pending | accepted | refused
    classes: list[dict[str, Any]]     # [{space, course, plan, group, session, ends}], see class_options
    created_at: float
    decided_at: float | None

    def active(self, today: dt.date | None = None) -> list[tuple[int, dict[str, Any]]]:
        """(index, class) of the classes this enrolment opens today."""
        if self.status != "accepted":
            return []
        day = (today or dt.date.today()).isoformat()
        return [(i, c) for i, c in enumerate(self.classes) if closes(c) >= day]


def closes(c: dict[str, Any]) -> str:
    """The last day a class can be seen."""
    return (dt.date.fromisoformat(c["ends"]) + dt.timedelta(days=GRACE_DAYS)).isoformat()


def enrolments(**where: int) -> list[Enrolment]:
    cond = " AND ".join(f"{k} = ?" for k in where)
    rows = auth.store().q("SELECT id, student_id, teacher_id, status, classes, created_at, decided_at FROM enrolments "
                          f"WHERE {cond} ORDER BY created_at DESC, id DESC", tuple(where.values()))
    return [Enrolment(*r[:4], json.loads(r[4]), *r[5:]) for r in rows]


def request(student_id: int, teacher_id: int) -> None:
    """Ask a teacher to be accepted; asking again after a refusal, or for a new semester, is a new request."""
    s = auth.store()
    mine = enrolments(student_id=student_id)
    old = next((e for e in mine if e.teacher_id == teacher_id), None)
    if old is None:
        if len(mine) >= MAX_TEACHERS:
            raise AuthError(400, f"Au plus {MAX_TEACHERS} enseignants par compte.")
        s.x("INSERT INTO enrolments (student_id, teacher_id, status, classes, created_at) VALUES (?, ?, 'pending', '[]', ?)",
            (student_id, teacher_id, auth._now()))
        return
    if old.status == "pending":
        raise AuthError(409, "Votre demande à cet enseignant est déjà en attente.")
    if old.active():
        raise AuthError(409, "Cet enseignant vous a déjà accepté. Il peut lui-même vous ajouter à un autre de ses cours.")
    s.x("UPDATE enrolments SET status = 'pending', classes = '[]', created_at = ?, decided_at = NULL WHERE id = ?",
        (auth._now(), old.id))


def pending_count(teacher: User) -> int:
    return auth.store().q("SELECT COUNT(*) FROM enrolments e JOIN users u ON u.id = e.student_id "
                          "WHERE e.teacher_id = ? AND e.status = 'pending' AND u.status = 'approved'", (teacher.id,))[0][0]


def _roster(teacher: User) -> list[tuple[Enrolment, Student]]:
    """Every student who asked this teacher (disabled accounts left out)."""
    rows = auth.store().q(f"SELECT {_COLS} FROM students s JOIN users u ON u.id = s.user_id "
                          "JOIN enrolments e ON e.student_id = u.id WHERE e.teacher_id = ? AND u.status = 'approved'", (teacher.id,))
    people = {r[0]: Student(*r) for r in rows}
    return [(e, people[e.student_id]) for e in enrolments(teacher_id=teacher.id) if e.student_id in people]


def teacher_enrolment(teacher: User, eid: int) -> tuple[Enrolment, Student]:
    """One of this teacher's own requests: a colleague's, or an unknown one, is « introuvable »."""
    found = next(((e, s) for e, s in _roster(teacher) if e.id == eid), None)
    if not found:
        raise AuthError(404, "Demande introuvable")
    return found


def accept(teacher: User, eid: int, keys: list[str]) -> None:
    """Accept a student into the chosen classes (also used to change the classes of an accepted student)."""
    e, stu = teacher_enrolment(teacher, eid)
    kept = {c["key"]: c for c in e.classes}      # a class that is over is no longer offered, but may stay
    options = {c["key"]: c for c in class_options(teacher)} | kept
    if not keys or any(k not in options for k in keys):
        raise AuthError(400, "Choisissez au moins un de vos cours.")
    twin = next((s for o, s in _roster(teacher) if o.id != eid and s.da == stu.da and o.active()), None)
    if twin:
        raise AuthError(409, f"Un autre compte avec ce numéro d'admission est déjà accepté ({twin.name}, {twin.email}). "
                             "Retirez-le d'abord si c'est le mauvais.")
    classes = [{k: options[key][k] for k in ("key", "space", "course", "plan", "group", "session", "ends")}
               for key in dict.fromkeys(keys)]
    auth.store().x("UPDATE enrolments SET status = 'accepted', classes = ?, decided_at = ? WHERE id = ?",
                   (json.dumps(classes, ensure_ascii=False), auth._now(), eid))


def refuse(teacher: User, eid: int) -> None:
    """Refuse a request, or remove a student already accepted: the access closes at once."""
    teacher_enrolment(teacher, eid)
    auth.store().x("UPDATE enrolments SET status = 'refused', classes = '[]', decided_at = ? WHERE id = ?", (auth._now(), eid))


# ------------------------------------------------------------------ a teacher's libraries
@contextmanager
def as_teacher(teacher: User, space: int) -> Iterator[None]:
    """Read a teacher's library (0: their own, else a team's) for the time of a block. Only for code that then
    hands a student their own data, or the teacher themself theirs."""
    token = auth.current_user.set(teacher)
    try:
        with teams.use(space):
            yield
    finally:
        auth.current_user.reset(token)


def spaces(teacher: User) -> dict[int, str]:
    """{0: "", team id: team name}: the libraries this teacher works in today."""
    out = {0: ""}
    if teams.available():
        out |= dict(auth.store().q("SELECT t.id, t.name FROM teams t JOIN team_members m ON m.team_id = t.id "
                                   "WHERE m.user_id = ? ORDER BY t.name", (teacher.id,)))
    return out


def _private(teacher: User, space: int) -> Path:
    with as_teacher(teacher, space):
        return teams.private_root(teams.root(space) if space else auth.library_root(teacher))


def all_sets(teacher: User) -> Iterator[tuple[Path, dict[str, Any]]]:
    """(private folder, evaluation) of everything this teacher marked, in every library they work in."""
    for space in spaces(teacher):
        root = _private(teacher, space)
        for rs in RS.Store(root).all():
            yield root, rs


def code_end(code: str) -> dt.date | None:
    """The end of a semester that has no échéancier: A26 -> 2026-12-31."""
    m = re.fullmatch(r"([HEA])(\d{2})", code)
    if not m:
        return None
    month, day = {"H": (6, 15), "E": (8, 31), "A": (12, 31)}[m[1]]
    return dt.date(2000 + int(m[2]), month, day)


def class_options(teacher: User) -> list[dict[str, Any]]:
    """The classes a teacher can accept a student into: each group of their échéanciers whose semester is not over,
    then their courses without an échéancier, for this semester and the next (marks only, no schedule)."""
    from . import api, planner as PL
    from .generate import session_code
    out: list[dict[str, Any]] = []
    today = dt.date.today()

    def add(space: int, course: str, plan: str, group: str, session: str, ends: dt.date | None, label: str) -> None:
        if ends is None or ends + dt.timedelta(days=GRACE_DAYS) < today:
            return
        out.append({"key": "|".join((str(space), course, plan, group, session)), "space": space, "team": names[space],
                    "course": course, "plan": plan, "group": group, "session": session, "ends": ends.isoformat(), "title": label})

    names = spaces(teacher)
    bare: list[tuple[int, str, str]] = []
    for space in names:
        with as_teacher(teacher, space):
            cfg = api.lib().config
            letters = cfg.get("sessions")
            st = PL.PlanStore(api.own_lib().root)
            for course, name in st.plan_ids():
                try:
                    plan = st.plan(course, name)
                    cal = st.calendar(plan.calendar)
                except (PL.PlanError, ValueError, OSError):
                    continue
                for g in plan.group_codes:
                    add(space, course, name, g, cal.session or session_code(cal.start, letters), api.link_expiry(cal),
                        course_title(cfg, course))
            if not space:
                codes = dict.fromkeys(session_code(today + dt.timedelta(days=d), letters) for d in (0, 45, 150))
                bare = [(space, c, s) for s in list(codes)[:2] for c in api.own_lib().courses()]
                titles = {c: course_title(cfg, c) for _, c, _ in bare}
    have = {(c["course"], c["session"]) for c in out}
    for space, course, session in bare:
        if (course, session) not in have:
            add(space, course, "", "", session, code_end(session), titles[course])
    return out


def course_title(cfg: dict[str, Any], course: str) -> str:
    info = (cfg.get("courses") or {}).get(course) or {}
    return str(info.get("full_title") or info.get("title") or "") if isinstance(info, dict) else ""


# ------------------------------------------------------------------ whose row is it
def _tokens(name: str) -> set[str]:
    return set(RS.norm_name(name).split())


def match_row(rs: dict[str, Any], stu: Student, homonym: bool) -> dict[str, Any] | None:
    """The student's row in an evaluation, or None. `homonym`: another student of this teacher has the same name,
    so a name alone says nothing."""
    rows = rs.get("students") or []
    for r in rows:
        # the names must have something in common: a DA typed for someone else opens nothing
        if r.get("da") and RS.clean_da(r["da"]) == stu.da and _tokens(r.get("name", "")) & _tokens(stu.name):
            return r
    if homonym or any(RS.clean_da(r.get("da")) == stu.da for r in rows):
        return None
    same = [r for r in rows if RS.norm_name(r.get("name", "")) == RS.norm_name(stu.name)]
    return same[0] if len(same) == 1 and not same[0].get("da") else None


def homonyms(teacher: User) -> set[str]:
    """The names shared by several accepted students of a teacher."""
    n = Counter(RS.norm_name(s.name) for e, s in _roster(teacher) if e.active())
    return {k for k, v in n.items() if v > 1}


def linked(teacher: User, rs: dict[str, Any]) -> dict[str, Any]:
    """For the teacher, before publishing: how many accepted students of this course will see their mark, and who
    will not because no row is surely theirs."""
    here = [s for e, s in _roster(teacher) if any((c["course"], c["session"]) == (rs.get("course"), rs.get("session"))
                                                  for _, c in e.active())]
    twins = homonyms(teacher)
    lost = [s.name for s in here if match_row(rs, s, RS.norm_name(s.name) in twins) is None]
    return {"accepted": len(here), "linked": len(here) - len(lost), "unlinked": sorted(lost, key=RS.norm_name)}


def identity_checks(teacher: User) -> dict[str, dict[str, str]]:
    """What the teacher's marks already say: {"da": {da: name}, "name": {normalized name: da}}."""
    das: dict[str, str] = {}
    names: dict[str, str] = {}
    for _, rs in all_sets(teacher):
        for r in rs.get("students") or []:
            if r.get("da"):
                das[RS.clean_da(r["da"])] = r["name"]
                names[RS.norm_name(r["name"])] = RS.clean_da(r["da"])
    return {"da": das, "name": names}


def check_of(stu: Student, known: dict[str, dict[str, str]]) -> dict[str, str]:
    """{"level": ok | warning | unknown, "text"}: does this request agree with the teacher's marks?"""
    name, da = known["da"].get(stu.da), known["name"].get(RS.norm_name(stu.name))
    if name and RS.norm_name(name) == RS.norm_name(stu.name):
        return {"level": "ok", "text": "Nom et numéro d'admission identiques à vos notes"}
    if name:
        return {"level": "warning", "text": f"Dans vos notes, ce numéro d'admission est celui de {name}"}
    if da:
        return {"level": "warning", "text": f"Dans vos notes, {stu.name} a un autre numéro d'admission ({da})"}
    return {"level": "unknown", "text": ""}


# ------------------------------------------------------------------ what a student sees
@dataclass
class Found:
    """One published evaluation, with the row of the student who asks and nothing about anyone else."""
    enrolment: Enrolment
    root: Path
    rs: dict[str, Any]
    row: dict[str, Any]

    def copy(self) -> tuple[Path, dict[str, Any], dict[str, Any]] | None:
        """(folder of the correction, correction, copy) of the student's corrected copy, when the teacher publishes
        the copies and this one is confirmed and still the student's."""
        from . import correction as CR
        if not (self.rs.get("published") or {}).get("copies"):
            return None
        m = _SOURCE_RE.match(str(self.row.get("source") or ""))
        if not m:
            return None
        store = CR.Store(self.root)
        try:
            job = store.load(m[1])
        except (CR.CorrectionError, OSError, ValueError):
            return None
        c = next((c for c in job.get("copies") or [] if c["id"] == m[2]), None)
        if c is None or not c.get("confirmed") or not c.get("result"):
            return None
        # the copy was given to someone else since the marks were copied: not this student's any more
        if RS.norm_name(self.row.get("copy_name") or self.row["name"]) not in {RS.norm_name(n) for n in CR.members_of(c)}:
            return None
        return store.job_dir(job["id"]), job, c


def _teacher(e: Enrolment) -> User | None:
    t = auth.store().user_by_id(e.teacher_id)
    return t if t and t.status == "approved" and not t.is_student else None


def published(stu: Student) -> Iterator[Found]:
    for e in enrolments(student_id=stu.id):
        places = {(c["course"], c["session"]) for _, c in e.active()}
        teacher = _teacher(e) if places else None
        if teacher is None:
            continue
        homonym = RS.norm_name(stu.name) in homonyms(teacher)
        for root, rs in all_sets(teacher):
            if not rs.get("published") or (rs.get("course"), rs.get("session")) not in places:
                continue
            row = match_row(rs, stu, homonym)
            if row is not None:
                yield Found(e, root, rs, row)


def _questions(rs: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if rs["kind"] == "lab":
        return [{"label": i["label"], "points": i["pts"], "max": i["max"], "parts": []} for i in items]
    out: dict[int, dict[str, Any]] = {}
    for i in items:
        q = out.setdefault(i["number"], {"label": f"Question {i['number']}", "points": i["q_pts"] or 0.0, "max": i["q_max"], "parts": []})
        if i["pts"] is not None:
            q["points"] = round(q["points"] + i["pts"], 4)
            if i["part"]:
                q["parts"].append({"label": f"{i['part']})", "points": i["pts"], "max": i["max"]})
    return list(out.values())


def voices(found: tuple[Path, dict[str, Any], dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The voice comments of a student's corrected copy (Found.copy), named as in its PDF."""
    from . import copy_audio as CA, corrected_pdf as CP
    if found is None or not found[2].get("audio"):
        return []
    folder, _, copy = found
    comments = CP.comments_of(copy)
    said = {c["key"]: (c["title"], CP._where(c["anchor"])) for c in comments} | {CA.GENERAL: ("Commentaire général", "")}
    return [{"file": p.name, "seconds": copy["audio"][k]["seconds"], "title": said[k][0], "where": said[k][1]}
            for k, (_, p) in CA.handed_back(folder, comments, copy).items()]


def evaluation_view(f: Found) -> dict[str, Any] | None:
    rs, row = f.rs, f.row
    res = RS.row_result(rs, row)
    if res is None and not row.get("absent"):
        return None          # nothing entered yet for this student
    copy = f.copy()
    title = str(rs.get("title") or "")
    tail = f" · {rs.get('session')}"
    return {"id": rs["id"], "kind": rs["kind"], "title": title.removesuffix(tail), "course": rs.get("course"),
            "session": rs.get("session"), "date": rs.get("date") or "", "teacher_id": f.enrolment.teacher_id,
            "absent": bool(row.get("absent")), "total": res["total"] if res else None, "max": res["max"] if res else None,
            "pct": res["pct"] if res else None, "questions": _questions(rs, res["items"]) if res else [],
            "copy": copy is not None, "voices": voices(copy), "published_at": rs["published"].get("at")}


def find_evaluation(stu: Student, set_id: str) -> Found:
    found = next((f for f in published(stu) if f.rs["id"] == set_id), None)
    if found is None:
        raise AuthError(404, "Évaluation introuvable")
    return found


def find_class(stu: Student, eid: int, index: int) -> tuple[User, dict[str, Any]]:
    """The teacher and the class behind a schedule the student asks for."""
    e = next((e for e in enrolments(student_id=stu.id) if e.id == eid), None)
    c = dict(e.active()).get(index) if e else None
    teacher = _teacher(e) if e and c else None
    if not c or teacher is None or c["space"] not in spaces(teacher):
        raise AuthError(404, "Cours introuvable")
    return teacher, c
