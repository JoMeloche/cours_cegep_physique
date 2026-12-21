"""Semester calendar + weekly schedule + list of sessions -> a dated day-to-day plan."""
import datetime as dt
import os
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import planner as PL

D = dt.date


def cal(**kw):
    base = {"start": "2026-08-20", "end": "2026-12-11",
            "days_off": [{"date": "2026-09-07", "label": "Fête du travail"}],
            "swaps": [{"date": "2026-09-10", "follows": "lundi"}],
            "final_exams": {"start": "2026-12-14", "end": "2026-12-18"}}
    return PL.Calendar.from_dict("A26", {**base, **kw})


def plan(sessions, meetings=None):
    return PL.CoursePlan.from_dict("203-SN3-RE", "g2", {
        "calendar": "A26",
        "meetings": meetings or [{"day": "lundi", "kind": "labo", "hours": 2}, {"day": "ven", "kind": "theorie", "hours": 1.5}],
        "sessions": sessions})


def test_holiday_and_swap_move_the_monday_lab():
    p = plan([{"kind": "labo", "activity": f"L{i}"} for i in range(1, 5)])
    rows = PL.build_schedule(cal(), p).rows
    labs = [r for r in rows if r.kind == "labo" and r.status == "class"]
    assert [r.date for r in labs] == [D(2026, 8, 24), D(2026, 8, 31), D(2026, 9, 10), D(2026, 9, 14)]
    assert labs[2].swap_label == "Horaire du lundi" and labs[2].number == 3
    off = next(r for r in rows if r.status == "off")
    assert off.date == D(2026, 9, 7) and off.label == "Fête du travail"


def test_swap_cancels_the_days_own_class():
    c = cal(swaps=[{"date": "2026-10-02", "follows": "lundi"}])
    p = plan([{"kind": "theorie"}] * 3, meetings=[{"day": "vendredi", "kind": "theorie"}])
    rows = PL.build_schedule(c, p).rows
    r = next(r for r in rows if r.date == D(2026, 10, 2))
    assert r.status == "cancelled" and "pas de cours" in r.label


def test_counts_and_warnings():
    p = plan([{"kind": "theorie"}] * 20 + [{"kind": "labo"}] * 3 + [{"kind": "final", "exam": "final"}])
    s = PL.build_schedule(cal(), p)
    assert s.counts["theorie"]["slots"] == 17 and s.counts["labo"]["slots"] == 16
    assert any("de trop" in w for w in s.warnings) and any("libre" in w for w in s.warnings)
    final = s.rows[-1]
    assert final.status == "final" and final.date == D(2026, 12, 14) and final.end == D(2026, 12, 18)
    assert sum(r.status == "free" for r in s.rows) == 13


def test_validation():
    with pytest.raises(PL.PlanError):
        PL.Calendar.from_dict("X", {"start": "2026-12-01", "end": "2026-08-01"})
    with pytest.raises(PL.PlanError):
        plan([], meetings=[{"day": "blorp", "kind": "labo"}])
    with pytest.raises(PL.PlanError):
        plan([{"kind": "sieste"}])
    with pytest.raises(PL.PlanError):
        PL.check_code("../etc")
    assert PL.weekday_index("Mercredi") == 2 and PL.weekday_index("thu") == 3
    assert PL.hours_text(1.5) == "1,5 h" and PL.hours_text(2) == "2 h"


def test_seed_plan_matches_the_a26_schedule(tmp_path):
    root = copy_library(tmp_path / "lib")
    st = PL.PlanStore(root)
    p = st.plan("203-SN3-RE", "A26-g2")
    s = PL.build_schedule(st.calendar(p.calendar), p)
    assert s.warnings == []
    by = {(r.date, r.kind): r for r in s.rows if r.status == "class"}
    assert by[(D(2026, 9, 28), "labo")].number == 6       # Examen 1
    assert p.sessions[by[(D(2026, 9, 28), "labo")].session].exam == 1
    assert by[(D(2026, 12, 11), "theorie")].number == 15


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_api_round_trip(client):
    cals = client.get("/api/calendars").json()
    assert any(c["code"] == "A26" and c["session"] == "A26" for c in cals)
    c = client.get("/api/calendars/A26").json()
    assert client.put("/api/calendars/H27", json={**c, "start": "2027-01-20", "end": "2027-05-20",
                                                  "days_off": [], "swaps": [], "final_exams": None}).status_code == 200
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    p2 = {**p, "calendar": "H27"}
    assert client.put("/api/plans/203-SN3-RE/H27-g2", json=p2).status_code == 200
    assert client.delete("/api/calendars/H27").status_code == 409   # still used by a plan
    sch = client.post("/api/plans/schedule", json={"plan": p2}).json()
    assert sch["session"] == "H27" and sch["rows"][0]["date"] >= "2027-01-20"
    bad = client.put("/api/plans/203-SN3-RE/x", json={**p, "calendar": "nope"})
    assert bad.status_code == 422
    assert client.put("/api/plans/203-SN3-RE/x", json={**p, "groups": [{"code": "2", "meetings": [{"day": "lundi", "kind": "nap"}]}]}).status_code == 422
    assert client.get("/api/plans/../x").status_code in (404, 422)
    assert client.delete("/api/plans/203-SN3-RE/H27-g2").json()["deleted"]
    assert client.delete("/api/calendars/H27").json()["deleted"]


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="LaTeX absent")
def test_plan_pdf(client):
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    p["sessions"][0]["topics"].append("Coûts & 100 % _ # {x} ~ ^ \\ $")   # escaped, not interpreted
    r = client.post("/api/plans/pdf", json={"plan": p})
    assert r.status_code == 200, r.text
    pdf = client.get(f"/api/previews/{r.json()['pdf']}.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_color_categories_found_from_the_text_or_chosen():
    p = plan([
        {"kind": "theorie", "topics": ["Section 1.1 : les MHS"]},
        {"kind": "labo", "activity": "Laboratoire 1 : pendule"},
        {"kind": "theorie", "topics": ["Révision"]},
        {"kind": "theorie", "activity": "Examen 1", "exam": 1},
        {"kind": "labo", "activity": "Quiz 2"},
        {"kind": "labo", "activity": "Présentations orales"},
        {"kind": "theorie", "topics": ["Section 1.2"], "category": "labo"},
        {"kind": "final"},
    ])
    assert [s.color_category for s in p.sessions] == ["theorie", "labo", "revision", "examen", "quiz", "evaluation",
                                                      "labo", "examen"]
    assert p.sessions[6].auto_category == "theorie"
    rows = PL.build_schedule(cal(), p).rows
    assert next(r for r in rows if r.status == "off").category(p) == "conge"
    with pytest.raises(PL.PlanError):
        plan([{"kind": "theorie", "category": "sieste"}])


def test_plan_colors_round_trip_and_validation():
    base = {"calendar": "A26", "meetings": [{"day": "lundi", "kind": "theorie"}], "sessions": [{"kind": "theorie"}]}
    p = PL.CoursePlan.from_dict("203-SN3-RE", "g2", {**base, "colors": {"examen": "abcdef", "labo": "#10b981"}})
    assert p.colors == {"examen": "#ABCDEF"}   # the default color of labo is not stored
    assert p.to_dict()["colors"] == {"examen": "#ABCDEF"}
    assert {c["key"]: c["color"] for c in p.categories()}["examen"] == "#ABCDEF"
    with pytest.raises(PL.PlanError):
        PL.CoursePlan.from_dict("203-SN3-RE", "g2", {**base, "colors": {"examen": "rouge"}})
    tex = PL.plan_tex(cal(), p, "A26")
    assert r"\definecolor{catexamen}{HTML}{ABCDEF}" in tex and r"\rowcolor{cattheorie" in tex


def test_pdf_leaves_out_the_schedule_warnings():
    p = plan([{"kind": "theorie"}] * 20 + [{"kind": "labo"}] * 3)
    warnings = PL.build_schedule(cal(), p).warnings
    tex = PL.plan_tex(cal(), p, "A26")
    assert warnings and not any(PL.tex_escape(w) in tex for w in warnings)


def test_schedule_payload_gives_the_color_code(client):
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    sch = client.post("/api/plans/schedule", json={"plan": p}).json()
    assert [c["key"] for c in sch["categories"]][:3] == ["theorie", "labo", "examen"]
    assert len(sch["session_categories"]) == len(p["sessions"])
    exam = next(r for r in sch["rows"] if r["exam"] == 1)
    assert exam["category"] == "examen" and exam["color"] == "#EF4444"


def test_in_order_placement_puts_labs_only_in_lab_rooms():
    """Labs are not every week: in « ordre » placement the séances keep one list, a lab waits for a lab room and
    theory fills every other period, lab rooms included."""
    p = PL.CoursePlan.from_dict("203-SN3-RE", "g2", {
        "calendar": "A26", "placement": "ordre",
        "meetings": [{"day": "lundi", "kind": "labo", "hours": 2}, {"day": "mer", "kind": "theorie", "hours": 1.5}],
        "sessions": [{"kind": "theorie", "activity": "T1"}, {"kind": "theorie", "activity": "T2"},
                     {"kind": "labo", "activity": "L1"}, {"kind": "theorie", "activity": "T3"}]})
    rows = [r for r in PL.build_schedule(cal(start="2026-08-24"), p).rows if r.status == "class"]
    got = [(r.date, p.sessions[r.session].activity, r.room_kind) for r in rows]
    # lun. 24 (labo room) gets T1 (theory goes anywhere), mer. 26 T2, lun. 31 the lab, mer. 2 sept. T3
    assert got == [(D(2026, 8, 24), "T1", "labo"), (D(2026, 8, 26), "T2", "theorie"),
                   (D(2026, 8, 31), "L1", "labo"), (D(2026, 9, 2), "T3", "theorie")]
    assert [r.number for r in rows] == [1, 2, 1, 3] and rows[2].kind == "labo"
    assert PL.CoursePlan.from_dict("c", "n", p.to_dict()).placement == "ordre"


def test_in_order_lab_skips_a_theory_room():
    p = PL.CoursePlan.from_dict("203-SN3-RE", "g2", {
        "calendar": "A26", "placement": "ordre",
        "meetings": [{"day": "lundi", "kind": "theorie"}, {"day": "mer", "kind": "labo"}],
        "sessions": [{"kind": "labo", "activity": "L1"}, {"kind": "theorie", "activity": "T1"}]})
    s = PL.build_schedule(cal(start="2026-08-24"), p)
    rows = [r for r in s.rows if r.status == "class"]
    assert [p.sessions[r.session].activity for r in rows] == ["T1", "L1"]
    assert any("local de labo" in w for w in s.warnings)


def test_lab_longer_than_its_period_is_flagged():
    from types import SimpleNamespace
    p = plan([{"kind": "theorie"}, {"kind": "labo", "lab": "203-SN3-RE/pendule"}],
             meetings=[{"day": "lundi", "kind": "labo", "hours": 1.5}, {"day": "ven", "kind": "theorie", "hours": 1.5}])
    labs = {"203-SN3-RE/pendule": SimpleNamespace(duration_h=2.0, title="Pendule", variant=lambda c: None)}
    sch = PL.build_schedule(cal(), p)
    w = PL.lab_fit_warnings(p, sch, labs)
    assert w and "2 h" in w[0] and "1,5 h" in w[0]
    labs["203-SN3-RE/pendule"].duration_h = 1.5
    assert not PL.lab_fit_warnings(p, sch, labs)
