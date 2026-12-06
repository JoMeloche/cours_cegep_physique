"""Security fixes: paths in question files, programs named in the settings, figures served safely, the desktop
API against DNS rebinding, ZIP bombs, huge integer powers."""
import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from test_auth import ADMIN, _approved, csrf, env, login, new_client  # noqa: F401 - env is a fixture


# ------------------------------------------------------------------ solution.file is a file name, never a path
@pytest.mark.parametrize("bad", ["../../../../secret.txt", "/etc/passwd", "sub/x.sol.tex", "..\\x.tex", ".hidden"])
def test_solution_file_cannot_leave_the_question_folder(bad):
    from examgen.model import Question
    q = Question.from_dict("203-SN3-RE/MHS/q1", {"solution": {"mode": "manual", "file": bad}}, "Corps")
    assert q.solution_file == "q1.sol.tex"


def test_solution_file_plain_name_is_kept():
    from examgen.model import Question
    q = Question.from_dict("203-SN3-RE/MHS/q1", {"solution": {"mode": "manual", "file": "autre_nom.sol.tex"}}, "Corps")
    assert q.solution_file == "autre_nom.sol.tex"


def test_teacher_cannot_write_or_read_outside_their_bank(env):  # noqa: F811
    root, app = env
    a = new_client(app)
    login(a, *ADMIN)
    ana, _ = _approved(app, a, "Ana", "ana@cegep.test")
    secret = root / ".slides-secret"
    secret.write_text("ab" * 32)
    q = {"course": "203-SN3-RE", "topic": "MHS", "name": "evil",
         "meta": {"title": "x", "type": "developpement", "points": 1, "time_min": 1, "difficulty": 1,
                  "solution": {"mode": "manual", "file": str(secret)}},
         "body": "x", "solution_tex": "overwritten", "force": True}
    r = ana.put("/api/questions", json=q, headers=csrf(ana))
    assert r.status_code == 200, r.text
    assert secret.read_text() == "ab" * 32                       # not overwritten
    assert "ab" * 32 not in json.dumps(ana.get("/api/questions/203-SN3-RE/MHS/evil").json())


# ------------------------------------------------------------------ programs named in the settings
def test_server_ignores_program_paths_in_settings(env, monkeypatch):  # noqa: F811
    _, app = env
    from examgen import latex as LX, simulations as SM, slides as SL
    with TestClient(app):   # lifespan: LX.RESTRICTED = accounts on
        assert LX.RESTRICTED
        assert SM.find_manim({"manim_path": "/bin/sh"}) != ["/bin/sh"]
        assert SL.find_converter("/bin/sh") != "/bin/sh"
        a = new_client(app)
        login(a, *ADMIN)
        cfg = a.put("/api/config", json={"manim_path": "/bin/sh", "libreoffice_path": "/bin/sh"}, headers=csrf(a)).json()
        assert "manim_path" not in cfg and "libreoffice_path" not in cfg
    LX.RESTRICTED = False


# ------------------------------------------------------------------ figures
def test_figures_are_never_served_as_a_page(env):  # noqa: F811
    root, app = env
    a = new_client(app)
    login(a, *ADMIN)
    figs = root / "figures"
    (figs / "evil.html").write_text("<script>alert(1)</script>")
    (figs / "evil.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    r = a.get("/api/figures/evil.html")
    assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"
    assert "attachment" in r.headers["content-disposition"]
    r = a.get("/api/figures/evil.svg")
    assert r.headers["content-type"].startswith("image/svg+xml") and "sandbox" in r.headers["content-security-policy"]
    png = next(p.name for p in figs.iterdir() if p.suffix == ".png")
    assert a.get(f"/api/figures/{png}").headers["content-type"] == "image/png"


# ------------------------------------------------------------------ desktop: DNS rebinding
def test_desktop_api_refuses_foreign_host(env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("EXAMGEN_DESKTOP", "1")
    _, app = env
    c = TestClient(app)
    assert c.get("/api/courses", headers={"Host": "127.0.0.1:51234"}).status_code == 200
    assert c.get("/api/courses", headers={"Host": "localhost:51234"}).status_code == 200
    assert c.get("/api/courses", headers={"Host": "[::1]:51234"}).status_code == 200
    assert c.get("/api/courses", headers={"Host": "rebind.evil.example:51234"}).status_code == 403
    r = c.put("/api/config", json={"school": "X"},
              headers={"Host": "rebind.evil.example:51234", "Origin": "http://rebind.evil.example:51234"})
    assert r.status_code == 403


# ------------------------------------------------------------------ ZIP bombs
def test_sync_archive_refuses_zip_bomb(tmp_path, monkeypatch):
    from examgen import sync as SY
    from examgen.library import Library
    monkeypatch.setattr(SY, "MAX_UNPACKED", 1000)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"format": SY.FORMAT, "version": 1, "files": {"exams/a.yaml": 0}}))
        z.writestr("exams/a.yaml", "0" * 5000)
    with pytest.raises(SY.SyncError):
        SY.merge_archive(Library(tmp_path).ensure(), buf.getvalue())


# ------------------------------------------------------------------ expressions
@pytest.mark.parametrize("src", ["9**9**9", "n**n**n", "(9**999)**999"])
def test_huge_integer_powers_are_refused_quickly(src):
    from examgen import expr
    with pytest.raises(expr.ExprError):
        expr.evaluate(src, {"n": 9})


def test_ordinary_powers_still_work():
    from examgen import expr
    assert expr.evaluate("2**10", {}) == 1024
    assert expr.evaluate("10**(L/10)", {"L": 60.0}) == pytest.approx(1e6)
    assert expr.evaluate("x^2", {"x": 3.0}) == 9.0


# ------------------------------------------------------------------ manim: isolated renders on the server
SCENE = "from manim import *\n\nclass SimScene(Scene):\n    def construct(self):\n        self.wait(1)\n"


@pytest.fixture()
def restricted(monkeypatch):
    from examgen import latex as LX
    monkeypatch.setattr(LX, "RESTRICTED", True)
    monkeypatch.delenv("EXAMGEN_MANIM_URL", raising=False)
    monkeypatch.delenv("EXAMGEN_MANIM_LOCAL", raising=False)


def test_server_never_renders_manim_in_its_own_container(restricted, monkeypatch, tmp_path):
    from examgen import simulations as SM
    monkeypatch.setattr(SM, "find_manim", lambda cfg=None: ["manim"])
    ran = []
    monkeypatch.setattr(SM, "_local_render", lambda *a: ran.append(a) or b"video")
    assert not SM.manim_available()
    with pytest.raises(SM.SimError, match="conteneur isolé"):
        SM.render(SCENE, tmp_path / "x.mp4")
    assert not ran
    monkeypatch.setenv("EXAMGEN_MANIM_LOCAL", "1")   # the administrator's explicit, documented choice
    assert SM.manim_available() and SM.render(SCENE, tmp_path / "x.mp4").read_bytes() == b"video"


def test_server_sends_scenes_to_the_render_service(restricted, monkeypatch, tmp_path):
    """The app posts the scene to manim_worker (a real HTTP server here) and saves the MP4 it gets back."""
    import socket
    import threading
    import time
    import uvicorn
    from examgen import manim_worker, simulations as SM
    seen = []
    monkeypatch.setattr(SM, "find_manim", lambda cfg=None: ["manim"])
    monkeypatch.setattr(SM, "_local_render", lambda cmd, code, q, t: seen.append((code, q)) or b"\x00\x00\x00\x18ftypmp42")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(manim_worker.app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        monkeypatch.setenv("EXAMGEN_MANIM_URL", f"http://127.0.0.1:{port}")
        assert SM.manim_available()
        out = SM.render(SCENE, tmp_path / "v" / "preview.mp4")
        assert out.read_bytes()[4:8] == b"ftyp" and seen == [(SCENE, "draft")]
        with pytest.raises(SM.SimError, match="Import interdit"):   # checked before it leaves the app
            SM.render("import os\n" + SCENE, tmp_path / "y.mp4")
        monkeypatch.setattr(SM, "_local_render", lambda *a: (_ for _ in ()).throw(SM.SimError("NameError: Nope")))
        with pytest.raises(SM.SimError, match="NameError: Nope"):  # the worker's error comes back to the teacher
            SM.render(SCENE, tmp_path / "z.mp4")
    finally:
        server.should_exit = True
