"""Travaux à remettre: published by the teacher, handed in by students (computer or phone), waiting in the correction."""
import datetime as dt
import io
import json
import zipfile

import pytest

from examgen import correction as CR, latex as LX, remises as RM, results as RS
from test_auth import csrf, env, login, new_client  # noqa: F401 (fixture)
from test_students import (COURSE, PLAN, SESSION, accept, classroom, during_the_session, marks, me, option,  # noqa: F401
                           publish as publish_marks, sign_up)
from test_teams import call, make_team, trio  # noqa: F401 (fixture)

LAB = {"course": COURSE, "name": "pendule", "body": "Mesurez.", "meta": {
    "title": "Pendule", "number": 2,
    "remettre": {"variants": [{"name": "Rapport complet", "text": "Remettre", "fichiers": ["pdf", "excel"],
                               "grille": [{"criterion": "Tableau", "points": 4}, {"criterion": "Analyse", "points": 6}]}]}}}


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    class Clock:
        now = dt.datetime(2026, 10, 20, 10, 0)
    monkeypatch.setattr(RM, "now", lambda: Clock.now)
    return Clock


def pdf(text="copie"):
    from pypdf import PdfWriter
    w, out = PdfWriter(), io.BytesIO()
    w.add_blank_page(200, 200)
    w.add_metadata({"/Title": text})
    w.write(out)
    return out.getvalue()


def xlsx():
    import openpyxl
    wb, out = openpyxl.Workbook(), io.BytesIO()
    wb.active.append(["t", 1.5])
    wb.save(out)
    return out.getvalue()


def photo(color="white"):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (60, 80), color).save(out, "JPEG")
    return out.getvalue()


def form(c, method, url, payload, statement=None, team=0):
    files = {"file": ("enonce.pdf", statement, "application/pdf")} if statement else None
    return c.request(method, url, data={"payload": json.dumps(payload)}, files=files,
                     headers={**csrf(c), **({"X-Examgen-Space": str(team)} if team else {})})


def group_key(teacher, team=0):
    d = call(teacher, "GET", "/api/remises/choix", team=team).json()
    return next(c["key"] for c in d["classes"] if c["course"] == COURSE and c["plan"] == PLAN)


def homework(teacher, team=0, **kw):
    p = {"kind": "devoir", "course": COURSE, "session": SESSION, "title": "Devoir 2", "formats": ["pdf"], "points": 20, "statement": "file",
         "targets": [{"key": group_key(teacher, team), "due": "2026-10-25T23:59"}], **kw}
    r = form(teacher, "POST", "/api/remises", p, pdf("énoncé"), team)
    assert r.status_code == 200, r.text
    return r.json()


def lab_work(teacher, **kw):
    assert call(teacher, "PUT", "/api/labs", LAB).status_code == 200
    p = {"kind": "lab", "lab": f"{COURSE}/pendule", "variant": "Rapport complet", "session": SESSION, "title": "Labo 2", "statement": "none",
         "formats": ["pdf", "excel"], "targets": [{"key": group_key(teacher), "due": "2026-10-25"}], **kw}
    r = form(teacher, "POST", "/api/remises", p)
    assert r.status_code == 200, r.text
    return r.json()


def works(c):
    r = c.get("/api/etudiant/travaux")
    assert r.status_code == 200, r.text
    return r.json()["items"]


def send(c, w, *files, **data):
    return c.post(f"/api/etudiant/travaux/{w['enrolment']}/{w['id']}", headers=csrf(c), files=[("files", f) for f in files],
                  data={k: json.dumps(v) for k, v in data.items()})


def job_of(teacher, w):
    r = call(teacher, "POST", f"/api/remises/{w['id']}/corriger", {})
    assert r.status_code == 200, r.text
    return teacher.get(f"/api/correction/jobs/{r.json()['job']}").json()


def read(teacher, job, **kw):
    """Launch the reading without the AI and wait for its end."""
    import time
    r = call(teacher, "POST", f"/api/correction/jobs/{job['id']}/run", {"manual": True, **kw})
    assert r.status_code == 200, r.text
    for _ in range(200):
        j = teacher.get(f"/api/correction/jobs/{job['id']}").json()
        if not j["running"]:
            return j
        time.sleep(0.05)
    raise AssertionError("toujours en lecture")


@pytest.fixture()
def julie(classroom):  # noqa: F811
    _, app, admin, *_ = classroom
    c = sign_up(app, "Julie", "Tremblay", "2345678", me(admin))
    accept(admin, "Tremblay")
    return c


def test_homework_from_download_to_mark(classroom, julie):  # noqa: F811
    root, app, admin, marie, _ = classroom
    w = homework(admin)
    assert (w["n_students"], w["n_in"], w["job"]) == (1, 0, "")
    assert call(admin, "POST", f"/api/remises/{w['id']}/corriger", {}).status_code == 422       # nobody yet
    mine, = works(julie)
    assert (mine["title"], mine["due"], mine["open"], mine["depot"], mine["statement"]) == ("Devoir 2", "2026-10-25T23:59", True, None, True)
    r = julie.get(f"/api/etudiant/travaux/{mine['enrolment']}/{w['id']}/enonce.pdf")
    assert r.status_code == 200 and r.content == pdf("énoncé") and "attachment" in r.headers["content-disposition"]

    r = send(julie, mine, ("mon devoir.pdf", pdf("v1")))
    assert r.status_code == 200, r.text
    assert [f["name"] for f in r.json()["depot"]["files"]] == ["mon devoir.pdf"] and r.json()["depot"]["missing"] == []
    # the copy is already in the correction, waiting, under the student's name
    job = job_of(admin, w)
    c, = job["copies"]
    assert (job["kind"], job["title"], c["student"], c["status"], c["deposit"]["da"]) == ("exam", "Devoir 2", "Julie Tremblay", "pending", "2345678")
    assert job["remise_due"] == "2026-10-25T23:59"
    # a new version takes its place, as long as it was not read
    first = c["files"]
    assert send(julie, mine, ("mon devoir.pdf", pdf("v2")), keep=[]).status_code == 200
    c, = job_of(admin, w)["copies"]
    assert c["id"] == "c1" and c["files"] != first
    folder = CR.Store(root).job_dir(job["id"]) / "files"
    assert [p.name for p in folder.iterdir()] == c["files"] and (folder / c["files"][0]).read_bytes() == pdf("v2")

    # marked without the AI (no server here): the pages are there, no point is given
    c, = read(admin, job)["copies"]
    assert c["status"] == "done" and len(c["pages"]) == 1 and c["result"]["to_grade"] == 1 and c["result"]["max"] == 20
    assert send(julie, mine, ("x.pdf", pdf("v3"))).status_code == 409 and not works(julie)[0]["open"]
    r = call(admin, "PUT", f"/api/correction/jobs/{job['id']}/copies/c1", {"overrides": {"1/a": 17}, "confirmed": True})
    assert r.status_code == 200 and r.json()["result"]["total"] == 17, r.text
    rs = next(s for s in RS.Store(root).all() if s.get("job") == job["id"])
    assert rs["students"][0]["da"] == "2345678"                # the row is surely hers
    assert publish_marks(admin, rs["id"]).status_code == 200
    assert (marks(julie)[0]["total"], marks(julie)[0]["copy"]) == (17, True)

    # the teacher lets her hand in again: the old mark goes away
    assert call(admin, "PUT", f"/api/remises/{w['id']}/etudiants/{me(julie)}", {"reopened": True}).status_code == 200
    assert works(julie)[0]["open"]
    assert send(julie, mine, ("x.pdf", pdf("v3")), keep=[]).status_code == 200
    c, = job_of(admin, w)["copies"]
    assert (c["id"], c["status"], c["confirmed"], "result" in c) == ("c1", "pending", False, False)
    assert marks(julie) == []


def test_lab_warns_of_the_missing_file(classroom, julie):  # noqa: F811
    _, app, admin, *_ = classroom
    w = lab_work(admin)
    mine, = works(julie)
    assert [f["label"] for f in mine["formats"]] == ["PDF", "Excel"]
    d = send(julie, mine, ("rapport.pdf", pdf())).json()["depot"]
    assert d["missing"] == ["Excel"]                             # accepted, with a warning
    assert call(admin, "GET", f"/api/remises/{w['id']}").json()["students"][0]["missing"] == ["Excel"]
    # the sheet comes later: the report stays
    d = send(julie, mine, ("données.xlsx", xlsx()), team=["Max Côté", "Julie Tremblay"]).json()["depot"]
    assert d["missing"] == [] and [f["name"] for f in d["files"]] == ["rapport.pdf", "données.xlsx"] and d["team"] == ["Max Côté"]
    c, = job_of(admin, w)["copies"]
    assert len(c["files"]) == 2 and c["members"] == ["Julie Tremblay", "Max Côté"]
    # the teammate sees that it is done, and the teacher too
    max_ = sign_up(app, "Max", "Côté", "7654321", me(admin))
    accept(admin, "Côté")
    assert works(max_)[0]["handed_by"] == "Julie Tremblay" and works(max_)[0]["depot"] is None
    got = call(admin, "GET", f"/api/remises/{w['id']}").json()
    assert (got["n_students"], got["n_in"], got["n_copies"]) == (2, 2, 1)
    c, = read(admin, job_of(admin, w))["copies"]
    assert c["members"] == ["Julie Tremblay", "Max Côté"] and "missing_files" not in c["result"] and c["result"]["to_grade"] == 2
    # handed out again as it was sent
    f = d["files"][1]["file"]
    assert julie.get(f"/api/etudiant/travaux/{mine['enrolment']}/{w['id']}/fichiers/{f}").headers["content-disposition"].startswith("attachment")
    assert admin.get(f"/api/remises/{w['id']}/etudiants/{me(julie)}/{f}").status_code == 200


def test_files_are_checked(classroom, julie):  # noqa: F811
    _, _, admin, *_ = classroom
    lab_work(admin)
    mine, = works(julie)
    for name, data, says in (("rapport.docx", b"PK", "en PDF"), ("x.xls", b"x", ".xlsx"), ("x.pdf", b"bonjour", "illisible"), ("x.pdf", b"", "vide"),
                             ("x.xlsx", b"PK..", "illisible"), ("x.html", b"<b>", "pas accepté"), ("p.jpg", b"xx", "illisible")):
        r = send(julie, mine, (name, data))
        assert r.status_code == 422 and says in r.json()["detail"], (name, r.text)
    assert send(julie, mine).status_code == 422 and works(julie)[0]["depot"] is None
    # photos are the pages of one PDF
    d = send(julie, mine, ("a.jpg", photo()), ("b.jpg", photo("red")), ("../../x.pdf", pdf())).json()["depot"]
    assert sorted(f["name"] for f in d["files"]) == ["photos.pdf", "x.pdf"]
    from pypdf import PdfReader
    r = julie.get(f"/api/etudiant/travaux/{mine['enrolment']}/{mine['id']}/fichiers/photos.pdf")
    assert len(PdfReader(io.BytesIO(r.content)).pages) == 2
    for bad in ("depot.json", "..%2Fdepot.json", "../depot.json"):
        assert julie.get(f"/api/etudiant/travaux/{mine['enrolment']}/{mine['id']}/fichiers/{bad}").status_code in {404, 405}
    assert send(julie, mine, *[(f"{i}.pdf", pdf(str(i))) for i in range(9)]).status_code == 422      # 10 at most


def test_due_date(classroom, julie, clock):  # noqa: F811
    _, _, admin, *_ = classroom
    soft, hard = homework(admin), homework(admin, title="Devoir 3", late=False)
    hidden = homework(admin, title="Devoir 4", opens="2026-10-22")
    assert {w["title"] for w in works(julie)} == {"Devoir 2", "Devoir 3"}
    clock.now = dt.datetime(2026, 10, 26, 0, 1)
    by = {w["id"]: w for w in works(julie)}
    assert set(by) == {soft["id"], hard["id"], hidden["id"]}
    assert send(julie, by[hard["id"]], ("x.pdf", pdf())).status_code == 409
    assert send(julie, by[soft["id"]], ("x.pdf", pdf())).json()["depot"]["late"] is True
    assert call(admin, "GET", f"/api/remises/{soft['id']}").json()["n_late"] == 1
    assert call(admin, "PUT", f"/api/remises/{hard['id']}/etudiants/{me(julie)}", {"reopened": True}).json()["students"][0]["reopened"]
    assert send(julie, by[hard["id"]], ("x.pdf", pdf())).status_code == 200


def test_only_for_the_students_of_the_group(classroom, julie):  # noqa: F811
    _, app, admin, marie, _ = classroom
    w = homework(admin)
    mine, = works(julie)
    send(julie, mine, ("x.pdf", pdf()))
    luc = sign_up(app, "Luc", "Gagnon", "1234567", me(admin))      # not accepted
    ann = sign_up(app, "Ann", "Roy", "1234568", marie.uid)         # another teacher's
    accept(marie, "Roy", option(marie, plan=""))
    for c in (luc, ann):
        assert works(c) == []
        for url in ("", "/enonce.pdf", "/fichiers/x.pdf"):
            assert c.get(f"/api/etudiant/travaux/{mine['enrolment']}/{w['id']}{url}").status_code == 404
        assert send(c, mine, ("x.pdf", pdf())).status_code == 404
        assert call(c, "POST", f"/api/etudiant/travaux/{mine['enrolment']}/{w['id']}/telephone", {}).status_code == 404
        assert c.get(f"/api/remises/{w['id']}").status_code == 403
    for url in ("", "/enonce.pdf", f"/etudiants/{me(julie)}/x.pdf"):
        assert marie.get(f"/api/remises/{w['id']}{url}").status_code == 404
    assert new_client(app).get("/api/etudiant/travaux").status_code == 401
    assert admin.get("/api/etudiant/travaux").status_code == 403
    # deleted: out of sight, and the copies already received stay
    job = job_of(admin, w)
    assert call(admin, "DELETE", f"/api/remises/{w['id']}").json()["deleted"]
    assert works(julie) == [] and admin.get(f"/api/correction/jobs/{job['id']}").json()["n_copies"] == 1


def test_correction_deleted_then_made_again(classroom, julie):  # noqa: F811
    _, _, admin, *_ = classroom
    w = homework(admin)
    send(julie, works(julie)[0], ("x.pdf", pdf()))
    job = job_of(admin, w)
    assert call(admin, "DELETE", f"/api/correction/jobs/{job['id']}").status_code == 200
    again = job_of(admin, w)
    assert again["id"] != job["id"] and again["n_copies"] == 1


def test_phone(classroom, julie):  # noqa: F811
    _, app, admin, *_ = classroom
    w = lab_work(admin)
    mine, = works(julie)
    r = call(julie, "POST", f"/api/etudiant/travaux/{mine['enrolment']}/{w['id']}/telephone", {})
    assert r.status_code == 200 and r.json()["url"].endswith(r.json()["path"]) and "<svg" in r.json()["qr"]
    path, phone = r.json()["path"], new_client(app)        # another device, not signed in
    assert phone.get(path).status_code == 200
    info = phone.get(path + "/info").json()
    assert info["kind"] == "travail" and info["work"]["formats"] == ["PDF", "Excel"] and info["work"]["student"] == "Julie Tremblay"
    r = phone.post(path + "/copy", files=[("photos", ("page1.jpg", photo())), ("photos", ("page2.jpg", photo("blue")))])
    assert r.status_code == 200 and r.json()["work"]["depot"]["missing"] == ["Excel"], r.text
    r = phone.post(path + "/copy", files=[("photos", ("data.xlsx", xlsx()))])
    assert r.json()["work"]["depot"]["missing"] == []
    assert [f["name"] for f in works(julie)[0]["depot"]["files"]] == ["photos.pdf", "data.xlsx"]
    # the link follows the student's rights
    from test_students import eid
    call(admin, "DELETE", f"/api/etudiants/{eid(admin, 'Tremblay')}")
    assert phone.post(path + "/copy", files=[("photos", ("page1.jpg", photo()))]).status_code == 404


def test_homework_made_here(classroom, julie):  # noqa: F811
    """The student gets the questionnaire, never the solution; an exam cannot be published."""
    root, _, admin, *_ = classroom
    for name, material in (("Devoir_2_A26", "devoir"), ("Examen_1_A26", "examen")):
        d = root / "exports" / COURSE / name
        d.mkdir(parents=True)
        (d / f"{COURSE}_{name}.pdf").write_bytes(pdf("questions"))
        (d / f"{COURSE}_{name}_solution.pdf").write_bytes(pdf("solution"))
        (d / "record.json").write_text(json.dumps({"request": {"course": COURSE, "material": material, "exam_number": "2", "date": "2026-10-25"},
                                                   "versions": [{"number": 1, "placed": []}]}))
    h, = admin.get("/api/remises/choix").json()["homeworks"]
    assert (h["folder"], h["title"], h["session"], h["date"]) == ("Devoir_2_A26", "Devoir 2", SESSION, "2026-10-25")
    w = homework(admin, folder="Devoir_2_A26", statement="auto")
    r = julie.get(f"/api/etudiant/travaux/{works(julie)[0]['enrolment']}/{w['id']}/enonce.pdf")
    assert r.content == pdf("questions")
    p = {"kind": "devoir", "course": COURSE, "session": SESSION, "title": "x", "folder": "Examen_1_A26", "statement": "auto", "formats": [],
         "targets": [{"key": group_key(admin), "due": "2026-10-25"}]}
    assert form(admin, "POST", "/api/remises", p).status_code == 404
    send(julie, works(julie)[0], ("x.pdf", pdf()))
    job = job_of(admin, w)
    assert (job["folder"], job["typed_key"], job["session"]) == ("Devoir_2_A26", False, SESSION)


def test_what_is_asked_is_checked(classroom):  # noqa: F811
    _, _, admin, *_ = classroom
    w = homework(admin)
    base = {"kind": "devoir", "course": COURSE, "session": SESSION, "title": "D", "formats": ["pdf"], "statement": "none",
            "targets": [{"key": group_key(admin), "due": "2026-10-25"}]}
    for bad in ({"title": " "}, {"targets": []}, {"targets": [{"key": "x|1", "due": "2026-10-25"}]}, {"targets": [{"key": group_key(admin), "due": ""}]},
                {"formats": ["excel"]}, {"kind": "examen"}, {"course": "NOPE"}, {"statement": "file"}):
        assert form(admin, "POST", "/api/remises", {**base, **bad}).status_code == 422, bad
    assert [x["id"] for x in admin.get("/api/remises").json()["items"]] == [w["id"]]
    r = form(admin, "PUT", f"/api/remises/{w['id']}", {**base, "title": "Devoir 2 bis", "statement": "file"})
    assert r.status_code == 200 and r.json()["title"] == "Devoir 2 bis" and r.json()["targets"][0]["statement"]


def test_in_a_team_each_teacher_gets_their_own_students(classroom):  # noqa: F811
    _, app, admin, marie, _ = classroom
    tid = make_team(admin, marie)
    key = next(c["key"] for c in marie.get("/api/etudiants").json()["classes"] if c["space"] == tid and c["plan"] == PLAN)
    zoe = sign_up(app, "Zoé", "Roy", "1111119", marie.uid)
    accept(marie, "Roy", key)
    w = homework(marie, tid)
    send(zoe, works(zoe)[0], ("x.pdf", pdf()))
    assert call(marie, "GET", f"/api/remises/{w['id']}", team=tid).json()["n_in"] == 1
    assert call(admin, "GET", f"/api/remises/{w['id']}", team=tid).status_code == 404
    assert marie.get(f"/api/remises/{w['id']}").status_code == 404


def test_backup_keeps_them(classroom, julie):  # noqa: F811
    root, _, admin, *_ = classroom
    from examgen import backup as BK
    import shutil
    w = homework(admin)
    send(julie, works(julie)[0], ("x.pdf", pdf()))
    data = io.BytesIO(BK.to_bytes(root, copies=True))
    assert any(n.endswith("/files/x.pdf") for n in zipfile.ZipFile(data).namelist())
    shutil.rmtree(root / ".correction")
    BK.restore(root, data)
    assert works(julie)[0]["depot"]["files"][0]["name"] == "x.pdf" and job_of(admin, w)["n_copies"] == 1


@pytest.mark.skipif(not LX.find_engine("pdflatex", ""), reason="LaTeX absent")
def test_lab_statement_prints_the_due_date(classroom, julie):  # noqa: F811
    _, _, admin, *_ = classroom
    from pypdf import PdfReader
    LAB["meta"]["remettre"]["variants"][0]["text"] = "Pour le <<date_remise>>."
    w = lab_work(admin, statement="auto")
    r = julie.get(f"/api/etudiant/travaux/{works(julie)[0]['enrolment']}/{w['id']}/enonce.pdf")
    assert "dimanche 25 octobre" in PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
