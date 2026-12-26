"""Course notes: PDFs a teacher attaches to a séance of an échéancier, that students get when its date comes.

Optional: an administrator of the server turns it on (Utilisateurs › Options, `options.json` next to the accounts).
Off, teachers do not see it, nothing can be uploaded, and students reach none of the files; nothing is deleted.

The files live with the course, notes_cours/<course>/<file>.pdf, so they travel with it (« .cours » files, the next
semester's copy of the échéancier). A séance names its files, and when each one opens:

    notes_cours:
    - {file: mhs.pdf, title: Mouvement harmonique simple, when: -1}

`when` is a number of days from the date of the séance (0: that day, -1: the day before), or « now ». The date is the
one of the student's own group, so two groups can get the same file on two days. A file opens at midnight, in the
server's time zone (TZ). Students never learn that a file exists before that (student_routes.py).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from starlette.requests import Request

from . import auth, slides as SL

if TYPE_CHECKING:
    from .planner import CoursePlan, Schedule

NOTES_DIR = "notes_cours"
MAX_BYTES = 20 * 1024 * 1024       # under the 25 MB limit of deploy/Caddyfile
MAX_PER_SESSION = 20
MAX_DAYS = 60
NOW = "now"
router = APIRouter()
_lock = threading.Lock()


# ------------------------------------------------------------------ the option of the server
def _options_path() -> Path:
    return auth.base_root() / ".examgen" / "options.json"


def _options() -> dict[str, Any]:
    try:
        d = json.loads(_options_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def enabled() -> bool:
    """Student accounts exist only on a server with accounts."""
    return auth.enabled() and _options().get("course_notes") is True


def _require() -> None:
    if not enabled():
        raise HTTPException(404, "Les notes de cours ne sont pas activées sur ce serveur.")


@router.get("/api/admin/options")
def get_options() -> dict[str, bool]:
    auth.require_admin()
    return {"course_notes": enabled()}


@router.put("/api/admin/options")
def put_options(payload: dict[str, Any] = Body(...)) -> dict[str, bool]:
    auth.require_admin()
    on = payload.get("course_notes")
    if not isinstance(on, bool):
        raise HTTPException(422, "Option invalide")
    p = _options_path()
    with _lock:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({**_options(), "course_notes": on}, indent=1), encoding="utf-8")
        tmp.replace(p)
    return get_options()


# ------------------------------------------------------------------ in the échéancier
def check_name(name: Any) -> str:
    out = SL.check_name(str(name or "").strip())
    if not out.lower().endswith(SL.PDF_EXT):
        raise SL.SlidesError(f"Les notes de cours sont des PDF : {out!r}")
    return out


def clean_list(v: Any) -> list[dict[str, Any]]:
    """The `notes_cours` of a séance, checked. Raises ValueError."""
    if not v:
        return []
    if not isinstance(v, list) or len(v) > MAX_PER_SESSION:
        raise ValueError(f"Notes de cours invalides (au plus {MAX_PER_SESSION} par séance)")
    out: list[dict[str, Any]] = []
    for x in v:
        x = x if isinstance(x, dict) else {"file": x}
        name = check_name(x.get("file"))
        when = x.get("when", 0)
        if when != NOW and (not isinstance(when, int) or isinstance(when, bool) or abs(when) > MAX_DAYS):
            raise ValueError(f"Moment de publication invalide : {when!r}")
        if any(n["file"] == name for n in out):
            continue
        out.append({"file": name, "title": " ".join(str(x.get("title") or "").split())[:150] or Path(name).stem, "when": when})
    return out


def opened(plan: "CoursePlan", sch: "Schedule", today: dt.date, root: Path) -> dict[int, list[dict[str, str]]]:
    """{séance: [{file, title}]} that the group of this plan can read on `today`. A séance without a date (one too
    many for the semester) opens only what is there from the start."""
    store, dates = NoteStore(root), {r.session: r.date for r in sch.rows if r.session is not None}
    out: dict[int, list[dict[str, str]]] = {}
    for i, s in enumerate(plan.sessions):
        for n in s.course_notes:
            if n["when"] != NOW and (i not in dates or today < dates[i] + dt.timedelta(days=n["when"])):
                continue
            if store.path(plan.course, n["file"]).is_file():
                out.setdefault(i, []).append({"file": n["file"], "title": n["title"]})
    return out


# ------------------------------------------------------------------ files
class NoteStore:
    """notes_cours/<course>/ of a library."""

    def __init__(self, root: Path):
        self.root = Path(root) / NOTES_DIR

    def path(self, course: str, name: str) -> Path:
        from .planner import check_code
        return self.root / check_code(course, "Cours") / check_name(name)

    def save(self, course: str, filename: str, data: bytes, replace: str = "") -> Path:
        """`replace`: the file this one is a new version of. Otherwise a name already taken by another document gets
        a number: « notes.pdf » of two séances are two files."""
        if not data[:1024].lstrip().startswith(b"%PDF-"):
            raise SL.SlidesError("Ce fichier n'est pas un PDF. Dans Word ou PowerPoint : Enregistrer sous › PDF.")
        with _lock:
            p = self.path(course, replace or SL.safe_name(filename))
            if replace and not p.is_file():
                raise SL.SlidesError("Le fichier à remplacer est introuvable.")
            stem, n = p.stem, 2
            while not replace and p.exists() and p.read_bytes() != data:
                p = p.with_name(f"{stem}-{n}{p.suffix}")
                n += 1
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(f".{p.name}.tmp")   # a student reading the old version is not cut
            tmp.write_bytes(data)
            tmp.replace(p)
        return p


def pdf_response(request: Request, p: Path) -> Response:
    """The PDF, kept by the browser but checked with the server each time (304 when it has not changed): a class that
    opens the same notes again costs no bandwidth, and a removed student no longer reads them."""
    st = p.stat()
    headers = {"Cache-Control": "private, no-cache", "ETag": f'"{st.st_mtime_ns:x}-{st.st_size:x}"'}
    if headers["ETag"] in re.findall(r'"[^"]*"', request.headers.get("if-none-match", "")):
        return Response(status_code=304, headers=headers)
    return FileResponse(p, media_type="application/pdf", filename=p.name, content_disposition_type="inline",
                        headers=headers, stat_result=st)


# ------------------------------------------------------------------ the teacher
def _store() -> NoteStore:
    from . import api
    return NoteStore(api.own_lib().root)


@router.post("/api/notes-de-cours/{course}")
def upload_note(course: str, file: UploadFile = File(...), replace: str = Form("")) -> dict[str, str]:
    """Store a PDF; the séance names it when the échéancier is saved."""
    _require()
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Fichier trop volumineux (20 Mo au maximum)")
    p = _store().save(course, file.filename or "", data, replace)
    return {"file": p.name, "title": Path(file.filename or p.name).stem[:150]}


@router.get("/api/notes-de-cours/{course}/{name}")
def get_note(request: Request, course: str, name: str) -> Response:
    """The teacher's own view of a file, whatever its date."""
    _require()
    p = _store().path(course, name)
    if not p.is_file():
        raise HTTPException(404, "Notes de cours introuvables")
    return pdf_response(request, p)
