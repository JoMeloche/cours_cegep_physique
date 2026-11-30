"""DM / C / NE tags on the topics of the bank, structures proposed from the échéancier, and the warnings."""
import datetime as dt
import json
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import topic_status as TS
from examgen.library import Library


@pytest.fixture()
def root(tmp_path):
    return copy_library(tmp_path / "lib")


@pytest.fixture()
def client(root, monkeypatch):
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_normalize_status():
    assert TS.normalize_status("DM") == "dm"
    assert TS.normalize_status("Non enseigné") == "ne"
    assert TS.normalize_status("choix") == "c"
    assert TS.normalize_status("") == ""
    with pytest.raises(TS.TopicStatusError):
        TS.normalize_status("obligatoire?")


def test_match_topics():
    labels = {"MHS": "Mouvement harmonique simple", "Doppler": "Effet Doppler",
              "Onde_stationnaire": "Onde stationnaire / résonnante", "Lois_Newton": "Lois de Newton"}
    assert TS.match_topics("Section 1.1 : les MHS", labels) == ["MHS"]
    assert TS.match_topics("Section 1.13 : effet Doppler sonore", labels) == ["Doppler"]
    assert TS.match_topics("Section 1.12 : ondes stationnaires (partie 1)", labels) == ["Onde_stationnaire"]
    assert TS.match_topics("Tuyaux résonnants", labels) == ["Onde_stationnaire"]
    assert TS.match_topics("Les lois de Newton", labels) == ["Lois_Newton"]
    assert TS.match_topics("Révision", labels) == []


def test_taught_topics_follow_the_echeancier(root):
    L = Library(root)
    t1 = TS.taught_topics(L, "203-SN3-RE", 1, dt.date(2026, 9, 28))
    assert t1.plan and t1.plan.name == "A26-g2" and t1.exam_found
    assert {"MHS", "Doppler", "Onde_stationnaire"} <= set(t1.since_last)
    assert "Interference" not in t1.since_last
    t2 = TS.taught_topics(L, "203-SN3-RE", 2, dt.date(2026, 10, 30))
    assert "Interference" in t2.since_last and "MHS" not in t2.since_last and "MHS" in t2.so_far
    final = TS.taught_topics(L, "203-SN3-RE", "final", dt.date(2026, 12, 15))
    assert {"MHS", "Interference"} <= set(final.since_last)


def test_statuses_and_proposed_structure(client, root):
    r = client.put("/api/courses/203-SN3-RE/topic-status", json={"statuses": {"MHS": "DM", "Doppler": "ne", "Battements": "c"}})
    assert r.status_code == 200, r.text
    st = r.json()["statuses"]
    assert (st["MHS"], st["Doppler"], st["Battements"]) == ("dm", "ne", "c")
    assert st["Interference"] == "dm" and st["Compton"] == "c"  # built-in tags kept
    assert client.put("/api/courses/203-SN3-RE/topic-status", json={"statuses": {"MHS": "x"}}).status_code == 422
    topics = {t["name"]: t for t in next(c for c in client.get("/api/courses").json() if c["code"] == "203-SN3-RE")["topics"]}
    assert topics["MHS"]["status"] == "dm" and topics["Compton"]["status"] == "c"
    # the plan de cours keeps the tags when it is saved from its own screen
    info = client.get("/api/plans-de-cours/203-SN3-RE").json()
    info.pop("topic_status", None)
    client.put("/api/plans-de-cours/203-SN3-RE", json=info)
    assert client.get("/api/courses/203-SN3-RE/topic-status").json()["statuses"]["MHS"] == "dm"

    s = client.post("/api/exams/suggest", json={"course": "203-SN3-RE", "exam_number": 1, "date": "2026-09-28"}).json()
    assert "MHS" in s["topics"] and "Doppler" not in s["topics"] and "Interference" not in s["topics"]
    used = {t for sec in s["exam_def"]["sections"] for sl in sec["slots"] for t in (sl.get("topics") or [sl.get("topic")])}
    assert "Doppler" not in used and "MHS" in used
    # an exam without a saved structure starts from the same proposal
    d = client.get("/api/exams/203-SN3-RE/2", params={"date": "2026-10-30"}).json()
    used2 = {t for sec in d["sections"] for sl in sec["slots"] for t in (sl.get("topics") or [sl.get("topic")])}
    assert not d["saved"] and "Interference" in used2 and "MHS" not in used2


def test_warnings(client, root):
    client.put("/api/courses/203-SN3-RE/topic-status", json={"statuses": {"MHS": "dm", "Interference": "dm", "Compton": "dm", "Doppler": "ne"}})
    # exam 1 of the session (saved structure: MHS and Doppler in development questions) was exported
    (root / "usage.json").write_text(json.dumps({
        "203-SN3-RE/MHS/q1": [{"date": "2026-09-28", "exam": "Examen_1_A26", "course": "203-SN3-RE"}],
        "203-SN3-RE/Compton/q2": [{"date": "2026-02-01", "exam": "Examen_1_H26", "course": "203-SN3-RE"}],
    }), encoding="utf-8")
    c = client.post("/api/exams/topic-check", json={"course": "203-SN3-RE", "exam_number": 2, "date": "2026-10-30",
                                                    "exam_def": {"sections": [{"title": "D", "type": "developpement", "slots": [{"topic": "Doppler", "count": 1, "points": 20}]}]}}).json()
    assert c["evaluated"] == {"MHS": ["Examen 1"]}
    remaining = {r["topic"]: r for r in c["dm_remaining"]}
    assert {"Interference", "Compton"} <= set(remaining) and "MHS" not in remaining  # Compton: another session only
    assert remaining["Interference"]["taught"] and not remaining["Compton"]["in_plan"]
    assert c["ne_selected"] == ["Doppler"]
    # the topics of the drawn questions count once the exam is generated
    c2 = client.post("/api/exams/topic-check", json={"course": "203-SN3-RE", "exam_number": 2, "date": "2026-10-30",
                                                     "placed_topics": ["Interference"]}).json()
    left = {r["topic"] for r in c2["dm_remaining"]}
    assert "Compton" in left and "Interference" not in left


def test_plan_warns_about_a_question_not_taught(client):
    client.put("/api/courses/203-SN3-RE/topic-status", json={"statuses": {"Doppler": "ne"}})
    p = client.post("/api/exams/plan", json={"course": "203-SN3-RE", "exam_number": 1, "date": "2026-09-28",
                                             "professors": ["A"], "n_versions": 1,
                                             "exam_def": {"course": "203-SN3-RE", "number": 1, "sections": [
                                                 {"title": "D", "type": "developpement", "slots": [{"topic": "Doppler", "count": 1, "points": 20}]}]}}).json()
    assert any("non enseigné (NE)" in w for w in p["warnings"]), p["warnings"]


def test_builtin_devis_tags(root):
    L = Library(root)
    sn1 = TS.statuses(L, "203-SN1-RE")
    assert sn1["Centre_masse"] == "dm" and sn1["Mouvement_relatif"] == "c"
    assert TS.statuses(L, "203-SN2-RE")["Loi_Gauss"] == "c"
    sn3 = TS.statuses(L, "203-SN3-RE")
    assert sn3["Forcage_radiatif"] == "dm" and sn3["Doppler"] == "c"
    assert TS.statuses(L, "MAN-SEC4") == {}
    # changing one tag keeps the built-in others
    TS.set_statuses(L, "203-SN3-RE", {"Doppler": "dm"})
    sn3 = TS.statuses(L, "203-SN3-RE")
    assert sn3["Doppler"] == "dm" and sn3["MHS"] == "dm" and sn3["Compton"] == "c"
