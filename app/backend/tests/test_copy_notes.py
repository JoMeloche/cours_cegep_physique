"""Ink, typed notes and AI comments on a copy, and the corrected copy as a PDF."""
import io
import time
import zipfile

import pytest

from examgen import backup as BK
from examgen import copy_notes as CN
from examgen import corrected_pdf as CP
from examgen import correction as CR
from test_correction import FakeOllama, _wait, client, root  # noqa: F401  (fixtures)

KEY = {"questions": [
    {"title": "Chute", "type": "developpement", "points": 5, "parts": [
        {"label": "vitesse", "value": "4,2", "unit": "m/s", "points": 3},
        {"label": "temps", "value": "2", "unit": "s", "points": 2}]},
    {"title": "", "type": "conceptuel", "points": 1, "answer": "B", "n_choices": 4}]}


class ExamOllama(FakeOllama):
    """Reads a copy with 1 a) wrong, 1 b) right; comments what lost points."""
    prompts: list = []

    def chat(self, model, prompt, *, system="", images=None, schema=None, num_ctx=16384):
        if schema is CN.COMMENT_SCHEMA:
            ExamOllama.prompts.append(prompt)
            assert images
            return {"comments": [{"question": 1, "part": "a)", "comment": "Bonne équation, mais Δt est mal isolé."},
                                 {"question": 1, "part": "b", "comment": "jamais demandé"}, "bruit"]}
        return {"student_name": "Léa Tremblay", "version": 1, "steps": [], "answers": [
            {"question": 1, "part": "a", "value": "9,9", "unit": "m/s", "choice": "", "confidence": 0.9, "y": 0.4},
            {"question": 1, "part": "b", "value": "2", "unit": "s", "choice": "", "confidence": 0.9, "y": 0.6},
            {"question": 2, "part": "", "value": "", "unit": "", "choice": "C", "confidence": 0.9, "y": 0.8}]}


def _photo(w=600, h=800):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(b, "JPEG")
    return b.getvalue()


def stroke(i="abcd1", **kw):
    return {"id": i, "t": "pen", "c": "#dc2626", "w": 0.004, "p": [0.1, 0.1, 0.2, 0.2, 0.3, 0.1], **kw}


@pytest.fixture()
def job(client, monkeypatch):  # noqa: F811
    import json
    monkeypatch.setattr(CR, "Ollama", ExamOllama)
    ExamOllama.prompts = []
    client.put("/api/config", json={"correction": {**client.get("/api/config").json()["correction"], "url": "http://localhost:11434"}})
    r = client.post("/api/correction/jobs", data={"kind": "exam", "key": json.dumps(KEY), "title": "Examen 1"},
                    files=[("files", ("lea.jpg", _photo(), "image/jpeg")), ("files", ("noe.jpg", _photo(), "image/jpeg"))])
    assert r.status_code == 200, r.text
    return _wait(client, r.json()["id"])


def part(copy, key="a"):
    return next(p for p in copy["result"]["questions"][0]["parts"] if p["key"] == key)


def test_ai_comments_what_lost_points(client, job):  # noqa: F811
    c = job["copies"][0]
    assert part(c)["comment"] == part(c)["comment_auto"] == "Bonne équation, mais Δt est mal isolé."
    assert part(c, "b")["comment"] == ""                                  # full points: nothing asked, nothing kept
    assert len(ExamOllama.prompts) == 2 and "partie « b »" not in ExamOllama.prompts[0]
    url = f"/api/correction/jobs/{job['id']}/copies/{c['id']}"
    put = lambda **p: client.put(url, json=p).json()  # noqa: E731
    assert part(put(comments={"1/a": "Revoir le chapitre 2."}))["comment"] == "Revoir le chapitre 2."
    assert part(put(comments={"1/a": ""}))["comment"] == ""                # the teacher wants none
    assert part(put(comments={"1/a": None}))["comment"].startswith("Bonne équation")
    # the teacher corrects the reading: the AI's comment was about another answer
    reads = [{**r, "value": "8,8"} if r["part"] == "a" else r for r in c["reads"]]
    assert part(put(reads=reads))["comment"] == ""
    r = client.post(url + "/comments").json()
    for _ in range(100):
        st = client.get(f"/api/correction/bareme/draft/{r['job']}").json()
        if st["status"] != "running":
            break
        time.sleep(0.02)
    assert st["status"] == "done" and part(st["result"])["comment"].startswith("Bonne équation")
    assert "8,8 m/s" in ExamOllama.prompts[-1]


def test_unreachable_ai_keeps_the_grading(client, monkeypatch):  # noqa: F811
    class Fails(ExamOllama):
        def chat(self, model, prompt, *, schema=None, **kw):
            if schema is CN.COMMENT_SCHEMA:
                raise CR.OllamaError("Réponse du modèle illisible")
            return super().chat(model, prompt, schema=schema, **kw)
    import json
    monkeypatch.setattr(CR, "Ollama", Fails)
    client.put("/api/config", json={"correction": {**client.get("/api/config").json()["correction"], "url": "http://localhost:11434"}})
    r = client.post("/api/correction/jobs", data={"kind": "exam", "key": json.dumps(KEY)},
                    files=[("files", ("lea.jpg", _photo(), "image/jpeg"))])
    c = _wait(client, r.json()["id"])["copies"][0]
    assert c["status"] == "done" and c["result"]["total"] == 2 and part(c)["comment"] == ""


def test_ink_saved_as_operations(client, job, root):  # noqa: F811
    url = f"/api/correction/jobs/{job['id']}/copies/c1/ink"
    assert client.get(url).json() == {"pages": {}}
    ops = [{"page": 1, "add": stroke()}, {"page": 1, "add": stroke("abcd2", t="marker", p=[0.5, 1.7])}]
    assert client.post(url, json={"ops": ops}).json() == {"strokes": 2}
    assert client.post(url, json={"ops": ops}).json() == {"strokes": 2}     # sent twice: no double
    assert client.get(url).json()["pages"]["1"][1]["p"] == [0.5, 1.0]       # kept on the page
    # another device adds; removing here leaves its stroke
    client.post(url, json={"ops": [{"page": 1, "add": stroke("other1")}]})
    client.post(url, json={"ops": [{"page": 1, "remove": "abcd1"}]})
    assert [s["id"] for s in client.get(url).json()["pages"]["1"]] == ["abcd2", "other1"]
    for bad in ({"page": 2, "add": stroke()}, {"page": 1, "add": stroke(c="red")}, {"page": 1, "add": stroke(p=[0.1])},
                {"page": 1, "add": stroke("../x")}, "x"):
        assert client.post(url, json={"ops": [bad]}).status_code == 422, bad
    assert client.get(url.replace("/c1/", "/c9/")).status_code == 404
    names = [n for n, _ in BK.entries(root, copies=False)]
    assert f"correction/jobs/{job['id']}/ink/c1.json" in names


def test_notes_typed_on_the_copy(client, job):  # noqa: F811
    url = f"/api/correction/jobs/{job['id']}/copies/c1"
    put = lambda n: client.put(url, json={"note": n})  # noqa: E731
    a = {"id": "note1", "text": "Attention aux unités", "anchor": {"page": 1, "x": 0.2, "y": 0.3}}
    assert put(a).json()["notes"] == [a]
    put({"id": "note2", "text": "Beau schéma", "anchor": {"page": 9}})
    c = put({"id": "note1", "anchor": {"page": 1, "x": 0.5, "y": 0.5}}).json()      # moved, text kept
    assert c["notes"][0]["text"] == a["text"] and c["notes"][0]["anchor"]["x"] == 0.5
    assert c["notes"][1]["anchor"] is None
    assert [n["id"] for n in put({"id": "note1", "text": " "}).json()["notes"]] == ["note2"]
    assert put({"id": "../1", "text": "x"}).status_code == 422


def _text(pdf: bytes) -> list[str]:
    from pypdf import PdfReader
    return [p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages]


def test_corrected_copy_downloads(client, job):  # noqa: F811
    base = f"/api/correction/jobs/{job['id']}"
    client.post(f"{base}/copies/c1/ink", json={"ops": [{"page": 1, "add": stroke()}, {"page": 1, "add": stroke("dot1", p=[0.5, 0.5])}]})
    client.put(f"{base}/copies/c1", json={"confirmed": True, "summary": "Bon travail <b>Léa</b> & continue",
                                          "note": {"id": "note1", "text": "Schéma clair : 3 × 10⁻² Ω", "anchor": {"page": 1, "x": 0.2, "y": 0.3}}})
    r = client.get(f"{base}/copies/c1/corrected.pdf")
    assert r.status_code == 200 and "Lea_Tremblay_corrige.pdf" in r.headers["content-disposition"]
    first, page = _text(r.content)
    assert "Léa Tremblay" in first and "2 / 6" in first and "33,3 %" in first and "Bon travail <b>Léa</b> & continue" in first
    assert "provisoire" not in first and "Schéma clair : 3 × 10⁻² Ω" in first
    assert "0/3" in page and "mal isolé" in page and "Schéma clair" in page
    assert "provisoire" in _text(client.get(f"{base}/copies/c2/corrected.pdf").content)[0]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"{base}/corrected.zip").content))
    assert z.testzip() is None
    assert z.namelist() == ["Lea_Tremblay_corrige.pdf", "Lea_Tremblay_corrige_2.pdf", "notes.csv"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"{base}/corrected.zip?confirmed=true").content))
    assert z.namelist() == ["Lea_Tremblay_corrige.pdf", "notes.csv"]
    client.put(f"{base}/copies/c1", json={"confirmed": False})
    assert client.get(f"{base}/corrected.zip?confirmed=true").status_code == 422


def test_many_long_comments_stay_on_the_page():
    items = [{"key": str(i), "label": str(i), "title": "Critère " + "x" * 80, "score": "1/2", "tone": "partial", "text": "mot " * 300,
              "y": 0.9} for i in range(12)]
    CP._fonts()
    out, _ = CP._bubbles(items, 792)
    assert out[0]["top"] >= 0 and out[-1]["top"] + out[-1]["h"] <= 792
    assert all(a["top"] + a["h"] <= b["top"] + 0.01 for a, b in zip(out, out[1:]))


# ------------------------------------------------------------------ voice comments
MP3 = b"\xff\xf3\x64\xc4" + b"\x00" * 400


def _say(client, job, key, data=MP3, copy=0, **form):  # noqa: F811
    c = job["copies"][copy]
    return client.post(f"/api/correction/jobs/{job['id']}/copies/{c['id']}/audio", data={"key": key, "seconds": "72.4", **form},
                       files={"file": ("x.mp3", data, "audio/mpeg")})


def test_voice_comments(client, job, root):  # noqa: F811
    folder = root / ".correction" / "jobs" / job["id"] / "audio"
    cid = job["copies"][0]["id"]
    url = f"/api/correction/jobs/{job['id']}/copies/{cid}"
    first = _say(client, job, "1/a").json()["audio"]["1/a"]
    assert first["seconds"] == 72.4
    r = client.get(f"/api/correction/jobs/{job['id']}/audio/{first['file']}")
    assert r.content == MP3 and r.headers["content-type"] == "audio/mpeg"
    again = _say(client, job, "1/a").json()["audio"]["1/a"]                 # recorded again: the old file goes
    assert [p.name for p in folder.iterdir()] == [again["file"]] != [first["file"]]
    # refused: not an MP3, nothing there, a comment that does not exist, a file outside the folder
    assert _say(client, job, "1/a", b"<html>").status_code == 422
    assert _say(client, job, "1/a", b"").status_code == 422
    assert _say(client, job, "9/z").status_code == 404
    assert _say(client, job, "n:../../x").status_code == 422
    assert client.get(f"/api/correction/jobs/{job['id']}/audio/..%2Fjob.json").status_code == 404
    assert len(list(folder.iterdir())) == 1
    # a comment only spoken, placed on the page; its text can be typed then cleared, and it goes with its recording
    c = _say(client, job, "n:abcd1234", anchor='{"page": 1, "x": 0.5, "y": 0.3}').json()
    assert c["notes"] == [{"id": "abcd1234", "text": "", "anchor": {"page": 1, "x": 0.5, "y": 0.3}}]
    put = lambda note: client.put(url, json={"note": {"id": "abcd1234", **note}}).json()  # noqa: E731
    assert put({"text": "Voir ici"})["notes"][0]["text"] == "Voir ici"
    assert put({"text": ""})["notes"][0]["anchor"]["y"] == 0.3
    assert put({"remove": True})["notes"] == [] and len(list(folder.iterdir())) == 1
    _say(client, job, "n:abcd1234", anchor='{"page": 1}')
    c = client.delete(url + "/audio", params={"key": "n:abcd1234"}).json()
    assert c["notes"] == [] and list(c["audio"]) == ["1/a"] and len(list(folder.iterdir())) == 1


def test_voice_comments_are_handed_back(client, job, root):  # noqa: F811
    from pypdf import PdfReader
    _say(client, job, "1/a")
    _say(client, job, "n:abcd1234", anchor='{"page": 1, "x": 0.5, "y": 0.3}')
    _say(client, job, "general")
    cid = job["copies"][0]["id"]
    r = client.get(f"/api/correction/jobs/{job['id']}/copies/{cid}/corrected.zip")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = sorted(z.namelist())
    assert [n.split("_corrige", 1)[1] for n in names] == [".pdf", "_audio_C1.mp3", "_audio_Q1a.mp3", "_audio_general.mp3"], names
    assert z.read(names[1]) == MP3
    pdf = PdfReader(io.BytesIO(z.read(names[0])))
    assert sorted(pdf.attachments) == ["audio_C1.mp3", "audio_Q1a.mp3", "audio_general.mp3"]
    summary, page = (" ".join(p.extract_text().split()) for p in pdf.pages[:2])
    for name in ("audio_C1.mp3", "audio_Q1a.mp3", "audio_general.mp3"):
        assert f"Commentaire audio (1:12) : {name}" in summary
    assert "audio_Q1a.mp3" in page and "audio_C1.mp3" in page and "general" not in page
    group = zipfile.ZipFile(io.BytesIO(client.get(f"/api/correction/jobs/{job['id']}/corrected.zip").content)).namelist()
    assert len([n for n in group if n.endswith(".mp3")]) == 3 and "notes.csv" in group
    # the recordings cannot be made again: every backup has them, even without the copies
    names = [n for n, _ in BK.entries(root, copies=False)]
    assert len([n for n in names if "/audio/" in n]) == 3
