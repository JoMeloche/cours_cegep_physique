"""Word versions (.docx) of the documents the app prints."""
import io
import os
import re
import time
import xml.etree.ElementTree as ET
import zipfile

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import docx_export as DX

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"


def page(body: str, preamble: str = "") -> str:
    return "\\documentclass[12pt]{article}\n\\usepackage{siunitx}\n" + preamble + "\\begin{document}\n" + body + "\n\\end{document}\n"


def document(data: bytes) -> ET.Element:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        assert z.testzip() is None
        for n in z.namelist():
            if n.endswith((".xml", ".rels")):
                ET.fromstring(z.read(n))   # every part is well formed
        return ET.fromstring(z.read("word/document.xml"))


def text(el: ET.Element) -> str:
    out = "".join(t.text or "" for t in el.iter() if t.tag in (W + "t", M + "t"))
    return re.sub(r"[\u200b\u2060]", "", re.sub(r"[\u00a0\u2009\u202f]", " ", out))


def convert(body: str, preamble: str = "") -> ET.Element:
    data, warnings = DX.convert(page(body, preamble))
    assert warnings == []
    return document(data)


def test_text_and_formatting():
    d = convert(r"Un \textbf{bloc} \emph{glisse} à 50~\% de l'\'etat.% un commentaire")
    assert "Un bloc glisse à 50 % de l'état." in text(d).replace("’", "'")
    bold = [r for r in d.iter(W + "r") if r.find(f"{W}rPr/{W}b") is not None]
    assert "bloc" in "".join(text(r) for r in bold)


def test_equations_are_native_word_equations():
    d = convert(r"Soit $\frac{a}{b}=\sqrt{x^2+y_1}$ et \[\vec{F}=m\vec{a}\]")
    assert len(list(d.iter(M + "f"))) == 1 and len(list(d.iter(M + "rad"))) == 1
    assert len(list(d.iter(M + "sSup"))) == 1 and len(list(d.iter(M + "sSub"))) == 1
    assert len(list(d.iter(M + "oMathPara"))) == 1
    assert not any("\\" in (t.text or "") for t in d.iter(M + "t"))


def test_numbers_and_units():
    pre = "\\sisetup{output-decimal-marker={,}}\n"
    t = text(convert(r"\qty{2.50}{m/s^2} et \num{1.5e-3} et $v=\qty{3.0}{\metre\per\second}$", pre))
    assert "2,50 m/s" in t and "1,5" in t and "10" in t and "3,0" in t


def test_macros_of_the_preamble():
    d = convert(r"\force{12} \ifnum 2>1 oui\else non\fi", "\\newcommand{\\force}[1]{Une force de #1 N.}\n")
    assert "Une force de 12 N. oui" in text(d) and "non" not in text(d)


def test_lists_and_tables():
    d = convert(r"""\begin{enumerate}\item Un\item Deux\end{enumerate}
\begin{tabular}{|l|c|}\hline A & B\\\hline C & $x^2$\\\hline\end{tabular}""")
    assert len(list(d.iter(W + "numPr"))) == 2
    rows = list(next(d.iter(W + "tbl")).iter(W + "tr"))
    assert [[text(c) for c in r.iter(W + "tc")] for r in rows] == [["A", "B"], ["C", "x2"]]


def test_a_list_of_numbers_is_not_a_decimal():
    assert "1, 3, 5" in text(convert(r"$m = 1, 3, 5$"))
    assert "0,16" in text(convert(r"$x = 0{,}16$"))


def test_drawings_become_pictures():
    tikz = r"\begin{tikzpicture}\draw (0,0) -- (2,1);\end{tikzpicture}"
    data, warnings = DX.convert(page("Voici " + tikz, "\\usepackage{tikz}\n"))
    assert warnings == []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        pics = [n for n in z.namelist() if n.startswith("word/media/")]
        assert len(pics) == 1 and z.read(pics[0]).startswith(b"\x89PNG")


# ------------------------------------------------------------------ HTTP
@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    copy_library(root)
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.setitem(os.environ, "EXAM_APP_HOME", str(root))
    from examgen.api import app
    return TestClient(app)


REQ = {"course": "203-SN3-RE", "exam_number": 1, "date": "2026-09-28", "professor": "Camille Tremblay",
       "duration_min": 120, "n_versions": 1, "seed": 5}


def test_word_versions_of_an_exam(client):
    ex = client.post("/api/exams/export", json=REQ).json()
    item = next(e for e in client.get("/api/exports").json() if e["name"] == ex["name"])
    assert item["word"] == item["files"]
    for f in ex["files"]:
        r = client.get(f["url"].replace(".pdf", ".docx"))
        assert r.status_code == 200 and r.headers["content-type"] == DX.MIME, r.text
        assert "X-Saved-Path" not in r.headers
        assert f["name"].replace(".pdf", ".docx") in r.headers["content-disposition"]
        assert len(text(document(r.content))) > 50
    base = f"/api/exports/{ex['course']}/{ex['name']}"
    assert client.get(f"{base}/absent.docx").status_code == 404
    z = client.get(f"{base}.zip", params={"which": "exams", "format": "docx"})
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert names == ["203-SN3-RE_Examen_1_A26_v1.docx"]
    # produced without its LaTeX sources: no Word version, the PDFs stay available
    from examgen.api import lib
    for t in lib().exports_dir.rglob("tex/*.tex"):
        t.unlink()
    assert client.get(f"{base}.zip", params={"format": "docx"}).status_code == 404
    assert client.get(f"{base}.zip").status_code == 200


def test_desktop_keeps_the_teachers_changes(client, monkeypatch):
    from examgen import api
    monkeypatch.setattr(api, "desktop_mode", lambda: True)
    ex = client.post("/api/exams/export", json=REQ).json()
    url = ex["files"][0]["url"].replace(".pdf", ".docx")
    folder = api.Path(ex["folder"])
    r = client.get(url)
    saved = folder / ex["files"][0]["name"].replace(".pdf", ".docx")
    assert api.quote(str(saved)) == r.headers["X-Saved-Path"] and saved.is_file()
    saved.write_bytes(b"modifie")   # edited in Word: opened again as it is
    assert client.get(url).content == b"modifie"
    later = time.time() + 60        # the exam is produced again: the edited one is kept aside
    os.utime(folder / "tex" / f"{saved.stem}.tex", (later, later))
    assert client.get(url).content.startswith(b"PK")
    assert [p.read_bytes() for p in folder.glob(f"{saved.stem}_*.docx")] == [b"modifie"]


def test_word_version_of_a_preview(client):
    q = client.get("/api/questions", params={"course": "203-SN3-RE"}).json()["items"][0]
    full = client.get(f"/api/questions/{q['id']}").json()
    pid = client.post("/api/questions/test", json={**full, "draws": 1}).json()["pdf"]
    r = client.get(f"/api/previews/{pid}.docx", params={"name": "Mon/aperçu.pdf"})
    assert r.status_code == 200, r.text
    assert "Mon_aper%C3%A7u.docx" in r.headers["content-disposition"]
    assert text(document(r.content))
    assert client.get(f"/api/previews/{'0' * 32}.docx").status_code == 404
    assert client.get("/api/previews/nope.docx").status_code == 404
