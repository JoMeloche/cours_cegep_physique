"""Desktop launcher: local API on 127.0.0.1 + a native window (pywebview, Edge WebView2 on Windows)."""
from __future__ import annotations

import os
import shutil
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path


def _bundle_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent.parent  # app/


def _seed_library(root: Path) -> None:
    """First start: copy the starter question bank shipped with the installer."""
    q = root / "questions"
    if q.exists() and any(q.iterdir()):
        return
    for base in (_bundle_dir(), Path(sys.executable).parent):
        seed = base / "seed"
        if (seed / "questions").exists():
            root.mkdir(parents=True, exist_ok=True)
            for item in seed.iterdir():
                dest = root / item.name
                if item.is_dir():
                    shutil.copytree(item, dest, dirs_exist_ok=True)
                elif not dest.exists():
                    shutil.copy2(item, dest)
            return


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ensure_std_streams(root: Path) -> None:
    """A windowed build (Windows .exe, macOS .app) has no console: sys.stdout and sys.stderr are None,
    and uvicorn's log setup crashes on them ('NoneType' object has no attribute 'isatty').
    Send them to a log file in the library instead, which also keeps errors for troubleshooting."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        root.mkdir(parents=True, exist_ok=True)
        log = open(root / "examgen.log", "a", encoding="utf-8", buffering=1)
    except OSError:
        log = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log


def main() -> None:
    root = Path(os.environ.get("EXAM_APP_HOME", Path.home() / "exam_app")).expanduser()
    os.environ["EXAM_APP_HOME"] = str(root)
    _ensure_std_streams(root)
    os.environ["EXAMGEN_DESKTOP"] = "1"
    _seed_library(root)

    import uvicorn
    from examgen.api import app

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    for _ in range(100):
        try:
            urllib.request.urlopen(url + "api/health", timeout=0.5)
            break
        except OSError:
            time.sleep(0.1)

    import webview

    from examgen.opener import install_webbrowser_hook
    install_webbrowser_hook()  # links opened outside the window must not inherit the bundle's libraries
    from examgen import updater

    def quit_app() -> None:
        """Close the window from the update's thread; leave anyway if it does not close."""
        def leave() -> None:
            updater.on_exit()
            os._exit(0)
        t = threading.Timer(15, leave)
        t.daemon = True
        t.start()
        for w in list(webview.windows):
            w.destroy()

    updater.quit_app = quit_app
    updater.start()
    webview.create_window("CourseGen", url, width=1440, height=920, min_size=(1100, 700))
    webview.start()
    server.should_exit = True
    updater.on_exit()   # an update was asked for: install it, or open the new version, once this process is gone
    if updater.installing():
        os._exit(0)     # now, not when the last background thread is done


if __name__ == "__main__":
    main()
