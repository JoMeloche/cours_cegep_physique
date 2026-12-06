"""The slides (PowerPoint) of each class of an échéancier.

A teacher uploads one presentation per séance. The files live with the course, in the library:

    slides/<course>/<file>.pptx     what the teacher uploaded (.pptx, .ppt, .odp or .key)
    slides/<course>/<file>.pdf      the same slides as a PDF, converted with LibreOffice, or uploaded by hand

so they travel with the course (« .cours » files, sharing with colleagues) and stay linked when the échéancier is
duplicated for the next semester. A séance names its files: `slides: cours_3.pptx`, `slides_pdf: cours_3.pdf`.

Who sees what:

    teacher (the app, the teacher .ics, the teacher échéancier PDF)   the presentation (.pptx), or the PDF if none
    students (the échéancier PDF, the student .ics, the Moodle course)  the PDF only

Students reach a PDF through a public link signed with a secret of the server (`public_token`): anyone with the
link can read that one PDF, nothing else. The presentation itself is never public.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path

SLIDES_DIR = "slides"
PRESENTATION_EXTS = {".pptx", ".ppt", ".odp", ".key", ".pps", ".ppsx"}
PDF_EXT = ".pdf"
ALLOWED_EXTS = PRESENTATION_EXTS | {PDF_EXT}
MAX_BYTES = 100 * 1024 * 1024
CONVERT_TIMEOUT = 180
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,119}$")


class SlidesError(ValueError):
    pass


def safe_name(filename: str) -> str:
    """A file name safe on every OS and in a URL path segment: « Cours 3 – MHS.pptx » -> « Cours 3 - MHS.pptx »."""
    base = Path(str(filename or "").replace("\\", "/")).name
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    if ext not in ALLOWED_EXTS:
        raise SlidesError(f"Type de fichier refusé : {ext or '(aucun)'} (PowerPoint, Keynote, OpenDocument ou PDF)")
    stem = re.sub(r"[\u2010-\u2015\u2212]", "-", stem)   # – — − : a plain hyphen
    stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" ._-")[:100] or "diapositives"
    return stem + ext


def check_name(name: str) -> str:
    if not name or not _NAME_RE.match(name) or ".." in name or Path(name).suffix.lower() not in ALLOWED_EXTS:
        raise SlidesError(f"Nom de fichier invalide : {name!r}")
    return name


def is_presentation(name: str) -> bool:
    return Path(name).suffix.lower() in PRESENTATION_EXTS


def pdf_name(name: str) -> str:
    return Path(name).stem + PDF_EXT


class SlideStore:
    """slides/<course>/ of a library."""

    def __init__(self, root: Path):
        self.root = Path(root) / SLIDES_DIR

    def dir(self, course: str) -> Path:
        from .planner import check_code
        return self.root / check_code(course, "Cours")

    def path(self, course: str, name: str) -> Path:
        return self.dir(course) / check_name(name)

    def exists(self, course: str, name: str | None) -> bool:
        if not name:
            return False
        try:
            return self.path(course, name).is_file()
        except (SlidesError, ValueError):
            return False

    def save(self, course: str, filename: str, data: bytes) -> Path:
        if len(data) > MAX_BYTES:
            raise SlidesError("Fichier trop volumineux (100 Mo au maximum)")
        if not data:
            raise SlidesError("Fichier vide")
        name = safe_name(filename)
        p = self.path(course, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)   # same name: the new version replaces the old one (links stay the same)
        return p


# ------------------------------------------------------------------ conversion to PDF
_CANDIDATES = (
    "soffice", "libreoffice",
    "/usr/bin/soffice", "/usr/lib/libreoffice/program/soffice", "/opt/libreoffice/program/soffice",
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe", r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)


def find_converter(configured: str = "") -> str | None:
    """LibreOffice (soffice), from the settings, $EXAMGEN_SOFFICE, the PATH or its usual install folders.
    On a shared server (accounts) the setting is ignored: it could name any program on the server."""
    from . import latex as LX
    if LX.RESTRICTED:
        configured = ""
    for c in (configured, os.environ.get("EXAMGEN_SOFFICE", ""), *_CANDIDATES):
        if not c:
            continue
        found = shutil.which(c) if not os.path.isabs(c) else (c if os.path.isfile(c) else None)
        if found:
            return found
    return None


def converter_available(configured: str = "") -> bool:
    from . import sandbox
    return sandbox.use_remote() or (sandbox.local_allowed() and find_converter(configured) is not None)


def convert_to_pdf(src: Path, out: Path, *, converter: str | None = None) -> Path:
    """Convert a presentation to PDF with LibreOffice headless; `out` is the PDF to write. On a server with accounts
    the document is converted by the isolated service (sandbox.py), never next to the teachers' data."""
    from . import sandbox
    if sandbox.use_remote():
        try:
            data = sandbox.post("/convert", Path(src).read_bytes(), ctype="application/octet-stream",
                                timeout=CONVERT_TIMEOUT + 60, params={"ext": Path(src).suffix.lower(), "to": "pdf"})
        except sandbox.SandboxError as exc:
            raise SlidesError(f"{exc} Téléversez le PDF vous-même.") from None
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return out
    if not sandbox.local_allowed():
        raise SlidesError("Sur ce serveur, la conversion en PDF se fait dans un conteneur isolé qui n'est pas activé "
                          "(service « isolation » de docker-compose.yml) : téléversez le PDF vous-même.")
    return convert_locally(src, out, converter=converter)


def convert_locally(src: Path, out: Path, *, converter: str | None = None, to: str = "pdf") -> Path:
    """LibreOffice on this machine (the desktop app, or the isolated service itself). `to`: pdf or txt."""
    exe = converter or find_converter()
    if not exe:
        raise SlidesError("LibreOffice est introuvable : la conversion en PDF n'est pas possible. "
                          "Installez LibreOffice ou téléversez le PDF vous-même.")
    with tempfile.TemporaryDirectory(prefix="examgen-slides-") as tmp:
        t = Path(tmp)
        # a profile of its own: two conversions at once, or a LibreOffice already open, do not block each other
        profile = (t / "profile").as_uri()
        work = t / ("in" + src.suffix.lower())
        shutil.copyfile(src, work)
        cmd = [exe, f"-env:UserInstallation={profile}", "--headless", "--norestore", "--nolockcheck",
               "--convert-to", "txt:Text (encoded):UTF8" if to == "txt" else "pdf", "--outdir", str(t / "out"), str(work)]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=CONVERT_TIMEOUT, check=False,
                               env={**os.environ, "HOME": tmp})
        except subprocess.TimeoutExpired:
            raise SlidesError("La conversion en PDF a pris trop de temps : téléversez le PDF vous-même.") from None
        except OSError as exc:
            raise SlidesError(f"LibreOffice n'a pas pu démarrer : {exc}") from None
        made = t / "out" / ("in.txt" if to == "txt" else "in.pdf")
        if r.returncode != 0 or not made.is_file() or made.stat().st_size == 0:
            msg = (r.stderr or r.stdout or b"").decode(errors="replace").strip().splitlines()
            raise SlidesError("La conversion en PDF a échoué" + (f" : {msg[-1]}" if msg else "")
                              + ". Téléversez le PDF vous-même.")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(made), out)
    return out


# ------------------------------------------------------------------ public links for students
def _secret(base: Path) -> bytes:
    p = Path(base) / ".slides-secret"
    try:
        return bytes.fromhex(p.read_text().strip())
    except (OSError, ValueError):
        pass
    p.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_hex(32)
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(key)
    except FileExistsError:   # another request made it first
        return bytes.fromhex(p.read_text().strip())
    return bytes.fromhex(key)


def _mac(base: Path, msg: str) -> str:
    return hmac.new(_secret(base), msg.encode(), hashlib.sha256).hexdigest()[:32]


def public_token(base: Path, owner: int, course: str, name: str, expires: dt.date | None = None) -> str:
    """The signature of a student link. With `expires` (the last date of the échéancier) the link stops working the
    day after: « 20261220-<signature> », the date being part of what is signed."""
    if expires is None:
        return _mac(base, f"{owner}|{course}|{name}")
    day = expires.strftime("%Y%m%d")
    return f"{day}-{_mac(base, f'{owner}|{course}|{name}|{day}')}"


def check_token(base: Path, owner: int, course: str, name: str, token: str, *, today: dt.date | None = None) -> bool:
    token = str(token)
    day, sep, _ = token.partition("-")
    if not sep:   # a link made before links expired (3.0.0 and earlier): no date in it
        return hmac.compare_digest(public_token(base, owner, course, name), token)
    try:
        expires = dt.datetime.strptime(day, "%Y%m%d").date()
    except ValueError:
        return False
    if (today or dt.date.today()) > expires:
        return False
    return hmac.compare_digest(public_token(base, owner, course, name, expires), token)
