"""Student accounts: sign-up, acceptance by the chosen teacher, and nothing but one's own published data."""
import datetime as dt
import json

import pytest

from examgen import auth, correction as CR, results as RS, students as ST
from test_auth import ADMIN, csrf, env, login, new_client  # noqa: F401 (fixture)
from test_teams import call, make_team, trio  # noqa: F401 (fixture)

COURSE, PLAN, SESSION = "203-SN3-RE", "A26-g2", "A26"
PW = "a-good-password-1"


@pytest.fixture(autouse=True)
def during_the_session(monkeypatch):
    """A26 of the starter library ends 2026-12-18; the tests run as on a day of that semester."""
    class Day(dt.date):
        now = dt.date(2026, 10, 20)

        @classmethod
        def today(cls):
            return cls.now
    monkeypatch.setattr(ST.dt, "date", Day)
    yield Day


def sign_up(app, first, last, da, teacher, email=None):
    c = new_client(app)
    email = email or f"{first}.{last}@etu.test".lower().replace("é", "e").replace("ô", "o")
    r = call(c, "POST", "/api/auth/signup", {"account": "etudiant", "first_name": first, "last_name": last, "da": da,
                                              "teacher_id": teacher, "email": email, "password": PW})
    assert r.status_code == 202, r.text
    assert login(c, email, PW).status_code == 200
    return c


def me(c):
    return c.get("/api/auth/state").json()["user"]["id"]


def option(teacher, course=COURSE, plan=PLAN):
    return next(o["key"] for o in teacher.get("/api/etudiants").json()["classes"] if o["course"] == course and o["plan"] == plan)


def eid(teacher, last):
    return next(s["id"] for s in teacher.get("/api/etudiants").json()["students"] if s["last_name"] == last)


def accept(teacher, last, *keys):
    r = call(teacher, "PUT", f"/api/etudiants/{eid(teacher, last)}", {"classes": list(keys) or [option(teacher)]})
    assert r.status_code == 200, r.text


def marks(c):
    r = c.get("/api/etudiant/notes")
    assert r.status_code == 200, r.text
    return r.json()["evaluations"]


def make_lab_set(root, rows, course=COURSE, session=SESSION, sid="a" * 12, title="Labo 1 · A26"):
    RS.Store(root).save({"id": sid, "kind": "lab", "course": course, "folder": "", "makeup": False, "lab": f"{course}/x", "variant": "",
                         "session": session, "date": "2026-10-01", "title": title, "professors": [], "groups": [],
                         "criteria": [{"index": 1, "criterion": "Tableau", "points": 4.0}, {"index": 2, "criterion": "Analyse", "points": 6.0}],
                         "students": [{"id": f"r{i}", "name": n, "da": da, "group": "", "teacher": "", "absent": False, "source": "manuel",
                                       "scores": {"1": a, "2": b}} for i, (n, da, a, b) in enumerate(rows)]})
    return sid


ROWS = [("Tremblay, Julie", "2345678", 4, 5), ("Max Côté", "", 1, 2), ("Léa Roy", "1111111", 3, 3)]


@pytest.fixture()
def classroom(env, trio):  # noqa: F811
    root, app = env
    admin, marie, luc = trio
    return root, app, admin, marie, luc


def publish(teacher, sid, on=True, copies=True, team=0):
    return call(teacher, "PUT", f"/api/resultats/sets/{sid}/publication", {"published": on, "copies": copies}, team=team)


def test_sign_up_form(classroom):
    _, app, admin, marie, _ = classroom
    c = new_client(app)
    people = c.get("/api/auth/teachers").json()["teachers"]
    assert {"id": marie.uid, "name": "Marie Tremblay"} in people and all(set(p) == {"id", "name"} for p in people)
    good = {"account": "etudiant", "first_name": "Julie", "last_name": "Roy", "da": "2345678", "teacher_id": marie.uid,
            "email": "j@etu.test", "password": PW}
    for bad in ({"first_name": ""}, {"last_name": " "}, {"da": "abc"}, {"da": "12"}, {"teacher_id": 999}, {"teacher_id": "1"},
                {"teacher_id": True}, {"email": "x"}, {"password": "court"}):
        assert call(c, "POST", "/api/auth/signup", {**good, **bad}).status_code == 400, bad
    assert call(c, "POST", "/api/auth/signup", good).status_code == 202
    # an address already taken gets the same answer, and changes nothing (a teacher's account included)
    again = call(c, "POST", "/api/auth/signup", {**good, "email": "marie@cegep.test"})
    assert again.status_code == 202 and login(new_client(app), "marie@cegep.test", PW).json()["user"]["role"] == "user"
    student = new_client(app)
    assert login(student, "j@etu.test", PW).json()["user"]["role"] == "student"
    # a student is not someone to choose as a teacher, nor a colleague, nor a request for the administrator
    assert me(student) not in [p["id"] for p in c.get("/api/auth/teachers").json()["teachers"]]
    assert me(student) not in [u["id"] for u in admin.get("/api/shares").json()["users"]]
    users = admin.get("/api/admin/users?status=approved").json()
    assert me(student) not in [u["id"] for u in users["users"]] and users["counts"]["students"] == 1 and users["counts"]["pending"] == 0
    assert [u["id"] for u in admin.get("/api/admin/users?status=students").json()["users"]] == [me(student)]
    assert call(admin, "POST", "/api/teams", {"name": "Eq", "course": COURSE, "plan": PLAN, "user_ids": [me(student)]}).status_code == 400
    assert call(admin, "POST", f"/api/admin/users/{me(student)}/make-admin", {}).status_code == 400


def test_a_whole_class_signs_in_from_one_address(classroom):
    _, app, _, marie, _ = classroom
    for i in range(35):
        sign_up(app, "Élève", f"Numéro {i}", str(3000000 + i), marie.uid, f"e{i}@etu.test")


def test_students_reach_nothing_else(classroom):
    """Every route of the app, tried by a student who was accepted."""
    root, app, admin, marie, _ = classroom
    julie = sign_up(app, "Julie", "Tremblay", "2345678", me(admin))
    accept(admin, "Tremblay")
    from examgen.auth_routes import PUBLIC_PREFIXES, STUDENT_API, STUDENT_PREFIX

    def walk(routes):
        for r in routes:
            if getattr(r, "methods", None):
                yield r
            for attr in ("routes",):
                yield from walk(getattr(r, attr, None) or [])
            if getattr(r, "original_router", None) is not None:
                yield from walk(r.original_router.routes)
    n = 0
    for r in walk(app.routes):
        if not r.path.startswith("/api/") or r.path in STUDENT_API or r.path.startswith((STUDENT_PREFIX, *PUBLIC_PREFIXES)):
            continue
        url = r.path
        for part in ("{qid:path}", "{course}", "{name}", "{set_id}", "{job_id}"):
            url = url.replace(part, "x")
        url = url.replace("{", "").replace("}", "").replace(":path", "")
        for m in r.methods - {"HEAD", "OPTIONS"}:
            res = call(julie, m, url, {} if m != "GET" else None)
            assert res.status_code == 403 and res.json()["detail"] == "Réservé aux enseignants", (m, url, res.status_code)
            n += 1
    assert n > 150
    assert not (root / "__etudiant__").exists()
    assert call(julie, "GET", "/api/etudiant/accueil", team=1).status_code == 403
    for t in (admin, marie):
        assert t.get("/api/etudiant/notes").status_code == 403


def test_only_the_chosen_teacher_accepts(classroom):
    _, app, admin, marie, luc = classroom
    julie = sign_up(app, "Julie", "Tremblay", "2345678", marie.uid)
    assert marie.get("/api/auth/state").json()["student_requests"] == 1
    assert luc.get("/api/auth/state").json()["student_requests"] == 0
    n = eid(marie, "Tremblay")
    key = option(marie, plan="")   # Marie has no échéancier for this semester... or the starter one
    for other in (admin, luc):     # not even an administrator
        assert other.get("/api/etudiants").json()["students"] == []
        assert call(other, "PUT", f"/api/etudiants/{n}", {"classes": [key]}).status_code == 404
        assert call(other, "DELETE", f"/api/etudiants/{n}").status_code == 404
    assert call(julie, "PUT", f"/api/etudiants/{n}", {"classes": [key]}).status_code == 403
    home = julie.get("/api/etudiant/accueil").json()
    assert [(e["status"], e["classes"]) for e in home["enrolments"]] == [("pending", [])]
    for bad in ([], ["0|NOPE|||A26"], "x"):
        assert call(marie, "PUT", f"/api/etudiants/{n}", {"classes": bad}).status_code == 400
    # a second teacher decides for themself
    assert call(julie, "POST", "/api/etudiant/demandes", {"teacher_id": luc.uid}).status_code == 200
    assert call(julie, "POST", "/api/etudiant/demandes", {"teacher_id": luc.uid}).status_code == 409
    accept(marie, "Tremblay", key)
    got = {e["teacher"]: e["status"] for e in julie.get("/api/etudiant/accueil").json()["enrolments"]}
    assert got == {"Marie Tremblay": "accepted", "Luc Roy": "pending"}
    assert call(luc, "DELETE", f"/api/etudiants/{eid(luc, 'Tremblay')}").status_code == 200
    got = {e["teacher"]: e["status"] for e in julie.get("/api/etudiant/accueil").json()["enrolments"]}
    assert got["Luc Roy"] == "refused"


def test_marks_are_hidden_then_only_ones_own(classroom):
    root, app, admin, marie, _ = classroom
    sid = make_lab_set(root, ROWS)
    boss = me(admin)
    julie, max_, zoe = (sign_up(app, f, n, da, boss) for f, n, da in (("Julie", "Tremblay", "2345678"), ("Max", "Côté", "7654321"),
                                                                      ("Zoé", "Roy", "1111119")))
    assert publish(marie, sid).status_code == 404                # not her evaluation
    assert publish(admin, sid).status_code == 200
    assert marks(julie) == []                                     # published, but not accepted yet
    for n in ("Tremblay", "Côté", "Roy"):
        accept(admin, n)
    assert publish(admin, sid, on=False).json()["published"] is False
    assert marks(julie) == [] and julie.get(f"/api/etudiant/notes/{sid}/copie.pdf").status_code == 404
    rs = publish(admin, sid).json()
    assert rs["published"] and rs["audience"] == {"accepted": 3, "linked": 2, "unlinked": ["Zoé Roy"]}

    r = julie.get("/api/etudiant/notes")
    e, = r.json()["evaluations"]
    assert (e["title"], e["total"], e["max"], e["pct"], e["copy"]) == ("Labo 1", 9, 10, 90, False)
    assert [(q["label"], q["points"], q["max"]) for q in e["questions"]] == [("Tableau", 4, 4), ("Analyse", 5, 6)]
    assert not any(x in r.text for x in ("Max", "Côté", "Léa", "1111111", "2345678"))   # nobody else, no average
    assert marks(max_)[0]["total"] == 3                           # no DA on the row: full name
    assert marks(zoe) == []                                       # another DA, another first name
    # the teacher's own changes to the grid do not unpublish it
    full = admin.get(f"/api/resultats/sets/{sid}").json()
    assert call(admin, "PUT", f"/api/resultats/sets/{sid}", {"students": full["students"]}).json()["published"]
    # removed: closed at once
    call(admin, "DELETE", f"/api/etudiants/{eid(admin, 'Tremblay')}")
    assert marks(julie) == []


def test_someone_elses_number_or_name_opens_nothing(classroom):
    root, app, admin, *_ = classroom
    sid = make_lab_set(root, ROWS + [("Ève Roy", "", 2, 2)])
    publish(admin, sid)
    boss = me(admin)
    thief = sign_up(app, "Paul", "Gagnon", "2345678", boss)        # Julie's number under another name
    check = admin.get("/api/etudiants").json()["students"][0]["check"]
    assert check["level"] == "warning" and "Tremblay, Julie" in check["text"]
    accept(admin, "Gagnon")
    assert marks(thief) == []
    # the real Julie: two accounts with one number cannot both be open
    julie = sign_up(app, "Julie", "Tremblay", "2345678", boss)
    r = call(admin, "PUT", f"/api/etudiants/{eid(admin, 'Tremblay')}", {"classes": [option(admin)]})
    assert r.status_code == 409 and "Paul Gagnon" in r.json()["detail"]
    call(admin, "DELETE", f"/api/etudiants/{eid(admin, 'Gagnon')}")
    accept(admin, "Tremblay")
    assert marks(julie)[0]["total"] == 9
    # two students with the same name, a row with no number: nobody sees it
    a = sign_up(app, "Ève", "Roy", "4444444", boss, "eve1@etu.test")
    accept(admin, "Roy")
    assert marks(a)[0]["total"] == 4
    b = sign_up(app, "Ève", "Roy", "5555555", boss, "eve2@etu.test")
    for s in admin.get("/api/etudiants").json()["students"]:
        if s["last_name"] == "Roy":
            assert call(admin, "PUT", f"/api/etudiants/{s['id']}", {"classes": [option(admin)]}).status_code == 200
    assert marks(a) == [] and marks(b) == []


def test_other_courses_and_semesters_stay_closed(classroom, during_the_session):
    root, app, admin, *_ = classroom
    for i, (course, session) in enumerate((("203-SN1-RE", SESSION), (COURSE, "H26"), ("", SESSION))):
        make_lab_set(root, ROWS, course, session, sid=str(i) * 12)
        assert publish(admin, str(i) * 12).status_code == (422 if not course else 200)
    sid = make_lab_set(root, ROWS)
    publish(admin, sid)
    julie = sign_up(app, "Julie", "Tremblay", "2345678", me(admin))
    accept(admin, "Tremblay")
    assert [e["id"] for e in marks(julie)] == [sid]
    assert julie.get(f"/api/etudiant/notes/{'0' * 12}/copie.pdf").status_code == 404
    # the access ends 30 days after the semester (2026-12-18)
    during_the_session.now = dt.date(2027, 1, 17)
    assert len(marks(julie)) == 1
    during_the_session.now = dt.date(2027, 1, 18)
    assert marks(julie) == []
    home = julie.get("/api/etudiant/accueil").json()["enrolments"][0]
    assert home["status"] == "ended" and home["classes"] == []
    assert julie.get(f"/api/etudiant/horaire/{home['id']}/0").status_code == 404
    # the same account serves the next semester, with a new request
    assert call(julie, "POST", "/api/etudiant/demandes", {"teacher_id": me(admin)}).status_code == 200
    assert admin.get("/api/etudiants").json()["students"][0]["status"] == "pending"


def test_schedule_of_ones_group(classroom):
    root, app, admin, marie, _ = classroom
    url = f"/api/plans/{COURSE}/{PLAN}"
    plan = admin.get(url).json()
    plan["groups"] = [{"code": "1", "meetings": [{"day": "lundi", "kind": "theorie", "hours": 2, "start": "08:00", "room": "A-1"}]},
                      {"code": "2", "meetings": [{"day": "mardi", "kind": "theorie", "hours": 2, "start": "10:00", "room": "B-2"}]}]
    assert call(admin, "PUT", url, plan).status_code == 200
    julie = sign_up(app, "Julie", "Tremblay", "2345678", me(admin))
    key = next(o["key"] for o in admin.get("/api/etudiants").json()["classes"] if o["plan"] == PLAN and o["group"] == "2")
    accept(admin, "Tremblay", key)
    e = julie.get("/api/etudiant/accueil").json()["enrolments"][0]
    d = julie.get(f"/api/etudiant/horaire/{e['id']}/0").json()
    rows = [r for r in d["rows"] if r["status"] == "class"]
    assert d["group"] == "2" and rows and {r["room"] for r in rows if not r["swap_label"]} == {"B-2"}
    assert not {"slides", "exam", "lab", "simulations"} & set(rows[0])
    ics = julie.get(f"/api/etudiant/horaire/{e['id']}/0/calendrier.ics")
    assert ics.status_code == 200 and "BEGIN:VEVENT" in ics.text and "Pour l'enseignant" not in ics.text.replace("\r\n ", "")
    other = sign_up(app, "Max", "Côté", "7654321", marie.uid)
    assert other.get(f"/api/etudiant/horaire/{e['id']}/0").status_code == 404
    assert julie.get(f"/api/etudiant/horaire/{e['id']}/1").status_code == 404
    call(admin, "DELETE", url)
    assert julie.get(f"/api/etudiant/horaire/{e['id']}/0").status_code == 404
    assert julie.get("/api/etudiant/accueil").status_code == 200


def graded_job(root, names, course=COURSE):
    """A correction with a barème typed by the teacher: one page per student, read, not confirmed."""
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (300, 400), "white").save(buf, "PNG")
    store = CR.Store(root)
    key = CR.clean_key({"questions": [{"points": 10, "parts": [{"key": "", "points": 10, "value": "5", "unit": "m"}]}]})
    job = CR.new_job(store, kind="exam", title="Intra", files=[(f"{n}.png", buf.getvalue()) for n in names], course=course,
                     folder="", key=key, session=SESSION)
    typed = CR.typed_key(key)
    part = next(iter(typed.values()))[0]
    for c in job["copies"]:
        reads = [{"question": part.number, "part": p.key, "value": "5", "unit": "m", "confidence": 1} for p in part.parts]
        c.update(status="done", version=1, reads=reads, result=CR.grade_exam(next(iter(typed.values())), reads, {}, 2, 0.7))
    store.save(job)
    return job


def test_the_corrected_copy(classroom):
    root, app, admin, *_ = classroom
    job = graded_job(root, ["julie_tremblay", "max_cote"])
    base = f"/api/correction/jobs/{job['id']}/copies"
    ids = [c["id"] for c in job["copies"]]
    for i in ids:
        assert call(admin, "PUT", f"{base}/{i}", {"confirmed": True}).status_code == 200
    sid = admin.get("/api/resultats/sets").json()[0]["id"]
    julie, max_ = sign_up(app, "Julie", "Tremblay", "2345678", me(admin)), sign_up(app, "Max", "Cote", "7654321", me(admin))
    accept(admin, "Tremblay"), accept(admin, "Cote")
    url = f"/api/etudiant/notes/{sid}/copie.pdf"
    assert julie.get(url).status_code == 404                       # not published
    publish(admin, sid, copies=False)
    assert marks(julie)[0]["copy"] is False and julie.get(url).status_code == 404
    publish(admin, sid)
    assert marks(julie)[0]["copy"] is True
    texts = []
    for c in (julie, max_):
        r = c.get(url)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        import io

        from pypdf import PdfReader
        texts.append(PdfReader(io.BytesIO(r.content)).pages[0].extract_text())
    assert "Tremblay" in texts[0] and "Cote" not in texts[0] and "Cote" in texts[1]
    # the marks follow a new confirmation at once, without the teacher opening Notes
    assert call(admin, "PUT", f"{base}/{ids[0]}", {"confirmed": False}).status_code == 200
    assert marks(julie) == [] and julie.get(url).status_code == 404
    assert call(admin, "PUT", f"{base}/{ids[0]}", {"confirmed": True}).status_code == 200
    assert marks(julie)[0]["copy"] is True
    # the copy was someone else's: the first student loses it, marks included, even with their DA on the row
    rs = admin.get(f"/api/resultats/sets/{sid}").json()
    next(s for s in rs["students"] if "ulie" in s["name"])["da"] = "2345678"
    call(admin, "PUT", f"/api/resultats/sets/{sid}", {"students": rs["students"]})
    assert marks(julie)[0]["copy"] is True
    assert call(admin, "PUT", f"{base}/{ids[0]}", {"student": "Léa Roy", "confirmed": True}).status_code == 200
    assert marks(julie) == [] and julie.get(url).status_code == 404


def test_a_team_course(classroom):
    """The échéancier is the team's, the marks each teacher's own; leaving the team closes both."""
    root, app, admin, marie, _ = classroom
    tid = make_team(admin, marie)
    julie = sign_up(app, "Julie", "Tremblay", "2345678", marie.uid)
    key = next(o["key"] for o in marie.get("/api/etudiants").json()["classes"] if o["space"] == tid)
    accept(marie, "Tremblay", key)
    team = root / "equipes" / str(tid) / "membres"
    make_lab_set(team / f"u{marie.uid}", ROWS)
    make_lab_set(team / f"u{me(admin)}", [("Julie Tremblay", "2345678", 0, 0)], sid="b" * 12)
    assert publish(marie, "a" * 12, team=tid).status_code == 200 and publish(admin, "b" * 12, team=tid).status_code == 200
    assert [e["id"] for e in marks(julie)] == ["a" * 12]            # the colleague did not accept her
    e = julie.get("/api/etudiant/accueil").json()["enrolments"][0]
    assert julie.get(f"/api/etudiant/horaire/{e['id']}/0").status_code == 200
    assert call(marie, "POST", f"/api/teams/{tid}/leave", {}).status_code == 200
    assert marks(julie) == [] and julie.get(f"/api/etudiant/horaire/{e['id']}/0").status_code == 404
    assert julie.get("/api/etudiant/accueil").json()["enrolments"][0]["classes"][0]["schedule"] is False


def test_old_accounts_go_and_disabled_ones_close(classroom, during_the_session):
    root, app, admin, marie, _ = classroom
    julie = sign_up(app, "Julie", "Tremblay", "2345678", me(admin))
    accept(admin, "Tremblay")
    uid = me(julie)
    assert ST.purge() == 0
    end = dt.datetime(2027, 1, 17).timestamp()
    s = auth.store()
    s.x("UPDATE users SET created_at = 0, last_login = 0 WHERE id = ?", (uid,))
    s.x("UPDATE enrolments SET created_at = 0 WHERE student_id = ?", (uid,))
    assert ST.purge(end) == 0
    assert call(admin, "POST", f"/api/admin/users/{uid}/disable", {}).status_code == 200
    assert julie.get("/api/etudiant/notes").status_code == 401
    assert call(admin, "POST", f"/api/admin/users/{uid}/enable", {}).status_code == 200
    assert not (root / "users" / str(uid)).exists() and not (root / "__etudiant__").exists()
    assert ST.purge(end + 200 * 86400) == 1
    assert s.user_by_id(uid) is None and s.user_by_id(marie.uid) and not s.q("SELECT 1 FROM enrolments")


def test_desktop_app_has_no_student_accounts(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from conftest import copy_library
    monkeypatch.setenv("EXAM_APP_HOME", str(copy_library(tmp_path / "lib")))
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    from examgen.api import app
    c = TestClient(app)
    for url in ("/api/etudiants", "/api/auth/teachers"):
        assert c.get(url).status_code == 404
    assert c.get("/api/etudiant/notes").status_code == 403
    assert json.loads(c.get("/api/auth/state").text)["user"] is None


def test_voice_comments_of_ones_own_copy(classroom):
    root, app, admin, marie, _ = classroom
    job = graded_job(root, ["julie_tremblay", "max_cote"])
    base = f"/api/correction/jobs/{job['id']}/copies"
    ids = [c["id"] for c in job["copies"]]
    mp3 = {i: b"\xff\xf3\x64\xc4" + bytes([n]) * 400 for n, i in enumerate(ids)}
    for i in ids:
        for key in ("1/a", "general"):
            r = admin.post(f"{base}/{i}/audio", data={"key": key, "seconds": "12"}, files={"file": ("x.mp3", mp3[i], "audio/mpeg")},
                           headers=csrf(admin))
            assert r.status_code == 200, r.text
        assert call(admin, "PUT", f"{base}/{i}", {"confirmed": True}).status_code == 200
    sid = admin.get("/api/resultats/sets").json()[0]["id"]
    julie, max_ = sign_up(app, "Julie", "Tremblay", "2345678", me(admin)), sign_up(app, "Max", "Cote", "7654321", me(admin))
    waiting = sign_up(app, "Léa", "Roy", "1111111", me(admin))
    accept(admin, "Tremblay"), accept(admin, "Cote")
    files = {i: a["file"] for i in ids for a in [admin.get(f"/api/correction/jobs/{job['id']}").json()["copies"][ids.index(i)]["audio"]["1/a"]]}
    url = lambda i: f"/api/etudiant/notes/{sid}/audio/{files[i]}"  # noqa: E731
    assert julie.get(url(ids[0])).status_code == 404                       # not published
    publish(admin, sid, copies=False)
    assert marks(julie)[0]["voices"] == [] and julie.get(url(ids[0])).status_code == 404
    publish(admin, sid)
    v = marks(julie)[0]["voices"]
    assert [x["title"] for x in v] == ["Question 1 a)", "Commentaire général"] and v[0]["seconds"] == 12 and v[0]["file"] == files[ids[0]]
    r = julie.get(url(ids[0]))
    assert r.content == mp3[ids[0]] and r.headers["content-type"] == "audio/mpeg" and r.headers["cache-control"] == "no-store"
    assert julie.get(url(ids[0]), headers={"Range": "bytes=0-9"}).status_code == 206      # Safari plays nothing without it
    assert max_.get(url(ids[1])).content == mp3[ids[1]]
    # someone else's recording, even with its exact name; the teacher's own address; no account; not accepted
    assert julie.get(url(ids[1])).status_code == 404 and max_.get(url(ids[0])).status_code == 404
    assert julie.get(f"/api/correction/jobs/{job['id']}/audio/{files[ids[0]]}").status_code == 403
    assert new_client(app).get(url(ids[0])).status_code == 401 and waiting.get(url(ids[0])).status_code == 404
    assert marie.get(url(ids[0])).status_code == 403
    publish(admin, sid, on=False)
    assert julie.get(url(ids[0])).status_code == 404
