"""The copy viewer of the correction: Excel/CSV as a grid, comments placed on the pages and cells of the copy."""
import io
import os

import pytest

from examgen import copy_view as CV
from examgen import correction as CR
from test_correction import C, FakeOllama, _png, _wait, client, exported, root  # noqa: F401  (fixtures)


def test_cells_and_anchors():
    assert CV.col_letter(1) == "A" and CV.col_letter(27) == "AA"
    assert CV.clean_cell("$c$12") == "C12" and CV.clean_cell("Feuille1!B3:B9") == "B3" and CV.clean_cell("12") == ""
    sheets = {"t.xlsx": ["Données", "Graphique"]}
    assert CV.clean_anchor({"page": 2, "y": 1.4, "x": "0.5"}, 3, sheets) == {"page": 2, "y": 1.0, "x": 0.5}
    assert CV.clean_anchor({"page": 4}, 3, sheets) is None
    assert CV.clean_anchor({"sheet": "données", "cell": "c4"}, 0, sheets) == {"file": "t.xlsx", "sheet": "Données", "cell": "C4"}
    assert CV.clean_anchor({"sheet": "x", "cell": "nope"}, 0, sheets) is None
    assert CV.clean_anchor({"cell": "A1"}, 1, {}) is None


def test_sheet_grid_values_and_formulas(tmp_path):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Mesures"
    ws.append(["L (m)", "T (s)", "T²"])
    ws.append([0.5, 1.42, "=B2^2"])
    wb.create_sheet("Vide")
    p = tmp_path / "t.xlsx"
    wb.save(p)
    g = CV.sheet_grid(p)
    s = g["sheets"][0]
    assert s["name"] == "Mesures" and s["rows"][1][:2] == ["0.5", "1.42"]
    assert s["formulas"] == {"C2": "=B2^2"} and s["rows"][1][2] == "=B2^2"   # never computed: the formula shows
    assert g["sheets"][1]["rows"] == []
    c = tmp_path / "d.csv"
    c.write_text("a;b\n1,5;2\n", encoding="utf-8")
    assert CV.sheet_grid(c)["sheets"][0]["rows"] == [["a", "b"], ["1,5", "2"]]


def _report_pdf() -> bytes:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    cv = canvas.Canvas(b, pagesize=letter)
    cv.drawString(72, 720, "Rapport de laboratoire : le pendule")
    cv.showPage()
    cv.drawString(72, 700, "Introduction")
    cv.drawString(72, 200, "La période mesurée est de 1,42 s pour une longueur de 0,5 m.")
    cv.save()
    return b.getvalue()


def test_quote_found_on_its_page(tmp_path):
    pytest.importorskip("reportlab")
    p = tmp_path / "r.pdf"
    p.write_bytes(_report_pdf())
    lines = CV.pdf_lines(p)
    assert len(lines) == 2
    page, y = CV.locate_quote(lines, "La période mesurée est de 1,42 s")
    assert page == 1 and 0.7 < y < 0.8           # near the bottom of page 2
    assert CV.locate_quote(lines, "absent de ce rapport") is None
    a = CR.draft_anchor({"page": 2, "quote": "période mesurée"}, 2, {}, lines)
    assert a["page"] == 2 and a["y"] > 0.7
    assert CR.draft_anchor({"page": 1}, 2, {}, lines) == {"page": 1}
    assert CR.draft_anchor({"sheet": "Mesures", "cell": "b2"}, 2, {"r.xlsx": ["Mesures"]}, lines) == \
        {"file": "r.xlsx", "sheet": "Mesures", "cell": "B2"}


class PlacingOllama(FakeOllama):
    def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
        out = super().chat(model, prompt, system=system, images=images, schema=schema, num_ctx=num_ctx)
        if schema is CR.LAB_SCHEMA:
            assert "### Page 2" in prompt and "2\t0.5\t1.42" in prompt
            out["criteria"][0].update(sheet="Sheet", cell="B2")
            out["criteria"][1].update(page=2, quote="La période mesurée")
        return out


def test_lab_copy_viewer_flow(client, root, monkeypatch):  # noqa: F811
    pytest.importorskip("reportlab")
    import openpyxl
    from examgen.labs import Lab, LabStore
    monkeypatch.setattr(CR, "Ollama", PlacingOllama)
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "grille": {"criteria": [
        {"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 4}]}}, "corps"))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    wb = openpyxl.Workbook()
    wb.active.title = "Sheet"
    wb.active.append(["L (m)", "T (s)"])
    wb.active.append([0.5, 1.42])
    b = io.BytesIO()
    wb.save(b)
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule"},
                    files=[("files", ("roy.xlsx", b.getvalue(), "application/octet-stream")),
                           ("files", ("roy.pdf", _report_pdf(), "application/pdf"))])
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    crit = c["result"]["criteria"]
    assert crit[0]["anchor"] == {"file": "roy.xlsx", "sheet": "Sheet", "cell": "B2"}
    assert len(c["pages"]) == 2 and crit[1]["anchor"]["page"] == 2 and crit[1]["anchor"]["y"] > 0.7

    g = client.get(f"/api/correction/jobs/{job['id']}/sheets/roy.xlsx")
    assert g.status_code == 200 and g.json()["sheets"][0]["rows"][1] == ["0.5", "1.42"]
    assert client.get(f"/api/correction/jobs/{job['id']}/sheets/roy.pdf").status_code == 404
    assert client.get(f"/api/correction/jobs/{job['id']}/sheets/..%2Fjob.json").status_code == 404

    # the teacher moves a comment to another cell, and puts the other back where the AI had it
    u = f"/api/correction/jobs/{job['id']}/copies/{c['id']}"
    r = client.put(u, json={"anchors": {"1": {"file": "roy.xlsx", "sheet": "sheet", "cell": "a1"}, "9": {"page": 99}}})
    assert r.status_code == 200 and r.json()["anchors"] == {"1": {"file": "roy.xlsx", "sheet": "Sheet", "cell": "A1"}}
    r = client.put(u, json={"anchors": {"1": None}})
    assert r.json()["anchors"] == {}


def test_ai_points_off_teacher_grades_from_the_comments(client, root, monkeypatch):  # noqa: F811
    import openpyxl
    from examgen.labs import Lab, LabStore
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "grille": {"criteria": [
        {"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 4}]}}, "corps"))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    wb = openpyxl.Workbook()
    wb.active.append(["L (m)", "T (s)"])
    b = io.BytesIO()
    wb.save(b)
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule", "ai_points": "false"},
                    files=[("files", ("roy.xlsx", b.getvalue(), "application/octet-stream"))])
    job = _wait(client, r.json()["id"])
    assert job["ai_points"] is False
    c = job["copies"][0]
    res = c["result"]
    assert res["total"] == 0 and res["to_grade"] == 2 and res["flags"] == 2
    assert [x["comment"] for x in res["criteria"]] == ["Mesures complètes.", "Analyse courte."]   # comments stay
    assert not any(x["graded"] for x in res["criteria"])
    u = f"/api/correction/jobs/{job['id']}/copies/{c['id']}"
    res = client.put(u, json={"overrides": {"1": {"points": 4}}}).json()["result"]
    assert res["total"] == 4 and res["to_grade"] == 1 and res["criteria"][0]["graded"]
    # back on: the AI's points come back where the teacher gave none, no new AI call
    n = len(FakeOllama.calls)
    j = client.put(f"/api/correction/jobs/{job['id']}/options", json={"ai_points": True}).json()
    assert j["ai_points"] is True and j["copies"][0]["result"]["total"] == 8 and len(FakeOllama.calls) == n
    assert client.put(f"/api/correction/jobs/{job['id']}/options", json={}).status_code == 422


def test_ai_points_off_for_an_exam(client, exported, monkeypatch):  # noqa: F811
    L, plan = exported
    FakeOllama.key = CR.exam_key(L, plan.to_dict(L))
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    r = client.post("/api/correction/jobs", data={"kind": "exam", "course": C, "folder": "Examen_1_A26", "ai_points": "false"},
                    files=[("files", ("tremblay_lea.png", _png(), "image/png"))])
    job = _wait(client, r.json()["id"])
    c = job["copies"][0]
    res = c["result"]
    parts = [p for q in res["questions"] for p in q["parts"]]
    assert res["total"] == 0 and res["to_grade"] == len(parts) and not any(p["graded"] for p in parts)
    assert any(p["correct"] and p["points_proposed"] == p["points_max"] for p in parts)   # the key still says right
    q = res["questions"][0]
    key = f"{q['number']}/{q['parts'][0]['key']}"
    res = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}", json={"overrides": {key: 1}}).json()["result"]
    assert res["total"] == 1 and res["to_grade"] == len(parts) - 1
    j = client.put(f"/api/correction/jobs/{job['id']}/options", json={"ai_points": True}).json()
    assert j["ai_points"] is True and j["copies"][0]["result"]["total"] > 1 and "to_grade" not in j["copies"][0]["result"]


def _workbook_with_drawings(path):
    """A workbook with a scatter chart (trend line), a bar chart, and a text box added to its drawing part."""
    import re
    import zipfile
    import openpyxl
    from openpyxl.chart import BarChart, Reference, ScatterChart, Series
    from openpyxl.chart.trendline import Trendline
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Mesures"
    ws.append(["L (m)", "T² (s²)"])
    for L, T2 in [(0.2, 0.81), (0.4, 1.61), (0.6, 2.40), (0.8, 3.24)]:
        ws.append([L, T2])
    ch = ScatterChart()
    ch.title = "T² en fonction de L"
    ch.x_axis.title = "L (m)"
    ch.y_axis.title = "T² (s²)"
    s = Series(Reference(ws, min_col=2, min_row=2, max_row=5), Reference(ws, min_col=1, min_row=2, max_row=5), title="Mesures")
    s.trendline = Trendline(trendlineType="linear", dispEq=True)
    ch.series.append(s)
    ws.add_chart(ch, "D2")
    b = BarChart()
    b.add_data(Reference(ws, min_col=2, min_row=1, max_row=5), titles_from_data=True)
    ws.add_chart(b, "D20")
    wb.save(path)
    box = ('<xdr:twoCellAnchor xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
           'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>7</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
           '<xdr:to><xdr:col>2</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>11</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
           '<xdr:sp><xdr:nvSpPr><xdr:cNvPr id="9" name="Zone de texte 1"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr><xdr:spPr/>'
           '<xdr:txBody><a:bodyPr/><a:p><a:r><a:t>Analyse : la pente vaut 4,0 s²/m</a:t></a:r></a:p><a:p><a:r><a:t>donc g = 9,8 m/s²</a:t></a:r></a:p></xdr:txBody>'
           '</xdr:sp><xdr:clientData/></xdr:twoCellAnchor>')
    src = zipfile.ZipFile(path)
    parts = {n: src.read(n) for n in src.namelist()}
    src.close()
    name = next(n for n in parts if re.match(r"xl/drawings/drawing\d+\.xml$", n))
    xml = parts[name].decode()
    end = "</xdr:wsDr>" if "</xdr:wsDr>" in xml else "</wsDr>"
    parts[name] = xml.replace(end, box + end).encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, data in parts.items():
            z.writestr(n, data)
    return path


def test_charts_and_text_boxes_of_a_sheet(tmp_path):
    p = _workbook_with_drawings(tmp_path / "t.xlsx")
    d = CV.sheet_grid(p)["sheets"][0]["drawings"]
    charts = [x for x in d if x["kind"] == "chart"]
    texts = [x for x in d if x["kind"] == "text"]
    assert len(charts) == 2 and len(texts) == 1
    sc = charts[0]["chart"]
    assert sc["type"] == "scatterChart" and sc["title"] == "T² en fonction de L"
    assert (sc["x_title"], sc["y_title"]) == ("L (m)", "T² (s²)")
    assert sc["series"][0]["x"] == [0.2, 0.4, 0.6, 0.8] and sc["series"][0]["y"] == [0.81, 1.61, 2.4, 3.24]   # read from the cells
    assert sc["series"][0]["trend"]["type"] == "linear" and sc["series"][0]["trend"]["show_eq"]
    assert charts[0]["from"]["col"] == 3 and charts[0]["from"]["row"] == 1
    assert charts[1]["chart"]["type"] == "barChart" and charts[1]["chart"]["series"][0]["name"] == "T² (s²)"
    assert texts[0]["text"] == "Analyse : la pente vaut 4,0 s²/m\ndonc g = 9,8 m/s²"
    assert texts[0]["from"] == {"col": 0, "row": 7, "col_off": 0, "row_off": 0} and texts[0]["to"]["col"] == 2
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a zip")
    from examgen.xlsx_drawings import sheet_drawings
    assert sheet_drawings(bad, {}) == {}


def test_the_ai_reads_the_charts_and_text_boxes_of_a_workbook(client, root, monkeypatch, tmp_path):  # noqa: F811
    from examgen.labs import Lab, LabStore
    seen = {}

    class Reader(FakeOllama):
        def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
            if schema is CR.LAB_SCHEMA:
                seen["prompt"] = prompt
            return super().chat(model, prompt, system=system, images=images, schema=schema, num_ctx=num_ctx)
    monkeypatch.setattr(CR, "Ollama", Reader)
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "grille": {"criteria": [
        {"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 4}]}}, "corps"))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    data = _workbook_with_drawings(tmp_path / "roy.xlsx").read_bytes()
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule"},
                    files=[("files", ("roy.xlsx", data, "application/octet-stream"))])
    job = _wait(client, r.json()["id"])
    assert job["copies"][0]["status"] == "done", job["copies"][0].get("error")
    p = seen["prompt"]
    assert "Zone de texte (feuille « Mesures », près de la cellule A8)" in p and "donc g = 9,8 m/s²" in p
    assert "Graphique (feuille « Mesures », près de la cellule D2)" in p and "« T² en fonction de L »" in p
    assert "(0.2 ; 0.81)" in p and "Courbe de tendance linéaire (équation affichée) : y = 4.04x - 0.005, R² = 0.9998" in p
