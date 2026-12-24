"""/api/update: the desktop app updates itself (see updater). The web app only has /api/update-check."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException

from . import correction as CR, updater as UP

router = APIRouter(prefix="/api/update")


def _supported() -> None:
    if not UP.method():
        raise HTTPException(404, "Cette installation ne peut pas se mettre à jour elle-même")


@router.get("")
def status() -> dict[str, Any]:
    """{current, update, supported, available, auto, phase, version, progress, error, asks_password}
    phase: idle | downloading | ready | installing | error (download) | failed (installation)."""
    return UP.status()


@router.post("/check")
def check() -> dict[str, Any]:
    """Ask GitHub now. The download, if any, goes on in the background."""
    _supported()
    UP.check_now()
    return UP.status()


@router.post("/download")
def download() -> dict[str, Any]:
    _supported()
    UP.retry()
    return UP.status()


@router.post("/install")
def install(force: bool = Body(False, embed=True)) -> dict[str, Any]:
    """Install the downloaded version: the app closes and opens again."""
    _supported()
    if not force and CR.any_running():
        raise HTTPException(409, "L'IA est en train de lire des copies. Attendez la fin de la lecture, "
                                 "sinon elle sera interrompue.")
    try:
        UP.install()
    except UP.UpdateError as exc:
        raise HTTPException(422, str(exc)) from exc
    return UP.status()


@router.put("/settings")
def settings(auto: bool = Body(..., embed=True)) -> dict[str, Any]:
    _supported()
    UP.set_auto(auto)
    return UP.status()
