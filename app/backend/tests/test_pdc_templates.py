"""Modèles de plan de cours: one per cégep, editable, shared as a file."""
import json
import os
import shutil

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import pdc_templates as PT
from examgen.plan_cours import fill

HAS_TEX = bool(shutil.which("pdflatex"))


def _png() -> bytes:
    """A valid 8x8 red PNG."""
    import struct
    import zlib

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * 8 for _ in range(8))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


PNG = _png()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    copy_library(root)
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_fill_placeholders():
    v = {"cours": "203-NYC-05", "cegep": "Cégep A & B"}
    assert fill("{cours} – 100 % {page}", v) == r"203-NYC-05 – 100 \% \thepage{}"
    assert fill("{cegep}", v) == r"Cégep A \& B"
    assert fill("{inconnu}", v) == r"\{inconnu\}"
    assert fill(r"\textbf{x} {cours}", v, latex=True) == r"\textbf{x} 203-NYC-05"


def test_template_validation():
    with pytest.raises(PT.TemplateError):
        PT.Template.from_dict("x", {"accent": "bleu"})
    with pytest.raises(PT.TemplateError):
        PT.Template.from_dict("x", {"sections": [{"kind": "nope"}]})
    t = PT.Template.from_dict("x", {"sections": [{"kind": "text", "title": "PIEA", "text": ""}]})
    assert any("vide" in p for p in t.problems())
    assert PT.Template.from_dict("x", t.to_dict()).to_dict() == t.to_dict()


def test_crud_default_export_import(client, tmp_path):
    r = client.get("/api/pdc-modeles").json()
    assert r["default"] == "defaut" and r["templates"][0]["builtin"]
    assert client.put("/api/pdc-modeles/defaut", json={}).status_code == 422

    t = client.post("/api/pdc-modeles", json={"name": "Cégep de Sainte-Foy"}).json()
    assert t["id"] == "cegep-de-sainte-foy" and not t["builtin"]
    t.update(accent="1F4E79", title_style="bandeau", department="Département de physique",
             sections=t["sections"] + [{"kind": "text", "title": "PIEA", "text": "Article 5.2 : {cours}"}])
    saved = client.put(f"/api/pdc-modeles/{t['id']}", json=t).json()
    assert saved["accent"] == "1F4E79" and saved["sections"][-1]["title"] == "PIEA"
    assert client.post(f"/api/pdc-modeles/{t['id']}/default").json()["default"] == t["id"]
    assert client.get("/api/pdc-modeles").json()["default"] == t["id"]

    # logo travels inside the exported file
    client.post("/api/figures", files={"file": ("logo_sf.png", PNG, "image/png")})
    client.put(f"/api/pdc-modeles/{t['id']}", json={**saved, "logo": "logo_sf.png"})
    exp = client.get(f"/api/pdc-modeles/{t['id']}/export")
    assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
    d = json.loads(exp.content)
    assert d["format"] == PT.EXPORT_FORMAT and d["logo"]["name"] == "logo_sf.png"
    imp = client.post("/api/pdc-modeles/import", files={"file": ("m.json", exp.content, "application/json")}).json()
    assert imp["id"] == "cegep-de-sainte-foy-2" and imp["logo"] == "logo_sf.png"  # same bytes: same file
    bad = client.post("/api/pdc-modeles/import", files={"file": ("m.json", b"{}", "application/json")})
    assert bad.status_code == 422

    assert client.delete(f"/api/pdc-modeles/{t['id']}").json()["ok"]
    assert client.get("/api/pdc-modeles").json()["default"] == "defaut"


def test_store_logo_never_overwrites(tmp_path):
    (tmp_path / "logo.png").write_bytes(b"other")
    assert PT._store_logo(tmp_path, "logo.png", PNG) == "logo-2.png"
    assert PT._store_logo(tmp_path, "logo.png", PNG) == "logo-2.png"
    assert (tmp_path / "logo.png").read_bytes() == b"other"


@pytest.mark.skipif(not HAS_TEX, reason="pdflatex absent")
@pytest.mark.parametrize("layout", [
    {"title_style": "centre", "logo_position": "titre", "info_style": "ligne"},
    {"title_style": "gauche", "logo_position": "gauche", "info_style": "tableau", "margin": 3},
    {"title_style": "bandeau", "logo_position": "entete", "font_size": 10},
    {"title_style": "bandeau", "logo_position": "gauche", "info_style": "tableau", "font_size": 12},
])
def test_pdf_with_each_layout(client, layout):
    client.post("/api/figures", files={"file": ("logo_sf.png", PNG, "image/png")})
    t = client.post("/api/pdc-modeles", json={"name": "Cégep test"}).json()
    t.update(layout, logo="logo_sf.png", accent="8B0000", department="Physique & génie",
             header_right="{session} · page {page} de {pages}", intro="Bienvenue dans {titre} !",
             preamble=r"\usepackage{amssymb}",
             sections=[{"kind": "contacts"}, {"kind": "evaluations", "title": "Évaluation (PIEA, art. 4)"},
                       {"kind": "calendar", "newpage": True},
                       {"kind": "text", "title": "Politique institutionnelle", "text": "- 10 % pour le français\n- {cegep}"},
                       {"kind": "latex", "title": "", "text": r"\begin{center}$\checkmark$ {cours}\end{center}"},
                       {"kind": "policies", "enabled": False}])
    client.put(f"/api/pdc-modeles/{t['id']}", json=t)
    info = client.get("/api/plans-de-cours/203-SN3-RE").json()
    info["template"] = t["id"]
    info["evaluations"] = [{"label": "Examen 1", "weight": 100, "ref": "exam:1"}]
    client.put("/api/plans-de-cours/203-SN3-RE", json=info)
    r = client.post("/api/plans-de-cours/203-SN3-RE/pdf", json={"plan": "A26-g2"})
    assert r.status_code == 200, r.text
    assert r.json()["template"] == t["id"] and not any("Logo" in p for p in r.json()["problems"])
    # an unsaved modèle previews without being saved
    r = client.post("/api/plans-de-cours/203-SN3-RE/pdf", json={"plan": "A26-g2", "template": {**t, "accent": "006400"}})
    assert r.status_code == 200, r.text
