"""The échéancier as an iCalendar file: timed classes, student and teacher versions, in the Moodle backup."""
import datetime as dt
import io
import os
import tarfile

import pytest
import yaml
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import ics as ICS
from examgen import planner as PL

C, P = "203-SN3-RE", "A26-g2"


def unfold(text: str) -> str:
    return text.replace("\r\n ", "")


def events(text: str) -> list[dict[str, str]]:
    out, cur = [], None
    for line in unfold(text).split("\r\n"):
        if line == "BEGIN:VEVENT":
            cur = {}
        elif line == "END:VEVENT":
            out.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            k, v = line.split(":", 1)
            cur[k] = v
    return out


def _cal():
    return PL.Calendar.from_dict("A26", {"start": "2026-08-20", "end": "2026-12-11",
                                         "final_exams": {"start": "2026-12-14", "end": "2026-12-18"}})


def _plan(meetings, sessions, group="2"):
    return PL.CoursePlan.from_dict(C, P, {"calendar": "A26", "group": group, "meetings": meetings, "sessions": sessions})


def test_meeting_start_time_round_trip():
    m = PL.Meeting.from_dict({"day": "lundi", "kind": "labo", "hours": 3, "start": "13h"})
    assert m.start == dt.time(13, 0) and m.to_dict()["start"] == "13:00"
    assert PL.Meeting.from_dict({"day": "lundi", "start": 495}).start == dt.time(8, 15)   # bare 8:15 in YAML
    assert PL.Meeting.from_dict(yaml.safe_load("day: lundi\nstart: 8:15")).start == dt.time(8, 15)
    assert yaml.safe_load(yaml.safe_dump(m.to_dict()))["start"] == "13:00"
    with pytest.raises(PL.PlanError):
        PL.Meeting.from_dict({"day": "lundi", "start": "25:00"})


def test_timed_classes_in_quebec_time_and_all_day_without_start():
    p = _plan([{"day": "lundi", "kind": "labo", "hours": 3, "room": "D-324", "start": "13:00"},
               {"day": "vendredi", "kind": "theorie", "hours": 2}],
              [{"kind": "labo", "activity": "Laboratoire 1 : pendule", "topics": ["Incertitudes"], "due": ["Rapport"]},
               {"kind": "theorie", "topics": ["Section 1.1"], "note": "Apporter la calculatrice"},
               {"kind": "theorie", "topics": ["Section 1.2"]},
               {"kind": "theorie", "activity": "Examen 1", "exam": 1},
               {"kind": "final", "activity": "Examen final", "exam": "final"}])
    text = ICS.plan_ics(_cal(), p, code="203-SN3-RE")
    assert "BEGIN:VTIMEZONE" in text and "TZID:America/Toronto" in text
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    ev = events(text)
    lab = next(e for e in ev if "Labo 1" in e["SUMMARY"])
    assert lab["DTSTART;TZID=America/Toronto"] == "20260824T130000" and lab["DTEND;TZID=America/Toronto"] == "20260824T160000"
    assert lab["LOCATION"] == "D-324" and "Rapport" in lab["DESCRIPTION"]
    theo = next(e for e in ev if "Théo 1" in e["SUMMARY"])
    assert theo["DTSTART;VALUE=DATE"] == "20260821" and "Apporter la calculatrice" in theo["DESCRIPTION"]
    exam = next(e for e in ev if "Examen 1" in e["SUMMARY"])
    assert "Matière :" in exam["DESCRIPTION"] and "Section 1.2" in exam["DESCRIPTION"] and exam["CATEGORIES"] == "Examen"
    final = next(e for e in ev if e["SUMMARY"].startswith("203-SN3-RE · Examen final"))
    assert final["DTSTART;VALUE=DATE"] == "20261214" and final["DTEND;VALUE=DATE"] == "20261219"
    assert any(e["SUMMARY"] == "203-SN3-RE · À remettre : Rapport" for e in ev)
    assert "X-WR-CALNAME:203-SN3-RE (gr. 2)" in unfold(text)


def test_teacher_version_adds_private_details_with_the_same_uids():
    p = _plan([{"day": "lundi", "kind": "theorie", "hours": 2, "start": "8:15"}],
              [{"kind": "theorie", "topics": ["Révision"]}, {"kind": "theorie", "activity": "Examen 1", "exam": 1}])
    student = ICS.plan_ics(_cal(), p)
    teacher = ICS.plan_ics(_cal(), p, version="enseignant")
    assert "Examen du générateur" not in unfold(student) and "Examen du générateur : examen 1" in unfold(teacher)
    assert [e["UID"] for e in events(student)] == [e["UID"] for e in events(teacher)]
    with pytest.raises(PL.PlanError):
        ICS.plan_ics(_cal(), p, version="admin")


def test_each_group_has_its_own_events():
    m = [{"day": "lundi", "kind": "theorie", "hours": 2}]
    g1 = PL.CoursePlan.from_dict(C, "A26-g1", {"calendar": "A26", "group": "1", "meetings": m, "sessions": [{"topics": ["x"]}]})
    g2 = PL.CoursePlan.from_dict(C, "A26-g2", {"calendar": "A26", "group": "2", "meetings": m, "sessions": [{"topics": ["x"]}]})
    u1 = {e["UID"] for e in events(ICS.plan_ics(_cal(), g1))}
    u2 = {e["UID"] for e in events(ICS.plan_ics(_cal(), g2))}
    assert u1 and not u1 & u2
    assert ICS.filename(g2) == "calendrier_203-SN3-RE_A26-g2_gr2.ics"
    assert ICS.filename(g2, "enseignant") == "calendrier_203-SN3-RE_A26-g2_gr2_enseignant.ics"


def test_one_plan_with_two_groups_gives_two_calendars():
    p = PL.CoursePlan.from_dict(C, "A26", {"calendar": "A26", "groups": [
        {"code": "1", "meetings": [{"day": "lundi", "kind": "theorie", "hours": 2, "start": "8:00"}]},
        {"code": "2", "meetings": [{"day": "mardi", "kind": "theorie", "hours": 2, "start": "10:00"}]}],
        "sessions": [{"topics": ["Section 1.1"]}]})
    e1 = events(ICS.plan_ics(_cal(), p.for_group("1")))
    e2 = events(ICS.plan_ics(_cal(), p.for_group("2")))
    assert e1[0]["DTSTART;TZID=America/Toronto"] == "20260824T080000"
    assert e2[0]["DTSTART;TZID=America/Toronto"] == "20260825T100000"
    assert e1[0]["UID"] != e2[0]["UID"]
    assert ICS.filename(p.for_group("2")) == "calendrier_203-SN3-RE_A26_gr2.ics"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_api_versions_and_moodle_backup(client):
    plan = client.get(f"/api/plans/{C}/{P}").json()
    plan["groups"][0]["meetings"][0]["start"] = "13:00"
    assert client.put(f"/api/plans/{C}/{P}", json=plan).status_code == 200
    r = client.get(f"/api/plans/{C}/{P}/calendar.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert 'filename="calendrier_203-SN3-RE_A26-g2_gr2.ics"' in r.headers["content-disposition"]
    assert "DTSTART;TZID=America/Toronto:" in r.text
    t = client.get(f"/api/plans/{C}/{P}/calendar.ics?version=enseignant")
    assert t.status_code == 200 and "_enseignant.ics" in t.headers["content-disposition"]
    assert client.get(f"/api/plans/{C}/{P}/calendar.ics?version=x").status_code == 422

    d = client.post("/api/plans/moodle-course", json={"plan": plan}).json()
    mbz = client.get(f"/api/moodle-course/{d['id']}.mbz").content
    with tarfile.open(fileobj=io.BytesIO(mbz), mode="r:gz") as tf:
        names = [m.name for m in tf.getmembers()]
        files_xml = tf.extractfile("files.xml").read().decode()
    assert "calendrier_203-SN3-RE_A26-g2_gr2.ics" in files_xml and any(n.startswith("files/") for n in names)
    d2 = client.post("/api/plans/moodle-course", json={"plan": plan, "options": {"calendar_file": False}}).json()
    with tarfile.open(fileobj=io.BytesIO(client.get(f"/api/moodle-course/{d2['id']}.mbz").content), mode="r:gz") as tf:
        assert ".ics" not in tf.extractfile("files.xml").read().decode()
