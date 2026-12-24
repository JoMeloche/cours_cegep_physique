"""The desktop app updating itself: which file, a checked download, and the swap of the files."""
import hashlib
import os
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from examgen import __version__, update_check as UC, updater as UP
from examgen.api import app

NEW = b"new version" * 1000


@pytest.fixture
def feed(tmp_path, monkeypatch):
    """An installed AppImage, and a feed (local files) with version 99.0.0."""
    files = tmp_path / "feed"
    files.mkdir()
    (files / "ExamGen-x86_64.AppImage").write_bytes(NEW)
    image = tmp_path / "apps" / "ExamGen.AppImage"
    image.parent.mkdir()
    image.write_bytes(b"old")
    base = files.as_uri()
    release = {"version": "99.0.0", "url": "https://github.com/x", "published_at": "2026-01-01T00:00:00Z", "name": "",
               "assets": [{"name": "ExamGen-x86_64.AppImage", "url": f"{base}/ExamGen-x86_64.AppImage", "state": "uploaded",
                           "size": len(NEW), "digest": "sha256:" + hashlib.sha256(NEW).hexdigest()}]}
    monkeypatch.setenv("EXAMGEN_UPDATE_FEED", f"{base}/latest.json")
    monkeypatch.delenv("EXAMGEN_NO_UPDATE_CHECK", raising=False)
    monkeypatch.setenv("APPIMAGE", str(image))
    monkeypatch.setenv("EXAMGEN_DESKTOP", "1")
    monkeypatch.setattr(UC, "_fetch", lambda: release)
    monkeypatch.setattr(UP, "folder", lambda: tmp_path / "updates")
    monkeypatch.setattr(UP, "method", lambda: "appimage")
    monkeypatch.setattr(UP, "_at_exit", None)
    monkeypatch.setattr(UP, "quit_app", None)
    UC._cache.update(at=0.0, ttl=0.0, latest=None)
    UP._state.update(phase="idle", version="", progress=0.0, error="", file="")
    yield release, image
    UC._cache.update(at=0.0, ttl=0.0, latest=None)
    UP._state.update(phase="idle", version="", progress=0.0, error="", file="")


def _until(ok, seconds=10):
    end = time.time() + seconds
    while not ok():
        assert time.time() < end, UP.status()
        time.sleep(0.02)


def test_file_for_this_computer(monkeypatch):
    monkeypatch.delenv("EXAMGEN_UPDATE_FEED", raising=False)
    names = ["ExamGen-3.6.0-macos-arm64.dmg", "ExamGen-3.6.0-macos-x86_64.dmg", "ExamGen-Setup.exe",
             "ExamGen-x86_64.AppImage", "examgen_3.6.0_amd64.deb"]
    base = f"https://github.com/{UC.REPO}/releases/download/v3.6.0/"

    def release(**kw):
        return {"assets": [{"name": n, "url": base + n, "size": 1, "digest": "sha256:" + "a" * 64, "state": "uploaded", **kw}
                           for n in names]}
    monkeypatch.setattr(UP.platform, "machine", lambda: "arm64")
    got = {how: UP.pick_asset(release(), how)["name"] for how in UP.PATTERNS}
    assert got == {"macos": names[0], "windows": names[2], "appimage": names[3], "deb": names[4]}
    monkeypatch.setattr(UP.platform, "machine", lambda: "x86_64")
    assert UP.pick_asset(release(), "macos")["name"] == names[1]
    # another site, still being uploaded, or no checksum: not used
    for bad in ({"url": "https://example.com/ExamGen-Setup.exe"}, {"state": "starter"}, {"digest": ""}):
        assert UP.pick_asset(release(**bad), "windows") is None
    assert UP.pick_asset({"assets": []}, "windows") is None and UP.pick_asset(release(), "") is None


def test_download_then_install(feed):
    _, image = feed
    closed = []
    UP.quit_app = lambda: closed.append(1)
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.post("/api/update/install", json={}).status_code == 422       # nothing downloaded yet
    UP.refresh()
    s = client.get("/api/update").json()
    assert (s["phase"], s["version"], s["current"], s["available"]) == ("ready", "99.0.0", __version__, True)
    assert "assets" not in s["update"]
    assert image.read_bytes() == b"old"                                         # nothing without the teacher's click
    assert client.post("/api/update/install", json={}).json()["phase"] == "installing"
    _until(lambda: closed)
    assert image.read_bytes() == NEW and os.access(image, os.X_OK)
    assert os.listdir(image.parent) == [image.name]
    assert UP._at_exit is not None

    # opened again, but still the old version: said once, and not downloaded in a loop
    UP._state.update(phase="idle", version="", file="")
    UP.refresh()
    assert UP.status()["phase"] == "failed"
    client.post("/api/update/download")
    _until(lambda: UP.status()["phase"] == "ready")


def test_damaged_download_is_refused(feed):
    release, image = feed
    release["assets"][0]["digest"] = "sha256:" + "0" * 64
    UP.refresh()
    s = UP.status()
    assert s["phase"] == "error" and "abîmé" in s["error"]
    assert not [p for p in UP.folder().iterdir() if p.name != "state.json"]


def test_file_changed_after_the_download(feed):
    _, image = feed
    UP.refresh()
    (UP.folder() / "ExamGen-x86_64.AppImage").write_bytes(b"something else")
    UP.install()
    _until(lambda: UP.status()["phase"] == "failed")
    assert image.read_bytes() == b"old" and UP._at_exit is None


def test_automatic_off_and_reading_copies(feed, monkeypatch):
    from examgen import correction as CR
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.put("/api/update/settings", json={"auto": False}).json()["auto"] is False
    UP.refresh()
    assert UP.status()["phase"] == "idle" and UP.status()["available"]
    UP.download()
    monkeypatch.setattr(CR, "_running", {"x"})
    assert client.post("/api/update/install", json={}).status_code == 409


def test_release_still_being_built(feed, monkeypatch):
    release, _ = feed
    release["assets"] = []
    release["published_at"] = UC.dt.datetime.now(UC.dt.timezone.utc).isoformat()
    UP.refresh()
    assert UP.status()["update"] is None                 # not a word before its files are there
    release["published_at"] = "2026-01-01T00:00:00Z"
    s = UP.status()
    assert s["update"]["version"] == "99.0.0" and not s["available"]


def test_only_a_packaged_desktop_app(monkeypatch):
    monkeypatch.setenv("EXAMGEN_DESKTOP", "1")
    assert UP.method() == ""        # run from source
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.post("/api/update/install", json={}).status_code == 404
    assert client.post("/api/update/install", json={}, headers={"origin": "https://example.com"}).status_code == 403


@pytest.mark.skipif(sys.platform == "win32", reason="sh")
def test_macos_swap_puts_the_old_app_back(tmp_path):
    """The script that replaces ExamGen.app, with a fake « open »."""
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "open").write_text("#!/bin/sh\ncat \"$1/v\" > \"$OUT\"\n")
    (tmp_path / "bin" / "open").chmod(0o755)
    env = {"PATH": f"{tmp_path / 'bin'}:/usr/bin:/bin", "OUT": str(tmp_path / "out")}
    app_dir, new, old = (tmp_path / n for n in ("Exam Gen.app", ".new.app", ".old.app"))

    def swap():
        gone = subprocess.Popen(["true"])
        gone.wait()
        subprocess.run(["/bin/sh", "-c", UP._SWAP, "sh", str(gone.pid), str(app_dir), str(new), str(old)], env=env, check=True)
        return (tmp_path / "out").read_text()
    app_dir.mkdir()
    (app_dir / "v").write_text("1")
    new.mkdir()
    (new / "v").write_text("2")
    assert swap() == "2" and not new.exists() and not old.exists()
    assert swap() == "2" and not old.exists()       # no new app: the current one stays and opens


@pytest.mark.skipif(sys.platform == "win32", reason="sh")
def test_reopens_once_the_app_has_ended(tmp_path):
    """Also when whoever started the app has not collected it yet (it is then a zombie)."""
    (tmp_path / "app").write_text(f"#!/bin/sh\necho x > {tmp_path / 'opened'}\n")
    (tmp_path / "app").chmod(0o755)
    (tmp_path / "unpacked").mkdir()
    closing = subprocess.Popen(["sleep", "1"])      # not waited for: a zombie after one second
    start = time.time()
    subprocess.run(["/bin/sh", "-c", UP._REOPEN, "sh", str(closing.pid), str(tmp_path / "app"), str(tmp_path / "unpacked")],
                   check=True, timeout=10)
    assert time.time() - start > 0.8 and (tmp_path / "opened").exists() and not (tmp_path / "unpacked").exists()
    closing.wait()
