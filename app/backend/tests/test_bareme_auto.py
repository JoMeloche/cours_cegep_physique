"""Default barème for an exam made outside the app, and the details that text extraction misses (vector graphs in a
PDF, Word and Excel charts, handwriting over a typed copy, figures of a typed lab report)."""
import io
import math
import time
import zipfile

import pytest

from examgen import bareme_auto as BA, correction as CR, doc_import as DI, visuals as VS

reportlab = pytest.importorskip("reportlab")


def _exam_pdf(points: bool = True) -> bytes:
    """Two questions à développement (the first with a graph drawn in vectors) and two choix multiples."""
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=letter)
    c.setFont("Helvetica", 11)
    lines = ["Examen 1 - Ondes et oscillations          Total : /100", "",
             "Question 1 (20 pts) Un bloc oscille au bout d'un ressort, voir le graphique.",
             "a) Trouvez la periode. (8 pts)", "b) Trouvez la constante du ressort. (12 pts)"]
    if not points:
        lines = ["Examen 1 - Ondes et oscillations", "", "Question 1 Un bloc oscille au bout d'un ressort.",
                 "a) Trouvez la periode.", "b) Trouvez la constante du ressort."]
    y = 740
    for t in lines:
        c.drawString(72, y, t)
        y -= 16
    c.line(100, 450, 100, 620)
    c.line(100, 450, 450, 450)
    p = c.beginPath()
    p.moveTo(100, 535)
    for x in range(0, 351, 5):
        p.lineTo(100 + x, 535 + 70 * math.sin(x / 30))
    c.drawPath(p)
    c.drawString(455, 445, "t (s)")
    c.drawString(80, 625, "x (cm)")
    y = 400
    for t in ["Question 2 Une sirene s'approche a 30 m/s.", "a) Frequence entendue.", "",
              "Question 3 Quelle onde est longitudinale?", "A) lumiere", "B) son", "C) onde sur une corde", "",
              "Question 4 L'intensite double. Le niveau sonore :", "A) double", "B) augmente de 3 dB", "C) reste pareil",
              "D) diminue"]:
        c.drawString(72, y, t)
        y -= 16
    c.showPage()
    c.save()
    return b.getvalue()


# ------------------------------------------------------------------ vector graphs and Office charts
def test_vector_graph_of_a_pdf_is_found_and_imported():
    data = _exam_pdf()
    figs = VS.pdf_vector_figures(data)
    assert list(figs) == [0] and len(figs[0]) == 1
    from PIL import Image
    im = Image.open(io.BytesIO(figs[0][0]))
    assert im.width > 300 and im.height > 150         # the whole graph with its labels, not a sliver
    ex = DI.extract("examen.pdf", data)
    assert "[Image 1]" in ex.text and len(ex.images) == 1


def test_table_borders_are_not_a_figure():
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=letter)
    for k in range(5):
        c.line(72, 600 - k * 20, 400, 600 - k * 20)
        c.line(72 + k * 80, 600, 72 + k * 80, 520)
    c.drawString(72, 700, "Un tableau de valeurs, sans graphique, avec assez de texte pour etre lu." * 2)
    c.showPage()
    c.save()
    assert VS.pdf_vector_figures(b.getvalue()) == {}


CHART = b"""<?xml version="1.0" encoding="UTF-8"?>
<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><c:chart>
 <c:title><c:tx><c:rich><a:p><a:r><a:t>Periode en fonction de la longueur</a:t></a:r></a:p></c:rich></c:tx></c:title>
 <c:plotArea><c:scatterChart><c:ser><c:tx><c:v>Mesures</c:v></c:tx>
  <c:trendline><c:trendlineType val="linear"/><c:dispEq val="1"/></c:trendline>
  <c:xVal><c:numRef><c:numCache><c:pt idx="0"><c:v>0.5</c:v></c:pt><c:pt idx="1"><c:v>1</c:v></c:pt></c:numCache></c:numRef></c:xVal>
  <c:yVal><c:numRef><c:numCache><c:pt idx="0"><c:v>1.42</c:v></c:pt><c:pt idx="1"><c:v>2.01</c:v></c:pt></c:numCache></c:numRef></c:yVal>
 </c:ser></c:scatterChart>
 <c:valAx><c:axPos val="b"/><c:title><c:tx><c:rich><a:p><a:r><a:t>L (m)</a:t></a:r></a:p></c:rich></c:tx></c:title></c:valAx>
 <c:valAx><c:axPos val="l"/><c:title><c:tx><c:rich><a:p><a:r><a:t>T (s)</a:t></a:r></a:p></c:rich></c:tx></c:title></c:valAx>
 </c:plotArea></c:chart></c:chartSpace>"""


def test_chart_text_gives_the_plotted_data():
    t = VS.chart_text(CHART)
    assert "nuage de points" in t and "Periode en fonction de la longueur" in t
    assert "axe horizontal : L (m)" in t and "axe vertical : T (s)" in t
    assert "(0.5 ; 1.42)" in t and "(1 ; 2.01)" in t
    assert "tendance linéaire" in t and "équation affichée" in t


def test_excel_charts_are_read(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["L", "T"])
    p = tmp_path / "data.xlsx"
    wb.save(p)
    with zipfile.ZipFile(p, "a") as z:
        z.writestr("xl/charts/chart1.xml", CHART)
    charts = VS.xlsx_charts(p)
    assert charts and "(0.5 ; 1.42)" in charts[0]


def _word(body: str, extra: dict[str, bytes], rels: str = "") -> bytes:
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    doc = (f'<w:document xmlns:w="{W}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
           'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
           'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
           'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
           'xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup">'
           f'<w:body>{body}</w:body></w:document>')
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("word/document.xml", doc)
        z.writestr("word/_rels/document.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + rels
                   + "</Relationships>")
        for k, v in extra.items():
            z.writestr(k, v)
    return b.getvalue()


def test_word_chart_and_shapes_are_not_lost():
    body = ('<w:p><w:r><w:t>Question 1 Voici les mesures.</w:t></w:r></w:p>'
            '<w:p><w:r><w:drawing><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            '<c:chart r:id="rIdC"/></a:graphicData></a:graphic></w:drawing></w:r></w:p>'
            '<w:p><w:r><w:drawing><a:graphic><a:graphicData uri="g"><wpg:wgp><wps:wsp/></wpg:wgp></a:graphicData>'
            '</a:graphic></w:drawing></w:r></w:p>')
    rels = ('<Relationship Id="rIdC" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" '
            'Target="charts/chart1.xml"/>')
    ex = DI.extract("q.docx", _word(body, {"word/charts/chart1.xml": CHART}, rels))
    assert "Graphique (nuage de points)" in ex.text and "(1 ; 2.01)" in ex.text
    assert "[Dessin 1 : schéma en formes Word" in ex.text
    assert ex.skipped == ["Dessin 1 (formes Word)"]


# ------------------------------------------------------------------ default barème
def test_outline_from_text_and_default_points():
    text = DI.extract("examen.pdf", _exam_pdf()).text
    out = BA.merge([BA.outline_from_text(text)])
    assert [q["number"] for q in out["questions"]] == [1, 2, 3, 4]
    assert out["total_points"] == 100
    q1, q2, q3, q4 = out["questions"]
    assert [p["key"] for p in q1["parts"]] == ["a", "b"] and q1["points"] == 20
    assert q3["type"] == q4["type"] == "conceptuel" and q3["n_choices"] == 3 and q4["n_choices"] == 4
    assert "figure" in q1["visuals"]                     # the graph found in the PDF is tied to its question
    qs = BA.default_points(out)
    assert [p["points"] for p in qs[0]["parts"]] == [8, 12]   # printed points kept
    assert qs[1]["points"] == 20 and qs[1]["defaulted"]        # the app's default for a question à développement
    assert qs[2]["points"] + qs[3]["points"] == 20             # the choix multiples share 20 points
    key = BA.to_key(qs)
    assert key["questions"][2]["answer"] == ""                # the teacher picks the right letter


def test_default_points_scaled_to_a_printed_total():
    outline = {"total_points": 60, "questions": [
        {"number": 1, "type": "developpement", "points": None, "parts": [{"key": "a", "points": None},
                                                                       {"key": "b", "points": None},
                                                                       {"key": "c", "points": None}]},
        {"number": 2, "type": "developpement", "points": None, "parts": []},
        {"number": 3, "type": "conceptuel", "points": None, "n_choices": 4, "parts": []}]}
    qs = BA.default_points(outline)
    assert sum(q["points"] for q in qs) == pytest.approx(60)
    assert sum(p["points"] for p in qs[0]["parts"]) == pytest.approx(qs[0]["points"])
    assert all(p["points"] * 2 == int(p["points"] * 2) for p in qs[0]["parts"])   # half points


class PageAI:
    """A vision model that reads the questionnaire on page 1 and the corrigé (values, letters) on page 2."""
    calls: list = []

    def __init__(self, url, timeout=600):
        pass

    def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
        PageAI.calls.append((model, len(images or []), prompt))
        if "corrige.pdf" in prompt:
            return {"total_points": None, "questions": [
                {"number": 1, "title": "", "type": "developpement", "points": None, "n_choices": 0, "answer": "",
                 "visuals": "", "parts": [{"key": "a", "label": "", "unit": "s", "value": "1,26", "points": None},
                                          {"key": "b", "label": "", "unit": "N/m", "value": "24,9", "points": None}]},
                {"number": 3, "title": "", "type": "conceptuel", "points": None, "n_choices": 3, "answer": "B",
                 "visuals": "", "parts": []}]}
        return {"total_points": 100, "questions": [
            {"number": 1, "title": "Bloc-ressort", "type": "developpement", "points": 20, "n_choices": 0, "answer": "",
             "visuals": "Graphique x (cm) en fonction de t (s) : sinusoïde d'amplitude 7 cm",
             "parts": [{"key": "a", "label": "Période", "unit": "s", "value": "", "points": 8},
                       {"key": "b", "label": "Constante du ressort", "unit": "N/m", "value": "", "points": 12}]},
            {"number": 2, "title": "Sirène", "type": "developpement", "points": None, "n_choices": 0, "answer": "",
             "visuals": "", "parts": [{"key": "a", "label": "Fréquence entendue", "unit": "Hz", "value": "", "points": None}]},
            {"number": 3, "title": "Onde longitudinale", "type": "conceptuel", "points": None, "n_choices": 3,
             "answer": "", "visuals": "", "parts": []}]}


def test_draft_reads_every_page_image_and_merges_the_corrige(monkeypatch):
    PageAI.calls = []
    monkeypatch.setattr(CR, "Ollama", PageAI)
    s = {**CR.DEFAULTS, "url": "http://localhost:11434", "enabled": True}
    out = BA.draft([("examen.pdf", _exam_pdf()), ("corrige.pdf", _exam_pdf())], s)
    assert len(PageAI.calls) == 2 and all(n == 1 for _, n, _ in PageAI.calls)   # each page sent as an image
    assert all(m == CR.DEFAULTS["vision_model"] for m, _, _ in PageAI.calls)
    assert "Question 1 (20 pts)" in PageAI.calls[0][2]       # with the page's text to read the typed parts
    k = out["key"]["questions"]
    assert out["source"] == "ia" and len(k) == 3
    assert k[0]["context"].startswith("Graphique")           # the figure the question relies on, for the teacher
    assert [p["value"] for p in k[0]["parts"]] == [1.26, 24.9] and [p["points"] for p in k[0]["parts"]] == [8, 12]
    assert k[1]["points"] == 20 and k[1]["parts"][0]["value"] is None and k[1]["parts"][0]["criteria"]
    assert k[2]["answer"] == "B" and k[2]["points"] == 20
    # the result is a valid barème: the correction accepts it as is
    assert CR.typed_key(CR.clean_key(out["key"]))[1][0].parts[0].default_steps


def test_draft_without_ai_uses_the_text():
    out = BA.draft([("examen.pdf", _exam_pdf(points=False))], {"enabled": False})
    assert out["source"] == "texte" and len(out["key"]["questions"]) == 4
    assert out["key"]["questions"][0]["points"] == 20
    assert any("Points par défaut" in n for n in out["notes"])


def test_draft_route(tmp_path, monkeypatch):
    import os
    from fastapi.testclient import TestClient
    from conftest import copy_library
    root = tmp_path / "lib"
    copy_library(root)
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.delenv(CR.ENV_URL, raising=False)
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    client = TestClient(app)
    assert client.post("/api/correction/bareme/draft",
                       files=[("files", ("virus.exe", b"x", "application/octet-stream"))]).status_code == 422
    r = client.post("/api/correction/bareme/draft", files=[("files", ("examen.pdf", _exam_pdf(), "application/pdf"))])
    assert r.status_code == 200, r.text
    jid = r.json()["job"]
    for _ in range(200):
        st = client.get(f"/api/correction/bareme/draft/{jid}").json()
        if st["status"] != "running":
            break
        time.sleep(0.05)
    assert st["status"] == "done", st
    assert len(st["result"]["key"]["questions"]) == 4


# ------------------------------------------------------------------ copies and reports: the image of every page
def test_typed_copy_pages_are_looked_at(tmp_path, monkeypatch):
    """A typed PDF copy (answers written with a stylus are not in its text) goes to the vision model, page image and
    text together."""
    seen = []

    class Spy:
        def __init__(self, url, timeout=600):
            pass

        def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
            seen.append((model, len(images or []), "Question 1 (20 pts)" in prompt))
            return {"student_name": "", "version": None, "answers": [], "steps": []}
    monkeypatch.setattr(CR, "Ollama", Spy)
    store = CR.Store(tmp_path)
    key = CR.clean_key({"questions": [{"type": "developpement", "parts": [{"value": "2", "points": 5}]}]})
    job = CR.new_job(store, kind="exam", title="t", files=[("lea.pdf", _exam_pdf())], key=key)
    ctx = CR.Context(store, {**CR.DEFAULTS, "url": "http://x", "enabled": True})
    ctx.exam = CR.typed_key(key)
    out = CR.process_copy(ctx, job, job["copies"][0])
    assert seen == [(CR.DEFAULTS["vision_model"], 1, True)]
    assert out["raw"][0]["source"] == "texte + image"


def test_typed_lab_report_figures_are_described(tmp_path, monkeypatch):
    from examgen.labs import Lab
    prompts = []

    class Spy:
        def __init__(self, url, timeout=600):
            pass

        def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
            prompts.append((prompt, len(images or [])))
            if schema is CR.LAB_SCHEMA:
                return {"student_name": "", "summary": "", "criteria": []}
            return "Graphique : x (cm) en fonction de t (s), sinusoïde"
    monkeypatch.setattr(CR, "Ollama", Spy)
    store = CR.Store(tmp_path)
    job = CR.new_job(store, kind="lab", title="t", files=[("rapport.pdf", _exam_pdf())], lab="c/l")
    ctx = CR.Context(store, {**CR.DEFAULTS, "url": "http://x", "enabled": True})
    ctx.lab = Lab.from_dict("c", "l", {"title": "L", "grille": {"criteria": [{"criterion": "Graphique", "points": 5}]}}, "x")
    CR.process_copy(ctx, job, job["copies"][0])
    assert prompts[0][0] == CR.FIGURES_PROMPT and prompts[0][1] == 1
    assert "sinusoïde" in prompts[-1][0]                      # the description reaches the grading prompt
