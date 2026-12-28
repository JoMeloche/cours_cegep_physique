"""Send copies from a phone: the Correction screen shows a QR code, the phone opens a small page, takes the photos of
each student's copy and sends them; they arrive in the teacher's « Nouvelle correction » as one PDF per student.

Students use the same page to hand in their work from their own space (remises.py): it then adds pages to one work of
one student.

Security: the phone has no account. It holds a random token (192 bits) valid 30 minutes, which allows exactly one
thing: adding copies to that teacher's pending correction. The token lives in memory only (a restart ends it).

Reaching the computer: in the desktop app the API listens on 127.0.0.1 only, so a second, minimal server is started
on the local network that serves nothing but these phone routes (/m/…). On a web server the same routes are part of
the app, under /m/.
"""
from __future__ import annotations

import datetime as dt
import io
import re
import secrets
import shutil
import socket
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from . import correction as CR

TTL = 30 * 60                 # seconds a QR code stays valid
MAX_PHOTOS = 20               # per copy
MAX_PHOTO = 25 * 1024 * 1024
MAX_COPIES = 250              # per phone session
MAX_SIDE = 2200               # photos are scaled down to this (px): plenty for the vision model
DEFAULT_PORT = 8766
_STATIC = Path(__file__).parent / "phone"


@dataclass
class PhoneSession:
    id: str
    token: str
    root: Path                # the teacher's library
    owner: str                # user key ("local" or "u12"): the teacher who may read it
    kind: str
    title: str
    target: dict[str, str]
    expires: float
    copies: list[dict[str, Any]] = field(default_factory=list)

    @property
    def dir(self) -> Path:
        return CR.base_dir(self.root) / "phone" / self.id

    def active(self) -> bool:
        return time.time() < self.expires

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "title": self.title, "target": self.target,
                "expires_at": dt.datetime.fromtimestamp(self.expires).isoformat(timespec="seconds"),
                "active": self.active(), "copies": list(self.copies)}


_sessions: dict[str, PhoneSession] = {}
_lock = threading.Lock()


def _purge() -> None:
    """Forget sessions expired for more than a day (their photos stay until the teacher uses or clears them)."""
    now = time.time()
    with _lock:
        for k in [k for k, s in _sessions.items() if s.expires < now - 86400]:
            del _sessions[k]


def create(root: Path, owner: str, kind: str, title: str, target: dict[str, str], *, folder: bool = True) -> PhoneSession:
    """folder=False: nothing waits here, the pages go straight to a student's work (kind « travail », remise_routes)."""
    _purge()
    s = PhoneSession(uuid.uuid4().hex[:12], secrets.token_urlsafe(24), Path(root), owner, kind, title, target,
                     time.time() + TTL)
    if folder:
        s.dir.mkdir(parents=True, exist_ok=True)
    with _lock:
        _sessions[s.id] = s
    return s


def get(session_id: str, owner: str) -> PhoneSession:
    with _lock:
        s = _sessions.get(session_id)
    if s is None or s.owner != owner:
        raise CR.CorrectionError("Lien téléphone introuvable ou expiré")
    return s


def by_token(token: str) -> PhoneSession:
    with _lock:
        s = next((s for s in _sessions.values() if secrets.compare_digest(s.token, token or "")), None)
    if s is None:
        raise HTTPException(404, "Lien inconnu : scannez de nouveau le code QR")
    if not s.active():
        raise HTTPException(410, "Ce code QR a expiré : affichez-en un nouveau sur l'ordinateur")
    return s


def close(s: PhoneSession, *, delete_files: bool) -> None:
    with _lock:
        _sessions.pop(s.id, None)
    if delete_files:
        shutil.rmtree(s.dir, ignore_errors=True)


def remove_copy(s: PhoneSession, file: str) -> None:
    with _lock:
        s.copies = [c for c in s.copies if c["file"] != file]
    p = s.dir / Path(file).name
    if p.is_file():
        p.unlink()


def files_for_job(s: PhoneSession) -> list[tuple[str, bytes]]:
    return [(c["file"], (s.dir / c["file"]).read_bytes()) for c in s.copies if (s.dir / c["file"]).is_file()]


def photos_to_pdf(photos: list[bytes]) -> bytes:
    """The pages of one copy, upright (EXIF), scaled down, in one PDF."""
    from PIL import Image, ImageOps
    pages = []
    for b in photos:
        try:
            im = Image.open(io.BytesIO(b))
            im = ImageOps.exif_transpose(im).convert("RGB")
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(422, "Une des photos est illisible") from exc
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        pages.append(im)
    out = io.BytesIO()
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=150, quality=85)
    return out.getvalue()


def add_copy(s: PhoneSession, name: str, photos: list[bytes]) -> dict[str, Any]:
    if len(s.copies) >= MAX_COPIES:
        raise HTTPException(413, f"Au plus {MAX_COPIES} copies par code QR")
    pdf = photos_to_pdf(photos)
    stem = CR.safe_name((name.strip() or f"copie_{len(s.copies) + 1:02d}") + ".pdf")[:-4]
    taken = {c["file"] for c in s.copies}
    fname, k = f"{stem}.pdf", 2
    while fname in taken:
        fname, k = f"{stem}_{k}.pdf", k + 1
    (s.dir / fname).write_bytes(pdf)
    c = {"file": fname, "name": name.strip()[:120], "pages": len(photos),
         "received_at": dt.datetime.now().isoformat(timespec="seconds")}
    with _lock:
        s.copies.append(c)
    return c


# ------------------------------------------------------------------ the phone's routes (no account: the token)
router = APIRouter(include_in_schema=False)
_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff"}


@router.get("/m/phone.js")
def phone_js():
    return FileResponse(_STATIC / "phone.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/m/{token}")
def phone_page(token: str):
    try:
        by_token(token)
    except HTTPException as exc:
        return HTMLResponse(_page_message(exc.detail), status_code=exc.status_code, headers=_HEADERS)
    return HTMLResponse((_STATIC / "index.html").read_text(encoding="utf-8"), headers=_HEADERS)


@router.get("/m/{token}/info")
def phone_info(token: str):
    s = by_token(token)
    if s.kind == "travail":
        from . import remise_routes as RR
        return JSONResponse({"title": s.title, "kind": s.kind, "work": RR.phone_info(s)}, headers=_HEADERS)
    return JSONResponse({"title": s.title, "kind": s.kind, "n_copies": len(s.copies),
                         "expires_in": int(s.expires - time.time()),
                         "names": [c["name"] or c["file"] for c in s.copies][-50:]}, headers=_HEADERS)


@router.post("/m/{token}/copy")
async def phone_copy(token: str, name: str = Form(""), photos: list[UploadFile] = File(...)):
    s = by_token(token)
    if not photos or len(photos) > MAX_PHOTOS:
        raise HTTPException(422, f"Entre 1 et {MAX_PHOTOS} photos par copie")
    data = []
    for f in photos:
        b = await f.read(MAX_PHOTO + 1)
        if len(b) > MAX_PHOTO:
            raise HTTPException(413, "Photo trop grosse")
        data.append((f.filename or "page.jpg", b))
    if s.kind == "travail":       # a student's own work: photos, or files kept in the phone
        from starlette.concurrency import run_in_threadpool

        from . import remise_routes as RR
        return JSONResponse({"ok": True, "work": await run_in_threadpool(RR.phone_deposit, s, data)}, headers=_HEADERS)
    data = [b for _, b in data]
    c = add_copy(s, name, data)
    return JSONResponse({"ok": True, "copy": c, "n_copies": len(s.copies)}, headers=_HEADERS)


def _page_message(text: str) -> str:
    safe = re.sub(r"[<>&\"]", "", text)
    return (f"<!doctype html><html lang=fr><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>CourseGen</title><body style='font-family:system-ui;padding:2rem;color:#111827;background:#f7f7fb'>"
            f"<h1 style='font-size:1.2rem'>CourseGen</h1><p>{safe}</p></body></html>")


# ------------------------------------------------------------------ desktop: a LAN server for these routes only
_lan: dict[str, Any] = {}


def lan_ip() -> str:
    """The computer's address on the local network (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
        try:
            sk.connect(("10.255.255.255", 1))
            return sk.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def ensure_lan_server(port: int = DEFAULT_PORT) -> int:
    """Start (once) a server on all interfaces that serves only the phone routes. Returns its port."""
    with _lock:
        if _lan.get("port"):
            return _lan["port"]
        import uvicorn
        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        app.include_router(router)
        chosen = port
        for p in (port, 0):
            try:
                with socket.socket() as sk:
                    sk.bind(("0.0.0.0", p))
                    chosen = sk.getsockname()[1]
                break
            except OSError:
                continue
        server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=chosen, log_level="warning"))
        threading.Thread(target=server.run, daemon=True, name="phone-lan").start()
        _lan.update(port=chosen, server=server)
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.05)
    return chosen


def qr_svg(url: str) -> str:
    import segno
    out = io.BytesIO()
    segno.make(url, error="m").save(out, kind="svg", scale=6, border=2, dark="#111827", light="#ffffff",
                                    xmldecl=False, svgns=True)
    svg = out.getvalue().decode()
    m = re.search(r'width="(\d+)" height="(\d+)"', svg)
    if m:   # a viewBox so the code scales to its box instead of being cropped
        svg = svg.replace(m.group(0), f'{m.group(0)} viewBox="0 0 {m.group(1)} {m.group(2)}"', 1)
    return svg


def phone_url(request_base: str, *, desktop: bool, configured: str = "", port: int = DEFAULT_PORT) -> tuple[str, str]:
    """(base URL the phone can reach, warning). Order: the address set in Paramètres, the desktop's LAN server,
    the server's own address when it is not localhost."""
    if configured:
        return configured.rstrip("/"), ""
    if desktop:
        return f"http://{lan_ip()}:{ensure_lan_server(port)}", ""
    base = request_base.rstrip("/")
    host = re.sub(r"^https?://", "", base).split(":")[0].strip("[]")
    if host in {"localhost", "127.0.0.1", "::1"}:
        port_part = base.rsplit(":", 1)[-1] if re.search(r":\d+$", base) else "80"
        return (f"http://{lan_ip()}:{port_part}",
                "L'application écoute peut-être seulement sur cet ordinateur : lancez-la avec --host 0.0.0.0 "
                "ou utilisez l'application de bureau pour que le téléphone la joigne.")
    return base, ""


def to_job_payload(s: PhoneSession) -> dict[str, str]:
    return dict(s.target)


_ = Response  # re-exported for tests
