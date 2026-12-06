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
    monkeypatch.delenv("EXAMGEN_SANDBOX_URL", raising=False)
    monkeypatch.delenv("EXAMGEN_SANDBOX_LOCAL", raising=False)
    _forget_health(monkeypatch)


def _forget_health(monkeypatch):
    from examgen import sandbox
    monkeypatch.setattr(sandbox, "_health", {"at": 0.0, "ok": False})


def test_server_never_renders_manim_in_its_own_container(restricted, monkeypatch, tmp_path):
    from examgen import simulations as SM
    monkeypatch.setattr(SM, "find_manim", lambda cfg=None: ["manim"])
    ran = []
    monkeypatch.setattr(SM, "_local_render", lambda *a: ran.append(a) or b"video")
    assert not SM.manim_available()
    with pytest.raises(SM.SimError, match="conteneur isolé"):
        SM.render(SCENE, tmp_path / "x.mp4")
    assert not ran
    monkeypatch.setenv("EXAMGEN_SANDBOX_LOCAL", "1")   # the administrator's explicit, documented choice
    assert SM.manim_available() and SM.render(SCENE, tmp_path / "x.mp4").read_bytes() == b"video"


@pytest.fixture()
def worker(monkeypatch):
    """sandbox_worker on a real HTTP port, and the app pointed at it."""
    import socket
    import threading
    import time
    import uvicorn
    from examgen import sandbox_worker
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(sandbox_worker.app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    monkeypatch.setenv("EXAMGEN_SANDBOX_URL", f"http://127.0.0.1:{port}")
    yield port
    server.should_exit = True


def test_server_sends_scenes_to_the_isolated_service(restricted, worker, monkeypatch, tmp_path):
    """The app posts the scene to sandbox_worker and saves the MP4 it gets back."""
    from examgen import simulations as SM
    seen = []
    monkeypatch.setattr(SM, "find_manim", lambda cfg=None: ["manim"])
    monkeypatch.setattr(SM, "_local_render", lambda cmd, code, q, t: seen.append((code, q)) or b"\x00\x00\x00\x18ftypmp42")
    assert SM.manim_available()
    out = SM.render(SCENE, tmp_path / "v" / "preview.mp4")
    assert out.read_bytes()[4:8] == b"ftyp" and seen == [(SCENE, "draft")]
    with pytest.raises(SM.SimError, match="Import interdit"):   # checked before it leaves the app
        SM.render("import os\n" + SCENE, tmp_path / "y.mp4")
    monkeypatch.setattr(SM, "_local_render", lambda *a: (_ for _ in ()).throw(SM.SimError("NameError: Nope")))
    with pytest.raises(SM.SimError, match="NameError: Nope"):  # the worker's error comes back to the teacher
        SM.render(SCENE, tmp_path / "z.mp4")


def _dead_port() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]   # closed when the block ends: nothing answers there


def test_server_with_its_isolated_service_down_says_what_to_do(restricted, monkeypatch, tmp_path):
    """« Name or service not known »: the isolation container is not running. The server never falls back to a
    local render, says how to start it, and the AI is not asked to « fix » a scene that may be fine."""
    from examgen import simulations as SM
    monkeypatch.setenv("EXAMGEN_SANDBOX_URL", "http://isolation.invalid:8770")
    monkeypatch.setattr(SM, "find_manim", lambda cfg=None: ["manim"])
    ran = []
    monkeypatch.setattr(SM, "_local_render", lambda *a: ran.append(a) or b"video")
    why = SM.manim_unavailable_reason()
    assert not SM.manim_available() and "docker compose up -d" in why and "isolation" in why
    with pytest.raises(SM.RenderUnavailable, match="docker compose"):
        SM.render(SCENE, tmp_path / "x.mp4")
    assert not ran
    asked = []
    out = SM.generate(lambda p: asked.append(p) or f"```python\n{SCENE}```", "manim", "",
                      first_reply=f"```python\n{SCENE}```", preview=tmp_path / "p.mp4")
    assert not asked and out.attempts == 1 and not out.errors   # scene kept, no AI round trip; the UI says why
    from examgen import sandbox
    monkeypatch.setattr(sandbox, "_health", {"at": 1e18, "ok": True})   # answered /health, then went away
    out = SM.generate(lambda p: asked.append(p) or "", "manim", "", first_reply=f"```python\n{SCENE}```",
                      preview=tmp_path / "p.mp4")
    assert not asked and "docker compose" in out.errors[0] and not ran


def test_desktop_renders_locally_when_the_isolated_service_is_down(monkeypatch, tmp_path):
    """The desktop app or a single-user server with EXAMGEN_SANDBOX_URL left over: render here instead."""
    from examgen import latex as LX, simulations as SM
    monkeypatch.setattr(LX, "RESTRICTED", False)
    _forget_health(monkeypatch)
    monkeypatch.setenv("EXAMGEN_SANDBOX_URL", f"http://127.0.0.1:{_dead_port()}")
    monkeypatch.setattr(SM, "find_manim", lambda cfg=None: ["manim"])
    monkeypatch.setattr(SM, "_local_render", lambda *a: b"video")
    assert SM.manim_available() and SM.render(SCENE, tmp_path / "x.mp4").read_bytes() == b"video"
    from examgen import sandbox
    monkeypatch.setattr(sandbox, "_health", {"at": 1e18, "ok": True})   # it answered /health, then went away
    assert SM.render(SCENE, tmp_path / "y.mp4").read_bytes() == b"video"


# ------------------------------------------------------------------ LibreOffice: isolated conversions on the server
def _odt(text: str) -> bytes:
    import io as _io
    buf = _io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/vnd.oasis.opendocument.text")
        z.writestr("META-INF/manifest.xml", '<?xml version="1.0"?><manifest:manifest xmlns:manifest="urn:oasis:names:'
                   'tc:opendocument:xmlns:manifest:1.0"><manifest:file-entry manifest:full-path="/" manifest:media-type='
                   '"application/vnd.oasis.opendocument.text"/><manifest:file-entry manifest:full-path="content.xml" '
                   'manifest:media-type="text/xml"/></manifest:manifest>')
        z.writestr("content.xml", '<?xml version="1.0"?><office:document-content xmlns:office="urn:oasis:names:tc:'
                   'opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
                   f'office:version="1.2"><office:body><office:text><text:p>{text}</text:p></office:text></office:body>'
                   '</office:document-content>')
    return buf.getvalue()


def test_server_never_runs_libreoffice_in_its_own_container(restricted, monkeypatch, tmp_path):
    from examgen import doc_import as DI, slides as SL
    called = []
    monkeypatch.setattr(SL, "convert_locally", lambda *a, **k: called.append(a))
    src = tmp_path / "cours.odp"
    src.write_bytes(b"x")
    assert not SL.converter_available()
    with pytest.raises(SL.SlidesError, match="conteneur isolé"):
        SL.convert_to_pdf(src, tmp_path / "cours.pdf")
    with pytest.raises(DI.ImportError_):
        DI._office_text("notes.odt", b"x")
    assert not called


@pytest.mark.skipif(not __import__("examgen.slides", fromlist=["x"]).find_converter(), reason="LibreOffice absent")
def test_server_converts_documents_in_the_isolated_service(restricted, worker, tmp_path):
    from examgen import doc_import as DI, slides as SL
    assert SL.converter_available()
    assert "Bonjour pendule" in DI._office_text("notes.odt", _odt("Bonjour pendule"))
    src = tmp_path / "notes.odt"
    src.write_bytes(_odt("Diapo"))
    assert SL.convert_to_pdf(src, tmp_path / "notes.pdf").read_bytes()[:5] == b"%PDF-"


# ------------------------------------------------------------------ student links expire with the échéancier
def test_student_links_expire_after_the_last_date(tmp_path):
    import datetime as dt
    from examgen import slides as SL
    end = dt.date(2026, 12, 20)
    tok = SL.public_token(tmp_path, 3, "203-SN3-RE", "cours1.pdf", end)
    assert tok.startswith("20261220-")
    assert SL.check_token(tmp_path, 3, "203-SN3-RE", "cours1.pdf", tok, today=end)
    assert not SL.check_token(tmp_path, 3, "203-SN3-RE", "cours1.pdf", tok, today=end + dt.timedelta(days=1))
    forged = "20991231-" + tok.split("-", 1)[1]   # the date is signed: it cannot be pushed back
    assert not SL.check_token(tmp_path, 3, "203-SN3-RE", "cours1.pdf", forged, today=end)
    assert not SL.check_token(tmp_path, 3, "203-SN3-RE", "autre.pdf", tok, today=end)
    legacy = SL.public_token(tmp_path, 3, "203-SN3-RE", "cours1.pdf")   # links handed out before this version
    assert SL.check_token(tmp_path, 3, "203-SN3-RE", "cours1.pdf", legacy)


def test_link_expiry_is_the_last_date_of_the_echeancier():
    import datetime as dt
    from examgen.api import link_expiry
    from examgen.planner import Calendar
    cal = Calendar(code="A26", title="A26", start=dt.date(2026, 8, 24), end=dt.date(2026, 12, 9),
                   finals_start=dt.date(2026, 12, 10), finals_end=dt.date(2026, 12, 18))
    assert link_expiry(cal) == dt.date(2026, 12, 18)
    cal.finals_end = None
    assert link_expiry(cal) == dt.date(2026, 12, 9)


# ------------------------------------------------------------------ desktop: links opened outside the window
def test_desktop_opens_only_safe_links(monkeypatch, tmp_path):
    import sys
    import webbrowser
    from examgen import opener
    lib = tmp_path / "lib"
    (lib / "diapos").mkdir(parents=True)
    monkeypatch.setenv("EXAM_APP_HOME", str(lib))
    monkeypatch.setattr(opener, "_library_dirs", lambda: [str(lib.resolve())])
    monkeypatch.setattr(opener.platform, "system", lambda: "Linux")
    calls = []
    monkeypatch.setattr(opener.subprocess, "Popen", lambda cmd, **kw: calls.append(cmd))
    opener.install_webbrowser_hook()
    try:
        slide = (lib / "diapos" / "cours 1.pdf").as_uri()
        for ok in ("https://moodle.cegep.test/x", "http://127.0.0.1:9/api/previews/a.pdf", "mailto:a@b.c", slide):
            assert webbrowser.open(ok), ok
        for bad in ("file:///etc/passwd", (tmp_path / "x.desktop").as_uri(), "smb://evil/share",
                    "javascript:alert(1)", "ms-msdt:/id", f"file://{lib}/../x.sh", "file://evil.example/x"):
            assert not webbrowser.open(bad), bad
    finally:
        import importlib
        importlib.reload(sys.modules["webbrowser"])
    assert [c[1] for c in calls] == ["https://moodle.cegep.test/x", "http://127.0.0.1:9/api/previews/a.pdf",
                                     "mailto:a@b.c", slide]


# ------------------------------------------------------------------ CSV exports opened in Excel
def test_csv_exports_never_carry_formulas():
    import csv
    import io
    from examgen import csvsafe
    buf = io.StringIO()
    csvsafe.writer(buf, delimiter=";").writerow(['=HYPERLINK("http://x")', "+1+1", "@SUM(A1)", "-2,5", "-", "Tremblay"])
    row = next(csv.reader(io.StringIO(buf.getvalue()), delimiter=";"))
    assert row == ["'=HYPERLINK(\"http://x\")", "'+1+1", "'@SUM(A1)", "-2,5", "-", "Tremblay"]
    assert [csvsafe.unquote(v) for v in row][:3] == ['=HYPERLINK("http://x")', "+1+1", "@SUM(A1)"]


def test_omnivox_export_neutralises_a_formula_in_a_name(monkeypatch):
    from examgen import results as R
    rows = [{"da": "1234567", "last": "=cmd|' /C calc'!A0", "first": "Ana", "group": "01", "note": "85,5"}]
    monkeypatch.setattr(R, "omnivox_rows", lambda rs, **kw: rows)
    out = R.omnivox_csv({"kind": "exam"})
    assert "'=cmd" in out and "85,5" in out


def test_seed_root_in_a_shallow_install(monkeypatch, tmp_path):
    """Docker installs the package at /app/examgen: three parents only (IndexError made /api/questions fail)."""
    from examgen import sources as SRC
    (tmp_path / "questions").mkdir()
    monkeypatch.setattr(SRC, "__file__", "/app/examgen/sources.py")
    monkeypatch.setenv("EXAMGEN_SEED", str(tmp_path))
    assert SRC.seed_root() == tmp_path
    monkeypatch.delenv("EXAMGEN_SEED")
    assert SRC.seed_root() is None or SRC.seed_root().is_dir()
