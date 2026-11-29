"""Quizzes and their Moodle XML export."""
import os
import random
import re
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import moodle as M
from examgen import quiz as QZ
from examgen import texhtml as T
from examgen.library import Library
from examgen.model import Question


# ------------------------------------------------------------------ LaTeX -> HTML
def conv(tex, values=None):
    values = values or {}
    c = T.Converter(value=lambda n: values.get(n, "{" + n + "}"), fpeval=lambda e, o: "42")
    return c.convert(tex), c.warnings


def test_siunitx_and_math_become_html_and_mathjax():
    html, warns = conv(r"Une masse de \qty{2.5}{kg} oscille à $f = \qty{\v{f}}{Hz}$ et \num{3e-4}.", {"f": "{f}"})
    assert "2,5&nbsp;kg" in html
    assert r"\(f = {f}\,\mathrm{Hz}\)" in html
    assert "3 × 10<sup>−4</sup>" in html
    assert not warns


def test_lists_center_and_escaping():
    html, _ = conv("Soit $a<b$ \\& c.\n\n\\begin{enumerate}[label=\\alph*)]\n\\item Un\n\\item Deux\n\\end{enumerate}")
    assert r"\(a&lt;b\)" in html and "&amp; c." in html
    assert '<ol style="list-style-type:lower-alpha"><li>Un</li><li>Deux</li></ol>' in html


def test_units():
    assert T.unit_html("m/s^2") == "m/s<sup>2</sup>"
    assert T.unit_html(r"\micro\coulomb") == "µC"
    assert T.unit_math("W/(m^2.K^4)") == r"\mathrm{W}/(\mathrm{m}^{2}\cdot \mathrm{K}^{4})"


def test_split_parts():
    stem, items, after = T.split_parts("Énoncé\n\\begin{enumerate}[label=\\alph*)]\n\\item A\n\\item B \\begin{itemize}\\item x\\end{itemize}\n\\end{enumerate}\nFin")
    assert stem.strip() == "Énoncé" and len(items) == 2 and "itemize" in items[1] and after.strip() == "Fin"


def test_moodle_formula():
    f = M.moodle_formula("F*(f0/(f0 - fb))**2 + sqrt(g*L) - deg(asin(x))", lambda n: "{" + n + "}")
    assert f == "((({F}*pow(({f0}/({f0}-{fb})),2))+sqrt((9.81*{L})))-rad2deg(asin({x})))"
    assert M.eval_moodle_formula("pow({a},2)+pi()", {"a": 3}) == pytest.approx(9 + 3.14159265, rel=1e-6)
    with pytest.raises(M.NoFormula):
        M.moodle_formula("a if a > 0 else -a", lambda n: "{" + n + "}")


# ------------------------------------------------------------------ building questions
@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    return Library(copy_library(tmp_path_factory.mktemp("lib"))).ensure()


def builder(lib):
    return M.Builder(M.Figures(lib.figures_dir, lib.template("preamble.tex")))


def test_concept_question_is_multichoice(lib):
    q = next(q for q in lib.questions("203-SN3-RE") if q.type == "conceptuel" and q.choices and not q.variables)
    r = builder(lib).concept(q)
    assert r.kind == "multichoice" and len(r.answers) == len(q.choices)
    assert [f for f, _ in r.answers].count(100.0) == 1
    assert "Justification" not in r.text and "\\choices" not in r.text


def test_development_question_is_calculated_with_consistent_values(lib):
    q = lib.get("203-SN3-RE/Battements/bat_accord_corde")
    [r] = builder(lib).development(q, ["b"])
    assert r.kind == "calculated"
    assert r.formula == "({F}*pow(({f0}/({f0}-{fb})),2))"
    n = len(r.datasets["F"])
    assert n >= 10 and all(len(col) == n for col in r.datasets.values())
    for i in range(n):  # every value set gives the same answer as our own solver
        vals = {w: col[i] for w, col in r.datasets.items()}
        expected = vals["F"] * (vals["f0"] / (vals["f0"] - vals["fb"])) ** 2
        assert M.eval_moodle_formula(r.formula, vals) == pytest.approx(expected)
    assert "{f0}" in r.text and "N, avec 3 chiffres significatifs" in r.text


def test_si_factor_goes_into_the_formula(lib):
    q = next(q for q in lib.questions() if any(v.si != 1 for v in q.variables.values()) and q.parts
             and all(p.expr for p in q.parts) and "tikzpicture" not in q.body)
    rs = builder(lib).development(q)
    calc = [r for r in rs if r.kind == "calculated" and r.formula != "{ans}"]
    assert calc and any("*" in r.formula for r in calc)


def test_figure_with_values_falls_back_to_fixed_numerical(lib):
    q = lib.get("203-SN1-RE/Cinematique_1D/cin_balle_balcon")
    rs = builder(lib).development(q)
    assert {r.kind for r in rs} == {"numerical"}
    assert all("figure" in r.note for r in rs)


def test_xml_is_well_formed_and_holds_categories(lib):
    quiz = QZ.Quiz("203-SN3-RE", "prep-1", title="Préparation au cours de vendredi", items=[
        QZ.QuizItem("203-SN3-RE/Battements/bat_accord_corde", ["b"]),
        QZ.QuizItem("203-SN3-RE/Doppler/1emetteur2recepteur"),
    ])
    rep = QZ.export_moodle(lib, [quiz], category_root="top/Quiz 203-SN3-RE")
    root = ET.fromstring(rep.xml.encode())
    types = [q.get("type") for q in root.findall("question")]
    assert types == ["category", "calculated", "multichoice", "essay"]
    assert root.find("question/category/text").text == "top/Quiz 203-SN3-RE/Préparation au cours de vendredi [prep-1]"
    mc = root.findall("question")[2]
    assert mc.find("questiontext/file").get("name") == "1emetteur2recepteur.png"
    assert "@@PLUGINFILE@@/1emetteur2recepteur.png" in mc.find("questiontext/text").text
    assert mc.find("shuffleanswers").text == "false"  # pin_last: the last choice stays last
    assert rep.skipped == []


def test_whole_bank_converts(lib):
    """Every question either exports or says why; no crash, no unknown LaTeX left behind."""
    b = builder(lib)
    b.value_sets = 3
    bad = []
    for q in lib.questions():
        try:
            rs = [b.concept(q)] if q.type == "conceptuel" else b.development(q)
        except M.ExportError:
            continue
        for r in rs:
            bad += [f"{q.id}: {w}" for w in r.warnings if "TikZ" not in w]
            assert "\\v{" not in r.text and "\\qty" not in r.text
    assert bad == []


# ------------------------------------------------------------------ the échéancier side
@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_quiz_round_trip_attach_and_dates(client):
    q = {"title": "Préparation", "questions": ["203-SN3-RE/Battements/c_bat_cire",
                                               {"question": "203-SN3-RE/Battements/bat_accord_corde", "parts": ["b"]}],
         "comments": True, "tolerance": 2, "attach": {"plan": "A26-g2", "session": 4}}
    r = client.put("/api/quizzes/203-SN3-RE/prep-x", json=q)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["questions"][1] == {"question": "203-SN3-RE/Battements/bat_accord_corde", "parts": ["b"]}
    [slot] = got["sessions"]
    assert slot["plan"] == "A26-g2" and slot["session"] == 4
    # closes at 23:59 the day before the class, opens on the day of the class before
    assert slot["closes"].endswith("T23:59") and slot["closes"][:10] < slot["date"]
    assert slot["opens"] < slot["closes"]
    plan = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    assert plan["sessions"][4]["quiz"] == "prep-x"
    # moving it to another session unlinks the first
    q["attach"]["session"] = 2
    client.put("/api/quizzes/203-SN3-RE/prep-x", json=q)
    plan = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    assert "quiz" not in plan["sessions"][4] and plan["sessions"][2]["quiz"] == "prep-x"
    # the planner keeps the link when the échéancier is saved again
    client.put("/api/plans/203-SN3-RE/A26-g2", json=plan)
    assert client.get("/api/plans/203-SN3-RE/A26-g2").json()["sessions"][2]["quiz"] == "prep-x"
    # export
    rep = client.get("/api/quizzes/203-SN3-RE/export/report?plan=A26-g2").json()
    assert rep["quizzes"][0]["name"] == "prep-x" and rep["quizzes"][0]["closes"]
    xml = client.get("/api/quizzes/203-SN3-RE/export/moodle.xml?plan=A26-g2")
    assert xml.status_code == 200 and xml.headers["content-type"].startswith("application/xml")
    ET.fromstring(xml.content)
    # delete unlinks
    client.delete("/api/quizzes/203-SN3-RE/prep-x")
    assert "quiz" not in client.get("/api/plans/203-SN3-RE/A26-g2").json()["sessions"][2]


def test_auto_prep_quizzes_follow_the_topics(client):
    r = client.post("/api/plans/203-SN3-RE/A26-g2/quizzes/auto", json={"n_questions": 3})
    assert r.status_code == 200, r.text
    created = r.json()["created"]
    assert created
    quizzes = {q["name"]: q for q in client.get("/api/quizzes?course=203-SN3-RE").json()}
    plan = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    for i, s in enumerate(plan["sessions"]):
        if s.get("quiz"):
            q = client.get(f"/api/quizzes/203-SN3-RE/{s['quiz']}").json()
            assert q["title"].startswith("Préparation au cours de ")
            assert all(t in q["intro"] for t in s["topics"])
    doppler = next(n for n in created if any("Doppler" in str(x) for x in client.get(f"/api/quizzes/203-SN3-RE/{n}").json()["questions"]))
    assert quizzes[doppler]["sessions"]
    # running it again adds nothing
    assert client.post("/api/plans/203-SN3-RE/A26-g2/quizzes/auto", json={}).json()["created"] == []


def test_preview_and_ics(client):
    r = client.post("/api/quizzes/preview", json={"course": "203-SN3-RE", "title": "t",
                                                  "questions": ["203-SN3-RE/Battements/bat_accord_corde"]})
    body = r.json()
    calc = [q for q in body["questions"] if q["kind"] == "calculated"]
    assert calc and not re.search(r"\{f0\}", calc[0]["html"])  # first value set shown
    client.post("/api/plans/203-SN3-RE/A26-g2/quizzes/auto", json={})
    ics = client.get("/api/plans/203-SN3-RE/A26-g2/calendar.ics").text
    assert ics.startswith("BEGIN:VCALENDAR") and "Quiz : Préparation au cours de" in ics.replace("\r\n ", "")
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))
