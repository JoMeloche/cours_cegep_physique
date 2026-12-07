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


def _old_copy(lib, q, text="% ancienne version de la banque intégrée\n"):
    """Turn a starter question into an « older version » the library remembers having been shipped."""
    import json
    tex = lib.questions_dir / q.course / q.topic / f"{q.name}.tex"
    tex.write_text(tex.read_text(encoding="utf-8") + text, encoding="utf-8")
    key = f"questions/{q.course}/{q.topic}/{q.name}.tex"
    (lib.root / SRC.SEEN_FILE).write_text(json.dumps({key: [SRC.content_hash(tex.name, tex.read_bytes())]}),
                                          encoding="utf-8")
    lib.reload()
    return tex


def test_untouched_older_starter_copies_go_back_to_the_integrated_bank(lib):
    a, b = lib.questions("203-SN3-RE", "MHS")[:2]
    seed = SRC.seed_root()
    old = _old_copy(lib, a)
    edited = lib.questions_dir / b.course / b.topic / f"{b.name}.tex"
    edited.write_text(edited.read_text(encoding="utf-8") + "% ma modification\n", encoding="utf-8")
    lib.reload()
    assert SRC.counts(lib, lib.questions("203-SN3-RE"))["mine"] == 2
    assert SRC.upgrade_starter_copies(lib) == 1
    assert old.read_bytes() == (seed / "questions" / a.course / a.topic / old.name).read_bytes()
    assert SRC.origin_of(lib, lib.get(a.id)) == "integrated"
    assert SRC.origin_of(lib, lib.get(b.id)) == "mine"         # the teacher's edit is kept
    assert "% ma modification" in edited.read_text(encoding="utf-8")
    assert any((lib.history_dir / a.id).iterdir())             # the older version stays in the history
    assert SRC.upgrade_starter_copies(lib) == 0
    # the library now remembers the current starter versions too
    key = f"questions/{a.course}/{a.topic}/{old.name}"
    assert SRC.content_hash(old.name, old.read_bytes()) in SRC.known_versions(lib.root)[key]


def test_windows_line_endings_stay_integrated(lib):
    q = lib.questions("203-SN3-RE", "MHS")[0]
    tex = lib.questions_dir / q.course / q.topic / f"{q.name}.tex"
    tex.write_bytes(tex.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    lib.reload()
    assert SRC.origin_of(lib, lib.get(q.id)) == "integrated"


def test_shipped_history_knows_the_starter_bank():
    hist = SRC._shipped_history()
    assert len(hist) > 1000
    seed = SRC.seed_root()
    sample = sorted((seed / "questions" / "203-SN3-RE").glob("*/*.yaml"))[:20]
    for f in sample:
        key = f.relative_to(seed).as_posix()
        assert key in hist


def test_opening_an_older_library_moves_untouched_copies_to_the_integrated_bank(tmp_path, monkeypatch):
    """A library seeded by an older version: its untouched copies count in the integrated bank, not in « Ma banque »."""
    root = copy_library(tmp_path / "lib")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    old = Library(root)
    q = old.questions("203-SN3-RE", "MHS")[0]
    _old_copy(old, q)
    from examgen import api
    api._libs.pop(root, None)
    c = TestClient(api.app)
    info = c.get("/api/sources", params={"course": "203-SN3-RE"}).json()
    by = {s["key"]: s["count"] for s in info["sources"]}
    assert by["mine"] == 0 and by["integrated"] > 0
