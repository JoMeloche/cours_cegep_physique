"""The trash (corbeille): deleting moves things aside, « Annuler » and the Corbeille page put them back."""
import datetime as dt
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import corbeille as CB


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    copy_library(root)
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_store_put_restore_conflict_purge(tmp_path):
    root, out = tmp_path / "lib", tmp_path / "out"
    (root / "a").mkdir(parents=True)
    (root / "a" / "x.yaml").write_text("x", encoding="utf-8")
    (out / "doc").mkdir(parents=True)
    (out / "doc" / "v1.pdf").write_bytes(b"%PDF")
    t = CB.Trash(root, {"root": root, "exports": out})
    tid = t.put("exam", "Examen", [("root", root / "a" / "x.yaml"), ("exports", out / "doc")])
    assert tid and not (root / "a" / "x.yaml").exists() and not (out / "doc").exists()
    assert t.put("exam", "rien", [("root", root / "nope")]) is None
    [item] = t.items()
    assert item["id"] == tid and item["label"] == "Examen" and item["size"] == 5 and item["expires_at"]
    (root / "a" / "x.yaml").write_text("new", encoding="utf-8")       # recreated meanwhile
    with pytest.raises(CB.Conflict):
        t.restore(tid)
    t.restore(tid, overwrite=True)                                    # the newer one goes to the trash instead
    assert (root / "a" / "x.yaml").read_text(encoding="utf-8") == "x" and (out / "doc" / "v1.pdf").is_file()
    [replaced] = t.items()
    assert "(remplacé)" in replaced["label"]
    with pytest.raises(KeyError):
        t.restore("../../etc")
    with pytest.raises(CB.TrashError):                                # nothing outside the base folders
        t.put("exam", "x", [("root", tmp_path)])
    assert t.purge() == 1 and t.items() == []


def test_old_items_expire(tmp_path):
    (tmp_path / "f.txt").write_text("x", encoding="utf-8")
    t = CB.Trash(tmp_path, {"root": tmp_path})
    tid = t.put("lab", "Labo", [("root", tmp_path / "f.txt")])
    meta = t.dir / tid / "meta.json"
    m = json.loads(meta.read_text(encoding="utf-8"))
    m["deleted_at"] = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=CB.KEEP_DAYS + 1)).isoformat()
    meta.write_text(json.dumps(m), encoding="utf-8")
    assert t.items() == [] and not (t.dir / tid).exists()


def test_meta_cannot_point_outside(tmp_path):
    (tmp_path / "f.txt").write_text("x", encoding="utf-8")
    t = CB.Trash(tmp_path, {"root": tmp_path})
    tid = t.put("lab", "Labo", [("root", tmp_path / "f.txt")])
    meta = t.dir / tid / "meta.json"
    m = json.loads(meta.read_text(encoding="utf-8"))
    m["files"][0]["rel"] = "../evil.txt"
    meta.write_text(json.dumps(m), encoding="utf-8")
    with pytest.raises(CB.TrashError):
        t.restore(tid)


def test_api_exam_structure_calendar_plan_quiz(client):
    r = client.delete("/api/exams/203-SN3-RE/1").json()
    assert r["deleted"] and r["trash_id"] and "1" not in [str(n) for n in r["exams"]]
    assert client.post(f"/api/corbeille/{r['trash_id']}/restore").status_code == 200
    assert (Path(os.environ["EXAM_APP_HOME"]) / "exams" / "203-SN3-RE" / "examen_1.yaml").is_file()

    # a quiz linked to a class of the échéancier: restoring it links it back
    q = {"title": "Préparation", "questions": ["203-SN3-RE/Battements/c_bat_cire"], "attach": {"plan": "A26-g2", "session": 2}}
    assert client.put("/api/quizzes/203-SN3-RE/prep-x", json=q).status_code == 200
    linked = lambda: [s.get("quiz") for s in client.get("/api/plans/203-SN3-RE/A26-g2").json()["sessions"]]  # noqa: E731
    assert "prep-x" in linked()
    rq = client.delete("/api/quizzes/203-SN3-RE/prep-x").json()
    assert rq["trash_id"] and "prep-x" not in linked()
    rp = client.delete("/api/plans/203-SN3-RE/A26-g2").json()
    assert rp["deleted"] and client.get("/api/plans/203-SN3-RE/A26-g2").status_code == 404
    assert client.delete("/api/calendars/A26").json()["trash_id"]   # no plan uses it any more

    items = client.get("/api/corbeille").json()["items"]
    assert [i["kind"] for i in items] == ["calendar", "plan", "quiz"]   # newest first
    for tid in (items[0]["id"], rp["trash_id"], rq["trash_id"]):
        assert client.post(f"/api/corbeille/{tid}/restore").status_code == 200
    assert "prep-x" in linked()
    assert client.get("/api/corbeille").json()["items"] == []
    assert client.post(f"/api/corbeille/{rq['trash_id']}/restore").status_code == 404


def test_api_restore_conflict_and_purge(client):
    r = client.delete("/api/calendars/A26")
    assert r.status_code == 409                      # still used by a plan: nothing moves
    tid = client.delete("/api/exams/203-SN3-RE/1").json()["trash_id"]
    ed = client.get("/api/exams/203-SN3-RE/2").json()
    assert client.put("/api/exams/203-SN3-RE/1", json={**ed, "number": 1}).status_code == 200
    assert client.post(f"/api/corbeille/{tid}/restore").status_code == 409
    assert client.post(f"/api/corbeille/{tid}/restore", json={"overwrite": True}).status_code == 200
    tid2 = client.get("/api/corbeille").json()["items"][0]["id"]   # the replaced one
    assert client.delete(f"/api/corbeille/{tid2}").json() == {"deleted": 1}
    client.delete("/api/exams/203-SN3-RE/1")
    assert client.delete("/api/corbeille").json()["deleted"] >= 1
    assert client.get("/api/corbeille").json()["items"] == []
