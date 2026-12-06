"""/api/branding: the look of the app for the whole installation (or server): the cégep's name and logo, the
default color theme, and the welcome text of the sign-in screen. Public to read (the sign-in screen needs it);
only an administrator changes it on a server (anyone in the desktop app, which has no accounts).

Each teacher can still pick their own theme in Paramètres; it is kept in their browser."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from . import auth

router = APIRouter(prefix="/api/public/branding")
admin_router = APIRouter(prefix="/api/branding")

THEMES = {   # key -> (label, accent color); the screen derives the rest
    "indigo": ("Indigo", "#4F46E5"),
    "bleu": ("Bleu", "#2563EB"),
    "sarcelle": ("Sarcelle", "#0D9488"),
    "vert": ("Vert", "#16A34A"),
    "bordeaux": ("Bordeaux", "#9F1239"),
    "orange": ("Orange", "#EA580C"),
    "ardoise": ("Ardoise", "#475569"),
}
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
LOGO_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml", ".webp": "image/webp"}
MAX_LOGO = 2 * 1024 * 1024
DEFAULT_DESCRIPTION = (
    "CourseGen prépare toute la session d'un cours : l'échéancier daté, le plan de cours, les laboratoires, "
    "les quiz Moodle, les examens en plusieurs versions avec leurs solutionnaires, les devoirs et les exercices, "
    "à partir d'une banque de questions en LaTeX que vous partagez avec vos collègues.")


def _path() -> Path:
    return auth.base_root() / "branding.json"


def load() -> dict[str, Any]:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _library_identity() -> tuple[str, Path | None]:
    """The main library's establishment and cover logo (Paramètres › Établissement): the fallback, so a single
    teacher sets their cégep's name and logo once."""
    try:
        import yaml
        cfg = yaml.safe_load((auth.base_root() / "config.yaml").read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return "", None
    logo = str(cfg.get("logo") or "").strip()
    p = auth.base_root() / "figures" / Path(logo).name if logo else None
    return str(cfg.get("school") or "").strip(), p if p and p.is_file() and p.suffix.lower() in LOGO_TYPES else None


def _logo_file(fallback: bool = True) -> Path | None:
    for ext in LOGO_TYPES:
        p = auth.base_root() / f"branding_logo{ext}"
        if p.is_file():
            return p
    return _library_identity()[1] if fallback else None


def public() -> dict[str, Any]:
    d = load()
    theme = d.get("theme") if d.get("theme") in THEMES or COLOR_RE.match(str(d.get("theme") or "")) else "indigo"
    logo = _logo_file()
    return {"school": str(d.get("school") or "") or _library_identity()[0], "theme": theme, "dark": d.get("dark") if d.get("dark") in ("light", "dark", "auto") else "auto",
            "description": str(d.get("description") or "") or DEFAULT_DESCRIPTION,
            "custom_description": bool(d.get("description")),
            "logo": f"/api/public/branding/logo?v={int(logo.stat().st_mtime)}" if logo else None,
            "themes": [{"key": k, "label": l, "color": c} for k, (l, c) in THEMES.items()]}


def _check_admin() -> None:
    if auth.enabled():
        auth.require_admin()


@router.get("")
def get_branding() -> dict[str, Any]:
    return public()


@router.get("/logo")
def get_logo() -> FileResponse:
    p = _logo_file()
    if not p:
        raise HTTPException(404, "Aucun logo")
    headers = {"Cache-Control": "public, max-age=86400"}
    if p.suffix.lower() == ".svg":   # opened directly, an SVG must not run scripts on the app's origin
        headers["Content-Security-Policy"] = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"
    return FileResponse(p, media_type=LOGO_TYPES[p.suffix.lower()], headers=headers)


@admin_router.put("")
def put_branding(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    _check_admin()
    d = load()
    if "theme" in payload:
        t = str(payload.get("theme") or "indigo")
        if t not in THEMES and not COLOR_RE.match(t):
            raise HTTPException(422, "Thème inconnu")
        d["theme"] = t
    if "dark" in payload:
        if payload["dark"] not in ("light", "dark", "auto"):
            raise HTTPException(422, "Mode inconnu")
        d["dark"] = payload["dark"]
    for k, n in (("school", 120), ("description", 1500)):
        if k in payload:
            d[k] = str(payload.get(k) or "").strip()[:n]
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return public()


@admin_router.post("/logo")
async def put_logo(file: UploadFile = File(...)) -> dict[str, Any]:
    _check_admin()
    ext = Path(file.filename or "").suffix.lower()
    if ext not in LOGO_TYPES:
        raise HTTPException(422, "Logo : PNG, JPG, SVG ou WebP")
    data = await file.read(MAX_LOGO + 1)
    if len(data) > MAX_LOGO:
        raise HTTPException(413, "Logo trop gros (2 Mo au plus)")
    if ext == ".svg" and re.search(rb"<script|on\w+\s*=|javascript:", data, re.I):
        raise HTTPException(422, "Logo SVG refusé (contenu actif)")
    old = _logo_file(fallback=False)
    if old:
        old.unlink()
    dest = auth.base_root() / f"branding_logo{ext}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return public()


@admin_router.delete("/logo")
def delete_logo() -> dict[str, Any]:
    _check_admin()
    old = _logo_file(fallback=False)
    if old:
        old.unlink()
    return public()
