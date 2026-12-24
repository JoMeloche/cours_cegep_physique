"""Desktop app: download the next version by itself, and install it on one click.

In the background, the app asks GitHub for the latest release (update_check), downloads the installer made for this
computer and checks it against the SHA-256 that GitHub publishes for the file. Nothing is installed until the teacher
clicks « Redémarrer et installer »: the window closes, the new version takes the place of the old one and opens.

    windows   ExamGen-Setup.exe, silent, over the current installation (it waits for the app to end, see installer.iss)
    macos     the .app of the .dmg replaces the current one; the old one comes back if the swap fails
    appimage  the AppImage file is replaced
    deb       « apt-get install » through pkexec, which asks for the password

Anywhere else (read-only folder, app opened from the .dmg, run from source, Docker) `method()` is "" and the interface
keeps its link to the release page. The library (~/exam_app) is never touched.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

from . import __version__, auth, update_check as UC
from .opener import external_env

CHECK_EVERY = 3600          # the check itself is cached (update_check.TTL_OK) and only asks GitHub every few hours
LATE_ASSET = 6 * 3600       # a release without a file for this computer after that long is announced with a link
TIMEOUT = 30
PATTERNS = {
    "windows": r"ExamGen-Setup\.exe",
    "macos": r"ExamGen-[\w.]+-macos-{arch}\.dmg",
    "appimage": r"ExamGen-x86_64\.AppImage",
    "deb": r"examgen_[\w.]+_amd64\.deb",
}


class UpdateError(Exception):
    pass


_lock = threading.RLock()
_state: dict[str, Any] = {"phase": "idle", "version": "", "progress": 0.0, "error": "", "file": ""}
_at_exit: Callable[[], None] | None = None      # set once the new version is in place, run when the window is closed
quit_app: Callable[[], None] | None = None      # set by desktop.main: closes the window


# ------------------------------------------------------------------ this installation
def _app_bundle() -> Path | None:
    """…/ExamGen.app of the running macOS app."""
    return next((p for p in Path(sys.executable).resolve().parents if p.suffix == ".app"), None)


def _writable(*paths: Path) -> bool:
    return all(os.access(p, os.W_OK) for p in paths)


def method() -> str:
    """How this copy of the app can replace itself, "" when it cannot."""
    if not (getattr(sys, "frozen", False) and auth.desktop_mode()):
        return ""
    system, exe = platform.system(), Path(sys.executable).resolve()
    if system == "Windows":
        return "windows" if (exe.parent / "unins000.exe").is_file() else ""   # put there by the installer
    if system == "Darwin":
        app = _app_bundle()
        # opened from the .dmg, or run by macOS from a read-only copy because it was never moved to Applications
        if app is None or "/AppTranslocation/" in str(app) or str(app).startswith("/Volumes/"):
            return ""
        return "macos" if _writable(app.parent, app) else ""
    if system == "Linux" and platform.machine() == "x86_64":
        image = os.environ.get("APPIMAGE", "")
        if image:
            return "appimage" if Path(image).is_file() and _writable(Path(image).parent) else ""
        if str(exe).startswith("/opt/examgen/") and shutil.which("pkexec") and shutil.which("apt-get"):
            return "deb"
    return ""


def pick_asset(release: dict[str, Any], how: str) -> dict[str, Any] | None:
    """The file of the release for this computer; None while it is missing, incomplete or without a checksum."""
    if not how:
        return None
    pattern = PATTERNS[how].replace("{arch}", re.escape(platform.machine()))
    for a in release.get("assets") or []:
        if (re.fullmatch(pattern, a["name"]) and a["state"] == "uploaded" and UC.trusted_download(a["url"])
                and re.fullmatch(r"sha256:[0-9a-f]{64}", a["digest"])):
            return a
    return None


# ------------------------------------------------------------------ files kept between two starts
def folder() -> Path:
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif system == "Darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "CourseGen" / "updates"


def _saved() -> dict[str, Any]:
    try:
        d = json.loads((folder() / "state.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(**changes: Any) -> None:
    folder().mkdir(parents=True, exist_ok=True)
    tmp = folder() / "state.json.tmp"
    tmp.write_text(json.dumps({**_saved(), **changes}), encoding="utf-8")
    tmp.replace(folder() / "state.json")


def auto() -> bool:
    return _saved().get("auto") is not False


def set_auto(on: bool) -> None:
    _save(auto=bool(on))
    if on:
        threading.Thread(target=refresh, daemon=True).start()


def _forget_downloads(keep: str = "") -> None:
    """Remove the downloaded installers (100 to 300 MB each) except the one named."""
    if folder().is_dir():
        for p in folder().iterdir():
            if p.name not in {keep, "state.json"} and p.is_file():
                p.unlink(missing_ok=True)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------ check and download
def _set(**kw: Any) -> None:
    with _lock:
        _state.update(kw)


def status() -> dict[str, Any]:
    how = method()
    out: dict[str, Any] = {**UC.check(), "supported": bool(how), "auto": auto(), "asks_password": how == "deb"}
    with _lock:
        out |= {k: _state[k] for k in ("phase", "version", "progress", "error")}
    up = out["update"]
    if how and up:
        release = UC.latest_release() or {}
        out["available"] = pick_asset(release, how) is not None
        # just published: the installers are still being built, say nothing yet
        if not out["available"] and time.time() - UC.published(release) < LATE_ASSET:
            out["update"] = None
        # installed once already, yet this is still the old version: do not go round in circles
        if out["phase"] == "idle" and _saved().get("attempted") == up["version"]:
            out |= {"phase": "failed", "version": up["version"],
                    "error": "La dernière installation n'a pas abouti."}
    else:
        out["available"] = False
    return out


def refresh() -> None:
    """Ask for the latest release and, when updates are automatic, download it."""
    how = method()
    if not how:
        return
    latest = UC.latest_release()
    if latest and UC.is_newer(latest["version"], __version__) and pick_asset(latest, how) is None:
        latest = UC.latest_release(force=True)     # its files may have been added since
    if (latest and not UC.disabled() and UC.is_newer(latest["version"], __version__) and auto()
            and _saved().get("attempted") != latest["version"]):
        download()


def check_now() -> None:
    UC.latest_release(force=True)
    threading.Thread(target=refresh, daemon=True).start()


def retry() -> None:
    """The teacher asks for the download (again), also of a version whose installation failed before."""
    _save(attempted="")
    threading.Thread(target=download, daemon=True).start()


def download() -> None:
    """Get the installer of the latest release, in this thread. Errors end up in status()."""
    how = method()
    latest = UC.latest_release()
    asset = pick_asset(latest or {}, how)
    if not latest or not asset or not UC.is_newer(latest["version"], __version__):
        return
    dest = folder() / asset["name"]
    with _lock:
        if _state["phase"] in {"downloading", "installing"}:
            return
        if _state["phase"] == "ready" and _state["version"] == latest["version"]:
            return
        _state.update(phase="downloading", version=latest["version"], progress=0.0, error="", file="")
    try:
        folder().mkdir(parents=True, exist_ok=True)
        _forget_downloads(keep=dest.name)
        want = asset["digest"].removeprefix("sha256:")
        if not (dest.is_file() and _sha256(dest) == want):
            part = dest.with_name(dest.name + ".part")
            _fetch_file(asset["url"], part, asset["size"], want)
            part.replace(dest)
        _set(phase="ready", progress=1.0, file=str(dest), digest=want)
    except Exception as exc:  # noqa: BLE001 - offline, disk full, bad checksum: shown, and tried again later
        _forget_downloads()
        msg = str(exc) if isinstance(exc, UpdateError) else f"Téléchargement interrompu : {exc}"
        _set(phase="error", error=msg)


def _fetch_file(url: str, part: Path, size: int, sha256: str) -> None:
    h, done = hashlib.sha256(), 0
    rq = urllib.request.Request(url, headers={"User-Agent": f"CourseGen/{__version__}"})
    with urllib.request.urlopen(rq, timeout=TIMEOUT, context=UC.ssl_context()) as r, open(part, "wb") as f:  # noqa: S310
        while chunk := r.read(1 << 18):
            done += len(chunk)
            if size and done > size:
                break
            h.update(chunk)
            f.write(chunk)
            _set(progress=min(done / size, 1.0) if size else 0.0)
    if done != size or h.hexdigest() != sha256:
        raise UpdateError("Le fichier téléchargé est incomplet ou abîmé.")


# ------------------------------------------------------------------ installation
def install() -> None:
    """Put the new version in place, then close the window; on_exit() does the rest. Raises UpdateError when it
    cannot start; what goes wrong later is in status()."""
    with _lock:
        if _state["phase"] != "ready":
            raise UpdateError("Aucune mise à jour n'est prête à installer.")
        _state.update(phase="installing", error="")
    threading.Thread(target=_install, daemon=True, name="update-install").start()


def _install() -> None:
    global _at_exit
    with _lock:
        path, version, want = Path(_state["file"]), _state["version"], _state["digest"]
    try:
        if not path.is_file() or _sha256(path) != want:     # it may have waited there for days
            raise UpdateError("Le fichier téléchargé a changé. Téléchargez la mise à jour de nouveau.")
        step = {"windows": _prepare_windows, "macos": _prepare_macos, "appimage": _prepare_appimage,
                "deb": _prepare_deb}[method()]
        _at_exit = step(path)
        _save(attempted=version)
    except Exception as exc:  # noqa: BLE001 - the app goes on with its current version
        _at_exit = None
        _set(phase="failed", error=str(exc) if isinstance(exc, UpdateError) else f"Installation impossible : {exc}")
        return
    if quit_app:
        quit_app()


def on_exit() -> None:
    """Called by the launcher once the window is closed: start what installs or reopens the app."""
    global _at_exit
    with _lock:
        fn, _at_exit = _at_exit, None
    if fn:
        fn()


def installing() -> bool:
    with _lock:
        return _state["phase"] == "installing"


def _child_env() -> dict[str, str]:
    """The user's own environment, so that the next version does not start with paths of this one."""
    env = external_env()
    for k in ("APPIMAGE", "APPDIR", "ARGV0", "OWD"):
        env.pop(k, None)
    return env


def _spawn(cmd: list[str], **kw: Any) -> None:
    if platform.system() != "Windows":
        kw["start_new_session"] = True
    subprocess.Popen(cmd, env=_child_env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,  # noqa: S603
                     stderr=subprocess.DEVNULL, cwd=str(Path.home()), close_fds=True, **kw)


def _run(cmd: list[str], what: str) -> None:
    r = subprocess.run(cmd, env=_child_env(), stdin=subprocess.DEVNULL, capture_output=True,  # noqa: S603
                       text=True, errors="replace", check=False)
    if r.returncode:
        raise UpdateError(f"{what} : {(r.stderr or r.stdout).strip()[-300:] or r.returncode}")


def _prepare_windows(setup: Path) -> Callable[[], None]:
    def go() -> None:
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)  # type: ignore[attr-defined]  # set by PyInstaller, inherited
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        _spawn([str(setup), "/SP-", "/SILENT", "/NORESTART", f"/WAITPID={os.getpid()}", "/RELAUNCH=1"],
               creationflags=flags)
    return go


# Wait for our process ($1) to end. One that ended but that its parent has not collected (state Z) counts as gone.
_WAIT = ('while kill -0 "$1" 2>/dev/null; do case "$(ps -o stat= -p "$1" 2>/dev/null)" in Z*) break;; esac; '
         'sleep 0.2; done\n')

# $1 our pid, $2 the program to open, $3 a folder of the old version to remove
_REOPEN = _WAIT + '[ -z "$3" ] || rm -rf "$3"; exec "$2"'

# $1 our pid, $2 the installed app, $3 the new one, $4 where the old one waits
_SWAP = _WAIT + """
rm -rf "$4"
if mv "$2" "$4"; then
  mv "$3" "$2" || mv "$4" "$2"
fi
open "$2"
rm -rf "$3" "$4"
"""


def _prepare_macos(dmg: Path) -> Callable[[], None]:
    app = _app_bundle()
    if app is None:
        raise UpdateError("Application introuvable.")
    new, old = app.with_name(f".{app.stem}-new.app"), app.with_name(f".{app.stem}-old.app")
    mount = Path(tempfile.mkdtemp(prefix="coursegen-update-"))
    _run(["hdiutil", "attach", str(dmg), "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", str(mount)],
         "Image disque illisible")
    try:
        shutil.rmtree(new, ignore_errors=True)
        _run(["ditto", str(mount / "ExamGen.app"), str(new)], "Copie impossible")   # next to the old one: same volume
        _run(["codesign", "--verify", "--deep", "--strict", str(new)], "Application abîmée")
    except UpdateError:
        shutil.rmtree(new, ignore_errors=True)
        raise
    finally:
        subprocess.run(["hdiutil", "detach", str(mount), "-force"], capture_output=True, check=False)  # noqa: S603, S607
    return lambda: _spawn(["/bin/sh", "-c", _SWAP, "sh", str(os.getpid()), str(app), str(new), str(old)])


def _unpacked() -> Path | None:
    """/tmp/appimage_extracted_<hash>: where an AppImage without FUSE unpacks itself (1 GB), and stays."""
    return next((p for p in Path(sys.executable).parents if re.fullmatch(r"appimage_extracted_[0-9a-f]{32}", p.name)), None)


def _prepare_appimage(image: Path) -> Callable[[], None]:
    target = Path(os.environ["APPIMAGE"]).resolve()
    new = target.with_name(f".{target.name}.new")
    try:
        shutil.copyfile(image, new)
        new.chmod(0o755)
        new.replace(target)     # the running app keeps the old file open until it ends
    finally:
        new.unlink(missing_ok=True)
    unpacked = _unpacked()

    def go() -> None:
        if unpacked:    # no FUSE here: the new version has to unpack itself too
            os.environ["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        _spawn(["/bin/sh", "-c", _REOPEN, "sh", str(os.getpid()), str(target), str(unpacked or "")])
    return go


def _prepare_deb(deb: Path) -> Callable[[], None]:
    _run(["pkexec", "apt-get", "install", "-y", str(deb)], "Installation refusée ou interrompue")
    return lambda: _spawn(["/bin/sh", "-c", _REOPEN, "sh", str(os.getpid()), "/usr/bin/examgen", ""])


# ------------------------------------------------------------------ background
def start() -> None:
    """Desktop launcher: clean up after the last update, then check now and every hour."""
    if not method():
        return
    saved = _saved()
    if saved.get("attempted") and not UC.is_newer(saved["attempted"], __version__):
        _save(attempted="")
        _forget_downloads()

    def loop() -> None:
        while True:
            try:
                refresh()
            except Exception as exc:  # noqa: BLE001 - never more than a missed check
                print(f"Mise à jour : {exc}", file=sys.stderr, flush=True)
            time.sleep(CHECK_EVERY)
    threading.Thread(target=loop, daemon=True, name="update-check").start()
