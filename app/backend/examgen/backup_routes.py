"""/api/sauvegarde: back up and restore the marks and the Correction assistée (see backup.py).

Download and restore work everywhere (desktop and web). The automatic backups to a folder are for the desktop
app: the folder is on the teacher's computer (a USB key, OneDrive, Dropbox…).
"""
from __future__ import annotations

import datetime as dt
import os
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from . import backup as BK

router = APIRouter(prefix="/api/sauvegarde")
MAX_UPLOAD = 2 * 1024 ** 3          # 2 Go: an archive with the scanned copies of a whole semester
EVERY_CHOICES = (1, 4, 24)          # heures
CHECK_SECONDS = 10 * 60             # the automatic backup looks every 10 minutes whether one is due

_auto: dict[str, Any] = {"last": "", "error": ""}


def _api():
    from . import api   # late: api includes this router
    return api


def _desktop() -> bool:
    return _api().desktop_mode()


def settings(cfg: dict[str, Any]) -> dict[str, Any]:
    b = cfg.get("backup") or {}
    try:
        every = int(b.get("every_hours") or 1)
    except (TypeError, ValueError):
        every = 1
    try:
        keep = max(1, min(500, int(b.get("keep") or 48)))
    except (TypeError, ValueError):
        keep = 48
    folder = str(b.get("folder") or "").strip()
    return {"folder": folder if folder and Path(folder).expanduser().is_absolute() else "",
            "every_hours": every if every in EVERY_CHOICES else 1, "keep": keep, "copies": bool(b.get("copies"))}


def _folder(s: dict[str, Any]) -> Path | None:
    return Path(s["folder"]).expanduser() if _desktop() and s["folder"] else None


def _err(exc: Exception) -> HTTPException:
    return HTTPException(422, str(exc))


@router.get("")
def status() -> dict[str, Any]:
    L = _api().own_lib()
    s = settings(L.config)
    folder = _folder(s)
    changed = BK.last_change(_api().private_root())
    items = BK.archives(folder) if folder else []
    newest = next((a for a in items if a["auto"]), None)
    return {**s, "editable": _desktop(), "auto": folder is not None, **BK.counts(_api().private_root()),
            "last_change": dt.datetime.fromtimestamp(changed).isoformat(timespec="seconds") if changed else "",
            "up_to_date": bool(newest and changed <= newest["mtime"]) or not changed,
            "archives": items[:50], "folder_exists": bool(folder and folder.is_dir()),
            "error": _auto["error"] if folder else ""}


@router.put("")
def put_settings(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """Desktop only: the folder of the automatic backups, how often, how many are kept, with the copies or not."""
    if not _desktop():
        raise HTTPException(403, "Disponible seulement dans l'application de bureau")
    L = _api().own_lib()
    raw = str(payload.get("folder") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            raise HTTPException(422, "Indiquez un chemin complet, par exemple D:\\Sauvegardes\\Notes")
        if p.exists() and not p.is_dir():
            raise HTTPException(422, "Ce chemin est un fichier, pas un dossier")
        try:
            p.resolve().relative_to(L.root.resolve())
            raise HTTPException(422, "Choisissez un dossier hors de la bibliothèque, idéalement sur un autre disque "
                                     "ou un dossier synchronisé (OneDrive, Dropbox, clé USB)")
        except ValueError:
            pass
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise HTTPException(422, f"Impossible de créer ce dossier : {exc}") from None
        raw = str(p)
    cfg = L.config
    cfg["backup"] = settings({"backup": {**(cfg.get("backup") or {}), **payload, "folder": raw}})
    L.save_config(cfg)
    _auto["error"] = ""
    if raw:
        _run_auto(force=False)
    return status()


@router.get("/archive")
def download(copies: bool = False):
    """The whole archive, to download."""
    L = _api().own_lib()
    fd, tmp = tempfile.mkstemp(suffix=".zip", prefix="examgen-sauvegarde-")
    os.close(fd)
    try:
        BK.write_archive(_api().private_root(), Path(tmp), copies=copies, app_version=_api().__version__)
    except Exception:
        os.unlink(tmp)
        raise
    return FileResponse(tmp, media_type="application/zip", filename=BK.archive_name(),
                        background=BackgroundTask(os.unlink, tmp))


@router.post("/now")
def backup_now() -> dict[str, Any]:
    """Desktop: an archive in the backup folder right away."""
    L = _api().own_lib()
    s = settings(L.config)
    folder = _folder(s)
    if folder is None:
        raise HTTPException(409, "Choisissez d'abord le dossier des sauvegardes")
    try:
        p = BK.save_to_folder(_api().private_root(), folder, copies=s["copies"], keep=s["keep"], app_version=_api().__version__)
    except OSError as exc:
        _auto["error"] = f"Sauvegarde impossible : {exc}"
        raise HTTPException(422, _auto["error"]) from None
    _auto["error"] = ""
    return {"name": p.name, "path": str(p), **status()}


@router.post("/open")
def open_folder() -> dict[str, bool]:
    s = settings(_api().own_lib().config)
    folder = _folder(s)
    if folder is None or not folder.is_dir():
        raise HTTPException(404, "Dossier des sauvegardes introuvable")
    _api().open_with_os(str(folder))
    return {"ok": True}


async def _to_temp(file: UploadFile) -> Path:
    fd, tmp = tempfile.mkstemp(suffix=".zip", prefix="examgen-restauration-")
    size = 0
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Fichier trop volumineux (2 Go au maximum)")
                out.write(chunk)
    except BaseException:
        os.unlink(tmp)
        raise
    return Path(tmp)


def _source(name: str) -> Path:
    """An archive of the backup folder, by name."""
    s = settings(_api().own_lib().config)
    folder = _folder(s)
    if folder is None or not name or name not in {a["name"] for a in BK.archives(folder)}:
        raise HTTPException(404, "Sauvegarde introuvable")
    return folder / name


@router.post("/inspect")
async def inspect(file: UploadFile | None = File(None), name: str = Form("")) -> dict[str, Any]:
    src = _source(name) if name else (await _to_temp(file) if file else None)
    if src is None:
        raise HTTPException(422, "Choisissez une sauvegarde")
    try:
        return BK.inspect(src)
    except BK.BackupError as exc:
        raise _err(exc) from None
    finally:
        if not name:
            src.unlink(missing_ok=True)


@router.post("/restore")
async def restore(file: UploadFile | None = File(None), name: str = Form(""), mode: str = Form("merge")) -> dict[str, Any]:
    """Put an archive back. Before « remplacer », the current notes and corrections are saved in an archive
    (in the backup folder, or <library>/.sauvegardes on the web)."""
    L = _api().own_lib()
    src = _source(name) if name else (await _to_temp(file) if file else None)
    if src is None:
        raise HTTPException(422, "Choisissez une sauvegarde")
    try:
        BK.inspect(src)
        safety = ""
        if mode == "replace" and any(BK.counts(_api().private_root()).values()):
            s = settings(L.config)
            where = _folder(s) or (_api().private_root() / BK.SAFETY_DIR)
            safety = str(BK.save_to_folder(_api().private_root(), where, copies=True, keep=s["keep"], tag="avant-restauration",
                                           app_version=_api().__version__))
        out = BK.restore(_api().private_root(), src, mode=mode)
    except BK.BackupError as exc:
        raise _err(exc) from None
    except OSError as exc:
        raise HTTPException(422, f"Restauration impossible : {exc}") from None
    finally:
        if not name:
            src.unlink(missing_ok=True)
    return {**out, "safety": safety}


# ------------------------------------------------------------------ automatic backups (desktop app)
def _run_auto(force: bool = False) -> str:
    """One look: an archive in the backup folder when the data changed and the last one is old enough."""
    try:
        L = _api().own_lib()
        s = settings(L.config)
        folder = _folder(s)
        if folder is None:
            return ""
        if not force and not BK.due(_api().private_root(), folder, s["every_hours"]):
            return ""
        p = BK.save_to_folder(_api().private_root(), folder, copies=s["copies"], keep=s["keep"], app_version=_api().__version__)
        _auto.update(last=p.name, error="")
        return p.name
    except Exception as exc:   # a missing USB key must not stop the app
        _auto["error"] = f"Dernière sauvegarde automatique impossible : {exc}"
        return ""


_thread: threading.Thread | None = None


def start_auto() -> None:
    """Desktop app: a background thread that makes the automatic backups."""
    global _thread
    if _thread is not None or not _desktop():
        return

    def loop() -> None:
        time.sleep(30)
        while True:
            _run_auto()
            time.sleep(CHECK_SECONDS)

    _thread = threading.Thread(target=loop, name="sauvegarde-notes", daemon=True)
    _thread.start()
