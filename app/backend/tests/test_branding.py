"""Branding: the cégep's logo, the default theme and the sign-in welcome text, public to read, admin to change."""
import os

from fastapi.testclient import TestClient

from conftest import copy_library


def test_branding_roundtrip(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    c = TestClient(app)
    b = c.get("/api/public/branding").json()
    assert b["theme"] == "indigo" and b["logo"] is None and "CourseGen" in b["description"]
    assert c.put("/api/branding", json={"theme": "pourpre"}).status_code == 422
    b = c.put("/api/branding", json={"theme": "#123ABC", "school": "Cégep X", "description": "Bienvenue"}).json()
    assert b["theme"] == "#123ABC" and b["school"] == "Cégep X" and b["description"] == "Bienvenue"
    r = c.post("/api/branding/logo", files={"file": ("logo.png", b"\x89PNG\r\n\x1a\nxx", "image/png")})
    assert r.status_code == 200 and r.json()["logo"]
    assert c.get(r.json()["logo"]).content.startswith(b"\x89PNG")
    bad = c.post("/api/branding/logo", files={"file": ("x.svg", b"<svg onload='x'/>", "image/svg+xml")})
    assert bad.status_code == 422
