"""The whole course as a Moodle backup (.mbz)."""
import datetime as dt
import io
import os
import re
import tarfile
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from conftest import SRC, copy_library
from examgen import course_export as CX
from examgen import mbz
from examgen import planner as PL
from examgen.moodle import Rendered


def _open(data: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        return {m.name: t.extractfile(m).read() for m in t.getmembers() if m.isfile()}


def _check_structure(files: dict[str, bytes]) -> ET.Element:
    """What Moodle's restore relies on: every XML parses, every listed activity and section has its files,
    every file record has its content, every quiz slot points at a question of questions.xml."""
    for name, data in files.items():
        if name.endswith(".xml"):
            ET.fromstring(data)
    info = ET.fromstring(files["moodle_backup.xml"]).find("information")
    for a in info.find("contents/activities").iter("activity"):
        d, mod = a.findtext("directory"), a.findtext("modulename")
        for f in ("module.xml", f"{mod}.xml", "inforef.xml", "grades.xml", "roles.xml"):
            assert f"{d}/{f}" in files, f"{d}/{f}"
    for s in info.find("contents/sections").iter("section"):
        assert f"{s.findtext('directory')}/section.xml" in files
    for f in ET.fromstring(files["files.xml"]).iter("file"):
        h = f.findtext("contenthash")
        assert f"files/{h[:2]}/{h}" in files
    entries = {e.get("id") for e in ET.fromstring(files["questions.xml"]).iter("question_bank_entry")}
    for name, data in files.items():
        if name.endswith("/quiz.xml"):
            for ref in ET.fromstring(data).iter("questionbankentryid"):
                assert ref.text in entries
    # file ids an activity uses are declared in its inforef
    declared = {i.text for n, d in files.items() if n.endswith("inforef.xml") for i in ET.fromstring(d).iter("id")}
    for f in ET.fromstring(files["files.xml"]).iter("file"):
        if f.findtext("component") != "question":
            assert f.get("id") in declared
    return info


def _mc(name="Q") -> Rendered:
    return Rendered("multichoice", name, "<p>Combien ?</p><img src=\"@@PLUGINFILE@@/f.png\">", files={"f.png": b"\x89PNG"},
                    answers=[(100, "<p>Deux</p>"), (0, "<p>Trois</p>")])


def test_writer_makes_a_restorable_layout():
    b = mbz.CourseBackup("Ondes", "SN3 A26", dt.date(2026, 8, 20), dt.date(2026, 12, 19))
    w = b.section("Semaine 1", "<p>x</p>", available_from=dt.date(2026, 8, 17))
    b.label(w, "À faire", "<ul><li>Lire</li></ul>")
    b.resource(w, "Protocole", "lab.pdf", b"%PDF-1.4")
    b.assign(w, "Rapport", "<p>Remettre</p>", due=b.ts(dt.datetime(2026, 8, 24, 8, 10)), grade=25)
    calc = Rendered("calculated", "C", "<p>{a}</p>", formula="2*{a}", datasets={"a": [1.0, 2.0]},
                    dataset_range={"a": (1, 2, 0)})
    num = Rendered("numerical", "N", "<p>?</p>", answer=3.5)
    b.quiz(w, "Prép.", "<p>Lire</p>", [(_mc(), 1), (calc, 2), (num, 1), (Rendered("essay", "E", "<p>?</p>"), 1)],
           opens=b.ts(dt.date(2026, 8, 18)), closes=b.ts(dt.datetime(2026, 8, 20, 23, 59)))
    b.course_event("Examen 1", "<p>…</p>", b.ts(dt.date(2026, 9, 28)))
    files = _open(b.write(filename="t.mbz"))
    info = _check_structure(files)
    assert info.findtext("moodle_version") == mbz.MOODLE_VERSION
    quiz = next(d for n, d in files.items() if n.endswith("/quiz.xml")).decode()
    assert "<sumgrades>5.00000</sumgrades>" in quiz and "<timeclose>" in quiz
    q = files["questions.xml"].decode()
    for qt in ("multichoice", "calculated", "numerical", "essay"):
        assert f"<qtype>{qt}</qtype>" in q
    assert "<options>uniform:1:2:0</options>" in q
    assert b'"type":"date"' in next(d for n, d in files.items() if n.endswith("section.xml") and b"Semaine 1" in d)
    # times are the school's local time: 2026-08-24 08:10 in Montréal is 12:10 UTC
    assert b.ts(dt.datetime(2026, 8, 24, 8, 10)) == int(dt.datetime(2026, 8, 24, 12, 10, tzinfo=dt.timezone.utc).timestamp())
    assert any(n.startswith("files/") and d == b"%PDF-1.4" for n, d in files.items())


def test_time_in_box_text():
    assert CX.time_in_text(r"avant le <<date_remise>> à 8\,h\,10.") == dt.time(8, 10)
    assert CX.time_in_text("avant le lundi à 23 h 59") == dt.time(23, 59)
    assert CX.time_in_text("à la fin de la période") is None
    assert CX.parse_time("8h10") == dt.time(8, 10)
    with pytest.raises(PL.PlanError):
        CX.parse_time("25:00")


def _plan():
    st = PL.PlanStore(SRC)
    return st.calendar("A26"), st.plan("203-SN3-RE", "A26-g2")


def test_course_from_the_echeancier():
    cal, plan = _plan()
    quizzes = [CX.QuizItem("p1", "Préparation au cours de vendredi", "<p>Lire</p>", [(_mc(), 1)],
                           dt.datetime(2026, 8, 17), dt.datetime(2026, 8, 20, 23, 59), dt.date(2026, 8, 21)),
               CX.QuizItem("p2", "Préparation au cours de vendredi", "", [(_mc(), 1)],
                           dt.datetime(2026, 8, 24), dt.datetime(2026, 8, 27, 23, 59), dt.date(2026, 8, 28)),
               CX.QuizItem("vide", "Vide", "", [(Rendered("essay", "E", ""), 1)], None, None, None)]
    lab = CX.LabItem(1, "Oscillations libres", dt.date(2026, 8, 24), dt.date(2026, 9, 14), b"%PDF", "lab1.pdf",
                     "Fichier Excel", "<p>Remettez le fichier.</p>", dt.time(8, 10))
    b, rep = CX.build_course(cal, plan, session="A26", course_title="Ondes et physique moderne", code="203-SN3-RE",
                             teacher="Jo", labs=[lab], quizzes=quizzes, plan_pdf=b"%PDF")
    names = [s.name for s in b.sections]
    assert names[1].startswith("Semaine 18") and names[-1] == "Examens"  # newest week first, as in Jo's course
    assert {"Préparations aux cours", "Laboratoires"} <= set(names)
    assert rep.quizzes == 2 and rep.exams == 3 and rep.assignments == 1 and rep.lab_pdfs == 1
    assert any("vide" in w for w in rep.warnings)
    titles = [m.title for m in b.modules() if m.modname == "quiz"]
    assert titles == ["Préparation au cours de vendredi 21 août", "Préparation au cours de vendredi 28 août"]
    week1 = next(s for s in b.sections if s.name and s.name.startswith("Semaine 1 "))
    assert "Présentation et plan de cours" in week1.summary
    todo = next(m for m in week1.modules if m.modname == "label")
    assert "jeudi 20 août, 23 h 59" in todo.body[1][1]
    a = next(m for m in b.modules() if m.modname == "assign")
    due = dict((c[0], c[1]) for c in a.body)["duedate"]
    assert due == b.ts(dt.datetime(2026, 9, 14, 8, 10))
    exams = next(m for m in b.modules() if m.title == "Examens")
    assert "Section 1.13 : effet Doppler sonore" in exams.body[1][1]   # notions covered by exam 1
    _check_structure(_open(b.write()))

    b2, _ = CX.build_course(cal, plan, session="A26", labs=[lab], quizzes=quizzes,
                            options=CX.Options(layout="weeks", newest_first=False))
    assert b2.sections[1].name.startswith("Semaine 1 ")
    week2 = next(s for s in b2.sections if s.name and s.name.startswith("Semaine 2 "))
    assert {m.modname for m in week2.modules} >= {"quiz", "resource", "assign"}
    assert "Laboratoires" not in [s.name for s in b2.sections]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_api_builds_and_serves_the_backup(client):
    plan = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    for s in plan["sessions"]:
        if s.get("activity", "").startswith("Laboratoire 8"):
            s["lab"] = "203-SN3-RE/transferts_chaleur"
        if s.get("activity", "").startswith("Laboratoire 1 : oscillations libres (partie 2)"):
            s["due"] = ["Exercices du chapitre 1"]
    r = client.post("/api/plans/moodle-course", json={"plan": plan, "options": {"due_time": "22:00"}})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["name"] == "moodle_203-SN3-RE_A26_gr2.mbz"
    rep = d["report"]
    assert rep["labs"] == 1 and rep["assignments"] == 2 and rep["exams"] == 3
    f = client.get(f"/api/moodle-course/{d['id']}.mbz")
    assert f.status_code == 200 and f.content[:2] == b"\x1f\x8b"
    files = _open(f.content)
    _check_structure(files)
    if os.environ.get("EXAMGEN_SKIP_LATEX") != "1" and rep["lab_pdfs"]:
        assert any(re.search(rb"Transferts de chaleur", v) for k, v in files.items() if k.endswith("resource.xml"))
    assert client.get("/api/moodle-course/" + "0" * 32 + ".mbz").status_code == 404
    bad = client.post("/api/plans/moodle-course", json={"plan": plan, "options": {"due_time": "99:00"}})
    assert bad.status_code == 422
