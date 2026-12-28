"""Correction assistée: answer key from an export, deterministic grading, the job flow with a fake Ollama."""
import datetime as dt
import io
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from conftest import copy_library
from examgen import correction as CR
from examgen.generate import ExamRequest, plan_exam
from examgen.labs import Lab, LabStore
from examgen.library import Library

C = "203-SN3-RE"


@pytest.fixture()
def root(tmp_path):
    r = tmp_path / "lib"
    copy_library(r)
    return r


@pytest.fixture()
def exported(root):
    """An exam of the bank, planned and saved as an export folder with its record (no LaTeX needed)."""
    L = Library(root).ensure()
    req = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2026-10-15", "n_versions": 2,
                                 "mode": "different", "seed": 42})
    plan = plan_exam(L, req)
    folder = L.exports_dir / C / "Examen_1_A26"
    folder.mkdir(parents=True)
    (folder / "record.json").write_text(json.dumps(plan.to_dict(L), default=str), encoding="utf-8")
    return L, plan


@pytest.fixture()
def client(root, monkeypatch):
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.delenv(CR.ENV_URL, raising=False)
    os.environ["EXAM_APP_HOME"] = str(root)
    from examgen.api import app
    return TestClient(app)


def test_parse_number_and_units():
    assert CR.parse_number("3,2 × 10^4") == 32000
    assert CR.parse_number("3.2e-3 m") == pytest.approx(0.0032)
    assert CR.parse_number("-1 250,5") == -1250.5
    assert CR.parse_number("4,5·10⁻²") == pytest.approx(0.045)
    assert CR.parse_number(r"$2{,}5\times10^{3}$") == 2500
    assert CR.parse_number("") is None and CR.parse_number("illisible") is None
    assert CR.norm_unit("m/s^{2}") == CR.norm_unit("m/s²") == "m/s2"
    assert CR.compare(101.5, 100, 2) and not CR.compare(103, 100, 2)


def test_strip_thinking():
    assert CR.strip_thinking('<think>\nla réponse est 3\n</think>\n{"a": 1}') == '{"a": 1}'
    assert CR.strip_thinking('raisonnement...</think>{"a": 1}') == '{"a": 1}'   # opening tag in the template
    assert CR.strip_thinking("<think>pas fini") == ""
    assert CR.strip_thinking(' {"a": 1} ') == '{"a": 1}'


def test_chat_turns_thinking_off(monkeypatch):
    """Qwen3+ think by default in Ollama: the app asks for a direct answer, and retries without the flag when
    a server refuses it."""
    sent = []

    def fake(self, method, path, body=None, timeout=None):
        sent.append(dict(body))
        if len(sent) == 1 and refuse:
            raise CR.OllamaError('Ollama a répondu 400 : {"error":"\\"old\\" does not support thinking"}')
        return {"message": {"content": '<think>x</think>{"ok": true}'}}

    monkeypatch.setattr(CR.Ollama, "_call", fake)
    refuse = False
    assert CR.Ollama("localhost:11434").chat("qwen3.5:9b", "p", schema={"type": "object"}) == {"ok": True}
    assert sent[0]["think"] is False
    sent.clear()
    refuse = True
    assert CR.Ollama("localhost:11434").chat("old", "p", schema={"type": "object"}) == {"ok": True}
    assert "think" in sent[0] and "think" not in sent[1]


def test_parse_json_fences():
    assert CR.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert CR.parse_json('Voici : {"a": [1, 2]} fin') == {"a": [1, 2]}
    with pytest.raises(CR.OllamaError):
        CR.parse_json("rien")


def test_settings_off_until_url_and_locked_on_server(monkeypatch):
    monkeypatch.delenv(CR.ENV_URL, raising=False)
    assert CR.settings({})["enabled"] is False
    s = CR.settings({"correction": {"url": "localhost:11434/"}})
    assert s["enabled"] and s["url"] == "http://localhost:11434" and not s["locked"]
    # on a shared server the teacher's address is ignored: only the server's
    assert CR.settings({"correction": {"url": "http://evil:1"}}, restricted=True)["enabled"] is False
    monkeypatch.setenv(CR.ENV_URL, "http://gpu:11434")
    assert CR.settings({"correction": {"url": "http://evil:1"}}, restricted=True)["url"] == "http://gpu:11434"
    with pytest.raises(CR.CorrectionError):
        CR.normalize_url("http://a b")


def test_exam_key_and_grade(exported):
    L, plan = exported
    record = plan.to_dict(L)
    key = CR.exam_key(L, record)
    assert sorted(key) == [1, 2]
    qs = key[1]
    assert sum(q.points for q in qs) == pytest.approx(sum(p.points for p in plan.versions[0].placed))
    for q in qs:   # the parts' points add up to the question's
        assert sum(p.points for p in q.parts) == pytest.approx(q.points)
    dev = next(q for q in qs if q.type != "conceptuel" and q.parts[0].value is not None)
    con = next((q for q in qs if q.type == "conceptuel"), None)
    p0 = dev.parts[0]
    reads = [{"question": dev.number, "part": p0.key, "value": f"{p0.value * 1.01:.6g}".replace(".", ","),
              "unit": p0.unit, "choice": "", "confidence": 0.95}]
    if con:
        reads.append({"question": con.number, "part": "", "value": "", "unit": "", "choice": con.answer.lower(), "confidence": 0.9})
    g = CR.grade_exam(qs, reads, {}, 2.0, 0.7)
    qd = next(q for q in g["questions"] if q["number"] == dev.number)
    assert qd["parts"][0]["correct"] and qd["parts"][0]["points"] == p0.points
    if con:
        assert next(q for q in g["questions"] if q["number"] == con.number)["parts"][0]["correct"]
    # 1000 × the key: wrong, with a hint about the unit prefix
    reads[0]["value"] = str(p0.value * 1000)
    g = CR.grade_exam(qs, reads, {}, 2.0, 0.7)
    part = next(q for q in g["questions"] if q["number"] == dev.number)["parts"][0]
    assert not part["correct"] and part["points"] == 0 and any("10^3" in n for n in part["notes"])
    # the teacher's points win, within the part's maximum
    g = CR.grade_exam(qs, reads, {f"{dev.number}/{p0.key}": 999}, 2.0, 0.7)
    assert next(q for q in g["questions"] if q["number"] == dev.number)["parts"][0]["points"] == p0.points
    # what was not found is flagged
    assert g["flags"] >= len([p for q in qs for p in q.parts]) - len(reads)


def test_structure_prompt_never_leaks_answers(exported):
    L, plan = exported
    qs = CR.exam_key(L, plan.to_dict(L))[1]
    txt = CR.structure_prompt(qs)
    for q in qs:
        for p in q.parts:
            shown = f"{p.value:.3g}" if p.value else ""
            if len(shown) >= 3:
                assert shown not in txt and shown.replace(".", ",") not in txt


class FakeOllama:
    """Answers like a vision model that reads a perfect copy of version 2."""
    calls: list = []
    key: dict = {}

    def __init__(self, url, timeout=600):
        pass

    def models(self):
        return ["qwen3.5:9b", "qwen2.5vl:7b", "qwen2.5:14b"]

    def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
        FakeOllama.calls.append((model, bool(images)))
        if schema is CR.LAB_SCHEMA:
            return {"student_name": "Léa Tremblay", "summary": "Bon travail.",
                    "criteria": [{"index": 1, "points": 5.3, "comment": "Mesures complètes.", "confidence": 0.9},
                                 {"index": 2, "points": 9, "comment": "Analyse courte.", "confidence": 0.4}]}
        if schema is None:
            return "Transcription"
        answers = []
        version = 2 if 2 in FakeOllama.key else 1
        for q in FakeOllama.key[version]:
            for p in q.parts:
                if q.type == "conceptuel":
                    answers.append({"question": q.number, "part": "", "value": "", "unit": "", "choice": q.answer, "confidence": 0.9})
                elif p.value is not None:
                    answers.append({"question": q.number, "part": p.key, "value": f"{p.value:.4g}", "unit": p.unit,
                                    "choice": "", "confidence": 0.9})
        return {"student_name": "Léa Tremblay", "version": version, "answers": answers}


def _png() -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 50), "white").save(b, "PNG")
    return b.getvalue()


def _wait(client, job_id):
    for _ in range(100):
        j = client.get(f"/api/correction/jobs/{job_id}").json()
        if not j["running"] and all(c["status"] in {"done", "error", "pending"} for c in j["copies"]):
            return j
        time.sleep(0.05)
    raise AssertionError("correction never finished")


def test_feature_off_by_default(client):
    st = client.get("/api/correction/status").json()
    assert st["enabled"] is False
    r = client.post("/api/correction/jobs", data={"kind": "exam", "course": C, "folder": "x"},
                    files=[("files", ("a.png", _png(), "image/png"))])
    assert r.status_code == 409


def test_exam_job_flow(client, exported, monkeypatch):
    L, plan = exported
    FakeOllama.key = CR.exam_key(L, plan.to_dict(L))
    FakeOllama.calls = []
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    cfg = client.get("/api/config").json()
    assert cfg["correction"]["url"] == ""
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    st = client.get("/api/correction/status").json()
    assert st["enabled"] and st["reachable"] and st["missing"] == []
    src = client.get("/api/correction/sources").json()
    assert any(e["folder"] == "Examen_1_A26" for e in src["exams"])

    r = client.post("/api/correction/jobs", data={"kind": "exam", "course": C, "folder": "Examen_1_A26"},
                    files=[("files", ("tremblay_lea.png", _png(), "image/png")),
                           ("files", ("virus.exe", b"x", "application/octet-stream"))])
    assert r.status_code == 422   # only PDFs and images for an exam
    r = client.post("/api/correction/jobs", data={"kind": "exam", "course": C, "folder": "Examen_1_A26"},
                    files=[("files", ("tremblay_lea.png", _png(), "image/png"))])
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    assert c["version"] == 2 and c["version_source"] == "ia" and c["student"] == "Léa Tremblay"
    assert FakeOllama.calls and FakeOllama.calls[0] == (CR.DEFAULTS["vision_model"], True)
    auto = [p for q in c["result"]["questions"] for p in q["parts"] if p["expected"] not in ("", None)]
    assert auto and all(p["correct"] for p in auto)
    assert set(job["versions"]) == {"1", "2"}
    assert client.get(f"/api/correction/jobs/{job['id']}/pages/{c['pages'][0]}").status_code == 200
    assert client.get(f"/api/correction/jobs/{job['id']}/pages/..%2Fjob.json").status_code == 404

    # the teacher says it was version 1: graded again against version 1, no new AI call
    n = len(FakeOllama.calls)
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}", json={"version": 1, "confirmed": True})
    assert r.status_code == 200 and r.json()["version"] == 1 and r.json()["version_source"] == "professeur"
    assert len(FakeOllama.calls) == n
    stats = client.get("/api/correction/status").json()["training"]
    assert stats["exam_reads"] == 1
    # the training examples are outside the bank and its git-tracked folders
    ex = json.loads((L.root / ".correction" / "training" / "exam_reads.jsonl").read_text(encoding="utf-8"))
    assert ex["pages"] and all(".correction/training/files/" in p.replace("\\", "/") for p in ex["pages"])

    csv = client.get(f"/api/correction/jobs/{job['id']}/grades.csv")
    assert csv.status_code == 200 and "Léa Tremblay" in csv.text and "oui" in csv.text
    assert client.delete(f"/api/correction/jobs/{job['id']}").json()["deleted"]
    assert not (L.root / ".correction" / "jobs" / job["id"]).exists()
    assert all(os.path.isfile(p) for p in ex["pages"])     # the training example survives the deletion
    assert client.get(f"/api/correction/jobs/{job['id']}").status_code == 404
    assert client.get("/api/correction/jobs/../../etc").status_code == 404


def test_lab_job_with_excel(client, root, monkeypatch):
    import openpyxl
    FakeOllama.calls = []
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "grille": {"criteria": [
        {"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 4}]}}, "corps"))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    wb = openpyxl.Workbook()
    wb.active.append(["L (m)", "T (s)"])
    wb.active.append([0.5, 1.42])
    b = io.BytesIO()
    wb.save(b)
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule"},
                    files=[("files", ("tremblay.xlsx", b.getvalue(), "application/octet-stream")),
                           ("files", ("tremblay.png", _png(), "image/png"))])
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    assert len(job["copies"]) == 1                     # same name: one student's copy
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    crit = c["result"]["criteria"]
    assert [x["points"] for x in crit] == [5.5, 4]     # half points, clamped to each criterion's max
    assert crit[1]["flagged"] and not crit[0]["flagged"]
    text = (root / ".correction" / "jobs" / job["id"] / "text" / f"{c['id']}.txt").read_text(encoding="utf-8")
    assert "1.42" in text and "Transcription" in text
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}",
                   json={"overrides": {"2": {"points": 3, "comment": "Il manque l'incertitude."}}, "confirmed": True})
    assert r.json()["result"]["total"] == 8.5
    assert client.get("/api/correction/status").json()["training"]["lab_feedback"] == 1
    # the next report of this lab gets the teacher's corrections as examples
    assert CR.Store(root).lab_examples(f"{C}/pendule")[0]["criteria"][1]["points"] == 3


def test_lab_job_uses_the_grid_of_its_travail_a_remettre(client, root, monkeypatch):
    FakeOllama.calls = []
    prompts = []

    class Spy(FakeOllama):
        def chat(self, model, prompt, **kw):
            prompts.append(prompt)
            return super().chat(model, prompt, **kw)
    monkeypatch.setattr(CR, "Ollama", Spy)
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "remettre": {"variants": [
        {"name": "Fichier Excel", "text": "x", "fichiers": ["excel"],
         "grille": [{"criterion": "Tableau", "points": 4}, {"criterion": "Graphique", "points": 6}]},
        {"name": "Rapport complet", "text": "y", "fichiers": ["pdf", "excel"],
         "grille": [{"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 10},
                    {"criterion": "Conclusion", "points": 4}]},
        {"name": "Feuille", "text": "z"}]}}, "corps"))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    src = [x for x in client.get("/api/correction/sources").json()["labs"] if x["id"] == f"{C}/pendule"]
    assert [(x["variant"], x["grid_total"]) for x in src] == [("Fichier Excel", 10), ("Rapport complet", 20)]
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule", "variant": "Feuille"},
                    files=[("files", ("a.png", _png(), "image/png"))])
    assert r.status_code == 422                       # no grid for this way of handing in
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule", "variant": "Inconnu"},
                    files=[("files", ("a.png", _png(), "image/png"))])
    assert r.status_code == 422
    r = client.post("/api/correction/jobs", data={"kind": "lab", "lab": f"{C}/pendule", "variant": "Rapport complet"},
                    files=[("files", ("roy.png", _png(), "image/png"))])
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    assert job["variant"] == "Rapport complet" and job["variant_name"] == "Rapport complet"
    assert [g["criterion"] for g in job["grid"]] == ["Mesures", "Analyse", "Conclusion"]
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    assert c["result"]["max"] == 20 and len(c["result"]["criteria"]) == 3
    assert c["result"]["missing_files"] == ["PDF", "Excel"]   # a scan only: the PDF and the Excel are missing
    assert "Travail remis : Rapport complet (fichiers attendus : PDF, Excel)" in prompts[-1]
    assert "Conclusion" in prompts[-1] and "Graphique" not in prompts[-1]
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}", json={"confirmed": True})
    assert r.json()["result"]["missing_files"] == ["PDF", "Excel"]
    # examples come only from corrections marked with the same grid
    st = CR.Store(root)
    excel = Lab.from_dict(C, "pendule", LabStore(root).get(C, "pendule").meta_dict(), "").grid_for("Fichier Excel")
    assert len(st.lab_examples(f"{C}/pendule", grid=excel)) == 0
    assert len(st.lab_examples(f"{C}/pendule", grid=LabStore(root).get(C, "pendule").grid_for("Rapport complet"))) == 1
    # the marks land in a result set of that « travail à remettre »
    sets = [s for s in client.get("/api/resultats/sets").json() if s["lab"] == f"{C}/pendule"]
    assert len(sets) == 1 and sets[0]["variant"] == "Rapport complet" and "(Rapport complet)" in sets[0]["title"]
    full = client.get(f"/api/resultats/sets/{sets[0]['id']}").json()
    assert [c["label"] for c in full["columns"]] == ["Mesures", "Analyse", "Conclusion"]


# ------------------------------------------------------------------ copies sent from a phone (QR code)
def _jpeg(w=400, h=300) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(b, "JPEG")
    return b.getvalue()


def test_phone_upload_flow(client, exported, monkeypatch):
    from examgen import correction_phone as PH
    L, plan = exported
    FakeOllama.key = CR.exam_key(L, plan.to_dict(L))
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434",
                                                   "phone_url": "http://192.168.1.20:8765"}})
    r = client.post("/api/correction/phone", json={"kind": "exam", "course": C, "folder": "Examen_1_A26"})
    assert r.status_code == 200, r.text
    ph = r.json()
    assert ph["url"].startswith("http://192.168.1.20:8765/m/") and ph["qr"].lstrip().startswith("<svg")
    token = ph["url"].rsplit("/", 1)[1]
    assert len(token) >= 30

    # the phone: its page, the exam's name, then two copies (one of two pages)
    page = client.get(f"/m/{token}")
    assert page.status_code == 200 and "phone.js" in page.text
    assert client.get("/m/phone.js").status_code == 200
    assert client.get(f"/m/{token}/info").json()["title"].startswith(C)
    r = client.post(f"/m/{token}/copy", data={"name": "Léa Tremblay"},
                    files=[("photos", ("p1.jpg", _jpeg(), "image/jpeg")), ("photos", ("p2.jpg", _jpeg(300, 400), "image/jpeg"))])
    assert r.status_code == 200 and r.json()["copy"] == {**r.json()["copy"], "file": "Lea_Tremblay.pdf", "pages": 2}
    assert client.post(f"/m/{token}/copy", files=[("photos", ("p.jpg", _jpeg(), "image/jpeg"))]).json()["n_copies"] == 2
    assert client.post(f"/m/{token}/copy", files=[("photos", ("p.jpg", b"not an image", "image/jpeg"))]).status_code == 422
    # a wrong token reaches nothing
    assert client.get("/m/nope").status_code == 404
    assert client.post("/m/nope/copy", files=[("photos", ("p.jpg", _jpeg(), "image/jpeg"))]).status_code == 404

    st = client.get(f"/api/correction/phone/{ph['id']}").json()
    assert [c["file"] for c in st["copies"]] == ["Lea_Tremblay.pdf", "copie_02.pdf"]
    assert client.get(f"/api/correction/phone/{ph['id']}/files/Lea_Tremblay.pdf").headers["content-type"] == "application/pdf"
    client.delete(f"/api/correction/phone/{ph['id']}/copies/copie_02.pdf")

    # the teacher launches the reading with the phone's copies, no file from the computer
    r = client.post("/api/correction/jobs", data={"kind": "exam", "course": C, "folder": "Examen_1_A26", "phone": ph["id"]})
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    assert [c["files"] for c in job["copies"]] == [["Lea_Tremblay.pdf"]]
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    assert len(c["pages"]) == 2                                   # both photos, as pages
    # the phone session is over: its link and its files are gone
    assert client.get(f"/m/{token}").status_code == 404
    assert client.get(f"/api/correction/phone/{ph['id']}").status_code == 404

    # expired QR code
    s = PH.create(L.root, "local", "exam", "x", {})
    s.expires = 0
    assert client.get(f"/m/{s.token}").status_code == 410


def test_phone_url_choice(monkeypatch):
    from examgen import correction_phone as PH
    assert PH.phone_url("http://x/", desktop=False, configured="https://cours.cegep.ca/") == ("https://cours.cegep.ca", "")
    assert PH.phone_url("https://coursegen.cegep.ca/", desktop=False) == ("https://coursegen.cegep.ca", "")
    monkeypatch.setattr(PH, "lan_ip", lambda: "192.168.0.9")
    base, warn = PH.phone_url("http://127.0.0.1:8765/", desktop=False)
    assert base == "http://192.168.0.9:8765" and warn
    monkeypatch.setattr(PH, "ensure_lan_server", lambda port=8766: 8766)
    assert PH.phone_url("http://127.0.0.1:51234/", desktop=True) == ("http://192.168.0.9:8766", "")


BAREME = {"questions": [
    {"title": "Pendule simple", "type": "developpement", "parts": [
        {"label": "Période", "value": "2,01", "unit": "s", "points": 3},
        {"label": "Explication", "value": "", "unit": "", "points": 2, "criteria": "La période ne dépend pas de la masse"}]},
    {"title": "", "type": "conceptuel", "points": 1, "answer": "c", "n_choices": 4},
]}


def test_typed_key_checked():
    k = CR.clean_key(json.dumps(BAREME))
    q1, q2 = k["questions"]
    assert q1["points"] == 5 and [p["key"] for p in q1["parts"]] == ["a", "b"] and q1["parts"][0]["value"] == 2.01
    assert q2["answer"] == "C" and q2["points"] == 1
    qs = CR.typed_key(k)[1]
    assert qs[0].parts[0].sigfigs == 3 and qs[0].parts[1].criteria
    # the AI sees the parts, never the expected answers nor the criteria
    txt = CR.structure_prompt(qs)
    assert "Période" in txt and "2,01" not in txt and "2.01" not in txt and "masse" not in txt
    bad = [{"questions": []},
           {"questions": [{"type": "developpement", "parts": [{"label": "x", "value": "deux", "points": 1}]}]},
           {"questions": [{"type": "developpement", "parts": [{"label": "x", "value": "", "points": 1}]}]},
           {"questions": [{"type": "conceptuel", "points": 1, "answer": "F", "n_choices": 4}]},
           {"questions": [{"type": "developpement", "parts": [{"label": "x", "value": "1", "points": -1}]}]},
           "pas du json"]
    for b in bad:
        with pytest.raises(CR.CorrectionError):
            CR.clean_key(b if isinstance(b, str) else json.dumps(b))
    # graded like a generated exam: the number within tolerance, the letter, the criterion by hand
    reads = [{"question": 1, "part": "a", "value": "2,0", "unit": "s", "choice": "", "confidence": 0.9},
             {"question": 1, "part": "b", "value": "indépendante de m", "unit": "", "choice": "", "confidence": 0.9},
             {"question": 2, "part": "", "value": "", "unit": "", "choice": "c", "confidence": 0.9}]
    g = CR.grade_exam(qs, reads, {"1/b": 2}, 2.0, 0.7)
    a, b = g["questions"][0]["parts"]
    assert a["correct"] and b["expected"].startswith("La période") and b["points"] == 2
    assert g["total"] == 6 and g["max"] == 6


def test_typed_key_job_flow(client, monkeypatch):
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    FakeOllama.key = CR.typed_key(CR.clean_key(BAREME))
    FakeOllama.calls = []
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    r = client.post("/api/correction/jobs", data={"kind": "exam", "key": "{}"}, files=[("files", ("a.png", _png(), "image/png"))])
    assert r.status_code == 422
    # QR code for a phone, without any generated exam
    r = client.post("/api/correction/phone", json={"kind": "exam", "typed_key": True, "title": "Mini-test 2"})
    assert r.status_code == 200 and r.json()["title"] == "Mini-test 2"
    client.delete(f"/api/correction/phone/{r.json()['id']}")
    r = client.post("/api/correction/jobs", data={"kind": "exam", "title": "Mini-test 2", "key": json.dumps(BAREME)},
                    files=[("files", ("tremblay_lea.png", _png(), "image/png"))])
    assert r.status_code == 200, r.text
    assert r.json()["typed_key"] and r.json()["key"]["questions"][0]["parts"][0]["value"] == 2.01
    job = _wait(client, r.json()["id"])
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    assert c["version"] == 1 and set(job["versions"]) == {"1"}
    q1, q2 = c["result"]["questions"]
    assert q1["parts"][0]["correct"] and q2["parts"][0]["correct"]
    assert q1["parts"][1]["flagged"] and q1["parts"][1]["expected"].startswith("La période")
    assert c["result"]["total"] == 4 and c["result"]["max"] == 6

    # the teacher gives the explanation its points and confirms: the marks reach the results
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}", json={"overrides": {"1/b": 1.5}, "confirmed": True})
    assert r.status_code == 200 and r.json()["result"]["total"] == 5.5
    sets = client.get("/api/resultats/sets").json()
    rs = next(s for s in sets if s.get("title", "").startswith("Mini-test 2"))
    full = client.get(f"/api/resultats/sets/{rs['id']}").json()
    assert full["students"][0]["name"] == "Léa Tremblay"

    # the barème changes (the key of a) was wrong, worth 4 now): graded again, no new reading
    n = len(FakeOllama.calls)
    new = json.loads(json.dumps(BAREME))
    new["questions"][0]["parts"][0].update(value="5", points=4)
    r = client.put(f"/api/correction/jobs/{job['id']}/key", json={"key": new, "title": "Mini-test 2 (corrigé)"})
    assert r.status_code == 200, r.text
    j = r.json()
    c = j["copies"][0]
    assert j["title"] == "Mini-test 2 (corrigé)" and len(FakeOllama.calls) == n
    assert not c["result"]["questions"][0]["parts"][0]["correct"]
    assert c["result"]["total"] == 2.5 and c["result"]["max"] == 7
    assert client.put(f"/api/correction/jobs/{job['id']}/key", json={"key": {"questions": []}}).status_code == 422
    full = client.get(f"/api/resultats/sets/{rs['id']}").json()
    assert sum(p["points"] for q in full["versions"]["1"] for p in q["parts"]) == 7
    csv = client.get(f"/api/correction/jobs/{job['id']}/grades.csv")
    assert "Léa Tremblay" in csv.text


def test_partial_points_from_the_demarche():
    # generic démarche when the barème has none: 40 % understanding, 40 % development, half points rounded down
    assert CR.default_steps(5) == [{"text": CR.DEFAULT_STEPS[0][0], "points": 2.0}, {"text": CR.DEFAULT_STEPS[1][0], "points": 2.0}]
    assert CR.default_steps(0.5) == []
    assert CR.steps_from_note("2 pts schéma, 3 pts équation; 1 pt unité", 6) == [
        {"text": "schéma", "points": 2}, {"text": "équation", "points": 3}, {"text": "unité", "points": 1}]
    assert CR.steps_from_note("2 pts schéma, 5 pts équation", 6) == []   # more than the part: ignored
    spec = json.loads(json.dumps(BAREME))
    spec["questions"][0]["parts"][0]["steps"] = [{"text": "Période d'un pendule T = 2π√(L/g)", "points": 1.5},
                                                 {"text": "", "points": 9}]   # an empty row is dropped
    k = CR.clean_key(spec)
    assert k["questions"][0]["parts"][0]["steps"] == [{"text": "Période d'un pendule T = 2π√(L/g)", "points": 1.5}]
    qs = CR.typed_key(k)[1]
    a = qs[0].parts[0]
    assert a.steps and not a.default_steps
    assert not qs[0].parts[1].steps          # a part graded by hand gets no generic démarche
    txt = CR.structure_prompt(qs)
    assert "étape 1. Période d'un pendule" in txt and "2,01" not in txt
    bad = json.loads(json.dumps(spec))
    bad["questions"][0]["parts"][0]["steps"] = [{"text": "x", "points": 99}]
    with pytest.raises(CR.CorrectionError):
        CR.clean_key(bad)
    # wrong final answer: the steps seen done earn their points; a right one earns the whole part
    reads = [{"question": 1, "part": "a", "value": "9", "unit": "s", "choice": "", "confidence": 0.9}]
    dm = [{"question": 1, "part": "a", "step": 1, "found": True, "confidence": 0.9}]
    g = CR.grade_exam(qs, reads, {}, 2.0, 0.7, dm)
    pa = g["questions"][0]["parts"][0]
    assert not pa["correct"] and pa["points"] == 1.5 and pa["steps"][0]["found"] and not pa["flagged"]
    assert any("démarche" in n for n in pa["notes"])
    # an unsure judgment is flagged for the teacher
    g = CR.grade_exam(qs, reads, {}, 2.0, 0.7, [{**dm[0], "confidence": 0.3}])
    assert g["questions"][0]["parts"][0]["flagged"]
    reads[0]["value"] = "2,01"
    g = CR.grade_exam(qs, reads, {}, 2.0, 0.7, dm)
    assert g["questions"][0]["parts"][0]["points"] == 3
    # merged over the pages: seen done on any page wins
    merged = CR.merge_demarche([{"page": 1, "steps": [{"question": 1, "part": "a)", "step": 1, "found": False, "confidence": 0.9}]},
                                {"page": 2, "steps": [{"question": 1, "part": "a", "step": 1, "found": True, "confidence": 0.6}]}])
    assert merged == [{"question": 1, "part": "a", "step": 1, "found": True, "confidence": 0.6, "page": 2}]


def test_bank_bareme_steps_scaled():
    from examgen.generate import scaled_bareme
    from examgen.model import GradeItem
    item = GradeItem.from_dict({"part": "a", "points": 10, "steps": [{"text": "Équation", "points": 4}, {"text": "", "points": 1}]})
    assert item.steps == [{"text": "Équation", "points": 4.0}] and item.to_dict()["steps"] == [{"text": "Équation", "points": 4}]

    class Q:
        bareme = [item, GradeItem("b", 10)]
    out = scaled_bareme(Q, 10)
    assert out[0].points == 5 and out[0].steps == [{"text": "Équation", "points": 2.0}]
    steps, generic = CR._steps_of(out[1], 5, True)
    assert generic and sum(s["points"] for s in steps) <= 5


class SloppyOllama(FakeOllama):
    """Reads a copy whose final answer of 1 a) is wrong but whose principle is right."""

    def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
        out = super().chat(model, prompt, system=system, images=images, schema=schema, num_ctx=num_ctx)
        if schema is not CR.READ_SCHEMA:      # the comments drafted once the copy is graded
            return out
        assert "Démarche de la question 1 a)" in prompt
        for a in out["answers"]:
            if a["question"] == 1 and a["part"] == "a":
                a["value"] = "7,5"
        out["steps"] = [{"question": 1, "part": "a", "step": 1, "found": True, "confidence": 0.95},
                        {"question": 1, "part": "a", "step": 2, "found": False, "confidence": 0.9}]
        return out


def test_demarche_job_flow(client, monkeypatch):
    monkeypatch.setattr(CR, "Ollama", SloppyOllama)
    FakeOllama.key = CR.typed_key(CR.clean_key(BAREME))
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    r = client.post("/api/correction/jobs", data={"kind": "exam", "title": "Mini-test 3", "key": json.dumps(BAREME)},
                    files=[("files", ("gagnon_max.png", _png(), "image/png"))])
    assert r.status_code == 200, r.text
    job = _wait(client, r.json()["id"])
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    a = c["result"]["questions"][0]["parts"][0]
    # 3 points: generic démarche 1 pt (understanding) + 1 pt (development); the understanding was seen
    assert not a["correct"] and a["default_steps"] and [s["found"] for s in a["steps"]] == [True, False]
    assert a["points"] == 1 and c["result"]["total"] == 2
    assert job["versions"]["1"][0]["parts"][0]["steps"]
    # the teacher ticks the development too
    dm = [{**d, "found": True, "confidence": 1} for d in c["demarche"]]
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}", json={"demarche": dm})
    assert r.status_code == 200 and r.json()["result"]["questions"][0]["parts"][0]["points"] == 2
    # the barème gets its own démarche: graded again without the AI, unknown steps count as not seen
    new = json.loads(json.dumps(BAREME))
    new["questions"][0]["parts"][0]["steps"] = [{"text": "Bonne formule", "points": 2}]
    j = client.put(f"/api/correction/jobs/{job['id']}/key", json={"key": new}).json()
    a = j["copies"][0]["result"]["questions"][0]["parts"][0]
    assert a["points"] == 2 and not a["default_steps"]


def _graded(root, **kw):
    """A lab correction with one confirmed copy, as the reading and the teacher leave it."""
    store = CR.Store(root)
    job = CR.new_job(store, kind="lab", title="Le pendule", lab=f"{C}/pendule", files=[("tremblay.png", _png())], **kw)
    crit = [{"index": i + 1, "points": p, "points_max": m} for i, (p, m) in enumerate([(5, 6), (3, 4)])]
    job["copies"][0].update(status="done", confirmed=True, confirmed_at="2026-10-20T10:00:00", student="Léa Tremblay",
                            result={"total": 8, "max": 10, "flags": 0, "criteria": crit})
    store.save(job)
    return job


def test_place_of_a_lab_correction(client, root):
    """Course and session of each correction; the marks follow when the teacher changes the session."""
    LabStore(root).save(Lab.from_dict(C, "pendule", {"title": "Le pendule", "grille": {"criteria": [
        {"criterion": "Mesures", "points": 6}, {"criterion": "Analyse", "points": 4}]}}, "corps"))
    job = _graded(root)
    CR.Store(root).update(job["id"], lambda j: j.update(created_at="2026-10-20T09:00:00"))   # made before sessions were kept
    got = client.get("/api/correction/jobs").json()[0]
    assert (got["course"], got["session"], got["typed_key"]) == (C, "A26", False)
    old = client.get("/api/resultats/sets").json()
    assert [(s["course"], s["session"], s["n_students"]) for s in old] == [(C, "A26", 1)]
    full = client.get(f"/api/resultats/sets/{old[0]['id']}").json()
    full["students"][0]["group"] = "3"
    client.put(f"/api/resultats/sets/{old[0]['id']}", json={"students": full["students"]})

    url = f"/api/correction/jobs/{job['id']}/place"
    assert client.put(url, json={"session": "automne"}).status_code == 422
    assert client.put(url, json={"session": ""}).status_code == 422
    r = client.put(url, json={"session": "h26", "course": ""})
    assert r.status_code == 200 and (r.json()["course"], r.json()["session"]) == (C, "H26")
    sets = client.get("/api/resultats/sets").json()
    assert [(s["session"], s["n_students"], s["title"]) for s in sets] == [("H26", 1, "Laboratoire : Le pendule · H26")]
    row = client.get(f"/api/resultats/sets/{sets[0]['id']}").json()["students"][0]
    assert row["name"] == "Léa Tremblay" and row["group"] == "3"

    # a student typed by hand stays in the old session, with their evaluation
    rows = client.get(f"/api/resultats/sets/{sets[0]['id']}").json()["students"]
    rows.append({"id": "", "name": "Max Côté", "scores": {"total": 7}, "source": "manuel", "absent": False})
    assert client.put(f"/api/resultats/sets/{sets[0]['id']}", json={"students": rows}).status_code == 200
    client.put(url, json={"session": "A26"})
    sets = client.get("/api/resultats/sets").json()
    assert {(s["session"], s["n_students"]) for s in sets} == {("A26", 1), ("H26", 1)}


def test_place_of_an_exam_graded_with_a_bareme(client, root):
    store = CR.Store(root)
    key = CR.clean_key(BAREME)
    job = CR.new_job(store, kind="exam", title="Mini-test", key=key, files=[("lea.png", _png())])
    res = CR.grade_exam(CR.typed_key(key)[1], [], {"1/a": 3}, 2, 0.7)
    job["copies"][0].update(status="done", version=1, confirmed=True, confirmed_at="2026-10-20T10:00:00", result=res)
    store.save(job)
    assert client.get("/api/correction/jobs").json()[0]["course"] == ""
    url = f"/api/correction/jobs/{job['id']}/place"
    assert client.put(url, json={"course": "999-XXX", "session": "A26"}).status_code == 422
    r = client.put(url, json={"course": C, "session": "H27"})
    assert r.status_code == 200 and (r.json()["course"], r.json()["session"]) == (C, "H27")
    sets = client.get("/api/resultats/sets").json()
    assert [(s["course"], s["session"], s["title"]) for s in sets] == [(C, "H27", "Mini-test · H27")]


def test_place_of_a_produced_exam_is_the_exams(client, exported):
    L, _ = exported
    job = CR.new_job(CR.Store(L.root), kind="exam", title="t", course=C, folder="Examen_1_A26", files=[("lea.png", _png())])
    got = client.get("/api/correction/jobs").json()[0]
    assert (got["course"], got["session"]) == (C, "A26")
    assert client.put(f"/api/correction/jobs/{job['id']}/place", json={"course": C, "session": "H27"}).status_code == 422


def test_new_correction_keeps_the_course_and_session_chosen(client, monkeypatch):
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    data = {"kind": "exam", "title": "Mini-test", "key": json.dumps(BAREME), "course": C, "session": "H27", "start": "false"}
    r = client.post("/api/correction/jobs", data=data, files=[("files", ("a.png", _png(), "image/png"))])
    assert r.status_code == 200 and (r.json()["course"], r.json()["session"]) == (C, "H27")
    r = client.post("/api/correction/jobs", data={**data, "course": "999-XXX"}, files=[("files", ("a.png", _png(), "image/png"))])
    assert r.status_code == 422


# ------------------------------------------------------------------ late copies added to an existing correction
def _color_png(color: str) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 50), color).save(b, "PNG")
    return b.getvalue()


def _pdf(color: str) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (40, 50), color).save(b, "PDF")
    return b.getvalue()


def _exam_job(client, exported, monkeypatch, files):
    L, plan = exported
    FakeOllama.key = CR.exam_key(L, plan.to_dict(L))
    FakeOllama.calls = []
    monkeypatch.setattr(CR, "Ollama", FakeOllama)
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    r = client.post("/api/correction/jobs", data={"kind": "exam", "course": C, "folder": "Examen_1_A26"},
                    files=[("files", (n, b, "application/octet-stream")) for n, b in files])
    assert r.status_code == 200, r.text
    return _wait(client, r.json()["id"])


def _add(client, job_id, files, **data):
    return client.post("/api/correction/jobs", data={"job": job_id, **data},
                       files=[("files", (n, b, "application/octet-stream")) for n, b in files])


def test_late_copy_leaves_the_graded_ones_alone(client, exported, monkeypatch):
    L, _ = exported
    red = _pdf("red")
    job = _exam_job(client, exported, monkeypatch, [("roy.pdf", red)])
    c1 = job["copies"][0]
    part = next(f"{q['number']}/{p['key']}" for q in c1["result"]["questions"] for p in q["parts"])
    client.put(f"/api/correction/jobs/{job['id']}/copies/{c1['id']}",
               json={"student": "Camille Roy", "overrides": {part: 0}, "confirmed": True})
    before = client.get(f"/api/correction/jobs/{job['id']}").json()["copies"][0]
    d = L.root / ".correction" / "jobs" / job["id"]
    saved = {p: p.read_bytes() for sub in ("files", "pages") for p in (d / sub).iterdir()}
    calls = len(FakeOllama.calls)

    # same stem as the graded copy, other type: it must not take over its page images
    r = _add(client, job["id"], [("roy.png", _color_png("blue"))])
    assert r.status_code == 200, r.text
    assert r.json()["added"] == {"ids": ["c2"], "known": [], "n_known": 0}
    after = _wait(client, job["id"])
    assert after["copies"][0] == before
    assert all(p.read_bytes() == b for p, b in saved.items())
    c2 = after["copies"][1]
    assert c2["status"] == "done" and not c2["confirmed"] and c2["added_at"] and c2["files"] == ["roy_2.png"]
    assert len(FakeOllama.calls) == calls + 1                    # only the new page was read
    assert after["n_copies"] == 2 and after["n_confirmed"] == 1 and after["status"] == "done"

    # the same file again, a wrong type, nothing, an unknown correction: refused, and nothing changes
    r = _add(client, job["id"], [("autre_nom.pdf", red)])
    assert r.status_code == 422 and "Déjà dans cette correction" in r.json()["detail"]
    assert _add(client, job["id"], [("a.png", _color_png("green")), ("notes.xlsx", b"x")]).status_code == 422
    assert client.post("/api/correction/jobs", data={"job": job["id"]}).status_code == 422
    assert _add(client, "0" * 12, [("a.png", _color_png("green"))]).status_code == 404
    assert client.get(f"/api/correction/jobs/{job['id']}").json()["n_copies"] == 2
    assert sorted(p.name for p in (d / "files").iterdir()) == ["roy.pdf", "roy_2.png"]


def test_late_copy_joins_a_reading_under_way(client, exported, monkeypatch):
    import threading
    job = _exam_job(client, exported, monkeypatch, [("a.png", _color_png("red"))])
    gate, reading = threading.Event(), threading.Event()

    class Slow(FakeOllama):
        def chat(self, *a, **kw):
            reading.set()
            assert gate.wait(10)
            return super().chat(*a, **kw)
    monkeypatch.setattr(CR, "Ollama", Slow)
    assert _add(client, job["id"], [("b.png", _color_png("green"))]).status_code == 200
    assert reading.wait(10)
    r = _add(client, job["id"], [("c.png", _color_png("blue"))])
    assert r.status_code == 200 and r.json()["running"]
    assert [c["status"] for c in r.json()["copies"]] == ["done", "running", "queued"]
    gate.set()
    done = _wait(client, job["id"])
    assert [(c["id"], c["status"]) for c in done["copies"]] == [("c1", "done"), ("c2", "done"), ("c3", "done")]


def test_late_zip_keeps_only_the_new_students(client, exported, monkeypatch):
    import zipfile

    def zipped(**who):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for i, (n, data) in enumerate(who.items()):
                z.writestr(f"{n.replace('_', ' ')}_{i + 11}_assignsubmission_file/copie.png", data)
        return b.getvalue()
    job = _exam_job(client, exported, monkeypatch, [("remises.zip", zipped(Marie_Tremblay=_color_png("red")))])
    # the whole group downloaded again; Marie's file was even changed since
    r = _add(client, job["id"], [("remises.zip", zipped(Marie_Tremblay=_color_png("pink"), Jean_Roy=_color_png("blue")))])
    assert r.status_code == 200, r.text
    assert r.json()["added"] == {"ids": ["c2"], "known": ["Marie Tremblay"], "n_known": 1}
    assert [c["student"] for c in _wait(client, job["id"])["copies"]] == ["Marie Tremblay", "Jean Roy"]


def test_late_copy_replaces_the_absence_in_the_results(client, exported, monkeypatch):
    job = _exam_job(client, exported, monkeypatch, [("a.png", _color_png("red"))])
    url = f"/api/correction/jobs/{job['id']}"
    client.put(f"{url}/copies/c1", json={"student": "Camille Roy", "confirmed": True})
    sid = client.get("/api/resultats/sets").json()[0]["id"]
    from examgen import results as RS
    L, _ = exported
    store = RS.Store(L.root)
    rs = store.load(sid)
    RS.merge_rows(rs, [{"name": "Paul Absent", "da": "2345678", "group": "02", "absent": True}])
    store.save(rs)
    _add(client, job["id"], [("paul.png", _color_png("blue"))])
    _wait(client, job["id"])
    client.put(f"{url}/copies/c2", json={"student": "Paul Absent", "confirmed": True})
    client.get("/api/resultats/sets")
    rows = {s["name"]: s for s in store.load(sid)["students"]}
    assert set(rows) == {"Camille Roy", "Paul Absent"}
    p = rows["Paul Absent"]
    assert not p["absent"] and p["scores"] and (p["da"], p["group"]) == ("2345678", "02")


# ------------------------------------------------------------------ a model that repeats itself without end
LOOP = '{"error":"prediction aborted, token repeat limit reached"}'


def _http_500(monkeypatch, answer):
    """Ollama over HTTP: answer(body) gives the reply's text, or None for the « token repeat limit » error."""
    import urllib.error
    sent = []

    def urlopen(rq, timeout=None):
        body = json.loads(rq.data)
        sent.append(body)
        text = answer(body)
        if text is None:
            raise urllib.error.HTTPError(rq.full_url, 500, "error", {}, io.BytesIO(LOOP.encode()))
        return io.BytesIO(json.dumps({"message": {"content": text}}).encode())
    monkeypatch.setattr(CR.urllib.request, "urlopen", urlopen)
    return sent


def test_loop_is_asked_again_with_other_settings(monkeypatch):
    sent = _http_500(monkeypatch, lambda b: None if b["options"]["temperature"] < 0.5 else '{"ok": true}')
    assert CR.Ollama("localhost:11434").chat("qwen4", "p", schema={"type": "object"}) == {"ok": True}
    assert [b["options"]["temperature"] for b in sent] == [0, 0.3, 0.7]
    assert all(b["options"]["num_ctx"] == 16384 and b["think"] is False for b in sent)

    sent = _http_500(monkeypatch, lambda b: None)
    with pytest.raises(CR.OllamaLoop, match="qwen4 se répète sans fin"):
        CR.Ollama("localhost:11434").chat("qwen4", "p")
    assert len(sent) == 3


def _loop_job(tmp_path, pages):
    key = CR.clean_key({"questions": [{"title": "Q", "type": "developpement", "points": 5, "parts": [
        {"label": "v", "value": 3.2, "unit": "m/s", "points": 5}]}]})
    st = CR.Store(tmp_path)
    job = CR.new_job(st, kind="exam", title="t", files=[(f"p{i}.png", _png()) for i in range(pages)], key=key)
    st.update(job["id"], lambda j: j.update(copies=[{**j["copies"][0], "files": [f"p{i}.png" for i in range(pages)]}]))
    ctx = CR.Context(st, CR.settings({"correction": {"url": "http://localhost:11434"}}), exam=CR.typed_key(key))
    return st, ctx, job["id"]


def _run_now(st, ctx, jid):
    CR.start(ctx, jid)
    for _ in range(200):
        if not CR.is_running(jid):
            return st.load(jid)
        time.sleep(0.02)
    raise AssertionError("never finished")


def test_one_looping_page_keeps_the_rest_of_the_copy(tmp_path, monkeypatch):
    read = json.dumps({"student_name": "Roy", "version": None, "steps": [], "answers": [
        {"question": 1, "part": "a", "value": "3,2", "unit": "m/s", "choice": "", "confidence": 0.9}]})
    _http_500(monkeypatch, lambda b: None if "Page 2 de" in b["messages"][-1]["content"] else read)
    st, ctx, jid = _loop_job(tmp_path, 3)
    job = _run_now(st, ctx, jid)
    c = job["copies"][0]
    assert c["status"] == "done", c.get("error")
    assert c["unread_pages"] == [2] and len(c["pages"]) == 3 and c["student"] == "Roy"
    assert c["result"]["total"] == 5
    assert CR.summary(job)["n_flags"] == c["result"]["flags"] + 1
    # read again with a model that does not loop: the warning goes away
    _http_500(monkeypatch, lambda b: read)
    st.update(jid, lambda j: j["copies"][0].update(status="pending"))
    assert _run_now(st, ctx, jid)["copies"][0]["unread_pages"] == []


def test_every_page_looping_is_an_error(tmp_path, monkeypatch):
    _http_500(monkeypatch, lambda b: None)
    st, ctx, jid = _loop_job(tmp_path, 2)
    c = _run_now(st, ctx, jid)["copies"][0]
    assert c["status"] == "error" and "se répète sans fin" in c["error"]


def test_looping_page_of_a_scanned_lab_report(tmp_path, monkeypatch):
    from types import SimpleNamespace
    seen = []

    class AI:
        def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
            if schema is None:
                seen.append(1)
                if len(seen) == 2:
                    raise CR.OllamaLoop("boucle")
                return "Transcription"
            assert CR.UNREAD_TEXT in prompt
            return {"criteria": [], "summary": ""}
    monkeypatch.setattr(CR, "_ollama", lambda ctx: AI())
    monkeypatch.setattr(CR, "lab_prompt", lambda lab, report, *a: report)
    monkeypatch.setattr(CR, "missing_files", lambda *a: [])
    monkeypatch.setattr(CR, "grade_lab", lambda *a: {"criteria": [], "total": 0, "max": 0, "flags": 0})
    st = CR.Store(tmp_path)
    (tmp_path / "files").mkdir()
    for n in ("a.png", "b.png"):
        (tmp_path / "files" / n).write_bytes(_png())
    ctx = CR.Context(st, CR.settings({"correction": {"url": "http://localhost:11434"}}), lab=SimpleNamespace(id="l", grid=[SimpleNamespace(criterion="Mesures")]))
    out = CR._process_lab(ctx, tmp_path, {"id": "c1", "files": ["a.png", "b.png"]})
    assert out["unread_pages"] == [2]


# ------------------------------------------------------------------ the reprise: its own versions, key and marks
@pytest.fixture()
def with_reprise(exported):
    """The exported exam, and the reprise generated later in the same folder."""
    L, plan = exported
    folder = L.exports_dir / C / "Examen_1_A26"
    req = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2026-10-29", "n_versions": 1, "makeup": True, "seed": 7})
    rep = plan_exam(L, req)
    (folder / "record_reprise.json").write_text(json.dumps(rep.to_dict(L), default=str), encoding="utf-8")
    return L, plan, rep


class RepriseOllama(FakeOllama):
    """A cover that says « Reprise », then a perfect page of the questions it was asked about."""
    makeup = True
    prompts: list = []

    def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
        if schema not in (CR.READ_SCHEMA, CR.READ_SCHEMA_MAKEUP):
            return super().chat(model, prompt, system=system, images=images, schema=schema, num_ctx=num_ctx)
        RepriseOllama.prompts.append(prompt)
        answers = []
        for v, qs in FakeOllama.key.items():
            if CR.structure_prompt(qs) in prompt:   # it can only answer the questions listed
                FakeOllama.key, old = {1: qs}, FakeOllama.key
                answers = super().chat(model, prompt, images=images, schema=schema)["answers"]
                FakeOllama.key = old
                break
        out = {"student_name": "Léa Tremblay", "version": None if self.makeup else 1, "answers": answers, "steps": []}
        return {**out, "makeup": self.makeup} if schema is CR.READ_SCHEMA_MAKEUP else out


def _reprise_job(client, with_reprise, monkeypatch, *, seen=True, **data):
    L, plan, rep = with_reprise
    FakeOllama.key = CR.exam_key(L, plan.to_dict(L)) | CR.makeup_key(L, rep.to_dict(L))
    FakeOllama.calls = []
    RepriseOllama.prompts = []
    monkeypatch.setattr(RepriseOllama, "makeup", seen)
    monkeypatch.setattr(CR, "Ollama", RepriseOllama)
    cfg = client.get("/api/config").json()
    client.put("/api/config", json={"correction": {**cfg["correction"], "url": "http://localhost:11434"}})
    r = client.post("/api/correction/jobs", data={"kind": "exam", "course": C, "folder": "Examen_1_A26", **data},
                    files=[("files", ("lea.png", _png(), "image/png"))])
    assert r.status_code == 200, r.text
    return _wait(client, r.json()["id"])


def _all_right(copy):
    auto = [p for q in copy["result"]["questions"] for p in q["parts"] if p["expected"] not in ("", None)]
    return bool(auto) and all(p["correct"] for p in auto)


def _marks(client, makeup):
    s = next((s for s in client.get("/api/resultats/sets").json() if bool(s["makeup"]) is makeup), None)
    return client.get(f"/api/resultats/sets/{s['id']}").json()["students"] if s else []


def test_printed_version_of_a_reprise():
    exam = {1: [], 2: [], 101: []}
    assert CR.printed_version(["Examen 1\nReprise\n20 octobre 2026"], exam) == 101
    assert CR.printed_version(["203-SN3-RE · Examen 1 Reprise · Page 1 de 5"], exam) == 101
    assert CR.printed_version(["Version 2\nLa reprise du moteur est lente."], exam) == 2
    assert CR.printed_version(["Examen 1", "Forme B 2"], exam, "Forme B") == 2
    assert CR.printed_version(["Aucune mention"], exam) is None
    two = {1: [], 101: [], 102: []}
    assert CR.printed_version(["Reprise 2 · Page 1 de 5"], two) == 102 and CR.printed_version(["Reprise"], two) is None
    assert [CR.version_name(v) for v in (2, 101, 102)] == ["Version 2", "Reprise", "Reprise 2"]


def test_reprise_is_a_choice_with_its_own_key(client, with_reprise, monkeypatch):
    L, _, rep = with_reprise
    src = [e for e in client.get("/api/correction/sources").json()["exams"] if e["folder"] == "Examen_1_A26"]
    assert [(e["makeup"], e["n_versions"], e["date"]) for e in src] == [(False, 2, "2026-10-15"), (True, 1, "2026-10-29")]
    job = _reprise_job(client, with_reprise, monkeypatch, makeup="true")
    assert job["makeup"] and job["title"].endswith("(reprise)") and set(job["versions"]) == {"101"}
    c = job["copies"][0]
    assert c["version"] == 101 and _all_right(c) and len(RepriseOllama.prompts) == 1
    assert [q["question_id"] for q in c["result"]["questions"]] == [p.question_id for p in rep.versions[0].placed]
    client.put(f"/api/correction/jobs/{job['id']}/copies/{c['id']}", json={"confirmed": True})
    rows = _marks(client, True)
    assert [(r["name"], r["version"]) for r in rows] == [("Léa Tremblay", 1)] and _marks(client, False) == []
    assert "Reprise" in client.get(f"/api/correction/jobs/{job['id']}/grades.csv").text


def test_reprise_scan_recognized_in_the_regular_correction(client, with_reprise, monkeypatch):
    job = _reprise_job(client, with_reprise, monkeypatch)
    assert set(job["versions"]) == {"1", "2", "101"}
    c = job["copies"][0]
    assert c["version"] == 101 and c["version_source"] == "ia" and _all_right(c)
    # read first with the regular questions, then again with those of the reprise
    assert len(RepriseOllama.prompts) == 2 and "makeup" in RepriseOllama.prompts[0]


def test_teacher_moves_a_copy_to_the_reprise(client, with_reprise, monkeypatch):
    job = _reprise_job(client, with_reprise, monkeypatch, seen=False)
    url = f"/api/correction/jobs/{job['id']}/copies/{job['copies'][0]['id']}"
    c = client.put(url, json={"confirmed": True}).json()
    assert c["version"] == 1 and c["read_version"] == 1 and len(_marks(client, False)) == 1
    c = client.put(url, json={"version": 101}).json()
    assert c["version"] == 101 and c["read_version"] == 1
    assert _marks(client, False) == [] and len(_marks(client, True)) == 1   # the mark changes set with the copy
    # read again: the teacher's choice is kept, with the questions of the reprise
    client.post(f"/api/correction/jobs/{job['id']}/run", json={"copies": [c["id"]]})
    c = _wait(client, job["id"])["copies"][0]
    assert (c["version"], c["read_version"], c["version_source"]) == (101, 101, "professeur") and _all_right(c)


def test_deleted_reprise_never_graded_with_another_key(client, with_reprise, monkeypatch):
    L, _, _ = with_reprise
    job = _reprise_job(client, with_reprise, monkeypatch)
    before = job["copies"][0]["result"]["total"]
    (L.exports_dir / C / "Examen_1_A26" / "record_reprise.json").unlink()
    r = client.put(f"/api/correction/jobs/{job['id']}/options", json={"ai_points": False})
    assert r.status_code == 200 and r.json()["copies"][0]["version"] == 101 and r.json()["copies"][0]["result"]["total"] == before
    r = client.put(f"/api/correction/jobs/{job['id']}/copies/{job['copies'][0]['id']}", json={"confirmed": True})
    assert r.status_code == 422 and "Reprise" in r.json()["detail"]


def test_reprise_alone_in_its_session(client, exported, monkeypatch):
    """Written in January: the folder of that session holds only the reprise, here in a teacher's course folder."""
    L, _ = exported
    folder = L.exports_dir / C / "H27" / "Marie" / "Examens" / "Examen_1_H27"
    folder.mkdir(parents=True)
    req = ExamRequest.from_dict({"course": C, "exam_number": 1, "date": "2027-01-20", "n_versions": 1, "makeup": True, "seed": 7})
    (folder / "record_reprise.json").write_text(json.dumps(plan_exam(L, req).to_dict(L), default=str), encoding="utf-8")
    e = next(e for e in client.get("/api/correction/sources").json()["exams"] if e["folder"] == "Examen_1_H27")
    assert (e["course"], e["makeup"], e["session"]) == (C, True, "H27")
    r = client.post("/api/correction/phone", json={"kind": "exam", "course": C, "folder": "Examen_1_H27"})
    assert r.status_code in (404, 409)
