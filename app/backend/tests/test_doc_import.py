"""Importing a teacher's documents with an AI: text extraction, the prompt, and the YAML answer read into drafts."""
import io
import os
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import doc_import as DI

REPLY = r'''Voici la conversion :
```yaml
questions:
  - title: Pendule sur la Lune
    topic: MHS
    type: developpement
    points: 20
    time_min: 15
    body: |
      Un pendule de \qty{\v{L}}{m} oscille sur la Lune. Trouvez sa période.
    variables:
      L: {min: 0.5, max: 2.0, step: 0.1, unit: m, label: Longueur}
    solution: |
      $T = 2\pi\sqrt{L/g}$
  - title: Ce que transporte une onde
    topic: Onde_progressive
    type: conceptuel
    body: |
      Que transporte une onde ?
    choices: [De l'eau, De l'énergie]
    answer: b
```
'''


def _docx(paragraphs):
    xml = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           "<w:body>" + "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs) + "</w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_docx_text_and_prompt():
    t = DI.extract_text("devoir.docx", _docx(["Question 1", "Un bloc de 2 kg…"]))
    assert "Question 1" in t and "2 kg" in t
    p = DI.build_prompt("questions", course="203-SN3-RE", topics=["MHS"], text=t)
    assert "```yaml" in p and "MHS" in p and "Un bloc de 2 kg" in p
    assert "joint" in DI.build_prompt("labo")
    with pytest.raises(DI.ImportError_):
        DI.extract_text("x.xls", b"")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_paste_answer_then_save_questions(client):
    r = client.post("/api/import/parse", json={"kind": "questions", "course": "203-SN3-RE", "reply": REPLY})
    assert r.status_code == 200, r.text
    qs = r.json()["questions"]
    assert [q["type"] for q in qs] == ["developpement", "conceptuel"]
    assert not any(q.get("error") for q in qs), qs
    assert qs[1]["payload"]["meta"]["answer"] == "B" and r"\choices" in qs[1]["payload"]["body"]
    r = client.post("/api/import/save", json={"kind": "questions", "course": "203-SN3-RE", "reply": REPLY, "keep": [1]})
    assert r.status_code == 200, r.text
    qid = r.json()["saved"][0]
    q = client.get(f"/api/questions/{qid}").json()
    assert q["needs_review"] and "importée" in q["tags"]
    mine = client.get("/api/questions", params={"course": "203-SN3-RE", "origin": "mine"}).json()["items"]
    assert [x["id"] for x in mine] == [qid]


def test_import_lab_plan_and_outline(client):
    lab = "lab:\n  title: Pendule simple\n  duration_h: 2\n  body: |\n    \\section*{But}\n    Mesurer g.\n"
    r = client.post("/api/import/save", json={"kind": "labo", "course": "203-SN3-RE", "reply": lab})
    assert r.status_code == 200, r.text
    labs = client.get("/api/labs", params={"course": "203-SN3-RE"}).json()
    assert any(l.get("title") == "Pendule simple" and l.get("duration_h") == 2 for l in (labs.get("items", labs) if isinstance(labs, dict) else labs))
    plan = ("echeancier:\n  meetings:\n    - {day: lundi, kind: labo, hours: 2}\n  sessions:\n"
            "    - {kind: theorie, topics: [Intro]}\n    - {kind: labo, activity: 'Laboratoire 1'}\n")
    r = client.post("/api/import/save", json={"kind": "echeancier", "course": "203-SN3-RE", "reply": plan,
                                              "name": "H27-imp", "calendar": "A26"})
    assert r.status_code == 200, r.text
    outline = "plan_de_cours:\n  ponderation: 3-2-3\n  evaluations:\n    - {label: Examen 1, weight: 20}\n"
    r = client.post("/api/import/save", json={"kind": "plan_de_cours", "course": "203-SN3-RE", "reply": outline})
    assert r.status_code == 200, r.text
    bad = client.post("/api/import/parse", json={"kind": "questions", "course": "203-SN3-RE", "reply": "pas du yaml: ["})
    assert bad.status_code == 422
    assert client.get("/api/import/info").json()["local_ai"] is False
    assert client.post("/api/import/local", data={"kind": "questions", "text": "x"}).status_code == 409
