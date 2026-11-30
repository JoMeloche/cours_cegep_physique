"""Several groups of one course: the same sessions, each group on its own weekly schedule."""
import datetime as dt
import os
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import planner as PL
from examgen import quiz as QZ
from examgen import ics as ICS

D = dt.date
CAL = PL.Calendar.from_dict("A26", {
    "start": "2026-08-20", "end": "2026-12-11",
    "days_off": [{"date": "2026-09-07", "label": "Fête du travail"}, {"date": "2026-10-05", "label": "Pas de cours"}],
    "swaps": [{"date": "2026-10-02", "follows": "lundi"}],
})
G2 = [{"day": "lundi", "kind": "labo", "hours": 3}, {"day": "vendredi", "kind": "theorie", "hours": 2}]
G1 = [{"day": "mardi", "kind": "theorie", "hours": 2}, {"day": "jeudi", "kind": "labo", "hours": 3}]


def plan(**kw):
    return PL.CoursePlan.from_dict("203-SN3-RE", "A26", {
        "calendar": "A26", "title": "Échéancier — Automne 2026 · Groupe 2",
        "groups": [{"code": "2", "meetings": G2}, {"code": "1", "meetings": G1}],
        "sessions": [{"kind": "theorie", "topics": [f"T{i}"]} for i in range(1, 4)]
                    + [{"kind": "labo", "activity": "Laboratoire 1 : pendule", "lab": "203-SN3-RE/pendule"}], **kw})


def test_one_group_file_is_unchanged():
    d = {"calendar": "A26", "group": "2", "meetings": G2, "sessions": [{"kind": "theorie"}]}
    p = PL.CoursePlan.from_dict("203-SN3-RE", "g2", d)
    assert p.group == "2" and [m.day for m in p.meetings] == [0, 4] and p.group_codes == ["2"]
    out = p.to_dict()
    assert out["group"] == "2" and "groups" not in out and out["meetings"][0]["day"] == "lundi"
    assert p.to_dict(as_groups=True)["groups"][0]["code"] == "2"


def test_each_group_gets_its_own_dates_for_the_same_sessions():
    p = plan()
    g2, g1 = (PL.build_schedule(CAL, v) for v in p.views())
    first_theo = lambda s: next(r for r in s.rows if r.session == 0)
    assert first_theo(g2).date == D(2026, 8, 21)   # vendredi
    assert first_theo(g1).date == D(2026, 8, 25)   # mardi
    # Fri 2 Oct follows Monday: group 2 has its lab, group 1 is not affected; 5 Oct: no classes
    assert any(r.date == D(2026, 10, 2) and r.kind == "labo" for r in g2.rows)
    assert not any(r.date == D(2026, 10, 2) for r in g1.rows)
    assert next(r for r in g2.rows if r.date == D(2026, 10, 5)).status == "off"
    # the view names the group and keeps the sessions shared
    v1 = p.for_group("1")
    assert v1.group == "1" and v1.title == "Échéancier — Automne 2026 · Groupe 1" and v1.n_groups == 2
    assert v1.sessions is p.sessions
    assert p.for_group("2").title == "Échéancier — Automne 2026 · Groupe 2"
    with pytest.raises(PL.PlanError):
        p.for_group("9")


def test_group_days_off_and_swaps():
    p = PL.CoursePlan.from_dict("203-SN3-RE", "A26", {
        "calendar": "A26", "groups": [
            {"code": "1", "meetings": G1, "days_off": [{"date": "2026-08-25", "label": "Sortie"}]},
            {"code": "2", "meetings": G2}],
        "sessions": [{"kind": "theorie"}] * 2})
    g1, g2 = (PL.build_schedule(CAL, v) for v in p.views())
    assert next(r for r in g1.rows if r.date == D(2026, 8, 25)).status == "off"
    assert next(r for r in g1.rows if r.session == 0).date == D(2026, 9, 1)
    assert not any(r.status == "off" and r.date == D(2026, 8, 25) for r in g2.rows)
    assert p.to_dict()["groups"][0]["days_off"][0]["label"] == "Sortie"   # not the one-group form any more


def test_group_validation():
    with pytest.raises(PL.PlanError, match="numéro"):
        PL.CoursePlan.from_dict("C", "x", {"calendar": "A26", "groups": [{"code": "1"}, {"code": ""}]})
    with pytest.raises(PL.PlanError, match="même numéro"):
        PL.CoursePlan.from_dict("C", "x", {"calendar": "A26", "groups": [{"code": "1"}, {"code": "1"}]})


def test_quizzes_and_ics_per_group():
    p = plan()
    p.sessions[1].extra["quiz"] = "prep-02"
    slots = QZ.all_quiz_slots(CAL, p)
    assert [(s.group, s.date) for s in slots] == [("2", D(2026, 8, 28)), ("1", D(2026, 9, 1))]
    assert all(s.closes.date() == s.date - dt.timedelta(days=1) for s in slots)
    a, b = ICS.plan_ics(CAL, p.for_group("2")), ICS.plan_ics(CAL, p.for_group("1"))
    assert "20260828" in a and "20260901" in b and "Groupe 1" in b


# ------------------------------------------------------------------ API
@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    c = TestClient(app)
    c.root = root
    return c


def test_api_groups(client):
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    assert [g["code"] for g in p["groups"]] == ["2"] and "meetings" not in p
    p["groups"].append({"code": "3", "meetings": G1})
    r = client.put("/api/plans/203-SN3-RE/A26-g2", json=p)
    assert r.status_code == 200, r.text
    saved = yaml.safe_load((client.root / "echeanciers/203-SN3-RE/A26-g2.yaml").read_text(encoding="utf-8"))
    assert [g["code"] for g in saved["groups"]] == ["2", "3"] and "meetings" not in saved
    assert next(x for x in client.get("/api/plans").json() if x["name"] == "A26-g2")["groups"] == ["2", "3"]

    s2 = client.post("/api/plans/schedule", json={"plan": p}).json()
    s3 = client.post("/api/plans/schedule", json={"plan": p, "group": "3"}).json()
    assert s2["group"] == "2" and s3["group"] == "3"
    assert [g["code"] for g in s3["groups"]] == ["2", "3"]
    d2 = {r["session"]: r["date"] for r in s2["rows"] if r["session"] is not None}
    d3 = {r["session"]: r["date"] for r in s3["rows"] if r["session"] is not None}
    assert d2[0] != d3[0]
    assert client.post("/api/plans/schedule", json={"plan": p, "group": "9"}).status_code == 422

    # one quiz, dated for each group; the Moodle report lists both groups' dates
    q = {"title": "Préparation", "questions": ["203-SN3-RE/Battements/c_bat_cire"], "attach": {"plan": "A26-g2", "session": 2}}
    got = client.put("/api/quizzes/203-SN3-RE/prep-x", json=q).json()
    assert sorted(s["group"] for s in got["sessions"]) == ["2", "3"]
    rep = client.get("/api/quizzes/203-SN3-RE/export/report?plan=A26-g2").json()
    [quiz] = [x for x in rep["quizzes"] if x["name"] == "prep-x"]
    assert [g["group"] for g in quiz["groups"]] == ["2", "3"] and quiz["groups"][0]["closes"] != quiz["groups"][1]["closes"]
    one = client.get("/api/quizzes/203-SN3-RE/export/report?plan=A26-g2&group=3").json()
    [q3] = [x for x in one["quizzes"] if x["name"] == "prep-x"]
    assert q3["groups"] == [] and q3["closes"] == quiz["groups"][1]["closes"]
    ics = client.get("/api/plans/203-SN3-RE/A26-g2/calendar.ics?group=3")
    assert ics.status_code == 200 and "_gr3.ics" in ics.headers["content-disposition"]

    # auto quizzes: groups meet on other weekdays, so the title names no weekday
    made = client.post("/api/plans/203-SN3-RE/A26-g2/quizzes/auto", json={"n_questions": 2}).json()["created"]
    assert made
    t = client.get(f"/api/quizzes/203-SN3-RE/{made[0]}").json()
    assert t["title"] == "Préparation au cours" and t["intro"].startswith("Lecture pour le prochain cours")


def test_moodle_course_backup_per_group(client):
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    p["groups"].append({"code": "3", "meetings": G1})
    r = client.post("/api/plans/moodle-course", json={"plan": p, "group": "3"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "moodle_203-SN3-RE_A26_gr3.mbz"


# ------------------------------------------------------------------ course folder <course>/<session>/<first name>/
def test_course_folder_shared_by_groups(client):
    import json
    from examgen import api
    from examgen.generate import ExamRequest
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    p["teacher"] = "Jo Meloche"
    p["groups"].append({"code": "3", "meetings": G1})
    assert client.put("/api/plans/203-SN3-RE/A26-g2", json=p).status_code == 200
    course_dir = client.root / "exports" / "203-SN3-RE" / "A26" / "Jo"
    assert all((course_dir / sub).is_dir() for sub in PL.COURSE_SUBFOLDERS)
    assert client.get("/api/plans/203-SN3-RE/A26-g2").json()["folder"] == "203-SN3-RE/A26/Jo"
    assert client.post("/api/plans/203-SN3-RE/A26-g2/folder").json()["relative"] == "203-SN3-RE/A26/Jo"

    # exams of that course and semester go in its Examens/ folder; another semester keeps exports/<course>/
    req = ExamRequest.from_dict({"course": "203-SN3-RE", "exam_number": 1, "date": "2026-10-09", "professor": "Jo Meloche"})
    assert api._exam_course_folder(req) == course_dir / "Examens"
    assert api._exam_course_folder(ExamRequest.from_dict({**req.__dict__, "exam_number": 1, "date": "2027-03-01"})) is None

    # the Exports screen finds exams there (and the older layout), and serves and deletes them
    ex = course_dir / "Examens" / "Examen_1_A26"
    ex.mkdir()
    (ex / "a_v1.pdf").write_bytes(b"%PDF-1.4")
    (ex / "record.json").write_text(json.dumps({"request": {"course": "203-SN3-RE", "date": "2026-10-09"}}))
    old = client.root / "exports" / "203-SN1-RE" / "Examen_2_H26"
    old.mkdir(parents=True)
    (old / "b_v1.pdf").write_bytes(b"%PDF-1.4")
    items = {(e["course"], e["name"]) for e in client.get("/api/exports").json()}
    assert items == {("203-SN3-RE", "Examen_1_A26"), ("203-SN1-RE", "Examen_2_H26")}
    assert client.get("/api/exports/203-SN3-RE/Examen_1_A26/a_v1.pdf").content == b"%PDF-1.4"
    assert client.get("/api/exports/203-SN1-RE/Examen_1_A26/a_v1.pdf").status_code == 404
    assert client.delete("/api/exports/203-SN3-RE/Examen_1_A26").json()["ok"]
    assert (course_dir / "Examens").is_dir() and not ex.exists()


def test_course_folder_layouts():
    assert PL.first_name("Marie-Ève  Tremblay") == "Marie-Ève" and PL.first_name("") == ""
    assert PL.course_folder(Path("x"), "Jo Meloche", "A26", "203-NYC-05") == Path("x/203-NYC-05/A26/Jo")
    assert PL.course_folder(Path("x"), "", "A26", "203-NYC-05") == Path("x/203-NYC-05/A26")
    assert PL.course_folder(Path("x"), "Jo Meloche", "A26", "203-NYC-05", layout="teacher/session/course") \
        == Path("x/Jo Meloche/A26/203-NYC-05")


def test_legacy_layout_and_reorganize(client):
    import json
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    p["teacher"] = "Jo Meloche"
    # an older install: <teacher>/<session>/<course>/
    assert client.put("/api/config", json={"folder_layout": "teacher/session/course"}).status_code == 200
    assert client.put("/api/plans/203-SN3-RE/A26-g2", json=p).status_code == 200
    old = client.root / "exports" / "Jo Meloche" / "A26" / "203-SN3-RE"
    assert (old / "Examens").is_dir()
    ex = old / "Examens" / "Examen_1_A26"
    ex.mkdir()
    (ex / "a_v1.pdf").write_bytes(b"%PDF-1.4")
    (ex / "record.json").write_text(json.dumps({"request": {"course": "203-SN3-RE", "date": "2026-10-09"}}))
    assert client.put("/api/config", json={"folder_layout": "nope"}).status_code == 422

    # switch to the new layout and move what is there
    assert client.put("/api/config", json={"folder_layout": "course/session/firstname"}).status_code == 200
    r = client.post("/api/exports/reorganize").json()
    assert r["moved"] == ["Jo Meloche/A26/203-SN3-RE → 203-SN3-RE/A26/Jo"] and r["skipped"] == []
    new = client.root / "exports" / "203-SN3-RE" / "A26" / "Jo"
    assert (new / "Examens" / "Examen_1_A26" / "a_v1.pdf").is_file()
    assert not (client.root / "exports" / "Jo Meloche").exists()
    assert {(e["course"], e["name"]) for e in client.get("/api/exports").json()} == {("203-SN3-RE", "Examen_1_A26")}
    assert client.post("/api/exports/reorganize").json()["moved"] == []


def test_exports_location(client, tmp_path, monkeypatch):
    loc = client.get("/api/exports/location").json()
    assert loc["path"] == str(client.root / "exports") and not loc["custom"] and not loc["editable"]
    assert client.put("/api/exports/location", json={"path": str(tmp_path / "x")}).status_code == 403
    # a folder set in config.yaml is ignored outside the desktop app
    client.put("/api/config", json={"exports_folder": str(tmp_path / "x")})
    assert client.get("/api/exports/location").json()["path"] == str(client.root / "exports")

    monkeypatch.setenv("EXAMGEN_DESKTOP", "1")
    old = client.root / "exports" / "203-SN1-RE" / "Examen_2_H26"
    old.mkdir(parents=True)
    (old / "b_v1.pdf").write_bytes(b"%PDF-1.4")
    assert client.put("/api/exports/location", json={"path": "relatif/dossier"}).status_code == 422
    dest = tmp_path / "Mes cours"
    r = client.put("/api/exports/location", json={"path": str(dest), "move": True})
    assert r.status_code == 200, r.text
    assert r.json()["custom"] and r.json()["path"] == str(dest)
    assert (dest / "203-SN1-RE" / "Examen_2_H26" / "b_v1.pdf").is_file() and not old.exists()
    assert (client.root / "exports").is_dir()
    assert {(e["course"], e["name"]) for e in client.get("/api/exports").json()} == {("203-SN1-RE", "Examen_2_H26")}
    # saving the settings keeps the chosen folder
    client.put("/api/config", json={**client.get("/api/config").json(), "exports_folder": ""})
    assert client.get("/api/exports/location").json()["path"] == str(dest)
    # back to the default folder
    r = client.put("/api/exports/location", json={"path": "", "move": True}).json()
    assert not r["custom"] and (client.root / "exports" / "203-SN1-RE" / "Examen_2_H26" / "b_v1.pdf").is_file()
