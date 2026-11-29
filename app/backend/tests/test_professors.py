"""Several teachers on one exam: request shape, cover page, old records."""
import pytest

from conftest import copy_library
from examgen.generate import ExamRequest, build_document, join_names, plan_exam
from examgen.library import Library

C = "203-SN3-RE"


@pytest.fixture()
def L(tmp_path):
    r = tmp_path / "lib"
    copy_library(r)
    return Library(r)


def _cover(L, **req):
    r = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2026-09-28", "n_versions": 1, **req})
    plan = plan_exam(L, r)
    return build_document(L, plan, plan.versions[0], with_solutions=False)[0]


def test_request_accepts_one_or_many():
    base = {"course": C, "exam_number": 1, "date": "2026-09-28"}
    assert ExamRequest.from_dict({**base, "professor": "A"}).professors == ["A"]
    r = ExamRequest.from_dict({**base, "professors": [" A ", "B", "", "A"]})
    assert r.professors == ["A", "B"] and r.professor == "A et B"
    assert ExamRequest.from_dict(r.to_dict()).professors == ["A", "B"]
    assert r.to_dict()["professor"] == "A et B"
    assert ExamRequest.from_dict(base).professors == []


def test_join_names():
    assert join_names([]) == "" and join_names(["A"]) == "A"
    assert join_names(["A", "B", "C"]) == "A, B et C"


def test_cover_prints_every_teacher(L):
    assert r"Professeur : \mbox{Marie Curie}" in _cover(L, professors=["Marie Curie"])
    tex = _cover(L, professors=["Marie Curie", "Niels Bohr", "Lise Meitner"])
    assert "Professeurs : \\mbox{Marie Curie}, \\mbox{Niels Bohr} et \\mbox{Lise Meitner}" in tex


def test_plural_label_is_configurable(L):
    L.save_config({**L.config, "cover": {**L.config["cover"], "professor_label": "Enseignant·e",
                                         "professors_label": "Équipe enseignante"}})
    L = Library(L.root)
    assert r"Enseignant·e : \mbox{A}" in _cover(L, professors=["A"])
    assert r"Équipe enseignante : \mbox{A} et \mbox{B}" in _cover(L, professors=["A", "B"])
