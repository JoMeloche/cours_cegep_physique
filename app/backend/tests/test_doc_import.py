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


# ------------------------------------------------------------------ Word equations, images, compiled preview
from xml.etree import ElementTree as ET  # noqa: E402

from examgen import omml  # noqa: E402

_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
       'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
       'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"')


def _r(t):
    return f"<m:r><m:t>{t}</m:t></m:r>"


def _math(inner):
    return ET.fromstring(f"<m:oMath {_NS}>{inner}</m:oMath>")


def test_omml_to_latex():
    frac = f"<m:f><m:num>{_r('a')}</m:num><m:den>{_r('b')}</m:den></m:f>"
    assert omml.to_latex(_math(frac)) == r"$\frac{a}{b}$"
    sup = f"<m:sSup><m:e>{_r('x')}</m:e><m:sup>{_r('2')}</m:sup></m:sSup>"
    assert omml.to_latex(_math(sup)) == "${x}^{2}$"
    rad = f"<m:rad><m:radPr><m:degHide m:val='1'/></m:radPr><m:deg/><m:e>{_r('L/g')}</m:e></m:rad>"
    assert omml.to_latex(_math(_r("T=2π") + rad)) == r"$T=2\pi \sqrt{L/g}$"
    sub = f"<m:sSub><m:e>{_r('v')}</m:e><m:sub>{_r('max')}</m:sub></m:sSub>"
    assert omml.to_latex(_math(sub)) == "${v}_{max}$"
    d = f"<m:d><m:e>{_r('ω')}{_r('t+φ')}</m:e></m:d>"
    assert omml.to_latex(_math(_r("cos") + d)) == r"$\cos \left( \omega t+\varphi \right)$"
    nary = f"<m:nary><m:sub>{_r('0')}</m:sub><m:sup>{_r('T')}</m:sup><m:e>{_r('P dt')}</m:e></m:nary>"
    assert omml.to_latex(_math(nary)) == r"$\int_{0}^{T} P dt$"
    para = ET.fromstring(f"<m:oMathPara {_NS}><m:oMath>{_r('F=ma')}</m:oMath></m:oMathPara>")
    assert omml.to_latex(para) == r"\[ F=ma \]"
    acc = f"<m:acc><m:accPr><m:chr m:val='⃗'/></m:accPr><m:e>{_r('F')}</m:e></m:acc>"
    assert omml.to_latex(_math(acc)) == r"$\vec{F}$"


def _png(size=(60, 40)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


def _word_with_image_and_equation(png):
    drawing = ('<w:r><w:drawing><wp:inline><a:graphic><a:graphicData><pic:pic><pic:blipFill>'
               '<a:blip r:embed="rId5"/></pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline>'
               '</w:drawing></w:r>')
    eq = f"<m:oMath><m:f><m:num>{_r('1')}</m:num><m:den>{_r('2')}</m:den></m:f>{_r('m')}<m:sSup><m:e>{_r('v')}</m:e><m:sup>{_r('2')}</m:sup></m:sSup></m:oMath>"
    xml = (f'<?xml version="1.0"?><w:document {_NS}><w:body>'
           '<w:p><w:r><w:t>Question 1 : le bloc ci-dessous a une énergie </w:t></w:r>' + eq + '</w:p>'
           '<w:p>' + drawing + '</w:p>'
           '<w:p><w:r><w:t>Trouvez sa vitesse.</w:t></w:r></w:p></w:body></w:document>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId5" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
            'Target="media/image1.png"/></Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
        z.writestr("word/_rels/document.xml.rels", rels)
        z.writestr("word/media/image1.png", png)
    return buf.getvalue()


def test_docx_equations_and_images():
    png = _png()
    ex = DI.extract("devoir.docx", _word_with_image_and_equation(png))
    assert r"$\frac{1}{2}m{v}^{2}$" in ex.text
    assert "[Image 1]" in ex.text
    assert len(ex.images) == 1 and ex.images[0].n == 1 and ex.images[0].data == png
    assert ex.images[0].name.startswith("import_") and ex.images[0].name.endswith(".png")
    body, used, missing = DI.place_figures("Le bloc :\n[Image 1]\nTrouvez v.", [], ex.images)
    assert used == [ex.images[0].name] and not missing
    assert rf"\includegraphics[width=0.45\linewidth]{{Figures/{ex.images[0].name}}}" in body and "[Image" not in body
    body, used, missing = DI.place_figures("Sans marque.", [1, 2], ex.images)
    assert used == [ex.images[0].name] and missing == ["Image 2"] and body.rstrip().endswith(r"\end{center}")


FIG_REPLY = r'''```yaml
questions:
  - title: Bloc et ressort
    topic: MHS
    type: developpement
    points: 10
    time_min: 10
    body: |
      Le bloc de la figure a une énergie $\frac{1}{2}mv^2$.
      [Image 1]
      Trouvez sa vitesse.
    figures: [1]
  - title: Question cassée
    topic: MHS
    type: developpement
    points: 10
    time_min: 10
    body: |
      Une vitesse de \vitesse{3} m/s.
```
'''


def test_parse_with_document_compiles_and_saves_figures(client):
    from examgen.latex import find_engine
    doc = _word_with_image_and_equation(_png())
    fields = {"kind": "questions", "course": "203-SN3-RE", "reply": FIG_REPLY}
    r = client.post("/api/import/parse", data=fields, files={"file": ("devoir.docx", doc)})
    assert r.status_code == 200, r.text
    qs = r.json()["questions"]
    assert r.json()["images"] == 1
    name = qs[0]["payload"]["meta"]["figures"][0]
    assert name.startswith("import_") and f"Figures/{name}" in qs[0]["payload"]["body"]
    if find_engine():
        assert qs[0].get("preview") and not qs[0].get("compile_error")
        assert client.get(f"/api/previews/{qs[0]['preview']}.pdf").status_code == 200
        assert "inconnue" in qs[1]["hint"] and qs[1]["compile_error"]
        fp = client.post("/api/import/fix-prompt", json={"reply": FIG_REPLY, "failures": [
            {"title": qs[1]["title"], "error": qs[1]["compile_error"], "hint": qs[1]["hint"]}]}).json()["prompt"]
        assert "Question cassée" in fp and "vitesse" in fp
    # without the document: the image is reported missing
    r = client.post("/api/import/parse", json=fields)
    assert any("Image 1" in p for p in r.json()["questions"][0]["problems"])
    # save with the document: the figure lands in my bank
    r = client.post("/api/import/save", data={**fields, "keep": "[1]"}, files={"file": ("devoir.docx", doc)})
    assert r.status_code == 200, r.text
    from examgen import api
    assert (api.lib().figures_dir / name).is_file()


PLAIN = r'''questions:
  - title: Corde de guitare
    topic: Onde_progressive
    type: developpement
    body: |
      Une corde de \qty{0,65}{m} et de masse linéique \qty{2,5}{g/m} est tendue avec une force de 80 N.
      On prend $g = 9.8$ et le son à \qty{343}{m/s}. Trouvez la vitesse de l'onde.
    solution: |
      $v = \sqrt{F/\mu}$ avec \qty{80}{N} et \qty{2,5}{g/m}.
'''

AI = r'''questions:
  - title: Pendule sur la Lune
    topic: MHS
    type: developpement
    body: |
      Un pendule de \qty{\v{L}}{cm} oscille sur la Lune. a) sa période ; b) sa fréquence.
    variables:
      L: {value: 120, min: 50, max: 200, step: 5, unit: cm, si: 0.01, label: Longueur}
    answers:
      a: {expr: "2*pi*sqrt(L/1.62)", unit: s, label: Période}
      b: {expr: "1/a", unit: Hz, label: Fréquence}
'''


def test_document_values_become_variables():
    """Without variables from the AI, each value written with a unit becomes one, with a range around it."""
    from examgen import import_vars as IV
    body, sol, found = IV.detect(r"Une corde de \qty{2,5}{g/m}, tendue avec 80 N, vibre à \qty{440}{Hz}. $x = 3$ m",
                                 r"avec \qty{80}{N}")
    by = {f.name: f for f in found}
    assert set(by) == {"mu", "F", "f"} and r"\qty{\v{F}}{N}" in body and r"\qty{\v{F}}{N}" in sol
    assert "$x = 3$" in body   # inside math: left as written
    assert by["mu"].spec["si"] == 0.001 and by["mu"].spec["decimals"] == 1
    assert by["f"].spec == {"type": "integer", "min": 220, "max": 660, "step": 10, "unit": "Hz", "label": "Fréquence"}
    assert by["F"].spec["min"] <= 80 <= by["F"].spec["max"]


def test_import_detects_variables_and_teacher_edits(client):
    req = {"kind": "questions", "course": "203-SN3-RE", "reply": PLAIN}
    q = client.post("/api/import/parse", json=req).json()["questions"][0]
    names = {v["name"]: v for v in q["variables"]}
    assert set(names) == {"d", "mu", "F"} and all(v["auto"] for v in names.values())
    assert names["d"]["value"] == "0,65" and r"\qty{343}{m/s}" in q["payload"]["body"]
    assert any("solution" in p for p in q["problems"])   # results written in the solution stay fixed
    # off: the question stays as written
    q0 = client.post("/api/import/parse", json={**req, "auto_variables": False}).json()["questions"][0]
    assert not q0["variables"] and "80 N" in q0["payload"]["body"]
    # the teacher keeps the length as written and changes the force's range
    edits = {"1": {"d": None, "F": {"min": 50, "max": 150, "step": 10}}}
    r = client.post("/api/import/save", json={**req, "variables": edits, "keep": [1]})
    assert r.status_code == 200, r.text
    saved = client.get(f"/api/questions/{r.json()['saved'][0]}").json()
    assert set(saved["meta"]["variables"]) == {"mu", "F"}
    assert saved["meta"]["variables"]["F"]["min"] == 50 and saved["meta"]["variables"]["F"]["step"] == 10
    assert r"\qty{0.65}{m}" in saved["body"]


def test_import_answers_from_formulas(client):
    req = {"kind": "questions", "course": "203-SN3-RE", "reply": AI}
    q = client.post("/api/import/parse", json=req).json()["questions"][0]
    assert not q.get("error") and not q["problems"] and q["variables"][0]["value"] == "120"
    a = {x["key"]: x for x in q["answers"]}
    assert abs(a["a"]["value"] - 5.4) < 0.01 and abs(a["b"]["value"] - 0.185) < 0.001
    meta = q["payload"]["meta"]
    assert meta["solution"]["mode"] == "auto" and set(meta["solution"]["parts"]) == {"a", "b"}
    # kept as written: the formula uses the document's value (in SI)
    q = client.post("/api/import/parse", json={**req, "variables": {"1": {"L": None}}}).json()["questions"][0]
    assert not q["variables"] and q["fixed"] == [{"name": "L", "value": "120"}]
    assert "(1.2)" in q["payload"]["meta"]["solution"]["parts"]["a"]["equation"]
    assert abs(q["answers"][0]["value"] - 5.4) < 0.01 and r"\qty{120}{cm}" in q["payload"]["body"]


TIKZ = r'''questions:
  - title: Bloc et ressort
    topic: MHS
    type: developpement
    body: |
      Le bloc de \qty{2}{kg} est attaché au ressort.
      [Image 1]
      Trouvez la période.
tikz:
  1: |
    \begin{tikzpicture}
      \draw[decorate,decoration={coil,segment length=4pt}] (0,0.4) -- (3,0.4);
      \draw (3,0) rectangle (4,0.8) node[midway] {$m$};
    \end{tikzpicture}
'''


def test_figures_drawn_in_tikz(client):
    from examgen import import_tikz as TZ
    assert "tikzpicture" in DI.build_prompt("questions") and "tikzpicture" not in DI.build_prompt("questions", tikz=False)
    assert TZ.clean(r"\begin{tikzpicture}\input{/etc/passwd}\end{tikzpicture}") is None
    reply = TZ.add_to_reply("```yaml\n" + TIKZ.split("tikz:")[0] + "```", TZ.drawings(DI.parse_reply(TIKZ)))
    assert DI.parse_reply(reply)["tikz"] and reply.rstrip().endswith("```")
    req = {"kind": "questions", "course": "203-SN3-RE", "reply": TIKZ}
    q = client.post("/api/import/parse", json=req).json()["questions"][0]
    assert q["tikz"] == [1] and r"\begin{tikzpicture}" in q["payload"]["body"]
    assert not any("introuvable" in p for p in q["problems"])
    assert r"\qty{\v{m}}{kg}" in q["payload"]["body"] and "with_images" not in q
    # the teacher prefers the document's image (none sent here: marked missing), or TikZ is off
    q = client.post("/api/import/parse", json={**req, "images_for": [1]}).json()["questions"][0]
    assert not q["tikz"] and q["tikz_available"] and "tikzpicture" not in q["payload"]["body"]
    q = client.post("/api/import/parse", json={**req, "tikz": False}).json()["questions"][0]
    assert "tikzpicture" not in q["payload"]["body"]
    r = client.post("/api/import/save", json={**req, "keep": [1]})
    saved = client.get(f"/api/questions/{r.json()['saved'][0]}").json()
    assert r"\begin{tikzpicture}" in saved["body"]


def test_tikz_that_does_not_compile_falls_back_to_the_image(client):
    import shutil
    if not shutil.which("pdflatex"):
        pytest.skip("pdflatex absent")
    req = {"kind": "questions", "course": "203-SN3-RE"}
    q = client.post("/api/import/parse", json={**req, "reply": TIKZ}).json()["questions"][0]
    assert q.get("preview") and q["tikz"] == [1]
    bad = TIKZ.replace(r"\draw (3,0)", r"\drw (3,0)")
    q = client.post("/api/import/parse", json={**req, "reply": bad}).json()["questions"][0]
    assert q["tikz_failed"] and q.get("preview") and not q["tikz"] and "tikzpicture" not in q["payload"]["body"]


SOLVED = r'''questions:
  - title: Pendule sur la Lune
    topic: MHS
    type: developpement
    body: |
      Un pendule de \qty{\v{L}}{m} oscille sur la Lune. a) sa période ; b) sa fréquence.
    variables:
      L: {value: 1.2, min: 0.5, max: 2.0, step: 0.1, unit: m, label: Longueur}
    answers:
      a: {find: T, equation: "T = 2*pi*sqrt(L/g_L)", unit: s, label: Période}
      b: {equation: "f = 1/T", unit: Hz, label: Fréquence}
    constants:
      g_L: {value: 1.62, unit: m/s^2}
'''


def test_import_writes_the_solutionnaire(client):
    """Without a written solution, the equations of the answers give the five-step solutionnaire of each version."""
    from examgen.model import Question
    from examgen.solve import auto_solution_tex
    req = {"kind": "questions", "course": "203-SN3-RE", "reply": SOLVED}
    q = client.post("/api/import/parse", json=req).json()["questions"][0]
    parts = q["payload"]["meta"]["solution"]["parts"]
    assert q["solution"] == "auto" and not q["problems"], q
    assert parts["a"]["equation"] == "T = 2*pi*sqrt(L/g_L)" and parts["b"]["find"] == "f"
    assert q["payload"]["meta"]["variables"]["g_L"] == {"type": "choice", "values": [1.62], "label": "Constante", "unit": "m/s^2"}
    a = {x["key"]: x["value"] for x in q["answers"]}
    assert abs(a["a"] - 5.41) < 0.01 and abs(a["b"] - 0.185) < 0.001
    p = q["payload"]
    tex = auto_solution_tex(Question.from_dict(q["id"], p["meta"], p["body"]), {"L": 1.2, "g_L": 1.62})
    assert "Isolation de la variable recherchée" in tex and "Fréquence" in tex
    # a bare formula without find: a symbol is chosen (never a variable's name)
    expr_only = SOLVED.replace('a: {find: T, equation: "T = 2*pi*sqrt(L/g_L)"', 'a: {expr: "2*pi*sqrt(L/g_L)"')
    expr_only = expr_only.replace('"f = 1/T"', '"f = 1/a"')
    q = client.post("/api/import/parse", json={**req, "reply": expr_only}).json()["questions"][0]
    parts = q["payload"]["meta"]["solution"]["parts"]
    assert parts["a"]["find"] == "t" and parts["b"]["equation"] == "f = 1/t" and not q["problems"], q
    # a written solution stays the solutionnaire
    written = SOLVED + "    solution: |\n      Voir \\Res{2*pi*sqrt(\\v{L}/1.62)}{s}.\n"
    q = client.post("/api/import/parse", json={**req, "reply": written}).json()["questions"][0]
    assert q["solution"] == "manual" and r"\providecommand{\Res}" in q["payload"]["solution_tex"]


def test_prompt_lets_the_ai_invent_and_list_it():
    """Questions: the AI defines variables and solves alone, and lists what it made up; other imports invent nothing."""
    p = DI.build_prompt("questions", text="Un pendule oscille.")
    assert "invente:" in p and "sans poser de question" in p and "obligatoires" in p
    assert "N'invente rien" not in p
    assert "N'invente rien" in DI.build_prompt("labo") and "invente:" not in DI.build_prompt("labo")
    assert "`invente`" in DI.build_fix_prompt("questions:\n  - title: x\n", [{"title": "x", "error": "e"}])
    assert DI._invented({"invente": ["- Intervalle de L", "Intervalle de L", "rien"]}) == ["Intervalle de L"]
    assert DI._invented({"invente": "Masse ajoutée ; Frottement négligé"}) == ["Masse ajoutée", "Frottement négligé"]
    assert DI._invented({"invente": []}) == [] and DI._invented({}) == []


def test_invented_shown_in_preview_kept_until_reviewed(client):
    reply = SOLVED + "    invente:\n      - \"Réponses calculées : le document n'en donnait pas\"\n      - Constante g_L = 1,62 m/s²\n"
    req = {"kind": "questions", "course": "203-SN3-RE", "reply": reply}
    q = client.post("/api/import/parse", json=req).json()["questions"][0]
    assert q["invented"] == ["Réponses calculées : le document n'en donnait pas", "Constante g_L = 1,62 m/s²"]
    assert q["payload"]["meta"]["invented"] == q["invented"] and q["solution"] == "auto"
    qid = client.post("/api/import/save", json={**req, "keep": [1]}).json()["saved"][0]
    full = client.get(f"/api/questions/{qid}").json()
    assert full["meta"]["invented"] == q["invented"] and full["needs_review"]
    course, topic, name = qid.split("/")
    r = client.put("/api/questions", json={"course": course, "topic": topic, "name": name, "meta": full["meta"],
                                           "body": full["body"], "solution_tex": "", "original_id": qid, "reviewed": True})
    assert r.status_code == 200, r.text
    assert "invented" not in r.json()["meta"] and not r.json()["needs_review"]


INLINE = r'''questions:
  - title: Bloc et ressort
    topic: MHS
    type: developpement
    body: |
      Le bloc de \qty{2}{kg} est attaché au ressort.
      [Image 1]
      \begin{tikzpicture}
        \draw[decorate,decoration={coil,segment length=4pt}] (0,0.4) -- (3,0.4);
        \draw (3,0) rectangle (4,0.8) node[midway] {$m$};
      \end{tikzpicture}
      Trouvez la période.
    figures: [1]
'''


def test_tikz_written_in_the_question(client):
    """The AI draws the figure right in `body`, after its [Image N] mark: the same drawing as a `tikz:` block, and
    the document's image can still take its place."""
    from examgen import import_tikz as TZ
    assert set(TZ.drawings(DI.parse_reply(INLINE))) == {1}
    req = {"kind": "questions", "course": "203-SN3-RE", "reply": INLINE}
    q = client.post("/api/import/parse", json=req).json()["questions"][0]
    assert q["tikz"] == [1] and q["payload"]["body"].count(r"\begin{tikzpicture}") == 1, q["payload"]["body"]
    assert "% tikz:image 1" in q["payload"]["body"] and "[Image 1]" not in q["payload"]["body"]
    q = client.post("/api/import/parse", json={**req, "images_for": [1]}).json()["questions"][0]
    assert not q["tikz"] and q["tikz_available"] and "tikzpicture" not in q["payload"]["body"]
    q = client.post("/api/import/parse", json={**req, "tikz": False}).json()["questions"][0]
    assert "tikzpicture" not in q["payload"]["body"]


def _wait(client, r):
    import time
    assert r.status_code == 200, r.text
    jid = r.json()["job"]
    for _ in range(300):
        s = client.get(f"/api/import/jobs/{jid}").json()
        if s["status"] != "running":
            return s
        time.sleep(0.1)
    raise AssertionError("job still running")


def test_import_in_the_background(client, monkeypatch):
    """With `background`, a long import answers at once with a job (no 504 behind a proxy); the page asks about it."""
    s = _wait(client, client.post("/api/import/parse", json={"kind": "questions", "course": "203-SN3-RE",
                                                              "reply": INLINE, "background": True}))
    assert s["status"] == "done" and s["result"]["questions"][0]["tikz"] == [1]
    s = _wait(client, client.post("/api/import/parse", json={"kind": "questions", "course": "203-SN3-RE",
                                                              "reply": "x: [", "background": True}))
    assert s["status"] == "error" and s["code"] == 422 and "illisible" in s["error"]
    assert client.get("/api/import/jobs/nope").status_code == 404
    # the local AI: the document's images go with the prompt, and the figure comes back drawn in the question
    from examgen import correction as CR, import_routes as IR
    calls = []

    def chat(self, model, prompt, *, images=None, **kw):
        calls.append((model, len(images or []), prompt))
        return "```yaml\n" + INLINE + "```"
    monkeypatch.setattr(IR, "_ai", lambda: {"url": "http://x", "text_model": "qwen3.5:9b", "vision_model": "qwen3.5:9b",
                                            "enabled": True})
    monkeypatch.setattr(IR, "MAX_FIX_ROUNDS", 0)   # the corrections: test_local_import_corrects_each_question
    monkeypatch.setattr(CR.Ollama, "chat", chat)
    img = DI.DocImage(n=1, name="image1.png", data=b"png")
    monkeypatch.setattr(DI, "extract", lambda name, data: DI.Extracted(text="Un bloc [Image 1]", images=[img]))
    r = client.post("/api/import/local", data={"kind": "questions", "course": "203-SN3-RE", "background": "true"},
                    files={"file": ("devoir.docx", b"x")})
    s = _wait(client, r)
    assert s["status"] == "done", s
    assert len(calls) == 1 and calls[0][1] == 1 and "Images jointes" in calls[0][2]
    assert s["result"]["questions"][0]["tikz"] == [1]


def test_several_documents_at_once(client, monkeypatch):
    """Several documents in one import: images numbered one after the other, one AI answer per document of
    questions (shorter prompts), merged into one answer and one preview."""
    a = DI.DocImage(n=1, name="a.png", data=b"a")
    b = DI.DocImage(n=1, name="b.png", data=b"b")
    docs = {"un.docx": DI.Extracted("Bloc [Image 1]", [a]), "deux.docx": DI.Extracted("Corde [Image 1]", [b], ["Image 2 (WMF)"])}
    monkeypatch.setattr(DI, "extract", lambda name, data: docs[name])
    each = DI.extract_each([("un.docx", b""), ("deux.docx", b"")])
    assert [im.n for ex in each for im in ex.images] == [1, 2] and each[1].text == "Corde [Image 2]"
    assert each[1].skipped == ["Image 3 (WMF)"]
    many = DI.extract_many([("un.docx", b""), ("deux.docx", b"")])
    assert "Document 2 : deux.docx" in many.text and [im.name for im in many.images] == ["a.png", "b.png"]
    with pytest.raises(DI.ImportError_):
        DI.extract_many([("un.docx", b"")] * (DI.MAX_DOCS + 1))
    p = DI.build_prompt("questions", names=["un.docx", "deux.docx"])
    assert "2 documents" in p and "2. deux.docx" in p

    r = client.post("/api/import/extract", files=[("file", ("un.docx", b"x")), ("file", ("deux.docx", b"y"))])
    assert r.status_code == 200 and r.json()["images"] == 2

    from examgen import correction as CR, import_routes as IR
    prompts = []

    def chat(self, model, prompt, *, images=None, **kw):
        prompts.append(prompt)
        n = len(prompts)
        return (f"```yaml\nquestions:\n  - title: Question {n}\n    topic: MHS\n    type: developpement\n"
                f"    body: |\n      Voir la figure.\n      [Image {n}]\n    figures: [{n}]\n```")
    monkeypatch.setattr(IR, "_ai", lambda: {"url": "http://x", "text_model": "m", "enabled": True})
    monkeypatch.setattr(IR, "MAX_FIX_ROUNDS", 0)
    monkeypatch.setattr(CR.Ollama, "chat", chat)
    r = client.post("/api/import/local", data={"kind": "questions", "course": "203-SN3-RE", "tikz": "false"},
                    files=[("file", ("un.docx", b"x")), ("file", ("deux.docx", b"y"))])
    assert r.status_code == 200, r.text
    assert len(prompts) == 2 and "Bloc [Image 1]" in prompts[0] and "Corde [Image 2]" in prompts[1]
    qs = r.json()["questions"]
    assert [q["title"] for q in qs] == ["Question 1", "Question 2"]
    assert [q["payload"]["meta"]["figures"] for q in qs] == [["a.png"], ["b.png"]]
    reply = r.json()["reply"]
    assert DI.parse_reply(reply)["questions"][1]["body"].startswith("Voir la figure.")
    # the merged answer, read again with both documents: the same images
    r = client.post("/api/import/parse", data={"kind": "questions", "course": "203-SN3-RE", "reply": reply},
                    files=[("file", ("un.docx", b"x")), ("file", ("deux.docx", b"y"))])
    assert [q["payload"]["meta"]["figures"] for q in r.json()["questions"]] == [["a.png"], ["b.png"]]


# ------------------------------------------------------------------ first-try quality: repairs, checks, corrections
FULL = r'''questions:
  - title: Pendule sur la Lune
    topic: MHS
    type: developpement
    body: |
      Un pendule de \qty{\v{L}}{m} oscille sur la Lune. Trouvez sa période.
    variables:
      L: {value: 1.2, min: 0.5, max: 2.0, step: 0.1, unit: m, label: Longueur}
    answers:
      a: {find: T, equation: "T = 2*pi*sqrt(L/g_L)", unit: s, label: Période}
    constants:
      g_L: {value: 1.62, unit: m/s^2, label: Gravité lunaire}
    solution: |
      \subsubsection*{Question a) Période}
      \[ T = 2\pi\sqrt{\frac{\num{\v{L}}}{\num{1.62}}} = \Res{2*pi*sqrt((\v{L})/1.62)}{s} \]
    invente: []
'''


@pytest.mark.parametrize("broken,note", [
    # the lines of a `|` block not indented under their key
    (FULL.replace("      Un pendule", "    Un pendule"), "réindentées"),
    # LaTeX between double quotes (\q is not a YAML escape)
    (FULL.replace("    body: |\n      Un pendule de \\qty{\\v{L}}{m} oscille sur la Lune. Trouvez sa période.",
                  '    body: "Un pendule de \\qty{\\v{L}}{m} oscille sur la Lune. Trouvez sa période."'), "apostrophes"),
    # a text on one line, with « : » in it
    (FULL.replace("    body: |\n      Un pendule de \\qty{\\v{L}}{m} oscille sur la Lune. Trouvez sa période.",
                  "    body: Un pendule de \\qty{\\v{L}}{m} oscille sur la Lune. Trouvez : sa période."), "bloc"),
    # tabs as indentation
    (FULL.replace("    variables:", "\t  variables:", 1).replace("      L: {", "\t\t  L: {"), "tabulations"),
])
def test_malformed_yaml_is_repaired(broken, note):
    data = DI.parse_reply("Voici :\n```yaml\n" + broken + "```")
    q = data["questions"][0]
    assert r"\qty{\v{L}}{m}" in q["body"] and q["variables"]["L"]["max"] == 2.0, q
    assert any(note in n for n in data["_repaired"]), data["_repaired"]


def test_one_bad_question_does_not_lose_the_others():
    bad = FULL + FULL.replace("questions:\n", "").replace("Pendule sur la Lune", "Cassée").replace(
        "{value: 1.2,", "{value: [1.2,") + \
        FULL.replace("questions:\n", "").replace("Pendule sur la Lune", "Troisième")
    data = DI.parse_reply(bad)
    qs = data["questions"]
    assert [q.get("title") for q in qs] == ["Pendule sur la Lune", None, "Troisième"]
    assert "Cassée" in qs[1]["_unreadable"]
    # an answer cut before its end (a local model's limit): what came is read
    cut = "```yaml\n" + FULL + FULL.replace("questions:\n", "")[:200]
    assert DI.parse_reply(cut)["questions"][0]["title"] == "Pendule sur la Lune"
    # written back: the unreadable question stays as it was, the whole still reads
    again = DI.parse_reply(DI.dump_reply(data))
    assert [q.get("title") for q in again["questions"]] == ["Pendule sur la Lune", None, "Troisième"]


def test_checks_say_what_the_ai_must_correct():
    from examgen import import_check as IC
    item = DI.parse_reply(FULL)["questions"][0]
    assert IC.item_issues(item) == []
    bare = {**item, "solution": ""}
    assert any("`solution` est vide" in x for x in IC.item_issues(bare))
    assert not any("solution" in x for x in IC.item_issues(bare, want_solution=False))
    wrong = {**item, "body": item["body"] + r" Masse \qty{\v{m}}{kg}.",
             "answers": {"a": {"find": "T", "equation": "T = 2*pi*sqrt(L/gL)"}},
             "variables": {**item["variables"], "M": {"value": 9, "min": 1, "max": 5}}}
    issues = " | ".join(IC.item_issues(wrong))
    assert r"\v{m} est utilisée mais n'est pas déclarée" in issues
    assert "gL inconnu" in issues and "`M` n'apparaît pas" in issues and "hors de l'intervalle" in issues
    assert IC.item_issues({"type": "conceptuel", "body": "?", "choices": ["a", "b"], "answer": "C"}) == [
        "`answer: C` ne correspond à aucun des 2 choix.", "`explanation` manquante : explique pourquoi c'est la bonne réponse."]
    assert IC.fp_value("2*pi*sqrt((1.2)/1.62)") == pytest.approx(5.408, abs=1e-3)
    assert IC.fp_value("asind(1.33*sind(30))") == pytest.approx(41.68, abs=0.01)
    with pytest.raises(ValueError):
        IC.fp_value("sqrt(1-4)")


def test_preview_lists_issues_from_drawn_values(client):
    """A range where an answer has no real value, a \\Res that cannot be computed: `issues`, sent back to the AI."""
    req = {"kind": "questions", "course": "203-SN3-RE"}
    q = client.post("/api/import/parse", json={**req, "reply": FULL}).json()["questions"][0]
    assert q["issues"] == [] and q["solution"] == "manual", q
    risky = FULL.replace('"T = 2*pi*sqrt(L/g_L)"', '"T = 2*pi*sqrt((L - 1)/g_L)"').replace(
        "sqrt((\\v{L})/1.62)", "sqrt((\\v{L})/1.62 - 1)")
    q = client.post("/api/import/parse", json={**req, "reply": risky}).json()["questions"][0]
    issues = " | ".join(q["issues"])
    assert "resserre les intervalles" in issues and "n'a pas de valeur" in issues, q["issues"]
    q = client.post("/api/import/parse", json={**req, "reply": FULL.replace("    solution: |", "    old: |")}).json()["questions"][0]
    assert q["solution"] == "auto" and any("solution` est vide" in x for x in q["issues"])
    p = DI.build_fix_prompt(FULL, [{"title": "Pendule", "index": "1", "issues": q["issues"]}])
    assert "solution` est vide" in p and "\\Res{formule}{unité}" in p


def test_local_import_corrects_each_question(client, monkeypatch):
    """With the local AI: the questions first, without solutionnaire; then each question that is incomplete goes
    back alone with what to correct, and comes back in place; a correction that is worse is dropped."""
    from examgen import correction as CR, import_routes as IR
    convert = FULL.replace("    solution: |", "    old: |") + FULL.replace("questions:\n", "").replace(
        "Pendule sur la Lune", "Deuxième").replace("    solution: |", "    old: |")
    prompts = []

    def chat(self, model, prompt, *, images=None, **kw):
        prompts.append(prompt)
        if "Document à convertir" in prompt:
            return "```yaml\n" + convert + "```"
        if "Deuxième" in prompt:   # a worse answer: no variables at all
            return "```yaml\nquestions:\n  - title: Deuxième\n    body: |\n      Rien.\n```"
        return "```yaml\n" + FULL + "```"
    monkeypatch.setattr(IR, "_ai", lambda: {"url": "http://x", "text_model": "m", "enabled": True})
    monkeypatch.setattr(CR.Ollama, "chat", chat)
    r = client.post("/api/import/local", data={"kind": "questions", "course": "203-SN3-RE", "text": "Un pendule…"})
    assert r.status_code == 200, r.text
    first = prompts[0]
    assert "laisse `solution: ''` vide" in first and "Voici UNE question" in prompts[1]
    assert "`solution` est vide" in prompts[1]
    res = r.json()
    qs = res["questions"]
    assert qs[0]["solution"] == "manual" and qs[0]["issues"] == []
    assert qs[1]["title"] == "Deuxième" and qs[1]["solution"] == "auto"   # its first version kept
    assert res["auto_fix"] == {"sent": 2, "improved": 1, "left": 1}
    assert len(prompts) == 1 + 2 + 1   # the conversion, two corrections, then the second once more
    assert DI.parse_reply(res["reply"])["questions"][0]["solution"].startswith("\\subsubsection*")
