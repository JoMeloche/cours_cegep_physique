"""Answer key, barème, make-up exam, print bundle, adapted copies, formula sheets, bank history, plan de cours,
lab grading grids."""
import os
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen.labs import Lab, grid_html, grid_latex
from examgen.model import GradeItem, Question
from examgen.plan_cours import CourseInfo, coverage

HAS_TEX = bool(shutil.which("pdflatex"))
QID = "203-SN3-RE/Battements/bat_deux_tuyaux"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    copy_library(root)
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_bareme_roundtrip_and_check():
    q = Question.from_dict("C/T/n", {"points": 20, "time_min": 5, "bareme": [{"part": "a", "points": 8, "note": "x"},
                                                                              {"part": "b", "points": 12}]}, "body")
    assert [b.part for b in q.bareme] == ["a", "b"]
    assert q.meta_dict()["bareme"][0] == {"part": "a", "points": 8, "note": "x"}
    assert not [p for p in q.problems() if "barème" in p]
    q.bareme.append(GradeItem("c", 1))
    assert any("barème" in p for p in q.problems())


def test_scaled_bareme_keeps_total():
    from examgen.generate import scaled_bareme
    q = Question.from_dict("C/T/n", {"points": 20, "bareme": [{"part": "a", "points": 7}, {"part": "b", "points": 7},
                                                              {"part": "c", "points": 6}]}, "")
    s = scaled_bareme(q, 25)
    assert sum(b.points for b in s) == 25


def test_seed_is_short_and_reproducible(client):
    req = {"course": "203-SN3-RE", "exam_number": 1, "date": "2026-09-28", "professors": ["A"], "n_versions": 2}
    p = client.post("/api/exams/plan", json=req).json()
    assert 100000 <= p["seed"] <= 999999
    again = client.post("/api/exams/plan", json={**req, "seed": p["seed"]}).json()
    assert again["versions"] == p["versions"]


def test_history_and_trash(client):
    q = client.get(f"/api/questions/{QID}").json()
    meta = {**q["meta"], "title": "Nouveau titre", "bareme": [{"part": "a", "points": 10}, {"part": "b", "points": 5},
                                                             {"part": "c", "points": 5}]}
    r = client.put("/api/questions", json={"course": q["course"], "topic": q["topic"], "name": q["name"], "meta": meta,
                                           "body": q["body"], "solution_tex": q["solution_tex"], "original_id": QID})
    assert r.status_code == 200, r.text
    assert r.json()["has_bareme"]
    hist = client.get(f"/api/history/questions/{QID}").json()
    assert len(hist) == 1 and hist[0]["title"] != "Nouveau titre"
    snap = client.get("/api/history/snapshot", params={"id": QID, "version": hist[0]["version"]}).json()
    assert any(n.endswith(".yaml") for n in snap["files"])
    back = client.post("/api/history/restore", json={"id": QID, "version": hist[0]["version"]}).json()
    assert back["title"] == hist[0]["title"]
    assert len(client.get(f"/api/history/questions/{QID}").json()) == 2   # the replaced version is kept too
    # delete -> trash -> restore
    assert client.delete(f"/api/questions/{QID}").status_code == 200
    trash = client.get("/api/trash").json()
    assert trash[0]["id"] == QID
    assert client.post("/api/history/restore", json={"id": QID, "version": trash[0]["version"], "trash": True}).status_code == 200
    assert client.get(f"/api/questions/{QID}").status_code == 200
    assert client.get("/api/trash").json() == []
    assert client.get("/api/history/snapshot", params={"id": "../x/y", "version": "1"}).status_code == 404


def test_formula_sheet_api(client):
    r = client.get("/api/formula-sheets/203-SN3-RE").json()
    assert r["source"] == "course" and "lambda" in r["text"]
    client.put("/api/formula-sheets/203-SN3-RE", json={"text": "exam only", "exam": 2, "for_exam": True})
    assert client.get("/api/formula-sheets/203-SN3-RE", params={"exam": 2}).json()["source"] == "exam"
    assert client.get("/api/formula-sheets/203-SN3-RE", params={"exam": 1}).json()["source"] == "course"
    bad = client.put("/api/formula-sheets/203-SN3-RE", json={"text": r"\documentclass{article}"})
    assert bad.status_code == 422


def test_plan_de_cours_and_coverage(client):
    info = client.get("/api/plans-de-cours/203-SN3-RE").json()
    assert info["policies"] and not info["saved"]
    ev = client.post("/api/plans-de-cours/203-SN3-RE/suggest", json={"plan": "A26-g2"}).json()
    assert sum(e["weight"] for e in ev) == 100
    info.update(competency={"code": "00UT", "statement": "S", "elements": [{"id": "1", "text": "MHS"}, {"id": "2", "text": "Ondes"}]},
                topic_elements={"MHS": ["1"], "Doppler": ["2"]}, evaluations=ev)
    saved = client.put("/api/plans-de-cours/203-SN3-RE", json=info).json()
    assert saved["saved"] and saved["total_weight"] == 100
    p = client.post("/api/exams/plan", json={"course": "203-SN3-RE", "exam_number": 1, "date": "2026-09-28",
                                             "professors": ["A"], "n_versions": 1}).json()
    assert p["coverage"]["code"] == "00UT" and len(p["coverage"]["elements"]) == 2
    if HAS_TEX:
        r = client.post("/api/plans-de-cours/203-SN3-RE/pdf", json={"plan": "A26-g2"})
        assert r.status_code == 200, r.text
        assert client.get(f"/api/previews/{r.json()['pdf']}.pdf").status_code == 200


def test_coverage_splits_points():
    info = CourseInfo.from_dict("C", {"competency": {"elements": [{"id": "1"}, {"id": "2"}]},
                                      "topic_elements": {"A": ["1", "2"], "B": ["2"]}})
    c = coverage(info, [("A", 10), ("B", 10), ("Z", 5)])
    assert [e["points"] for e in c["elements"]] == [5, 15]
    assert c["unmapped_points"] == 5 and c["missing"] == []


def test_lab_grid():
    lab = Lab.from_dict("C", "n", {"title": "T", "grille": {"criteria": [{"criterion": "Mesures & incertitudes", "points": 6},
                                                                       {"criterion": "Analyse", "points": 4}]}}, "corps")
    assert lab.grid_total == 10
    assert r"Mesures \& incertitudes" in grid_latex(lab) and "/10" in grid_latex(lab)
    assert "<table" in grid_html(lab)
    assert lab.meta_dict()["grille"]["criteria"][1] == {"criterion": "Analyse", "points": 4}


@pytest.mark.skipif(not HAS_TEX, reason="pdflatex absent")
def test_export_key_bundle_adapted_and_makeup(client):
    req = {"course": "203-SN3-RE", "exam_number": 1, "date": "2026-09-28", "professors": ["A"], "n_versions": 2,
           "seed": 424242, "print_copies": 3, "adapted": {"versions": [1]}, "record_usage": True}
    r = client.post("/api/exams/export", json=req)
    assert r.status_code == 200, r.text
    kinds = sorted(f["kind"] for f in r.json()["files"])
    assert kinds.count("key") == 1 and kinds.count("print") == 1 and kinds.count("adapted") == 1
    from pypdf import PdfReader
    bundle = next(f["path"] for f in r.json()["files"] if f["kind"] == "print")
    assert len(PdfReader(bundle).pages) % 2 == 0           # duplex: every copy starts on a new sheet
    import json
    from pathlib import Path
    rec = json.loads((Path(r.json()["folder"]) / "record.json").read_text(encoding="utf-8"))
    regular = {it["question_id"] for v in rec["versions"] for it in v["placed"]}
    mk = client.post("/api/exams/plan", json={**req, "seed": None, "makeup": True, "n_versions": 1}).json()
    assert mk["excluded"] >= len(regular)
    reused = regular & {it["question_id"] for it in mk["versions"][0]["placed"]}
    # a question comes back only when its topic has nothing new left, and the teacher is told
    assert len(reused) == sum(1 for w in mk["warnings"] if w.startswith("Reprise : pas assez"))
    assert mk["versions"][0]["basename"].endswith("_reprise")
    ex = client.get("/api/exports").json()[0]
    assert ex["seed"] == 424242 and ex["records"][0]["request"]["course"] == "203-SN3-RE"
    assert {x["kind"] for x in ex["extras"]} == {"key", "print", "adapted"}
