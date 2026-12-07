"""Gabarits LaTeX per document type: what documents use, saving, resetting, preview."""
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import doc_templates as DT


@pytest.fixture()
def root(tmp_path):
    return copy_library(tmp_path / "lib")


@pytest.fixture()
def client(root, monkeypatch):
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_every_document_type_is_listed(client):
    types = client.get("/api/gabarits").json()
    assert [t["key"] for t in types] == ["examen", "devoir", "exercices", "laboratoire"]
    files = {f["name"]: f for t in types for f in t["files"]}
    assert set(files) == {"preamble.tex", "cover.tex", "devoir_preamble.tex", "devoir_heading.tex",
                          "exercices_preamble.tex", "exercices_heading.tex", "lab.tex"}
    assert not any(f["customized"] for f in files.values())
    assert files["devoir_preamble.tex"]["content"] == files["preamble.tex"]["content"]
    assert "<<heading>>" in files["exercices_heading.tex"]["content"]


def test_homework_preamble_follows_exam_until_changed(client, root):
    tdir = root / "templates"
    pre = client.get("/api/gabarits").json()[0]["files"][0]["content"]
    client.put("/api/gabarits/preamble.tex", json={"content": pre + "\n% examen perso\n"})
    assert "% examen perso" in DT.resolve(tdir, "devoir_preamble.tex")
    client.put("/api/gabarits/devoir_preamble.tex", json={"content": pre + "\n% devoir perso\n"})
    assert "% devoir perso" in DT.resolve(tdir, "devoir_preamble.tex")
    assert "% devoir perso" not in DT.resolve(tdir, "exercices_preamble.tex")
    # reset: follows the exam's again
    types = client.delete("/api/gabarits/devoir_preamble.tex").json()
    f = next(f for t in types for f in t["files"] if f["name"] == "devoir_preamble.tex")
    assert not f["customized"] and "% examen perso" in f["content"]


def test_saving_the_default_keeps_no_copy(client, root):
    text = DT.builtin_text("cover.tex")
    client.put("/api/gabarits/cover.tex", json={"content": text})
    assert not (root / "templates" / "cover.tex").exists()


def test_bad_gabarits_are_refused(client):
    assert client.put("/api/gabarits/preamble.tex", json={"content": "\\usepackage{x}"}).status_code == 422
    assert client.put("/api/gabarits/cover.tex", json={"content": "\\documentclass{article}"}).status_code == 422
    assert client.put("/api/gabarits/lab.tex", json={"content": "\\documentclass{article}\\begin{document}\\end{document}"}).status_code == 422
    assert client.put("/api/gabarits/../config.yaml", json={"content": "x"}).status_code in (404, 422)
    assert client.put("/api/gabarits/autre.tex", json={"content": "x"}).status_code == 422


def test_custom_heading_reaches_the_homework(root):
    from examgen.generate import ExamRequest, build_document, plan_exam
    from examgen.library import Library
    L = Library(root)
    DT.save(L.templates_dir, "devoir_heading.tex", "\\section*{MON EN-TÊTE <<heading>> <<when>>}\n")
    req = ExamRequest.from_dict({"course": "203-SN3-RE", "exam_number": 1, "date": "2026-10-05", "material": "devoir"})
    plan = plan_exam(L, req)
    tex, _ = build_document(L, plan, plan.versions[0], with_solutions=False)
    assert "MON EN-TÊTE Devoir 1 À remettre le" in tex
    req = ExamRequest.from_dict({"course": "203-SN3-RE", "exam_number": 1, "date": "2026-10-05", "material": "exercices"})
    plan = plan_exam(L, req)
    tex, _ = build_document(L, plan, plan.versions[0], with_solutions=True)
    assert "MON EN-TÊTE" not in tex and "Solutionnaire" in tex


@pytest.mark.parametrize("kind", ["examen", "devoir", "exercices", "laboratoire"])
def test_preview_compiles(client, kind):
    if not client.get("/api/health").json().get("latex"):
        pytest.skip("LaTeX absent")
    r = client.post("/api/gabarits/apercu", json={"type": kind, "drafts": {}})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/previews/{r.json()['pdf']}.pdf").status_code == 200


def test_preview_reports_latex_errors(client):
    if not client.get("/api/health").json().get("latex"):
        pytest.skip("LaTeX absent")
    r = client.post("/api/gabarits/apercu", json={"type": "examen", "drafts": {"cover.tex": "\\commandeinconnue"}})
    assert r.status_code == 422 and r.json()["log"]
