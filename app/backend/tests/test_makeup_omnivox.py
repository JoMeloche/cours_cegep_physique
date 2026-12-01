"""Reprise for chosen students (avoid what each one already saw) and the mark export for Omnivox / Léa."""
import json
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import correction as CR, results as RS
from examgen.generate import ExamRequest, plan_exam
from examgen.library import Library

C = "203-SN3-RE"


@pytest.fixture()
def root(tmp_path):
    r = tmp_path / "lib"
    copy_library(r)
    return r


@pytest.fixture()
def graded(root):
    """Examen 1 (A26), two versions with different questions, graded: Julie wrote v1, Marc v2, Paul was absent."""
    L = Library(root).ensure()
    req = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2026-10-15", "n_versions": 2,
                                 "mode": "different", "seed": 11, "professors": ["Jo"]})
    plan = plan_exam(L, req)
    rec = plan.to_dict(L)
    store = RS.Store(L.root)
    rs = RS.new_exam_set(store, L, course=C, folder="Examen_1_A26", record=rec, makeup=False, session="A26")
    full = {c["key"]: c["points"] for c in RS.columns(rs) if c["key"] in {
        f"{q['number']}/{p['key']}" for q in rs["versions"]["1"] for p in q["parts"]}}
    RS.set_students(rs, [
        {"name": "Julie Tremblay", "da": "2345678", "group": "01", "version": 1, "scores": full},
        {"name": "Marc Roy", "da": "2400001", "group": "02", "version": 2, "scores": {}},
        {"name": "Paul Absent", "da": "", "group": "01", "absent": True},
    ])
    store.save(rs)
    v = {n: {p["question_id"] for p in vp["placed"]} for n, vp in ((v["number"], v) for v in rec["versions"])}
    return L, store.load(rs["id"]), v


def test_seen_questions_follow_the_version_written(graded):
    L, rs, v = graded
    seen, where = RS.seen_questions([rs], C, {"name": "Julie Tremblay"})
    assert seen == v[1] and where
    # the DA wins over the name
    assert RS.seen_questions([rs], C, {"name": "J. T.", "da": "2 345 678".replace(" ", "")})[0] == v[1]
    # absent: saw nothing; unknown: nothing
    assert RS.seen_questions([rs], C, {"name": "Paul Absent"}) == (set(), [])
    assert RS.seen_questions([rs], C, {"name": "Inconnu"}) == (set(), [])


def test_makeup_for_a_student_avoids_what_they_saw(graded):
    L, rs, v = graded
    req = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2026-10-20", "n_versions": 1, "makeup": True,
                                 "seed": 3, "makeup_students": [{"name": "Julie Tremblay", "da": "2345678"}, "Inconnu"]})
    assert req.makeup_students == [{"name": "Julie Tremblay", "da": "2345678"}, {"name": "Inconnu", "da": ""}]
    plan = plan_exam(L, req)
    used = {p.question_id for p in plan.versions[0].placed}
    missing_warning = [w for w in plan.warnings if "Inconnu" in w]
    assert missing_warning
    # every question Julie saw is avoided unless the bank ran out (then a warning names her)
    for q in used & v[1]:
        assert any("Julie Tremblay" in w and L.get(q).title in w for w in plan.warnings)
    assert len(used & v[1]) < len(v[1])
    # the record keeps who the reprise was for (Refaire)
    assert plan.to_dict(L)["request"]["makeup_students"][0]["da"] == "2345678"


def test_known_students_for_the_reprise(graded):
    L, rs, v = graded
    out = RS.known_students([rs], C, "A26", 1)
    assert [s["name"] for s in out][0] == "Paul Absent"   # absent students first
    julie = next(s for s in out if s["name"] == "Julie Tremblay")
    assert julie["version"] == 1 and julie["pct"] == 100 and julie["da"] == "2345678"


def test_omnivox_rows_and_csv(graded):
    L, rs, v = graded
    rows = RS.omnivox_rows(rs, scale="pct")
    julie = next(r for r in rows if r["da"] == "2345678")
    assert (julie["last"], julie["first"], julie["note"]) == ("Tremblay", "Julie", "100,0")
    assert next(r for r in rows if r["last"] == "Absent")["note"] == ""
    assert RS.omnivox_rows(rs, absent="ABS")[0]["note"] in {"ABS", "100,0", ""}
    assert {r["group"] for r in RS.omnivox_rows(rs, group="02")} == {"02"}
    pts = RS.omnivox_rows(rs, scale="points", decimals=2)
    assert next(r for r in pts if r["da"] == "2345678")["note"] == f"{julie['max']:.2f}".replace(".", ",")
    csv = RS.omnivox_csv(rs, scale="sur20", decimals=0)
    assert csv.startswith("﻿No de DA;Nom;Prénom;Groupe;Note\r\n")
    assert "2345678;Tremblay;Julie;01;20\r\n" in csv
    assert RS.split_name("Tremblay, Julie") == ("Tremblay", "Julie")


def test_paste_reads_the_da_column(graded):
    L, rs, v = graded
    cols = RS.columns(rs)
    text = "Étudiant\tNo de DA\tVersion\tTotal\nNouvelle Élève\t2 500 000\t1\t3\n"
    rows, ignored = RS.parse_table(rs, text)
    assert rows[0]["da"] == "2 500 000" and not ignored
    RS.merge_rows(rs, rows)
    assert next(s for s in rs["students"] if s["name"] == "Nouvelle Élève")["da"] == "2500000"
    # same DA, name typed differently: the same student
    RS.merge_rows(rs, RS.parse_table(rs, "Nom\tDA\tTotal\nÉlève N.\t2500000\t4\n")[0])
    assert sum(1 for s in rs["students"] if s.get("da") == "2500000") == 1
    assert "No de DA" in RS.template_csv(rs).splitlines()[0] and cols


def test_routes(root, graded, monkeypatch):
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.delenv(CR.ENV_URL, raising=False)
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    client = TestClient(app)
    L, rs, v = graded
    r = client.get(f"/api/resultats/sets/{rs['id']}/omnivox.csv", params={"scale": "pct", "group": "01"})
    assert r.status_code == 200 and "Omnivox.csv" in r.headers["content-disposition"]
    assert "2345678;Tremblay;Julie;01;100,0" in r.text and "Roy" not in r.text
    p = client.get(f"/api/resultats/sets/{rs['id']}/omnivox").json()
    assert p["missing_da"] == ["Paul Absent"] and p["groups"] == ["01", "02"]
    e = client.get("/api/resultats/eleves", params={"course": C, "exam_number": "1", "date": "2026-10-20"}).json()
    assert e["session"] == "A26" and len(e["students"]) == 3
    json.dumps(e)
