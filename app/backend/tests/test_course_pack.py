"""Whole courses: one .cours file (échéancier + calendar + exam structures + questions + figures + labs/quizzes),
duplicate for next semester, import without clobbering, and sharing with colleagues in the web app."""
import io
import os
import zipfile

import pytest
import yaml
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import course_pack as CP
from examgen import planner as PL
from examgen.library import Library

C, N = "203-SN3-RE", "A26-g2"


@pytest.fixture()
def src(tmp_path):
    root = copy_library(tmp_path / "src")
    # a lab and a quiz (the formats of the lab bank and quiz threads), and session keys pointing at them
    (root / "labs" / C).mkdir(parents=True, exist_ok=True)
    (root / "labs" / C / "pendule.yaml").write_text("title: Pendule simple\nfigures: [scie-sauteuse.png]\n", encoding="utf-8")
    (root / "labs" / C / "pendule.tex").write_text(r"\section*{Pendule}", encoding="utf-8")
    (root / "quizzes" / C).mkdir(parents=True)
    other = next(q for q in Library(root).questions(course="203-SN1-RE"))
    (root / "quizzes" / C / "quiz1.yaml").write_text(yaml.safe_dump({"title": "Quiz 1", "questions": [other.id]}),
                                                     encoding="utf-8")
    st = PL.PlanStore(root)
    p = st.plan(C, N)
    p.sessions[1].lab, p.sessions[1].remettre = f"{C}/pendule", "complet"   # typed fields (lab bank)
    p.sessions[2].extra["quiz"] = "quiz1"
    st.save_plan(p)
    return Library(root), other.id


def _names(data: bytes) -> set[str]:
    return set(zipfile.ZipFile(io.BytesIO(data)).namelist())


def test_pack_holds_the_whole_course(src):
    L, other = src
    data = CP.build_pack(L, C, N, author="Jo")
    names = _names(data)
    assert {"cours.yaml", "echeancier.yaml", "calendrier.yaml", "exams/examen_1.yaml"} <= names
    assert f"labs/{C}/pendule.yaml" in names and f"quizzes/{C}/quiz1.yaml" in names
    assert "figures/scie-sauteuse.png" in names                        # used by the lab
    assert f"questions/{other}.yaml" in names                          # another course's question, used by the quiz
    assert not any(n.startswith("questions/203-SN2-RE/") for n in names)
    pack = CP.read_pack(data)
    assert pack.manifest["author"] == "Jo" and pack.manifest["contents"]["labs"] == 2   # the seed lab + pendule
    assert pack.plan["sessions"][1]["lab"] == f"{C}/pendule"
    for n, b in pack.files.items():                                     # usage history stays home
        if n.startswith("questions/") and n.endswith(".yaml"):
            assert not (yaml.safe_load(b) or {}).get("history")


def test_import_into_an_empty_bank_and_again(src, tmp_path):
    L, other = src
    pack = CP.read_pack(CP.build_pack(L, C, N))
    dst = Library(tmp_path / "dst").ensure()
    rep = CP.import_pack(dst, pack)
    assert rep["name"] == N and rep["calendar"] == {"code": "A26", "original": "A26", "status": "added"}
    assert rep["questions"]["added"] == pack.manifest["contents"]["questions"] and not rep["questions"]["renamed"]
    assert rep["course_added"] and C in dst.config["courses"]
    st = PL.PlanStore(dst.root)
    p = st.plan(C, N)
    assert p.sessions[1].lab == f"{C}/pendule" and p.sessions[2].extra["quiz"] == "quiz1"
    assert PL.build_schedule(st.calendar("A26"), p).warnings == []
    assert dst.exam_def(C, 1).sections and dst.get(other)
    assert (dst.root / "labs" / C / "pendule.tex").exists() and (dst.figures_dir / "scie-sauteuse.png").exists()
    # a second import adds only the échéancier, under a free name
    rep2 = CP.import_pack(dst, pack)
    assert rep2["name"] == f"{N}-2" and rep2["renamed_plan"]
    assert rep2["calendar"]["status"] == "same" and rep2["questions"]["added"] == 0
    assert rep2["exams"]["same"] and rep2["files"]["same"] == 5 and not rep2["warnings"]  # 2 lab pairs + quiz


def test_import_never_clobbers(src, tmp_path):
    L, _ = src
    pack = CP.read_pack(CP.build_pack(L, C, N))
    dst = Library(tmp_path / "dst").ensure()
    CP.import_pack(dst, pack)
    # the receiver changes a question, an exam structure, their A26 calendar and a lab
    q = dst.questions(course=C)[0]
    q.body += "\n% ma version"
    dst.save_question(q)
    e = dst.exam_def(C, 1)
    e.duration_min = 90
    dst.save_exam_def(e)
    st = PL.PlanStore(dst.root)
    cal = st.calendar("A26")
    cal.days_off = cal.days_off[:1]
    st.save_calendar(cal)
    (dst.root / "labs" / C / "pendule.tex").write_text("ma version", encoding="utf-8")
    dry = CP.import_pack(dst, pack, dry_run=True)
    assert dry["questions"]["renamed"] == [f"{q.id}_2"] and dry["exams"]["kept"] == ["1"]
    assert not st.plan_path(C, f"{N}-2").exists()                       # dry run writes nothing
    rep = CP.import_pack(dst, pack, name="copie")
    assert rep["name"] == "copie" and rep["calendar"] == {"code": "A26-2", "original": "A26", "status": "renamed"}
    assert st.plan(C, "copie").calendar == "A26-2"
    assert "ma version" in dst.get(q.id).body and "ma version" not in dst.get(f"{q.id}_2").body
    assert dst.exam_def(C, 1).duration_min == 90
    assert (dst.root / "labs" / C / "pendule.tex").read_text(encoding="utf-8") == "ma version"
    assert rep["files"]["kept"] == [f"{C}/pendule.tex"] and len(rep["warnings"]) >= 3
    with pytest.raises(CP.PackError):
        CP.import_pack(dst, pack, name="copie")                         # a chosen name must be free
    assert CP.import_pack(dst, pack, name="copie2", replace_exams=True)["exams"]["replaced"] == ["1"]
    assert dst.exam_def(C, 1).duration_min == 120


def _zip(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


def test_bad_files_are_refused(src):
    L, _ = src
    z = zipfile.ZipFile(io.BytesIO(CP.build_pack(L, C, N)))
    base = {n: z.read(n).decode("utf-8", "replace") for n in ("cours.yaml", "echeancier.yaml", "calendrier.yaml")}
    with pytest.raises(CP.PackError):
        CP.read_pack(b"not a zip")
    with pytest.raises(CP.PackError):
        CP.read_pack(_zip({"cours.yaml": "format: autre"}))
    for evil in ("../../etc/passwd.yaml", "/abs/x.yaml", "figures/../../x.png", "questions/../x.yaml",
                 "figures/.hidden.png", "figures/x.exe", "labs/AUTRE/x.yaml", "exams/sub/examen_1.yaml"):
        with pytest.raises(CP.PackError):
            CP.read_pack(_zip({**base, evil: "x"}))
    with pytest.raises(CP.PackError):
        CP.read_pack(_zip({**base, "cours.yaml": base["cours.yaml"].replace("version: 1", "version: 99")}))
    with pytest.raises(PL.PlanError):
        CP.read_pack(_zip({**base, "echeancier.yaml": "calendar: A26\nmeetings: [{day: blorp}]\n"}))
    assert CP.read_pack(_zip({**base, "futur/x.bin": "ignored"})).files == {}


def test_duplicate_for_next_semester(src):
    L, _ = src
    st = PL.PlanStore(L.root)
    cal = st.calendar("A26")
    cal.code, cal.start, cal.end, cal.days_off, cal.swaps, cal.finals_start = "H27", cal.start.replace(year=2027, month=1), \
        cal.end.replace(year=2027, month=5), [], [], None
    st.save_calendar(cal)
    p = CP.duplicate_plan(L, C, N, "H27-g2", "H27")
    assert p.calendar == "H27" and st.plan(C, "H27-g2").sessions[1].lab == f"{C}/pendule"
    with pytest.raises(CP.PackError):
        CP.duplicate_plan(L, C, N, "H27-g2")


# ------------------------------------------------------------------ HTTP: desktop / single library
@pytest.fixture()
def client(src, monkeypatch):
    L, _ = src
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    os.environ["EXAM_APP_HOME"] = str(L.root)
    from examgen.api import app
    return TestClient(app), L


def test_api_export_inspect_import(client):
    c, L = client
    r = c.get(f"/api/plans/{C}/{N}/export")
    assert r.status_code == 200 and f'filename="{C}_{N}.cours"' in r.headers["content-disposition"]
    data = r.content
    insp = c.post("/api/course-packs/inspect", files={"file": ("x.cours", data)}).json()
    assert insp["summary"]["course"] == C and insp["report"]["name"] == f"{N}-2"
    r = c.post("/api/course-packs/import", files={"file": ("x.cours", data)}, data={"name": "copie"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "copie" and (L.root / "echeanciers" / C / "copie.yaml").exists()
    assert c.post("/api/course-packs/import", files={"file": ("x.cours", b"nope")}).status_code == 422
    f = c.post(f"/api/plans/{C}/{N}/export-file").json()
    assert f["path"].endswith(f"{C}_{N}.cours") and os.path.exists(f["path"])
    assert c.post(f"/api/plans/{C}/{N}/duplicate", json={"name": "A26-g3"}).json()["name"] == "A26-g3"
    assert c.post(f"/api/plans/{C}/{N}/duplicate", json={"name": "A26-g3"}).status_code == 422
    assert c.get(f"/api/plans/{C}/absent/export").status_code == 404
    assert c.get("/api/shared-courses").status_code == 404           # sharing needs the web app's accounts


# ------------------------------------------------------------------ HTTP: sharing between teachers
def test_share_and_copy_a_course(tmp_path, monkeypatch):
    from test_auth import ADMIN, _approved, csrf, login, new_client, post
    from conftest import SRC
    root = tmp_path / "data"
    copy_library(root)
    for k, v in {"EXAM_APP_HOME": str(root), "EXAMGEN_AUTH": "1", "EXAMGEN_SEED": str(SRC),
                 "EXAMGEN_ADMIN_EMAIL": ADMIN[0], "EXAMGEN_ADMIN_PASSWORD": ADMIN[1]}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("EXAMGEN_DESKTOP", raising=False)
    monkeypatch.delenv("EXAMGEN_LIBRARY_MODE", raising=False)
    from examgen import auth
    auth.limiter.reset()
    from examgen.api import app
    a = new_client(app)
    login(a, *ADMIN)
    ana, _ = _approved(app, a, "Ana", "ana@cegep.test")
    bob, bob_id = _approved(app, a, "Bob", "bob@cegep.test")
    cal, _ = _approved(app, a, "Cal", "cal@cegep.test")
    # Ana makes her own échéancier from the starter one and shares it with Bob only
    p = ana.get(f"/api/plans/{C}/{N}").json()
    p["sessions"][0]["topics"] = ["Version d'Ana"]
    p["sessions"][0]["lab"] = f"{C}/pendule"
    assert ana.put(f"/api/plans/{C}/ana", json=p, headers=csrf(ana)).status_code == 200
    assert ana.put("/api/shares", json={"target": f"cours:{C}/absent", "audience": "all", "user_ids": []},
                   headers=csrf(ana)).status_code == 404
    r = ana.put("/api/shares", json={"target": f"cours:{C}/ana", "audience": "users", "user_ids": [bob_id]}, headers=csrf(ana))
    assert r.status_code == 200, r.text
    assert next(x for x in ana.get("/api/plans").json() if x["name"] == "ana")["my_share"] == "users"
    listed = bob.get("/api/shared-courses").json()
    assert [(x["owner"], x["course"], x["name"]) for x in listed] == [("Ana", C, "ana")]
    assert cal.get("/api/shared-courses").json() == []
    oid = listed[0]["owner_id"]
    assert cal.get(f"/api/shared-courses/{oid}/{C}/ana").status_code == 404
    assert bob.get(f"/api/shared-courses/{oid}/{C}/{N}").status_code == 404   # only what was shared
    view = bob.get(f"/api/shared-courses/{oid}/{C}/ana").json()
    assert view["owner"] == "Ana" and view["plan"]["sessions"][0]["topics"] == ["Version d'Ana"]
    assert view["report"]["questions"]["added"] == 0                    # same starter bank: nothing new
    # Bob copies it into his bank and adapts it; Ana's stays as it was
    rep = post(bob, "/api/shared-courses/copy", {"owner_id": oid, "course": C, "name": "ana", "new_name": "de-ana"}).json()
    assert rep["name"] == "de-ana"
    mine = bob.get(f"/api/plans/{C}/de-ana").json()
    assert mine["sessions"][0]["lab"] == f"{C}/pendule"
    mine["sessions"][0]["topics"] = ["Version de Bob"]
    assert bob.put(f"/api/plans/{C}/de-ana", json=mine, headers=csrf(bob)).status_code == 200
    assert ana.get(f"/api/plans/{C}/ana").json()["sessions"][0]["topics"] == ["Version d'Ana"]
    assert post(cal, "/api/shared-courses/copy", {"owner_id": oid, "course": C, "name": "ana"}).status_code == 404
    # deleting the échéancier ends the share
    assert ana.delete(f"/api/plans/{C}/ana", headers=csrf(ana)).json()["deleted"]
    assert bob.get("/api/shared-courses").json() == []
    assert not [s for s in ana.get("/api/shares").json()["shares"] if s["target"].startswith("cours:")]
