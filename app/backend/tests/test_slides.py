"""Slides of each class: upload, PDF conversion, teacher and student links, Moodle, course packs."""
import io
import os
import shutil
import tarfile
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import ics as ICS
from examgen import planner as PL
from examgen import slides as SL

C, P = "203-SN3-RE", "A26-g2"
FAKE_PDF = b"%PDF-1.4\n% fake slides\n%%EOF\n"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    copy_library(root)
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.setenv("EXAMGEN_PUBLIC_URL", "https://cours.example.org")
    os.environ["EXAM_APP_HOME"] = str(root)

    def fake_convert(src, out, converter=None):
        Path(out).write_bytes(FAKE_PDF)
        return Path(out)
    monkeypatch.setattr(SL, "convert_to_pdf", fake_convert)
    from examgen.api import app
    c = TestClient(app)
    c.root = root
    return c


def upload(client, name, data=b"PK\x03\x04 fake pptx", course=C, **form):
    return client.post(f"/api/slides/{course}", files={"file": (name, data)}, data={k: str(v) for k, v in form.items()})


def first_theory(plan):
    return next(i for i, s in enumerate(plan["sessions"]) if s["kind"] == "theorie")


def test_names_and_session_fields():
    assert SL.safe_name("Cours 3 – Les ondes été.PPTX") == "Cours 3 - Les ondes ete.pptx"
    assert SL.safe_name("../../etc/x.pdf") == "x.pdf"
    with pytest.raises(SL.SlidesError):
        SL.safe_name("virus.exe")
    with pytest.raises(SL.SlidesError):
        SL.check_name("../x.pdf")
    s = PL.Session.from_dict({"kind": "theorie", "slides": "c3.pptx", "slides_pdf": "c3.pdf"})
    assert (s.slides, s.slides_pdf) == ("c3.pptx", "c3.pdf") and s.to_dict()["slides"] == "c3.pptx"
    assert "slides" not in s.extra
    with pytest.raises(PL.PlanError):
        PL.Session.from_dict({"slides": "../../secret.pptx"})


def test_upload_converts_and_links(client, in_session):
    r = upload(client, "Cours 1.pptx").json()
    assert r == {"slides": "Cours 1.pptx", "slides_pdf": "Cours 1.pdf", "converted": True, "warning": None}
    assert (client.root / "slides" / C / "Cours 1.pptx").is_file()
    assert client.get(f"/api/slides/{C}/Cours 1.pdf").content == FAKE_PDF
    assert "attachment" in client.get(f"/api/slides/{C}/Cours 1.pptx").headers["content-disposition"]
    assert upload(client, "x.exe").status_code == 422

    plan = client.get(f"/api/plans/{C}/{P}").json()
    i = first_theory(plan)
    plan["sessions"][i].update(slides=r["slides"], slides_pdf=r["slides_pdf"])
    assert client.put(f"/api/plans/{C}/{P}", json=plan).status_code == 200
    assert client.get(f"/api/plans/{C}/{P}").json()["sessions"][i]["slides"] == "Cours 1.pptx"
    sch = client.post("/api/plans/schedule", json={"plan": plan}).json()
    assert any(row["slides_pdf"] == "Cours 1.pdf" for row in sch["rows"])

    # students: the signed public link to the PDF, opened without an account
    student = client.get(f"/api/plans/{C}/{P}/calendar.ics").text.replace("\r\n ", "")
    url = next(line[4:] for line in student.split("\r\n") if line.startswith("URL:"))
    assert url.startswith("https://cours.example.org/api/public/slides/0/") and url.endswith("Cours%201.pdf")
    path = urlsplit(url).path
    assert client.get(path).content == FAKE_PDF
    assert client.get(path.replace(".pdf", ".pptx")).status_code == 404        # never the presentation
    assert client.get(path.replace("/0/", "/0/x", 1)).status_code == 404
    bad = path.split("/")
    bad[-2] = "0" * 32
    assert client.get("/".join(bad)).status_code == 404                       # wrong signature
    # teacher: the presentation
    teacher = client.get(f"/api/plans/{C}/{P}/calendar.ics?version=enseignant").text.replace("\r\n ", "")
    assert "URL:https://cours.example.org/api/slides/203-SN3-RE/Cours%201.pptx" in teacher
    assert "Diapositives (PowerPoint)" in teacher


def test_manual_pdf_and_failed_conversion(client, monkeypatch):
    def broken(src, out, converter=None):
        raise SL.SlidesError("LibreOffice est introuvable")
    monkeypatch.setattr(SL, "convert_to_pdf", broken)
    r = upload(client, "c2.pptx").json()
    assert r["slides"] == "c2.pptx" and r["slides_pdf"] is None and "LibreOffice" in r["warning"]
    r = upload(client, "c2.pdf", FAKE_PDF).json()
    assert r == {"slides": None, "slides_pdf": "c2.pdf", "converted": False, "warning": None}
    assert client.post(f"/api/slides/{C}/c2.pptx/convert").status_code == 422


def test_ics_and_tex_links_without_public_url():
    cal = PL.Calendar.from_dict("A26", {"start": "2026-08-20", "end": "2026-12-11"})
    plan = PL.CoursePlan.from_dict(C, P, {"calendar": "A26", "meetings": [{"day": "lundi", "kind": "theorie"}],
                                          "sessions": [{"kind": "theorie", "topics": ["MHS"], "slides_pdf": "c1.pdf"}]})
    link = lambda s: ("https://x.org/a%20b.pdf", "Diapositives (PDF)") if s.slides_pdf else None  # noqa: E731
    tex = PL.plan_tex(cal, plan, "A26", slide_link=link)
    assert r"\href{https://x.org/a\%20b.pdf}" in tex and "hyperref" in tex
    body = ICS.plan_ics(cal, plan, slide_link=link)
    assert "URL:https://x.org/a%20b.pdf" in body
    assert "URL:" not in ICS.plan_ics(cal, plan)


def test_moodle_gets_the_pdfs(client):
    r = upload(client, "Cours 1.pptx").json()
    plan = client.get(f"/api/plans/{C}/{P}").json()
    i = first_theory(plan)
    plan["sessions"][i].update(slides=r["slides"], slides_pdf=r["slides_pdf"])
    j = next(k for k, s in enumerate(plan["sessions"]) if k > i and s["kind"] == "theorie")
    plan["sessions"][j]["slides"] = "sans_pdf.pptx"
    d = client.post("/api/plans/moodle-course", json={"plan": plan}).json()
    assert d["report"]["slides"] == 1
    assert any("sans_pdf.pptx" in w for w in d["report"]["warnings"])
    mbz = client.get(f"/api/moodle-course/{d['id']}.mbz").content
    with tarfile.open(fileobj=io.BytesIO(mbz), mode="r:gz") as tf:
        files_xml = tf.extractfile("files.xml").read().decode()
    assert "Cours 1.pdf" in files_xml and "Cours 1.pptx" not in files_xml


def test_course_pack_carries_slides(client, tmp_path):
    upload(client, "Cours 1.pptx")
    data = client.get(f"/api/plans/{C}/{P}/export").content
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert f"slides/{C}/Cours 1.pptx" in names and f"slides/{C}/Cours 1.pdf" in names
    shutil.rmtree(client.root / "slides")
    rep = client.post("/api/course-packs/import", files={"file": ("c.cours", data)}, data={"name": "copie"}).json()
    assert rep["files"]["added"] >= 2
    assert (client.root / "slides" / C / "Cours 1.pdf").read_bytes() == FAKE_PDF


@pytest.mark.skipif(not SL.find_converter(), reason="LibreOffice absent")
def test_real_conversion(tmp_path):
    pptx = pytest.importorskip("pptx")
    prs = pptx.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[0])
    s.shapes.title.text = "Ondes stationnaires"
    src = tmp_path / "c.pptx"
    prs.save(src)
    out = SL.convert_to_pdf(src, tmp_path / "out" / "c.pdf")
    assert out.read_bytes().startswith(b"%PDF")
