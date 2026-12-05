"""The desktop app connected to the cégep's server (sync.py): sign in once with the web app account, then keep
the work on this computer and on the server, and receive the questions colleagues share.

Server side (web app, any signed-in teacher):
    GET  /api/sync/archive        my work as a sync archive
    POST /api/sync/archive        merge an archive into my library
    GET  /api/sync/colleagues     the questions colleagues share with me
Desktop side (no accounts on this computer):
    GET/PUT /api/remote           connection state, automatic synchronisation on/off
    POST /api/remote/connect      sign in to the server ({url, email, password}); the password is never kept
    POST /api/remote/sync         pull, then push, then refresh the colleagues' bank
    POST /api/remote/disconnect
"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import Response

from . import auth, sync as SY

server_router = APIRouter(prefix="/api/sync")
client_router = APIRouter(prefix="/api/remote")
STATE_FILE = ".serveur.json"
AUTO_MINUTES = 15
TIMEOUT = 120


def _api():
    from . import api
    return api


# ------------------------------------------------------------------ server side
@server_router.get("/archive")
def get_archive() -> Response:
    data = SY.build_archive(_api().own_lib())
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="coursegen-sauvegarde.zip"'})


@server_router.post("/archive")
async def post_archive(file: UploadFile = File(...)) -> dict[str, Any]:
    data = await file.read(SY.MAX_ARCHIVE + 1)
    try:
        return SY.merge_archive(_api().own_lib(), data)
    except SY.SyncError as exc:
        raise HTTPException(422, str(exc)) from exc


@server_router.get("/colleagues")
def get_colleagues() -> Response:
    api = _api()
    if not api.sharing_on():
        raise HTTPException(409, "Ce serveur n'a pas de partage entre collègues")
    return Response(SY.colleagues_archive(api.lib(include_shared=True)), media_type="application/zip")


# ------------------------------------------------------------------ desktop client
class RemoteError(Exception):
    pass


class Client:
    """The few calls the desktop app makes to the server, with the standard library: a session cookie and the
    CSRF token the server gives at sign-in, like a browser."""

    def __init__(self, url: str, cookies: dict[str, str] | None = None):
        url = url.strip().rstrip("/")
        if not url.startswith(("https://", "http://")):
            url = "https://" + url
        self.url = url
        self.cookies = dict(cookies or {})

    def _req(self, method: str, path: str, *, body: bytes | None = None, ctype: str = "") -> tuple[int, bytes]:
        headers = {"Accept": "application/json"}
        if self.cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if method not in {"GET", "HEAD"}:
            csrf = next((v for k, v in self.cookies.items() if k.endswith(auth.CSRF_COOKIE)), "")
            if csrf:
                headers[auth.CSRF_HEADER] = csrf
        if ctype:
            headers["Content-Type"] = ctype
        rq = urllib.request.Request(self.url + path, data=body, method=method, headers=headers)
        try:
            with urllib.request.urlopen(rq, timeout=TIMEOUT) as r:  # noqa: S310 - the teacher's own server
                self._keep(r.headers.get_all("Set-Cookie") or [])
                return r.status, r.read()
        except urllib.error.HTTPError as exc:
            self._keep(exc.headers.get_all("Set-Cookie") or [])
            detail = exc.read().decode("utf-8", "replace")
            try:
                detail = json.loads(detail).get("detail") or detail
            except ValueError:
                pass
            if exc.code == 401:
                raise RemoteError("Session expirée sur le serveur : reconnectez-vous.") from exc
            raise RemoteError(f"Le serveur a répondu {exc.code} : {str(detail)[:200]}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RemoteError(f"Serveur injoignable ({self.url}) : {getattr(exc, 'reason', exc)}") from exc

    def _keep(self, set_cookies: list[str]) -> None:
        for raw in set_cookies:
            c = SimpleCookie()
            try:
                c.load(raw)
            except Exception:  # noqa: BLE001
                continue
            for k, m in c.items():
                if m["max-age"] == "0" or not m.value:
                    self.cookies.pop(k, None)
                else:
                    self.cookies[k] = m.value

    def json(self, method: str, path: str, payload: Any = None) -> Any:
        body = json.dumps(payload).encode() if payload is not None else None
        _, data = self._req(method, path, body=body, ctype="application/json" if body is not None else "")
        return json.loads(data or b"null")

    def login(self, email: str, password: str) -> dict[str, Any]:
        st = self.json("GET", "/api/auth/state")
        if not st or not st.get("enabled"):
            raise RemoteError("Ce serveur n'a pas de comptes : ce n'est pas un serveur CourseGen partagé.")
        return self.json("POST", "/api/auth/login", {"email": email, "password": password})["user"]

    def upload(self, path: str, name: str, data: bytes) -> Any:
        boundary = uuid.uuid4().hex
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
                "Content-Type: application/zip\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
        _, out = self._req("POST", path, body=body, ctype=f"multipart/form-data; boundary={boundary}")
        return json.loads(out or b"null")

    def download(self, path: str) -> bytes:
        return self._req("GET", path)[1]


_lock = threading.Lock()
_thread: threading.Thread | None = None


def _local_only() -> None:
    if auth.enabled():
        raise HTTPException(404, "Réservé à l'application de bureau")


def _state_path() -> Path:
    return _api().own_lib().root / STATE_FILE


def load_state() -> dict[str, Any]:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(st: dict[str, Any]) -> None:
    p = _state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # holds the session: this user only
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)


def public_state(st: dict[str, Any] | None = None) -> dict[str, Any]:
    st = load_state() if st is None else st
    return {"connected": bool(st.get("cookies")), "url": st.get("url", ""), "email": st.get("email", ""),
            "user": st.get("user", ""), "auto": bool(st.get("auto", True)), "last_sync": st.get("last_sync"),
            "last_report": st.get("last_report"), "last_error": st.get("last_error", ""),
            "colleagues": [{"id": i, "name": n} for i, n, _ in SY.cached_colleagues(_api().own_lib().root)]}


def run_sync(direction: str = "both") -> dict[str, Any]:
    """Pull the server's copy, push mine, refresh the colleagues' bank. One at a time."""
    with _lock:
        st = load_state()
        if not st.get("cookies"):
            raise RemoteError("Pas connecté à un serveur")
        c = Client(st["url"], st["cookies"])
        L = _api().own_lib()
        report: dict[str, Any] = {}
        try:
            if direction in {"both", "pull"}:
                report["pull"] = SY.merge_archive(L, c.download("/api/sync/archive"))
            if direction in {"both", "push"}:
                report["push"] = c.upload("/api/sync/archive", "sauvegarde.zip", SY.build_archive(L))
            try:
                report["colleagues"] = SY.store_colleagues(L, c.download("/api/sync/colleagues"))
            except RemoteError:
                report["colleagues"] = None   # a server without sharing
            st.update(last_sync=dt.datetime.now().isoformat(timespec="seconds"), last_report=report, last_error="")
        except (RemoteError, SY.SyncError) as exc:
            st["last_error"] = str(exc)
            raise RemoteError(str(exc)) from exc
        finally:
            st["cookies"] = c.cookies
            save_state(st)
        return report


@client_router.get("")
def remote_state() -> dict[str, Any]:
    _local_only()
    return public_state()


@client_router.put("")
def remote_settings(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    _local_only()
    st = load_state()
    if "auto" in payload:
        st["auto"] = bool(payload["auto"])
    save_state(st)
    return public_state(st)


@client_router.post("/connect")
def remote_connect(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    _local_only()
    url, email, pw = (str(payload.get(k) or "").strip() for k in ("url", "email", "password"))
    if not url or not email or not pw:
        raise HTTPException(422, "Adresse du serveur, courriel et mot de passe requis")
    c = Client(url)
    try:
        user = c.login(email, pw)
    except RemoteError as exc:
        raise HTTPException(502, str(exc)) from exc
    st = {**load_state(), "url": c.url, "email": email, "user": user.get("name", ""), "cookies": c.cookies}
    st.setdefault("auto", True)
    save_state(st)
    try:
        run_sync("both")
    except RemoteError as exc:
        st = load_state()
        st["last_error"] = str(exc)
        save_state(st)
    start_auto()
    return public_state()


@client_router.post("/sync")
def remote_sync(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    _local_only()
    direction = str((payload or {}).get("direction") or "both")
    if direction not in {"both", "pull", "push"}:
        raise HTTPException(422, "Sens inconnu")
    try:
        run_sync(direction)
    except RemoteError as exc:
        raise HTTPException(502, str(exc)) from exc
    return public_state()


@client_router.post("/disconnect")
def remote_disconnect() -> dict[str, Any]:
    _local_only()
    st = load_state()
    if st.get("cookies"):
        try:
            Client(st["url"], st["cookies"]).json("POST", "/api/auth/logout", {})
        except RemoteError:
            pass
    st.pop("cookies", None)
    save_state(st)
    return public_state(st)


def start_auto() -> None:
    """Desktop app: synchronise in the background every AUTO_MINUTES while connected with « auto » on."""
    global _thread
    if _thread is not None or auth.enabled():
        return

    def loop() -> None:
        time.sleep(20)
        while True:
            try:
                st = load_state()
                if st.get("cookies") and st.get("auto", True):
                    run_sync("both")
            except Exception:  # noqa: BLE001 - shown as last_error; never stops the app
                pass
            time.sleep(AUTO_MINUTES * 60)

    _thread = threading.Thread(target=loop, name="synchronisation-serveur", daemon=True)
    _thread.start()
