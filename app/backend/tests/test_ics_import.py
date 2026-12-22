"""An échéancier read back from an .ics file: CourseGen's own, and the agendas of Google, Outlook and Apple."""
import datetime as dt
import io
import json
import os
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import ics as ICS
from examgen import ics_import as II
from examgen import planner as PL

C, P = "203-SN3-RE", "A26-g2"


def ical(*events: str) -> bytes:
    body = "".join("BEGIN:VEVENT\n" + e.strip() + "\nEND:VEVENT\n" for e in events)
    return ("BEGIN:VCALENDAR\nVERSION:2.0\n" + body + "END:VCALENDAR\n").replace("\n", "\r\n").encode()


def ev(summary: str, start: str, end: str = "", **more: str) -> str:
    whole = ";VALUE=DATE" if len(start) == 8 else ""
    lines = [f"SUMMARY:{summary}", f"DTSTART{whole}:{start}"] + ([f"DTEND{whole}:{end}"] if end else [])
    return "\n".join(lines + [f"{k.replace('_', '-')}:{v}" for k, v in more.items()])


def dated(cal: PL.Calendar, plan: PL.CoursePlan) -> list[tuple]:
    out = []
    for r in PL.build_schedule(cal, plan).rows:
        if r.session is not None:
            s = plan.sessions[r.session]
            out.append((r.date, r.start, r.room, s.kind, s.topics, s.activity, s.due, s.exam, s.note))
    return out


def result(r: dict, cal: PL.Calendar | None = None) -> tuple[PL.Calendar, PL.CoursePlan]:
    if r["new_calendar"]:
        cal = PL.Calendar.from_dict(r["new_calendar"]["code"], r["new_calendar"])
    return cal, PL.CoursePlan.from_dict(r["plan"]["course"], r["plan"]["name"], r["plan"])


@pytest.fixture()
def root(tmp_path):
    return copy_library(tmp_path / "lib")


# ------------------------------------------------------------------ CourseGen's own files
@pytest.mark.parametrize("version", ICS.VERSIONS)
@pytest.mark.parametrize("timed", [True, False])
@pytest.mark.parametrize("own_calendar", [True, False])
def test_round_trip_of_the_starter_schedule(root, version, timed, own_calendar):
    store = PL.PlanStore(root)
    cal, plan = store.calendar("A26"), store.plan(C, P)
    if timed:
        plan.meetings[0].start, plan.meetings[1].start = dt.time(13), dt.time(8, 15)
    plan.sessions[3].due = ["Rapport du labo 1", "Fichier Excel"]
    plan.sessions[4].note = "Apporter la calculatrice"
    data = ICS.plan_ics(cal, plan, version=version).encode()
    r = II.read_plan(data, C, calendars=[cal] if own_calendar else [], taken={P})
    assert r["calendar"] == ("A26" if own_calendar else "new:A26")
    assert r["warnings"] == [] and r["schedule"]["warnings"] == []
    cal2, plan2 = result(r, cal)
    assert dated(cal2, plan2) == dated(cal, plan)
    assert plan2.group == "2" and plan2.name == "A26-g2-2"      # A26-g2 is taken
    if own_calendar:    # the calendar already explains every date
        assert not plan2.active.days_off and not plan2.active.swaps
    else:
        assert [s.date for s in cal2.swaps] == [dt.date(2026, 9, 10), dt.date(2026, 10, 2)]
        assert cal2.title == "Automne 2026" and cal2.finals_start == dt.date(2026, 12, 14)


# ------------------------------------------------------------------ other agendas
def weekly_course() -> bytes:
    """A personal agenda: a recurring course (theory Tuesday, lab Thursday), a second course, a dentist."""
    tz = "America/Toronto"
    theory = f"""UID:theo
SUMMARY:Physique NYC (201) - Théorie
DTSTART;TZID={tz}:20270119T081500
DTEND;TZID={tz}:20270119T100500
RRULE:FREQ=WEEKLY;UNTIL=20270511T035959Z;BYDAY=TU
EXDATE;TZID={tz}:20270302T081500
LOCATION:B-202
DESCRIPTION:https://teams.example/abc
BEGIN:VALARM
TRIGGER:-PT10M
DESCRIPTION:Rappel
END:VALARM"""
    lab = f"""UID:labo
SUMMARY:Physique NYC (201) - Labo
DTSTART;TZID={tz}:20270121T130000
DURATION:PT3H
RRULE:FREQ=WEEKLY;COUNT=16
LOCATION:D-324"""
    exam = f"""UID:theo
RECURRENCE-ID;TZID={tz}:20270216T081500
SUMMARY:Physique NYC (201) - Examen 1
DTSTART;TZID={tz}:20270216T081500
DTEND;TZID={tz}:20270216T100500
LOCATION:Gymnase
DESCRIPTION:<p>Chapitres 1 à 3</p><p>À remettre : Devoir 2</p>"""
    moved = f"""UID:theo
RECURRENCE-ID;TZID={tz}:20270323T081500
SUMMARY:Physique NYC (201) - Loi de Gauss
DTSTART;TZID={tz}:20270324T081500
DTEND;TZID={tz}:20270324T100500
LOCATION:B-202"""
    other = f"""UID:chimie
SUMMARY:Chimie NYA - Théorie
DTSTART;TZID={tz}:20270118T100000
DTEND;TZID={tz}:20270118T120000
RRULE:FREQ=WEEKLY;COUNT=5"""
    return ical(theory, lab, exam, moved, other, ev("Dentiste", "20270203T200000Z", "20270203T210000Z"),
                ev("Congé de Pâques", "20270326", "20270330"),
                ev("Physique NYC (201) - Examen final", "20270518T130000Z", "20270518T160000Z", LOCATION="Gymnase"))


def test_recurring_course_of_a_personal_agenda():
    r = II.read_plan(weekly_course(), "203-NYC-05", names=["Physique NYC"])
    assert [(s["label"], s["selected"]) for s in r["series"]] == [("Physique NYC", True), ("Chimie NYA", False), ("Autres événements", False)]
    cal, plan = result(r)
    assert r["calendar"] == "new:H27" and cal.title == "Hiver 2027"
    assert [m.to_dict() for m in plan.meetings] == [
        {"day": "mardi", "kind": "theorie", "start": "08:15", "hours": 1.83, "room": "B-202"},
        {"day": "jeudi", "kind": "labo", "start": "13:00", "hours": 3, "room": "D-324"}]
    rows = dated(cal, plan)
    dates = [x[0] for x in rows]
    assert dt.date(2027, 3, 2) not in dates                            # EXDATE
    assert dt.date(2027, 3, 24) in dates and dt.date(2027, 3, 23) not in dates   # moved to Wednesday
    assert max(d for d in dates[:-1]) == dt.date(2027, 5, 6)            # UNTIL, in UTC
    gauss = next(x for x in rows if x[0] == dt.date(2027, 3, 24))
    assert gauss[4] == ["Loi de Gauss"]
    exam = next(x for x in rows if x[5] == "Examen 1")
    assert exam[0] == dt.date(2027, 2, 16) and exam[4] == ["Chapitres 1 à 3"] and exam[6] == ["Devoir 2"] and exam[7] == 1
    assert "Gymnase" in exam[8]
    assert rows[0][4] == [] and rows[0][5] == ""                        # the course's name is not a topic
    final = plan.sessions[-1]
    assert final.kind == "final" and "09:00" in final.note             # 13:00 UTC, summer time
    assert [o.to_dict() for o in cal.days_off] == [{"date": "2027-03-26", "end": "2027-03-29", "label": "Congé de Pâques"}]
    assert r["schedule"]["warnings"] == []


def test_dates_that_differ_from_the_calendar_go_to_the_group():
    cal = PL.Calendar.from_dict("H27", {"start": "2027-01-18", "end": "2027-05-07",
                                        "days_off": [{"date": "2027-03-01", "end": "2027-03-05", "label": "Relâche"}]})
    r = II.read_plan(weekly_course(), "203-NYC-05", names=["Physique NYC"], calendars=[cal])
    assert r["calendar"] == "H27" and r["new_calendar"] is None
    _, plan = result(r, cal)
    dates = [x[0] for x in dated(cal, plan)]
    assert [s.to_dict() for s in plan.active.swaps] == [{"date": "2027-03-24", "follows": "mardi", "label": "Horaire du mardi"}]
    assert [o.date for o in plan.active.days_off] == [dt.date(2027, 3, 23)]
    assert dt.date(2027, 3, 24) in dates
    assert any("jour de congé" in w and "4 mars" in w for w in r["warnings"])   # the lab of the reading week
    assert any("examens finaux" in w for w in r["warnings"])


def test_choosing_another_course_and_deadlines():
    data = ical(*[ev(f"Section {i} : notion {i}", f"202609{d:02d}T130000", f"202609{d:02d}T150000") for i, d in enumerate((7, 14, 21, 28), 1)],
                ev("Remise du rapport", "20260916T235900"), ev("Portes ouvertes", "20260922", "20260923"))
    r = II.read_plan(data, C)
    assert [s["label"] for s in r["series"]] == ["Section", "Autres événements"]
    r = II.read_plan(data, C, series=[s["key"] for s in r["series"]])
    _, plan = result(r)
    assert [s.topics for s in plan.sessions] == [[f"Section {i} : notion {i}"] for i in (1, 2, 3, 4)]
    assert plan.sessions[2].due == ["rapport (le mer. 16 sept.)"]
    assert any("journée entière" in w for w in r["warnings"])


def test_two_periods_of_the_same_kind_in_a_day_are_joined():
    data = ical(*[ev("Cours 203-SN1-RE", f"202609{d:02d}T{h}0000", f"202609{d:02d}T{h + 2}0000") for d in (7, 14, 21) for h in (10, 13)])
    r = II.read_plan(data, "203-SN1-RE")
    _, plan = result(r)
    assert len(plan.meetings) == 1 and plan.meetings[0].hours == 4 and len(plan.sessions) == 3
    assert any("réunies" in w for w in r["warnings"])


def test_zip_of_google_and_unreadable_files():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("moi@example.com.ics", weekly_course())
    assert II.read_plan(buf.getvalue(), "x", names=["Physique NYC"])["calendar"] == "new:H27"
    for bad in (b"", b"bonjour", b"PK\x03\x04zzz", ical(), ical("SUMMARY:x\nDTSTART:hier")):
        with pytest.raises(II.IcsError):
            II.read_plan(bad, C)


def test_endless_recurrence_is_bounded():
    e = II.parse(ical(ev("x", "20260101T080000", "20260101T090000", RRULE="FREQ=DAILY")))
    assert len(e) == II.MAX_OCCURRENCES
    assert len(II.parse(ical(ev("x", "20260101T080000", "20260101T090000", RRULE="FREQ=SECONDLY")))) == 1


# ------------------------------------------------------------------ the route
def test_api_reads_without_saving_then_saves(root, monkeypatch):
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    client = TestClient(app)
    data = client.get(f"/api/plans/{C}/{P}/calendar.ics").content
    r = client.post("/api/import/ics", files={"file": ("a.ics", data)}, data={"course": C})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["calendar"] == "A26" and d["plan"]["name"] == "A26-g2-2" and len(client.get("/api/plans").json()) == 1
    r = client.post("/api/import/ics", files={"file": ("a.ics", data)},
                    data={"course": C, "calendar": "new:A26", "series": json.dumps([d["series"][0]["key"]])})
    d = r.json()
    assert d["new_calendar"]["code"] == "A26-ics"                       # never over an existing calendar
    assert client.put("/api/calendars/A26-ics", json=d["new_calendar"]).status_code == 200
    assert client.put(f"/api/plans/{C}/{d['plan']['name']}", json=d["plan"]).status_code == 200
    assert client.post("/api/import/ics", files={"file": ("a.ics", b"non")}, data={"course": C}).status_code == 422
    assert client.post("/api/import/ics", files={"file": ("a.ics", data)}, data={"course": C, "series": "{"}).status_code == 422
