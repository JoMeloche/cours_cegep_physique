"""Course notes: an option of the administrator, PDFs attached to a séance, open to accepted students at its date."""
import datetime as dt

import pytest
import yaml

from examgen import course_notes as CN, students as ST
from test_auth import env  # noqa: F401 (fixture)
from test_students import COURSE, PLAN, accept, classroom, during_the_session, eid, option, sign_up  # noqa: F401 (fixtures)
from test_teams import call, make_team, trio  # noqa: F401 (fixture)

PDF = b"%PDF-1.4\n" + b"x" * 5000
URL = f"/api/plans/{COURSE}/{PLAN}"


def turn(admin, on=True):
    return call(admin, "PUT", "/api/admin/options", {"course_notes": on})


def upload(c, name="mhs.pdf", data=PDF, replace="", team=0):
    h = {"X-CSRF-Token": c.cookies.get("examgen_csrf")} | ({"X-Examgen-Space": str(team)} if team else {})
    return c.post(f"/api/notes-de-cours/{COURSE}", files={"file": (name, data, "application/pdf")}, data={"replace": replace}, headers=h)


def attach(c, *notes, session=2, **kw):
    """Attach notes to a séance of the échéancier; returns the date of that séance."""
    plan = c.get(URL).json()
    plan["sessions"][session]["notes_cours"] = list(notes)
    r = call(c, "PUT", URL, plan, **kw)
    assert r.status_code == 200, r.text
    rows = call(c, "POST", "/api/plans/schedule", {"plan": plan}).json()["rows"]
    return dt.date.fromisoformat(next(x["date"] for x in rows if x["session"] == session))


def seen(c, e):
    d = c.get(f"/api/etudiant/horaire/{e}/0").json()
    return [n["file"] for r in d["rows"] for n in r["course_notes"]] + [n["file"] for n in d["undated_notes"]]


@pytest.fixture()
def julie(classroom):  # noqa: F811
    root, app, admin, marie, luc = classroom
    assert turn(admin).status_code == 200
    c = sign_up(app, "Julie", "Tremblay", "2345678", marie.uid)
    accept(marie, "Tremblay")
    return c, eid(marie, "Tremblay")


def test_off_until_an_administrator_turns_it_on(classroom):  # noqa: F811
    _, app, admin, marie, _ = classroom
    assert admin.get("/api/auth/state").json()["course_notes"] is False
    assert upload(marie).status_code == 404
    assert turn(marie).status_code == 403 and marie.get("/api/admin/options").status_code == 403
    assert call(admin, "PUT", "/api/admin/options", {"course_notes": "oui"}).status_code == 422
    assert turn(admin).json() == {"course_notes": True}
    assert marie.get("/api/auth/state").json()["course_notes"] is True and upload(marie).status_code == 200


def test_opens_at_its_date(classroom, julie, during_the_session):  # noqa: F811
    _, _, admin, marie, _ = classroom
    c, e = julie
    for n in ("jour.pdf", "veille.pdf", "tout-de-suite.pdf"):
        assert upload(marie, n).json()["file"] == n
    day = attach(marie, {"file": "jour.pdf", "title": "MHS", "when": 0}, {"file": "veille.pdf", "when": -1},
                 {"file": "tout-de-suite.pdf", "when": "now"})
    url = f"/api/etudiant/notes-de-cours/{e}/0/"
    for now, expected in ((day - dt.timedelta(days=2), {"tout-de-suite.pdf"}), (day - dt.timedelta(days=1), {"tout-de-suite.pdf", "veille.pdf"}),
                          (day, {"tout-de-suite.pdf", "veille.pdf", "jour.pdf"})):
        during_the_session.now = now
        assert set(seen(c, e)) == expected
        # before its date a file does not exist for a student: neither its content nor its name
        assert ("jour" in c.get(f"/api/etudiant/horaire/{e}/0").text) == ("jour.pdf" in expected)
        for n in ("jour.pdf", "veille.pdf", "tout-de-suite.pdf"):
            assert c.get(url + n).status_code == (200 if n in expected else 404), (now, n)
    r = c.get(url + "jour.pdf")
    assert r.content == PDF and r.headers["content-type"] == "application/pdf" and "no-cache" in r.headers["cache-control"]
    assert c.get(url + "jour.pdf", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    # turned off: nothing is reachable any more, and nothing is lost
    turn(admin, False)
    assert seen(c, e) == [] and c.get(url + "jour.pdf").status_code == 404
    turn(admin)
    assert c.get(url + "jour.pdf").status_code == 200


def test_only_accepted_students_and_only_the_files_of_the_plan(classroom, julie):  # noqa: F811
    root, app, _, marie, luc = classroom
    c, e = julie
    upload(marie), upload(marie, "oubli.pdf")
    attach(marie, {"file": "mhs.pdf", "when": "now"})
    url = f"/api/etudiant/notes-de-cours/{e}/0/"
    assert c.get(url + "mhs.pdf").status_code == 200
    for bad in ("oubli.pdf", "..%2F..%2Fconfig.yaml", "%2e%2e%2fconfig.yaml", "absent.pdf"):
        assert c.get(url + bad).status_code == 404, bad
    assert c.get(f"/api/notes-de-cours/{COURSE}/mhs.pdf").status_code == 403   # the teachers' address
    other = sign_up(app, "Max", "Roy", "1111111", luc.uid)
    accept(luc, "Roy", option(luc))
    assert other.get(url + "mhs.pdf").status_code == 404
    assert call(marie, "DELETE", f"/api/etudiants/{e}").status_code == 200   # removed: closed at once
    assert c.get(url + "mhs.pdf").status_code == 404


def test_a_change_shows_at_once_and_the_class_is_computed_once(classroom, julie, monkeypatch):  # noqa: F811
    from examgen import planner as PL
    _, _, _, marie, _ = classroom
    c, e = julie
    upload(marie)
    attach(marie, {"file": "mhs.pdf", "when": "now"})
    made, real = [], PL.schedule_payload
    monkeypatch.setattr(PL, "schedule_payload", lambda *a, **k: made.append(1) or real(*a, **k))
    assert [seen(c, e) for _ in range(5)] == [["mhs.pdf"]] * 5 and len(made) == 1
    attach(marie)
    assert seen(c, e) == []


def test_files(classroom):  # noqa: F811
    root, _, admin, marie, _ = classroom
    turn(admin)
    assert upload(marie).json() == {"file": "mhs.pdf", "title": "mhs"}
    assert upload(marie).json()["file"] == "mhs.pdf"                      # the same document again
    assert upload(marie, data=PDF + b"2").json()["file"] == "mhs-2.pdf"   # another one never takes its place
    assert upload(marie, "v3.pdf", PDF + b"3", replace="mhs.pdf").json()["file"] == "mhs.pdf"
    assert marie.get(f"/api/notes-de-cours/{COURSE}/mhs.pdf").content == PDF + b"3"
    assert upload(marie, replace="absent.pdf").status_code == 422
    assert upload(marie, "a.docx", b"PK").status_code == 422 and upload(marie, "a.pdf", b"PK").status_code == 422
    assert upload(marie, data=PDF + b"x" * CN.MAX_BYTES).status_code == 413
    for bad in ({"file": "../x.pdf"}, {"file": "x.pptx"}, {"file": "x.pdf", "when": "demain"}, {"file": "x.pdf", "when": 999},
                {"file": "x.pdf", "when": True}):
        plan = marie.get(URL).json()
        plan["sessions"][0]["notes_cours"] = [bad]
        assert call(marie, "PUT", URL, plan).status_code == 422, bad


def test_a_teams_notes_reach_the_students_and_travel_with_the_course(classroom, julie):  # noqa: F811
    from examgen.course_pack import COURSE_FOLDERS
    root, app, _, marie, luc = classroom
    tid = make_team(marie, luc)
    assert upload(luc, "equipe.pdf", team=tid).status_code == 200
    assert (ST.teams.root(tid) / "notes_cours" / COURSE / "equipe.pdf").is_file()
    plan = marie.get(URL, headers={"X-Examgen-Space": str(tid)}).json()
    plan["sessions"][0]["notes_cours"] = [{"file": "equipe.pdf", "when": "now"}]
    assert call(luc, "PUT", URL, plan, team=tid).status_code == 200
    c = sign_up(app, "Max", "Roy", "1111111", marie.uid)
    key = next(o["key"] for o in marie.get("/api/etudiants").json()["classes"] if o["space"] == tid)
    accept(marie, "Roy", key)
    assert seen(c, eid(marie, "Roy")) == ["equipe.pdf"]
    assert "notes_cours" in COURSE_FOLDERS
    saved = yaml.safe_load((ST.teams.root(tid) / "echeanciers" / COURSE / f"{PLAN}.yaml").read_text())
    assert saved["sessions"][0]["notes_cours"] == [{"file": "equipe.pdf", "title": "equipe", "when": "now"}]
