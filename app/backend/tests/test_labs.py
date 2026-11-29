"""The lab bank: storage, the printed header and « travail à remettre » box, links from the échéancier, sharing."""
import datetime as dt
import os
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import labs as LB
from examgen import planner as PL

D = dt.date
LAB_ID = "203-SN3-RE/transferts_chaleur"
HAS_TEX = shutil.which("pdflatex") is not None


def make_lab(**meta):
    base = {"title": "Pendule simple", "number": 3,
            "remettre": {"variants": [{"name": "Rapport complet", "text": "Remettez le rapport le <<date_remise>>."},
                                      {"name": "Questions", "text": "Labo <<numero>> : questions c) et d)."}]}}
    return LB.Lab.from_dict("203-SN3-RE", "pendule", {**base, **meta}, r"\labsection{Buts} Mesurer $g$.")


def test_seed_lab_loads(tmp_path):
    root = copy_library(tmp_path / "lib")
    lab = LB.LabStore(root).get_id(LAB_ID)
    assert lab.title == "Transferts de chaleur" and lab.number == 8
    assert lab.box_title == "Rapport à remettre"
    assert [v.name for v in lab.variants] == ["Fichier Excel", "Rapport complet", "Analyse seulement"]
    assert lab.variant("").name == "Fichier Excel" and lab.variant(LB.NO_BOX) is None
    assert lab.problems() == []


def test_round_trip_and_validation(tmp_path):
    st = LB.LabStore(tmp_path)
    lab = make_lab(tags=["pendule"], custom_key=1)
    st.save(lab)
    back = st.get("203-SN3-RE", "pendule")
    assert back.meta_dict() == lab.meta_dict() and back.body.strip() == lab.body.strip()
    assert back.extra == {"custom_key": 1}              # unknown keys survive
    with pytest.raises(LB.LabError):
        LB.Lab.from_dict("203-SN3-RE", "a b", {"title": "x"})
    with pytest.raises(LB.LabError):
        make_lab(remettre={"variants": [{"name": "aucun", "text": "x"}]})
    with pytest.raises(LB.LabError):
        make_lab(remettre={"default": "nope", "variants": [{"name": "A", "text": "x"}]})
    with pytest.raises(LB.LabError):
        make_lab(number="huit")
    assert "Le texte ne doit pas contenir \\documentclass" in " ".join(
        LB.Lab.from_dict("c", "n", {"title": "t"}, r"\documentclass{article}").problems())
    assert st.delete("203-SN3-RE", "pendule") and not st.ids()


def test_header_and_box():
    lab = make_lab()
    cfg = {"courses": {"203-SN3-RE": {"full_title": "Ondes et physique moderne", "print_code": "203-SN3-RE"}}}
    tpl = (LB.Path(LB.__file__).parent / "templates" / "lab.tex").read_text(encoding="utf-8")
    tex = LB.render_tex(tpl, lab, LB.LabContext(session="A26", number=4, due_date=D(2026, 9, 17)), cfg)
    assert r"\small Ondes et physique moderne (203-SN3-RE)\hfill A26" in tex
    assert "Laboratoire 4 : Pendule simple" in tex
    assert "Remettez le rapport le jeudi 17 septembre." in tex and "fcolorbox" in tex
    # another variant, no box, a custom box, an unknown due date
    assert "Labo 4 : questions" in LB.render_tex(tpl, lab, LB.LabContext(number=4, variant="Questions"), cfg)
    assert "fcolorbox" not in LB.render_tex(tpl, lab, LB.LabContext(variant=LB.NO_BOX), cfg)
    assert "Juste le graphique." in LB.render_tex(tpl, lab, LB.LabContext(box_text="Juste le graphique."), cfg)
    assert r"\rule{3.5cm}" in LB.render_tex(tpl, lab, LB.LabContext(), cfg)
    # the box goes where \TravailARemettre is, else at the end
    lab2 = LB.Lab.from_dict("203-SN3-RE", "p2", {"title": "T", "remettre": [{"name": "A", "text": "BOX"}]},
                            "Avant\n\\TravailARemettre\nAprès")
    t2 = LB.render_tex(tpl, lab2, LB.LabContext(), cfg)
    assert t2.index("BOX") < t2.index("Après")


def _plan(sessions):
    cal = PL.Calendar.from_dict("A26", {"start": "2026-08-20", "end": "2026-12-11",
                                        "days_off": [{"date": "2026-09-07", "label": "Fête du travail"}]})
    p = PL.CoursePlan.from_dict("203-SN3-RE", "g2", {
        "calendar": "A26",
        "meetings": [{"day": "lundi", "kind": "labo", "hours": 3}, {"day": "vendredi", "kind": "theorie", "hours": 2}],
        "sessions": sessions})
    return cal, p


def test_lab_number_and_due_date_from_the_plan():
    cal, p = _plan([
        {"kind": "labo", "lab": "203-SN3-RE/pendule", "activity": "Laboratoire 1 : pendule (partie 1)"},
        {"kind": "theorie"},
        {"kind": "labo", "lab": "203-SN3-RE/pendule", "activity": "Laboratoire 1 : pendule (partie 2)"},
        {"kind": "labo", "lab": "203-SN3-RE/autre", "remettre": "aucun"},
        {"kind": "labo", "lab": "203-SN3-RE/dernier", "remettre_date": "2026-12-04"},
    ])
    sch = PL.build_schedule(cal, p)
    uses = PL.lab_uses(p, sch)
    pend = uses["203-SN3-RE/pendule"]
    # labs on Mondays 24 Aug, 31 Aug, (7 Sept off) 14 Sept, 21 Sept; a two-part lab is due at the period after part 2
    assert pend.number == 1 and pend.lab_date == D(2026, 8, 24) and pend.due_date == D(2026, 9, 14)
    assert uses["203-SN3-RE/autre"].number == 2                   # no « Laboratoire N » text: order of the labs
    assert uses["203-SN3-RE/dernier"].due_date == D(2026, 12, 4)   # explicit date wins
    lab = make_lab()
    payload = PL.schedule_payload(cal, p, "A26", labs={"203-SN3-RE/pendule": lab})
    due_row = next(r for r in payload["rows"] if r["date"] == "2026-09-14")
    assert due_row["due_labs"] == ["Labo 1 : rapport complet"]
    assert not any(r["due_labs"] for r in payload["rows"] if r["date"] != "2026-09-14")
    assert any("introuvable" in w for w in payload["warnings"])     # autre and dernier are not in the bank
    first = next(r for r in payload["rows"] if r["kind"] == "labo")
    assert first["date"] == "2026-08-24" and first["lab"] == "203-SN3-RE/pendule" and first["lab_number"] == 1
    # a linked lab without activity text gets « Laboratoire N : title »
    cal, p = _plan([{"kind": "labo", "lab": "203-SN3-RE/pendule", "lab_number": 5}])
    row = next(r for r in PL.schedule_payload(cal, p, "A26", labs={"203-SN3-RE/pendule": lab})["rows"] if r["lab"])
    assert row["activity"] == "Laboratoire 5 : Pendule simple"
    # saved back with its lab keys
    assert p.to_dict()["sessions"][0] == {"kind": "labo", "lab": "203-SN3-RE/pendule", "lab_number": 5}
    with pytest.raises(PL.PlanError):
        PL.Session.from_dict({"kind": "labo", "lab": "../../etc"})


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_api_crud(client):
    items = client.get("/api/labs").json()["items"]
    assert any(x["id"] == LAB_ID for x in items)
    lab = client.get(f"/api/labs/{LAB_ID}").json()
    assert lab["title"] == "Transferts de chaleur" and "\\labsection{Buts}" in lab["body"]
    new = {"course": "203-SN3-RE", "name": "copie", "meta": {**lab["meta"], "title": "Copie"}, "body": lab["body"]}
    assert client.put("/api/labs", json=new).status_code == 200
    assert client.put("/api/labs", json=new).status_code == 409                       # no silent overwrite
    renamed = client.put("/api/labs", json={**new, "name": "copie2", "original_id": "203-SN3-RE/copie"})
    assert renamed.status_code == 200 and renamed.json()["id"] == "203-SN3-RE/copie2"
    assert client.get("/api/labs/203-SN3-RE/copie").status_code == 404
    assert client.put("/api/labs", json={**new, "name": "bad name"}).status_code == 422
    assert client.delete("/api/labs/203-SN3-RE/copie2").status_code == 200
    assert client.get("/api/labs/..%2F..%2Fx/y").status_code in (404, 422)


def test_schedule_api_shows_lab_due(client):
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    i = next(k for k, s in enumerate(p["sessions"]) if s.get("activity", "").startswith("Laboratoire 8"))
    p["sessions"][i]["lab"] = LAB_ID
    sch = client.post("/api/plans/schedule", json={"plan": p}).json()
    use = sch["labs"][LAB_ID]
    assert use["number"] == 8 and use["due_date"] > use["lab_date"]
    assert any("Labo 8 : fichier Excel" in r["due_labs"] for r in sch["rows"])


@pytest.mark.skipif(not HAS_TEX, reason="LaTeX absent")
def test_preview_and_plan_pdfs(client):
    lab = client.get(f"/api/labs/{LAB_ID}").json()
    r = client.post("/api/labs/preview", json={"course": "203-SN3-RE", "name": "transferts_chaleur", "meta": lab["meta"],
                                               "body": lab["body"], "options": {"session": "A26", "due_date": "2026-12-03"}})
    assert r.status_code == 200 and r.json()["pdf"], r.text
    assert client.get(f"/api/previews/{r.json()['pdf']}.pdf").content[:4] == b"%PDF"
    bad = client.post("/api/labs/preview", json={"course": "203-SN3-RE", "name": "x", "meta": {"title": "x"},
                                                 "body": r"\undefinedcommand"}).json()
    assert bad["pdf"] is None and any("LaTeX" in p for p in bad["problems"])
    p = client.get("/api/plans/203-SN3-RE/A26-g2").json()
    i = next(k for k, s in enumerate(p["sessions"]) if s.get("activity", "").startswith("Laboratoire 8"))
    p["sessions"][i].update({"lab": LAB_ID, "remettre": "Rapport complet"})
    one = client.post("/api/plans/lab-pdf", json={"plan": p, "lab": LAB_ID})
    assert one.status_code == 200, one.text
    assert one.json()["name"].startswith("203-SN3-RE_Lab8_Transferts_de_chaleur_A26")
    z = client.post("/api/plans/labs.zip", json={"plan": p})
    assert z.status_code == 200 and z.content[:2] == b"PK"
    assert client.post("/api/plans/pdf", json={"plan": p}).status_code == 200
