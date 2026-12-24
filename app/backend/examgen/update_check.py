"""Is a newer CourseGen out? Asks GitHub for the latest release, at most every few hours.

Any failure (offline, GitHub down, rate limit, odd tag) just means « no news »: the check never raises.
Set EXAMGEN_NO_UPDATE_CHECK=1 to turn it off (e.g. a school network that forbids outside requests).
EXAMGEN_UPDATE_FEED (an address answering like GitHub's) replaces GitHub, to test an update from end to end.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import ssl
import threading
import time
import urllib.request
from typing import Any

from . import __version__

REPO = "JoMeloche/cours_cegep_physique"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
TTL_OK = 6 * 3600       # seconds between two successful checks
TTL_FAIL = 30 * 60      # retry sooner after a failure (the computer may come back online)
TIMEOUT = 4

_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "ttl": 0.0, "latest": None}


def parse(v: str) -> tuple[int, ...] | None:
    """« v2.1.3 » → (2, 1, 3); anything with a suffix (« 2.2.0-beta ») or no digits → None."""
    m = re.fullmatch(r"[vV]?(\d+(?:\.\d+)*)", (v or "").strip())
    if not m:
        return None
    parts = [int(p) for p in m.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(latest: str, current: str) -> bool:
    a, b = parse(latest), parse(current)
    return a is not None and b is not None and a > b


def disabled() -> bool:
    return os.environ.get("EXAMGEN_NO_UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes", "oui")


def _feed() -> str:
    return os.environ.get("EXAMGEN_UPDATE_FEED", "").strip()


def ssl_context() -> ssl.SSLContext:
    """The system's certificates (a school's proxy may add its own) and certifi's: the Python inside the packaged
    macOS and Linux apps looks for the system's where the build machine had them, often nowhere on this one."""
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return ctx


def trusted_download(url: str) -> bool:
    """A file of this repository's releases (or next to the test feed)."""
    if feed := _feed():
        return url.startswith(feed.rsplit("/", 1)[0] + "/")
    return url.startswith(f"https://github.com/{REPO}/releases/download/")


def published(release: dict[str, Any]) -> float:
    try:
        return dt.datetime.fromisoformat(str(release.get("published_at") or "").replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _fetch() -> dict[str, Any] | None:
    rq = urllib.request.Request(_feed() or API_URL, headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": f"CourseGen/{__version__}"})
    with urllib.request.urlopen(rq, timeout=TIMEOUT, context=ssl_context()) as r:  # noqa: S310
        data = json.loads(r.read().decode("utf-8"))
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "")
    url = str(data.get("html_url") or "")
    if not url.startswith(f"https://github.com/{REPO}/"):
        url = RELEASES_URL
    return {"version": tag.lstrip("vV"), "url": url, "published_at": data.get("published_at"),
            "name": str(data.get("name") or ""),
            "assets": [{"name": str(a.get("name") or ""), "url": str(a.get("browser_download_url") or ""),
                        "size": int(a.get("size") or 0), "digest": str(a.get("digest") or ""),
                        "state": str(a.get("state") or "")} for a in data.get("assets") or []]}


def latest_release(now: float | None = None, *, force: bool = False) -> dict[str, Any] | None:
    now = time.time() if now is None else now
    with _lock:
        if not force and now - _cache["at"] < _cache["ttl"]:
            return _cache["latest"]
    try:
        latest = _fetch()
        ttl = TTL_OK
    except Exception:  # noqa: BLE001 - offline or anything else: say nothing
        latest, ttl = None, TTL_FAIL
    with _lock:
        if latest is None and _cache["latest"] is not None and ttl == TTL_FAIL:
            latest = _cache["latest"]  # keep the last known answer through a short outage
        _cache.update(at=now, ttl=ttl, latest=latest)
    return latest


def check() -> dict[str, Any]:
    out: dict[str, Any] = {"current": __version__, "update": None}
    if disabled():
        return out
    latest = latest_release()
    if latest and is_newer(latest["version"], __version__):
        out["update"] = {k: v for k, v in latest.items() if k != "assets"}
    return out
