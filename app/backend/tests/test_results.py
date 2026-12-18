"""Résultats et statistiques: result sets, pasted marks, corrections that feed them, and the dashboard numbers."""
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
def exported(root):
    L = Library(root).ensure()
    req = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2026-10-15", "n_versions": 2,
                                 "mode": "same", "seed": 7, "professors": ["Jo Méloche", "Marie Roy"]})
    plan = plan_exam(L, req)
    folder = L.exports_dir / C / "Examen_1_A26"
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json.dumps(plan.to_dict(L), default=str), encoding="utf-8")
    return L, plan


@pytest.fixture()
def client(root, monkeypatch):
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.delenv(CR.ENV_URL, raising=False)
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def _paste(cols, rows):
    return "\n".join(["\t".join(["Étudiant", "Groupe", "Version", *[c["short"] for c in cols]])]
                     + ["\t".join(map(str, r)) for r in rows])


def test_session_order_and_describe():
    assert sorted(["A26", "H26", "A25", "E26"], key=RS.session_key) == ["A25", "H26", "E26", "A26"]
    d = RS.describe([50, 60, 70, 80])
    assert d["n"] == 4 and d["mean"] == 65 and d["pass_rate"] == 75
    assert RS.cronbach_alpha([[1, 1], [2, 2], [3, 3], [4, 4], [5, 5]]) == 1.0


def test_exam_set_paste_and_stats(client, exported):
    r = client.post("/api/resultats/sets", json={"kind": "exam", "course": C, "folder": "Examen_1_A26"})
    assert r.status_code == 200, r.text
    rs = r.json()
    assert rs["session"] == "A26" and rs["professors"] == ["Jo Méloche", "Marie Roy"]
    cols = rs["columns"]
    assert cols and set(rs["versions"]) == {"1", "2"}
    # the same exam again: the same set
    assert client.post("/api/resultats/sets", json={"kind": "exam", "course": C, "folder": "Examen_1_A26"}).json()["id"] == rs["id"]

    full = [c["points"] for c in cols]
    half = [c["points"] / 2 for c in cols]
    rows = [[f"Étudiant {i}", "1" if i < 4 else "2", 1 + i % 2, *(full if i % 3 else half)] for i in range(8)]
    rows.append(["Paul Absent", "2", "1", *[""] * len(cols)])
    r = client.post(f"/api/resultats/sets/{rs['id']}/import", json={"text": _paste(cols, rows) + "\n"})
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 9 and r.json()["n_graded"] == 8

    # too many points is refused with the student's name
    bad = _paste(cols, [["Trop fort", "1", "1", cols[0]["points"] + 5, *[""] * (len(cols) - 1)]])
    r = client.post(f"/api/resultats/sets/{rs['id']}/import", json={"text": bad})
    assert r.status_code == 422 and "Trop fort" in r.json()["detail"]

    # groups taught by different teachers
    client.put(f"/api/resultats/sets/{rs['id']}", json={"groups": [{"code": "1", "teacher": "Jo Méloche"},
                                                                    {"code": "2", "teacher": "Marie Roy"}]})
    s = client.get("/api/resultats/stats").json()
    assert s["summary"]["n"] == 8 and s["summary"]["n_sets"] == 1
    assert {t["key"] for t in s["by_teacher"]} == {"Jo Méloche", "Marie Roy"}
    assert {g["label"] for g in s["by_group"]} == {"Gr. 1", "Gr. 2"}
    assert sum(h["n"] for h in s["histogram"]) == 8 and s["histogram"][9]["n"] == 5
    ev = s["evaluations"][0]
    assert [v["version"] for v in ev["versions"]] == [1, 2] and ev["alpha"] is not None
    assert s["questions"] and all(q["n"] == 8 for q in s["questions"])
    assert s["questions"][0]["discrimination"] == pytest.approx(1.0)
    assert s["topics"] and s["trends"][0]["course"] == C
    assert sorted(e["name"] for e in s["at_risk"]) == ["Étudiant 0", "Étudiant 3", "Étudiant 6"]   # 50 %
    s1 = client.get("/api/resultats/stats", params={"teacher": "Marie Roy"}).json()
    assert s1["summary"]["n"] == 4 and s1["options"]["teachers"] == ["Jo Méloche", "Marie Roy"]

    csv = client.get(f"/api/resultats/sets/{rs['id']}/notes.csv")
    assert csv.status_code == 200 and "Étudiant 1" in csv.text and cols[0]["short"] in csv.text
    assert client.delete(f"/api/resultats/sets/{rs['id']}").json()["deleted"]


def test_students_under_the_pass_mark(client, exported):
    rs = client.post("/api/resultats/sets", json={"kind": "exam", "course": C, "folder": "Examen_1_A26"}).json()
    r = client.post(f"/api/resultats/sets/{rs['id']}/import",
                    json={"text": "Nom;Version;Total\nLéa Tremblay;1;10\nMax Côté;2;" + str(int(RS.version_max(rs, 2)))})
    assert r.status_code == 200, r.text
    s = client.get("/api/resultats/stats").json()
    assert [e["name"] for e in s["at_risk"]] == ["Léa Tremblay"]
    assert s["questions"] == []   # totals only: nothing per question


def test_whole_question_scores(exported):
    L, plan = exported
    store = RS.Store(L.root)
    rec = json.loads((L.exports_dir / C / "Examen_1_A26" / "record.json").read_text(encoding="utf-8"))
    rs = RS.new_exam_set(store, L, course=C, folder="Examen_1_A26", record=rec, makeup=False, session="A26")
    multi = next(q for q in rs["versions"]["1"] if len(q["parts"]) > 1)
    q_max = sum(p["points"] for p in multi["parts"])
    rows, _ = RS.parse_table(rs, f"Étudiant\tVersion\tQ{multi['number']}\nA\t1\t{q_max}".replace(".", ","))
    RS.merge_rows(rs, rows)
    res = RS.row_result(rs, rs["students"][0])
    assert res["total"] == pytest.approx(q_max)


def test_confirmed_corrections_feed_the_results(client, exported):
    L, plan = exported
    key = CR.exam_key(L, plan.to_dict(L))
    cstore = CR.Store(L.root)
    job = CR.new_job(cstore, kind="exam", title="t", course=C, folder="Examen_1_A26",
                     files=[("lea_tremblay.png", b"x"), ("max_cote.png", b"y")])
    reads = [{"question": q.number, "part": p.key, "value": str(p.value), "unit": p.unit, "choice": q.answer,
              "confidence": 1} for q in key[1] for p in q.parts]
    for c in job["copies"]:
        c.update(status="done", version=1, reads=reads,
                 result=CR.grade_exam(key[1], reads, {}, 2, 0.7))
    job["copies"][0].update(confirmed=True, confirmed_at="2026-10-20T10:00:00")
    cstore.save(job)

    sets = client.get("/api/resultats/sets").json()
    assert len(sets) == 1 and sets[0]["n_students"] == 1 and sets[0]["n_from_correction"] == 1
    rs = client.get(f"/api/resultats/sets/{sets[0]['id']}").json()
    row = rs["students"][0]
    assert row["name"] == "Lea Tremblay" and row["version"] == 1
    # the teacher sets the group; a new confirmation keeps it
    row["group"] = "3"
    client.put(f"/api/resultats/sets/{rs['id']}", json={"students": rs["students"]})
    cstore.update(job["id"], lambda j: j["copies"][0].update(confirmed_at="2026-10-21T10:00:00"))
    rs = client.get(f"/api/resultats/sets/{rs['id']}").json()
    assert rs["students"][0]["group"] == "3"
    # unconfirmed in the correction: out of the results; the correction deleted: the marks stay
    cstore.update(job["id"], lambda j: j["copies"][1].update(confirmed=True, confirmed_at="2026-10-21T11:00:00"))
    assert client.get("/api/resultats/sets").json()[0]["n_students"] == 2
    cstore.update(job["id"], lambda j: j["copies"][1].update(confirmed=False))
    assert client.get("/api/resultats/sets").json()[0]["n_students"] == 1
    cstore.delete(job["id"])
    assert client.get("/api/resultats/sets").json()[0]["n_students"] == 1
    assert not (L.root / ".resultats").joinpath("x").exists()


def test_lab_criteria_stats():
    rs = {"id": "a" * 12, "kind": "lab", "course": C, "lab": f"{C}/pendule", "session": "H27", "title": "Labo · H27",
          "professors": ["Jo"], "groups": [], "criteria": [{"index": 1, "criterion": "Tableau", "points": 4},
                                                          {"index": 2, "criterion": "Analyse", "points": 6}]}
    rows, ignored = RS.parse_table(rs, "Étudiant;Tableau;C2;Commentaire;Bizarre\nA;4;3;bien;x\nB;2;6;;\nC;;;;")
    assert ignored == ["Bizarre"]
    RS.merge_rows(rs, rows)
    s = RS.compute([rs])
    assert s["summary"]["n"] == 2 and s["by_kind"][0]["label"] == "Laboratoires"
    assert [c["criterion"] for c in s["criteria"]] == ["Tableau", "Analyse"]
    assert s["by_teacher"][0]["key"] == "Jo"


def test_a_team_copy_gives_each_member_its_points(client, exported):
    L, plan = exported
    key = CR.exam_key(L, plan.to_dict(L))
    cstore = CR.Store(L.root)
    job = CR.new_job(cstore, kind="exam", title="t", course=C, folder="Examen_1_A26", files=[("equipe3.png", b"x")])
    reads = [{"question": q.number, "part": p.key, "value": str(p.value), "unit": p.unit, "choice": q.answer,
              "confidence": 1} for q in key[1] for p in q.parts]
    job["copies"][0].update(status="done", version=1, reads=reads, result=CR.grade_exam(key[1], reads, {}, 2, 0.7),
                            members=["Marie Tremblay", "Jean Roy", "Léa Côté"], confirmed=True,
                            confirmed_at="2026-10-20T10:00:00")
    cstore.save(job)
    rs = client.get(f"/api/resultats/sets/{client.get('/api/resultats/sets').json()[0]['id']}").json()
    assert sorted(s["name"] for s in rs["students"]) == ["Jean Roy", "Léa Côté", "Marie Tremblay"]
    assert len({json.dumps(s["scores"], sort_keys=True) for s in rs["students"]}) == 1
    csv = CR.grades_csv(cstore.load(job["id"]))
    assert csv.count("Marie Tremblay ; Jean Roy ; Léa Côté") == 3 and "Équipe" in csv
    # a member leaves the team: one row less at the next confirmation
    cstore.update(job["id"], lambda j: j["copies"][0].update(members=["Marie Tremblay", "Jean Roy"],
                                                            confirmed_at="2026-10-21T10:00:00"))
    rs = client.get(f"/api/resultats/sets/{rs['id']}").json()
    assert sorted(s["name"] for s in rs["students"]) == ["Jean Roy", "Marie Tremblay"]
