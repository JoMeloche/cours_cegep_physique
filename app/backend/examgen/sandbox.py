"""The isolated service that runs untrusted work for the web server (docker-compose service « isolation »).

Two kinds of work handle content a teacher (or an AI) controls and could abuse: manim scenes (Python code) and
LibreOffice conversions (.pptx, .odp, .doc, .odt… a crafted document is a known way in). On a server with accounts
they never run in the app's container, which sees every teacher's bank, the accounts and the signing keys: they go to
sandbox_worker.py, in a container with no network, no data, a read-only system and resource limits.

    EXAMGEN_SANDBOX_URL     address of that service (docker-compose: http://isolation:8770)
    EXAMGEN_SANDBOX_LOCAL   1: a server with accounts may still run them in its own container (not recommended)

The desktop app (one teacher, their own computer) runs them locally.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

URL_ENV = "EXAMGEN_SANDBOX_URL"
LOCAL_ENV = "EXAMGEN_SANDBOX_LOCAL"


class SandboxError(RuntimeError):
    pass


def url() -> str:
    return os.environ.get(URL_ENV, "").strip().rstrip("/")


def local_allowed() -> bool:
    from . import latex as LX
    return not LX.RESTRICTED or os.environ.get(LOCAL_ENV) == "1"


def post(path: str, body: bytes, *, ctype: str, timeout: float, params: dict[str, str] | None = None) -> bytes:
    """POST to the isolated service; its 422 {"detail"} comes back as SandboxError(detail)."""
    q = ("?" + urllib.parse.urlencode(params)) if params else ""
    rq = urllib.request.Request(url() + path + q, data=body, method="POST", headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(rq, timeout=timeout) as r:  # noqa: S310 - the server's own isolated service
            return r.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            detail = json.loads(detail).get("detail") or detail
        except ValueError:
            pass
        raise SandboxError(str(detail)[:4000]) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SandboxError(f"Le service isolé est injoignable : {getattr(exc, 'reason', exc)}") from None
