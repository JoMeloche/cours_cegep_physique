"""Keep a teacher's work in two places: on their computer (desktop app) and on the cégep's server (web app).

The desktop app signs in to the server with the teacher's account (remote.py) and exchanges one ZIP each way:

    manifest.json                   format, version, and the modification time of every file
    questions/<course>/<topic>/…    my questions (created, imported or modified: not the unchanged starter bank)
    figures/<file>                  my figures (those that differ from the starter bank's)
    exams/ labs/ echeanciers/ calendars/ plans_de_cours/ quizzes/ formulas/ templates/   as they are
    config.yaml                     my settings (written only where there are none yet)

Merging never deletes: a file missing here is added, an identical one is skipped, and when both sides changed
the newer one wins (a question replaced this way keeps its previous version in its history).

The server also sends the questions colleagues share with the teacher, kept apart in `colleagues/<id>__<name>/`
of the desktop library: they are the « banque des collègues » of the desktop app, read-only, refreshed at
each synchronisation.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from . import sources as SRC
from .library import Library

FORMAT = "examgen-sync"
VERSION = 1
FOLDERS = ("exams", "labs", "echeanciers", "calendars", "plans_de_cours", "quizzes", "formulas", "templates",
           "simulations")   # simulations: sim.yaml, sim.html, scene.py (the videos are rendered again)
MAX_ARCHIVE = 300 * 1024 * 1024
MAX_UNPACKED = 2 * 1024 ** 3      # once unpacked: a small ZIP must not fill the server's memory or disk (zip bomb)
MAX_ENTRIES = 100_000
COLLEAGUES_DIR = "colleagues"
_QFILE_RE = re.compile(r"(\.sol)?\.(ya?ml|tex)$")
_SEG_RE = re.compile(r"^[^\x00-\x1f<>:\"|?*\\/]{1,200}$")


class SyncError(ValueError):
    pass


def _safe(name: str) -> str:
    p = PurePosixPath(name)
    if name.startswith("/") or "\\" in name or not p.parts:
        raise SyncError(f"Chemin refusé : {name!r}")
    for seg in p.parts:
        if seg in {".", ".."} or seg.startswith(".") or not _SEG_RE.match(seg):
            raise SyncError(f"Chemin refusé : {name!r}")
    return p.as_posix()


def _own_question_files(L: Library) -> list[Path]:
    seed = SRC.seed_root()
    out: list[Path] = []
    for q in L._load_all().values():
        if SRC.is_integrated(L, q, seed):
            continue
        folder = L.questions_dir / q.course / q.topic
        for n in SRC._files(q):
            if (folder / n).is_file():
                out.append(folder / n)
    return out


def _own_figures(L: Library) -> list[Path]:
    seed = SRC.seed_root()
    if not L.figures_dir.is_dir():
        return []
    out = []
    for f in sorted(L.figures_dir.iterdir()):
        if not f.is_file() or f.name.startswith("."):
            continue
        theirs = seed / "figures" / f.name if seed else None
        if theirs and theirs.is_file() and theirs.stat().st_size == f.stat().st_size and theirs.read_bytes() == f.read_bytes():
            continue
        out.append(f)
    return out


def build_archive(L: Library) -> bytes:
    """My own work as one ZIP (see the module docstring)."""
    root = L.root
    files = _own_question_files(L) + _own_figures(L)
    for folder in FOLDERS:
        d = root / folder
        if d.is_dir():
            files += [p for p in sorted(d.rglob("*")) if p.is_file() and not any(s.startswith(".") for s in p.relative_to(root).parts)
                      and not (folder == "simulations" and p.suffix == ".mp4")]
    if (root / "config.yaml").is_file():
        files.append(root / "config.yaml")
    buf = io.BytesIO()
    mtimes: dict[str, float] = {}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        for p in files:
            rel = p.relative_to(root).as_posix()
            mtimes[rel] = p.stat().st_mtime
            z.write(p, rel)
        z.writestr("manifest.json", json.dumps({"format": FORMAT, "version": VERSION, "files": mtimes}, ensure_ascii=False))
    return buf.getvalue()


def _open(data: bytes) -> tuple[zipfile.ZipFile, dict[str, Any]]:
    if len(data) > MAX_ARCHIVE:
        raise SyncError("Archive trop grosse")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        man = json.loads(z.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise SyncError(f"Archive de synchronisation illisible : {exc}") from exc
    if man.get("format") != FORMAT:
        raise SyncError("Ce fichier n'est pas une archive de synchronisation CourseGen")
    _check_size(z)
    return z, man


def _check_size(z: zipfile.ZipFile) -> None:
    """Refuse archives whose content is much bigger than the file (sizes are those the ZIP declares: zipfile never
    reads more than that)."""
    infos = z.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNPACKED:
        raise SyncError("Archive trop grosse une fois décompressée")


def merge_archive(L: Library, data: bytes) -> dict[str, int]:
    """Bring an archive into the library: add what is missing, keep the newer of two different versions."""
    z, man = _open(data)
    allowed = {"questions", "figures", *FOLDERS}
    report = {"added": 0, "updated": 0, "same": 0, "kept": 0}
    root = L.root.resolve()
    changed_questions = False
    snapped: set[str] = set()
    with z:
        for rel, mtime in (man.get("files") or {}).items():
            rel = _safe(rel)
            top = rel.split("/", 1)[0]
            if rel != "config.yaml" and top not in allowed:
                continue
            dest = (root / rel).resolve()
            if root not in dest.parents:
                raise SyncError(f"Chemin refusé : {rel!r}")
            try:
                blob = z.read(rel)
            except KeyError:
                continue
            if dest.is_file():
                if dest.read_bytes() == blob:
                    report["same"] += 1
                    continue
                if rel == "config.yaml" or dest.stat().st_mtime >= float(mtime):
                    report["kept"] += 1
                    continue
                parts = rel.split("/")
                if top == "questions" and len(parts) == 4:
                    stem = _QFILE_RE.sub("", parts[3])
                    qid = f"{parts[1]}/{parts[2]}/{stem}"
                    if qid not in snapped:
                        snapped.add(qid)
                        L._snapshot(qid, reason="remplacée par la synchronisation")
                report["updated"] += 1
            else:
                report["added"] += 1
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(blob)
            os.utime(dest, (time.time(), float(mtime)))
            changed_questions |= top == "questions"
    if changed_questions:
        L.reload()
        SRC.upgrade_starter_copies(L)   # an older app may send untouched copies of older starter questions
    return report


# ------------------------------------------------------------------ colleagues' shared questions
def colleagues_archive(view: Any) -> bytes:
    """Server side: the questions colleagues share with the viewer (a sharing.SharedLibrary), with their figures,
    grouped by colleague."""
    view._load_all()
    owners: dict[int, str] = {}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        seen: set[str] = set()
        for qid, o in view.origins.items():
            owners[o.owner_id] = o.owner_name
            src = o.library.get(o.original_id)
            folder = o.library.questions_dir / src.course / src.topic
            base = f"{COLLEAGUES_DIR}/{o.owner_id}"
            for n in SRC._files(src):
                if (folder / n).is_file():
                    z.write(folder / n, f"{base}/questions/{src.course}/{src.topic}/{n}")
            for fig in src.figures:
                fp = o.library.figures_dir / Path(fig).name
                key = f"{base}/figures/{fp.name}"
                if fp.is_file() and key not in seen:
                    seen.add(key)
                    z.write(fp, key)
        z.writestr("manifest.json", json.dumps({"format": FORMAT + "-colleagues", "version": VERSION,
                                                 "owners": {str(k): v for k, v in owners.items()}}, ensure_ascii=False))
    return buf.getvalue()


def _folder_name(owner_id: int, name: str) -> str:
    from .doc_import import slug
    return f"{owner_id}__{slug(name, 'collegue')}"


def store_colleagues(L: Library, data: bytes) -> dict[str, Any]:
    """Desktop side: replace the local copy of the colleagues' bank with the server's."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        man = json.loads(z.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise SyncError(f"Banque des collègues illisible : {exc}") from exc
    _check_size(z)
    owners = {int(k): str(v) for k, v in (man.get("owners") or {}).items()}
    base = L.root / COLLEAGUES_DIR
    tmp = L.root / f".{COLLEAGUES_DIR}-new"
    shutil.rmtree(tmp, ignore_errors=True)
    n = 0
    with z:
        for info in z.infolist():
            if info.filename == "manifest.json" or info.is_dir():
                continue
            rel = _safe(info.filename)
            parts = rel.split("/")
            if len(parts) < 4 or parts[0] != COLLEAGUES_DIR or not parts[1].isdigit() or parts[2] not in {"questions", "figures"}:
                continue
            oid = int(parts[1])
            dest = tmp / _folder_name(oid, owners.get(oid, "")) / "/".join(parts[2:])
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(info))
            n += rel.endswith(".yaml") and parts[2] == "questions"
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "owners.json").write_text(json.dumps({str(k): v for k, v in owners.items()}, ensure_ascii=False), encoding="utf-8")
    shutil.rmtree(base, ignore_errors=True)
    tmp.rename(base)
    return {"questions": n, "colleagues": len(owners)}


def cached_colleagues(root: Path) -> list[tuple[int, str, Path]]:
    """(owner id, name, folder) of the colleagues' questions kept on this computer."""
    base = Path(root) / COLLEAGUES_DIR
    if not base.is_dir():
        return []
    try:
        names = json.loads((base / "owners.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        names = {}
    out = []
    for d in sorted(base.iterdir()):
        oid, _, name = d.name.partition("__")
        if d.is_dir() and oid.isdigit() and (d / "questions").is_dir():
            out.append((int(oid), str(names.get(oid) or name.replace("_", " ")), d))
    return out
