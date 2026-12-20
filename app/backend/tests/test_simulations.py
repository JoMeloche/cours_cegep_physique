"""Simulations: storage, page and scene checks, vendor inlining, the AI repair loop, the API and student links."""
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import simulations as SM
from examgen.sim_templates import TEMPLATES

COURSE = "203-SN3-RE"
PAGE = """<!DOCTYPE html><html><head>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/jsxgraph@1.10.1/distrib/jsxgraph.css">
<script src="https://cdn.jsdelivr.net/npm/jsxgraph/distrib/jsxgraphcore.js"></script>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
</head><body><div id="box"></div><script>JXG.JSXGraph.initBoard('box', {})</script></body></html>"""
SCENE = "from manim import *\nimport numpy as np\n\nclass SimScene(Scene):\n    def construct(self):\n        self.wait(1)\n"
HAS_MANIM = SM.find_manim() is not None


def test_store_round_trip_and_trash(tmp_path):
    st = SM.SimStore(tmp_path)
    sim = SM.Simulation(COURSE, "plan_incline", "Plan incliné", mode="interactive", prompt="Bloc sur un plan",
                        parameters=SM.clean_params([{"name": "theta", "label": "Angle θ (°)", "min": 5, "max": 60,
                                                     "step": 1, "default": 30}]))
    st.save(sim, html=PAGE, scene=SCENE)
    d = tmp_path / "simulations" / COURSE / "plan_incline"
    assert {p.name for p in d.iterdir()} == {"sim.yaml", "sim.html", "scene.py"}
    back = st.get(COURSE, "plan_incline")
    assert back.to_dict() == sim.to_dict() and back.created_at.endswith("Z")
    assert back.parameters[0] == {"name": "theta", "label": "Angle θ (°)", "min": 5, "max": 60, "step": 1, "default": 30}
    assert st.new_slug(COURSE, "Plan incliné") == "plan_incline_2"
    st.trash(COURSE, "plan_incline")
    assert not d.exists() and any((tmp_path / "simulations" / ".corbeille" / COURSE).iterdir())
    with pytest.raises(SM.SimError):
        st.dir(COURSE, "../x")


def test_params_are_cleaned():
    p = SM.clean_params([{"name": "m", "min": "5", "max": "1", "default": 9}, {"name": "m"}, {"name": "bad name"},
                         {"name": "k", "min": 0, "max": 10, "step": "0,5"}])
    assert p == [{"name": "m", "label": "m", "min": 1, "max": 5, "step": 0.04, "default": 5},
                 {"name": "k", "label": "k", "min": 0, "max": 10, "step": 0.5, "default": 0}]


def test_page_cdn_links_become_bundled_files_and_are_inlined():
    html, errors = SM.validate_html(PAGE)
    assert errors == [] and "/vendor/jsxgraph/jsxgraphcore.js" in html and "cdn.jsdelivr" not in html
    out = SM.serve_page(html, report_errors=True)
    assert 'src="/vendor' not in out and "JXG" in out and "coursegen-sim-error" in out
    assert "data:font/woff2;base64," in out                      # KaTeX fonts travel inside the page
    _, errors = SM.validate_html(PAGE.replace('<div id="box"></div>', '<script src="https://evil.example/x.js"></script>'))
    assert any("externe" in e for e in errors)
    assert SM.validate_html("<p>bonjour</p>")[1]                 # not a whole document
    assert any("fetch" in e for e in SM.validate_html("<html><body><script>fetch('https://a.b')</script></body></html>")[1])


def test_invented_jsxgraph_and_katex_calls_are_caught():
    bad = PAGE.replace("JXG.JSXGraph.initBoard('box', {})", """
const b0 = JXG.JSXGraph.initBoard('box', {boundingbox: [0, 10, 10, 0]});
const board = JXG.JSXGraph.getBoard();
board.create('shape', [x - w/2, y, w, h], 'truckBody');
board.create('circle', [x, y, r]);
board.create('arrow', [x, y - h, x, y - h - 2], {strokeColor: 'black'});
renderMathInHTML('.formula-box');""")
    errors = SM.validate_html(bad)[1]
    for words in ("getBoard", "renderMathInHTML", "« shape »", "[[x, y], r]", "[[x1, y1], [x2, y2]]"):
        assert any(words in e for e in errors), words
    good = PAGE.replace("JXG.JSXGraph.initBoard('box', {})", """
const board = JXG.JSXGraph.initBoard('box', {boundingbox: [0, 10, 10, 0]});
board.create('arrow', [[() => S.x, Math.max(1, 2)], [3, 4]], {strokeColor: 'black'});
board.create('circle', [[1, 2], () => f(1, 2)]);
board.create('polygon', [[0, 0], [1, 0], [1, 1], [0, 1]]);
board.create('text', [1, 2, 'a, b, c, d']);
katex.render('x', document.body);""")
    assert SM.validate_html(good)[1] == []
    assert "polygon" in SM.jsx_types() and "shape" not in SM.jsx_types()
    assert any("auto-render" in e for e in SM.validate_html(PAGE.replace("JXG.JSXGraph.initBoard('box', {})",
                                                                         "renderMathInElement(document.body)"))[1])


def test_preview_reports_the_line_of_the_teachers_code():
    html = SM.validate_html(PAGE)[0]
    out = SM.serve_page(html, report_errors=True)
    assert out.count("\n") > html.count("\n")                   # the libraries are inside the page
    blocks = SM._line_map(html, out)
    served = out.split("\n")
    line = html.split("\n").index(next(l for l in html.split("\n") if "initBoard" in l)) + 1
    b = next(b for b in blocks if b[1] <= line < b[1] + b[2])
    assert "initBoard" in served[line - b[1] + b[0] - 1]
    assert "Trop d'objets JSXGraph" in out


def test_scene_checks():
    assert SM.validate_scene(SCENE) == []
    bad = SCENE + "import os\nfrom subprocess import run\nopen('x')\n().__class__\nShowCreation\n"
    errors = " ".join(SM.validate_scene(bad))
    for word in ("os", "subprocess", "open", "__class__", "ShowCreation"):
        assert word in errors
    assert "SimScene" in " ".join(SM.validate_scene("from manim import *\nclass Autre(Scene): pass\n"))
    assert "syntaxe" in SM.validate_scene("class (:")[0]


@pytest.mark.parametrize("t", TEMPLATES, ids=lambda t: t["key"])
def test_starter_models_give_a_valid_page_and_scene(t):
    html, errors = SM.validate_html(SM.template_html(t["key"], "Essai"))
    assert errors == []
    assert SM.validate_scene(SM.template_scene(t["key"], "Essai")) == []
    assert SM.template_params(t["key"])


def test_ai_loop_fixes_its_own_errors():
    replies = iter([
        "```html\n<html><body><script src='https://x.y/z.js'></script></body></html>\n```\n```yaml\nparameters:\n"
        "  - {name: m, label: Masse, min: 1, max: 5, default: 2}\n```",
        "```html\n<html><body><canvas></canvas></body></html>\n```",
    ])
    asked = []
    out = SM.generate(lambda p: (asked.append(p), next(replies))[1], "interactive", "prompt")
    assert out.errors == [] and out.attempts == 2 and "externe" in out.fixed[0]
    assert "Corrige exactement cette erreur" in asked[1] and "x.y/z.js" in asked[1]
    assert out.parameters[0]["name"] == "m"                      # kept from the first answer
    # always wrong: two retries, then the errors are kept for the teacher
    out = SM.generate(lambda p: "```python\nimport os\nclass SimScene(Scene): pass\n```", "manim", "p")
    assert out.attempts == 3 and out.errors
    # a pasted answer without a local AI: the errors are reported, not fixed
    out = SM.generate(None, "manim", "p", first_reply="```python\nclass SimScene(Scene):\n    pass\n```")
    assert out.errors == [] and out.code.startswith("from manim import *")


def test_prompt_rules():
    p = SM.build_prompt("manim", "Pendule", course_title="Mécanique")
    assert "SimScene" in p and "ShowCreation" in p and "8 et 18 secondes" in p and "numpy" in p
    p = SM.build_prompt("interactive", "", question="Question de la banque « Ressort »")
    assert "/vendor/jsxgraph/jsxgraphcore.js" in p and "Ressort" in p and "parameters:" in p
    assert "getBoard n'existe pas" in p and "'polygon'" in p and "board.update()" in p and "centrifuge" in p
    assert "getBoard n'existe pas" in SM.repair_prompt("interactive", "<html></html>", "x is not a function")
    with pytest.raises(SM.SimError):
        SM.build_prompt("interactive", " ")


@pytest.mark.skipif(not HAS_MANIM, reason="manim n'est pas installé")
def test_render_draft(tmp_path):
    out = SM.render(SCENE, tmp_path / "preview.mp4")
    assert out.stat().st_size > 1000
    with pytest.raises(SM.SimError):
        SM.render(SCENE.replace("self.wait(1)", "self.play(Nope())"), tmp_path / "x.mp4")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_api(client, monkeypatch, in_session):
    monkeypatch.setenv("EXAMGEN_PUBLIC_URL", "https://cours.example.org")
    info = client.get("/api/simulations/info").json()
    assert {t["key"] for t in info["templates"]} >= {"mhs_ressort", "doppler"} and info["vendor"]
    # a starter model
    r = client.post(f"/api/simulations/{COURSE}/generate", json={"template": "pendule", "mode": "interactive"})
    assert r.status_code == 200, r.text
    sim = r.json()
    assert sim["slug"] == "pendule_simple" and sim["html"] and "class SimScene" in sim["scene"]
    assert [s["slug"] for s in client.get(f"/api/simulations/{COURSE}").json()["items"]] == ["pendule_simple"]
    page = client.get(f"/api/simulations/{COURSE}/pendule_simple/page")
    assert page.status_code == 200 and "sandbox allow-scripts" in page.headers["content-security-policy"]
    assert "coursegen-sim-error" in page.text
    dl = client.get(f"/api/simulations/{COURSE}/pendule_simple/download/html")
    assert "pendule_simple.html" in dl.headers["content-disposition"] and "coursegen-sim-error" not in dl.text
    assert client.get(f"/api/simulations/{COURSE}/pendule_simple/download/scene").text.startswith('"""')
    # edit and test
    r = client.post(f"/api/simulations/{COURSE}/pendule_simple/render",
                    json={"title": "Pendule", "html": "<p>cassé</p>", "scene": "import os\n"})
    assert r.json()["status"] == "a_corriger" and r.json()["meta"]["title"] == "Pendule"
    # without a local AI: generating asks for a pasted answer
    assert client.post(f"/api/simulations/{COURSE}/generate", json={"mode": "interactive", "prompt": "x"}).status_code == 409
    r = client.post(f"/api/simulations/{COURSE}/generate", json={"mode": "interactive", "prompt": "Ressort",
                    "reply": "```html\n<html><body><canvas></canvas></body></html>\n```"})
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["slug"] == "ressort"
    assert client.post("/api/simulations/prompt", json={"mode": "manim", "prompt": "Ressort", "course": COURSE}).status_code == 200
    # a question of the bank as the source
    qs = client.get(f"/api/questions?course={COURSE}").json()
    qid = (qs["items"] if isinstance(qs, dict) else qs)[0]["id"]
    r = client.post(f"/api/simulations/{COURSE}/generate", json={"mode": "interactive", "source_question": qid,
                    "reply": "```html\n<html><body></body></html>\n```"})
    assert r.status_code == 200 and r.json()["meta"]["source_question"] == qid
    # student link (signed, per simulation)
    link = client.get(f"/api/simulations/{COURSE}/ressort").json()["public"]["page"]
    assert link and "/api/public/sim/0/" in link
    path = "/api/" + link.split("/api/", 1)[1]
    assert client.get(path).status_code == 200
    assert client.get(path.replace("/ressort", "/pendule_simple")).status_code == 404
    assert client.delete(f"/api/simulations/{COURSE}/ressort").status_code == 200
    assert client.get(f"/api/simulations/{COURSE}/ressort").status_code == 404


def test_echeancier_ics_and_moodle(client, monkeypatch):
    """A simulation attached to a séance: kept in the plan, linked in the student .ics, embedded in the .mbz."""
    import io
    import tarfile
    monkeypatch.setenv("EXAMGEN_PUBLIC_URL", "https://cours.example.org")
    assert client.post(f"/api/simulations/{COURSE}/generate", json={"template": "doppler"}).status_code == 200
    plan = client.get(f"/api/plans/{COURSE}/A26-g2").json()
    s = next(s for s in plan["sessions"] if s.get("kind") == "theorie")
    s["simulations"] = ["effet_doppler_et_mur_du_son"]
    from examgen import planner as PL
    assert PL.Session.from_dict(s).to_dict()["simulations"] == ["effet_doppler_et_mur_du_son"]
    with pytest.raises(PL.PlanError):
        PL.Session.from_dict({**s, "simulations": ["../x"]})
    r = client.post("/api/plans/moodle-course", json={"plan": plan, "options": {}})
    assert r.status_code == 200, r.text
    assert r.json()["report"]["simulations"] == 1
    data = client.get(f"/api/moodle-course/{r.json()['id']}.mbz").content
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as t:
        names = {m.name: m for m in t.getmembers()}
        files = [t.extractfile(m).read() for n, m in names.items() if m.isfile() and n.startswith("files/")]
        resources = [t.extractfile(m).read() for n, m in names.items() if n.endswith("resource.xml")]
    assert any(b"JXG" in f or b"window.SIM" in f for f in files)                 # the page, self-contained
    assert any(b"Simulation" in x and b"<display>1</display>" in x for x in resources)   # embedded in the week
    assert client.put(f"/api/plans/{COURSE}/A26-g2", json=plan).status_code == 200
    ics = client.get(f"/api/plans/{COURSE}/A26-g2/calendar.ics").text.replace("\r\n ", "")
    assert "Simulation « Effet Doppler et mur du son »" in ics and "cours.example.org/api/public/sim/" in ics


def test_revise_prompt_keeps_the_current_code():
    params = SM.clean_params([{"name": "m", "label": "Masse (kg)", "min": 1, "max": 5, "default": 2}])
    p = SM.revise_prompt("interactive", PAGE, "Rends le camion plus gros", parameters=params,
                         history=["Ajoute la friction"])
    assert "Rends le camion plus gros" in p and "NE repars PAS de zéro" in p and "JXG.JSXGraph" in p
    assert "name: m" in p and "Ajoute la friction" in p and "```yaml" in p
    assert "class SimScene" in SM.revise_prompt("manim", SCENE, "Plus lent")
    with pytest.raises(SM.SimError):
        SM.revise_prompt("interactive", PAGE, " ")
    with pytest.raises(SM.SimError):
        SM.revise_prompt("interactive", "", "x")


def test_history_is_capped(tmp_path, monkeypatch):
    monkeypatch.setattr(SM, "MAX_HISTORY", 3)
    st = SM.SimStore(tmp_path)
    sim = SM.Simulation(COURSE, "essai", "Essai")
    assert st.snapshot(sim, "rien") == ""                       # no code yet: nothing to keep
    st.save(sim, html=PAGE)
    ids = [st.snapshot(sim, f"v{i}") for i in range(5)]
    hist = st.history(COURSE, "essai")
    assert [h["id"] for h in hist] == ids[:1:-1] and hist[0]["label"] == "v4" and hist[0]["has_html"]
    assert st.version(COURSE, "essai", ids[-1])["html"] == PAGE
    with pytest.raises(SM.SimError):
        st.version(COURSE, "essai", "../sim")


def test_api_revise_and_restore(client, monkeypatch):
    from examgen import sim_routes
    r = client.post(f"/api/simulations/{COURSE}/generate", json={"mode": "interactive", "prompt": "Camion",
                    "reply": "```html\n<html><body><canvas id='camion'></canvas></body></html>\n```\n```yaml\n"
                             "parameters:\n  - {name: v, label: Vitesse, min: 0, max: 30, default: 10}\n```"})
    slug = r.json()["slug"]
    assert r.json()["history"] == [] and r.json()["revisions"] == []
    base = f"/api/simulations/{COURSE}/{slug}"
    # no local AI: copy the prompt, paste the answer
    assert client.post(f"{base}/revise", json={"instruction": "Plus gros"}).status_code == 409
    p = client.post(f"{base}/revise-prompt", json={"instruction": "Rends le camion plus gros"}).json()["prompt"]
    assert "canvas id='camion'" in p and "name: v" in p
    assert client.post(f"{base}/revise-prompt", json={"instruction": ""}).status_code == 422
    r = client.post(f"{base}/revise", json={"instruction": "Rends le camion plus gros",
                    "reply": "```html\n<html><body><canvas id='gros_camion'></canvas></body></html>\n```"})
    sim = r.json()
    assert r.status_code == 200 and "gros_camion" in sim["html"] and sim["status"] == "ok"
    assert sim["meta"]["parameters"][0]["name"] == "v"           # no yaml in the answer: the sliders stay
    assert sim["revisions"][0]["instruction"] == "Rends le camion plus gros"
    assert len(sim["history"]) == 1 and "plus gros" in sim["history"][0]["label"]
    # with the local AI: it gets the current code and the earlier instructions
    seen = []

    def fake_ask(prompt):
        seen.append(prompt)
        return ("```html\n<html><body><canvas id='friction'></canvas></body></html>\n```\n```yaml\nparameters:\n"
                "  - {name: v, label: Vitesse, min: 0, max: 30, default: 10}\n"
                "  - {name: mu, label: Friction, min: 0, max: 1, default: 0.3}\n```")
    monkeypatch.setattr(sim_routes, "_ask", lambda: fake_ask)
    sim = client.post(f"{base}/revise", json={"instruction": "Ajoute un vecteur de friction"}).json()
    assert "gros_camion" in seen[0] and "Rends le camion plus gros" in seen[0]
    assert "friction" in sim["html"] and [p["name"] for p in sim["meta"]["parameters"]] == ["v", "mu"]
    assert len(sim["history"]) == 2 and len(sim["revisions"]) == 2
    # back to the first version; the restore itself can be undone
    first = sim["history"][-1]["id"]
    sim = client.post(f"{base}/restore/{first}").json()
    assert "id='camion'" in sim["html"] and [p["name"] for p in sim["meta"]["parameters"]] == ["v"]
    assert len(sim["history"]) == 3 and "gros" not in sim["html"]
    assert client.post(f"{base}/restore/20990101-000000-000000").status_code == 404
    assert client.post(f"{base}/restore/x.y").status_code == 422
