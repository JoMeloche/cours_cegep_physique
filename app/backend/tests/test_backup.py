"""Sauvegarde des notes et des corrections: archive, automatic backups, restore (merge / replace), bad archives."""
import io
import json
import os
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from examgen import backup as BK

SET_A = "aaaaaaaaaaaa"
SET_B = "bbbbbbbbbbbb"
JOB = "cccccccccccc"


def _fill(root):
    res = root / ".resultats"
    res.mkdir(parents=True)
    (res / f"{SET_A}.json").write_text(json.dumps({"id": SET_A, "kind": "exam", "course": "203-SN3-RE",
                                                  "folder": "Examen_1_A26", "makeup": False,
                                                  "students": [{"name": "Tremblay", "points": {"1a": 4}}]}),
                                       encoding="utf-8")
    job = root / ".correction" / "jobs" / JOB
    (job / "files").mkdir(parents=True)
    (job / "pages").mkdir()
    (job / "job.json").write_text(json.dumps({"id": JOB, "kind": "exam", "copies": [{"confirmed": True}]}),
                                  encoding="utf-8")
    (job / "files" / "Tremblay.pdf").write_bytes(b"%PDF-1.4 copie")
    (job / "pages" / "Tremblay-1.png").write_bytes(b"\x89PNG page")
    tr = root / ".correction" / "training"
    tr.mkdir()
    (tr / "exam_reads.jsonl").write_text(json.dumps({"id": "e1", "teacher": {}}) + "\n", encoding="utf-8")
    (root / ".correction" / "phone" / "tok").mkdir(parents=True)   # phone links: never saved


def test_archive_holds_marks_and_corrections(tmp_path):
    root = tmp_path / "lib"
    _fill(root)
    data = BK.to_bytes(root, copies=False)
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert "manifest.json" in names
    assert f"resultats/{SET_A}.json" in names
    assert f"correction/jobs/{JOB}/job.json" in names
    assert "correction/training/exam_reads.jsonl" in names
    assert not any("/files/" in n or "/pages/" in n or "phone" in n for n in names)
    with_copies = zipfile.ZipFile(io.BytesIO(BK.to_bytes(root, copies=True))).namelist()
    assert f"correction/jobs/{JOB}/files/Tremblay.pdf" in with_copies
    info = BK.inspect(io.BytesIO(data))
    assert info["evaluations"] == 1 and info["corrections"] == 1
    assert info["manifest"]["examples"] == 1


def test_restore_merge_and_replace(tmp_path):
    src = tmp_path / "src"
    _fill(src)
    archive = tmp_path / "a.zip"
    BK.write_archive(src, archive, copies=True)

    # into an empty library: everything comes back
    dst = tmp_path / "dst"
    dst.mkdir()
    out = BK.restore(dst, archive, mode="merge")
    assert out["added"] == {"evaluations": 1, "corrections": 1, "examples": 1}
    assert (dst / ".resultats" / f"{SET_A}.json").is_file()
    assert (dst / ".correction" / "jobs" / JOB / "pages" / "Tremblay-1.png").read_bytes() == b"\x89PNG page"
    assert not list(dst.glob(".restauration-*"))

    # merge again: what is here stays, nothing doubles
    (dst / ".resultats" / f"{SET_A}.json").write_text(json.dumps({"id": SET_A, "kind": "exam", "students": []}))
    out = BK.restore(dst, archive, mode="merge")
    assert out["added"] == {"evaluations": 0, "corrections": 0, "examples": 0}
    assert json.loads((dst / ".resultats" / f"{SET_A}.json").read_text())["students"] == []
    assert len((dst / ".correction" / "training" / "exam_reads.jsonl").read_text().splitlines()) == 1

    # the same exam under another id is not added twice
    other = tmp_path / "other"
    (other / ".resultats").mkdir(parents=True)
    (other / ".resultats" / f"{SET_B}.json").write_text(json.dumps(
        {"id": SET_B, "kind": "exam", "course": "203-SN3-RE", "folder": "Examen_1_A26", "makeup": False}))
    out = BK.restore(other, archive, mode="merge")
    assert out["added"]["evaluations"] == 0 and out["kept"]["evaluations"] == 1

    # replace: the archive's version wins, extra evaluations go
    (dst / ".resultats" / f"{SET_B}.json").write_text(json.dumps({"id": SET_B, "kind": "lab"}))
    out = BK.restore(dst, archive, mode="replace")
    assert sorted(p.name for p in (dst / ".resultats").iterdir()) == [f"{SET_A}.json"]
    assert json.loads((dst / ".resultats" / f"{SET_A}.json").read_text())["students"][0]["name"] == "Tremblay"


@pytest.mark.parametrize("name", ["../evil.json", "resultats/../../x.json", "/etc/passwd", "config.yaml",
                                  "correction/jobs/cccccccccccc/files/../../../x", "resultats/notanid.json"])
def test_bad_archives_are_refused(tmp_path, name):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": 1, "kind": "notes-corrections"}))
        z.writestr(name, "{}")
    p = tmp_path / "bad.zip"
    p.write_bytes(buf.getvalue())
    with pytest.raises(BK.BackupError):
        BK.restore(tmp_path / "lib", p)
    assert not (tmp_path / "evil.json").exists()


def test_not_a_backup(tmp_path):
    with pytest.raises(BK.BackupError):
        BK.inspect(io.BytesIO(b"not a zip"))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("questions/x.tex", "")
    with pytest.raises(BK.BackupError):
        BK.inspect(io.BytesIO(buf.getvalue()))


def test_automatic_backups_and_rotation(tmp_path):
    root = tmp_path / "lib"
    folder = tmp_path / "sauvegardes"
    assert not BK.due(root, folder, 1)            # nothing to save yet
    _fill(root)
    assert BK.due(root, folder, 1)
    BK.save_to_folder(root, folder, copies=False, keep=2)
    assert not BK.due(root, folder, 1)            # saved, nothing changed since
    # a change, but the last archive is recent
    later = time.time() + 5
    os.utime(root / ".resultats" / f"{SET_A}.json", (later, later))
    assert not BK.due(root, folder, 1)
    assert BK.due(root, folder, 0)
    for i in range(3):
        p = folder / f"{BK.PREFIX}_2020-01-0{i + 1}_000000.zip"
        p.write_bytes(b"x")
        os.utime(p, (1_577_836_800 + i, 1_577_836_800 + i))
    (folder / f"{BK.PREFIX}-avant-restauration_2019-01-01_000000.zip").write_bytes(b"x")
    BK.prune(folder, 2)
    names = [a["name"] for a in BK.archives(folder)]
    assert len([n for n in names if n.startswith(BK.PREFIX + "_")]) == 2
    assert any("avant-restauration" in n for n in names)        # never removed by the rotation


@pytest.fixture()
def client(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    root.mkdir()
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.setenv("EXAMGEN_DESKTOP", "1")
    monkeypatch.setenv("EXAM_APP_HOME", str(root))
    from examgen.api import app
    return TestClient(app), root


def test_api_download_settings_restore(client, tmp_path):
    c, root = client
    _fill(root)
    st = c.get("/api/sauvegarde").json()
    assert st["evaluations"] == 1 and st["corrections"] == 1 and not st["auto"]

    r = c.get("/api/sauvegarde/archive?copies=true")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    archive = r.content
    assert f"correction/jobs/{JOB}/files/Tremblay.pdf" in zipfile.ZipFile(io.BytesIO(archive)).namelist()

    # the backup folder: not inside the library
    assert c.put("/api/sauvegarde", json={"folder": str(root / "x")}).status_code == 422
    folder = tmp_path / "cle_usb"
    st = c.put("/api/sauvegarde", json={"folder": str(folder), "every_hours": 4, "keep": 5}).json()
    assert st["auto"] and st["every_hours"] == 4 and st["keep"] == 5
    assert len(st["archives"]) == 1 and st["up_to_date"]          # a first archive right away
    # the general settings save does not erase it
    c.put("/api/config", json={"school": "Cégep", "backup": {"folder": ""}})
    assert c.get("/api/sauvegarde").json()["folder"] == str(folder)
    assert c.post("/api/sauvegarde/now").status_code == 200

    # replace from the downloaded archive: a safety archive is made first
    (root / ".resultats" / f"{SET_B}.json").write_text(json.dumps({"id": SET_B, "kind": "lab"}))
    r = c.post("/api/sauvegarde/restore", files={"file": ("s.zip", archive, "application/zip")},
               data={"mode": "replace"})
    assert r.status_code == 200, r.text
    assert "avant-restauration" in r.json()["safety"]
    assert not (root / ".resultats" / f"{SET_B}.json").exists()

    # an archive of the folder, by name
    name = c.get("/api/sauvegarde").json()["archives"][-1]["name"]
    r = c.post("/api/sauvegarde/inspect", data={"name": name})
    assert r.status_code == 200 and r.json()["evaluations"] == 1
    assert c.post("/api/sauvegarde/inspect", data={"name": "../config.yaml"}).status_code == 404

    bad = c.post("/api/sauvegarde/restore", files={"file": ("x.zip", b"nope", "application/zip")})
    assert bad.status_code == 422


def test_web_cannot_choose_a_folder(tmp_path, monkeypatch):
    root = tmp_path / "lib"
    root.mkdir()
    monkeypatch.setenv("EXAMGEN_AUTH", "0")
    monkeypatch.delenv("EXAMGEN_DESKTOP", raising=False)
    monkeypatch.setenv("EXAM_APP_HOME", str(root))
    from examgen.api import app
    c = TestClient(app)
    assert c.put("/api/sauvegarde", json={"folder": str(tmp_path / "f")}).status_code == 403
    assert not c.get("/api/sauvegarde").json()["editable"]
