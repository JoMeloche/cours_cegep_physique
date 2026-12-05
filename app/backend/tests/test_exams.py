"""Any number of exams per course, the final exam, custom titles and the printed course code."""
import datetime as dt
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen.generate import ExamRequest, build_document, exam_basename, plan_exam
from examgen.library import FINAL, Library, exam_heading, exam_id

C = "203-SN3-RE"


@pytest.fixture()
def root(tmp_path):
    r = tmp_path / "lib"
    copy_library(r)
    return r


@pytest.fixture()
def client(root, monkeypatch):
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_exam_id():
    assert exam_id(3) == 3 and exam_id("12") == 12 and exam_id("Final") == FINAL
    for bad in ("0", "-1", "abc", "../x", 0, True):
        with pytest.raises(ValueError):
            exam_id(bad)
    assert exam_heading(2) == r"Examen \#2" and exam_heading(FINAL) == "Examen final"
    assert exam_heading(2, "Examen de mi-session") == "Examen de mi-session"


def test_more_than_three_exams_and_final(client):
    for n in (4, 5, "final"):
        d = client.get(f"/api/exams/{C}/{n}").json()
        assert d["saved"] is False
        assert client.put(f"/api/exams/{C}/{n}", json=d).status_code == 200
    sn3 = next(c for c in client.get("/api/courses").json() if c["code"] == C)
    assert sn3["exams"][-3:] == [4, 5, "final"]  # numbers first, the final exam last

    assert client.get(f"/api/exams/{C}/nope").status_code == 400
    r = client.delete(f"/api/exams/{C}/5").json()
    assert r["deleted"] and 5 not in r["exams"]


def test_final_covers_every_topic(root):
    import shutil
    shutil.rmtree(root / "echeanciers", ignore_errors=True)  # with an échéancier: the topics it teaches (test_topic_status)
    L = Library(root)
    fin = L.exam_def(C, FINAL)
    dev_topics = {t for t in L.topics(C) if L.questions(C, t, "developpement")}
    covered = {t for s in fin.sections if s.type == "developpement" for sl in s.slots for t in sl.topics}
    assert covered == dev_topics and fin.duration_min == 180
    assert len(dev_topics) > 4  # more than a regular exam's default


def test_title_roundtrip_and_cover(client, root):
    d = client.get(f"/api/exams/{C}/final").json()
    d["title"] = "Examen final & synthèse"
    client.put(f"/api/exams/{C}/final", json=d)
    sn3 = next(c for c in client.get("/api/courses").json() if c["code"] == C)
    assert sn3["exam_titles"] == {"final": "Examen final & synthèse"}

    L = Library(root)
    L.save_config({**L.config, "courses": {**L.config["courses"], C: {**L.config["courses"][C], "print_code": "203-NYC-05"}}})
    L = Library(root)
    req = ExamRequest.from_dict({"course": C, "exam_number": "final", "date": "2026-12-10", "professor": "X", "n_versions": 1})
    plan = plan_exam(L, req)
    tex, _ = build_document(L, plan, plan.versions[0], with_solutions=False)
    assert r"Examen final \& synthèse" in tex and "203-NYC-05" in tex and "#final" not in tex
    assert exam_basename(C, FINAL, dt.date(2026, 12, 10), 1, L.config) == "203-NYC-05_Examen_final_A26_v1"


def test_old_cover_templates_still_work(root):
    L = Library(root)
    (L.templates_dir).mkdir(parents=True, exist_ok=True)
    (L.templates_dir / "cover.tex").write_text(r"\textbf{<<exam_label>> \#<<exam_number>>} <<course>>", encoding="utf-8")
    for n, want in ((2, r"Examen \#2"), ("final", "Examen final")):
        req = ExamRequest.from_dict({"course": C, "exam_number": n, "date": "2026-12-10", "professor": "X", "n_versions": 1})
        plan = plan_exam(L, req)
        tex, _ = build_document(L, plan, plan.versions[0], with_solutions=False)
        assert rf"\textbf{{{want}}}" in tex


def test_homework_is_one_plain_version(tmp_path):
    """Devoir / exercices supplémentaires: one version, a short heading right above the questions, no page
    break, no answer space, no points; their own file names and saved structures."""
    from conftest import copy_library
    from examgen.generate import ExamRequest, build_document, plan_exam, version_basename
    from examgen.library import Library
    L = Library(copy_library(tmp_path / "lib"))
    req = ExamRequest.from_dict({"course": "203-SN3-RE", "exam_number": 2, "date": "2026-10-05", "n_versions": 3,
                                 "material": "devoir", "makeup": True})
    assert req.n_versions == 1 and not req.makeup
    p = plan_exam(L, req)
    assert len(p.versions) == 1 and p.exam_def.material == "devoir" and p.versions[0].placed
    tex, _ = build_document(L, p, p.versions[0], with_solutions=False)
    body = tex.split(r"\begin{document}", 1)[1]
    assert "Devoir 2" in body and "À remettre le" in body
    for gone in (r"\newpage", r"\vfill", r"\rule{\linewidth}", "points", r"\hrulefill"):
        assert gone not in body, gone
    assert version_basename(req, 1, L.config).endswith("_Devoir_2_A26")
    sol, _ = build_document(L, p, p.versions[0], with_solutions=True)
    assert "Solutionnaire" in sol
    # its structure is saved apart from the exam's
    L.save_exam_def(p.exam_def)
    assert L.exam_numbers("203-SN3-RE", "devoir") == [2] and L.exam_path("203-SN3-RE", 2, "devoir").name == "devoir_2.yaml"
    assert L.exam_def("203-SN3-RE", 2, material="devoir").material == "devoir"


def test_homework_exports_without_key(tmp_path):
    from conftest import copy_library
    from examgen.generate import ExamRequest, export_exam, plan_exam
    from examgen.library import Library
    L = Library(copy_library(tmp_path / "lib"))
    req = ExamRequest.from_dict({"course": "203-SN3-RE", "exam_number": 1, "date": "2026-10-05", "material": "exercices"})
    res = export_exam(L, plan_exam(L, req), record_usage=False)
    names = sorted(f.name for f in res.files)
    assert res.folder.name == "Exercices_1_A26"
    assert names == ["203-SN3-RE_Exercices_1_A26.pdf", "203-SN3-RE_Exercices_1_A26_solution.pdf"], names


def test_simulation_is_a_practice_exam(tmp_path):
    from conftest import copy_library
    from examgen.generate import ExamRequest, build_document, plan_exam, version_basename
    from examgen.library import Library
    L = Library(copy_library(tmp_path / "lib"))
    req = ExamRequest.from_dict({"course": "203-SN3-RE", "exam_number": 1, "date": "2026-10-05", "n_versions": 3,
                                 "material": "simulation"})
    assert req.n_versions == 1 and req.is_exam
    p = plan_exam(L, req)
    assert p.exam_def.material == "simulation"
    tex, _ = build_document(L, p, p.versions[0], with_solutions=False)
    assert "Simulation de l'examen 1" in tex and "Version" not in tex.split(r"\begin{document}")[1][:900]
    assert r"\newpage" in tex   # the exam's layout, answer space included
    assert version_basename(req, 1, L.config).endswith("_Simulation_1_A26")
