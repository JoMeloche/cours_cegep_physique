"""Travaux à remettre (web app): homework and lab work that students download, then hand in, in their own space.

A teacher publishes a *remise*: an énoncé (PDF), the groups it is for, each with its due date, and the kinds of file
expected (PDF, Excel…). Each accepted student of those groups sees it, downloads it and hands in their files, from a
computer or a phone. Their copy goes straight into a correction of the Correction assistée, created with the first
one: the teacher downloads nothing and imports nothing.

    <private folder>/.correction/remises/<id>/
        remise.json                 what the teacher published
        enonce-<n>.pdf              what students download (a copy: the export or the lab may change or go)
        depots/<student id>/        what a student handed in: depot.json and the files as they were sent

What a student sent is kept here too, so a correction the teacher deletes can be made again from it.

Until the teacher reads their copy, a student can add, replace or remove files. After that, their copy is locked:
only the teacher can let them hand in again (`reopened`). A missing kind of file is a warning, never a refusal.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import shutil
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Any, Iterator

from . import correction as CR, results as RS, students as ST
from .auth import User
from .labs import FILE_KIND_LABELS, FILE_KINDS

KINDS = ("devoir", "lab")
MAX_FILES = 10                       # per student
MAX_FILE = 20 * 1024 * 1024          # under the 25 MB limit of deploy/Caddyfile
MAX_TOTAL = 60 * 1024 * 1024         # per student
MAX_STATEMENT = 20 * 1024 * 1024
IMAGES = set(FILE_KINDS["image"])
_NAME_RE = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,90}$")
_lock = threading.RLock()


class RemiseError(ValueError):
    pass


class Closed(RemiseError):
    """The student cannot hand in (any more)."""


def now() -> dt.datetime:
    """The server's local time (TZ), as the due dates are typed."""
    return dt.datetime.now().replace(microsecond=0)


def clean_due(v: Any) -> str:
    """'2026-10-12T23:59'; a date alone is the end of that day."""
    s = str(v or "").strip()
    try:
        d = dt.datetime.combine(dt.date.fromisoformat(s), dt.time(23, 59)) if len(s) == 10 else dt.datetime.fromisoformat(s)
    except ValueError as exc:
        raise RemiseError("Choisissez la date et l'heure de remise de chaque groupe.") from exc
    return d.replace(tzinfo=None).isoformat(timespec="minutes")


def labels(kinds: list[str]) -> list[str]:
    return [FILE_KIND_LABELS.get(k, k) for k in kinds]


def missing(formats: list[str], names: list[str]) -> list[str]:
    """The expected kinds of file that are not there, as shown (« Excel »)."""
    have = {Path(n).suffix.lower() for n in names}
    return labels([k for k in formats if not have & set(FILE_KINDS[k])])


# ------------------------------------------------------------------ storage
class Store:
    def __init__(self, private_root: Path):
        self.root = Path(private_root)
        self.dir = CR.base_dir(self.root) / "remises"

    def path(self, rid: str) -> Path:
        if not CR._ID_RE.match(rid or ""):
            raise RemiseError("Travail introuvable")
        return self.dir / rid

    def load(self, rid: str) -> dict[str, Any]:
        try:
            return json.loads((self.path(rid) / "remise.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RemiseError("Travail introuvable") from exc

    def save(self, r: dict[str, Any]) -> dict[str, Any]:
        _write(self.path(r["id"]) / "remise.json", r)
        return r

    def all(self) -> list[dict[str, Any]]:
        out = []
        for p in self.dir.glob("*/remise.json"):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(out, key=lambda r: (last_due(r), r["created_at"]), reverse=True)

    # -------------------------------------------------------------- what students handed in
    def depot_dir(self, rid: str, student_id: int) -> Path:
        return self.path(rid) / "depots" / str(int(student_id))

    def depot(self, rid: str, student_id: int) -> dict[str, Any] | None:
        try:
            return json.loads((self.depot_dir(rid, student_id) / "depot.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def depots(self, rid: str) -> list[dict[str, Any]]:
        ids = [p.parent.name for p in (self.path(rid) / "depots").glob("*/depot.json") if p.parent.name.isdigit()]
        out = [d for i in ids if (d := self.depot(rid, int(i))) and d["files"]]
        return sorted(out, key=lambda d: d["at"])

    def file(self, rid: str, student_id: int, name: str) -> Path | None:
        """A file handed in, by its stored name."""
        d = self.depot(rid, student_id)
        if d is None or name not in {f["file"] for f in d["files"]}:
            return None
        p = self.depot_dir(rid, student_id) / "files" / name
        return p if p.is_file() else None

    def statement(self, r: dict[str, Any], key: str) -> Path | None:
        """The énoncé of a group (« <plan>|<group> »)."""
        name = (r.get("statements") or {}).get(key)
        p = self.path(r["id"]) / name if name else None
        return p if p and p.is_file() else None


def _write(p: Path, data: dict[str, Any]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def target_key(c: dict[str, Any]) -> str:
    return f"{c.get('plan') or ''}|{c.get('group') or ''}"


def target_of(r: dict[str, Any], c: dict[str, Any]) -> dict[str, Any] | None:
    """The group of this remise that a class of a student (students.py) is, with its due date."""
    if (r["course"], r["session"]) != (c["course"], c["session"]):
        return None
    return next((t for t in r["targets"] if target_key(t) == target_key(c)), None)


def last_due(r: dict[str, Any]) -> str:
    return max((t["due"] for t in r["targets"]), default="")


# ------------------------------------------------------------------ the correction the copies go to
def _job(cs: CR.Store, r: dict[str, Any]) -> dict[str, Any] | None:
    try:
        return cs.load(r["job"]) if r.get("job") else None
    except CR.CorrectionError:       # deleted by the teacher
        return None


def _copy_of(job: dict[str, Any] | None, student_id: int) -> dict[str, Any] | None:
    return next((c for c in (job or {}).get("copies") or [] if (c.get("deposit") or {}).get("student_id") == student_id), None)


def _push(st: Store, r: dict[str, Any], d: dict[str, Any]) -> None:
    folder = st.depot_dir(r["id"], d["student_id"]) / "files"
    files = [(f["name"], (folder / f["file"]).read_bytes()) for f in d["files"] if (folder / f["file"]).is_file()]
    if files:                        # none: restored from a backup made without the copies
        CR.put_deposit(CR.Store(st.root), r["job"], files, d)


def ensure_job(st: Store, r: dict[str, Any]) -> dict[str, Any]:
    """The correction of this remise, with the copy of every student in it. Made when there is none (any more)."""
    with _lock:
        r = st.load(r["id"])
        cs = CR.Store(st.root)
        job = _job(cs, r)
        depots = st.depots(r["id"])
        if job is None:
            if not depots:
                raise RemiseError("Aucun étudiant n'a encore déposé son travail.")
            job = CR.new_job(cs, kind="lab" if r["kind"] == "lab" else "exam", title=r["title"], files=[], course=r["course"],
                             folder=r.get("folder") or "", lab=r.get("lab") or "", variant=r.get("variant") or "",
                             key=None if r["kind"] == "lab" or r.get("folder") else _plain_key(r), source="dépôt",
                             session=r["session"], empty=True, extra={"remise": r["id"]})
            r["job"] = job["id"]
            st.save(r)
        for d in depots:
            if _copy_of(job, d["student_id"]) is None:
                _push(st, r, d)
        return cs.load(job["id"])


def _plain_key(r: dict[str, Any]) -> dict[str, Any]:
    """The barème of a homework that was not made here: one mark for the whole, until the teacher details it."""
    return CR.clean_key({"questions": [{"title": r["title"], "type": "developpement", "parts": [
        {"label": "Travail complet", "value": None, "unit": "", "points": r.get("points") or 10, "criteria": "À corriger par l'enseignant"}]}]})


# ------------------------------------------------------------------ handing in
_SAVE_AS = {**dict.fromkeys((".doc", ".docx", ".odt", ".pages", ".rtf", ".gdoc"), "Enregistrez votre document en PDF, puis déposez le PDF."),
            **dict.fromkeys((".xls", ".ods", ".numbers", ".gsheet"), "Enregistrez votre classeur au format Excel (.xlsx), puis déposez-le."),
            **dict.fromkeys((".heic", ".heif"), "Prenez la photo avec « Prendre en photo », ou enregistrez-la en JPG.")}


def allowed(r: dict[str, Any]) -> set[str]:
    return CR.LAB_EXT if r["kind"] == "lab" else CR.EXAM_EXT


def _check_file(r: dict[str, Any], name: str, data: bytes) -> None:
    ext = Path(name).suffix.lower()
    if ext not in allowed(r):
        raise RemiseError(f"« {name} » : ce format n'est pas accepté. " + _SAVE_AS.get(ext, "Déposez un PDF"
                          + (", un fichier Excel (.xlsx)" if r["kind"] == "lab" else "") + " ou des photos."))
    if not data:
        raise RemiseError(f"« {name} » est vide.")
    if len(data) > MAX_FILE:
        raise RemiseError(f"« {name} » est trop gros (20 Mo au plus).")
    ok = True
    if ext == ".pdf":
        ok = b"%PDF-" in data[:1024]
    elif ext in {".xlsx", ".xlsm"}:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                ok = "[Content_Types].xml" in z.namelist()
        except zipfile.BadZipFile:
            ok = False
    if not ok:
        raise RemiseError(f"« {name} » est illisible : ouvrez-le pour vérifier, enregistrez-le de nouveau et redéposez-le.")


def _gather(r: dict[str, Any], uploads: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Photos are the pages of one PDF, in their order, unless the teacher asked for pictures."""
    from .correction_phone import photos_to_pdf
    for name, data in uploads:
        _check_file(r, name, data)
    photos = [data for name, data in uploads if Path(name).suffix.lower() in IMAGES]
    if not photos:
        return uploads
    pdf = photos_to_pdf(photos)       # also says when a picture cannot be read
    if "image" in r["formats"]:
        return uploads
    return [(n, b) for n, b in uploads if Path(n).suffix.lower() not in IMAGES] + [("photos.pdf", pdf)]


def state(st: Store, r: dict[str, Any], target: dict[str, Any], student_id: int, job: dict[str, Any] | None = None) -> dict[str, Any]:
    """Can this student hand in now? {open, reason, late}"""
    d = st.depot(r["id"], student_id)
    late = now().isoformat(timespec="minutes") > target["due"]
    c = _copy_of(job or _job(CR.Store(st.root), r), student_id)
    if c is not None and c.get("status") in {"queued", "running"}:
        return {"open": False, "late": late, "reason": "Votre copie est en cours de lecture. Réessayez dans quelques minutes."}
    if d and d.get("reopened"):
        return {"open": True, "reason": "", "late": late}
    if c is not None and c.get("status") not in {"pending", "error"}:
        return {"open": False, "late": late, "reason": "La correction de votre copie est commencée. Pour la remplacer, parlez à votre enseignant."}
    if late and not r["late"]:
        return {"open": False, "late": late, "reason": "La date de remise est passée. Parlez à votre enseignant."}
    return {"open": True, "reason": "", "late": late}


def hand_in(st: Store, rid: str, target: dict[str, Any], stu: ST.Student, uploads: list[tuple[str, bytes]], *,
            keep: list[str] | None = None, team: list[str] | None = None) -> dict[str, Any]:
    """Put these files in the student's copy. `keep`: the files already handed in that stay (None: all of them);
    `team`: the names of the teammates, for a lab (None: no change). Returns the depot."""
    uploads = [(Path(str(n or "fichier").replace("\\", "/")).name[-120:], b) for n, b in uploads]
    if len(uploads) > 40:
        raise RemiseError("Trop de fichiers à la fois.")
    r = st.load(rid)
    new = _gather(r, uploads)         # before the lock: a class hands in at the same minute, and photos take a while
    with _lock:
        r = st.load(rid)
        can = state(st, r, target, stu.id)
        if not can["open"]:
            raise Closed(can["reason"])
        old = st.depot(rid, stu.id) or {"files": [], "team": []}
        files = [f for f in old["files"] if keep is None or f["file"] in keep]
        if len(files) + len(new) > MAX_FILES:
            raise RemiseError(f"Au plus {MAX_FILES} fichiers par travail.")
        if sum(f["size"] for f in files) + sum(len(b) for _, b in new) > MAX_TOTAL:
            raise RemiseError("Vos fichiers dépassent 60 Mo en tout.")
        if not files and not new:
            raise RemiseError("Ajoutez au moins un fichier.")
        if not new and len(files) == len(old["files"]) and (team is None or team == old["team"]):
            raise RemiseError("Rien n'a changé.")
        folder = st.depot_dir(rid, stu.id) / "files"
        folder.mkdir(parents=True, exist_ok=True)
        at = now().isoformat()
        taken = {f["file"].lower() for f in old["files"]}       # a new file never takes the name of an old one
        shown = {f["name"].lower() for f in files}
        for name, data in new:
            fname = _free(CR.safe_name(name), taken)
            taken.add(fname.lower())
            name = _free(name, shown)
            shown.add(name.lower())
            (folder / fname).write_bytes(data)
            files.append({"file": fname, "name": name, "size": len(data), "at": at})
        mates = old["team"] if team is None else [n for n in CR.clean_members(team) if RS.norm_name(n) != RS.norm_name(stu.name)]
        d = {"student_id": stu.id, "name": stu.name, "da": stu.da, "team": mates if r["kind"] == "lab" else [],
             "target": target_key(target), "files": files, "at": at, "first_at": old.get("first_at") or at,
             "late": can["late"], "missing": missing(r["formats"], [f["name"] for f in files])}
        _write(st.depot_dir(rid, stu.id) / "depot.json", d)
        for p in folder.iterdir():
            if p.name not in {f["file"] for f in files}:
                p.unlink(missing_ok=True)
        job = _job(CR.Store(st.root), r)
        if _copy_of(job, stu.id) is not None:
            _push(st, r, d)
        else:
            ensure_job(st, r)
        return d


def _free(name: str, taken: set[str]) -> str:
    p, k, out = Path(name), 2, name
    while out.lower() in taken:
        out, k = f"{p.stem}-{k}{p.suffix}", k + 1
    return out


def reopen(st: Store, rid: str, student_id: int, on: bool) -> None:
    """The teacher lets one student hand in again, whatever the date and the state of their copy."""
    with _lock:
        d = st.depot(rid, student_id) or {"student_id": student_id, "files": [], "team": [], "at": "", "name": "", "da": ""}
        d["reopened"] = on
        _write(st.depot_dir(rid, student_id) / "depot.json", d)


# ------------------------------------------------------------------ who sees what
def for_student(stu: ST.Student) -> Iterator[tuple[int, User, Store, dict[str, Any], dict[str, Any], dict[str, Any]]]:
    """(enrolment, teacher, store, remise, target, class) of everything published to a student today."""
    today = now().date().isoformat()
    for e in ST.enrolments(student_id=stu.id):
        active = e.active()
        teacher = ST._teacher(e) if active else None
        if teacher is None:
            continue
        reach, seen = ST.spaces(teacher), set()
        for space in sorted({c["space"] for _, c in active} & set(reach)):
            st = Store(ST._private(teacher, space))
            for r in st.all():
                if r.get("opens") and r["opens"] > today:
                    continue
                for _, c in active:
                    t = target_of(r, c) if c["space"] == space else None
                    if t is not None and r["id"] not in seen:
                        seen.add(r["id"])
                        yield e.id, teacher, st, r, t, c


def find(stu: ST.Student, eid: int, rid: str):
    """The same, for one remise; None when it is not published to this student."""
    return next((x for x in for_student(stu) if x[0] == eid and x[3]["id"] == rid), None)


def mate_of(depots: list[dict[str, Any]], name: str, student_id: int) -> dict[str, Any] | None:
    """The copy of a teammate that names this student."""
    n = RS.norm_name(name)
    return next((d for d in depots if d["student_id"] != student_id and n in {RS.norm_name(x) for x in d.get("team") or []}), None)


def roster(teacher: User, space: int, r: dict[str, Any]) -> list[tuple[ST.Student, dict[str, Any]]]:
    """(student, target) of the accepted students this remise is for."""
    out = []
    for e, s in ST._roster(teacher):
        t = next((t for _, c in e.active() if c["space"] == space and (t := target_of(r, c))), None)
        if t is not None:
            out.append((s, t))
    return sorted(out, key=lambda x: RS.norm_name(f"{x[0].last_name} {x[0].first_name}"))


def safe_file(name: str) -> bool:
    return bool(_NAME_RE.match(name or ""))
