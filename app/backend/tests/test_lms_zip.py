"""The zip of « télécharger tous les travaux remis » (Moodle, Omnivox): one copy per student."""
import io
import zipfile

import pytest

from examgen import correction as CR, lms_zip as LZ
from test_correction import C, FakeOllama, _png, _wait, client, root  # noqa: F401 - fixtures

PDF = b"%PDF-1.4 fake"
EXAM = CR.EXAM_EXT
LAB = CR.LAB_EXT


def _zip(files: dict[str, bytes]) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, d in files.items():
            z.writestr(n, d)
    return b.getvalue()


def _by_student(ex):
    return {s.student: sorted(n for n, _ in s.files) for s in ex.submissions}


def test_moodle_in_folders():
    ex = LZ.read_export(_zip({
        "Marie Tremblay_123456_assignsubmission_file/rapport.pdf": PDF,
        "Marie Tremblay_123456_assignsubmission_file/donnees.xlsx": b"x",
        "Jean Roy_123457_assignsubmission_file/rapport.pdf": PDF,
        "Jean Roy_123457_assignsubmission_onlinetext/onlinetext.html": b"<p>",
        "__MACOSX/._x": b"",
    }), LAB)
    assert ex.source == "Moodle"
    assert _by_student(ex) == {"Marie Tremblay": ["donnees.xlsx", "rapport.pdf"], "Jean Roy": ["rapport.pdf"]}
    assert ex.skipped == ["onlinetext.html"]


def test_moodle_flat_and_feedback_left_out():
    ex = LZ.read_export(_zip({
        "Devoir 3-98765/Marie Tremblay_123456_assignsubmission_file_Labo 3.pdf": PDF,
        "Devoir 3-98765/Marie Tremblay_123456_assignsubmission_file_photo.jpg": b"j",
        "Devoir 3-98765/Jean Roy_123457_assignfeedback_file_corrige.pdf": PDF,
    }), EXAM)
    assert _by_student(ex) == {"Marie Tremblay": ["Labo 3.pdf", "photo.jpg"]}


def test_omnivox_folders_and_flat_da():
    ex = LZ.read_export(_zip({
        "Tremblay, Marie (2134567)/copie.pdf": PDF,
        "ROY_JEAN_2134568_examen.pdf": PDF,
        "ROY_JEAN_2134568_page2.png": b"p",
    }), EXAM)
    assert ex.source == "Omnivox"
    assert _by_student(ex) == {"Marie Tremblay": ["copie.pdf"], "Roy Jean": ["ROY_JEAN_2134568_examen.pdf", "ROY_JEAN_2134568_page2.png"]}


def test_student_zip_inside_and_wrong_types():
    inner = _zip({"rapport/rapport.pdf": PDF, "rapport/notes.docx": b"d"})
    ex = LZ.read_export(_zip({"Marie Tremblay_1_assignsubmission_file/remise.zip": inner,
                              "Jean Roy_2_assignsubmission_file/rapport.docx": b"d"}), LAB)
    assert _by_student(ex) == {"Marie Tremblay": ["rapport.pdf"]}
    assert sorted(ex.skipped) == ["notes.docx", "rapport.docx"]


def test_bad_zips():
    with pytest.raises(LZ.ZipImportError, match="pas un zip"):
        LZ.read_export(b"nope", EXAM)
    with pytest.raises(LZ.ZipImportError, match="Aucune copie"):
        LZ.read_export(_zip({"a/notes.docx": b"x"}), EXAM)
    ex = LZ.read_export(_zip({"../../evil/Jean Roy_2_assignsubmission_file_x.pdf": PDF}), EXAM)
    assert _by_student(ex) == {"Jean Roy": ["x.pdf"]}   # only the base name is ever kept


def test_job_from_a_moodle_zip(client, root, monkeypatch):  # noqa: F811
    from examgen.labs import Lab, LabStore
    FakeOllama.calls = []
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "grille": {"criteria": [
        {"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 4}]}}, "corps"))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    z = _zip({"Marie Tremblay_11_assignsubmission_file/rapport.png": _png(),
              "Jean Roy_12_assignsubmission_file/rapport.png": _png(),
              "Jean Roy_12_assignsubmission_onlinetext/onlinetext.html": b"<p>"})
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule"},
                    files=[("files", ("Labo 3-Télécharger tout.zip", z, "application/zip"))])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["zip"] == {"source": "Moodle", "copies": 2, "skipped": ["onlinetext.html"], "n_skipped": 1}
    job = _wait(client, out["id"])
    # same file name for everyone, still two copies, and the name comes from Moodle, not from the AI
    assert sorted(c["student"] for c in job["copies"]) == ["Jean Roy", "Marie Tremblay"]
    assert len({f for c in job["copies"] for f in c["files"]}) == 2
    assert all(c["status"] == "done" for c in job["copies"])
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule"},
                    files=[("files", ("vide.zip", _zip({"a/x.docx": b"x"}), "application/zip"))])
    assert r.status_code == 422 and "Aucune copie" in r.json()["detail"]


def test_moodle_team_submission_comes_once_under_the_group():
    ex = LZ.read_export(_zip({"Équipe 3_4521_123456_assignsubmission_file/rapport.pdf": PDF,
                              "Équipe 4_4522_123460_assignsubmission_file/rapport.pdf": PDF}), LAB)
    assert _by_student(ex) == {"Équipe 3": ["rapport.pdf"], "Équipe 4": ["rapport.pdf"]}


def test_team_members_read_by_the_ai_then_set_by_the_teacher(client, root, monkeypatch):  # noqa: F811
    from examgen.labs import Lab, LabStore

    class TeamOllama(FakeOllama):
        def chat(self, model, prompt, **kw):
            out = super().chat(model, prompt, **kw)
            if kw.get("schema") is CR.LAB_SCHEMA:
                out["team_members"] = ["Léa Tremblay", "Jean Roy", "léa tremblay"]
            return out
    monkeypatch.setattr(CR, "Ollama", TeamOllama)
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "grille": {"criteria": [
        {"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 4}]}}, "corps"))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    z = _zip({"Équipe 3_4521_11_assignsubmission_file/rapport.png": _png()})
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule"},
                    files=[("files", ("remises.zip", z, "application/zip"))])
    job = _wait(client, r.json()["id"])
    c = job["copies"][0]
    assert c["student"] == "Équipe 3" and c["members"] == ["Léa Tremblay", "Jean Roy"]
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}",
                   json={"members": "Léa Tremblay ; Jean Roy ; Max Côté", "confirmed": True})
    assert r.json()["members"] == ["Léa Tremblay", "Jean Roy", "Max Côté"]
    csv = client.get(f"/api/correction/jobs/{job['id']}/grades.csv").text
    assert all(n in csv for n in ("Max Côté", "Jean Roy")) and csv.count("Léa Tremblay ; Jean Roy ; Max Côté") == 3
    # read again by the AI: the teacher's list stays
    client.post(f"/api/correction/jobs/{job['id']}/run", json={"copies": [c["id"]]})
    assert _wait(client, job["id"])["copies"][0]["members"] == ["Léa Tremblay", "Jean Roy", "Max Côté"]
    # emptied: an individual copy again
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}", json={"members": ""})
    assert r.json()["members"] == []
