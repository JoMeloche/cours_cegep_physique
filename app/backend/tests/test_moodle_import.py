"""Questions of a Moodle question bank (« Format XML Moodle » or a .mbz backup) read into our bank, without an AI."""
import base64
import io
import os
import random
import shutil
import tarfile
import time

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import htmltex as H
from examgen import moodle_import as MI
from examgen.doc_import import ImportError_

COURSE = "203-SN3-RE"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")


def q(kind, name, text, inner="", feedback="", files=""):
    return (f'<question type="{kind}"><name><text>{name}</text></name><questiontext format="html"><text><![CDATA[{text}]]>'
            f'</text>{files}</questiontext><generalfeedback format="html"><text><![CDATA[{feedback}]]></text></generalfeedback>'
            f'<defaultgrade>1.0000000</defaultgrade><hidden>0</hidden>{inner}</question>')


def ans(text, fraction=0, extra=""):
    return f'<answer fraction="{fraction}" format="html"><text><![CDATA[{text}]]></text>{extra}<feedback><text></text></feedback></answer>'


def dataset(name, lo, hi, dec, items):
    rows = "".join(f"<dataset_item><number>{i}</number><value>{v}</value></dataset_item>" for i, v in enumerate(items, 1))
    return (f"<dataset_definition><status><text>private</text></status><name><text>{name}</text></name><type>calculated</type>"
            f"<distribution><text>uniform</text></distribution><minimum><text>{lo}</text></minimum><maximum><text>{hi}</text>"
            f"</maximum><decimals><text>{dec}</text></decimals><itemcount>{len(items)}</itemcount>"
            f"<dataset_items>{rows}</dataset_items></dataset_definition>")


IMG = f'<file name="mon schéma.png" path="/" encoding="base64">{base64.b64encode(PNG).decode()}</file>'
XML = "".join([
    '<?xml version="1.0" encoding="UTF-8"?><quiz>',
    '<question type="category"><category><text>$course$/top/Défaut pour SN3/MHS</text></category></question>',
    q("multichoice", "Énergie d&#39;un oscillateur",
      '<p>Que vaut l\'énergie si \\(k&nbsp;= 5&lt;10\\)&nbsp;? <strong>Attention</strong> &amp; 50&nbsp;% de $ :</p>'
      '<p><img src="@@PLUGINFILE@@/mon%20sch%C3%A9ma.png" alt="schéma" width="200"></p>',
      "<single>true</single><shuffleanswers>false</shuffleanswers>" + ans("<p>\\(\\frac{1}{2}kA^2\\)</p>", 100)
      + ans("<p>[aucune] 10<sup>-3</sup> J</p>") + ans('<img src="@@PLUGINFILE@@/x.png">'), "<p>Car $$E=\\frac12 kA^2$$</p>", IMG),
    q("truefalse", "Période", "<p>La période dépend de l'amplitude.</p>", ans("true") + ans("false", 100)),
    q("calculated", "Période masse-ressort",
      "<p>Une masse de {m} kg, un ressort k = {k 1} N/m. Le double de la masse : {={m}*2} kg. \\(\\omega={m}\\)</p>",
      ans("2*pi()*sqrt({m}/{k 1})+pow(0,2)", 100, "<tolerance>0.01</tolerance>")
      + "<units><unit><multiplier>1</multiplier><unit_name>s</unit_name></unit></units><dataset_definitions>"
      + dataset("m", 0.5, 2, 1, [0.7, 1.2]) + dataset("k 1", 10, 90, 0, [20, 40]) + "</dataset_definitions>",
      "<p>On isole la période.</p>"),
    q("calculatedsimple", "Valeur cachée", "<p>Une masse de {m} kg. Son poids ?</p>",
      ans("{F}", 100) + "<dataset_definitions>" + dataset("m", 1, 9, 0, [2, 3]) + dataset("F", 9.8, 90, 1, [19.6, 29.4])
      + "</dataset_definitions>"),
    '<question type="category"><category><text>$course$/top/Ondes//sons</text></category></question>',
    q("numerical", "Vitesse", "<p>Vitesse du son en µm/s² à 20 °C ?</p><ul><li>un</li><li>[deux]</li></ul>",
      ans("343", 100, "<tolerance>2</tolerance>") + "<units><unit><multiplier>1</multiplier><unit_name>m/s²</unit_name></unit></units>"),
    q("shortanswer", "Unité", "<h3>Unité de la fréquence ?</h3>", ans("hertz", 100) + ans("Hz_1", 100) + ans("s")),
    q("essay", "Explication", "<p>Expliquez<br>l'effet Doppler.</p><table><tr><th>v</th><th>f</th></tr><tr><td>1</td><td>[2]</td></tr></table>",
      '<graderinfo format="html"><text>&lt;p&gt;La fréquence change.&lt;/p&gt;</text></graderinfo>'),
    q("matching", "x", ""),
    q("match", "Associer", "<p>Associez.</p>", "<subquestion format=\"html\"><text>Fréquence</text><answer><text>Hz</text></answer></subquestion>"
      "<subquestion format=\"html\"><text>Longueur</text><answer><text>m &amp; cm</text></answer></subquestion>"),
    q("cloze", "Trous", ""),
    q("multianswer", "Trous", "<p>Le son va à {1:NUMERICAL:=340:5~%50%343:5#proche} m/s dans {2:MULTICHOICE:l'eau~=l'air#oui~le vide}, "
      "{1:SHORTANSWER:=\\(v=\\lambda f\\)}.</p>"),
    q("multichoice", "Plusieurs", "<p>Lesquelles ?</p>", "<single>false</single>" + ans("a", 50) + ans("b", 50) + ans("c", -100)),
    q("description", "Mise en contexte", "<p>Texte</p>"),
    "</quiz>"]).encode()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def _read(client, name, data):
    r = client.post("/api/import/moodle", data={"course": COURSE}, files={"file": (name, data)})
    assert r.status_code == 200, r.text
    return r.json()


def _questions(client, read, paths=None):
    topics = {c["path"]: c["topic"] for c in read["categories"] if paths is None or c["path"] in paths}
    r = client.post("/api/import/moodle/questions", json={"moodle": read["token"], "course": COURSE, "topics": topics})
    assert r.status_code == 200, r.text
    return r.json()


def test_xml_categories_types_and_saving(client):
    read = _read(client, "questions.xml", XML)
    assert [(c["path"].split(" / ")[-1], c["topic"], c["count"]) for c in read["categories"]] == [
        ("MHS", "MHS", 4), ("Ondes/sons", "Ondes_sons", 6)]
    assert {s["type"] for s in read["skipped"]} == {"description (texte sans question)", "matching", "cloze"}
    out = _questions(client, read)
    qs = {d["title"]: d for d in out["questions"]}
    assert len(qs) == 10 and not any(d.get("error") for d in qs.values()), out["questions"]
    if shutil.which("pdflatex"):
        assert not {t: (d["compile_error"], d.get("log")) for t, d in qs.items() if d.get("compile_error")}
        assert all(d.get("preview") for d in qs.values())

    mc = qs["Énergie d'un oscillateur"]
    body, meta = mc["payload"]["body"], mc["payload"]["meta"]
    assert "$k = 5<10$" in body and r"\textbf{Attention} \& 50~\% de \$" in body
    assert len(meta["figures"]) == 1 and f"Figures/{meta['figures'][0]}" in body
    assert meta["answer"] == "A" and meta["choices"][0] == r"$\frac{1}{2}kA^2$" and meta["pin_last"] == len(meta["choices"])
    assert meta["choices"][1].startswith("{}[aucune]")          # else its text would replace the letter B
    assert meta["choices"][2] == r"\fbox{Choix à compléter}" and any("Une image" in p for p in mc["problems"])
    assert meta["explanation"] == r"Car \[ E=\frac12 kA^2 \]"
    assert qs["Période"]["payload"]["meta"]["answer"] == "B"

    calc = qs["Période masse-ressort"]
    v = calc["payload"]["meta"]["variables"]
    assert (v["m"]["min"], v["m"]["max"], v["m"]["step"]) == (0.5, 2, 0.1) and v["k_1"]["type"] == "integer"
    assert r"\num{\v{k_1}} N/m" in calc["payload"]["body"] and r"\fpeval{\v{m}*2}" in calc["payload"]["body"]
    assert calc["answers"][0]["value"] == pytest.approx(2 * 3.14159265 * (0.7 / 20) ** 0.5, rel=1e-3)
    assert "On isole" in calc["payload"]["solution_tex"] and r"\Res{" in calc["payload"]["solution_tex"]
    hidden = qs["Valeur cachée"]                      # F goes with m: one set of values, never a wrong pair
    assert not hidden["payload"]["meta"].get("variables") and r"\num{2} kg" in hidden["payload"]["body"]
    assert "19.6" in hidden["payload"]["solution_tex"] and any("seul jeu" in p for p in hidden["problems"])

    assert r"\qty{343}{m/s^2} ($\pm$ \qty{2}{m/s^2})" in qs["Vitesse"]["payload"]["solution_tex"]
    assert "hertz ou Hz\\_1" in qs["Unité"]["payload"]["solution_tex"]
    assert "La fréquence change." in qs["Explication"]["payload"]["solution_tex"]
    assert "1) A, 2) B" in qs["Associer"]["payload"]["solution_tex"]
    assert r"1) \num{340} ; 2) l'air ; 3) $v=\lambda f$" in qs["Trous"]["payload"]["solution_tex"]
    assert "A, B" in qs["Plusieurs"]["payload"]["solution_tex"]

    payload = {"kind": "questions", "course": COURSE, "reply": out["reply"], "moodle": read["token"],
               "auto_variables": False, "tikz": False, "keep": [mc["index"], calc["index"]]}
    r = client.post("/api/import/save", json=payload)
    assert r.status_code == 200 and len(r.json()["saved"]) == 2, r.text
    lib = os.environ["EXAM_APP_HOME"]
    assert open(f"{lib}/figures/{meta['figures'][0]}", "rb").read() == PNG
    # the same file again: the questions already in the bank are pointed out
    again = {d["title"]: d for d in _questions(client, _read(client, "questions.xml", XML), {read["categories"][0]["path"]})["questions"]}
    assert again[mc["title"]]["duplicate"] == mc["id"] and again[calc["title"]]["duplicate"] == calc["id"]
    assert "duplicate" not in again["Période"]


def _exported(client, tmp_path):
    """Questions of our bank as our own export gives them to Moodle."""
    from examgen import moodle as M
    from examgen.library import Library
    lib = Library(os.environ["EXAM_APP_HOME"])
    b = M.Builder(M.Figures(lib.figures_dir, "", cache_dir=tmp_path / "tikz"))
    out = []
    qs = [x for x in lib.questions(COURSE) if "tikzpicture" not in x.body]
    for x in [x for x in qs if x.type == "conceptuel"][:12]:
        out.append((x, b.concept(x)))
    for x in [x for x in qs if x.type == "developpement" and b.parts_of(x)][:25]:
        out += [(x, r) for r in b.development(x)]
    return out


def test_round_trip_of_our_own_export(client, tmp_path):
    """The answers of our calculated questions stay right after Moodle: same formula, values and unit."""
    from examgen import moodle as M
    made = _exported(client, tmp_path)
    doc = M.document([M.category_xml("$course$/top/Retour")] + [M.question_xml(r) for _, r in made])
    folder = tmp_path / "imp"
    imp = MI.Import.create(folder, "q.xml", io.BytesIO(doc.encode()))
    items = imp.questions({"Retour": "Retour"})
    assert len(items) == len(made)
    free = 0
    for (x, r), it in zip(made, items):
        assert "<" not in it["body"].replace("{<}", "").replace("$", "") or "$" in it["body"]
        if r.kind == "multichoice":
            assert it["answer"] == x.answer.upper() and len(it["choices"]) == len(x.choices)
        elif r.kind == "calculated" and it.get("variables"):
            free += 1
            vals = {n: c[0] for n, c in r.datasets.items()}
            names = dict(zip([n for n in r.datasets if n in vals], it["variables"]))
            env = {names[n]: v for n, v in vals.items()}
            from examgen import expr as E
            assert E.evaluate(it["answers"]["a"]["expr"], env) == pytest.approx(M.eval_moodle_formula(r.formula, vals), rel=1e-9)
        elif r.kind == "calculated":
            assert any("seul jeu" in n for n in it["notes"]) and "Réponse" in it["solution"]
    assert free > 5


def test_backup(client, tmp_path):
    """The same questions from a course backup (.mbz), with their images."""
    from examgen import mbz as B
    from examgen import moodle as M
    import datetime as dt
    made = [r for _, r in _exported(client, tmp_path)]
    pic = M.Rendered("multichoice", "Avec image", '<p>Voir <img src="@@PLUGINFILE@@/a%20b.png"></p>', {"a b.png": PNG},
                     answers=[(100.0, "oui"), (0.0, "non")])
    b = B.CourseBackup("Cours", "C", dt.date(2026, 8, 24))
    s = b.section("Semaine 1")
    b.quiz(s, "Quiz 1", "", [(r, 1.0) for r in [*made, pic]])
    data = b.write()
    read = _read(client, "sauvegarde.mbz", data)
    assert read["total"] == len(made) + 1 and not read["skipped"]
    imp = MI.Import.create(tmp_path / "m", "x.mbz", io.BytesIO(data))
    items = imp.questions({c["path"]: "T" for c in read["categories"]})
    ref = MI.Import.create(tmp_path / "x", "x.xml", io.BytesIO(
        M.document([M.category_xml("$course$/top/R")] + [M.question_xml(r) for r in [*made, pic]]).encode())).questions({"R": "T"})
    by = lambda xs: {x["title"]: {k: v for k, v in x.items() if k != "body" or "[Image" not in v} for x in xs}
    assert by(items) == by(ref)
    im = imp.images("\n".join(x["body"] for x in items))
    assert PNG in [i.data for i in im]


def _tar(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for n, d in files.items():
            ti = tarfile.TarInfo(n)
            ti.size = len(d)
            t.addfile(ti, io.BytesIO(d))
    return buf.getvalue()


def test_backup_versions_cloze_and_true_false():
    """Moodle before 4.0 (no versions), the last version since, true/false by id, and the pieces of a cloze question."""
    def one(i, kind, text, plugin="", parent=0, name="Q"):
        return (f'<question id="{i}"><parent>{parent}</parent><name>{name}</name><questiontext>{text}</questiontext>'
                f'<questiontextformat>1</questiontextformat><generalfeedback>$@NULL@$</generalfeedback><defaultmark>1</defaultmark>'
                f'<qtype>{kind}</qtype>{plugin}</question>')
    tf = ('<plugin_qtype_truefalse_question><answers><answer id="7"><answertext>Vrai</answertext><fraction>0.0</fraction></answer>'
          '<answer id="8"><answertext>Faux</answertext><fraction>1.0</fraction></answer></answers><truefalse id="1">'
          "<trueanswer>7</trueanswer><falseanswer>8</falseanswer></truefalse></plugin_qtype_truefalse_question>")
    cloze = ('<plugin_qtype_multianswer_question><answers></answers><multianswer id="1"><question>3</question>'
             "<sequence>4</sequence></multianswer></plugin_qtype_multianswer_question>")
    old = ('<question_categories><question_category id="1"><name>top</name><parent>0</parent></question_category>'
           '<question_category id="2"><name>Ondes</name><parent>1</parent><questions>'
           + one(2, "truefalse", "&lt;p&gt;Vrai ?&lt;/p&gt;", tf) + one(3, "multianswer", "Un {#1} deux", cloze, name="C")
           + one(4, "numerical", "{1:NUMERICAL:=5:1}", parent=3) + "</questions></question_category></question_categories>")
    bank = MI.read_bank("vieux.mbz", io.BytesIO(_tar({"questions.xml": old.encode()})))
    assert [(r.kind, r.category) for r in bank.questions] == [("truefalse", "Ondes"), ("multianswer", "Ondes")]
    items = [MI._One(r, lambda t, s: None).item() for r in bank.questions]
    assert items[0]["answer"] == "B" and r"1) \num{5}" in items[1]["solution"]
    v = "".join(f"<question_versions id=\"{n}\"><version>{n}</version><status>{s}</status><questions>{one(n, 'essay', f'v{n}')}"
                "</questions></question_versions>" for n, s in ((2, "ready"), (10, "ready"), (11, "hidden")))
    new = ('<question_categories><question_category id="2"><name>Ondes</name><parent>0</parent><question_bank_entries>'
           f'<question_bank_entry id="1"><question_version>{v}</question_version></question_bank_entry></question_bank_entries>'
           "</question_category></question_categories>")
    assert [r.text.html for r in MI.read_bank("a.mbz", io.BytesIO(_tar({"questions.xml": new.encode()}))).questions] == ["v10"]


@pytest.mark.parametrize("name,data,why", [
    ("q.xml", b"<html><body/></html>", "Format XML Moodle"), ("q.xml", b"::Q:: texte {=a}", "Format XML Moodle"),
    ("q.xml", b"<quiz><question", "illisible"), ("q.xml", b"<!DOCTYPE x><quiz/>", "DOCTYPE"), ("q.xml", b"<quiz/>", "Aucune"),
    ("a.mbz", b"\x1f\x8b\x08rien", "illisible"), ("a.mbz", b"xxxx", "illisible"), ("a.mbz", _tar({"course.xml": b"<a/>"}), "banque de questions"),
    ("a.mbz", _tar({"questions.xml": b"x" * 200000})[:120], "illisible")])
def test_unreadable_files(name, data, why):
    with pytest.raises(ImportError_, match=why):
        MI.read_bank(name, io.BytesIO(data))


def test_routes_refuse_and_run_in_background(client):
    assert client.post("/api/import/moodle", files={"file": ("a.xml", b"abc")}).status_code == 422
    for token in ("../../x", "0" * 32, ""):
        assert client.post("/api/import/moodle/questions", json={"moodle": token, "topics": {"a": "b"}}).status_code == 422
    r = client.post("/api/import/moodle", data={"course": COURSE, "background": "true"}, files={"file": ("q.xml", XML)})
    for _ in range(100):
        s = client.get(f"/api/import/jobs/{r.json()['job']}").json()
        if s["status"] != "running":
            break
        time.sleep(0.1)
    assert s["result"]["total"] == 10


def test_formulas():
    var = {"a": 2.0, "b c": 3.0}
    from examgen import expr as E
    from examgen.import_check import fp_value
    for src, want in [("{a}*{b c}", 6), ("pow({a},{b c})", 8), ("-{a}**2", -4), ("sin(deg2rad(30))*{a}", 1), ("log(exp({a}))", 2),
                      ("log10(1000)", 3), ("rad2deg(pi())", 180), ("1.6e-19*{a}*1e19", 3.2), ("{a}-({b c}-1)", 0)]:
        bank = MI.formula(src, lambda n: {"a": "a", "b c": "b_c"}[n])
        assert E.evaluate(bank, {"a": 2.0, "b_c": 3.0}) == pytest.approx(want)
        assert fp_value(MI.formula(src, lambda n: f"({var[n]})", tex=True)) == pytest.approx(want)
    for bad in ("__import__('os')", "{a}.x", "foo({a})", "{a} if 1 else 2", "", "'x'"):
        with pytest.raises(MI.Formula):
            MI.formula(bad, lambda n: "a")


@pytest.mark.parametrize("src,want", [
    ("<p>a_b #1 ~ {x} \\ ^</p>", r"a\_b \#1 \textasciitilde{} \{x\} \textbackslash{} \textasciicircum{}"),
    ("10⁻³ λ 😀 é", r"10\ensuremath{^{-3}} \ensuremath{\lambda} é"),
    ("H<sub>2</sub>O", r"H\textsubscript{2}O"),
    ("<b>un<br>deux</b>", "\\textbf{un}\n\n\\textbf{deux}"),
    ("\\(a<br>+ b\\)", "$a + b$"), ("[tex]x%y[/tex]", r"$x\%y$"), ("$$x&lt;1$$", r"\[ x<1 \]"),
    ("\\begin{align}a&amp;=b\\end{align}", r"\[ \begin{aligned}a&=b\end{aligned} \]"),
    ('<math xmlns="http://www.w3.org/1998/Math/MathML"><mfrac><mi>&#x3C0;</mi><msqrt><mn>2,5</mn></msqrt></mfrac></math>',
     r"$\frac{\pi}{\sqrt{2{,}5}}$"),
    ("<img class='Wirisformula' data-mathml='«math»«msup»«mi»x«/mi»«mn»2«/mn»«/msup»«/math»' src='data:x'>", "${x}^{2}$"),
    ("<script>x</script><p>ok", "ok"), ("<ul></ul>a<b>", "a")])
def test_html_to_latex(src, want):
    assert H.Converter(lambda s: None).convert(src) == want


def test_random_html_never_fails():
    rng = random.Random(3)
    bits = ["<p>", "</p>", "<b>", "</b>", "<table>", "<tr>", "<td>", "</table>", "<ul>", "<li>", "</ul>", "\\(", "\\)", "$$", "x", "{a}",
            "&lt;", "<img src='x'>", "<math>", "</math>", "\\[", "\\]", "<", "é"]
    for _ in range(400):
        H.Converter(lambda s: 1, lambda n: r"\v{a}").convert("".join(rng.choices(bits, k=25)))
