"""End-to-end test of the self-update, on a packaged app (GitHub Actions; needs psutil and a display).

    python update_test.py INSTALLER [--restored FILE | --same FILE] -- APP [ARGS]

Serves INSTALLER as release 99.0.0 on 127.0.0.1, starts APP, waits for the download, asks for the installation as the
« Redémarrer et installer » button does, then checks that the old process is gone, that a new one answers, and that
the files were replaced: FILE no longer holds the line « # old » (--restored), or is now INSTALLER (--same).
"""
import argparse
import functools
import hashlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import psutil

VERSION = "99.0.0"


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def serve(installer: Path) -> str:
    folder = Path(tempfile.mkdtemp(prefix="feed-"))
    try:
        os.link(installer, folder / installer.name)
    except OSError:
        import shutil
        shutil.copy2(installer, folder / installer.name)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(folder))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    base = f"http://127.0.0.1:{httpd.server_port}"
    (folder / "latest.json").write_text(json.dumps({
        "tag_name": f"v{VERSION}", "html_url": "", "published_at": "2026-01-01T00:00:00Z",
        "assets": [{"name": installer.name, "browser_download_url": f"{base}/{installer.name}", "state": "uploaded",
                    "size": installer.stat().st_size, "digest": f"sha256:{digest(installer)}"}]}))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"{base}/latest.json"


def call(port, path, body=None):
    rq = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                headers={"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=10) as r:
        return json.loads(r.read())


def running(skip=()):
    """(pid, port, health) of the app, once its server answers."""
    for p in psutil.process_iter(["name"]):   # « examgen » when started by the .deb's link
        if not (p.info["name"] or "").lower().startswith("examgen") or p.pid in skip:
            continue
        try:
            ports = [c.laddr.port for c in p.net_connections("tcp") if c.status == psutil.CONN_LISTEN]
        except psutil.Error:
            continue
        for port in ports:
            try:
                h = call(port, "/api/health")
                if h.get("desktop"):
                    return p.pid, port, h
            except (OSError, ValueError):
                continue
    return None


def wait(what, fn, seconds):
    print(f"waiting: {what}", flush=True)
    end = time.time() + seconds
    while time.time() < end:
        if got := fn():
            return got
        time.sleep(1)
    names = [(p.pid, p.info["name"]) for p in psutil.process_iter(["name"]) if "xam" in (p.info["name"] or "")]
    sys.exit(f"FAILED: {what} (running: {names})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("installer", type=Path)
    ap.add_argument("--restored", type=Path)
    ap.add_argument("--same", type=Path)
    ap.add_argument("app", nargs="+")
    a = ap.parse_args()
    log = open(Path(tempfile.gettempdir()) / "update-test.log", "w+", encoding="utf-8", errors="replace")
    env = {**os.environ, "EXAMGEN_UPDATE_FEED": serve(a.installer.resolve())}
    subprocess.Popen(a.app, env=env, stdout=log, stderr=log)
    try:
        pid, port, health = wait("the app starts", running, 180)
        print(pid, port, health, flush=True)

        def ready():
            s = call(port, "/api/update")
            if s["phase"] in {"error", "failed"} or not s["supported"]:
                sys.exit(f"FAILED: {s}")
            return s if s["phase"] == "ready" else None
        print(wait("the update is downloaded", ready, 180), flush=True)
        print(call(port, "/api/update/install", {}), flush=True)

        def gone():
            try:
                s = call(port, "/api/update")
                if s["phase"] == "failed":
                    sys.exit(f"FAILED: {s}")
            except (OSError, ValueError):
                pass
            return not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
        wait("the old version closes", gone, 300)
        new = wait("the new version opens", lambda: running(skip={pid}), 420)
        print(new, flush=True)
        if a.restored and "# old" in a.restored.read_text(encoding="utf-8"):
            sys.exit(f"FAILED: {a.restored} was not replaced")
        if a.same and digest(a.same) != digest(a.installer):
            sys.exit(f"FAILED: {a.same} is not the new version")
        time.sleep(5)
        if not psutil.pid_exists(new[0]):
            sys.exit("FAILED: the new version did not stay open")
        print("OK: updated and running")
    finally:
        log.seek(0)
        print("--- app log\n" + log.read()[-4000:], flush=True)
        for p in psutil.process_iter(["name"]):
            if (p.info["name"] or "").lower().startswith("examgen"):
                try:
                    p.kill()
                except psutil.Error:
                    pass


if __name__ == "__main__":
    main()
