"""Co-teaching teams: several teachers work on the same version of a course (web app, one bank per teacher).

A team has its own library, <EXAM_APP_HOME>/equipes/<id>/, laid out like a teacher's: échéanciers, calendars, exams,
questions, labs, quizzes, slides. Every member reads and changes the same files, so every screen of the app works in
a team as it does in one's own bank. A request says which library it is about with the X-Examgen-Space header (or
`?espace=` for plain links to files); without it, it is the teacher's own bank.

What concerns students (marks, corrections, scanned copies) is never shared: each member keeps theirs in
equipes/<id>/membres/u<user id>/ (see private_root).

Two members can have the same échéancier open. The server sends the version (X-Rev) of what it serves; a save sends
back the version it started from (If-Match) and is refused with a 409 when a colleague saved in between.
"""
from __future__ import annotations

import contextvars
import datetime as dt
import hashlib
import re
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qs, unquote

import yaml

from . import auth
from .auth import AuthError

HEADER = "x-examgen-space"
PARAM = "espace"
DIR = "equipes"
ROLES = ("responsable", "membre")
MAX_MEMBERS = 40

current: contextvars.ContextVar[int] = contextvars.ContextVar("examgen_space", default=0)


@contextmanager
def use(team_id: int) -> Iterator[None]:
    """Work in a team's library (0: the teacher's own) for the time of a block."""
    token = current.set(team_id)
    try:
        yield
    finally:
        current.reset(token)


def available() -> bool:
    return auth.enabled() and auth.library_mode() == "per-user"


def root(team_id: int) -> Path:
    return auth.base_root() / DIR / str(int(team_id))


def private_root(library_root: Path) -> Path:
    """Where this teacher's marks and corrections go: their own library, or their own folder of the team's."""
    user = auth.current_user.get()
    return library_root / "membres" / f"u{user.id}" if current.get() and user else library_root


def public_root(owner: int) -> Path | None:
    """The library behind a signed student link: a user's (owner > 0) or a team's (owner < 0)."""
    s = auth.store()
    if owner < 0:
        return root(-owner) if s.q("SELECT 1 FROM teams WHERE id = ?", (-owner,)) else None
    user = s.user_by_id(owner)
    return auth.library_root(user) if user and user.status == "approved" else None


# ------------------------------------------------------------------ teams and members
def is_member(team_id: int, user: auth.User) -> bool:
    return bool(auth.store().q("SELECT 1 FROM team_members WHERE team_id = ? AND user_id = ?", (team_id, user.id)))


def members(team_id: int) -> list[dict[str, Any]]:
    rows = auth.store().q("SELECT u.id, u.name, u.email, m.role FROM team_members m JOIN users u ON u.id = m.user_id "
                          "WHERE m.team_id = ? AND u.status = 'approved' ORDER BY m.role DESC, m.added_at, u.name", (team_id,))
    return [{"id": i, "name": n, "email": e, "role": r} for i, n, e, r in rows]


def can_manage(team_id: int, user: auth.User) -> bool:
    """The people in charge; every member when none is left (account deleted or disabled)."""
    chiefs = {m["id"] for m in members(team_id) if m["role"] == "responsable"}
    return is_member(team_id, user) and (user.id in chiefs or not chiefs)


def view(team_id: int, user: auth.User) -> dict[str, Any]:
    s = auth.store()
    rows = s.q("SELECT name FROM teams WHERE id = ?", (team_id,))
    if not rows or not is_member(team_id, user):
        raise AuthError(404, "Équipe introuvable")
    last = s.q("SELECT u.name, e.at FROM team_edits e JOIN users u ON u.id = e.user_id WHERE e.team_id = ? "
               "ORDER BY e.at DESC LIMIT 1", (team_id,))
    return {"id": team_id, "name": rows[0][0], "members": members(team_id), "can_manage": can_manage(team_id, user),
            "last_edit": {"by": last[0][0], "at": auth._iso(last[0][1])} if last else None}


def of_user(user: auth.User) -> list[dict[str, Any]]:
    if not available():
        return []
    rows = auth.store().q("SELECT t.id FROM teams t JOIN team_members m ON m.team_id = t.id WHERE m.user_id = ? "
                          "ORDER BY t.name COLLATE NOCASE, t.id", (user.id,))
    return [view(r[0], user) for r in rows]


def _clean_name(name: Any) -> str:
    out = " ".join(str(name or "").split())
    if not 2 <= len(out) <= 80:
        raise AuthError(400, "Donnez un nom à l'équipe (2 à 80 caractères).")
    return out


def _check_users(ids: list[int]) -> None:
    if len(ids) > MAX_MEMBERS:
        raise AuthError(400, f"Une équipe compte au plus {MAX_MEMBERS} personnes.")
    marks = ",".join("?" * len(ids))
    ok = {r[0] for r in auth.store().q(f"SELECT id FROM users WHERE status = 'approved' AND role != 'student' AND id IN ({marks})", tuple(ids))}
    if ok != set(ids):
        raise AuthError(400, "Utilisateur inconnu")


def create(owner: auth.User, name: Any, user_ids: list[int]) -> int:
    clean = _clean_name(name)
    ids = sorted({int(i) for i in user_ids} - {owner.id})
    if ids:
        _check_users(ids)
    s = auth.store()
    tid = int(s.x("INSERT INTO teams (name, created_at) VALUES (?, ?)", (clean, auth._now())).lastrowid or 0)
    for uid in [owner.id, *ids]:
        s.x("INSERT INTO team_members (team_id, user_id, role, added_at) VALUES (?, ?, ?, ?)",
            (tid, uid, "responsable" if uid == owner.id else "membre", auth._now()))
    return tid


def update(team_id: int, name: Any = None, people: list[dict[str, Any]] | None = None) -> None:
    s = auth.store()
    clean = _clean_name(name) if name is not None else None
    if people is not None:
        roles: dict[int, str] = {}
        for p in people:
            role = p.get("role") or "membre"
            if role not in ROLES or not isinstance(p.get("id"), int):
                raise AuthError(400, "Liste de membres invalide")
            roles[p["id"]] = role
        if "responsable" not in roles.values():
            raise AuthError(400, "L'équipe doit garder au moins un responsable.")
        _check_users(sorted(roles))
        shown = {m["id"] for m in members(team_id)}   # a disabled account is not listed: leave it as it is
        for uid in shown - set(roles):
            s.x("DELETE FROM team_members WHERE team_id = ? AND user_id = ?", (team_id, uid))
        for uid, role in roles.items():
            s.x("INSERT INTO team_members (team_id, user_id, role, added_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(team_id, user_id) DO UPDATE SET role = excluded.role", (team_id, uid, role, auth._now()))
    if clean is not None:
        s.x("UPDATE teams SET name = ? WHERE id = ?", (clean, team_id))


def leave(team_id: int, user: auth.User) -> None:
    s = auth.store()
    s.x("DELETE FROM team_members WHERE team_id = ? AND user_id = ?", (team_id, user.id))
    left = members(team_id)
    if left and not any(m["role"] == "responsable" for m in left):
        s.x("UPDATE team_members SET role = 'responsable' WHERE team_id = ? AND user_id = ?", (team_id, left[0]["id"]))


def dissolve(team_id: int) -> None:
    """The team disappears for its members; its files are set aside on the server, never erased."""
    src = root(team_id)
    if src.is_dir():
        dest = auth.base_root() / DIR / ".archives" / f"{team_id}-{dt.datetime.now():%Y%m%d-%H%M%S}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
    auth.store().x("DELETE FROM teams WHERE id = ?", (team_id,))


# ------------------------------------------------------------------ the request's library
def from_request(request, user: auth.User) -> int:
    """The team a request is about (0: the teacher's own bank). Refused when they are not a member."""
    raw = request.headers.get(HEADER)
    if raw is None and request.method.upper() in auth.SAFE_METHODS:
        raw = request.query_params.get(PARAM)
    if not raw or raw == "0" or not available():
        return 0
    if not raw.isdigit() or len(raw) > 12 or not is_member(int(raw), user):
        raise AuthError(403, "Vous ne faites pas (ou plus) partie de cette équipe.")
    return int(raw)


# ------------------------------------------------------------------ versions of the shared files
_N = r"([A-Za-z0-9_-]{1,120})"
_RESOURCES: list[tuple[re.Pattern[str], tuple[str, ...], str]] = [
    (re.compile(rf"^/api/plans/{_N}/{_N}$"), ("echeanciers/{0}/{1}.yaml",), "cet échéancier"),
    (re.compile(rf"^/api/calendars/{_N}$"), ("calendars/{0}.yaml",), "ce calendrier"),
    (re.compile(rf"^/api/quizzes/{_N}/{_N}$"), ("quizzes/{0}/{1}.yaml",), "ce quiz"),
    (re.compile(rf"^/api/labs/{_N}/{_N}$"), ("labs/{0}/{1}.yaml", "labs/{0}/{1}.tex"), "ce laboratoire"),
    (re.compile(rf"^/api/exams/{_N}/{_N}$"), ("exams/{0}/{material}_{1}.yaml",), "cette structure"),
    (re.compile(rf"^/api/plans-de-cours/{_N}$"), ("plans_de_cours/{0}.yaml",), "ce plan de cours"),
    (re.compile(rf"^/api/questions/{_N}/{_N}/{_N}$"),
     ("questions/{0}/{1}/{2}.yaml", "questions/{0}/{1}/{2}.tex", "questions/{0}/{1}/{2}.sol.tex"), "cette question"),
]
REV_HEADER, KEY_HEADER, NEW_KEY_HEADER = "x-rev", "x-rev-key", "x-rev-new"


@dataclass
class Resource:
    key: str
    label: str
    files: list[Path]

    def rev(self) -> str:
        """A fingerprint of the files; "" when there are none."""
        h, found = hashlib.sha1(), False
        for p in self.files:
            if not p.is_file():
                h.update(b"-")
                continue
            found = True
            data = p.read_bytes()
            if p.suffix == ".yaml" and "questions" in self.key:   # drawing a question into an exam is not an edit
                try:
                    d = yaml.safe_load(data)
                    if isinstance(d, dict):
                        d.pop("history", None)
                        data = repr(d).encode()
                except yaml.YAMLError:
                    pass
            h.update(hashlib.sha1(data).digest())
        return h.hexdigest()[:16] if found else ""


def resource(team_id: int, url: str) -> Resource | None:
    """The shared files behind an address of the API, or None for anything that has no version."""
    path, _, query = url.partition("?")
    path = unquote(path)
    for rx, files, label in _RESOURCES:
        m = rx.match(path)
        if not m:
            continue
        material = "examen"
        if "{material}" in files[0]:
            material = (parse_qs(query).get("material") or ["examen"])[0]
            if material not in {"examen", "devoir", "exercices"}:
                return None
        base = root(team_id)
        key = path + (f"?material={material}" if material != "examen" else "")
        return Resource(key, label, [base / f.format(*m.groups(), material=material) for f in files])
    return None


def record_edit(team_id: int, key: str, user: auth.User) -> None:
    auth.store().x("INSERT INTO team_edits (team_id, key, user_id, at) VALUES (?, ?, ?, ?) ON CONFLICT(team_id, key) "
                   "DO UPDATE SET user_id = excluded.user_id, at = excluded.at", (team_id, key, user.id, auth._now()))


def _ago(ts: float) -> str:
    m = int((auth._now() - ts) // 60)
    return "à l'instant" if m < 1 else f"il y a {m} min" if m < 60 else f"il y a {m // 60} h" if m < 1440 else f"il y a {m // 1440} j"


def conflict_message(team_id: int, r: Resource, user: auth.User) -> str:
    rows = auth.store().q("SELECT u.id, u.name, e.at FROM team_edits e JOIN users u ON u.id = e.user_id "
                          "WHERE e.team_id = ? AND e.key = ?", (team_id, r.key))
    if not r.rev():
        return f"Un collègue a supprimé ou renommé {r.label} depuis que vous l'avez ouvert."
    if not rows:
        return f"Un collègue a modifié {r.label} depuis que vous l'avez ouvert."
    uid, name, at = rows[0]
    who = "Vous avez" if uid == user.id else f"{name} a"
    return f"{who} modifié {r.label} ({_ago(at)}) depuis que cette page l'a ouvert."
