"""Simulations: the models, the HTML page, the manim script, storage, the AI helpers and the API."""
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import simulations as SM
from examgen.sim_templates import TEMPLATES

COURSE = "203-SN3-RE"


def make(template="mhs_ressort", **meta):
    return SM.Simulation.from_dict(COURSE, "essai", {"title": "Essai", "template": template, **meta})


@pytest.mark.parametrize("t", TEMPLATES, ids=lambda t: t["key"])
def test_every_model_gives_a_page_and_a_valid_script(t):
    sim = make(t["key"])
    page = SM.render_html(sim, accent="#0f766e", school="Cégep X", course_title="Ondes")
    assert page.startswith("<!DOCTYPE html>") and "window.SIM" in page and "#0f766e" in page
    assert "http://" not in page and "https://" not in page           # works offline, on Moodle
    code = SM.manim_script(sim)
    compile(code, "simulation.py", "exec")
    assert "class Simulation(Scene)" in code and "MathTex" not in code   # no LaTeX needed
    for p in t["params"]:
        assert f"{p['name']} = " in code


def test_values_are_checked_and_kept_in_range():
    sim = make(values={"m": 999, "k": "12,5"})
    assert sim.values["m"] == 5 and sim.values["k"] == 12.5 and sim.values["A"] == 10   # max, comma, default
    with pytest.raises(SM.SimError):
        make(values={"A": "abc"})
    st = make("onde_stationnaire", values={"milieu": "rm -rf", "composantes": 1})
    assert st.values["milieu"] == "corde" and st.values["composantes"] is True      # unknown choice -> default
    assert make(locked=["m", "nope"]).locked == ["m"]
    with pytest.raises(SM.SimError):
        make("nope")
    with pytest.raises(SM.SimError):
        SM.Simulation.from_dict(COURSE, "x", {"title": "Vide", "template": "custom"})
    with pytest.raises(SM.SimError):
        SM.Simulation.from_dict(COURSE, "bad name", {"title": "x"})


def test_page_escapes_text_and_script_end():
    sim = make(title="</script><b>", instructions="<img src=x onerror=alert(1)>")
    page = SM.render_html(sim)
    assert "<img src=x" not in page and "&lt;img" in page
    assert page.count("</script>") == 2          # only ours: the title inside the JSON is escaped


def test_store_round_trip(tmp_path):
    st = SM.SimStore(tmp_path)
    sim = make(values={"m": 2}, locked=["k"], show_info=False, instructions="Doublez m.\nQue devient T ?", tags=["mhs"])
    st.save(sim)
    back = st.get(COURSE, "essai")
    assert back.meta_dict() == sim.meta_dict()
    custom = SM.Simulation.from_dict(COURSE, "rc", {"title": "RC", "template": "custom",
                                                    "html": "<!DOCTYPE html>\n<html><body>RC</body></html>\n"})
    st.save(custom)
    assert st.get(COURSE, "rc").html.startswith("<!DOCTYPE html>")
    assert {s.id for s in st.all(COURSE)[0]} == {f"{COURSE}/essai", f"{COURSE}/rc"}
    with pytest.raises(SM.SimError):
        SM.manim_script(st.get(COURSE, "rc"))      # no scene
    assert st.delete(COURSE, "rc") and not st.delete(COURSE, "rc")


def test_ai_prompt_and_reply():
    p = SM.ai_prompt("html", "Un circuit RC", course_title="Électricité", accent="#123456")
    assert "circuit RC" in p and "Électricité" in p and "#123456" in p and "hors ligne" in p
    assert "MathTex" in SM.ai_prompt("manim", "Un pendule")           # told not to use it
    assert "version actuelle" in SM.ai_prompt("html", "plus grand", current="<html></html>")
    with pytest.raises(SM.SimError):
        SM.ai_prompt("html", "  ")
    reply = "Voici :\n```html\n<!DOCTYPE html><html><body><canvas></canvas></body></html>\n```\nBonne chance"
    assert SM.extract_code(reply, "html").startswith("<!DOCTYPE html>")
    assert SM.extract_code("<canvas id=a></canvas><script>1</script>", "html").startswith("<!DOCTYPE html>")
    code = SM.extract_code("```python\nclass Simulation(Scene):\n    pass\n```", "manim")
    assert code.startswith("from manim import *")
    with pytest.raises(SM.SimError):
        SM.extract_code("```python\nprint(1)\n```", "manim")
    with pytest.raises(SM.SimError):
        SM.extract_code("rien du tout", "html")


def test_video_without_manim(tmp_path, monkeypatch):
    monkeypatch.setattr(SM, "find_manim", lambda cfg=None: None)
    with pytest.raises(SM.SimError, match="pas installé"):
        SM.render_video(make(), tmp_path)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_api(client):
    info = client.get("/api/simulations/info").json()
    assert {t["key"] for t in info["templates"]} >= {"mhs_ressort", "doppler", "onde_stationnaire"}
    new = {"course": COURSE, "name": "ressort", "meta": {"title": "Le ressort", "template": "mhs_ressort", "values": {"m": 2}}}
    assert client.put("/api/simulations", json=new).status_code == 200
    assert client.put("/api/simulations", json=new).status_code == 409                    # no silent overwrite
    moved = client.put("/api/simulations", json={**new, "name": "ressort2", "original_id": f"{COURSE}/ressort"})
    assert moved.status_code == 200 and client.get(f"/api/simulations/{COURSE}/ressort").status_code == 404
    got = client.get(f"/api/simulations/{COURSE}/ressort2").json()
    assert got["meta"]["values"]["m"] == 2 and got["template_title"] == "Masse-ressort (MHS)"
    assert [s["id"] for s in client.get(f"/api/simulations?course={COURSE}").json()["items"]] == [f"{COURSE}/ressort2"]
    page = client.post("/api/simulations/page", json=new).json()
    assert "Le ressort" in page["html"]
    shown = client.get(page["url"])
    assert shown.status_code == 200 and "Le ressort" in shown.text
    assert "sandbox allow-scripts" in shown.headers["content-security-policy"]       # not the app's policy
    assert client.get("/api/simulations/preview/nope/page.html").status_code == 404
    dl = client.post("/api/simulations/download.html", json=new)
    assert dl.status_code == 200 and "ressort.html" in dl.headers["content-disposition"]
    py = client.post("/api/simulations/script", json=new)
    assert py.status_code == 200 and "m = 2" in py.text
    assert client.post("/api/simulations/ai/prompt", json={"kind": "html", "request": "RC", "course": COURSE}).status_code == 200
    assert client.post("/api/simulations/ai/parse", json={"kind": "manim", "reply": "x"}).status_code == 422
    assert client.post("/api/simulations/ai/local", json={"kind": "html", "request": "RC"}).status_code == 409
    assert client.put("/api/simulations", json={**new, "name": "../x"}).status_code == 422
    assert client.delete(f"/api/simulations/{COURSE}/ressort2").status_code == 200
