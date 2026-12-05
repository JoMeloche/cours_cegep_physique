"""The three banks: integrated (starter bank, unchanged), mine (created or modified), colleagues (shared)."""
import os

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import sources as SRC
from examgen.library import Library


@pytest.fixture()
def lib(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    return Library(root)


def test_unchanged_starter_question_is_integrated_and_an_edit_makes_it_mine(lib):
    q = lib.questions("203-SN3-RE", "MHS")[0]
    assert SRC.origin_of(lib, q) == "integrated"
    tex = lib.questions_dir / q.course / q.topic / f"{q.name}.tex"
    tex.write_text(tex.read_text(encoding="utf-8") + "\n% modifiée\n", encoding="utf-8")
    lib.reload()
    assert SRC.origin_of(lib, lib.get(q.id)) == "mine"


def test_new_question_is_mine_and_views_filter_the_draw(lib):
    src = lib.questions("203-SN3-RE", "MHS")[0]
    d = lib.questions_dir / src.course / src.topic
    for ext in (".yaml", ".tex"):
        (d / f"zz_maison{ext}").write_bytes((d / f"{src.name}{ext}").read_bytes())
    lib.reload()
    mine_only = SRC.SourceView(lib, SRC.Sources(integrated=False, mine=True))
    assert [q.name for q in mine_only.questions("203-SN3-RE", "MHS")] == ["zz_maison"]
    integrated = SRC.SourceView(lib, SRC.Sources(integrated=True, mine=False))
    names = {q.name for q in integrated.questions("203-SN3-RE", "MHS")}
    assert "zz_maison" not in names and src.name in names
    # any question can still be fetched by id (locked questions keep working)
    assert mine_only.get(src.id).id == src.id


def test_sources_endpoint_and_origin_filter(tmp_path, monkeypatch):
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    c = TestClient(app)
    info = c.get("/api/sources", params={"course": "203-SN3-RE"}).json()
    by = {s["key"]: s for s in info["sources"]}
    assert by["integrated"]["count"] > 0 and by["mine"]["count"] == 0
    assert "IA" in by["integrated"]["description"]
    items = c.get("/api/questions", params={"course": "203-SN3-RE", "origin": "mine"}).json()["items"]
    assert items == []
    plan = c.post("/api/exams/plan", json={"course": "203-SN3-RE", "exam_number": 1, "date": "2026-10-01",
                                           "n_versions": 1, "sources": {"integrated": False, "mine": True}}).json()
    assert all(not v["placed"] for v in plan["versions"]) or plan.get("warnings")
