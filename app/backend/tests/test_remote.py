"""The desktop app connected to a CourseGen server: sign in, push my work, pull it back, get colleagues' shares."""
import os
import socket
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from conftest import SRC, copy_library
from examgen import remote as RM, sync as SY
from examgen.library import Library

ADMIN = ("admin@cegep.test", "admin-password-123")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def server(tmp_path):
    root = copy_library(tmp_path / "server")
    port = _free_port()
    env = {**os.environ, "EXAM_APP_HOME": str(root), "EXAMGEN_AUTH": "1", "EXAMGEN_SEED": str(SRC),
           "EXAMGEN_ADMIN_EMAIL": ADMIN[0], "EXAMGEN_ADMIN_PASSWORD": ADMIN[1]}
    env.pop("EXAMGEN_DESKTOP", None)
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "examgen.api:app", "--port", str(port), "--log-level", "warning"],
                         env=env, cwd=os.path.dirname(os.path.dirname(__file__)))
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield url, root
    p.terminate()
    p.wait(10)


def _question(name, title):
    return {"course": "203-SN3-RE", "topic": "MHS", "name": name,
            "meta": {"title": title, "type": "developpement", "points": 20, "time_min": 10, "difficulty": 2,
                     "solution": {"mode": "none"}}, "body": f"{title}."}


def test_desktop_syncs_with_server(server, tmp_path, monkeypatch):
    url, sroot = server
    # on the server: Ana shares a question with everyone
    admin = RM.Client(url)
    admin.login(*ADMIN)
    ana = RM.Client(url)
    ana.json("GET", "/api/auth/state")
    ana.json("POST", "/api/auth/signup", {"name": "Ana", "email": "ana@cegep.test", "password": "a-good-password-1",
                                          "reason": "Je suis enseignante de physique au cégep."})
    uid = next(u["id"] for u in admin.json("GET", "/api/admin/users")["users"] if u["email"] == "ana@cegep.test")
    admin.json("POST", f"/api/admin/users/{uid}/approve", {})
    ana.login("ana@cegep.test", "a-good-password-1")
    ana.json("PUT", "/api/questions", _question("ana_onde", "Onde d'Ana"))
    ana.json("PUT", "/api/shares", {"target": "203-SN3-RE/MHS/ana_onde", "audience": "all", "user_ids": []})
    # the server already has a question of mine from the web app
    admin.json("PUT", "/api/questions", _question("du_web", "Écrite sur le web"))

    # on my computer: a question of my own, then connect
    droot = copy_library(tmp_path / "desk")
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.setenv("EXAM_APP_HOME", str(droot))
    from examgen.api import app
    d = TestClient(app)
    assert d.put("/api/questions", json=_question("de_mon_pc", "Écrite sur mon ordi")).status_code == 200
    bad = d.post("/api/remote/connect", json={"url": url, "email": ADMIN[0], "password": "faux-mot-de-passe"})
    assert bad.status_code == 502
    st = d.post("/api/remote/connect", json={"url": url, "email": ADMIN[0], "password": ADMIN[1]}).json()
    assert st["connected"] and not st["last_error"], st
    assert "password" not in (droot / RM.STATE_FILE).read_text()
    # both ways
    assert (sroot / "questions/203-SN3-RE/MHS/de_mon_pc.yaml").is_file()
    assert (droot / "questions/203-SN3-RE/MHS/du_web.yaml").is_file()
    # colleagues' bank on the desktop
    assert [c["name"] for c in st["colleagues"]] == ["Ana"]
    info = d.get("/api/sources", params={"course": "203-SN3-RE"}).json()
    assert info["sources"][2]["available"] and info["teachers"][0]["name"] == "Ana"
    got = d.get("/api/questions", params={"course": "203-SN3-RE", "origin": "colleagues"}).json()["items"]
    assert [q["title"] for q in got] == ["Onde d'Ana"]
    assert d.post("/api/remote/disconnect").json()["connected"] is False


def test_merge_keeps_the_newer_version(tmp_path):
    a = Library(copy_library(tmp_path / "a"))
    b = Library(copy_library(tmp_path / "b"))
    q = a.questions("203-SN3-RE", "MHS")[0]
    f = a.questions_dir / q.course / q.topic / f"{q.name}.tex"
    f.write_text("nouvelle version", encoding="utf-8")
    rep = SY.merge_archive(b, SY.build_archive(a))
    assert rep["updated"] == 1 and (b.questions_dir / q.course / q.topic / f"{q.name}.tex").read_text() == "nouvelle version"
    assert b.question_history(q.id)   # the replaced version is kept
    # an older copy never overwrites a newer one
    os.utime(f, (0, 400_000_000))
    assert SY.merge_archive(b, SY.build_archive(a))["updated"] == 0
