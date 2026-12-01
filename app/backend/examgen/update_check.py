"""Is a newer CourseGen out? Asks GitHub for the latest release, at most every few hours.

Any failure (offline, GitHub down, rate limit, odd tag) just means « no news »: the check never raises.
Set EXAMGEN_NO_UPDATE_CHECK=1 to turn it off (e.g. a school network that forbids outside requests).
"""
from __future__ import annotations

import json
import os
import re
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


def _fetch() -> dict[str, Any] | None:
    rq = urllib.request.Request(API_URL, headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": f"CourseGen/{__version__}"})
    with urllib.request.urlopen(rq, timeout=TIMEOUT) as r:  # noqa: S310 - fixed https URL
        data = json.loads(r.read().decode("utf-8"))
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = str(data.get("tag_name") or "")
    url = str(data.get("html_url") or "")
    if not url.startswith(f"https://github.com/{REPO}/"):
        url = RELEASES_URL
    return {"version": tag.lstrip("vV"), "url": url, "published_at": data.get("published_at"),
            "name": str(data.get("name") or "")}


def latest_release(now: float | None = None) -> dict[str, Any] | None:
    now = time.time() if now is None else now
    with _lock:
        if now - _cache["at"] < _cache["ttl"]:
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
    if os.environ.get("EXAMGEN_NO_UPDATE_CHECK", "").strip().lower() in ("1", "true", "yes", "oui"):
        return out
    latest = latest_release()
    if latest and is_newer(latest["version"], __version__):
        out["update"] = latest
    return out
