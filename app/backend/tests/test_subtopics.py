"""Subtopics: a finer grouping inside a topic, optional, selectable in exam slots (« Topic/Subtopic ») and in the
question list (quiz builder)."""
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen.generate import ExamRequest, plan_exam
from examgen.library import Library
from examgen.model import Question, split_topic
from examgen.topic_status import structure_topics

C = "MAN-SEC5"
T = "Optique_geometrique"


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


def test_split_topic():
    assert split_topic("MHS") == ("MHS", "")
    assert split_topic("Optique_geometrique/Miroirs courbes") == ("Optique_geometrique", "Miroirs courbes")


def test_subtopic_roundtrip():
    q = Question.from_dict("X/T/q", {"title": "Q", "subtopic": " Miroirs  courbes ", "type": "conceptuel",
                                     "points": 4, "time_min": 2}, "corps")
    assert q.subtopic == "Miroirs courbes"
    assert list(q.meta_dict())[:2] == ["title", "subtopic"] and "subtopic" not in q.extra
    assert "subtopic" not in Question.from_dict("X/T/q", {"title": "Q"}, "").meta_dict()  # optional
    assert Question.from_dict("X/T/q", {"subtopic": "a/b"}, "").subtopic == "a-b"  # « / » is the slot separator


def test_every_split_topic_is_fully_assigned(root):
    """In a topic that has subtopics, every question has one (a question without one could never be drawn by
    a subtopic slot, which is fine, but in the shipped bank it would be an oversight)."""
    L = Library(root)
    for course in L.courses():
        for t in L.topics(course):
            qs = L.questions(course, t)
            subs = {q.subtopic for q in qs}
            if subs - {""}:
                assert "" not in subs, f"{course}/{t}: {[q.name for q in qs if not q.subtopic]}"


def test_library_filters_by_subtopic(root):
    L = Library(root)
    assert "Miroirs courbes" in L.subtopics(C, T)
    whole = L.questions(C, T)
    mirrors = L.questions(C, f"{T}/Miroirs courbes")
    assert mirrors and len(mirrors) < len(whole)
    assert all(q.subtopic == "Miroirs courbes" for q in mirrors)
    assert L.questions(C, T, subtopic="miroirs COURBES") == mirrors  # case does not matter
    assert L.questions(C, f"{T}/Nope") == []


def test_exam_slot_draws_only_from_the_chosen_subtopics(root):
    L = Library(root)
    ed = {"course": C, "number": 1, "sections": [
        {"title": "Développement", "type": "developpement",
         "slots": [{"topics": [f"{T}/Miroirs courbes"], "count": 2, "points": 10}]},
        {"title": "Concepts", "type": "conceptuel", "points": 8,
         "slots": [{"topics": [f"{T}/Lentilles", f"{T}/Réfraction"], "count": 2}]}]}
    req = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2026-12-10", "professor": "X",
                                 "n_versions": 3, "exam_def": ed, "seed": 4})
    plan = plan_exam(L, req)
    for v in plan.versions:
        subs = [L.get(p.question_id).subtopic for p in v.placed]
        assert subs[:2] == ["Miroirs courbes"] * 2
        assert set(subs[2:]) <= {"Lentilles", "Réfraction"}
    # DM / NE checks still see the topic itself
    assert structure_topics(req.exam_def) == [T]


def test_api_exposes_subtopics(client):
    sec5 = next(c for c in client.get("/api/courses").json() if c["code"] == C)
    og = next(t for t in sec5["topics"] if t["name"] == T)
    mirrors = next(s for s in og["subtopics"] if s["name"] == "Miroirs courbes")
    assert mirrors["n_dev"] >= 1 and mirrors["n_concept"] >= 1
    assert og["n_dev"] == sum(s["n_dev"] for s in og["subtopics"])
    items = client.get("/api/questions", params={"course": C, "topic": T, "subtopic": "Miroirs courbes"}).json()["items"]
    assert items and {i["subtopic"] for i in items} == {"Miroirs courbes"}
    lone = next(t for t in sec5["topics"] if t["name"] == "Loi_Hooke")
    assert lone["subtopics"] == []  # not every topic is split


def test_every_subtopic_has_four_of_each_type(root):
    """Jo's rule for the shipped bank: a subtopic can fill an exam on its own, so it holds at least
    4 conceptual and 4 development questions."""
    L = Library(root)
    thin = []
    for course in L.courses():
        for t in L.topics(course):
            for sub in L.subtopics(course, t):
                qs = L.questions(course, t, subtopic=sub)
                nc = sum(q.type == "conceptuel" for q in qs)
                nd = sum(q.type == "developpement" for q in qs)
                if nc < 4 or nd < 4:
                    thin.append(f"{course}/{t}/{sub}: {nc} C, {nd} D")
    assert not thin, thin
