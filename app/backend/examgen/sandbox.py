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


class SandboxUnreachable(SandboxError):
    """The service did not answer at all (container stopped, not on the network, wrong address)."""


UNREACHABLE_HELP = ("Le service isolé (conteneur « isolation ») ne répond pas{why}. Sur le serveur, dans le dossier de "
                    "docker-compose.yml : « docker compose up -d » puis « docker compose ps » (le service isolation "
                    "doit être « running ») ; en cas d'échec, « docker compose logs isolation ». Le mode Interactif "
                    "fonctionne sans lui.")


def unreachable_message(reason: object = "") -> str:
    return UNREACHABLE_HELP.format(why=f" ({reason})" if reason else "")


_health: dict[str, float | bool] = {"at": 0.0, "ok": False}


def reachable(max_age: float = 30.0) -> bool:
    """Does the service answer GET /health? Cached for `max_age` seconds (the UI asks on every page load)."""
    import time
    if not url():
        return False
    now = time.monotonic()
    if now - float(_health["at"]) < max_age:
        return bool(_health["ok"])
    try:
        with urllib.request.urlopen(url() + "/health", timeout=3) as r:  # noqa: S310 - the server's own service
            ok = r.status == 200
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        ok = False
    _health.update(at=now, ok=ok)
    return ok


def url() -> str:
    return os.environ.get(URL_ENV, "").strip().rstrip("/")


def use_remote() -> bool:
    """Send the work to the isolated service? Always when one is set on a server with accounts (the work never runs
    next to the teachers' data). Elsewhere (desktop app, single-user server) only while it answers: if it is down,
    the work runs on this machine, as it would without the service."""
    if not url():
        return False
    return not local_allowed() or reachable()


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
    except urllib.error.URLError as exc:   # no connection at all: name unknown, refused, no route
        _health.update(at=0.0, ok=False)
        raise SandboxUnreachable(unreachable_message(getattr(exc, "reason", exc))) from None
    except (TimeoutError, OSError) as exc:
        raise SandboxError(f"Le service isolé n'a pas répondu à temps ou a coupé la connexion : {exc}") from None
